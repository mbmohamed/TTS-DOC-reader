from pathlib import Path

import pytest

from tts_doc_reader.pipeline import DocumentPipeline

REAL = Path(__file__).resolve().parents[1] / "fixtures" / "real" / "notes-underground.pdf"


@pytest.mark.skipif(not REAL.exists(), reason="real fixture not present (see README)")
def test_notes_from_the_underground_cleaning():
    pipe = DocumentPipeline(str(REAL))
    proc = pipe.collect()
    body = " ".join(c.text for c in proc.chunks)
    # body present (precision/recall anchors)
    assert "I am a sick man" in body
    assert "attractive man" in body  # dehyphenated unattract-ive
    assert "twenty years" in body
    assert "government service" in body
    # furniture absent
    assert "Free eBooks at Planet eBook" not in body
    assert "Notes from the Underground" not in body  # running footer header
    assert "Subscribe to our free" not in body
    # metadata never spoken by default
    assert proc.intro_text == ""
    assert "Adobe InDesign" not in body
    assert len(proc.chunks) > 500
