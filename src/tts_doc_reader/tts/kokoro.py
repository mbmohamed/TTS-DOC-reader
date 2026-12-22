"""Kokoro-82M ONNX adapter ("preset voices" tier, VB-3).

Driven adapter behind the TtsEngine port. Uses the `kokoro-onnx` package
(ONNX Runtime, no PyTorch) with local model+voices files:
  pip install "tts-doc-reader[kokoro]"
  python scripts/download_models.py --kokoro --approve-download
Files land in ~/.cache/tts-doc-reader/kokoro/ (or KOKORO_MODEL/KOKORO_VOICES).
Only in-memory audio arrays are produced — never written to disk.
English presets only (project scope); catalogue follows the Voicebox
Kokoro voice table (ids/display names/genders).
"""
from __future__ import annotations

import os
import threading
from collections.abc import Iterator
from pathlib import Path

import numpy as np

from .base import CancelToken, EngineUnavailable, TtsEngine, as_float32

# English preset catalogue (id, display name, gender). Voice vectors ship in
# the kokoro voices file; this is the selectable English subset (VB-3).
ENGLISH_PRESETS: list[tuple[str, str, str]] = [
    ("af_alloy", "Alloy", "female"), ("af_aoede", "Aoede", "female"),
    ("af_bella", "Bella", "female"), ("af_heart", "Heart", "female"),
    ("af_jessica", "Jessica", "female"), ("af_kore", "Kore", "female"),
    ("af_nicole", "Nicole", "female"), ("af_nova", "Nova", "female"),
    ("af_river", "River", "female"), ("af_sarah", "Sarah", "female"),
    ("af_sky", "Sky", "female"),
    ("am_adam", "Adam", "male"), ("am_echo", "Echo", "male"),
    ("am_eric", "Eric", "male"), ("am_fenrir", "Fenrir", "male"),
    ("am_liam", "Liam", "male"), ("am_michael", "Michael", "male"),
    ("am_onyx", "Onyx", "male"), ("am_puck", "Puck", "male"),
    ("am_santa", "Santa", "male"),
    ("bf_alice", "Alice", "female"), ("bf_emma", "Emma", "female"),
    ("bf_isabella", "Isabella", "female"), ("bf_lily", "Lily", "female"),
    ("bm_daniel", "Daniel", "male"), ("bm_fable", "Fable", "male"),
    ("bm_george", "George", "male"), ("bm_lewis", "Lewis", "male"),
]
MODEL_FILENAMES = ("kokoro-v1.0.int8.onnx", "kokoro-v1.0.onnx", "kokoro-v1.0.fp16.onnx")
VOICES_FILENAME = "voices-v1.0.bin"


def kokoro_presets() -> list[dict]:
    return [{"id": vid, "label": label, "gender": gender, "language": "en"}
            for vid, label, gender in ENGLISH_PRESETS]


def kokoro_cache_dir() -> Path:
    return Path.home() / ".cache" / "tts-doc-reader" / "kokoro"


def kokoro_files_available() -> bool:
    """True when model + voices files are present (no model load)."""
    return _find(MODEL_FILENAMES, "KOKORO_MODEL") is not None and \
        _find((VOICES_FILENAME,), "KOKORO_VOICES") is not None


def _find(names: tuple[str, ...], env: str) -> Path | None:
    if os.environ.get(env):
        return Path(os.environ[env])
    for name in names:
        cand = kokoro_cache_dir() / name
        if cand.exists():
            return cand
    return None


class KokoroEngine(TtsEngine):
    id = "kokoro"
    display_name = "Kokoro-82M ONNX (presets)"
    licence = "Apache-2.0 (hexgrad/Kokoro-82M)"
    voices = [vid for vid, _, _ in ENGLISH_PRESETS]

    def load(self, opts: dict | None = None) -> None:
        super().load(opts)
        self._lock = threading.Lock()
        try:
            from kokoro_onnx import Kokoro
        except ImportError as exc:
            raise EngineUnavailable(
                "kokoro-onnx not installed. Run: pip install \"tts-doc-reader[kokoro]\" "
                "and download the model once: "
                "python scripts/download_models.py --kokoro --approve-download") from exc
        model = _find(MODEL_FILENAMES, "KOKORO_MODEL")
        voices_file = _find((VOICES_FILENAME,), "KOKORO_VOICES")
        if not model or not voices_file:
            raise EngineUnavailable(
                "Kokoro model/voices files not found. Run once: "
                "python scripts/download_models.py --kokoro --approve-download "
                "(or set KOKORO_MODEL / KOKORO_VOICES).")
        self._tts = Kokoro(str(model), str(voices_file))
        # Intersect the voices file with our English catalogue when possible.
        try:
            available = {str(v) for v in self._tts.get_voices()}
        except Exception:
            available = set()
        catalogue = [vid for vid, _, _ in ENGLISH_PRESETS]
        self.voices = [v for v in catalogue if not available or v in available] or catalogue
        self.sample_rate = 24000
        default_voice = "af_heart" if "af_heart" in self.voices else self.voices[0]
        _ = as_float32(self._tts.create("Ready.", voice=default_voice, speed=1.0, lang="en-us")[0])

    def synthesize_iter(self, text: str, *, voice: str | None = None,
                        speed: float = 1.0, token: CancelToken | None = None) -> Iterator[np.ndarray]:
        with self._lock:
            yield from self._synthesize_locked(text, voice=voice, speed=speed, token=token)

    def _synthesize_locked(self, text: str, *, voice: str | None = None,
                           speed: float = 1.0, token: CancelToken | None = None) -> Iterator[np.ndarray]:
        if not hasattr(self, "_tts") or self._tts is None:
            raise EngineUnavailable("KokoroEngine.load() not called")
        if token:
            token.check()
        chosen = voice or self.voices[0]
        if chosen not in self.voices:
            raise EngineUnavailable(
                f"Unknown Kokoro voice '{chosen}'. Available: {', '.join(self.voices)}")
        lang = "en-gb" if chosen.startswith("b") else "en-us"
        samples, sr = self._tts.create(text, voice=chosen, speed=float(speed), lang=lang)
        self.sample_rate = int(sr)
        arr = as_float32(samples)
        if arr.size:
            yield arr

    def dispose(self) -> None:
        self._tts = None
