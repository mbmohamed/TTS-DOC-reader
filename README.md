# TTS-DOC-reader

A local, streaming text-to-speech reader for PDF, EPUB, DOCX, HTML and TXT
documents. It reads **only the real body content** aloud — running headers,
footers, page numbers, publisher/scanner boilerplate, watermarks and PDF
metadata are removed before synthesis. Audio is synthesised in memory,
played in real time and discarded: **no audio is ever written to disk**.

Everything runs locally. The only network access is the one-time,
explicitly approved model download (`scripts/download_models.py`).

## Quick start

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[junco,pocket]"   # Junco lite engine (default) + Pocket deps
.venv/bin/python -m tts_doc_reader serve     # http://127.0.0.1:8765
```

Open the page, give an absolute path to a document on this machine (or
upload one), click **Clean & prepare**, then **Play**. Click any chunk to
start reading from there. The right-hand panel shows every block that will
be skipped, grouped by reason, with one-click *Restore this* and
*Always skip this pattern for this document* (saved to a per-document
profile, never audio).

CLI equivalents (text previews only — audio is never exported):

```bash
.venv/bin/python -m tts_doc_reader info  book.pdf
.venv/bin/python -m tts_doc_reader preview book.pdf --max-chunks 20
.venv/bin/python -m tts_doc_reader speak book.pdf --dry-run --limit 5   # in-memory, discarded
```

Optional system dependency: `tesseract` binary for scanned-page OCR
fallback (`apt install tesseract-ocr`); extraction/reading works without it.

## Architecture

```
Extractor ──> Cleaner ──> Normalizer ──> Segmenter ──> TTS engine ──> Streaming player ──> speakers/browser
 (layout)     (furniture)  (speakable)    (100-250 ch)   (in-memory)     (prefetch 2-3)
