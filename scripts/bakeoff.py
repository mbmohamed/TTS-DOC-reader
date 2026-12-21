#!/usr/bin/env python3
"""Engine bake-off: Junco vs Pocket vs Kokoro (whichever are installed).

Passages: plain prose, dialogue, numbers/dates, citation-heavy paragraph,
heading+body, and a 2,000-word chapter (all through the real
Extractor->Cleaner->Normalizer->Segmenter pipeline where applicable).

Metrics per engine/passage: load time, time-to-first-audio, RTF, peak RSS,
audio seconds, failures. WER round-trip is measured when a local ASR is
available (`pip install faster-whisper`, model tiny.en, CPU int8) —
otherwise reported as n/a with instructions. Prioritise WER and
long-text stability over raw speed when picking the default.

Usage: .venv/bin/python scripts/bakeoff.py [--pdf PATH] [--engines junco,pocket] [--out results.json]
"""
from __future__ import annotations

import argparse
import json
import resource
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import numpy as np  # noqa: E402

from tts_doc_reader.normalizer import normalize_text  # noqa: E402
from tts_doc_reader.pipeline import DocumentPipeline  # noqa: E402
from tts_doc_reader.segmenter import segment_paragraphs  # noqa: E402
from tts_doc_reader.blocks import Paragraph  # noqa: E402
from tts_doc_reader.tts import get_engine  # noqa: E402


def peak_rss_mb() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0  # Linux: KiB


def word_wer(ref: str, hyp: str) -> float:
    r, h = ref.lower().split(), hyp.lower().split()
    if not r:
        return 0.0
    # Levenshtein over words
    prev = list(range(len(h) + 1))
    for i, rw in enumerate(r, 1):
        cur = [i]
        for j, hw in enumerate(h, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (rw != hw)))
        prev = cur
    return prev[-1] / len(r)


_ASR_MODEL = None


def try_wer(engine_sr: int, audio: np.ndarray, ref_text: str) -> float | None:
    global _ASR_MODEL
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return None
    if _ASR_MODEL is None:
        _ASR_MODEL = WhisperModel("tiny.en", device="cpu", compute_type="int8")
    model = _ASR_MODEL
    # 24kHz -> 16kHz linear
    n16 = int(len(audio) * 16000 / engine_sr)
    a16 = np.interp(np.linspace(0, len(audio) - 1, n16),
                    np.arange(len(audio)), audio).astype(np.float32)
    segments, _ = model.transcribe(a16, beam_size=1, vad_filter=False)
    hyp = " ".join(s.text for s in segments)
    return round(word_wer(ref_text, hyp), 4)


def passages(pdf: str) -> dict[str, list[str]]:
    pipe = DocumentPipeline(pdf)
    proc = pipe.collect()
    chunks = [c.text for c in proc.chunks]
    plain = next((c for c in chunks if len(c) > 120), chunks[0])
    dialogue = next((c for c in chunks if '"' in c or "“" in c or "—" in c), plain)
    numbers = normalize_text(
        "On March 5, 2024, the price rose 3.5% to $1,234.56. See p. 14 and Fig. 3; "
        "et al. reported 1,000 km in 10:30, about 72°F.")
    citations = normalize_text(
        "Smith (2019) argued that consciousness is over-acute [12]. Jones et al. "
        "disagreed (see Doe, 2020, p. 44). Dr. Doe replied in a footnote dated 3/4/2021.")
    heading_body = "Part I. Underground. " + plain
    words: list[str] = []
    for p in proc.paragraphs:
        words.extend(p.text.split())
        if len(words) >= 2000:
            break
    long_text = " ".join(words[:2000])
    long_chunks = [c.text for c in segment_paragraphs(
        [Paragraph(text=normalize_text(long_text))])]
    return {
        "plain_prose": [plain],
        "dialogue": [dialogue],
        "numbers_dates": [numbers],
        "citation_heavy": [citations],
        "heading_plus_body": [heading_body],
        "long_chapter_2000w": long_chunks,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", default="fixtures/real/notes-underground.pdf")
    ap.add_argument("--engines", default="junco,pocket,kokoro")
    ap.add_argument("--out", default="")
    ap.add_argument("--wer", action="store_true", help="also measure WER (needs faster-whisper)")
    args = ap.parse_args()

    ps = passages(args.pdf)
    results = {"passages": {k: {"chunks": len(v), "chars": sum(len(x) for x in v)} for k, v in ps.items()},
               "engines": {}}
    for engine_id in [e.strip() for e in args.engines.split(",") if e.strip()]:
        print(f"== {engine_id} ==")
        engine = get_engine(engine_id)
        rss0 = peak_rss_mb()
        t0 = time.perf_counter()
        try:
            engine.load({})
            load_s = time.perf_counter() - t0
        except Exception as exc:
            results["engines"][engine_id] = {"load_error": str(exc)}
            print(f"  load FAILED: {exc}")
            continue
        rows = {}
        for name, texts in ps.items():
            t_first = None
            t_synth = 0.0
            audio_secs = 0.0
            failure = None
            all_audio = []
            for text in texts:
                t1 = time.perf_counter()
                try:
                    pieces = list(engine.synthesize_iter(text))
                except Exception as exc:
                    failure = f"{type(exc).__name__}: {exc}"
                    break
                dt = time.perf_counter() - t1
                if t_first is None:
                    t_first = dt
                t_synth += dt
                pcm = np.concatenate(pieces) if pieces else np.empty(0, dtype=np.float32)
                all_audio.append(pcm)
                audio_secs += len(pcm) / engine.sample_rate
                if len(pcm) == 0:
                    failure = "empty audio"
            row = {"ttfa_s": round(t_first or 0, 3), "synth_s": round(t_synth, 3),
                   "audio_s": round(audio_secs, 2),
                   "rtf": round(t_synth / audio_secs, 4) if audio_secs else None,
                   "failure": failure}
            if args.wer and not failure and name != "long_chapter_2000w" and all_audio:
                try:
                    ref = " ".join(texts)
                    row["wer"] = try_wer(engine.sample_rate,
                                         np.concatenate(all_audio), ref)
                except Exception as exc:
                    row["wer_error"] = str(exc)
            rows[name] = row
            print(f"  {name}: TTFA={row['ttfa_s']}s RTF={row['rtf']} fail={failure}")
        results["engines"][engine_id] = {
            "load_s": round(load_s, 3), "sample_rate": engine.sample_rate,
            "licence": engine.licence, "peak_rss_mb": round(peak_rss_mb(), 1),
            "rss_delta_mb": round(peak_rss_mb() - rss0, 1), "passages": rows}
        engine.dispose()

    print("\n| Engine | Load s | Peak RSS MB | Plain RTF | Long RTF | Long failure |")
    print("|---|---|---|---|---|---|")
    for eid, r in results["engines"].items():
        if "load_error" in r:
            print(f"| {eid} | FAILED: {r['load_error'][:60]} | | | | |")
        else:
            p = r["passages"]
            print(f"| {eid} | {r['load_s']} | {r['peak_rss_mb']} | "
                  f"{p['plain_prose']['rtf']} | {p['long_chapter_2000w']['rtf']} | "
                  f"{p['long_chapter_2000w']['failure']} |")
    if args.out:
        Path(args.out).write_text(json.dumps(results, indent=2), encoding="utf-8")
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
