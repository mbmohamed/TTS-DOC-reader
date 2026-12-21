from tts_doc_reader.blocks import Paragraph
from tts_doc_reader.segmenter import segment_paragraph, split_sentences


def test_no_split_on_abbrev_initials_decimals():
    s = split_sentences("Dr. Smith met J. R. R. Tolkien. It cost 3.5 dollars. Fig. 3 shows e.g. cats.")
    assert s == ["Dr. Smith met J. R. R. Tolkien.", "It cost 3.5 dollars.", "Fig. 3 shows e.g. cats."]


def test_chunks_within_bounds():
    text = " ".join(["This is a reasonably long sentence that keeps going and going here."] * 12)
    chunks = segment_paragraph(Paragraph(text=text, block_ids=["b1"], page_start=3, page_end=3))
    assert chunks
    assert all(len(c.text) <= 250 for c in chunks)
    assert all(c.block_ids == ["b1"] and c.page_start == 3 for c in chunks)
    assert chunks[0].boundary == "paragraph"


def test_heading_chunk_not_packed():
    chunks = segment_paragraph(Paragraph(text="Chapter One", kind="heading"))
    assert len(chunks) == 1 and chunks[0].boundary == "heading"
