"""EPUB / DOCX / HTML / TXT adapters returning the same Block shape."""
from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Iterator
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree as ET

from ..blocks import Block, DocInfo
from .base import Extractor, assign_reading_order, synth_bbox

HEADING_SIZES = {"h1": 24.0, "h2": 19.0, "h3": 16.0, "h4": 13.0, "h5": 12.0, "h6": 11.0}
BLOCK_TAGS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "div", "section", "article", "td", "pre"}


def _blocks_from_html_text(html: str, page: int, source: str, start_order: int):
    """Yield (blocks, next_order) for one HTML document fragment."""
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style", "nav", "header", "footer"]):
            tag.decompose()
        blocks = []
        idx = 0
        for el in soup.find_all(list(BLOCK_TAGS)):
            if el.find(BLOCK_TAGS) and el.name in ("div", "section", "article"):
                continue  # container; its children are the blocks
            text = re.sub(r"\s+", " ", el.get_text(" ")).strip()
            if not text:
                continue
            kind = "heading" if el.name in HEADING_SIZES else "body"
            blocks.append(Block(text=text, page=page, bbox=synth_bbox(idx),
                                font_size=HEADING_SIZES.get(el.name, 11.0),
                                kind=kind, source=source))
            idx += 1
        return blocks
    except ImportError:
        parser = _SimpleHTMLParser()
        parser.feed(html)
        blocks = []
        for i, (tag, text) in enumerate(parser.items):
            blocks.append(Block(text=text, page=page, bbox=synth_bbox(i),
                                font_size=HEADING_SIZES.get(tag, 11.0),
                                kind="heading" if tag in HEADING_SIZES else "body",
                                source=source))
        return blocks


class _SimpleHTMLParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items: list[tuple[str, str]] = []
        self._stack: list[str] = []
        self._buf: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in BLOCK_TAGS:
            if self._stack:
                self._flush()
            self._stack.append(tag)

    def handle_endtag(self, tag):
        if tag in BLOCK_TAGS and self._stack and self._stack[-1] == tag:
            self._flush()
            self._stack.pop()

    def handle_data(self, data):
        if self._stack:
            self._buf.append(data)

    def _flush(self):
        text = re.sub(r"\s+", " ", " ".join(self._buf)).strip()
        if text and self._stack:
            self.items.append((self._stack[-1], text))
        self._buf = []


class EpubExtractor(Extractor):
    def extract(self, source, *, filename=""):
        data = bytes(source) if isinstance(source, (bytes, bytearray)) else Path(source).read_bytes()
        zf = zipfile.ZipFile(io.BytesIO(data))
        info = DocInfo(source_path=filename or "book.epub", page_count=0, metadata={})
        chapters = _epub_spine(zf, info)
        info.page_count = len(chapters)

        def gen():
            counter = 0
            for page, html in enumerate(chapters, start=1):
                blocks = _blocks_from_html_text(html, page, "epub", counter)
                counter = assign_reading_order(blocks, counter)
                yield from blocks

        return info, gen()


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _epub_spine(zf: zipfile.ZipFile, info: DocInfo) -> list[str]:
    container = ET.fromstring(zf.read("META-INF/container.xml"))
    rootfile = next(el for el in container.iter() if _local(el.tag) == "rootfile")
    opf_path = rootfile.get("full-path")
    opf = ET.fromstring(zf.read(opf_path))
    base = str(Path(opf_path).parent)
    manifest, spine = {}, []
    title = author = ""
    for el in opf.iter():
        name = _local(el.tag)
        if name == "item":
            manifest[el.get("id")] = el.get("href")
        elif name == "itemref":
            spine.append(el.get("idref"))
        elif name == "meta" and el.get("name") in ("dc:title", "dc:creator"):
            if el.get("name") == "dc:title":
                title = (el.text or "").strip()
            else:
                author = (el.text or "").strip()
        elif name in ("title", "creator"):
            # OPF 2.x uses dc:title / dc:creator elements
            if name == "title" and not title:
                title = (el.text or "").strip()
            elif name == "creator" and not author:
                author = (el.text or "").strip()
    info.title, info.author = title, author
    out = []
    for ref in spine:
        href = manifest.get(ref)
        if not href:
            continue
        path = href if href.startswith("/") else f"{base}/{href}" if base != "." else href
        try:
            out.append(zf.read(path).decode("utf-8", "replace"))
        except KeyError:
            continue
    return out


class DocxExtractor(Extractor):
    NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}

    def extract(self, source, *, filename=""):
        data = bytes(source) if isinstance(source, (bytes, bytearray)) else Path(source).read_bytes()
        zf = zipfile.ZipFile(io.BytesIO(data))
        root = ET.fromstring(zf.read("word/document.xml"))
        info = DocInfo(source_path=filename or "document.docx", page_count=1)
        blocks: list[Block] = []
        idx = 0
        for p in root.iter(f"{{{self.NS['w']}}}p"):
            style_el = p.find(".//w:pStyle", self.NS)
            style = style_el.get(f"{{{self.NS['w']}}}val", "") if style_el is not None else ""
            text_parts, size, bold = [], 11.0, False
            for t in p.iter(f"{{{self.NS['w']}}}t"):
                text_parts.append(t.text or "")
            sz = p.find(".//w:sz", self.NS)
            if sz is not None:
                try:
                    size = float(sz.get(f"{{{self.NS['w']}}}val")) / 2.0
                except Exception:
                    pass
            if p.find(".//w:b", self.NS) is not None:
                bold = True
            text = re.sub(r"\s+", " ", "".join(text_parts)).strip()
            if not text:
                continue
            is_head = style.lower().startswith("heading") or style.lower().startswith("title")
            if is_head and size <= 11.0:
                size = 18.0 if "1" in style else 14.0
            blocks.append(Block(text=text, page=1, bbox=synth_bbox(idx), font_size=size,
                                font_name="bold" if bold else "", kind="heading" if is_head else "body",
                                source="docx"))
            idx += 1
        assign_reading_order(blocks, 0)
        return info, iter(blocks)


class HtmlExtractor(Extractor):
    def extract(self, source, *, filename=""):
        html = (bytes(source).decode("utf-8", "replace") if isinstance(source, (bytes, bytearray))
                else Path(source).read_text(encoding="utf-8", errors="replace"))
        m = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
        info = DocInfo(title=re.sub(r"\s+", " ", m.group(1)).strip() if m else "",
                       source_path=filename or "page.html", page_count=1)
        blocks = _blocks_from_html_text(html, 1, "html", 0)
        assign_reading_order(blocks, 0)
        return info, iter(blocks)


class TxtExtractor(Extractor):
    def extract(self, source, *, filename=""):
        text = (bytes(source).decode("utf-8", "replace") if isinstance(source, (bytes, bytearray))
                else Path(source).read_text(encoding="utf-8", errors="replace"))
        pages = text.split("\f") or [text]
        info = DocInfo(source_path=filename or "document.txt", page_count=len(pages))
        blocks: list[Block] = []
        order = 0
        for pno, page_text in enumerate(pages, start=1):
            idx = 0
            for para in re.split(r"\n\s*\n", page_text):
                for line in para.splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    blocks.append(Block(text=line, page=pno, bbox=synth_bbox(idx), source="txt"))
                    idx += 1
                    order += 1
            blocks_p = blocks
        assign_reading_order(blocks, 0)
        return info, iter(blocks)
