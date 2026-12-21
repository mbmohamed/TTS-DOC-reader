"""Fallback engines:
- `system` in the web UI is the browser's built-in speechSynthesis: the
  server sends chunk *text* only and the browser speaks it. No audio
  arrays exist server-side in that mode.
- Server-side `espeak` fallback speaks via the espeak-ng binary to the
  local audio device (never to a file) and yields no audio arrays.
"""
from __future__ import annotations

import shutil
import subprocess
from collections.abc import Iterator

import numpy as np

from .base import CancelToken, EngineUnavailable, TtsEngine


class SystemEngine(TtsEngine):
    id = "system"
    display_name = "System TTS (browser speechSynthesis / espeak-ng)"
    licence = "platform"
    sample_rate = 44100
    voices = ["default"]

    def load(self, opts: dict | None = None) -> None:
        super().load(opts)
        self._espeak = shutil.which("espeak-ng") or shutil.which("espeak")

    def synthesize_iter(self, text: str, *, voice: str | None = None,
                        speed: float = 1.0, token: CancelToken | None = None) -> Iterator[np.ndarray]:
        # Web UI intercepts engine=="system" before calling this. For CLI use,
        # speak to the local device directly; yield nothing (no audio buffers
        # are created, and nothing is written to disk).
        if token:
            token.check()
        if self._espeak:
            rate = int(175 * float(speed))
            subprocess.run([self._espeak, "-s", str(rate), "-v", "en"], input=text,
                           text=True, timeout=600, check=False)
            return
            yield np.empty(0, dtype=np.float32)  # pragma: no cover - unreachable
        raise EngineUnavailable(
            "No system TTS available (install espeak-ng, or use the web UI's "
            "browser speechSynthesis, or install the Junco engine).")


class FakeEngine(TtsEngine):
    """Deterministic in-memory engine for tests (sine blips, honours token)."""

    id = "fake"
    display_name = "Fake (tests)"
    licence = "MIT (project)"
    sample_rate = 24000
    voices = ["fake"]

    def __init__(self, delay: float = 0.0):
        self.delay = delay
        self.calls: list[str] = []

    def load(self, opts: dict | None = None) -> None:
        super().load(opts)

    def synthesize_iter(self, text: str, *, voice=None, speed=1.0, token=None):
        import time
        self.calls.append(text)
        if token:
            token.check()
        if self.delay:
            time.sleep(self.delay)
        if token:
            token.check()
        dur = max(0.05, len(text) / 400.0)
        t = np.arange(int(self.sample_rate * dur), dtype=np.float32) / self.sample_rate
        yield (0.1 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
