"""TTS engine interface (Python mirror of the spec's TypeScript interface):

    load(opts)                                  # includes warmup synthesis
    synthesize_iter(text, opts, token)          # yields float32 mono arrays
    dispose()

Engines NEVER see a file path for audio output: there is deliberately no
save()/write_wav() surface here. Callers must not call any underlying
library's save helper either (enforced by tests grepping this package).
"""
from __future__ import annotations

import os
import threading
from abc import ABC, abstractmethod
from collections.abc import Iterator

import numpy as np


class EngineUnavailable(RuntimeError):
    pass


class CancelToken:
    """Python analogue of AbortSignal: one token per playback generation."""

    def __init__(self):
        self._event = threading.Event()

    def cancel(self):
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def check(self):
        if self._event.is_set():
            raise InterruptedError("synthesis/playback cancelled")


def default_threads() -> int:
    try:
        cores = len(os.sched_getaffinity(0))
    except Exception:
        cores = os.cpu_count() or 1
    return max(1, min(4, cores - 1)) if cores > 1 else 1


class TtsEngine(ABC):
    id: str = "base"
    display_name: str = "Base"
    licence: str = ""
    sample_rate: int = 24000
    voices: list[str] = []

    def load(self, opts: dict | None = None) -> None:
        """Load model + warm up with a throwaway in-memory synthesis."""
        self._opts = opts or {}

    @abstractmethod
    def synthesize_iter(self, text: str, *, voice: str | None = None,
                        speed: float = 1.0, token: CancelToken | None = None) -> Iterator[np.ndarray]:
        """Yield float32 mono chunks (engine sample rate) for one text chunk."""
        raise NotImplementedError

    def dispose(self) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.dispose()


def as_float32(audio) -> np.ndarray:
    arr = np.asarray(audio)
    if arr.dtype == np.int16:
        arr = arr.astype(np.float32) / 32768.0
    elif arr.dtype != np.float32:
        arr = arr.astype(np.float32)
    return arr.reshape(-1)
