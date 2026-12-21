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


def _recv_until(ws, want_type, max_msgs=12):
    """Receive messages (skipping audio frames after chunk msgs) until want_type."""
    for _ in range(max_msgs):
        m = ws.receive_json()
        if m.get("type") == "chunk":
            ws.receive_bytes()
        if m.get("type") == want_type:
            return m
    raise AssertionError(f"never received {want_type}")


def test_websocket_seek_resumes(client):
    c, pdf = client
    sid = c.post("/api/open-path", json={"path": str(pdf)}).json()["session_id"]
    proc = c.post("/api/process", json={"session_id": sid}).json()
    assert len(proc["chunks"]) >= 3
    with c.websocket_connect(f"/ws/play/{sid}?engine=fake&start=0") as ws:
        assert ws.receive_json()["type"] == "meta"
        m = ws.receive_json(); assert m["type"] == "chunk"
        assert ws.receive_bytes()[:4] == b"RIFF"
        ws.send_json({"action": "seek", "index": 2})
        meta = _recv_until(ws, "meta")          # new generation after seek
        chunk = _recv_until(ws, "chunk")   # helper also consumed its RIFF frame
        assert chunk["index"] == 2
        ws.send_json({"action": "stop"})


def test_websocket_reconnect_after_abrupt_close(client):
    c, pdf = client
    sid = c.post("/api/open-path", json={"path": str(pdf)}).json()["session_id"]
    c.post("/api/process", json={"session_id": sid})
    with c.websocket_connect(f"/ws/play/{sid}?engine=fake&start=0") as ws:
        assert ws.receive_json()["type"] == "meta"
        assert ws.receive_json()["type"] == "chunk"
        assert ws.receive_bytes()[:4] == b"RIFF"
    # abrupt close handled: a fresh connection can start mid-document
    with c.websocket_connect(f"/ws/play/{sid}?engine=fake&start=1") as ws:
        assert ws.receive_json()["type"] == "meta"
        chunk = _recv_until(ws, "chunk")
        assert chunk["index"] == 1
        ws.send_json({"action": "stop"})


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
