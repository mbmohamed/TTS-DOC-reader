import json

import pytest
from fastapi.testclient import TestClient

from tts_doc_reader.app import create_app


@pytest.fixture()
def client(alternating_pdf):
    return TestClient(create_app()), alternating_pdf


def test_health(client):
    c, _ = client
    r = c.get("/api/health")
    assert r.status_code == 200
    assert "junco" in r.json()["engines"]


def test_index_is_simple_picker_ui(client):
    c, _ = client
    html = c.get("/").text
    # one-step flow: pick/drop a document and it plays
    assert 'id="file"' in html and "Drop a PDF" in html and "Open &amp; play" in html
    assert 'id="playBtn"' in html


def test_open_process_pipeline(client):
    c, pdf = client
    r = c.post("/api/open-path", json={"path": str(pdf)})
    assert r.status_code == 200
    sid = r.json()["session_id"]
    r = c.post("/api/process", json={"session_id": sid})
    assert r.status_code == 200
    d = r.json()
    assert d["chunks"] and d["skipped_count"] > 0
    body = " ".join(ch["text"] for ch in d["chunks"])
    assert "quick brown fox" in body
    assert "Left Book Title" not in body


def test_websocket_fake_engine_streams_audio(client):
    c, pdf = client
    sid = c.post("/api/open-path", json={"path": str(pdf)}).json()["session_id"]
    c.post("/api/process", json={"session_id": sid})
    with c.websocket_connect(f"/ws/play/{sid}?engine=fake&start=0") as ws:
        meta = ws.receive_json()
        assert meta["type"] == "meta" and meta["engine"] == "fake"
        chunk = ws.receive_json()
        assert chunk["type"] == "chunk"
        wav = ws.receive_bytes()
        assert wav[:4] == b"RIFF"  # in-memory WAV frame, never a file
        ws.send_json({"action": "stop"})
