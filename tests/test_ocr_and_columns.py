import shutil

import pymupdf
import pytest

from tts_doc_reader.extractors import make_extractor
from tts_doc_reader.extractors.ocr import tesseract_available
from tts_doc_reader.pipeline import DocumentPipeline


@pytest.mark.skipif(not tesseract_available(), reason="tesseract binary not installed")
def test_scanned_page_ocr_fallback(tmp_path):
    # render a text page to an image, embed as image-only PDF page
    src = pymupdf.open()
    page = src.new_page(width=612, height=792)
    page.insert_text((72, 200), "Scanned body text from OCR layer", fontsize=16, fontname="helv")
    pix = page.get_pixmap(dpi=200)
    doc = pymupdf.open()
    p2 = doc.new_page(width=612, height=792)
    p2.insert_image(pymupdf.Rect(0, 0, 612, 792), pixmap=pix)
    pdf = tmp_path / "scanned.pdf"
    doc.save(str(pdf))
    info, blocks = make_extractor(str(pdf)).extract(str(pdf))
    text = " ".join(b.text for b in blocks)
    assert "Scanned body text" in text


def test_two_column_reading_order(tmp_path):
    doc = pymupdf.open()
    for _ in range(4):
        page = doc.new_page(width=612, height=792)
        # left column lines (x=48) interleaved by y with right column (x=330)
        page.insert_text((48, 120), "Left column first line here.", fontsize=11, fontname="helv")
        page.insert_text((330, 120), "Right column first line here.", fontsize=11, fontname="helv")
        page.insert_text((48, 140), "Left column second line here.", fontsize=11, fontname="helv")
        page.insert_text((330, 140), "Right column second line here.", fontsize=11, fontname="helv")
    pdf = tmp_path / "twocol.pdf"
    doc.save(str(pdf))
    proc = DocumentPipeline(str(pdf)).collect()
    body = " ".join(c.text for c in proc.chunks)
    assert body.index("Left column second") < body.index("Right column first")
