"""JSON-file voice profile repository (driven adapter).

Implements profile storage behind the domain model in voice_profile.py:
one directory per profile under voices_root(), containing profile.json +
the (already normalized) sample.wav. No business rules beyond delegating
validation to the domain model.
"""
from __future__ import annotations

import io
import json
import shutil
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from ...voice_profile import (VoiceProfile, VoiceValidationError, check_profile_id,
                              normalize_sample_wav, voices_root)


class JsonVoiceProfileStore:
    def _load(self, profile_id: str) -> VoiceProfile:
        check_profile_id(profile_id)
        meta = voices_root() / profile_id / "profile.json"
        if not meta.exists():
            raise VoiceValidationError("Voice profile not found.")
        data = json.loads(meta.read_text(encoding="utf-8"))
        return VoiceProfile(**{k: data[k] for k in
                               ("id", "name", "description", "language", "duration_seconds",
                                "sample_rate", "source", "created_at", "sample_filename")
                               if k in data})

    def list_all(self) -> list[VoiceProfile]:
        import re
        root = voices_root()
        profiles = []
        for child in sorted(root.iterdir(), key=lambda p: p.name):
            if child.is_dir() and re.fullmatch(r"[0-9a-f]{32}", child.name):
                try:
                    profiles.append(self._load(child.name))
                except Exception:
                    continue
        return sorted(profiles, key=lambda p: (p.created_at, p.name))

    def get(self, profile_id: str) -> VoiceProfile:
        return self._load(profile_id)

    def create(self, name: str, description: str, sample_bytes: bytes,
               *, source: str = "upload") -> VoiceProfile:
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

    def delete(self, profile_id: str) -> None:
        check_profile_id(profile_id)
        folder = voices_root() / profile_id
        if not folder.exists():
            raise VoiceValidationError("Voice profile not found.")
        shutil.rmtree(folder)

    def export_zip(self, profile_id: str) -> bytes:
        profile = self._load(profile_id)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("profile.json", json.dumps(profile.to_json_file(), indent=2))
            zf.write(profile.sample_path, "sample.wav")
        return buf.getvalue()

    def import_zip(self, zip_bytes: bytes) -> VoiceProfile:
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
        return self.create(str(meta.get("name") or "Imported voice"),
                           str(meta.get("description") or ""), sample, source="import")