```

- **Extractor** (`extractors/`): PyMuPDF line blocks with page, bbox, font
  size/name, rotation, colour, column and reading order — never flattened
  before cleaning. EPUB/DOCX/HTML/TXT adapters return the same Block shape.
  Pages with no/garbage text layer fall back to Tesseract OCR (stdin/stdout,
  no temp files) with the same block structure.
- **Cleaner** (`cleaner/`): adaptive positional header/footer bands
  (digit-normalised fingerprints, odd/even pages clustered separately,
  ≥30% of pages, min 3), page-number formats, front matter/TOC/copyright,
  parasite patterns, rotated/pale watermarks, learned boilerplate
  (mid-page repeats are *flagged for you*, kept by default), footnotes,
  captions, sidebars, bibliography, dehyphenation, first-line-indent
  paragraph detection, column-aware order, drop-cap merging and cross-page
  sentence joins. Conservative failure: low confidence ⇒ keep + flag.
  PDF metadata (Title/Author/…) is never read aloud unless you enable
  “Read title & author at start”.
- **Normalizer** (`normalizer.py`): numbers, years, dates, times, ordinals,
  currencies, percentages, fractions, ranges, Roman numerals (in context),
  units, abbreviations (`p.`→page, `et al.`→and others) and initialisms
  (`USA`→U S A, `NASA` stays) — all unit-tested.
- **Segmenter** (`segmenter.py`): sentence chunks of ~100–250 chars that do
  not split on `Fig.`, `e.g.`, `Dr.`, initials or decimals, each mapped back
  to page/block ids. Headings are never packed with body text.
- **Streaming player** (`player.py`): producer thread prefetches 2–3 chunks
  while the current one plays; per-engine sample rates are resampled,
  loudness normalised per chunk, 40 ms between sentences (250/500 ms at
  paragraph/heading boundaries). Pause/seek/skip cancel via a token and
  drop queued buffers. If RTF > 1.0 on a non-lite engine it automatically
  retries from that chunk with Junco and tells you.
- **Pipeline** (`pipeline.py`): cheap statistics pass over the document,
  then page-ahead streaming segmentation — first audio in ~1–2 s without
  loading a 500-page document into memory.

## TTS engines

| Engine | Role | Size / rate | Notes |
|---|---|---|---|
| **Junco** (default, “lite”) | `flockspeech` package, encoder + INT8 decoder + Vocos vocoder ONNX | 44 MB bundled in pip package, 24 kHz | Load ~0.4 s, RTF ≈0.07 on this dev machine (see bake-off). Only its in-memory `stream()`/call APIs are used — never `save()`. |
| **Pocket TTS ONNX INT8** (“quality”) | `theoracleguy/pocket-tts-onnx`, `english_2026-04` bundle | ~140 MB INT8 (+2 FP32 components the upstream loader hardcodes), 24 kHz | One-time approved download via `scripts/download_models.py --pocket --approve-download`. **Caveat:** predefined voice embeddings are fetched by the upstream loader from the *gated* `kyutai/pocket-tts` repo — you must accept its terms and set `HF_TOKEN`/`hf auth login`, or supply a local voice WAV (`POCKET_VOICE_WAV`). Synthesis itself is verified working via that WAV path. |
| **Kokoro-82M ONNX** (optional) | `kokoro-onnx` package | local model+voices files | Lazy/optional; adapter reports exactly what to install if absent. |
| **System / browser** (fallback) | browser `speechSynthesis`, or `espeak-ng` binary CLI-side | — | Used automatically if a model fails to load. |

Each engine is a separate module behind one interface
(`load()` with warmup, `synthesize_iter(text) → float32 arrays`, `dispose()`),
with its own phonemizer handling. One ONNX session per engine for the app
lifetime, INT8 preferred, threads capped at `min(4, cores−1)` (configurable),
inference in a worker thread. Sample-rate handling lives in the player.

### Bake-off (this machine, `scripts/bakeoff.py`)

Passages: plain prose, dialogue, numbers/dates, citation-heavy, heading+body,
and a 2,000-word chapter (57 chunks), all through the real pipeline. WER =
word-error rate of a `faster-whisper` tiny.en round-trip (numbers/citation
WERs are inflated for *both* engines: the tiny ASR re-digits spelled-out
numbers and mangles proper names — treat those rows as relative only).
Pocket ran via the local cloned-voice WAV path (predefined voices are gated,
see above); peak RSS includes the ASR model loaded in the same process.

| Engine | Load | TTFA (1st chunk) | RTF plain / long | WER plain / dialogue | Failures |
|---|---|---|---|---|---|
| Junco | 0.46 s | 0.5–1.7 s | 0.075 / 0.062 | 0.137 / 0.091 | none (incl. 2,000-word chapter) |
| Pocket INT8 | 1.44 s | 2.6–9.1 s | 0.359 / 0.358 | 0.098 / 0.091 | none (incl. 2,000-word chapter) |

**Default = Junco**: Pocket is marginally more intelligible on plain prose
with a tiny ASR, but costs ~5× RTF, several seconds more to first audio per
chunk, roughly triple the memory, and a gated voice download — the wrong
trade for a default reader engine. Pocket stays available as the “quality”
option. Reproduce with `scripts/bakeoff.py --engines junco,pocket --wer`
(results are machine-specific and gitignored).

## Licensing

| Component | Licence | Notes |
|---|---|---|
| This project | MIT | |
| Junco code + weights (`flockspeech/junco`) | Apache-2.0 | Vocos vocoder MIT (Charactr) |
| Junco phonemizer (`phonemizer` + `espeak-ng` via `espeakng-loader`) | **GPL-3.0** | Separate pip dependency of `flockspeech`, never bundled/threatened into core code; isolated behind `tts/phonemizer.py` so it can be swapped/removed. Review before shipping a closed-source build. |
| Pocket TTS (`kyutai/pocket-tts`, via `theoracleguy/pocket-tts-onnx` mirror of `KevinAHM/pocket-tts-onnx`) | CC-BY-4.0 | Bundle manifest SHA-256-verified at download. Voice embeddings from gated upstream repo — see above. |
| Kokoro-82M (`hexgrad/Kokoro-82M`) | Apache-2.0 | Optional, not installed by default |
| PyMuPDF, python-docx, ONNX Runtime, FastAPI, numpy | respective OSS licences | see `pyproject.toml` |

## Tuning the cleaner

- **Pattern list:** edit `config/patterns.yaml` (full-line regex furniture:
  copyright, “Downloaded from…”, scanner/Google digitisation notices, URLs
  as standalone lines, DOIs, watermarks text…). The UI’s *Always skip* writes
  per-document additions to your profile, not this file.
- **Bands:** `band_fraction` (default 0.10) plus an adaptive body-extent
  band learned per document — this catches editions that print the running
  header *below* the body. Furniture needs the same fingerprint on ≥30% of
  same-parity pages (min 3).
- **Toggles:** title page, copyright page, TOC, dedications, footnotes
  (skip vs read at paragraph end), captions/figure announcement, sidebars,
  bibliography, and mid-page learned-boilerplate handling
  (`keep_flagged` default vs `skip`) live in `config/patterns.yaml`
  `front_matter:` / `body:` sections and as UI checkboxes.
- **Debug:** the UI “Debug scores” toggle shows each skipped block’s reason,
  confidence score and features; the preview panel groups by reason with
  restore controls. *Conservative failure is intentional:* a stray header
  you can restore is better than a silently missing sentence.

## Frontend (React, `feature/react-ui` branch)

A React + Vite + Tailwind + Radix PWA lives in `frontend/` (design adapted
from the author's `readaloud-web` template), wired to this backend:

```bash
# terminal 1: backend
.venv/bin/python -m tts_doc_reader serve --port 8765
# terminal 2: frontend dev server (proxies /api and /ws to the backend)
cd frontend && npm install && npm run dev   # http://localhost:5173
```

Production build served by FastAPI at `/app` (built-in UI remains at `/`
until the React UI is approved to replace it):

```bash
cd frontend && VITE_BASE=/app/ npm run build
.venv/bin/python -m tts_doc_reader serve   # http://127.0.0.1:8765/app/
```

Frontend layers mirror the backend: `src/api/` (typed client for
`docs/API.md`), `src/platform/` (WebSocket player adapter, WAV utils,
Dexie storage), `src/store.ts` (zustand application state), `src/core/`
(i18n), screens in `src/screens.tsx` + transport chrome in `src/Layout.tsx`.

## Tests

```bash
.venv/bin/python -m pytest -q
```

Covers normalizer/segmenter units, synthetic fixture PDFs (alternating
odd/even headers, rotated watermark, “Downloaded from…” footers with secret
metadata, footnotes), precision/recall of body text, OCR fallback on an
image-only page, 2-column reading order, streaming cancel/seek, resource
budget (threads, Junco RTF/load), the FastAPI/WebSocket path, and a
filesystem-snapshot test proving **no audio files are written** during
playback (plus a source grep forbidding engine `save()` calls).

Your real book `fixtures/real/notes-underground.pdf` (gitignored) drives
`tests/test_real_fixture.py`: Planet-eBook footer, running header below the
body, title-page advertisement and page-number dingbats are all removed
while “I am a sick man…”, dehyphenated words and chapter headings survive.

## Branches & review workflow

`main` (stable) ← `develop` (integration) ← `feature/main-core` (core work).
Work lands on feature branches, is reviewed, then merged
`feature/* → develop → main`. See the remote branches on GitHub.
