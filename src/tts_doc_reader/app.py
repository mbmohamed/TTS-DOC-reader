"""Local web UI server (binds 127.0.0.1 only).

Audio safety: synthesised audio exists only as in-memory float32 arrays and
in-memory WAV bytes sent over a localhost WebSocket. Nothing audio-related
is ever written to disk (see tests/test_no_audio_files.py).
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import threading
import time
import uuid
from pathlib import Path

import logging

import numpy as np
from fastapi import FastAPI, File, Form, Response, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse

from .adapters.http.schemas import OpenPathReq, PreviewReq, ProcessReq, ProfileReq
from .adapters.http.wav import wav_bytes
from .adapters.persistence.document_profiles import (doc_key_for,
                                                     load_document_profile,
                                                     save_document_profile)
from .blocks import Chunk
from .cleaner import CleanerConfig, load_config
from .pipeline import DocumentPipeline, ProcessedDoc
from .adapters.http.websocket import WebSocketSink
from .application.playback import PlaybackService
from .application.preview import PreviewError, PreviewService
from .application.voice_resolution import resolve_voice
from .tts import EngineUnavailable, get_engine, resolve_engine
from .voices import (VoiceValidationError, create_profile, delete_profile,
                     export_profile, get_profile, import_profile, list_profiles)

log = logging.getLogger("tts_doc_reader.play")
STATIC_DIR = Path(__file__).parent / "static"
SESSIONS: dict[str, dict] = {}


def _session_doc_key(session: dict) -> str:
    return doc_key_for(session.get("doc_key") or session.get("name", "doc"))


def _can_import(name: str) -> bool:
    import importlib.util
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False


def _voice_catalog() -> dict:
    """Assemble catalog inputs from adapters, delegate shaping to the
    application service (hexagonal: rules in application/, I/O here)."""
    from .application.voice_catalog import build_voice_catalog
    from .tts.kokoro import kokoro_files_available, kokoro_presets
    from .tts.pocket import pocket_bundle_available, predefined_voices_from_bundle
    return build_voice_catalog(
        profiles=[p.to_dict() for p in list_profiles()],
        pocket_predefined=predefined_voices_from_bundle(),
        kokoro_presets=kokoro_presets(),
        availability={
            "junco": _can_import("flockspeech"),
            "pocket": pocket_bundle_available(),
            "kokoro": _can_import("kokoro_onnx") and kokoro_files_available(),
            "system": True,
        },
    )


def engine_capabilities() -> dict:
    """Backward-compatible accessor: catalog engines dict."""
    return _voice_catalog()["engines"]


def _make_session(source, name: str) -> dict:
    sid = uuid.uuid4().hex[:12]
    pipe = DocumentPipeline(source, filename=name)
    info = pipe.info
    session = {"id": sid, "pipeline": pipe, "name": name, "info": info,
               "doc_key": f"{name}:{info.page_count}", "processed": None, "engines": {}}
    SESSIONS[sid] = session
    return session


def _config_from(session: dict, overrides: dict) -> CleanerConfig:
    cfg = load_config()
    profile = load_document_profile(_session_doc_key(session))
    cfg.restored_fingerprints = set(profile.get("restored_fingerprints", []))
    cfg.extra_full_line_patterns = list(profile.get("always_skip_patterns", []))
    for k, v in (overrides or {}).items():
        if hasattr(cfg, k) and isinstance(v, (bool, str, float, int)):
            setattr(cfg, k, v)
    return cfg


def create_app() -> FastAPI:
    app = FastAPI(title="TTS-DOC-reader")
    preview_service = PreviewService(get_engine)
    playback_service = PlaybackService(wav_bytes)
    # Localhost-only CORS so a separately-served frontend (e.g. a React/Vite
    # dev server on another localhost port) can link against this API.
    # No credentials/cookies are used; remote origins are never allowed.
    from fastapi.middleware.cors import CORSMiddleware
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    @app.get("/")
    def index():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/health")
    def health():
        import shutil
        return {"ok": True, "engines": _voice_catalog()["engines"],
                "espeak_ng": shutil.which("espeak-ng") is not None}

    @app.get("/api/engines")
    def engines():
        """Engine + voice catalog for clients building a voice picker."""
        catalog = _voice_catalog()
        return {"engines": catalog["engines"], "profiles": catalog["profiles"]}

    @app.post("/api/open-path")
    def open_path(req: OpenPathReq):
        p = Path(req.path).expanduser()
        if not p.exists():
            return JSONResponse({"error": f"no such file: {p}"}, status_code=404)
        s = _make_session(str(p), p.name)
        return {"session_id": s["id"], "info": _info_dict(s["info"])}

    @app.post("/api/upload")
    async def upload(file: UploadFile = File(...)):
        data = await file.read()
        s = _make_session(data, file.filename or "upload")
        s["doc_key"] = f"{s['name']}:{len(data)}"
        return {"session_id": s["id"], "info": _info_dict(s["info"])}

    @app.post("/api/process")
    def process(req: ProcessReq):
        s = SESSIONS.get(req.session_id)
        if not s:
            return JSONResponse({"error": "unknown session"}, status_code=404)
        cfg = _config_from(s, req.config)
        processed: ProcessedDoc = s["pipeline"].collect(
            cfg, read_title_and_author=req.read_title_and_author)
        s["processed"] = processed
        return _processed_dict(processed)

    @app.post("/api/profile/restore")
    def profile_restore(req: ProfileReq):
        s = SESSIONS.get(req.session_id)
        if not s:
            return JSONResponse({"error": "unknown session"}, status_code=404)
        prof = load_document_profile(_session_doc_key(s))
        if req.fingerprint and req.fingerprint not in prof["restored_fingerprints"]:
            prof["restored_fingerprints"].append(req.fingerprint)
        save_document_profile(_session_doc_key(s), prof)
        return {"ok": True, "profile": prof}

    @app.post("/api/profile/always-skip")
    def profile_always_skip(req: ProfileReq):
        s = SESSIONS.get(req.session_id)
        if not s:
            return JSONResponse({"error": "unknown session"}, status_code=404)
        prof = load_document_profile(_session_doc_key(s))
        pat = req.pattern
        try:
            re.compile(pat)
        except re.error:
            pat = re.escape(pat)
        if pat and pat not in prof["always_skip_patterns"]:
            prof["always_skip_patterns"].append(pat)
        save_document_profile(_session_doc_key(s), prof)
        return {"ok": True, "profile": prof}

    # ---- voice profiles (VB-1) ----
    @app.get("/api/voices")
    def voices_list():
        return _voice_catalog()

    @app.post("/api/voices")
    async def voices_create(file: UploadFile = File(...), name: str = Form(...),
                            description: str = Form("")):
        data = await file.read()
        try:
            profile = create_profile(name, description, data, source="upload")
        except VoiceValidationError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        return {"profile": profile.to_dict()}

    @app.post("/api/voices/preview")
    def voices_preview(req: PreviewReq):
        """Delegate to the preview application service; frame PCM as WAV."""
        def _lookup(pid):
            try:
                return get_profile(pid)
            except Exception:
                return None

        try:
            pcm, sr = preview_service.synthesize_preview(
                engine_id=req.engine, requested_voice=req.voice, text=req.text,
                profile_lookup=_lookup)
        except PreviewError as exc:
            return JSONResponse({"error": str(exc)}, status_code=exc.status)
        return Response(content=wav_bytes(pcm, sr), media_type="audio/wav")

    @app.post("/api/voices/import")
    async def voices_import(file: UploadFile = File(...)):
        data = await file.read()
        try:
            profile = import_profile(data)
        except VoiceValidationError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        return {"profile": profile.to_dict()}

    @app.get("/api/voices/{profile_id}")
    def voices_get(profile_id: str):
        try:
            return {"profile": get_profile(profile_id).to_dict()}
        except VoiceValidationError as exc:
            return JSONResponse({"error": str(exc)}, status_code=404)

    @app.delete("/api/voices/{profile_id}")
    def voices_delete(profile_id: str):
        try:
            delete_profile(profile_id)
        except VoiceValidationError as exc:
            return JSONResponse({"error": str(exc)}, status_code=404)
        return {"ok": True}

    @app.get("/api/voices/{profile_id}/sample")
    def voices_sample(profile_id: str):
        """The profile's (user-supplied) sample recording, for preview playback."""
        try:
            profile = get_profile(profile_id)
        except VoiceValidationError as exc:
            return JSONResponse({"error": str(exc)}, status_code=404)
        if not profile.sample_path.exists():
            return JSONResponse({"error": "Sample audio missing for this profile."}, status_code=404)
        return FileResponse(profile.sample_path, media_type="audio/wav")

    @app.get("/api/voices/{profile_id}/export")
    def voices_export(profile_id: str):
        try:
            data = export_profile(profile_id)
            name = get_profile(profile_id).name
        except VoiceValidationError as exc:
            return JSONResponse({"error": str(exc)}, status_code=404)
        fname = re.sub(r"[^A-Za-z0-9_-]+", "-", name).strip("-") or "voice"
        return Response(content=data, media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{fname}-voice.zip"'})

    @app.websocket("/ws/play/{session_id}")
    async def play_ws(websocket: WebSocket, session_id: str):
        await websocket.accept()
        session = SESSIONS.get(session_id)
        if not session or not session.get("processed"):
            await websocket.send_json({"type": "error", "message": "process the document first"})
            await websocket.close()
            return
        params = websocket.query_params
        engine_id = params.get("engine", "junco")
        voice = params.get("voice") or None
        try:
            speed = float(params.get("speed", "1.0"))
        except Exception:
            speed = 1.0
        try:
            start = int(params.get("start", "0"))
        except Exception:
            start = 0
        chunks: list[Chunk] = session["processed"].chunks
        if session["processed"].intro_text:
            chunks = [Chunk(text=session["processed"].intro_text, boundary="heading", index=-1)] + chunks

        control_q: asyncio.Queue = asyncio.Queue()

        async def reader():
            try:
                while True:
                    msg = await websocket.receive_text()
                    await control_q.put(json.loads(msg))
            except Exception:
                await control_q.put({"action": "stop"})

        reader_task = asyncio.create_task(reader())
        current_start = start
        stop_all = False
        while not stop_all:
            # resolve/load engine (cached per session)
            events: list[str] = []
            if engine_id == "system":
                engine = None
            elif engine_id in session["engines"]:
                engine = session["engines"][engine_id]
            else:
                try:
                    engine, events = resolve_engine(engine_id)
                    engine_id = engine.id
                    session["engines"][engine_id] = engine
                except EngineUnavailable as exc:
                    await websocket.send_json({"type": "error", "message": str(exc)})
                    break
            # --- voice resolution (application service, VB-2) ---
            def _lookup(pid):
                try:
                    return get_profile(pid)
                except Exception:
                    return None
            effective = resolve_voice(engine_id=engine_id, requested=voice, profile_lookup=_lookup)
            events = list(events) + effective.notices
            pocket_warnings = list(getattr(engine, "load_warnings", []) or []) if engine else []
            if engine_id == "pocket" and pocket_warnings and not effective.is_clone_sample:
                events.extend(pocket_warnings)
                events.append("Pocket predefined voices unavailable — switching to Junco (lite). "
                              "Cloned voice profiles work with Pocket without gated access.")
                try:
                    engine, fb_events = resolve_engine("junco")
                    events.extend(fb_events)
                    engine_id = engine.id
                    session["engines"][engine_id] = engine
                    effective = resolve_voice(engine_id=engine_id, requested=voice, profile_lookup=_lookup)
                    events.extend(effective.notices)
                except EngineUnavailable as exc:
                    await websocket.send_json({"type": "error", "message": str(exc)})
                    break
            await websocket.send_json({"type": "meta", "has_intro": bool(session["processed"].intro_text), "engine": engine_id,
                                        "sample_rate": getattr(engine, "sample_rate", 44100) if engine else 44100,
                                        "events": events, "total_chunks": len(chunks),
                                        "voice_profiles": [p.to_dict() for p in list_profiles()],
                                        "voices": getattr(engine, "voices", []) if engine else ["default"]})
            sink = WebSocketSink(websocket)
            if engine_id == "system":
                result = await playback_service.play_system(sink, chunks, current_start, control_q)
            else:
                # Prime cloned voices off the event loop so one-time voice
                # encoding cost doesn't pollute first-chunk RTF timing.
                if engine_id == "pocket" and effective.is_clone_sample and effective.voice_arg:
                    await asyncio.to_thread(engine.prime_voice, effective.voice_arg)
                result = await playback_service.play_audio(
                    sink, engine, chunks, current_start, effective.voice_arg, speed, control_q)
            if result.get("seek") is not None:
                current_start = result["seek"]
                engine_id = result.get("engine", engine_id)
                continue
            stop_all = True
        reader_task.cancel()
        try:
            await websocket.close()
        except Exception:
            pass

    # Serve the built React frontend (frontend/dist) at /app when present.
    # The built-in single-file UI stays at / until the React UI is approved
    # to replace it. Build with: cd frontend && VITE_BASE=/app/ npm run build
    dist_dir = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if dist_dir.exists():
        from fastapi.staticfiles import StaticFiles

        assets_dir = dist_dir / "assets"
        if assets_dir.exists():
            app.mount("/app/assets", StaticFiles(directory=assets_dir), name="frontend-assets")

        @app.get("/app/icon.svg")
        def frontend_icon():
            icon = dist_dir / "icon.svg"
            if icon.exists():
                return FileResponse(icon, media_type="image/svg+xml")
            return JSONResponse({"error": "not found"}, status_code=404)

        @app.get("/app")
        @app.get("/app/{path:path}")
        def frontend_spa(path: str = ""):
            # Real build files (manifest, service worker, icons…) are served
            # as-is; only client-side routes fall back to index.html.
            if path:
                candidate = (dist_dir / path).resolve()
                try:
                    candidate.relative_to(dist_dir.resolve())
                except ValueError:
                    candidate = None
                if candidate is not None and candidate.is_file():
                    return FileResponse(candidate)
            return FileResponse(dist_dir / "index.html")

    return app


def _info_dict(info) -> dict:
    return {"title": info.title, "author": info.author,
            "page_count": info.page_count, "source_path": info.source_path}


def _processed_dict(p: ProcessedDoc) -> dict:
    from collections import defaultdict
    grouped: dict[str, list] = defaultdict(list)
    for s in p.skipped:
        grouped[s.reason].append(s.to_dict())
    return {
        "info": _info_dict(p.info),
        "intro_text": p.intro_text,
        "chunks": [{"index": c.index, "text": c.text, "page_start": c.page_start,
                    "page_end": c.page_end, "boundary": c.boundary} for c in p.chunks],
        "skipped_by_reason": dict(grouped),
        "skipped_count": len(p.skipped),
        "flagged": [s.to_dict() for s in p.flagged],
    }


