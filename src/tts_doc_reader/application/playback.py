"""Playback application service (hexagonal).

Orchestrates producer/consumer streaming synthesis for one playback
generation. Depends on ports only:
- `TtsEngine` (driven adapter) for synthesis,
- `PlaybackSink` for transport output (implemented by the HTTP adapter
  over a WebSocket; a CLI/service could implement it differently),
- a WAV encoder callable for framing audio bytes.

No FastAPI (or any framework) types appear here.
"""
from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections.abc import Callable
from typing import Protocol

import numpy as np

from ..blocks import Chunk
from ..player import apply_speed, normalize_loudness, resample_linear
from ..tts.base import TtsEngine

log = logging.getLogger("tts_doc_reader.play")
OUTPUT_SR = 44100


class PlaybackSink(Protocol):
    async def send_json(self, data: dict) -> None: ...
    async def send_bytes(self, data: bytes) -> None: ...


class PlaybackService:
    def __init__(self, wav_encoder: Callable[[np.ndarray, int], bytes]):
        self._wav = wav_encoder

    async def play_system(self, sink: PlaybackSink, chunks: list[Chunk], start: int,
                          control_q: asyncio.Queue) -> dict:
        """Text-only mode: the client speaks via its platform TTS."""
        i = start
        while i < len(chunks):
            while not control_q.empty():
                msg = control_q.get_nowait()
                if msg.get("action") == "stop":
                    return {}
                if msg.get("action") == "seek":
                    return {"seek": int(msg.get("index", i))}
            c = chunks[i]
            try:
                await sink.send_json({"type": "text_chunk", "index": c.index, "text": c.text,
                                      "page": c.page_start, "boundary": c.boundary})
            except Exception:
                return {}
            await asyncio.sleep(0.05)
            i += 1
        try:
            await sink.send_json({"type": "done", "stats": {"chunks_played": len(chunks) - start}})
        except Exception:
            pass
        return {}

    async def play_audio(self, sink: PlaybackSink, engine: TtsEngine, chunks: list[Chunk],
                         start: int, voice: str | None, speed: float,
                         control_q: asyncio.Queue) -> dict:
        loop = asyncio.get_running_loop()

        class _Tok:
            def __init__(self):
                self.ev = threading.Event()
            def cancel(self): self.ev.set()
            @property
            def cancelled(self): return self.ev.is_set()
            def check(self):
                if self.ev.is_set(): raise InterruptedError("cancelled")

        token = _Tok()
        aq: asyncio.Queue = asyncio.Queue(maxsize=3)  # prefetch 2–3 ahead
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
                pcm = resample_linear(pcm, engine.sample_rate, OUTPUT_SR)
                if engine.id not in ("junco", "kokoro"):
                    pcm = apply_speed(pcm, OUTPUT_SR, speed)
                pcm = normalize_loudness(pcm)
                dur = len(pcm) / OUTPUT_SR
                stats["synth"] += dt; stats["audio"] += dur; stats["chunks"] += 1
                # Sustained-RTF gate: never switch engines on a single chunk's
                # spike (e.g. first-chunk voice encoding). Require >=5 chunks
                # and >=10s of audio before cumulative RTF can trigger.
                if (engine.id != "junco" and not rtf_flags and stats["chunks"] >= 5
                        and stats["audio"] >= 10.0 and stats["synth"] / stats["audio"] > 1.0):
                    rtf_flags.append((c.index, stats["synth"] / stats["audio"]))
                item = {"type": "audio", "index": c.index, "text": c.text,
                        "page": c.page_start, "boundary": c.boundary, "wav": self._wav(pcm, OUTPUT_SR)}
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
                        await sink.send_json(item)
                        break
                    await sink.send_json({"type": "chunk", "index": item["index"], "text": item["text"],
                                          "page": item["page"], "boundary": item["boundary"]})
                    await sink.send_bytes(item["wav"])
                except Exception:
                    outcome = {}  # client disconnected (e.g. seek via reconnect)
                    break
                if rtf_flags and engine.id != "junco":
                    idx, rtf = rtf_flags[0]
                    try:
                        await sink.send_json({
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
            await sink.send_json({"type": "done", "stats": {
                "chunks_played": stats["played"], "rtf": round(rtf, 3)}})
        except Exception:
            pass
        return {}
