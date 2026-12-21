"""Shared data types. Nothing is flattened to plain text before cleaning:
every Block keeps page, bounding box, font and reading-order information so
the Cleaner can tell running headers from real headings."""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


@dataclass
class BBox:
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def width(self) -> float:
        return max(0.0, self.x1 - self.x0)

    @property
    def height(self) -> float:
        return max(0.0, self.y1 - self.y0)

    @property
    def center_x(self) -> float:
        return (self.x0 + self.x1) / 2.0


@dataclass
class Block:
    text: str
    page: int  # 1-based
    bbox: BBox
    font_size: float = 11.0
    font_name: str = ""
    flags: int = 0  # extractor-specific bits (e.g. superscript bit from PDF spans)
    rotation: float = 0.0  # degrees; non-zero diagonal text is a watermark suspect
    color: int = 0  # sRGB int as reported by extractor (0 = black)
    page_width: float = 612.0
    page_height: float = 792.0
    column: int = 0
    reading_order: int = 0
    kind: str = "body"  # body|heading|caption|footnote|sidebar (cleaner-assigned)
    source: str = "pdf"
    id: str = field(default_factory=_new_id)

    @property
    def top_fraction(self) -> float:
        return self.bbox.y0 / self.page_height if self.page_height else 0.0

    @property
    def bottom_fraction(self) -> float:
        return self.bbox.y1 / self.page_height if self.page_height else 1.0

    def fingerprint(self) -> str:
        """Digit-normalised fuzzy fingerprint for repeated-line detection."""
        t = self.text.lower()
        t = re.sub(r"\d+", "#", t)
        t = re.sub(r"[^a-z# ]+", " ", t)
        return re.sub(r"\s+", " ", t).strip()


@dataclass
class Paragraph:
    text: str
    block_ids: list[str] = field(default_factory=list)
    page_start: int = 1
    page_end: int = 1
    kind: str = "body"  # body|heading
    column: int = 0


@dataclass
class Chunk:
    """Sentence-level unit sent to TTS, mapped back to source position."""
    text: str
    block_ids: list[str] = field(default_factory=list)
    page_start: int = 1
    page_end: int = 1
    char_offset: int = 0  # offset within its paragraph (normalised text)
    boundary: str = "sentence"  # sentence|paragraph|heading
    index: int = 0
    id: str = field(default_factory=_new_id)


@dataclass
class SkipRecord:
    block_id: str
    page: int
    reason: str  # header|footer|page_number|boilerplate|metadata|parasite|footnote|caption|sidebar|bibliography|toc|front_matter|watermark|ocr_noise|learned_boilerplate
    text: str
    score: float = 1.0  # detection confidence 0..1 (shown in debug mode)
    features: dict = field(default_factory=dict)
    action: str = "skip"  # skip|keep_flagged
    fingerprint: str = ""

    def to_dict(self) -> dict:
        return {
            "block_id": self.block_id, "page": self.page, "reason": self.reason,
            "text": self.text[:300], "score": self.score, "features": self.features,
            "action": self.action, "fingerprint": self.fingerprint,
        }


@dataclass
class DocInfo:
    title: str = ""
    author: str = ""
    page_count: int = 0
    source_path: str = ""
    metadata: dict = field(default_factory=dict)


@dataclass
class CleanResult:
    paragraphs: list[Paragraph]
    skipped: list[SkipRecord]
    flagged: list[SkipRecord]
    doc_info: DocInfo
    median_font_size: float = 11.0
    page_count: int = 0
