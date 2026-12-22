"""Backend API refinement: voice catalog service, /api/engines, CORS."""
import pytest
from fastapi.testclient import TestClient

from tts_doc_reader.application.voice_catalog import build_voice_catalog
from tts_doc_reader.app import create_app


def test_catalog_service_shape():
    cat = build_voice_catalog(
        profiles=[{"id": "x"}],
        pocket_predefined=["alba"],
        kokoro_presets=[{"id": "af_heart", "label": "Heart", "gender": "female", "language": "en"}],
        availability={"junco": True, "pocket": False, "kokoro": False, "system": True},
    )
    assert cat["profiles"] == [{"id": "x"}]
    assert cat["engines"]["junco"]["clone"] is False
    assert cat["engines"]["pocket"]["clone"] is True
    assert cat["engines"]["pocket"]["presets"] == [{"id": "alba", "label": "alba"}]
    assert "gated" in cat["engines"]["pocket"]["note"].lower()
    assert cat["engines"]["kokoro"]["available"] is False
    assert cat["engines"]["system"]["available"] is True


@pytest.fixture()
def client():
    return TestClient(create_app())


def test_engines_endpoint(client):
    r = client.get("/api/engines")
    assert r.status_code == 200
    engines = r.json()["engines"]
    assert set(engines) == {"junco", "pocket", "kokoro", "system"}
    assert all("available" in e and "clone" in e and "presets" in e for e in engines.values())
    kokoro_ids = [p["id"] for p in engines["kokoro"]["presets"]]
    assert "af_heart" in kokoro_ids and len(kokoro_ids) == 28


def test_health_matches_catalog(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["ok"] is True
    assert "junco" in r.json()["engines"]


def test_cors_allows_localhost_frontend(client):
    r = client.options("/api/health", headers={
        "Origin": "http://localhost:5173",
        "Access-Control-Request-Method": "GET",
    })
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_voice_preview_endpoint(client):
    r = client.post("/api/voices/preview", json={"engine": "fake", "voice": ""})
    assert r.status_code == 200
    assert r.headers["content-type"] == "audio/wav"
    assert r.content[:4] == b"RIFF"
    r = client.post("/api/voices/preview", json={"engine": "nope", "voice": ""})
    assert r.status_code == 400


def test_frontend_build_served_at_app(client):
    import pytest
    from pathlib import Path
    dist = Path(__file__).resolve().parents[1] / "frontend" / "dist" / "index.html"
    if not dist.exists():
        pytest.skip("frontend/dist not built (gitignored)")
    r = client.get("/app/")
    assert r.status_code == 200 and 'id="root"' in r.text
    r = client.get("/app/reader")  # SPA fallback for client routes
    assert r.status_code == 200 and 'id="root"' in r.text
    manifest = Path(__file__).resolve().parents[1] / "frontend" / "dist" / "manifest.webmanifest"
    if manifest.exists():  # real files must not be masked by the SPA fallback
        r = client.get("/app/manifest.webmanifest")
        assert r.status_code == 200 and 'id="root"' not in r.text


def test_cors_blocks_remote_origin(client):
    r = client.options("/api/health", headers={
        "Origin": "https://evil.example.com",
        "Access-Control-Request-Method": "GET",
    })
    assert r.headers.get("access-control-allow-origin") != "https://evil.example.com"
