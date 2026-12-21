from tts_doc_reader.extractors import make_extractor
from tts_doc_reader.cleaner import clean_document
from tts_doc_reader.pipeline import DocumentPipeline


def cleaned_text(pdf):
    info, blocks = make_extractor(str(pdf)).extract(str(pdf))
    return clean_document(list(blocks), info), info


def test_alternating_headers_and_page_numbers_removed_heading_kept(alternating_pdf):
    res, _ = cleaned_text(alternating_pdf)
    body = " ".join(p.text for p in res.paragraphs)
    assert "Left Book Title" not in body
    assert "Right Chapter Title" not in body
    assert "quick brown fox" in body
    assert "Real Chapter Heading" in body  # once-off chapter heading is content
    skipped_text = " ".join(s.text for s in res.skipped)
    assert "Left Book Title" in skipped_text and "Right Chapter Title" in skipped_text
    reasons = {s.reason for s in res.skipped}
    assert reasons & {"header", "footer", "page_number"}


def test_watermark_removed(watermark_pdf):
    res, _ = cleaned_text(watermark_pdf)
    body = " ".join(p.text for p in res.paragraphs)
    assert "DRAFT-WATERMARK" not in body
    assert "genuine body sentence" in body
    assert any(s.reason == "watermark" for s in res.skipped)


def test_downloaded_from_footer_removed_metadata_never_read(downloaded_pdf):
    pipe = DocumentPipeline(str(downloaded_pdf))
    proc = pipe.collect()
    chunk_text = " ".join(c.text for c in proc.chunks)
    assert "Downloaded from spam.example on Jan 1" not in chunk_text
    assert "INTERNAL-METADATA-SHOULD-NOT-BE-READ" not in chunk_text
    assert "Synthetic Title" not in chunk_text  # title/author only if enabled
    proc2 = pipe.collect(read_title_and_author=True)
    assert proc2.intro_text.startswith("Synthetic Title")


def test_footnote_skipped_and_marker_removed(footnote_pdf):
    res, _ = cleaned_text(footnote_pdf)
    body = " ".join(p.text for p in res.paragraphs)
    assert "supported by evidence" in body
    assert "[2]" not in body
    assert "footnote with details" not in body


def test_precision_recall_on_alternating(alternating_pdf):
    res, _ = cleaned_text(alternating_pdf)
    body = " ".join(p.text for p in res.paragraphs)
    expected = ["quick brown fox", "Pack my box", "daft zebras", "Sphinx of black quartz"]
    recall = sum(s in body for s in expected) / len(expected)
    furniture = ["Left Book Title", "Right Chapter Title"]
    precision = 1.0 - sum(f in body for f in furniture) / len(furniture)
    assert recall == 1.0 and precision == 1.0
