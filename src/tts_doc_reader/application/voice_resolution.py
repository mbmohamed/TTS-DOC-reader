"""Application service: resolve a UI voice selection to an engine-ready
voice argument. Pure logic over ports (profile lookup, path existence) —
no FastAPI, no filesystem access of its own — so it is unit-testable and
reusable by any driving adapter (web UI today, CLI/MCP tomorrow).

Rules:
- `voice` empty/default            -> engine default, no notice.
- `voice` is a profile id (uuid)   -> Pocket: clone via the profile's sample
  path; other engines: honest notice + engine default voice.
- `voice` is an existing file path -> passed through (Pocket cloning path).
- anything else (preset name)      -> passed through to the engine.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

PROFILE_ID_RE = re.compile(r"^[0-9a-f]{32}$")


@dataclass
class EffectiveVoice:
    engine_id: str
    voice_arg: str | None = None
    notices: list[str] = field(default_factory=list)
    profile_id: str | None = None
    profile_name: str | None = None

    @property
    def is_clone_sample(self) -> bool:
        """True when a profile was resolved to a sample-file path for cloning."""
        return bool(self.profile_id and self.voice_arg and "/" in self.voice_arg)


def _default_exists(path: str) -> bool:
    return Path(path).exists()


def resolve_voice(*, engine_id: str, requested: str | None,
                  profile_lookup: Callable[[str], object | None],
                  path_exists: Callable[[str], bool] = _default_exists) -> EffectiveVoice:
    """profile_lookup(profile_id) -> profile object (with .name/.sample_path) or None."""
    result = EffectiveVoice(engine_id=engine_id)
    requested = (requested or "").strip()
    if not requested or requested == "default":
        return result
    if PROFILE_ID_RE.match(requested):
        profile = profile_lookup(requested)
        if profile is None:
            result.notices.append("Voice profile not found — using the engine's default voice.")
            return result
        result.profile_id = requested
        result.profile_name = getattr(profile, "name", requested)
        if engine_id == "pocket":
            result.voice_arg = str(profile.sample_path)
            result.notices.append(f"Cloned voice profile: {result.profile_name}")
        elif engine_id == "kokoro":
            result.notices.append("Kokoro uses preset voices — voice profile ignored.")
        elif engine_id == "junco":
            result.notices.append(f"Junco has one fixed voice — profile '{result.profile_name}' ignored.")
        else:
            result.notices.append(f"Voice profile '{result.profile_name}' is not used by this engine.")
        return result
    if path_exists(requested):
        result.voice_arg = requested
        return result
    result.voice_arg = requested  # preset name understood by the engine
    return result
