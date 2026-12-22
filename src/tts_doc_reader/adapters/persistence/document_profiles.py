"""Per-document correction profiles (JSON files).

Stores only text corrections (restored fingerprints, always-skip patterns)
keyed by document — never audio. Location is overridable for tests via
TTS_DOC_READER_PROFILES.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path


def profiles_dir() -> Path:
    env = os.environ.get("TTS_DOC_READER_PROFILES")
    p = Path(env) if env else Path.home() / ".local" / "share" / "tts-doc-reader" / "profiles"
    p.mkdir(parents=True, exist_ok=True)
    return p


def doc_key_for(key_material: str) -> str:
    return hashlib.sha256(key_material.encode()).hexdigest()[:16]


def load_document_profile(doc_key: str) -> dict:
    f = profiles_dir() / f"{doc_key}.json"
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"restored_fingerprints": [], "always_skip_patterns": []}


def save_document_profile(doc_key: str, profile: dict) -> None:
    (profiles_dir() / f"{doc_key}.json").write_text(
        json.dumps(profile, indent=2), encoding="utf-8")


class JsonDocumentProfileStore:
    """DocumentProfileStore port implementation (JSON files)."""

    def load(self, doc_key: str) -> dict:
        return load_document_profile(doc_key)

    def persist(self, doc_key: str, profile: dict) -> None:
        save_document_profile(doc_key, profile)
