"""Extractor factory by file extension / magic bytes."""
from __future__ import annotations

from .adapters import DocxExtractor, EpubExtractor, HtmlExtractor, TxtExtractor
from .base import Extractor
from .pdf import PdfExtractor

__all__ = ["Extractor", "PdfExtractor", "EpubExtractor", "DocxExtractor",
           "HtmlExtractor", "TxtExtractor", "make_extractor"]


def make_extractor(source, filename: str = "") -> Extractor:
    name = (filename or (str(source) if isinstance(source, str) else "")).lower()
    if isinstance(source, (bytes, bytearray)):
        if source[:5] == b"%PDF-":
            return PdfExtractor()
        if source[:2] == b"PK":  # zip: epub or docx; sniff container
            import io, zipfile
            try:
                names = zipfile.ZipFile(io.BytesIO(bytes(source))).namelist()
                if "META-INF/container.xml" in names:
                    return EpubExtractor()
                return DocxExtractor()
            except Exception:
                return TxtExtractor()
        return HtmlExtractor() if b"<html" in bytes(source[:2048]).lower() else TxtExtractor()
    ext = name.rsplit(".", 1)[-1] if "." in name else ""
    return {
        "pdf": PdfExtractor, "epub": EpubExtractor, "docx": DocxExtractor,
        "html": HtmlExtractor, "htm": HtmlExtractor, "txt": TxtExtractor,
    }.get(ext, PdfExtractor)()
