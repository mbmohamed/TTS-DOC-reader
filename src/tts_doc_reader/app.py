"""Compatibility shim — the HTTP application factory now lives behind the
composition root in `main.py` (hexagonal wiring) and the thin driving
adapter in `adapters/http/app.py`. Existing imports
(`from tts_doc_reader.app import create_app`) keep working.
"""
from .main import build_app as create_app

__all__ = ["create_app"]
