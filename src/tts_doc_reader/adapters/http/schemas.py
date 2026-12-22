"""HTTP wire schemas (DTOs) for the driving adapter.

These types describe only the HTTP boundary; application services accept
plain values (session ids, dicts, primitives), never these models.
"""
from __future__ import annotations

from pydantic import BaseModel


class OpenPathReq(BaseModel):
    path: str


class ProcessReq(BaseModel):
    session_id: str
    config: dict = {}
    read_title_and_author: bool = False


class ProfileReq(BaseModel):
    session_id: str
    fingerprint: str = ""
    pattern: str = ""


class PreviewReq(BaseModel):
    engine: str
    voice: str = ""
    text: str = ""
