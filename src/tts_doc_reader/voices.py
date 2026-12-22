"""Voice profiles — compatibility facade.

Domain model + validation live in `voice_profile.py`; JSON persistence in
`adapters/persistence/voice_store.py`. This module re-exports the public
API backed by a default store instance, so existing callers
(`from .voices import create_profile, ...`) keep working while new code
should depend on the store adapter / domain module directly.
"""
from __future__ import annotations

from .adapters.persistence.voice_store import JsonVoiceProfileStore
from .voice_profile import (MAX_SAMPLE_BYTES, MAX_SAMPLE_SECONDS, MIN_SAMPLE_SECONDS,
                            SAMPLE_RATE, VoiceProfile, VoiceValidationError,
                            check_profile_id, normalize_sample_wav, voices_root)

__all__ = [
    "VoiceProfile", "VoiceValidationError", "voices_root", "normalize_sample_wav",
    "check_profile_id", "SAMPLE_RATE", "MIN_SAMPLE_SECONDS", "MAX_SAMPLE_SECONDS",
    "MAX_SAMPLE_BYTES", "list_profiles", "get_profile", "create_profile",
    "delete_profile", "export_profile", "import_profile", "default_store",
]

_store = JsonVoiceProfileStore()


def default_store() -> JsonVoiceProfileStore:
    return _store


def list_profiles() -> list[VoiceProfile]:
    return _store.list_all()


def get_profile(profile_id: str) -> VoiceProfile:
    return _store.get(profile_id)


def create_profile(name: str, description: str, sample_bytes: bytes, *, source: str = "upload") -> VoiceProfile:
    return _store.create(name, description, sample_bytes, source=source)


def delete_profile(profile_id: str) -> None:
    _store.delete(profile_id)


def export_profile(profile_id: str) -> bytes:
    return _store.export_zip(profile_id)


def import_profile(zip_bytes: bytes) -> VoiceProfile:
    return _store.import_zip(zip_bytes)
