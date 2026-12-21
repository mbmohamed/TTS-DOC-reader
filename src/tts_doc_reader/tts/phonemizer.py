"""Phonemizer isolation boundary.

GPL note: `espeak-ng` (GPL-3.0) and the `phonemizer` package are never a
hard dependency of this project. Junco's own `flockspeech` optional extra
pulls them in as separate packages; Kokoro may use its own front end.
This module is the single place that knows about espeak-ng, so it can be
swapped for a permissively-licensed G2P without touching engine code.
If espeak-ng is unavailable we fall back to identity (grapheme) input and
log a warning — engines that phonemize internally ignore this anyway.
"""
from __future__ import annotations

import logging
import shutil
import subprocess

log = logging.getLogger(__name__)


class IdentityPhonemizer:
    name = "identity"
    licence = "MIT (project)"

    def phonemize(self, text: str) -> str:
        return text


class EspeakPhonemizer:
    """Optional GPL phonemizer via the `espeak-ng` binary or `phonemizer` pkg."""

    name = "espeak-ng"
    licence = "GPL-3.0 (espeak-ng) — isolated, optional, swappable"

    def __init__(self, voice: str = "en-us"):
        self.voice = voice
        self._pkg = None
        try:
            from phonemizer import phonemize as _ph

            self._pkg = _ph
        except Exception:
            self._pkg = None

    def available(self) -> bool:
        return self._pkg is not None or shutil.which("espeak-ng") is not None

    def phonemize(self, text: str) -> str:
        if self._pkg is not None:
            try:
                return self._pkg(text, language=self.voice, backend="espeak", strip=True)
            except Exception as exc:  # pragma: no cover - depends on local install
                log.warning("phonemizer package failed (%s); trying binary", exc)
        exe = shutil.which("espeak-ng")
        if exe:
            proc = subprocess.run([exe, "-v", self.voice, "--ipa", "-q"],
                                  input=text, capture_output=True, text=True, timeout=30)
            if proc.returncode == 0:
                return proc.stdout.strip()
        log.warning("espeak-ng unavailable; using identity phonemizer")
        return text


def default_phonemizer() -> IdentityPhonemizer | EspeakPhonemizer:
    ph = EspeakPhonemizer()
    return ph if ph.available() else IdentityPhonemizer()
