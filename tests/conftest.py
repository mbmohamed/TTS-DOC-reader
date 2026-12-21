import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pymupdf
import pytest


def make_pdf(path, pages):
    """pages: list of list of dicts {x,y,text,size,font,rotate}."""
    doc = pymupdf.open()
    for items in pages:
        page = doc.new_page(width=612, height=792)
        for it in items:
            page.insert_text((it.get("x", 72), it.get("y", 100)), it["text"],
                             fontsize=it.get("size", 11), fontname=it.get("font", "helv"),
                             rotate=it.get("rotate", 0))
    doc.set_metadata({"title": "Synthetic Title", "author": "Synthetic Author",
                      "producer": "INTERNAL-METADATA-SHOULD-NOT-BE-READ"})
    doc.save(str(path))
    doc.close()
    return path


def body_page(header, footer_num, sentences, chapter=None):
    items = [{"x": 200, "y": 36, "text": header, "size": 9},
             {"x": 300, "y": 770, "text": str(footer_num), "size": 9}]
    y = 120
    if chapter:
        items.append({"x": 72, "y": y, "text": chapter, "size": 20, "font": "hebo"})
        y += 50
    for s in sentences:
        items.append({"x": 72, "y": y, "text": s, "size": 11})
        y += 18
    return items


@pytest.fixture()
def alternating_pdf(tmp_path):
    pages = []
    body = [
        "The quick brown fox jumps over the lazy dog repeatedly.",
        "Pack my box with five dozen liquor jugs for the show.",
        "How vexingly quick daft zebras jump toward the frozen lake.",
        "Sphinx of black quartz, judge my vow and every vowel.",
    ]
    for i in range(1, 7):
        header = "Left Book Title" if i % 2 == 1 else "Right Chapter Title"
        pages.append(body_page(header, i, body, chapter="Real Chapter Heading" if i == 3 else None))
    return make_pdf(tmp_path / "alternating.pdf", pages)


@pytest.fixture()
def watermark_pdf(tmp_path):
    pages = []
    for i in range(1, 7):
        items = body_page("Some Header", i, ["A genuine body sentence lives here now."])
        items.append({"x": 150, "y": 400, "text": "DRAFT-WATERMARK", "size": 36,
                      "rotate": 90, "font": "hebo"})
        pages.append(items)
    return make_pdf(tmp_path / "watermark.pdf", pages)


@pytest.fixture()
def downloaded_pdf(tmp_path):
    pages = []
    for i in range(1, 5):
        items = body_page("Journal Header", i, ["Downloaded from https://spam.example/x.pdf by user42"])
        items.append({"x": 72, "y": 750, "text": "Downloaded from spam.example on Jan 1", "size": 8})
        pages.append(items)
    return make_pdf(tmp_path / "downloaded.pdf", pages)


@pytest.fixture()
def footnote_pdf(tmp_path):
    pages = []
    for i in range(1, 5):
        items = body_page("Article Header", i, ["This claim is supported by evidence[2] in the literature."])
        items.append({"x": 72, "y": 730, "text": "2. A footnote with details nobody needs aloud.", "size": 8})
        pages.append(items)
    return make_pdf(tmp_path / "footnotes.pdf", pages)
