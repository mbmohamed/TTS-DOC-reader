"""VB-2: voice resolution application service + Pocket clone wiring."""
import os
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from tts_doc_reader.application.voice_resolution import resolve_voice
from tts_doc_reader.app import create_app
from test_voices import sine_wav


class FakeProfile:
    def __init__(self, name="Morgan", sample_path="/tmp/sample.wav"):
        self.name = name
        self.sample_path = Path(sample_path)


def test_resolve_profile_for_pocket_is_clone():
    eff = resolve_voice(engine_id="pocket", requested="a" * 32,
                        profile_lookup=lambda pid: FakeProfile(),
                        path_exists=lambda p: True)
    assert eff.profile_id == "a" * 32
    assert eff.voice_arg == "/tmp/sample.wav"
    assert eff.is_clone_sample
    assert "Morgan" in eff.notices[0]


def test_resolve_profile_ignored_for_junco():
    eff = resolve_voice(engine_id="junco", requested="a" * 32,
                        profile_lookup=lambda pid: FakeProfile())
    assert eff.voice_arg is None
    assert "fixed voice" in eff.notices[0]


def test_resolve_missing_profile_and_preset_passthrough():
    eff = resolve_voice(engine_id="pocket", requested="b" * 32, profile_lookup=lambda pid: None)
    assert eff.voice_arg is None and "not found" in eff.notices[0]
    eff = resolve_voice(engine_id="kokoro", requested="af_heart", profile_lookup=lambda pid: None)
    assert eff.voice_arg == "af_heart"


def test_pocket_engine_passes_sample_path_to_generate():
    from tts_doc_reader.tts.pocket import PocketEngine
    calls = {}

    class FakeTTS:
        def generate(self, text, voice=None):
            calls["voice"] = voice
            return np.zeros(2400, dtype=np.float32)

    engine = PocketEngine.__new__(PocketEngine)
    engine._tts = FakeTTS()
    engine.voices = ["alba"]
    out = list(engine.synthesize_iter("hello", voice="/profiles/x/sample.wav"))
    assert calls["voice"] == "/profiles/x/sample.wav"
    assert out and len(out[0]) == 2400


def test_pocket_prime_voice_caches_per_voice():
    from tts_doc_reader.tts.pocket import PocketEngine
    calls = []

    class FakeTTS:
        def generate(self, text, voice=None):
            calls.append(voice)
            return np.zeros(2400, dtype=np.float32)

    engine = PocketEngine.__new__(PocketEngine)
    engine._tts = FakeTTS()
    engine.voices = ["alba"]
    engine.load_warnings = []
    engine.prime_voice("/x/sample.wav")
    engine.prime_voice("/x/sample.wav")  # cached: no second encode
    engine.prime_voice("/y/sample.wav")
    assert calls == ["/x/sample.wav", "/y/sample.wav"]


def test_websocket_profile_notice_for_fake_engine(tmp_path, monkeypatch, alternating_pdf):
    monkeypatch.setenv("TTS_DOC_READER_VOICES", str(tmp_path / "voices"))
    from tts_doc_reader.voices import create_profile
    profile = create_profile("Morgan", "", sine_wav())
    client = TestClient(create_app())
    sid = client.post("/api/open-path", json={"path": str(alternating_pdf)}).json()["session_id"]
    client.post("/api/process", json={"session_id": sid})
    with client.websocket_connect(f"/ws/play/{sid}?engine=fake&voice={profile.id}") as ws:
        meta = ws.receive_json()
        assert any("Morgan" in e for e in meta["events"])
        assert ws.receive_json()["type"] == "chunk"
        assert ws.receive_bytes()[:4] == b"RIFF"
        ws.send_json({"action": "stop"})


@pytest.mark.skipif(os.environ.get("TTS_DOC_READER_TEST_POCKET") != "1",
                    reason="real Pocket smoke is opt-in (bundle + voice sample required)")
def test_real_pocket_clone_smoke(tmp_path, monkeypatch):
    monkeypatch.setenv("TTS_DOC_READER_VOICES", str(tmp_path / "voices"))
    from tts_doc_reader.tts import PocketEngine
    from tts_doc_reader.voices import create_profile
    profile = create_profile("TestClone", "", sine_wav(seconds=8.0))
    engine = PocketEngine()
    engine.load({"pocket_voice_wav": str(profile.sample_path)})
    audio = np.concatenate(list(engine.synthesize_iter("Hello from the cloned voice test.")))
    assert audio.size > 24000
    engine.dispose()
