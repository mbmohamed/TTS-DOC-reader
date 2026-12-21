"""Cleaner pipeline (see README 'Tuning the cleaner').

Order: watermark -> band furniture (positional, parity-clustered) -> page
numbers -> front matter / TOC / bibliography state machines -> parasite
patterns -> learned boilerplate -> OCR noise -> footnotes/captions/sidebars
-> heading classification -> paragraph reassembly (dehyphenation, column and
cross-page joins). Every removal produces a SkipRecord for the transparency
UI. Low-confidence mid-page repeats are kept and *flagged*, never deleted.
"""
from __future__ import annotations

import re
import statistics
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from ..blocks import Block, CleanResult, DocInfo, Paragraph, SkipRecord

DEFAULT_PATTERNS = [
    r"^copyright\b.*", r"all rights reserved", r"^printed in\b.*",
    r"\bISBN\b[: ]", r"\bLCCN\b[: ]", r"scanned by\b.*", r"digitized by google",
    r"digitised by google", r"downloaded from\b.*", r"uploaded by\b.*",
    r"licensed to\b.*", r"^confidential\b.*", r"free ebooks? at\b.*",
    r"download .*ebooks? (at|from)\b.*", r"subscribe to .*newsletter",
    r"^www\.\S+\s*$", r"^\S+@\S+\.\S+\s*$", r"^doi:\s*\S+\s*$",
]
ROMAN = r"[ivxlcdm]+"
PAGE_NUMBER_RE = re.compile(
    rf"^\s*(-?\s*\d+\s*-?|\d+\s*(of|/)\s*\d+|page\s+\d+(\s+of\s+\d+)?|{ROMAN}|\d+\s*[|]\s*.{{1,60}}|.{{1,60}}\s*[|]\s*\d+)\s*$",
    re.I,
)
DOT_LEADER_RE = re.compile(r"\.{3,}\s*\d{0,4}\s*$")
TOC_LINE_RE = re.compile(rf"^.+\s+(\d{{1,4}}|{ROMAN})\s*$", re.I)
HEADING_PATTERNS = {
    "toc": re.compile(r"^(table of contents|contents|list of figures|list of tables)\s*$", re.I),
    "bibliography": re.compile(r"^(bibliography|references|works cited|literature cited)\s*$", re.I),
    "dedication": re.compile(r"^dedication\s*$", re.I),
}
CAPTION_RE = re.compile(r"^(figure|fig\.|table|plate|illustration)\s*[\dIVX]+(\s*[:.])?\s+", re.I)
SUPERSCRIPT_TRANS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹ⁿ", "0123456789n")


@dataclass
class CleanerConfig:
    band_fraction: float = 0.10
    furniture_ratio: float = 0.30
    furniture_min_pages: int = 3
    skip_title_page: bool = True
    skip_copyright_page: bool = True
    skip_table_of_contents: bool = True
    skip_dedications: bool = False
    skip_footnotes: bool = True
    read_footnotes_at_paragraph_end: bool = False
    skip_captions: bool = True
    announce_figures: bool = False
    skip_sidebars: bool = True
    skip_bibliography: bool = True
    learned_boilerplate_midpage: str = "keep_flagged"  # keep_flagged|skip
    full_line_patterns: list[str] = field(default_factory=lambda: list(DEFAULT_PATTERNS))
    restored_fingerprints: set[str] = field(default_factory=set)
    extra_full_line_patterns: list[str] = field(default_factory=list)

    @classmethod
    def from_yaml(cls, data: dict) -> "CleanerConfig":
        fm = data.get("front_matter", {})
        body = data.get("body", {})
        return cls(
            skip_title_page=fm.get("skip_title_page", True),
            skip_copyright_page=fm.get("skip_copyright_page", True),
            skip_table_of_contents=fm.get("skip_table_of_contents", True),
            skip_dedications=fm.get("skip_dedications", False),
            skip_footnotes=body.get("skip_footnotes", True),
            read_footnotes_at_paragraph_end=body.get("read_footnotes_at_paragraph_end", False),
            skip_captions=body.get("skip_captions", True),
            announce_figures=body.get("announce_figures", False),
            skip_sidebars=body.get("skip_sidebars", True),
            skip_bibliography=body.get("skip_bibliography", True),
            learned_boilerplate_midpage=body.get("learned_boilerplate_midpage", "keep_flagged"),
            full_line_patterns=list(data.get("full_line_patterns") or DEFAULT_PATTERNS),
        )


