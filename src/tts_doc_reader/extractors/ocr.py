"""OCR fallback via the `tesseract` binary (stdin -> stdout TSV).

No temp files holding user documents are needed: the rendered page PNG is
piped on stdin and the TSV comes back on stdout. Produces the same Block
shape as the text-layer extractor so the Cleaner is unchanged."""
from __future__ import annotations

import csv
import io
import shutil
import subprocess

from ..blocks import Block, BBox

OCR_DPI = 300


def tesseract_available() -> bool:
    return shutil.which("tesseract") is not None


def ocr_page(page, page_no: int, source: str = "ocr") -> list[Block]:
    """OCR one PyMuPDF page. Returns [] if tesseract is unavailable/fails."""
    if not tesseract_available():
        return []
    try:
        pix = page.get_pixmap(dpi=OCR_DPI)
        png = pix.tobytes("png")
    except Exception:
        return []
    try:
        proc = subprocess.run(
            ["tesseract", "stdin", "stdout", "--psm", "6", "tsv"],
            input=png, capture_output=True, timeout=120, check=False,
        )
    except Exception:
        return []
    if proc.returncode != 0:
        return []
    rect = page.rect
    sx = rect.width / pix.width if pix.width else 1.0
    sy = rect.height / pix.height if pix.height else 1.0
    lines: dict[tuple, dict] = {}
    order: list[tuple] = []
    reader = csv.DictReader(io.StringIO(proc.stdout.decode("utf-8", "replace")), delimiter="\t")
    for row in reader:
        try:
            conf = float(row.get("conf") or -1)
            text = (row.get("text") or "").strip()
            if conf < 30 or not text:
                continue
            key = (row.get("block_num"), row.get("par_num"), row.get("line_num"))
            x, y = float(row["left"]) * sx, float(row["top"]) * sy
            w, h = float(row["width"]) * sx, float(row["height"]) * sy
        except Exception:
            continue
        if key not in lines:
            lines[key] = {"x0": x, "y0": y, "x1": x + w, "y1": y + h, "words": []}
            order.append(key)
        ln = lines[key]
        ln["words"].append(text)
        ln["x0"], ln["y0"] = min(ln["x0"], x), min(ln["y0"], y)
        ln["x1"], ln["y1"] = max(ln["x1"], x + w), max(ln["y1"], y + h)
    blocks = []
    for key in order:
        ln = lines[key]
        text = " ".join(ln["words"]).strip()
        if not text:
            continue
        blocks.append(Block(
            text=text, page=page_no,
            bbox=BBox(ln["x0"], ln["y0"], ln["x1"], ln["y1"]),
            font_size=max(6.0, ln["y1"] - ln["y0"] * 0.75) if ln["y1"] > ln["y0"] else 11.0,
            page_width=rect.width, page_height=rect.height, source=source,
        ))
    return blocks
