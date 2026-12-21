"""Streaming player: producer/consumer queue.

A worker thread synthesises chunks ahead (prefetch 2-3) while the consumer
plays the current one. Buffers live only in memory and are dropped after
playback. Pause/seek/skip cancel via a per-generation CancelToken and drop
the queue. Handles per-engine sample rates (resample), per-chunk loudness
normalisation, speed (resample ratio) and controlled inter-chunk silence.
"""
from __future__ import annotations

import queue
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass

import numpy as np

from .blocks import Chunk
from .tts.base import CancelToken, TtsEngine

BOUNDARY_SILENCE_MS = {"sentence": 40, "paragraph": 250, "heading": 500}


class SlowEngineError(RuntimeError):
    """RTF > 1.0: caller should retry the chunk with the lite engine."""

    def __init__(self, chunk: Chunk, rtf: float):
        super().__init__(f"engine RTF {rtf:.2f} > 1.0 at chunk {chunk.index}")
        self.chunk = chunk
        self.rtf = rtf


@dataclass
class PlayStats:
    chunks_played: int = 0
    audio_seconds: float = 0.0
    synth_seconds: float = 0.0

    @property
    def rtf(self) -> float:
        return self.synth_seconds / self.audio_seconds if self.audio_seconds else 0.0


def resample_linear(x: np.ndarray, src_sr: int, dst_sr: int) -> np.ndarray:
    if src_sr == dst_sr or x.size == 0:
        return x.astype(np.float32, copy=False)
    n_out = max(1, int(round(len(x) * dst_sr / src_sr)))
    xp = np.linspace(0, len(x) - 1, len(x))
    xq = np.linspace(0, len(x) - 1, n_out)
    return np.interp(xq, xp, x).astype(np.float32)


def normalize_loudness(x: np.ndarray, target_rms_db: float = -20.0, peak: float = 0.89) -> np.ndarray:
    if x.size == 0:
        return x
    rms = float(np.sqrt(np.mean(x.astype(np.float64) ** 2)))
    if rms <= 1e-9:
        return x
    gain = (10 ** (target_rms_db / 20.0)) / rms
    y = x * np.float32(gain)
    m = float(np.max(np.abs(y))) if y.size else 0.0
    if m > peak:
        y = y * np.float32(peak / m)
    return y.astype(np.float32)


def silence_ms(ms: float, sr: int) -> np.ndarray:
    return np.zeros(max(0, int(sr * ms / 1000.0)), dtype=np.float32)


def apply_speed(x: np.ndarray, sr: int, speed: float) -> np.ndarray:
    if speed == 1.0:
        return x
    # resample to sr*speed then play at sr -> duration scales by 1/speed
    return resample_linear(x, sr, max(1, int(round(sr * speed))))


class StreamingPlayer:
    def __init__(self, engine: TtsEngine, *, output_sr: int = 44100, prefetch: int = 3,
                 backend: Callable[[np.ndarray, int], None] | None = None,
                 on_chunk_start: Callable[[Chunk], None] | None = None,
                 on_event: Callable[[str], None] | None = None,
                 auto_fallback_rtf: float = 1.0):
        self.engine = engine
        self.output_sr = output_sr
        self.prefetch = prefetch
        self.backend = backend or (lambda pcm, sr: None)  # discard by default
        self.on_chunk_start = on_chunk_start
        self.on_event = on_event
        self.auto_fallback_rtf = auto_fallback_rtf
        self._token: CancelToken | None = None
        self._seek_index: int | None = None
        self.stats = PlayStats()

    def cancel(self):
        if self._token:
            self._token.cancel()

    def seek(self, index: int):
        self._seek_index = index
        self.cancel()

    def play(self, chunks: list[Chunk], *, start_index: int = 0, voice: str | None = None,
             speed: float = 1.0) -> PlayStats:
        """Play from start_index. Returns when done, cancelled, or seeked.

        If seek() was called, `self._seek_index` holds the new index and the
        caller may call play() again from there (UI loop does this).
        """
        idx = self._seek_index if self._seek_index is not None else start_index
        self._seek_index = None
        token = CancelToken()
        self._token = token
        q: queue.Queue = queue.Queue(maxsize=self.prefetch)
        errors: list[BaseException] = []
        synth_time = [0.0]
        audio_time = [0.0]
        slow: list[tuple[Chunk, float]] = []

        def producer():
            try:
                for chunk in chunks[idx:]:
                    if token.cancelled:
                        break
                    t0 = time.perf_counter()
                    pieces = list(self.engine.synthesize_iter(
                        chunk.text, voice=voice, speed=1.0, token=token))
                    dt = time.perf_counter() - t0
                    synth_time[0] += dt
                    if token.cancelled:
                        break
                    pcm = np.concatenate(pieces) if pieces else np.empty(0, dtype=np.float32)
                    pcm = resample_linear(pcm, self.engine.sample_rate, self.output_sr)
                    pcm = apply_speed(pcm, self.output_sr, speed)
                    pcm = normalize_loudness(pcm)
                    audio_time[0] += len(pcm) / self.output_sr
                    rtf = dt / max(1e-6, len(pcm) / self.output_sr * (1.0 / max(speed, 1e-6)))
                    if (self.auto_fallback_rtf and rtf > self.auto_fallback_rtf
                            and self.engine.id != "junco"):
                        slow.append((chunk, rtf))
                    gap = silence_ms(BOUNDARY_SILENCE_MS.get(chunk.boundary, 40), self.output_sr)
                    q.put((chunk, pcm, gap))
            except InterruptedError:
                pass
            except BaseException as exc:  # surfaced to consumer
                errors.append(exc)
            finally:
                q.put(None)

        th = threading.Thread(target=producer, daemon=True, name="tts-producer")
        th.start()
        played = 0
        try:
            while True:
                item = q.get()
                if item is None:
                    break
                if token.cancelled:
                    break
                chunk, pcm, gap = item
                if self.on_chunk_start:
                    self.on_chunk_start(chunk)
                self.backend(pcm, self.output_sr)
                played += 1
                if token.cancelled:
                    break
                if gap.size:
                    self.backend(gap, self.output_sr)
        finally:
            was_cancelled = token.cancelled
            token.cancel()
            th.join(timeout=10)
        self.stats = PlayStats(chunks_played=played, audio_seconds=audio_time[0],
                               synth_seconds=synth_time[0])
        if slow and not was_cancelled:
            raise SlowEngineError(slow[0][0], slow[0][1])
        if errors:
            raise errors[0]
        return self.stats
