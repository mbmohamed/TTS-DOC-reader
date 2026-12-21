"""Segmenter: sentence-level chunks of ~100-250 chars for TTS.

Does not split on abbreviations (Fig., e.g., Dr.), initials, or decimals.
Each Chunk keeps its paragraph's block ids and page span.
"""
from __future__ import annotations

import re

from .blocks import Chunk, Paragraph

ABBREV = {
    "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "vs", "etc", "e.g", "i.e",
    "fig", "figs", "no", "nos", "vol", "pp", "p", "ed", "al", "ca", "cf", "approx",
    "dept", "est", "inc", "ltd", "u.s", "u.k", "u.s.a", "jan", "feb", "mar", "apr",
    "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec",
}
MIN_CHARS = 100
MAX_CHARS = 250
TARGET_CHARS = 150


def split_sentences(text: str) -> list[str]:
    sentences: list[str] = []
    start = 0
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in ".!?":
            # decimal point between digits
            if ch == "." and 0 < i < n - 1 and text[i - 1].isdigit() and text[i + 1].isdigit():
                i += 1
                continue
            # look back for abbreviation / initial before this period
            if ch == ".":
                before = text[max(start, i - 12):i]
                tok_m = re.search(r"([A-Za-z.]+)$", before)
                tok = tok_m.group(1) if tok_m else ""
                low = tok.lower().rstrip(".")
                if low in ABBREV or re.fullmatch(r"[A-Z]", tok or ""):
                    i += 1
                    continue
                # ellipsis: "..." handled by requiring space/end after the run
                j = i
                while j < n and text[j] == ".":
                    j += 1
                if j - i > 1:
                    i = j - 1
                    # fall through with i at last dot; boundary decided below by lookahead
                    i = j
                    if i >= n or text[i].isspace():
                        seg = text[start:i].strip()
                        if seg:
                            sentences.append(seg)
                        start = i
                    continue
            # boundary if next char is space+capital/quote/digit, closing quote, or end
            j = i + 1
            if j < n and text[j] in "\"')\u201d\u2019":
                j += 1
            if j >= n:
                seg = text[start:j].strip()
                if seg:
                    sentences.append(seg)
                start = j
                break
            if text[j].isspace():
                k = j
                while k < n and text[k].isspace():
                    k += 1
                if k >= n or text[k].isupper() or text[k].isdigit() or text[k] in "\"'\u201c(":
                    seg = text[start:j].strip()
                    if seg:
                        sentences.append(seg)
                    start = k
                    i = k
                    continue
            i += 1
        else:
            i += 1
    tail = text[start:].strip()
    if tail:
        sentences.append(tail)
    return sentences


def _hard_split(sentence: str) -> list[str]:
    """Split an over-long sentence at clause boundaries, else by words."""
    if len(sentence) <= MAX_CHARS:
        return [sentence]
    parts: list[str] = []
    cur = ""
    clauses = re.split(r"(?<=[;,])\s+", sentence)
    for cl in clauses:
        if len(cur) + len(cl) + 1 <= MAX_CHARS:
            cur = f"{cur} {cl}".strip()
        else:
            if cur:
                parts.append(cur)
            cur = cl
            while len(cur) > MAX_CHARS:
                cut = cur.rfind(" ", 0, MAX_CHARS)
                if cut <= 0:
                    cut = MAX_CHARS
                parts.append(cur[:cut].strip())
                cur = cur[cut:].strip()
    if cur:
        parts.append(cur)
    return [p for p in parts if p]


def segment_paragraph(para: Paragraph, *, start_index: int = 0) -> list[Chunk]:
    chunks: list[Chunk] = []
    if para.kind == "heading":
        text = para.text.strip()
        if text:
            chunks.append(Chunk(text=text, block_ids=list(para.block_ids),
                                page_start=para.page_start, page_end=para.page_end,
                                char_offset=0, boundary="heading", index=start_index))
        return chunks
    sentences = split_sentences(para.text)
    buf = ""
    buf_offset = 0
    pos = 0  # char offset of current sentence in paragraph text
    offsets: list[int] = []
    running = para.text
    idx_of = 0
    for sent in sentences:
        found = running.find(sent, idx_of)
        offsets.append(found if found >= 0 else pos)
        idx_of = (found + len(sent)) if found >= 0 else pos + len(sent)
        pos = idx_of
    for sent, off in zip(sentences, offsets):
        for piece in _hard_split(sent):
            if buf and len(buf) + 1 + len(piece) > MAX_CHARS and len(buf) >= MIN_CHARS:
                chunks.append(Chunk(text=buf, block_ids=list(para.block_ids),
                                    page_start=para.page_start, page_end=para.page_end,
                                    char_offset=buf_offset,
                                    boundary="paragraph" if not chunks else "sentence",
                                    index=start_index + len(chunks)))
                buf = ""
            if not buf:
                buf_offset = off
            buf = f"{buf} {piece}".strip() if buf else piece
            if len(buf) >= TARGET_CHARS:
                chunks.append(Chunk(text=buf, block_ids=list(para.block_ids),
                                    page_start=para.page_start, page_end=para.page_end,
                                    char_offset=buf_offset,
                                    boundary="paragraph" if not chunks else "sentence",
                                    index=start_index + len(chunks)))
                buf = ""
    if buf:
        chunks.append(Chunk(text=buf, block_ids=list(para.block_ids),
                            page_start=para.page_start, page_end=para.page_end,
                            char_offset=buf_offset,
                            boundary="paragraph" if not chunks else "sentence",
                            index=start_index + len(chunks)))
    return chunks


def segment_paragraphs(paragraphs: list[Paragraph]) -> list[Chunk]:
    out: list[Chunk] = []
    for para in paragraphs:
        out.extend(segment_paragraph(para, start_index=len(out)))
    for i, c in enumerate(out):
        c.index = i
    return out
