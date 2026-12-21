"""Extractor base: every adapter yields Blocks with layout, lazy by page."""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from ..blocks import Block, BBox, DocInfo


class Extractor:
    """Interface: extract(source) -> (DocInfo, Iterator[Block]).

    `source` is a filesystem path (str/Path) or raw bytes for in-memory uploads.
    Implementations must stream page-by-page; never materialise a whole
    500-page document at once (the factory may be re-invoked for pass 2).
    """

    def extract(self, source, *, filename: str = "") -> tuple[DocInfo, Iterator[Block]]:
        raise NotImplementedError


def synth_bbox(index_on_page: int, page_width: float = 612.0, page_height: float = 792.0,
               line_height: float = 14.0, top: float = 72.0) -> BBox:
    y0 = top + (index_on_page % 40) * line_height
    return BBox(36.0, y0, page_width - 36.0, y0 + line_height)


def assign_reading_order(blocks: list[Block], start: int) -> int:
    """Sort one page by (column, y, x) and number blocks. Returns next counter."""
    blocks_sorted = sorted(blocks, key=lambda b: (b.column, b.bbox.y0, b.bbox.x0))
    for b in blocks_sorted:
        b.reading_order = start
        start += 1
    return start


def assign_columns(blocks: list[Block], page_width: float) -> None:
    """Detect a 2-column layout via a vertical gutter in the middle band.

    Only splits when a clear gutter exists (many blocks fully on each side,
    few crossing it), so single-column pages are never mis-split."""
    # only reasonably narrow lines can be column text (headings/full-width
    # lines must not trigger a split)
    blocks = [b for b in blocks if b.bbox.width <= 0.65 * page_width] or blocks
    if len(blocks) < 4 or page_width <= 0:
        return
    best = None
    gx = int(0.30 * page_width)
    while gx < 0.70 * page_width:
        gx += max(4, int(0.02 * page_width))
        left = sum(1 for b in blocks if b.bbox.x1 <= gx + 2)
        right = sum(1 for b in blocks if b.bbox.x0 >= gx - 2)
        cross = len(blocks) - left - right
        if left >= 0.2 * len(blocks) and right >= 0.2 * len(blocks) and cross <= 0.1 * len(blocks):
            score = min(left, right) - cross
            if best is None or score > best[0]:
                best = (score, gx)
    if best is None:
        return
    gx = best[1]
    for b in blocks:
        b.column = 0 if b.bbox.center_x < gx else 1


def is_garbage_text(text: str) -> bool:
    """True if a text layer looks like scanner noise rather than words."""
    if not text.strip():
        return True
    alnum = sum(ch.isalnum() for ch in text)
    alpha = sum(ch.isalpha() for ch in text)
    if len(text) >= 20 and alnum / len(text) < 0.55:
        return True
    if alpha < 10 and len(text) > 30:
        return True
    return False


def source_name(source, filename: str = "") -> str:
    if filename:
        return filename
    if isinstance(source, (str, Path)):
        return Path(source).name
    return "upload"
