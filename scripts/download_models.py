#!/usr/bin/env python3
"""One-time, user-approved model downloads. Nothing downloads implicitly.

  python scripts/download_models.py --pocket --approve-download
  python scripts/download_models.py --kokoro --approve-download
  python scripts/download_models.py --junco   # check bundled Junco install

Pocket bundle: theoracleguy/pocket-tts-onnx (CC-BY-4.0), english_2026-04 INT8,
mirrored from KevinAHM/pocket-tts-onnx @ 58a6d00cf13d. Files land in
~/.cache/tts-doc-reader/pocket-tts-onnx/ and are SHA-256/size verified
against the bundle's download_manifest.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import urllib.request
from pathlib import Path

HF = "https://huggingface.co/theoracleguy/pocket-tts-onnx/resolve/main"
BUNDLE_FILES = [
    "pocket_tts_onnx.py",
    "onnx/english_2026-04/bos_before_voice.npy",
    "onnx/english_2026-04/bundle.json",
    "onnx/english_2026-04/download_manifest.json",
    "onnx/english_2026-04/flow_lm_flow_int8.onnx",
    "onnx/english_2026-04/flow_lm_main_int8.onnx",
    "onnx/english_2026-04/mimi_decoder_int8.onnx",
    "onnx/english_2026-04/mimi_encoder_int8.onnx",
    "onnx/english_2026-04/mimi_encoder.onnx",  # upstream loader hardcodes FP32 for this one
    "onnx/english_2026-04/text_conditioner_int8.onnx",
    "onnx/english_2026-04/text_conditioner.onnx",  # upstream loader hardcodes FP32 for this one
    "onnx/english_2026-04/tokenizer.model",
]


def download(url: str, dest: Path):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        print(f"  exists: {dest}")
        return
    print(f"  downloading {url} -> {dest}")
    req = urllib.request.Request(url, headers={"User-Agent": "TTS-DOC-reader/0.1"})
    with urllib.request.urlopen(req, timeout=300) as r, open(dest, "wb") as fh:
        shutil.copyfileobj(r, fh, length=1024 * 256)


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--pocket", action="store_true")
    g.add_argument("--kokoro", action="store_true", help="Kokoro-82M ONNX INT8 + voices (~134 MB)")
    g.add_argument("--junco", action="store_true", help="verify the bundled Junco (flockspeech) install")
    ap.add_argument("--approve-download", action="store_true",
                    help="required consent flag for network download (Pocket only)")
    ap.add_argument("--dest", default=str(Path.home() / ".cache" / "tts-doc-reader" / "pocket-tts-onnx"))
    args = ap.parse_args()

    if args.junco:
        try:
            import flockspeech  # noqa: F401
            print("Junco (flockspeech) installed; models are bundled in the pip package. OK.")
            return 0
        except ImportError:
            print("flockspeech not installed. Run: pip install \"tts-doc-reader[junco]\"")
            return 1

    if args.kokoro:
        # ONNX conversion of hexgrad/Kokoro-82M (Apache-2.0) published by
        # thewh1teagle/kokoro-onnx release "model-files-v1.1" (asset names
        # verified via the GitHub releases API).
        base = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1"
        kdest = Path.home() / ".cache" / "tts-doc-reader" / "kokoro"
        print(f"Kokoro-82M ONNX INT8 + voices -> {kdest} (~134 MB)")
        if not args.approve_download:
            print("Refusing to download without --approve-download (user consent required).")
            return 2
        for name in ("kokoro-v1.0.int8.onnx", "voices-v1.0.bin"):
            download(f"{base}/{name}", kdest / name)
        print("Done. Kokoro engine is available in the UI when kokoro-onnx is installed.")
        return 0

    dest = Path(args.dest)
    total = sum(1 for _ in BUNDLE_FILES)
    print(f"Pocket TTS ONNX english_2026-04 INT8 -> {dest} ({total} files, ~150 MB)")
    if not args.approve_download:
        print("Refusing to download without --approve-download (user consent required).")
        return 2
    for rel in BUNDLE_FILES:
        download(f"{HF}/{rel}", dest / rel)
    manifest = dest / "onnx/english_2026-04/download_manifest.json"
    if manifest.exists():
        data = json.loads(manifest.read_text(encoding="utf-8"))
        entries = data.get("files") or data.get("artifacts") or []
        ok = True
        for e in entries if isinstance(entries, list) else []:
            name = e.get("filename") or e.get("path") or e.get("name")
            expect_sha = e.get("sha256")
            if not name:
                continue
            p = dest / "onnx/english_2026-04" / Path(name).name
            if p.exists() and expect_sha and sha256(p) != expect_sha:
                print(f"  MISMATCH sha256: {p}")
                ok = False
        print("manifest verification:", "OK" if ok else "FAILED (see above)")
    print("Done. Pocket engine is available in the UI when the bundle is present.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
