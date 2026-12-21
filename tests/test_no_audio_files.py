"""Verify the core guarantee: no audio is ever written to disk."""
import re
from pathlib import Path

from tts_doc_reader.blocks import Chunk
from tts_doc_reader.player import StreamingPlayer
from tts_doc_reader.tts import FakeEngine

SRC = Path(__file__).resolve().parents[1] / "src" / "tts_doc_reader"


def test_no_save_calls_in_source():
    """No engine save/write-to-file helpers may be called anywhere in src."""
    bad = []
    for py in SRC.rglob("*.py"):
        code = py.read_text(encoding="utf-8")
        # strip comment lines
        code = "\n".join(l for l in code.splitlines() if not l.strip().startswith("#"))
        for pat in (r"\.save\s*\(", r"\.save_audio\s*\(", r"soundfile\.write", r"wave\.open\([^)]*\"wb\"\s*,\s*[^B]"):
            for m in re.finditer(pat, code):
                line = code[max(0, m.start() - 60):m.start()]
                if "BytesIO" in line or "never" in line.lower():
                    continue
                bad.append(f"{py.name}: {pat} ...{line[-40:]!r}")
    assert not bad, "forbidden audio-to-disk calls:\n" + "\n".join(bad)


def test_full_playback_writes_no_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    engine = FakeEngine()
    engine.load({})
    before = {str(p) for p in tmp_path.rglob("*")}
    player = StreamingPlayer(engine)
    player.play([Chunk(text="A full playback session chunk one.", index=0),
                 Chunk(text="And chunk two follows right after it.", index=1)])
    after = {str(p) for p in tmp_path.rglob("*")}
    assert after == before
    assert not list(tmp_path.rglob("*.wav"))


def test_junco_playback_writes_no_files(tmp_path, monkeypatch):
    import pytest
    fc = pytest.importorskip("flockspeech")
    monkeypatch.chdir(tmp_path)
    from tts_doc_reader.tts import JuncoEngine
    engine = JuncoEngine()
    engine.load({})
    before = {str(p) for p in tmp_path.rglob("*")}
    player = StreamingPlayer(engine)
    stats = player.play([Chunk(text="Hello there. This is a Junco test chunk.", index=0)])
    assert stats.chunks_played == 1
    assert {str(p) for p in tmp_path.rglob("*")} == before
    engine.dispose()
