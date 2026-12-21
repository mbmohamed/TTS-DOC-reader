"""Voice profile store (VB-1).

A voice profile is user-supplied reference audio (a sample recording) plus
metadata — the only audio this project ever stores, and it is the *user's
own recording*, never synthesized book audio (see llm_handoff.md §2.1).
Samples are validated and normalized to 24 kHz mono WAV on ingest so TTS
engines (Pocket cloning path) can consume them without extra dependencies.
Profiles live under ~/.local/share/tts-doc-reader/voices/<uuid>/ unless
TTS_DOC_READER_VOICES overrides the root (tests).
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import uuid
import wave
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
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


def _check_id(profile_id: str) -> str:
    if not _ID_RE.match(profile_id or ""):
        raise VoiceValidationError("Invalid voice profile id.")
    return profile_id


def _load_profile(profile_id: str) -> VoiceProfile:
    _check_id(profile_id)
    meta = voices_root() / profile_id / "profile.json"
    if not meta.exists():
        raise VoiceValidationError("Voice profile not found.")
    data = json.loads(meta.read_text(encoding="utf-8"))
    return VoiceProfile(**{k: data[k] for k in
                           ("id", "name", "description", "language", "duration_seconds",
                            "sample_rate", "source", "created_at", "sample_filename")
                           if k in data})


def list_profiles() -> list[VoiceProfile]:
    root = voices_root()
    profiles = []
    for child in sorted(root.iterdir(), key=lambda p: p.name):
        if child.is_dir() and _ID_RE.match(child.name):
            try:
                profiles.append(_load_profile(child.name))
            except Exception:
                continue
    return sorted(profiles, key=lambda p: (p.created_at, p.name))


def get_profile(profile_id: str) -> VoiceProfile:
    return _load_profile(profile_id)


def create_profile(name: str, description: str, sample_bytes: bytes, *, source: str = "upload") -> VoiceProfile:
    name = (name or "").strip()
    if not name:
        raise VoiceValidationError("Give the voice profile a name.")
    if len(name) > 80:
        raise VoiceValidationError("Voice profile name is too long (max 80 characters).")
    normalized, duration = normalize_sample_wav(sample_bytes)
    profile_id = uuid.uuid4().hex
    profile = VoiceProfile(
        id=profile_id, name=name, description=(description or "").strip()[:500],
        duration_seconds=duration, source=source,
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    folder = voices_root() / profile_id
    folder.mkdir(parents=True, exist_ok=False)
    (folder / profile.sample_filename).write_bytes(normalized)
    (folder / "profile.json").write_text(json.dumps(profile.to_json_file(), indent=2), encoding="utf-8")
    return profile


def delete_profile(profile_id: str) -> None:
    _check_id(profile_id)
    folder = voices_root() / profile_id
    if not folder.exists():
        raise VoiceValidationError("Voice profile not found.")
    shutil.rmtree(folder)


def export_profile(profile_id: str) -> bytes:
    profile = _load_profile(profile_id)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("profile.json", json.dumps(profile.to_json_file(), indent=2))
        zf.write(profile.sample_path, "sample.wav")
    return buf.getvalue()


def import_profile(zip_bytes: bytes) -> VoiceProfile:
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
        names = zf.namelist()
        if "profile.json" not in names or "sample.wav" not in names:
            raise VoiceValidationError("Import file must contain profile.json and sample.wav.")
        meta = json.loads(zf.read("profile.json").decode("utf-8"))
        sample = zf.read("sample.wav")
    except VoiceValidationError:
        raise
    except Exception as exc:
        raise VoiceValidationError(f"Could not read import file: {exc}") from exc
    return create_profile(str(meta.get("name") or "Imported voice"),
                          str(meta.get("description") or ""), sample, source="import")
