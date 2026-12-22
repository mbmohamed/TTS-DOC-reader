"""Voice preview application service.

Synthesizes a short preview line with a requested engine/voice and returns
44.1 kHz float32 PCM (the driving adapter frames it as WAV). Engines are
obtained through an injected factory port and cached for reuse; voice
selection goes through the shared voice-resolution service. No audio is
ever written to disk.
"""
from __future__ import annotations

import threading
from collections.abc import Callable

import numpy as np

from ..player import normalize_loudness, resample_linear
from ..tts.base import TtsEngine
from .voice_resolution import resolve_voice

OUTPUT_SR = 44100
PREVIEW_ENGINES = ("junco", "pocket", "kokoro", "fake")
DEFAULT_TEXT = "Hello. This is a preview of the voice you selected."


class PreviewError(Exception):
    def __init__(self, message: str, status: int = 503):
        super().__init__(message)
        self.status = status


class PreviewService:
    def __init__(self, engine_factory: Callable[[str], TtsEngine]):
        self._factory = engine_factory
        self._cache: dict[str, TtsEngine] = {}
        self._lock = threading.Lock()

    def _engine(self, engine_id: str) -> TtsEngine:
        with self._lock:
            engine = self._cache.get(engine_id)
            if engine is None:
                engine = self._factory(engine_id)
                engine.load({})
                self._cache[engine_id] = engine
            return engine

    def synthesize_preview(self, *, engine_id: str, requested_voice: str, text: str,
                           profile_lookup: Callable[[str], object | None]) -> tuple[np.ndarray, int]:
        engine_id = (engine_id or "").strip()
        if engine_id not in PREVIEW_ENGINES:
            raise PreviewError(
                f"Preview not available for engine '{engine_id}' "
                "(system voices preview in the reader).", status=400)
        text = (text or DEFAULT_TEXT).strip()[:300]
        if not text:
            raise PreviewError("Preview text is empty.", status=400)
        effective = resolve_voice(engine_id=engine_id, requested=requested_voice,
                                  profile_lookup=profile_lookup)
        try:
            engine = self._engine(engine_id)
        except Exception as exc:
            raise PreviewError(str(exc)) from exc
        warnings = list(getattr(engine, "load_warnings", []) or [])
        if engine_id == "pocket" and warnings and not effective.is_clone_sample:
            raise PreviewError(warnings[0])
        if engine_id == "pocket" and effective.is_clone_sample and effective.voice_arg:
            engine.prime_voice(effective.voice_arg)
        try:
            pieces = list(engine.synthesize_iter(text, voice=effective.voice_arg, speed=1.0))
        except Exception as exc:
            raise PreviewError(f"Preview failed: {str(exc)[:300]}") from exc
        pcm = np.concatenate(pieces) if pieces else np.empty(0, dtype=np.float32)
        if pcm.size == 0:
            raise PreviewError("Preview produced no audio.")
        pcm = normalize_loudness(resample_linear(pcm, engine.sample_rate, OUTPUT_SR))
        return pcm, OUTPUT_SR
