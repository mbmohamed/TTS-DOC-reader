"""VB-3: Kokoro preset catalogue + adapter behaviour (fake backend)."""
import os

import numpy as np
import pytest

from tts_doc_reader.tts.kokoro import (ENGLISH_PRESETS, KokoroEngine,
                                       kokoro_presets)


def test_english_preset_catalogue():
    presets = kokoro_presets()
    assert len(ENGLISH_PRESETS) == 28
    assert len({p["id"] for p in presets}) == 28
    assert all(p["language"] == "en" for p in presets)
    assert {p["gender"] for p in presets} == {"female", "male"}
    assert "af_heart" in {p["id"] for p in presets}


class FakeKokoro:
    def __init__(self):
        self.calls = []

    def get_voices(self):
        return [vid for vid, _, _ in ENGLISH_PRESETS]

    def create(self, text, voice=None, speed=1.0, lang="en-us"):
        self.calls.append((text, voice, speed, lang))
        return np.zeros(4800, dtype=np.float32), 24000


def _engine():
    e = KokoroEngine.__new__(KokoroEngine)
    import threading
    e._lock = threading.Lock()
    e._tts = FakeKokoro()
    e.voices = [vid for vid, _, _ in ENGLISH_PRESETS]
    e.sample_rate = 24000
    return e


def test_synthesize_passes_voice_and_lang():
    e = _engine()
    out = list(e.synthesize_iter("hello", voice="bm_lewis"))
    assert out and len(out[0]) == 4800
    text, voice, speed, lang = e._tts.calls[0]
    assert voice == "bm_lewis" and lang == "en-gb"
    list(e.synthesize_iter("hello", voice="af_heart"))
    assert e._tts.calls[-1][3] == "en-us"


def test_unknown_voice_rejected():
    e = _engine()
    with pytest.raises(Exception, match="Unknown Kokoro voice"):
        list(e.synthesize_iter("hello", voice="xx_nope"))


@pytest.mark.skipif(os.environ.get("TTS_DOC_READER_TEST_KOKORO") != "1",
                    reason="real Kokoro smoke opt-in (pip extra + model download required)")
def test_real_kokoro_smoke():
    engine = KokoroEngine()
    engine.load({})
    audio = np.concatenate(list(engine.synthesize_iter(
        "Hello there. This is a Kokoro preset voice test.", voice="af_heart")))
    assert audio.size > 24000
    engine.dispose()
