"""HTTP driving adapter: thin FastAPI controllers.

Controllers parse/validate requests, call application services
(sessions, preview, playback, voice catalog/resolution), and serialize
results. No business rules live here — see application/ and domain/.
Dependencies are injected by the composition root (main.py).
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from fastapi import FastAPI, File, Form, Response, UploadFile, WebSocket
from fastapi.responses import FileResponse, JSONResponse

from ...adapters.http.schemas import OpenPathReq, PreviewReq, ProcessReq, ProfileReq
from ...adapters.http.wav import wav_bytes
from ...adapters.http.websocket import WebSocketSink
from ...adapters.persistence.voice_store import JsonVoiceProfileStore
from ...application.playback import PlaybackService
from ...application.preview import PreviewError, PreviewService
from ...application.sessions import SessionStore
from ...application.voice_resolution import resolve_voice
from ...blocks import Chunk
from ...voice_profile import VoiceValidationError
from ...tts import EngineUnavailable

log = logging.getLogger("tts_doc_reader.play")
STATIC_DIR = Path(__file__).resolve().parents[2] / "static"


@dataclass
class HttpDeps:
    sessions: SessionStore
    catalog_provider: Callable[[], dict]
    preview_service: PreviewService
    playback_service: PlaybackService
    voice_store: JsonVoiceProfileStore
    resolve_engine_fn: Callable


def create_app(deps: HttpDeps) -> FastAPI:
    app = FastAPI(title="TTS-DOC-reader")
    sessions = deps.sessions
    preview_service = deps.preview_service
    playback_service = deps.playback_service
    voice_store = deps.voice_store
    catalog_provider = deps.catalog_provider
    resolve_engine_fn = deps.resolve_engine_fn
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
        return {"ok": True, "engines": catalog_provider()["engines"],
                "espeak_ng": shutil.which("espeak-ng") is not None}

    @app.get("/api/engines")
    def engines():
        """Engine + voice catalog for clients building a voice picker."""
        catalog = catalog_provider()
        return {"engines": catalog["engines"], "profiles": catalog["profiles"]}

    @app.post("/api/open-path")
    def open_path(req: OpenPathReq):
        p = Path(req.path).expanduser()
        if not p.exists():
            return JSONResponse({"error": f"no such file: {p}"}, status_code=404)
        s = sessions.create(str(p), p.name)
        return {"session_id": s.id, "info": _info_dict(s.info)}

    @app.post("/api/upload")
    async def upload(file: UploadFile = File(...)):
        data = await file.read()
        s = sessions.create(data, file.filename or "upload", doc_key_material=f"{file.filename or 'upload'}:{len(data)}")
        return {"session_id": s.id, "info": _info_dict(s.info)}

    @app.post("/api/process")
    def process(req: ProcessReq):
        s = sessions.get(req.session_id)
        if not s:
            return JSONResponse({"error": "unknown session"}, status_code=404)
        cfg = sessions.config_for(s, req.config)
        processed: ProcessedDoc = s.pipeline.collect(
            cfg, read_title_and_author=req.read_title_and_author)
        s.processed = processed
        return _processed_dict(processed)

    @app.post("/api/profile/restore")
    def profile_restore(req: ProfileReq):
        s = sessions.get(req.session_id)
        if not s:
            return JSONResponse({"error": "unknown session"}, status_code=404)
        prof = sessions.document_profile(s)
        if req.fingerprint and req.fingerprint not in prof["restored_fingerprints"]:
            prof["restored_fingerprints"].append(req.fingerprint)
        sessions.save_document_profile(s, prof)
        return {"ok": True, "profile": prof}

    @app.post("/api/profile/always-skip")
    def profile_always_skip(req: ProfileReq):
        s = sessions.get(req.session_id)
        if not s:
            return JSONResponse({"error": "unknown session"}, status_code=404)
        prof = sessions.document_profile(s)
        pat = req.pattern
        try:
            re.compile(pat)
        except re.error:
            pat = re.escape(pat)
        if pat and pat not in prof["always_skip_patterns"]:
            prof["always_skip_patterns"].append(pat)
        sessions.save_document_profile(s, prof)
        return {"ok": True, "profile": prof}

    # ---- voice profiles (VB-1) ----
    @app.get("/api/voices")
    def voices_list():
        return catalog_provider()

    @app.post("/api/voices")
    async def voices_create(file: UploadFile = File(...), name: str = Form(...),
                            description: str = Form("")):
        data = await file.read()
        try:
            profile = voice_store.create(name, description, data, source="upload")
        except VoiceValidationError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        return {"profile": profile.to_dict()}

    @app.post("/api/voices/preview")
    def voices_preview(req: PreviewReq):
        """Delegate to the preview application service; frame PCM as WAV."""
        def _lookup(pid):
            try:
                return voice_store.get(pid)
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
            profile = voice_store.import_zip(data)
        except VoiceValidationError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        return {"profile": profile.to_dict()}

    @app.get("/api/voices/{profile_id}")
    def voices_get(profile_id: str):
        try:
            return {"profile": voice_store.get(profile_id).to_dict()}
        except VoiceValidationError as exc:
            return JSONResponse({"error": str(exc)}, status_code=404)

    @app.delete("/api/voices/{profile_id}")
    def voices_delete(profile_id: str):
        try:
            voice_store.delete(profile_id)
        except VoiceValidationError as exc:
            return JSONResponse({"error": str(exc)}, status_code=404)
        return {"ok": True}

    @app.get("/api/voices/{profile_id}/sample")
    def voices_sample(profile_id: str):
        """The profile's (user-supplied) sample recording, for preview playback."""
        try:
            profile = voice_store.get(profile_id)
        except VoiceValidationError as exc:
            return JSONResponse({"error": str(exc)}, status_code=404)
        if not profile.sample_path.exists():
            return JSONResponse({"error": "Sample audio missing for this profile."}, status_code=404)
        return FileResponse(profile.sample_path, media_type="audio/wav")

    @app.get("/api/voices/{profile_id}/export")
    def voices_export(profile_id: str):
        try:
            data = voice_store.export_zip(profile_id)
            name = voice_store.get(profile_id).name
        except VoiceValidationError as exc:
            return JSONResponse({"error": str(exc)}, status_code=404)
        fname = re.sub(r"[^A-Za-z0-9_-]+", "-", name).strip("-") or "voice"
        return Response(content=data, media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{fname}-voice.zip"'})

    @app.websocket("/ws/play/{session_id}")
    async def play_ws(websocket: WebSocket, session_id: str):
        await websocket.accept()
        session = sessions.get(session_id)
        if not session or not session.processed:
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
        chunks: list[Chunk] = session.processed.chunks
        if session.processed.intro_text:
            chunks = [Chunk(text=session.processed.intro_text, boundary="heading", index=-1)] + chunks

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
            elif engine_id in session.engines:
                engine = session.engines[engine_id]
            else:
                try:
                    engine, events = resolve_engine_fn(engine_id)
                    engine_id = engine.id
                    session.engines[engine_id] = engine
                except EngineUnavailable as exc:
                    await websocket.send_json({"type": "error", "message": str(exc)})
                    break
            # --- voice resolution (application service, VB-2) ---
            def _lookup(pid):
                try:
                    return voice_store.get(pid)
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
                    engine, fb_events = resolve_engine_fn("junco")
                    events.extend(fb_events)
                    engine_id = engine.id
                    session.engines[engine_id] = engine
                    effective = resolve_voice(engine_id=engine_id, requested=voice, profile_lookup=_lookup)
                    events.extend(effective.notices)
                except EngineUnavailable as exc:
                    await websocket.send_json({"type": "error", "message": str(exc)})
                    break
            await websocket.send_json({"type": "meta", "has_intro": bool(session.processed.intro_text), "engine": engine_id,
                                        "sample_rate": getattr(engine, "sample_rate", 44100) if engine else 44100,
                                        "events": events, "total_chunks": len(chunks),
                                        "voice_profiles": [p.to_dict() for p in voice_store.list_all()],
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
    dist_dir = Path(__file__).resolve().parents[4] / "frontend" / "dist"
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
