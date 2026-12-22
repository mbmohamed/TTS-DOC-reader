"""Voice profile domain model + sample validation (no storage I/O tools
beyond the shared location convention in `voices_root`).

A voice profile is user-supplied reference audio (a sample recording) plus
metadata — the only audio this project ever stores, and it is the *user's
own recording*, never synthesized book audio (see llm_handoff.md §2.1).
Persistence lives in adapters/persistence/voice_store.py.
"""
from __future__ import annotations

import io
import os
import re
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .player import resample_linear

SAMPLE_RATE = 24000
MIN_SAMPLE_SECONDS = 3.0
MAX_SAMPLE_SECONDS = 30.0
MAX_SAMPLE_BYTES = 25 * 1024 * 1024
_ID_RE = re.compile(r"^[0-9a-f]{32}$")


class VoiceValidationError(ValueError):
    pass


def voices_root() -> Path:
    env = os.environ.get("TTS_DOC_READER_VOICES")
    root = Path(env) if env else Path.home() / ".local" / "share" / "tts-doc-reader" / "voices"
    root.mkdir(parents=True, exist_ok=True)
    return root


def check_profile_id(profile_id: str) -> str:
    """Profile ids are uuid4 hex — the only accepted path component."""
    if not _ID_RE.match(profile_id or ""):
        raise VoiceValidationError("Invalid voice profile id.")
    return profile_id


def normalize_sample_wav(data: bytes) -> tuple[bytes, float]:
    """Validate + normalize a WAV upload to 24 kHz mono PCM16.

    Returns (normalized_wav_bytes, duration_seconds).
    Raises VoiceValidationError with a user-facing message."""
    if len(data) > MAX_SAMPLE_BYTES:
        raise VoiceValidationError("Sample file too large (max 25 MB).")
    if len(data) < 44 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise VoiceValidationError("Sample must be a WAV file (.wav).")
    try:
        with wave.open(io.BytesIO(data), "rb") as wf:
            channels, width, rate, frames = wf.getnchannels(), wf.getsampwidth(), wf.getframerate(), wf.getnframes()
            raw = wf.readframes(frames)
    except (wave.Error, EOFError) as exc:
        raise VoiceValidationError(f"Could not read WAV sample: {exc}") from exc
    if rate <= 0 or frames <= 0:
        raise VoiceValidationError("Sample audio is empty or invalid.")
    duration = frames / rate
    if duration < MIN_SAMPLE_SECONDS:
        raise VoiceValidationError(
            f"Sample too short ({duration:.1f}s). Record at least {MIN_SAMPLE_SECONDS:.0f} seconds of speech.")
    if duration > MAX_SAMPLE_SECONDS:
        raise VoiceValidationError(
            f"Sample too long ({duration:.1f}s). Keep it under {MAX_SAMPLE_SECONDS:.0f} seconds.")
    dtype = {1: np.uint8, 2: np.int16, 4: np.int32}.get(width)
    if dtype is None:
        raise VoiceValidationError("Unsupported WAV bit depth (use 8/16/32-bit PCM).")
    audio = np.frombuffer(raw, dtype=dtype).astype(np.float32)
    if width == 1:
        audio = (audio - 128.0) / 128.0
    elif width == 2:
        audio = audio / 32768.0
    else:
        audio = audio / 2147483648.0
    if channels > 1:
        audio = audio.reshape(-1, channels).mean(axis=1)
    audio = resample_linear(audio, rate, SAMPLE_RATE)
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    if peak < 1e-4:
        raise VoiceValidationError("Sample appears silent — record speech at a normal volume.")
    if peak > 0.99:
        audio = audio * np.float32(0.99 / peak)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(SAMPLE_RATE)
        out.writeframes(np.clip(audio * 32767, -32768, 32767).astype(np.int16).tobytes())
    return buf.getvalue(), round(duration, 2)


@dataclass
class VoiceProfile:
    id: str
    name: str
    description: str = ""
    language: str = "en"
    duration_seconds: float = 0.0
    sample_rate: int = SAMPLE_RATE
    source: str = "upload"  # upload | recording | import
    created_at: str = ""
    sample_filename: str = "sample.wav"

    @property
    def sample_path(self) -> Path:
        return voices_root() / self.id / self.sample_filename

    def to_dict(self) -> dict:
        return {
            "id": self.id, "name": self.name, "description": self.description,
            "language": self.language, "duration_seconds": self.duration_seconds,
            "sample_rate": self.sample_rate, "source": self.source,
            "created_at": self.created_at, "clone_supported": True,
        }

    def to_json_file(self) -> dict:
        return {k: v for k, v in self.to_dict().items() if k != "clone_supported"}
