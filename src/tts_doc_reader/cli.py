"""CLI: info | preview | speak | serve.

`speak --dry-run` synthesises every chunk in memory and discards it
(verifies the no-audio-files guarantee). Without --dry-run audio goes to
the local speaker via sounddevice when available, else discards.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from .cleaner import load_config
from .pipeline import DocumentPipeline
from .tts import resolve_engine


def _pipeline(args) -> DocumentPipeline:
    return DocumentPipeline(args.path)


def cmd_info(args) -> int:
    pipe = _pipeline(args)
    info = pipe.info
    print(json.dumps({"title": info.title, "author": info.author,
                      "page_count": info.page_count, "metadata_keys": sorted(info.metadata)},
                     indent=2, ensure_ascii=False))
    return 0


def cmd_preview(args) -> int:
    pipe = _pipeline(args)
    cfg = load_config(args.config) if args.config else load_config()
    processed = pipe.collect(cfg, read_title_and_author=args.title_author)
    payload = {
        "info": {"title": processed.info.title, "author": processed.info.author,
                 "page_count": processed.info.page_count},
        "intro_text": processed.intro_text,
        "chunk_count": len(processed.chunks),
        "chunks": [{"index": c.index, "page": c.page_start, "boundary": c.boundary,
                    "text": c.text} for c in processed.chunks],
        "skipped_by_reason": {},
        "flagged": [s.to_dict() for s in processed.flagged],
    }
    from collections import Counter
    payload["skipped_by_reason"] = dict(Counter(s.reason for s in processed.skipped))
    payload["skipped"] = [s.to_dict() for s in processed.skipped] if args.verbose else \
        [{"reason": s.reason, "page": s.page, "text": s.text[:120]} for s in processed.skipped]
    out = json.dumps(payload, indent=2, ensure_ascii=False)
    if args.out:
        Path(args.out).write_text(out, encoding="utf-8")
        print(f"wrote preview JSON to {args.out} (text only, no audio)")
    else:
        if args.max_chunks:
            payload["chunks"] = payload["chunks"][:args.max_chunks]
            out = json.dumps(payload, indent=2, ensure_ascii=False)
        print(out)
    return 0


def _sounddevice_backend():
    try:
        import sounddevice as sd
    except ImportError:
        return None

    def play(pcm, sr):
        sd.play(pcm, samplerate=sr, dtype="float32")
        sd.wait()

    return play


def cmd_speak(args) -> int:
    from .player import SlowEngineError, StreamingPlayer
    pipe = _pipeline(args)
    cfg = load_config(args.config) if args.config else load_config()
    t_load = time.perf_counter()
    engine, events = resolve_engine(args.engine,
                                    {"threads": args.threads} if args.threads else {})
    load_s = time.perf_counter() - t_load
    for ev in events:
        print(ev, file=sys.stderr)
    processed = pipe.collect(cfg, read_title_and_author=args.title_author)
    chunks = processed.chunks
    if args.limit:
        chunks = chunks[:args.limit]
    backend = None if args.dry_run else _sounddevice_backend()
    if backend is None and not args.dry_run:
        print("sounddevice unavailable: synthesising and discarding (dry-run mode)",
              file=sys.stderr)
    player = StreamingPlayer(engine, backend=backend)
    t0 = time.perf_counter()
    try:
        stats = player.play(chunks, start_index=0, speed=args.speed)
    except SlowEngineError as exc:
        print(f"RTF {exc.rtf:.2f} > 1.0 — switching to lite Junco engine and "
              f"continuing from chunk {exc.chunk.index}", file=sys.stderr)
        engine.dispose()
        engine2, _ = resolve_engine("junco", {"threads": args.threads} if args.threads else {})
        stats = StreamingPlayer(engine2, backend=backend).play(
            chunks, start_index=exc.chunk.index, speed=args.speed)
        engine = engine2
    wall = time.perf_counter() - t0
    print(json.dumps({
        "engine": engine.id, "sample_rate": engine.sample_rate,
        "load_seconds_warmup_included": round(load_s, 3),
        "chunks": stats.chunks_played, "audio_seconds": round(stats.audio_seconds, 2),
        "synth_seconds": round(stats.synth_seconds, 2),
        "rtf": round(stats.rtf, 3), "wall_seconds": round(wall, 2),
        "dry_run": args.dry_run, "audio_files_written": 0,
    }, indent=2))
    engine.dispose()
    return 0


def cmd_serve(args) -> int:
    import logging
    import os
    logging.basicConfig(level=os.environ.get("TTS_LOG_LEVEL", "INFO"),
                        format="%(levelname)s %(name)s: %(message)s")
    import uvicorn
    from .app import create_app
    print(f"TTS-DOC-reader on http://127.0.0.1:{args.port} (Ctrl+C to stop)")
    uvicorn.run(create_app(), host="127.0.0.1", port=args.port)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="tts-doc-reader")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("info", "preview", "speak"):
        p = sub.add_parser(name)
        p.add_argument("path")
        if name == "preview":
            p.add_argument("--config")
            p.add_argument("--out", help="write preview JSON (text only) to this file")
            p.add_argument("--title-author", action="store_true",
                           help="include title/author chunk at start")
            p.add_argument("--max-chunks", type=int, default=0)
            p.add_argument("--verbose", action="store_true")
        if name == "speak":
            p.add_argument("--engine", default="junco", choices=["junco", "pocket", "kokoro", "system"])
            p.add_argument("--dry-run", action="store_true",
                           help="synthesise in memory and discard; write no audio files")
            p.add_argument("--speed", type=float, default=1.0)
            p.add_argument("--threads", type=int, default=0)
            p.add_argument("--config")
            p.add_argument("--title-author", action="store_true")
            p.add_argument("--limit", type=int, default=0,
                           help="only speak the first N chunks (testing)")
    p = sub.add_parser("serve")
    p.add_argument("--port", type=int, default=8765)
    args = ap.parse_args(argv)
    return {"info": cmd_info, "preview": cmd_preview, "speak": cmd_speak,
            "serve": cmd_serve}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
