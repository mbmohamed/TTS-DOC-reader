"""WAV framing for HTTP/WebSocket transport (in-memory only)."""
from __future__ import annotations

import io
import wave

import numpy as np


def wav_bytes(pcm: np.ndarray, sr: int) -> bytes:
    buf = io.BytesIO()
    ints = np.clip(pcm * 32767, -32768, 32767).astype(np.int16)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(ints.tobytes())
    return buf.getvalue()
