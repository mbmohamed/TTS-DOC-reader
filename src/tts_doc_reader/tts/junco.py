"""Junco ONNX adapter via the `flockspeech` package (Apache-2.0).

Junco: encoder.onnx + decoder-int8.onnx + vocoder.onnx, 24 kHz mono,
~44 MB bundled in the pip package (one-time download at install time,
user-approved). We use ONLY its in-memory call/stream APIs — never
`save()` — so synthesised audio exists only as float32 arrays.
The GPL phonemizer dependency arrives as a separate pip package and is
isolated in tts.phonemizer.
"""
from __future__ import annotations

import threading
from collections.abc import Iterator

import numpy as np

from .base import CancelToken, EngineUnavailable, TtsEngine, as_float32, default_threads


class JuncoEngine(TtsEngine):
    id = "junco"
    display_name = "Junco (lite)"
    licence = "Apache-2.0 (code+weights); MIT (Vocos vocoder); GPL-3.0 separate phonemizer dep"
    voices = ["junco"]

    def load(self, opts: dict | None = None) -> None:
        super().load(opts)
        self._lock = threading.Lock()  # engine instance is shared across connections
        try:
            from flockspeech import Junco
        except ImportError as exc:
            raise EngineUnavailable(
                "flockspeech not installed. Run: pip install \"tts-doc-reader[junco]\" "
                "(one-time model download, user-approved).") from exc
        threads = int((opts or {}).get("threads") or default_threads())
        self._tts = Junco(threads=threads)
        sr = getattr(self._tts, "sample_rate", 24000)
        try:
            self.sample_rate = int(sr)
        except Exception:
            self.sample_rate = 24000
        # warmup: throwaway in-memory synthesis so first chunk is fast
        _ = as_float32(self._tts("Ready."))
        self._loaded = True

    def synthesize_iter(self, text: str, *, voice: str | None = None,
                        speed: float = 1.0, token: CancelToken | None = None) -> Iterator[np.ndarray]:
        with self._lock:
            yield from self._synthesize_locked(text, speed=speed, token=token)

    def _synthesize_locked(self, text: str, *, speed: float = 1.0,
                           token: CancelToken | None = None) -> Iterator[np.ndarray]:
        if not hasattr(self, "_tts") or self._tts is None:
            raise EngineUnavailable("JuncoEngine.load() not called")
        if token:
            token.check()
        stream = getattr(self._tts, "stream", None)
        if stream is not None:
            for piece in stream(text, speed=float(speed)):
                if token:
                    token.check()
                arr = as_float32(piece)
                if arr.size:
                    yield arr
        else:
            arr = as_float32(self._tts(text, speed=float(speed)))  # type: ignore[call-arg]
            if arr.size:
                yield arr

    def dispose(self) -> None:
        self._tts = None  # type: ignore[attr-defined]
