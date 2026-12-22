"""Composition root (hexagonal wiring).

The only place that knows concrete adapters for every port. build_app()
assembles: persistence stores -> application services -> HTTP adapter.
Entry points (cli serve, tests, tts_doc_reader.app shim) call build_app().
"""
from __future__ import annotations

import importlib.util

from fastapi import FastAPI

from .adapters.http.app import HttpDeps
from .adapters.http.app import create_app as _create_http_app
from .adapters.http.wav import wav_bytes
from .adapters.persistence.document_profiles import JsonDocumentProfileStore
from .adapters.persistence.voice_store import JsonVoiceProfileStore
from .application.playback import PlaybackService
from .application.preview import PreviewService
from .application.sessions import SessionStore
from .application.voice_catalog import build_voice_catalog
from .tts import get_engine, resolve_engine


def _can_import(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False


def voice_catalog() -> dict:
    """Assemble catalog inputs from adapters; shaping is the service's job."""
    from .tts.kokoro import kokoro_files_available, kokoro_presets
    from .tts.pocket import pocket_bundle_available, predefined_voices_from_bundle
    return build_voice_catalog(
        profiles=[p.to_dict() for p in JsonVoiceProfileStore().list_all()],
        pocket_predefined=predefined_voices_from_bundle(),
        kokoro_presets=kokoro_presets(),
        availability={
            "junco": _can_import("flockspeech"),
            "pocket": pocket_bundle_available(),
            "kokoro": _can_import("kokoro_onnx") and kokoro_files_available(),
            "system": True,
        },
    )


def build_app() -> FastAPI:
    deps = HttpDeps(
        sessions=SessionStore(JsonDocumentProfileStore()),
        catalog_provider=voice_catalog,
        preview_service=PreviewService(get_engine),
        playback_service=PlaybackService(wav_bytes),
        voice_store=JsonVoiceProfileStore(),
        resolve_engine_fn=resolve_engine,
    )
    return _create_http_app(deps)
