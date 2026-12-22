import io
import wave

import numpy as np
import pytest
from fastapi.testclient import TestClient

from tts_doc_reader import voices as voices_mod
from tts_doc_reader.app import create_app


def sine_wav(seconds=5.0, rate=44100, freq=220.0, amp=0.3, channels=1):
    t = np.arange(int(seconds * rate)) / rate
    samples = (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)
    if channels > 1:
        samples = np.repeat(samples[:, None], channels, axis=1).reshape(-1)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes((samples * 32767).astype(np.int16).tobytes())
    return buf.getvalue()


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("TTS_DOC_READER_VOICES", str(tmp_path / "voices"))
    return voices_mod


def test_create_list_get_delete(store):
    p = store.create_profile("Morgan", "warm reader", sine_wav())
    assert p.duration_seconds == pytest.approx(5.0, abs=0.1)
    assert p.sample_path.exists()
    with wave.open(str(p.sample_path), "rb") as wf:
        assert wf.getframerate() == 24000 and wf.getnchannels() == 1
    assert [x.id for x in store.list_profiles()] == [p.id]
    assert store.get_profile(p.id).name == "Morgan"
    store.delete_profile(p.id)
    assert store.list_profiles() == []


def test_validation(store):
    with pytest.raises(voices_mod.VoiceValidationError, match="WAV"):
        store.create_profile("X", "", b"not a wav file at all here")
    with pytest.raises(voices_mod.VoiceValidationError, match="too short"):
        store.create_profile("X", "", sine_wav(seconds=1.0))
    with pytest.raises(voices_mod.VoiceValidationError, match="too long"):
        store.create_profile("X", "", sine_wav(seconds=31.0, rate=8000))
    with pytest.raises(voices_mod.VoiceValidationError, match="silent"):
        store.create_profile("X", "", sine_wav(amp=0.0))
    with pytest.raises(voices_mod.VoiceValidationError, match="name"):
        store.create_profile("  ", "", sine_wav())
    with pytest.raises(voices_mod.VoiceValidationError, match="Invalid"):
        store.get_profile("../../etc/passwd")


def test_export_import_roundtrip(store):
    p = store.create_profile("Morgan", "desc", sine_wav())
    blob = store.export_profile(p.id)
    imported = store.import_profile(blob)
    assert imported.id != p.id and imported.name == "Morgan"
    assert imported.source == "import"
    assert len(store.list_profiles()) == 2


def test_api_flow(store):
    client = TestClient(create_app())
    r = client.post("/api/voices", files={"file": ("sample.wav", sine_wav(), "audio/wav")},
                    data={"name": "Morgan", "description": "warm"})
    assert r.status_code == 200, r.text
    pid = r.json()["profile"]["id"]
    r = client.get("/api/voices")
    assert any(p["id"] == pid for p in r.json()["profiles"])
    assert "junco" in r.json()["engines"] and "pocket" in r.json()["engines"]
    r = client.get(f"/api/voices/{pid}/export")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    r = client.get(f"/api/voices/{pid}/sample")
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav"
    assert r.content[:4] == b"RIFF"
    r = client.post("/api/voices", files={"file": ("x.wav", b"junk", "audio/wav")}, data={"name": "Bad"})
    assert r.status_code == 400
    r = client.delete(f"/api/voices/{pid}")
    assert r.status_code == 200
    assert client.get(f"/api/voices/{pid}").status_code == 404
