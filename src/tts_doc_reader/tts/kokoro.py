"""Optional Kokoro-82M ONNX tier via the `kokoro-onnx` package (lazy).

Not installed by default. Requires local model+voices files:
  pip install "tts-doc-reader[kokoro]"
  # plus kokoro-v1.0.onnx and voices-v1.0.bin under ~/.cache/tts-doc-reader/kokoro/
Only the in-memory create() API is used; audio is never written to disk.
"""
from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import numpy as np

from .base import CancelToken, EngineUnavailable, TtsEngine, as_float32


# English preset catalogue (id, display name, gender). Voice *vectors* ship
# in the kokoro voices file; this is the selectable English subset (VB-3).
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


def kokoro_presets() -> list[dict]:
    return [{"id": vid, "label": label, "gender": gender, "language": "en"}
            for vid, label, gender in ENGLISH_PRESETS]


def _find(name: str, env: str) -> Path | None:
    if os.environ.get(env):
        return Path(os.environ[env])
    cand = Path.home() / ".cache" / "tts-doc-reader" / "kokoro" / name
    return cand if cand.exists() else None


class KokoroEngine(TtsEngine):
    id = "kokoro"
    display_name = "Kokoro-82M ONNX (optional)"
    licence = "Apache-2.0 (hexgrad/Kokoro-82M)"
    voices = ["af_heart", "am_michael", "af_bella"]

    def load(self, opts: dict | None = None) -> None:
        super().load(opts)
        try:
            from kokoro_onnx import Kokoro
        except ImportError as exc:
            raise EngineUnavailable(
                "kokoro-onnx not installed. Run: pip install \"tts-doc-reader[kokoro]\" "
                "and place kokoro-v1.0.onnx + voices-v1.0.bin in "
                "~/.cache/tts-doc-reader/kokoro/ (or set KOKORO_MODEL/KOKORO_VOICES).") from exc
        model = _find("kokoro-v1.0.onnx", "KOKORO_MODEL")
        voices = _find("voices-v1.0.bin", "KOKORO_VOICES")
        if not model or not voices:
            raise EngineUnavailable("Kokoro model/voices files not found (see module docstring).")
        self._tts = Kokoro(str(model), str(voices))
        _ = as_float32(self._tts.create("Ready.", voice=self.voices[0], speed=1.0, lang="en-us")[0])

    def synthesize_iter(self, text: str, *, voice: str | None = None,
                        speed: float = 1.0, token: CancelToken | None = None) -> Iterator[np.ndarray]:
        if not hasattr(self, "_tts"):
            raise EngineUnavailable("KokoroEngine.load() not called")
        if token:
            token.check()
        samples, sr = self._tts.create(text, voice=voice or self.voices[0],
                                       speed=float(speed), lang="en-us")
        self.sample_rate = int(sr)
        arr = as_float32(samples)
        if arr.size:
            yield arr

    def dispose(self) -> None:
        self._tts = None
