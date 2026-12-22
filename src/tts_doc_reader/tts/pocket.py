"""Pocket TTS ONNX INT8 adapter ("quality" engine).

Provenance (verified 2026-12): Hugging Face `theoracleguy/pocket-tts-onnx`,
CC-BY-4.0, mirrored/validated from `KevinAHM/pocket-tts-onnx` at commit
58a6d00cf13d239b6748cb0769f35c580a8f66. Base model `kyutai/pocket-tts`.
Bundle used: `english_2026-04` (6-layer, INT8). Models are NOT bundled in
this repo and NOT downloaded implicitly: run
`python scripts/download_models.py --pocket --approve-download` once.
Only the in-memory `generate()` API is used — never `save_audio()`.
"""
from __future__ import annotations

import json
import os
import sys
from collections.abc import Iterator
from pathlib import Path

import numpy as np

from .base import CancelToken, EngineUnavailable, TtsEngine, as_float32

BUNDLE = "english_2026-04"


def default_models_dir() -> Path:
    env = os.environ.get("POCKET_TTS_MODELS")
    if env:
        return Path(env)
    return Path.home() / ".cache" / "tts-doc-reader" / "pocket-tts-onnx"


def pocket_bundle_available() -> bool:
    return (default_models_dir() / "onnx" / BUNDLE).exists()


def predefined_voices_from_bundle() -> list[str]:
    """Predefined voice names from the downloaded bundle metadata (no model load)."""
    bundle = default_models_dir() / "onnx" / BUNDLE / "bundle.json"
    if not bundle.exists():
        return []
    try:
        data = json.loads(bundle.read_text(encoding="utf-8"))
        return [str(v) for v in (data.get("predefined_voices") or [])]
    except Exception:
        return []


class PocketEngine(TtsEngine):
    id = "pocket"
    display_name = "Pocket TTS ONNX INT8 (quality)"
    licence = "CC-BY-4.0 (Kyutai pocket-tts via theoracleguy/pocket-tts-onnx)"
    voices = ["alba"]

    def load(self, opts: dict | None = None) -> None:
        super().load(opts)
        root = Path((opts or {}).get("pocket_models_dir") or default_models_dir())
        onnx_dir = root / "onnx"
        bundle = onnx_dir / BUNDLE
        if not bundle.exists():
            raise EngineUnavailable(
                f"Pocket TTS bundle not found under {root}. Download it once with: "
                "python scripts/download_models.py --pocket --approve-download")
        code_dir = root
        if str(code_dir) not in sys.path:
            sys.path.insert(0, str(code_dir))
        try:
            from pocket_tts_onnx import PocketTTSOnnx
        except ImportError as exc:
            raise EngineUnavailable(
                "could not import pocket_tts_onnx (is the bundle downloaded and are "
                "sentencepiece/huggingface-hub/safetensors installed? "
                "pip install \"tts-doc-reader[pocket]\"): " + str(exc)) from exc
        self._tts = PocketTTSOnnx(models_dir=str(onnx_dir), language=BUNDLE, precision="int8")
        cfg = bundle / "bundle.json"
        if cfg.exists():
            try:
                data = json.loads(cfg.read_text(encoding="utf-8"))
                voices = (data.get("predefined_voices") or data.get("voices")
                          or data.get("voice_registry") or {})
                if isinstance(voices, dict) and voices:
                    self.voices = sorted(voices.keys())
                elif isinstance(voices, list) and voices:
                    self.voices = [str(v) for v in voices]
            except Exception:
                pass
        self.sample_rate = 24000
        # A local voice WAV (voice-cloning path in pocket_tts_onnx) avoids the
        # gated-repo download entirely.
        voice_wav = (opts or {}).get("pocket_voice_wav") or os.environ.get("POCKET_VOICE_WAV")
        if voice_wav:
            self.voices = [str(voice_wav)]
        self.load_warnings: list[str] = []
        try:
            _ = as_float32(self._tts.generate("Ready.", voice=self.voices[0]))  # warmup, in memory
        except Exception as exc:
            # Degrade, don't fail: cloned-voice (file path) synthesis does not
            # need the gated predefined embeddings, so the engine can still
            # serve profiles. Callers check load_warnings and fall back to
            # Junco when a *preset* voice was requested.
            self.load_warnings.append(
                "Pocket predefined voices need gated kyutai/pocket-tts access "
                "(set HF_TOKEN or accept the repo terms); cloned profile voices "
                "work without it. "
                f"Underlying error: {exc}")

    def prime_voice(self, voice: str) -> None:
        """Encode/cache a (cloned) voice ahead of playback timing.

        First synthesis with a sample-path voice pays the encoder cost
        (seconds); doing it here keeps that one-off cost out of the
        per-chunk RTF measurement. Idempotent per voice."""
        primed = getattr(self, "_primed_voices", None)
        if primed is None:
            primed = self._primed_voices = set()  # type: ignore[attr-defined]
        if voice in primed or self._tts is None:
            return
        try:
            _ = as_float32(self._tts.generate("Ready.", voice=voice))
            primed.add(voice)
        except Exception as exc:
            if not hasattr(self, "load_warnings"):
                self.load_warnings = []
            self.load_warnings.append(f"Pocket cloned voice could not be primed: {exc}")

    def synthesize_iter(self, text: str, *, voice: str | None = None,
                        speed: float = 1.0, token: CancelToken | None = None) -> Iterator[np.ndarray]:
        if not hasattr(self, "_tts") or self._tts is None:
            raise EngineUnavailable("PocketEngine.load() not called")
        if token:
            token.check()
        audio = self._tts.generate(text, voice=voice or self.voices[0])
        if token:
            token.check()
        arr = as_float32(audio)
        # speed is applied by the player via resampling for this engine
        if arr.size:
            yield arr

    def dispose(self) -> None:
        self._tts = None
