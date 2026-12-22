"""Local web UI server (binds 127.0.0.1 only).

Audio safety: synthesised audio exists only as in-memory float32 arrays and
in-memory WAV bytes sent over a localhost WebSocket. Nothing audio-related
is ever written to disk (see tests/test_no_audio_files.py).
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import os
import re
import threading
import time
import uuid
import wave
from pathlib import Path

import logging

import numpy as np
from fastapi import FastAPI, File, Form, Response, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from .blocks import Chunk
from .cleaner import CleanerConfig, load_config
from .pipeline import DocumentPipeline, ProcessedDoc
from .player import apply_speed, normalize_loudness, resample_linear
from .application.voice_resolution import resolve_voice
from .tts import EngineUnavailable, get_engine, resolve_engine
from .voices import (VoiceValidationError, create_profile, delete_profile,
                     export_profile, get_profile, import_profile, list_profiles)

log = logging.getLogger("tts_doc_reader.play")
STATIC_DIR = Path(__file__).parent / "static"
SESSIONS: dict[str, dict] = {}


def profiles_dir() -> Path:
    env = os.environ.get("TTS_DOC_READER_PROFILES")
    p = Path(env) if env else Path.home() / ".local" / "share" / "tts-doc-reader" / "profiles"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _doc_key(session: dict) -> str:
    raw = session.get("doc_key") or session.get("name", "doc")
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def load_profile(session: dict) -> dict:
    f = profiles_dir() / f"{_doc_key(session)}.json"
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"restored_fingerprints": [], "always_skip_patterns": []}


def save_profile(session: dict, profile: dict):
    (profiles_dir() / f"{_doc_key(session)}.json").write_text(
        json.dumps(profile, indent=2), encoding="utf-8")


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


def wav_bytes(pcm: np.ndarray, sr: int) -> bytes:
    buf = io.BytesIO()
    ints = np.clip(pcm * 32767, -32768, 32767).astype(np.int16)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(ints.tobytes())
    return buf.getvalue()


class OpenPathReq(BaseModel):
    path: str


class ProcessReq(BaseModel):
    session_id: str
    config: dict = {}
    read_title_and_author: bool = False


class ProfileReq(BaseModel):
    session_id: str
    fingerprint: str = ""
    pattern: str = ""


class PreviewReq(BaseModel):
    engine: str
    voice: str = ""
    text: str = ""


_PREVIEW_ENGINES: dict = {}
_PREVIEW_LOCK = threading.Lock()


def _preview_engine(engine_id: str):
    """Shared, lazily-loaded engines for one-shot voice previews."""
    with _PREVIEW_LOCK:
        engine = _PREVIEW_ENGINES.get(engine_id)
        if engine is None:
            engine = get_engine(engine_id)
            engine.load({})
            _PREVIEW_ENGINES[engine_id] = engine
        return engine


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
    profile = load_profile(session)
    cfg.restored_fingerprints = set(profile.get("restored_fingerprints", []))
    cfg.extra_full_line_patterns = list(profile.get("always_skip_patterns", []))
    for k, v in (overrides or {}).items():
        if hasattr(cfg, k) and isinstance(v, (bool, str, float, int)):
            setattr(cfg, k, v)
    return cfg


def create_app() -> FastAPI:
    app = FastAPI(title="TTS-DOC-reader")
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
        prof = load_profile(s)
        if req.fingerprint and req.fingerprint not in prof["restored_fingerprints"]:
            prof["restored_fingerprints"].append(req.fingerprint)
        save_profile(s, prof)
        return {"ok": True, "profile": prof}

    @app.post("/api/profile/always-skip")
    def profile_always_skip(req: ProfileReq):
        s = SESSIONS.get(req.session_id)
        if not s:
            return JSONResponse({"error": "unknown session"}, status_code=404)
        prof = load_profile(s)
        pat = req.pattern
        try:
            re.compile(pat)
        except re.error:
            pat = re.escape(pat)
        if pat and pat not in prof["always_skip_patterns"]:
            prof["always_skip_patterns"].append(pat)
        save_profile(s, prof)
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
        """Synthesize a short preview line with the requested engine/voice.

        Audio is generated in memory and returned as WAV bytes — never saved.
        Pocket predefined presets surface their gated-repo requirement as a
        503 instead of silently substituting another voice."""
        engine_id = (req.engine or "").strip()
        if engine_id not in ("junco", "pocket", "kokoro", "fake"):
            return JSONResponse(
                {"error": f"Preview not available for engine '{engine_id}' "
                          "(system voices preview in the reader)."}, status_code=400)
        text = (req.text or "Hello. This is a preview of the voice you selected.").strip()[:300]
        if not text:
            return JSONResponse({"error": "Preview text is empty."}, status_code=400)

        def _lookup(pid):
            try:
                return get_profile(pid)
            except Exception:
                return None

        effective = resolve_voice(engine_id=engine_id, requested=req.voice, profile_lookup=_lookup)
        try:
            engine = _preview_engine(engine_id)
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=503)
        warnings = list(getattr(engine, "load_warnings", []) or [])
        if engine_id == "pocket" and warnings and not effective.is_clone_sample:
            return JSONResponse({"error": warnings[0]}, status_code=503)
        if engine_id == "pocket" and effective.is_clone_sample and effective.voice_arg:
            engine.prime_voice(effective.voice_arg)
        try:
            pieces = list(engine.synthesize_iter(text, voice=effective.voice_arg, speed=1.0))
        except Exception as exc:
            return JSONResponse({"error": f"Preview failed: {str(exc)[:300]}"}, status_code=503)
        pcm = np.concatenate(pieces) if pieces else np.empty(0, dtype=np.float32)
        if pcm.size == 0:
            return JSONResponse({"error": "Preview produced no audio."}, status_code=503)
        pcm = normalize_loudness(resample_linear(pcm, engine.sample_rate, 44100))
        return Response(content=wav_bytes(pcm, 44100), media_type="audio/wav")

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
            if engine_id == "system":
                result = await _play_system(websocket, chunks, current_start, control_q)
            else:
                # Prime cloned voices off the event loop so one-time voice
                # encoding cost doesn't pollute first-chunk RTF timing.
                if engine_id == "pocket" and effective.is_clone_sample and effective.voice_arg:
                    await asyncio.to_thread(engine.prime_voice, effective.voice_arg)
                result = await _play_audio(websocket, engine, chunks, current_start,
                                           effective.voice_arg, speed, control_q, session)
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


async def _play_system(websocket, chunks, start, control_q):
    i = start
    while i < len(chunks):
        # drain control messages without blocking long
        while not control_q.empty():
            msg = control_q.get_nowait()
            if msg.get("action") == "stop":
                return {}
            if msg.get("action") == "seek":
                return {"seek": int(msg.get("index", i))}
        c = chunks[i]
        await websocket.send_json({"type": "text_chunk", "index": c.index, "text": c.text,
                                   "page": c.page_start, "boundary": c.boundary})
        await asyncio.sleep(0.05)
        i += 1
    await websocket.send_json({"type": "done", "stats": {"chunks_played": len(chunks) - start}})
    return {}


async def _play_audio(websocket, engine, chunks, start, voice, speed, control_q, session):
    loop = asyncio.get_running_loop()
    token_holder: dict = {}

    class _Tok:
        def __init__(self):
            self.ev = threading.Event()
        def cancel(self): self.ev.set()
        @property
        def cancelled(self): return self.ev.is_set()
        def check(self):
            if self.ev.is_set(): raise InterruptedError("cancelled")

    token = _Tok()
    token_holder["t"] = token
    aq: asyncio.Queue = asyncio.Queue(maxsize=3)
    stats = {"synth": 0.0, "audio": 0.0, "played": 0, "chunks": 0}
    rtf_flags: list = []

    def _put_poll(item) -> bool:
        fut = asyncio.run_coroutine_threadsafe(aq.put(item), loop)
        while not token.cancelled:
            try:
                fut.result(timeout=0.25)
                return True
            except TimeoutError:
                continue
            except Exception:
                return False
        fut.cancel()
        return False

    def _put_force(item, seconds: float = 2.0) -> bool:
        """Put even when cancelled (end-of-stream sentinel) — bounded wait."""
        fut = asyncio.run_coroutine_threadsafe(aq.put(item), loop)
        deadline = time.perf_counter() + seconds
        while time.perf_counter() < deadline:
            try:
                fut.result(timeout=0.25)
                return True
            except TimeoutError:
                continue
            except Exception:
                return False
        fut.cancel()
        return False

    def producer(from_index: int):
        for c in chunks[from_index:]:
            if token.cancelled:
                break
            t0 = time.perf_counter()
            try:
                accepts_speed = engine.id in ("junco", "kokoro")
                pieces = list(engine.synthesize_iter(
                    c.text, voice=voice, speed=speed if accepts_speed else 1.0, token=token))
            except InterruptedError:
                break
            except Exception as exc:
                _put_poll({"type": "error", "message": str(exc)})
                break
            dt = time.perf_counter() - t0
            pcm = np.concatenate(pieces) if pieces else np.empty(0, dtype=np.float32)
            pcm = resample_linear(pcm, engine.sample_rate, 44100)
            if engine.id not in ("junco", "kokoro"):
                pcm = apply_speed(pcm, 44100, speed)
            pcm = normalize_loudness(pcm)
            dur = len(pcm) / 44100
            stats["synth"] += dt; stats["audio"] += dur; stats["chunks"] += 1
            # Sustained-RTF gate: never switch engines on a single chunk's
            # spike (e.g. first-chunk voice encoding). Require >=5 chunks
            # and >=10s of audio before cumulative RTF can trigger.
            if (engine.id != "junco" and not rtf_flags and stats["chunks"] >= 5
                    and stats["audio"] >= 10.0 and stats["synth"] / stats["audio"] > 1.0):
                rtf_flags.append((c.index, stats["synth"] / stats["audio"]))
            item = {"type": "audio", "index": c.index, "text": c.text,
                    "page": c.page_start, "boundary": c.boundary, "wav": wav_bytes(pcm, 44100)}
            if not _put_poll(item):
                break
        _put_force(None)  # always sentinel: consumer must never wait forever

    th = threading.Thread(target=producer, args=(start,), daemon=True)
    th.start()
    seek_target = None
    outcome: dict | None = None  # explicit result for stop / RTF-switch exits
    try:
        while True:
            # poll control messages between chunks (pause is client-side via
            # AudioContext.suspend; server backpressure follows automatically)
            while not control_q.empty():
                msg = control_q.get_nowait()
                if msg.get("action") == "stop":
                    outcome = {}
                    token.cancel()
                    break
                if msg.get("action") == "seek":
                    seek_target = int(msg.get("index", start))
                    log.info("[play] seek received -> %s", seek_target)
                    token.cancel()
            if outcome is not None:
                break
            try:
                item = await asyncio.wait_for(aq.get(), timeout=0.2)
            except asyncio.TimeoutError:
                if token.cancelled:  # producer may have exited without items
                    break
                continue
            if item is None:
                break
            if token.cancelled:
                break
            stats["played"] += 1
            try:
                if item.get("type") == "error":
                    await websocket.send_json(item)
                    break
                await websocket.send_json({"type": "chunk", "index": item["index"], "text": item["text"],
                                           "page": item["page"], "boundary": item["boundary"]})
                await websocket.send_bytes(item["wav"])
            except Exception:
                outcome = {}  # client disconnected (e.g. seek via reconnect)
                break
            if rtf_flags and engine.id != "junco":
                idx, rtf = rtf_flags[0]
                try:
                    await websocket.send_json({
                        "type": "notice",
                        "message": f"Slow engine (RTF {rtf:.2f} > 1.0): switching to lite Junco engine."})
                except Exception:
                    pass
                outcome = {"seek": idx if idx >= 0 else start, "engine": "junco"}
                token.cancel()
                break
    finally:
        token.cancel()
    await asyncio.to_thread(th.join, 10)  # never block the event loop on join
    if outcome is not None:
        return outcome
    if seek_target is not None:
        return {"seek": seek_target, "engine": engine.id}
    rtf = stats["synth"] / stats["audio"] if stats["audio"] else 0.0
    try:
        await websocket.send_json({"type": "done", "stats": {
            "chunks_played": stats["played"], "rtf": round(rtf, 3)}})
    except Exception:
        pass
    return {}
