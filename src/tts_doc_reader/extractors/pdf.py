"""PDF extractor (PyMuPDF): line-level Blocks with font/bbox/rotation."""
from __future__ import annotations

import math
from collections.abc import Iterator
from pathlib import Path

from ..blocks import Block, BBox, DocInfo
from .base import Extractor, assign_columns, assign_reading_order, is_garbage_text
from .ocr import ocr_page

try:
    import pymupdf
except ImportError:  # older installs
    import fitz as pymupdf  # type: ignore


class PdfExtractor(Extractor):
    def __init__(self, ocr_fallback: bool = True):
        self.ocr_fallback = ocr_fallback

    def extract(self, source, *, filename: str = "") -> tuple[DocInfo, Iterator[Block]]:
        if isinstance(source, (bytes, bytearray)):
            doc = pymupdf.open(stream=bytes(source), filetype="pdf")
            name = filename or "upload.pdf"
        else:
            doc = pymupdf.open(str(source))
            name = filename or Path(source).name
        meta = doc.metadata or {}
        info = DocInfo(
            title=meta.get("title") or "", author=meta.get("author") or "",
            page_count=len(doc), source_path=name,
            metadata={k: v for k, v in meta.items() if v},
        )
        return info, self._blocks(doc)

    def _blocks(self, doc) -> Iterator[Block]:
        counter = 0
        for pno in range(len(doc)):
            page = doc[pno]
            blocks = self._page_blocks(page, pno + 1)
            assign_columns(blocks, page.rect.width)
            counter = assign_reading_order(blocks, counter)
            yield from sorted(blocks, key=lambda b: b.reading_order)
        doc.close()

    def _page_blocks(self, page, page_no: int) -> list[Block]:
        rect = page.rect
        text_len = 0
        blocks: list[Block] = []
        try:
            data = page.get_text("dict", flags=0)
        except Exception:
            data = {"blocks": []}
        for blk in data.get("blocks", []):
            if blk.get("type") != 0:
                continue  # image block: skipped by design (captions handled later)
            for line in blk.get("lines", []):
                spans = [s for s in line.get("spans", []) if s.get("text", "").strip()]
                if not spans:
                    continue
                text = "".join(s["text"] for s in spans).strip()
                if not text:
                    continue
                text_len += len(text)
                # dominant span by length defines font metrics for the line
                main = max(spans, key=lambda s: len(s["text"]))
                direction = line.get("dir", (1, 0))
                rotation = math.degrees(math.atan2(direction[1], direction[0])) if direction else 0.0
                bbox = line.get("bbox") or spans[0].get("bbox", (0, 0, 0, 0))
                blocks.append(Block(
                    text=text, page=page_no,
                    bbox=BBox(float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])),
                    font_size=float(main.get("size", 11.0)),
                    font_name=str(main.get("font", "")),
                    flags=int(main.get("flags", 0)),
                    rotation=rotation,
                    color=int(main.get("color", 0) or 0),
                    page_width=rect.width, page_height=rect.height,
                    source="pdf",
                ))
        needs_ocr = text_len < 40
        if not needs_ocr and blocks:
            sample = " ".join(b.text for b in blocks)
            needs_ocr = is_garbage_text(sample) and len(sample) > 100
        if needs_ocr and self.ocr_fallback:
            ocr_blocks = ocr_page(page, page_no)
            joined = " ".join(b.text for b in ocr_blocks)
            if len(joined) > text_len:
                return ocr_blocks
        return blocks
