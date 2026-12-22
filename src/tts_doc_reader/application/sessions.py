"""Document sessions application service.

Owns the in-memory session registry and per-session cleaner configuration.
Persistence of per-document correction profiles is behind a port
(`DocumentProfileStore`) implemented by adapters/persistence; this service
only decides *which* key a document has and how overrides merge.
"""
from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field
from typing import Protocol

from ..blocks import DocInfo
from ..cleaner import CleanerConfig, load_config
from ..pipeline import DocumentPipeline, ProcessedDoc


class DocumentProfileStore(Protocol):
    def load(self, doc_key: str) -> dict: ...
    def persist(self, doc_key: str, profile: dict) -> None: ...


def doc_key_for(key_material: str) -> str:
    return hashlib.sha256(key_material.encode()).hexdigest()[:16]


@dataclass
class Session:
    id: str
    pipeline: DocumentPipeline
    name: str
    info: DocInfo
    doc_key: str
    processed: ProcessedDoc | None = None
    engines: dict = field(default_factory=dict)


class SessionStore:
    def __init__(self, profile_store: DocumentProfileStore):
        self._profiles = profile_store
        self._sessions: dict[str, Session] = {}

    def create(self, source, name: str, doc_key_material: str | None = None) -> Session:
        pipe = DocumentPipeline(source, filename=name)
        info = pipe.info
        session = Session(
            id=uuid.uuid4().hex[:12], pipeline=pipe, name=name, info=info,
            doc_key=doc_key_for(doc_key_material or f"{name}:{info.page_count}"),
        )
        self._sessions[session.id] = session
        return session

    def get(self, session_id: str) -> Session | None:
        return self._sessions.get(session_id)

    def document_profile(self, session: Session) -> dict:
        return self._profiles.load(session.doc_key)

    def save_document_profile(self, session: Session, profile: dict) -> None:
        self._profiles.persist(session.doc_key, profile)

    def config_for(self, session: Session, overrides: dict) -> CleanerConfig:
        cfg = load_config()
        profile = self.document_profile(session)
        cfg.restored_fingerprints = set(profile.get("restored_fingerprints", []))
        cfg.extra_full_line_patterns = list(profile.get("always_skip_patterns", []))
        for k, v in (overrides or {}).items():
            if hasattr(cfg, k) and isinstance(v, (bool, str, float, int)):
                setattr(cfg, k, v)
        return cfg
