"""Application service: build the voice/engine catalog for clients.

Pure function over plain data assembled by the driving adapter from ports
(profile store listing, Pocket bundle metadata, Kokoro preset catalogue,
availability probes). No I/O here — this is the shape every client
(today's web UI, tomorrow's React template) renders its voice picker from.
"""
from __future__ import annotations


def build_voice_catalog(*, profiles: list[dict],
                        pocket_predefined: list[str],
                        kokoro_presets: list[dict],
                        availability: dict[str, bool]) -> dict:
    pocket_available = bool(availability.get("pocket"))
    kokoro_available = bool(availability.get("kokoro"))
    engines = {
        "junco": {
            "id": "junco", "label": "Junco (fast, default)",
            "available": bool(availability.get("junco")),
            "clone": False, "presets": [{"id": "junco", "label": "Junco (fixed voice)"}],
            "note": "One fixed voice. Install with: pip install \"tts-doc-reader[junco]\""
                    if not availability.get("junco") else "One fixed voice.",
        },
        "pocket": {
            "id": "pocket", "label": "Pocket (quality)",
            "available": pocket_available,
            "clone": True,
            "presets": [{"id": v, "label": v} for v in pocket_predefined],
            "note": ("Predefined voices need gated kyutai/pocket-tts access (HF_TOKEN); "
                     "cloned voice profiles work without it."
                     if pocket_predefined else
                     "Bundle not downloaded — run scripts/download_models.py --pocket "
                     "--approve-download, or use a cloned voice profile."),
        },
        "kokoro": {
            "id": "kokoro", "label": "Kokoro (presets)",
            "available": kokoro_available,
            "clone": False,
            "presets": kokoro_presets,
            "note": ("Install/download: pip install \"tts-doc-reader[kokoro]\" + "
                     "scripts/download_models.py --kokoro --approve-download"
                     if not kokoro_available else "English preset voices."),
        },
        "system": {
            "id": "system", "label": "Browser/system voice",
            "available": True, "clone": False,
            "presets": [{"id": "default", "label": "System default"}],
            "note": "Spoken by the client via speechSynthesis.",
        },
    }
    return {"profiles": profiles, "engines": engines}