def default_config_path() -> Path:
    here = Path(__file__).resolve()
    for parent in [here.parents[2], Path.cwd(), Path.home()]:
        cand = parent / "config" / "patterns.yaml"
        if cand.exists():
            return cand
    return here.parents[2] / "config" / "patterns.yaml"


def load_config(path: str | Path | None = None) -> CleanerConfig:
    p = Path(path) if path else default_config_path()
    if p.exists():
        return CleanerConfig.from_yaml(yaml.safe_load(p.read_text(encoding="utf-8")) or {})
    return CleanerConfig()


@dataclass
class DocumentProfile:
    page_count: int = 0
    median_font_size: float = 11.0
    band_counts: Counter = field(default_factory=Counter)  # (band,parity,fp)->pages
    pages_by_parity: Counter = field(default_factory=Counter)
    line_pages: Counter = field(default_factory=Counter)  # fp->pages anywhere
    # Adaptive furniture bands derived from this document's body extent:
    # some editions put the running header *below* the body (e.g. y~85%).
    body_top_fraction: float = 0.10
    body_bottom_fraction: float = 0.90
    title_pages: set[int] = field(default_factory=set)


class Cleaner:
    def __init__(self, config: CleanerConfig | None = None, info: DocInfo | None = None):
        self.config = config or CleanerConfig()
        self.info = info or DocInfo()
        pats = list(self.config.full_line_patterns) + list(self.config.extra_full_line_patterns)
        self._full_line = [re.compile(p, re.I) for p in pats]
        self.profile = DocumentProfile()
        self.skipped: list[SkipRecord] = []
        self.flagged: list[SkipRecord] = []

    # ---- pass 1: statistics only (cheap, streamable) ----
    def analyze(self, blocks: Iterable[Block]) -> DocumentProfile:
        sizes: list[float] = []
        seen_pages: set[int] = set()
        line_seen: dict[str, set[int]] = defaultdict(set)
        # lightweight per-block entries for the adaptive band computation
        entries: list[tuple] = []  # page, top_frac, bottom_frac, fp, font, width_frac
        page_chars: Counter = Counter()
        page_max_font: dict[int, float] = {}
        for b in blocks:
            if b.text.strip():
                sizes.append(b.font_size)
                page_chars[b.page] += len(b.text)
                page_max_font[b.page] = max(page_max_font.get(b.page, 0.0), b.font_size)
            seen_pages.add(b.page)
            fp = b.fingerprint()
            if fp:
                line_seen[fp].add(b.page)
            entries.append((b.page, b.top_fraction, b.bottom_fraction, fp, b.font_size,
                            b.bbox.width / b.page_width if b.page_width else 0.0))
        self.profile.page_count = max(seen_pages) if seen_pages else 0
        self.profile.median_font_size = statistics.median(sizes) if sizes else 11.0
        med = self.profile.median_font_size
        self.profile.pages_by_parity = Counter({p % 2: 0 for p in seen_pages})
        for p in seen_pages:
            self.profile.pages_by_parity[p % 2] += 1
        self.profile.line_pages = Counter({k: len(v) for k, v in line_seen.items()})
        # Adaptive body extent: median per-page extent of body-like lines
        # (near-median font, wide). Furniture lives outside this extent.
        tops: dict[int, float] = {}
        bottoms: dict[int, float] = {}
        for page, tf, bf, fp, fs, wf in entries:
            if fs >= 0.9 * med:  # furniture is typically set smaller than body type
                tops[page] = min(tops.get(page, 1.0), tf)
                bottoms[page] = max(bottoms.get(page, 0.0), bf)
        if tops:
            self.profile.body_top_fraction = statistics.median(tops.values())
        if bottoms:
            self.profile.body_bottom_fraction = statistics.median(bottoms.values())
        band_seen: dict[tuple, set[int]] = defaultdict(set)
        for page, tf, bf, fp, fs, wf in entries:
            if not fp:
                continue
            if bf > self.profile.body_bottom_fraction + 0.015:
                band_seen[("footer", page % 2, fp)].add(page)
            elif tf < self.profile.body_top_fraction - 0.015:
                band_seen[("header", page % 2, fp)].add(page)
            elif tf < self.config.band_fraction:
                band_seen[("header", page % 2, fp)].add(page)
            elif bf > 1.0 - self.config.band_fraction:
                band_seen[("footer", page % 2, fp)].add(page)
        self.profile.band_counts = Counter({k: len(v) for k, v in band_seen.items()})
        # Title pages: very early, sparse, display-sized type.
        self.profile.title_pages = {
            p for p in seen_pages if p <= 2 and page_chars.get(p, 0) < 400
            and page_max_font.get(p, 0.0) >= 1.5 * med
        }
        return self.profile

    def _band_of(self, b: Block) -> str | None:
        if b.bottom_fraction > self.profile.body_bottom_fraction + 0.015 \
                or b.bottom_fraction > 1.0 - self.config.band_fraction:
            return "footer"
        if b.top_fraction < self.profile.body_top_fraction - 0.015 \
                or b.top_fraction < self.config.band_fraction:
            return "header"
        return None

    def _is_heading_sized(self, b: Block) -> bool:
        med = self.profile.median_font_size or 11.0
        if b.kind == "heading":
            return True
        if b.font_size >= 1.2 * med:
            return True
        fname = (b.font_name or "").lower()
        return ("bold" in fname or "black" in fname or "heavy" in fname) and len(b.text) < 120

    def _furniture_threshold(self, parity: int) -> int:
        denom = self.profile.pages_by_parity.get(parity, self.profile.page_count)
        if not denom:
            return self.config.furniture_min_pages
        # min pages, clamped so tiny documents can still qualify per parity
        return max(min(self.config.furniture_min_pages, denom),
                   int(round(self.config.furniture_ratio * denom)))

    @staticmethod
    def _is_toc_line(text: str) -> bool:
        line = text.strip()
        if not line or len(line) > 120:
            return False
        return bool(TOC_LINE_RE.match(line))

    # ---- per-block classification ----
    def classify(self, b: Block, state: dict) -> tuple[bool, str | None, float, dict]:
        """Return (keep, reason, score, features). Mutates section state."""
        # drop control chars and private-use-area glyphs (often page-number dingbats)
        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ue000-\uf8ff]", "", b.text).strip()
        fp = b.fingerprint()
        med = self.profile.median_font_size or 11.0
        if not text:
            return False, "page_number", 1.0, {"empty": True}
        if fp in self.config.restored_fingerprints:
            return True, None, 0.0, {"restored": True}

        # watermarks: rotated/diagonal, or pale repeated text
        if abs(b.rotation) > 15:
            return False, "watermark", 0.92, {"rotation": b.rotation}
        r, g, bl = (b.color >> 16) & 255, (b.color >> 8) & 255, b.color & 255
        repeated_anywhere = self.profile.line_pages.get(fp, 0) >= max(3, 0.3 * max(1, self.profile.page_count))
        if b.color and r > 200 and g > 200 and bl > 200 and repeated_anywhere:
            return False, "watermark", 0.85, {"color": hex(b.color), "pages": self.profile.line_pages.get(fp, 0)}

        # section state machines (bibliography / TOC / dedication)
        is_heading = self._is_heading_sized(b)
        if self.config.skip_bibliography and HEADING_PATTERNS["bibliography"].match(text):
            state["bibliography"] = True
            return False, "bibliography", 0.95, {}
        if state.get("bibliography"):
            if is_heading and not HEADING_PATTERNS["bibliography"].match(text):
                state["bibliography"] = False  # fall through: keep this heading
            else:
                return False, "bibliography", 0.9, {"section": True}
        if self.config.skip_table_of_contents and HEADING_PATTERNS["toc"].match(text):
            state["toc"] = True
            state["toc_page"] = b.page
            return False, "toc", 0.95, {}
        if state.get("toc"):
            if DOT_LEADER_RE.search(text) or self._is_toc_line(text):
                return False, "toc", 0.9, {"dot_leader": bool(DOT_LEADER_RE.search(text))}
            if is_heading and b.page > state.get("toc_page", b.page):
                state["toc"] = False
            elif b.page > state.get("toc_page", b.page) + 8:
                state["toc"] = False  # safety: never swallow a whole book
            else:
                # short lines on TOC pages are TOC entries; body starts later
                if len(text) < 110:
                    return False, "toc", 0.75, {"toc_page_line": True}
                state["toc"] = False
        if self.config.skip_dedications and HEADING_PATTERNS["dedication"].match(text):
            state["dedication"] = True
            return False, "front_matter", 0.9, {"dedication": True}
        if state.get("dedication"):
            if is_heading:
                state["dedication"] = False
            else:
                return False, "front_matter", 0.85, {"dedication_section": True}

        # title page(s) and copyright lines
        if self.config.skip_title_page and b.page in self.profile.title_pages \
                and self.profile.page_count > 3:
            return False, "front_matter", 0.9, {"title_page": True}
        if self.config.skip_copyright_page:
            if re.search(r"\b(copyright|isbn|lccn|library of congress|all rights reserved|printed in)\b", text, re.I) \
                    and len(text) < 220:
                return False, "metadata", 0.92, {"copyright_line": True}

        # running header/footer + page numbers (positional, parity clustered)
        band = self._band_of(b)
        if band and PAGE_NUMBER_RE.match(text) and (not is_heading or re.search(r"\d", text)):
            return False, "page_number", 0.98, {"band": band}
        if PAGE_NUMBER_RE.match(text) and len(text) <= 90 and (band or b.page > 1) \
                and not self._is_heading_sized(b):
            # heading-sized roman numerals ("Chapter I" on a chapter page) are content
            return False, "page_number", 0.9, {"band": band}
        if band and fp and not is_heading:
            count = self.profile.band_counts.get((band, b.page % 2, fp), 0)
            if count >= self._furniture_threshold(b.page % 2):
                return False, band, 0.95, {"band": band, "pages": count, "parity": b.page % 2}

        # parasite patterns (short blocks only: never gut a long body block)
        if len(text) <= 200:
            for pat in self._full_line:
                if pat.search(text):
                    return False, "parasite", 0.93, {"pattern": pat.pattern}
            if re.match(r"^(https?://|www\.)\S+$", text) or re.match(r"^\S+@\S+\.\S+$", text):
                return False, "parasite", 0.95, {"standalone_link": True}

        # OCR / scanner noise
        if len(text) >= 12:
            nonalnum = sum(not ch.isalnum() and not ch.isspace() for ch in text) / len(text)
            alpha = sum(ch.isalpha() for ch in text) / len(text)
            if nonalnum > 0.40 and alpha < 0.40:
                return False, "ocr_noise", 0.82, {"nonalnum_ratio": round(nonalnum, 2)}

        # learned boilerplate repeated anywhere
        if fp and repeated_anywhere and not is_heading:
            return (False, "learned_boilerplate", 0.8, {"pages": self.profile.line_pages.get(fp, 0), "midpage": True}) \
                if self.config.learned_boilerplate_midpage == "skip" else \
                (True, "learned_boilerplate", 0.8, {"pages": self.profile.line_pages.get(fp, 0), "midpage": True})

        # footnotes: small type near the page bottom
        if self.config.skip_footnotes and b.font_size < 0.85 * med and b.bottom_fraction > 0.78 \
                and (re.match(r"^(\d+[.)]|[*\u2020\u2021])\s", text) or b.kind == "footnote"):
            return False, "footnote", 0.88, {"font_size": b.font_size, "median": med}

        # captions / figures / tables
        if CAPTION_RE.match(text):
            if self.config.announce_figures:
                return True, None, 0.0, {"caption_announced": True}
            if self.config.skip_captions:
                return False, "caption", 0.85, {}
            return True, None, 0.0, {}

        # sidebars / marginalia: off-size type in a narrow marginal column
        if self.config.skip_sidebars and not is_heading:
            narrow = b.bbox.width < 0.45 * b.page_width
            marginal = b.bbox.x0 > 0.55 * b.page_width or b.bbox.x0 < 0.08 * b.page_width
            offsize = b.font_size < 0.85 * med or b.font_size > 1.15 * med
            if narrow and marginal and offsize and len(text) < 300:
                return False, "sidebar", 0.7, {"width_frac": round(b.bbox.width / max(1.0, b.page_width), 2)}

        b.kind = "heading" if is_heading else b.kind
        return True, None, 0.0, {}

    # ---- paragraph assembly ----
    @staticmethod
    def _join(a: str, b: str) -> str:
        if not a:
            return b
        if re.search(r"[A-Za-z]-$", a) and b[:1].islower():
            return a[:-1] + b  # informa- + tion -> information
        if a.endswith(("—", "–")) and b[:1].islower():
            return a + b
        return a + " " + b

    @staticmethod
    def _clean_inline(text: str) -> str:
        text = text.translate(SUPERSCRIPT_TRANS)
        text = re.sub(r"\[\d+\]", "", text)
        text = re.sub(r"https?://\S+|www\.\S+", "", text)
        text = re.sub(r"\S+@\S+\.\S+", "", text)
        text = DOT_LEADER_RE.sub("", text)
        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ue000-\uf8ff]", "", text)
        return re.sub(r"\s+", " ", text).strip()

    def iter_paragraphs(self, blocks: Iterable[Block]) -> Iterator[Paragraph]:
        from dataclasses import replace as _replace
        state: dict = {"bibliography": False, "toc": False, "dedication": False}
        cur: list[Block] = []
        cur_kind = "body"
        pending_prefix = ""  # drop-cap letter held for the next body line
        med = self.profile.median_font_size or 11.0

        def flush() -> Paragraph | None:
            if not cur:
                return None
            text = ""
            for blk in cur:
                text = self._join(text, self._clean_inline(blk.text))
            text = self._clean_inline(text)
            if not text:
                return None
            return Paragraph(text=text, block_ids=[b.id for b in cur],
                             page_start=cur[0].page, page_end=cur[-1].page, kind=cur_kind)

        for b in sorted(blocks, key=lambda x: x.reading_order):
            keep, reason, score, feats = self.classify(b, state)
            if not keep:
                self.skipped.append(SkipRecord(b.id, b.page, reason or "parasite",
                                               b.text.strip(), score, feats, "skip", b.fingerprint()))
                cur_para = None
                if cur and b.kind == "heading":
                    p = flush(); cur = []
                    if p: yield p
                continue
            if reason == "learned_boilerplate":
                self.flagged.append(SkipRecord(b.id, b.page, reason, b.text.strip(), score, feats, "keep_flagged", b.fingerprint()))
            # drop cap: 1-2 huge glyphs are the first letter(s) of the body line
            clean_txt = self._clean_inline(b.text)
            if len(clean_txt) <= 2 and b.font_size >= 2.0 * med and clean_txt.isalpha():
                if pending_prefix:
                    # previous held glyph was a chapter numeral heading, not a drop cap
                    if cur:
                        p = flush(); cur = []
                        if p: yield p
                    yield Paragraph(text=pending_prefix, block_ids=[], page_start=b.page,
                                    page_end=b.page, kind="heading")
                pending_prefix = clean_txt
                continue
            if pending_prefix and not (b.kind == "heading" or self._is_heading_sized(b)):
                b = _replace(b, text=f"{pending_prefix} {b.text}")
                pending_prefix = ""
            if b.kind == "heading" or self._is_heading_sized(b):
                if cur:
                    p = flush(); cur = []
                    if p: yield p
                cur = [b]; cur_kind = "heading"
                p = flush(); cur = []
                if p: yield p
                cur_kind = "body"
                continue
            if cur:
                prev = cur[-1]
                gap = b.bbox.y0 - prev.bbox.y1
                same_page = b.page == prev.page
                break_para = False
                if b.column != prev.column:
                    break_para = True
                elif same_page and gap > max(12.0, 1.9 * max(1.0, prev.bbox.height)):
                    break_para = True
                elif same_page and b.bbox.x0 > prev.bbox.x0 + 10 \
                        and re.search(r"[.!?:;\"'\u201d)]\s*$", prev.text):
                    break_para = True  # first-line indent starts a new paragraph
                elif not same_page and re.search(r"[.!?:;\"'\u201d)]\s*$", prev.text):
                    break_para = True  # new page, previous sentence complete
                if break_para:
                    p = flush(); cur = []
                    if p: yield p
            cur.append(b)
        if cur:
            p = flush()
            if p: yield p

    def clean_document(self, block_factory: Callable[[], Iterable[Block]]) -> CleanResult:
        self.analyze(block_factory())
        paras = list(self.iter_paragraphs(block_factory()))
        return CleanResult(paragraphs=paras, skipped=list(self.skipped), flagged=list(self.flagged),
                           doc_info=self.info, median_font_size=self.profile.median_font_size,
                           page_count=self.profile.page_count)


def clean_document(blocks: list[Block], info: DocInfo | None = None,
                   config: CleanerConfig | None = None) -> CleanResult:
    info = info or DocInfo(page_count=max((b.page for b in blocks), default=0))
    if not info.page_count:
        info.page_count = max((b.page for b in blocks), default=0)
    return Cleaner(config, info).clean_document(lambda: iter(blocks))