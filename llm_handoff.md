# LLM Handoff — TTS-DOC-reader agent memory

> **Read this file first in every new session.** It is the persistent memory of
> this project: what has been built, what is approved/in queue, the complete
> specs, and the hard constraints. Update the status sections after every
> ticket (see *Update protocol* at the end). History is append-only in the
> *Applied work log*; never rewrite past entries.

Last updated: 2026-12-21 — status: core app complete on `feature/main-core`
(`23c6055`); Voicebox tickets VB-1…VB-4 **approved**, implementation starting.

---

## 1. Project identity

- **Name:** TTS-DOC-reader — local, streaming text-to-speech reader for
  PDF/EPUB/DOCX/HTML/TXT. Reads only real body content aloud (no headers,
  footers, page numbers, watermarks, publisher/scanner boilerplate, or PDF
  metadata), synthesizes audio in memory, plays it, and discards it.
- **Local path:** `/mnt/data2/TTS-DOC-reader`
- **Remote:** `https://github.com/mbmohamed/TTS-DOC-reader.git`
- **Owner:** Mohamed Ben Madhi (git identity already configured globally).
- **Venv:** `.venv` inside the project (Python 3.12). Server binds
  `127.0.0.1:8765` only (`tts_doc_reader serve`).

### Branch / review workflow (user's rule)

```
main (stable)  ←  develop (integration)  ←  feature/main-core (core integration)
                                              ←  feature/<ticket>  (one branch per ticket)
```

- `main` and `develop` are still at the scaffold commit `428df26` — merging
  `feature/* → develop → main` happens only after user review/approval.
- All feature work happens on ticket branches off `feature/main-core`; each
  ticket branch is pushed to origin, then merged back into `feature/main-core`
  (which is pushed) so the next dependent ticket can branch from it.
- Never commit directly to `main`/`develop`.

## 2. Non-negotiable constraints (from the original user spec)

1. **Audio is never saved to disk or exported.** Synthesized audio exists only
   as in-memory `float32` arrays / in-memory WAV frames over localhost
   WebSocket. No engine `save()`/`save_audio()` calls anywhere in `src/`
   (enforced by `tests/test_no_audio_files.py`: source grep + filesystem
   snapshot test). *Sole exception (VB-1+): user-supplied voice sample files*
   are stored in voice profiles — those are the user's recordings, not
   synthesized book audio.
2. **Read only real body content.** Never speak PDF info/XMP metadata
   (Title/Author/…) unless the user enables “read title & author at start”.
   Low-confidence cleaner decisions keep + flag text (conservative failure).
3. **Local only.** No uploads/telemetry. Only network use: one-time,
   user-approved model downloads (`scripts/download_models.py
   --approve-download`).
4. **English only. Small ONNX CPU models. No PyTorch at inference. No GPU
   required.** Model weights are downloaded once and cached; synthesized
   audio is never cached.
5. **GPL isolation:** `espeak-ng`/`phonemizer` (GPL-3.0) only behind
   `tts/phonemizer.py` / the optional `junco` extra; swappable. Any future
   GPL dep (e.g. pedalboard) must be isolated the same way.
6. **Budgets:** engine idle memory target <~300 MB (bake-off Junco process
   delta measured ~420–580 MB incl. interpreter/ASR — see log), inference
   threads `min(4, cores-1)`, RTF < 0.5 target on a mid-range 4-core CPU
   (Junco measured ≈0.07), time-to-first-audio < 1.5 s. If RTF > 1.0 on a
   non-lite engine, auto-switch to Junco and notify the user.
7. **500+ page documents** must stream (stats pass + page-ahead pipeline),
   not load fully into memory in stream mode.
8. **Transparency:** every skipped block is inspectable in the UI
   (“Preview what will be skipped”) with restore / always-skip per-document
   profile corrections and debug scores.

## 3. Architecture map

```
Extractor ──> Cleaner ──> Normalizer ──> Segmenter ──> TTS engine ──> Streaming player ──> Browser/speakers
 (layout)     (furniture)  (speakable)    (100–250 ch)   (in-memory)     (prefetch 2–3)
```

| Module | Location | Notes |
|---|---|---|
| Shared types | `src/tts_doc_reader/blocks.py` | `Block` (page/bbox/font/rotation/column/reading_order), `Paragraph`, `Chunk`, `SkipRecord`, `DocInfo`, `CleanResult`. Nothing flattened before cleaning. |
| Extractors | `extractors/pdf.py`, `adapters.py` (EPUB/DOCX/HTML/TXT), `ocr.py`, `base.py` | PyMuPDF line blocks; Tesseract via stdin→stdout TSV (no temp files) when text layer missing/garbage; column gutter detection in `base.assign_columns`. |
| Cleaner | `cleaner/cleaner.py`, `config/patterns.yaml` | Adaptive bands learned from body extent (catches headers printed *below* body), parity-clustered furniture (≥30% pages, min 3, clamped for tiny docs), page-number formats, front matter/TOC/copyright, parasites, watermarks (rotation/pale), learned boilerplate (mid-page = keep+flag), footnotes/captions/sidebars/bibliography, dehyphenation, first-line-indent paragraphs, drop-cap merge, cross-page joins. |
| Normalizer | `normalizer.py` | Numbers/years/dates/times/ordinals/currency/%/fractions/ranges/Roman-in-context/units/abbreviations/initialisms. Lone Roman numeral = chapter heading. |
| Segmenter | `segmenter.py` | Sentence chunks 100–250 chars; no splits on Fig./e.g./Dr./initials/decimals; headings never packed with body. |
| Pipeline | `pipeline.py` | Pass 1 stats (fingerprints only), pass 2 page-ahead streaming. `collect()` for UI preview, `stream_chunks()` for large docs. |
| TTS interface | `tts/base.py` | Python mirror of spec: `load(opts)` incl. warmup, `synthesize_iter(text) → float32 arrays`, `dispose()`, `CancelToken` (≈AbortSignal). No output-path API exists. |
| Engines | `tts/junco.py` (default), `tts/pocket.py`, `tts/kokoro.py` (stub→VB-3), `tts/system.py` (browser/espeak + FakeEngine for tests), `tts/phonemizer.py` | Junco via `flockspeech` (Apache-2.0, 24 kHz, bundled weights, thread-locked instance). Pocket via downloaded `pocket_tts_onnx.py` (CC-BY-4.0); predefined voices are in the *gated* `kyutai/pocket-tts` repo → needs `HF_TOKEN` or a local voice WAV (`POCKET_VOICE_WAV`). Kokoro currently requires `kokoro-onnx` pkg + local files (VB-3 completes it). |
| Player | `player.py` | Producer thread prefetches 2–3, resample per engine rate, per-chunk loudness norm, 40 ms sentence gaps (250/500 ms paragraph/heading), generation-token cancel, speed via resampling, `SlowEngineError` → Junco retry. |
| App | `app.py` + `static/index.html` | FastAPI on 127.0.0.1; REST open/upload/process/profiles; WebSocket `/ws/play/{session}` streams chunk JSON + in-memory WAV frames (or text for browser TTS). UI: 1 Document → 2 Listen → 3 Text, skip-preview collapsed. |
| CLI / scripts | `cli.py`, `scripts/bakeoff.py`, `scripts/download_models.py` | `info/preview/speak(--dry-run)/serve`; bake-off (Junco vs Pocket, `--wer` needs `faster-whisper`, not a project dep); approved downloads with manifest SHA-256 verify. |

### 3.1 Architecture rules (hexagonal / SOLID — user requirement, 2026-12-21)

Implemented layout (refactored on `feature/hexagonal-refactor`, commits
`3f41103`…​stage D — `app.py` was a 676-line god-module; now an 8-line shim):

- **Domain core** (no framework imports): `blocks.py`, `cleaner/`,
  `normalizer.py`, `segmenter.py`, voice profile model/validation in
  `voice_profile.py` (`voices.py` is a compat facade over the store).
- **Application services** (`application/`): `sessions.py` (SessionStore +
  config assembly), `playback.py` (PlaybackService behind a `PlaybackSink`
  port), `preview.py` (PreviewService behind an engine-factory port),
  `voice_resolution.py`, `voice_catalog.py` (pure). Depend only on ports
  (protocols / lookup callables / injected factories), never FastAPI.
- **Ports:** `tts.base.TtsEngine`, `extractors.base.Extractor`,
  `application.playback.PlaybackSink`, `DocumentProfileStore` protocol in
  `application/sessions.py`, profile-lookup callable in voice resolution.
- **Driven adapters:** `extractors/*`, `tts/*` engines,
  `adapters/persistence/` (`document_profiles.py`, `voice_store.py` —
  JSON stores behind the ports; swap to SQLite without touching services).
- **Driving adapters** (thin): `adapters/http/` (`app.py` controllers +
  WebSocket handler, `schemas.py` HTTP DTOs, `wav.py` framing,
  `websocket.py` sink), `cli.py`, `static/index.html`, React `frontend/`.
- **Composition root:** `main.py` (`build_app()` wires every adapter to
  every service). `tts_doc_reader/app.py` is only a shim re-exporting
  `create_app` for backward compatibility — **no logic may go back there.**
- New features: rules in domain/application first, adapters second; one
  responsibility per module; depend on abstractions (SOLID).

## 4. Applied work log (append-only)

| Commit | What | Verification |
|---|---|---|
| `428df26` | Scaffold: pyproject, patterns config, blocks, first extractors. Branches `main`/`develop`/`feature/main-core` created + pushed. | — |
| `fa6f717` | Full core: extractors+OCR, cleaner, normalizer, segmenter, Junco/Pocket/Kokoro/system adapters, streaming player, FastAPI UI, CLI, bake-off + download scripts, synthetic fixture tests. | Suite green; real-book test (`fixtures/real/notes-underground.pdf`, gitignored); Junco dry-run RTF 0.07, 0 audio files. |
| `31a1bf5` | Health endpoint notes Pocket gated-voice requirement. | — |
| `518070f` | Bake-off with WER in README. Junco: load 0.46 s, TTFA 0.5–1.7 s, RTF 0.075/0.062 (plain/long-2000w), WER 0.137/0.091. Pocket (cloned-WAV path): load 1.44 s, TTFA 2.6–9.1 s, RTF 0.359/0.358, WER 0.098/0.091, no failures incl. long chapter. **Default = Junco.** | `scripts/bakeoff.py --wer` |
| `743f18d` | Simple one-step UI (drop/pick document → auto clean + play). | `test_app` UI test; live server smoke. |
| `23c6055` | **Transport fix + refined UI.** Root causes found & fixed: (a) server seek deadlock — producer exited without end-of-stream sentinel and consumer only checked cancel after receiving an item → wait forever (reproduced >30 s hang); fixed with timeout-cancel check, forced sentinel, `asyncio.to_thread(join)` instead of blocking the event loop, disconnect-safe sends, Junco lock. (b) UI: pause had no resume, stale WebSocket handlers killed new connections; rebuilt generation-guarded state machine (idle/playing/paused, single Play/Pause/Resume toggle, seek = flush + reconnect). | 64 tests pass; **Chromium Playwright E2E 11/11**: autoplay, pause→Resume, resume, skip-next, seek-while-paused, click-chunk jump, stop, play-after-stop, no JS errors. |
| `507f786` | Cleaner fix by user: missing `_is_toc_line` method (latent crash on TOC pages) + `PAGE_NUMBER_RE` correction. | (in full suite) |
| `7b150cd` | VB-4 **backend-only** (user cancelled UI tasks — they have a React template to link later): voice catalog moved to pure application service `application/voice_catalog.py`; adapters expose `pocket_bundle_available()`/`predefined_voices_from_bundle()`/`kokoro_files_available()`; new `GET /api/engines`; `/api/health` unified on catalog; localhost-only CORS for separate-frontend linking; `docs/API.md` contract (REST + WebSocket protocol, voice resolution semantics) for the React template. Built-in `static/index.html` left as-is. | `tests/test_api_catalog.py` (catalog shape, /api/engines, CORS allow localhost / block remote); full suite 81 passed; live curl smoke (engines junco/pocket/kokoro/system all available, CORS header correct) |
| `09922fe`→`778e7d9` (branch `feature/react-ui`, **not yet merged to main-core**) | React frontend integrated: user's `readaloud-web` template imported into `frontend/`, then rewired to the backend — `api/client.ts`+types (docs/API.md shapes), `platform/player.ts` (transport state machine port), `store.ts` (server sessions/catalog/transport), Library/Reader/Voices/Sampler/Settings screens adapted (upload PDF/EPUB/etc, pasted text, path open; sampler records/uploads → WAV → `POST /api/voices`), client-side reader/mammoth removed. Backend additions: `GET /api/voices/{id}/sample`, built `frontend/dist` served at `/app` (SPA fallback; built-in UI stays at `/`). Dev: Vite proxies `/api`+`/ws` to `:8765`. | `npm run build` green; backend suite 82 passed; **Chromium E2E 12/12** (upload PDF→reader, Junco play/pause/resume/skip/stop, Sampler create profile, Pocket cloned playback); prod curl: `/app/`, `/app/reader`, icon 200 |
| react-ui fix (Pocket clone RTF) | Bug reported by user: cloned voice read one line, then "broke" to a default voice. Causes: (1) Pocket first-chunk clone encoding (~9.6 s for 3 s audio, RTF 3.2) tripped the single-chunk RTF>1 auto-switch to Junco; (2) Sampler selected the new profile from a stale catalog snapshot. Fixes: `PocketEngine.prime_voice()` (encode/cache before timing, off event loop), RTF gate now requires ≥5 chunks + ≥10 s audio cumulative, `store.createVoice` returns the fresh server profile and Sampler activates its id. | WebSocket repro with real Pocket+profile: 4 chunks, no switch/no errors; React E2E 12/12 again; backend 83 passed |

### Fixtures & test assets

- Real user PDF (gitignored, never commit): `fixtures/real/notes-underground.pdf`
  (167 pp Planet-eBook edition — below-body running header, footer ads,
  page-number dingbats, title-page ad; used by `tests/test_real_fixture.py`).
- Synthetic fixture PDFs generated in tests (`tests/conftest.py`):
  alternating odd/even headers, rotated watermark, “Downloaded from…” +
  secret metadata, footnotes; image-only scanned page (OCR); 2-column order.
- Pocket bundle (local cache, not in repo): `~/.cache/tts-doc-reader/pocket-tts-onnx/`
  (~140 MB + 2 FP32 components the upstream loader hardcodes).
- Bake-off results are machine-specific → `bakeoff-results.json` gitignored.

## 5. How to run / test

```bash
cd /mnt/data2/TTS-DOC-reader
.venv/bin/python -m tts_doc_reader serve --port 8765   # http://127.0.0.1:8765
.venv/bin/python -m pytest -q                          # 64 tests at 23c6055
.venv/bin/python -m tts_doc_reader preview fixtures/real/notes-underground.pdf --max-chunks 5
.venv/bin/python -m tts_doc_reader speak fixtures/real/notes-underground.pdf --dry-run --limit 3
.venv/bin/python scripts/download_models.py --pocket --approve-download  # one-time
.venv/bin/python scripts/bakeoff.py --engines junco,pocket --wer         # optional
```

Fresh setup: `git clone -b feature/main-core <remote>`, then
`python3 -m venv .venv && .venv/bin/pip install -e ".[junco,pocket]"`.
Optional: `tesseract` binary for OCR fallback; `HF_TOKEN` for Pocket
predefined voices.

## 6. Known issues / risks (current)

- **Pocket predefined voices are gated** (`kyutai/pocket-tts` returns 401
  without an HF token + accepted terms). Workarounds: `HF_TOKEN`, or local
  voice WAV via `POCKET_VOICE_WAV` (verified working; VB-2 productizes this
  as voice profiles).
- **Kokoro adapter is a stub** until VB-3 (needs `kokoro-onnx` + model files).
- Junco phonemizer chain pulls GPL `phonemizer`/`espeakng-loader` as a
  separate pip dependency of `flockspeech` — isolated, documented in README;
  review before any closed-source/commercial bundling.
- Cleaner heuristics are tuned on the Planet-eBook layout + synthetics;
  new layouts may need band/pattern tuning via `config/patterns.yaml`.
  Conservative failure (keep+flag) is intentional.
- PyMuPDF 2.x deprecation: import `pymupdf` (fallback `fitz` kept).
- The 11-check Chromium E2E script lives outside the repo
  (`/tmp/opencode/ui_e2e.py`, throwaway) — transport regressions are covered
  in-repo by WebSocket seek/reconnect tests instead.

## 7. Approved queue — Voicebox-inspired tickets VB-1…VB-4

Context: user asked to explore `jamiepine/voicebox` (MIT; FastAPI backend,
multi-engine TTS, cloning/profiles, Whisper dictation, MCP) and add the
fitting services here. **Decision:** borrow concepts/code patterns inside our
ONNX pipeline — do *not* run Voicebox as a sidecar (its engines are
PyTorch/GPU-class and it saves every generation as WAV files, breaking §2.1).
VB-1…VB-4 approved by the user 2026-12-21 with these defaults: JSON profile
store; user voice samples are the only stored audio; WAV-only samples
3–30 s normalized to 24 kHz mono; English-only Kokoro presets; mic recording
in VB-4 after upload works.

### VB-1 — Voice profile store + API
- **Scope:** profile CRUD + import/export under
  `~/.local/share/tts-doc-reader/voices/<uuid>/` (`profile.json` + `sample.wav`);
  fields: name, description, sample path, duration, timestamps. Upload
  validation: WAV only, 3–30 s, ≤25 MB, mono mix + resample to 24 kHz
  server-side; UUID ids only (no traversal).
- **Files:** new `src/tts_doc_reader/voices.py`; `app.py` routes
  (`GET/POST /api/voices`, `GET /{id}`, `DELETE /{id}`, `GET /{id}/export`,
  import via POST); tests.
- **Acceptance:** upload WAV → listed with metadata; invalid inputs rejected
  clearly; export→import round-trip; synthesized-audio tests still green.
- **Gate:** store + API unit tests. **Branch:** `feature/voicebox-voice-profiles`
- **Status: DONE** — `voices.py` store (WAV validation/normalization to
  24 kHz mono, export/import ZIP) + `/api/voices` CRUD + `engine_capabilities()`;
  `tests/test_voices.py`. Kokoro preset catalogue data also landed early here
  (feeds VB-3/VB-4).

### VB-2 — Pocket cloned-voice wiring
- **Scope:** resolve `voice=<profile-id>` → sample path for Pocket
  (`PocketEngine` voice param already accepts a path; verified manually);
  clear fallback notice when engine can't clone or sample missing
  (Junco/system unaffected; predefined Pocket voices still need `HF_TOKEN`).
- **Files:** `tts/pocket.py`, `app.py` voice resolution + meta events, tests.
- **Acceptance:** profile selected + Pocket → cloned voice speaks; bad sample
  → Junco fallback with notice; RTF>1 auto-switch unchanged.
- **Gate:** unit tests (fake backend) + real Pocket smoke behind env flag.
- **Branch:** `feature/voicebox-pocket-clone` (needs VB-1)
- **Status: DONE** — `application/voice_resolution.py` (pure service),
  `app.py` wires it into `/ws/play` meta events; `PocketEngine.load()` now
  degrades on gated warmup (`load_warnings`) instead of failing, so cloned
  profiles work without `HF_TOKEN` while presets fall back to Junco with a
  notice. Tests: `tests/test_voice_resolution.py` (real Pocket smoke opt-in
  via `TTS_DOC_READER_TEST_POCKET=1`).

### VB-3 — Kokoro ONNX preset voices
- **Scope:** complete adapter: approved-download support for
  `kokoro-v1.0.onnx` + `voices-v1.0.bin` into
  `~/.cache/tts-doc-reader/kokoro/`; full English preset catalogue
  (28 voices `af_*`/`am_*`/`bf_*`/`bm_*` with display name/gender/lang —
  Voicebox's Kokoro table is the data reference); validate preset against
  voices file at load; `EngineUnavailable` with instructions when absent.
- **Files:** `tts/kokoro.py`, `scripts/download_models.py`, `pyproject.toml`
  (`kokoro` extra already declared), tests.
- **Acceptance:** presets synthesize when files present; absent → Kokoro
  disabled with instructions, other engines unaffected; RTF/load reported.
- **Gate:** fake-backend tests + real download/RTF smoke on this machine.
- **Branch:** `feature/voicebox-kokoro-presets` (no deps; ∥ VB-2)
- **Status: DONE** — adapter completed (thread-locked, voice validation,
  en-us/en-gb by prefix, catalogue∩voices-file at load); approved download
  (`--kokoro`, thewh1teagle INT8 release, ~134 MB) verified on this machine:
  28 English voices, load 1.7 s, short-sentence RTF ≈0.50.
  Tests: `tests/test_kokoro.py` (real smoke opt-in `TTS_DOC_READER_TEST_KOKORO=1`).

### VB-4 — UI voice picker + profile creation — **UI CANCELLED, backend done**

> User decision (2026-12-23): ignore UI tasks; they will link their own
> ready-made React template to our endpoints later. Backend scope completed
> on `feature/backend-api-refinement` (catalog service, `/api/engines`,
> CORS, `docs/API.md`). Original UI spec retained below for reference if the
> built-in UI is ever revisited; the picker must consume `/api/voices`
> (profiles + engine capabilities) rather than engine `meta.voices`.
- **Scope:** Listen-section voice dropdown grouped by capability
  (Junco fixed voice / Pocket profiles+N predefined / Kokoro presets /
  System voices), sourced from `/api/voices` capabilities; “New voice
  profile” form (name + upload sample WAV; browser mic-record → WAV upload
  as stretch after upload path works); selection applies on next
  Play/seek/engine-change (existing re-seek pattern); honest per-engine
  notices when a profile can't be used.
- **Files:** `static/index.html`, `app.py` capabilities response, tests/E2E.
- **Acceptance:** create profile in UI → appears in picker → Pocket reads in
  cloned voice, Junco shows notice; transport E2E (pause/skip/stop/click)
  still all passes.
- **Branch:** `feature/voicebox-voice-picker-ui` (needs VB-1 + VB-2/VB-3)

## 8. Android app (`feature/android-app`, off hexagonal-refactor tip)

User directive: repack as a **lightweight, fully-offline Android app with
the entire feature set**, UI **identical to the web UI** (no redesign/rebuilt
assets — adjusted only to mobile layout, which the template already is).
Servers were stopped first; desktop setup can be restarted anytime with the
commands in §5.

**Architecture:** native Kotlin shell (`mobile/`) hosting the identical
built React frontend in a WebView (`file:///android_asset/index.html`,
`VITE_BASE=./` build, HashRouter in Android mode). Kotlin is only native
bridges underneath the unchanged UI:
- `domain/` — pure-Kotlin ports of backend Cleaner/Normalizer/Segmenter
  (+ restore/always-skip), JVM unit-tested (`DomainTest`).
- `extract/` — PdfBox-Android (line positions), EPUB (zip+DOM/regex),
  DOCX (zip+XML), HTML (Jsoup), TXT.
- `tts/` — `TtsEngine` port + `SystemTtsEngine` (Android TTS) +
  `PlayerController` (utterance sequencing, audio focus).
- `bridge/AndroidBridge.kt` — JS bridge: `extractAndProcess` /
  `processBlocks` (async, callId-correlated) returning backend-shaped
  JSON, TTS speak/stop + `__ttsDone/__ttsError` callbacks, voice list.
- `data/` — on-device document/voice stores (JSON files; voice samples
  normalized to 24 kHz mono, mirroring backend VB-1 rules).
- Frontend local mode (`frontend/src/api/localAndroid.ts`,
  `platform/androidPlayer.ts`): when `window.AndroidBridge` exists, the
  api client routes upload/process/voices to the bridge + IndexedDB
  (Dexie) profiles; desktop mode unchanged. No `INTERNET` permission.

**Phase-1 scope (built & verified):** import all formats + pasted text,
on-device clean/normalize/segment, reader (pages/contents/skipped,
restore/always-skip), transport (play/pause/resume/stop/skip/slider),
system voices + previews, sampler (record/upload → WAV → register),
skip settings. **Phase-2 tickets (queued):** MA-1 Junco ONNX on Android
(phonemizer problem), MA-2 Pocket cloning + Kokoro presets via ONNX
Runtime Android, MA-3 OCR (tess-two) for scanned PDFs, MA-4 device/emulator
E2E. Cloned-profile playback therefore uses the system voice with a notice
in phase 1 — do not claim parity for neural voices on Android yet.

**Verification:** `./gradlew assembleDebug testDebugUnitTest` green;
APK 13 MB, permissions = RECORD_AUDIO only (no INTERNET), identical UI
assets present (`assets/index.html` etc.); **not** emulator/device-tested
(no AVD/device on this machine — user sideloads via `adb install -r`).

**Session update 2026-12-23 (wrap-up state — read this first next session):**
- Branch `feature/android-app` tip at wrap-up: `92f2aec`. Desktop servers
  STOPPED (ports 8765/5173 free). Next session: restart only if desktop
  testing is needed (`serve --port 8765` + `cd frontend && npm run dev`).
- Phone: Infinix X6525 paired via Wi-Fi adb (`192.168.1.7:43771` at wrap-up;
  port may change — rediscover with `adb mdns services`). Installed APK =
  picker-fix build; **spacing fix (`92f2aec`) is committed/compiled but NOT
  yet installed** — first step next session: rebuild + reinstall:
  `cd mobile && VITE_BASE=./ ../frontend build first, then ./gradlew assembleDebug`
  (exact: frontend `VITE_BASE=./ npm run build`, mobile
  `JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 ANDROID_SDK_ROOT=/mnt/data2/android-sdk ./gradlew assembleDebug`,
  `adb install -r app/build/outputs/apk/debug/app-debug.apk`).
- **Kokoro bundled (MA-2 partial, `b87536d`):** sherpa-onnx AAR (XDcobra
  Maven repack of k2-fsa) + multi-lang v1.0 model in APK assets via
  `mobile/scripts/download-kokoro.sh` (gitignored, ~350 MB). Lazy init
  (4 GB device OOM'd on eager load). **Preview crash root cause found in
  logcat:** sherpa native `exit(1)` when `espeak-ng-data` missing →
  fixed in `dd9293b` (bundled 17 MB data + copy to filesDir + `dataDir`),
  APK with fix installed, **but preview re-test was not completed**
  (phone screen locked). **FIRST TASK next session: unlock phone →
  Voices → search "Heart" → ▶ Preview; confirm Kokoro voice plays and
  app survives (watch `adb logcat | grep KokoroTts`); if it still dies,
  fall back to int8-en model (103 MB, 11 voices) per MA-2 note.**
- **File upload fixed (`d8ec6da`):** WebView `onShowFileChooser` was
  missing (picker never opened) — implemented + verified on-device
  (picker opens, PDF picks, extraction→Reader works; spacing defect seen
  in that PDF fixed by `92f2aec`, needs reinstall to take effect).
- **Blank-screen fix:** `WebViewAssetLoader` (virtual HTTPS origin) —
  `file://` blocks ES modules. Never revert to file:// loading.
- Voice list fixes: installed-offline filtering (`67440da`), human-readable
  labels (`e23d051`), web preset names attributed greyed (`665383f`;
  Kokoro names now backed by the bundled engine).
- Junco (MA-1 phonemizer) and Pocket (MA-3, gated embeddings + porting
  `pocket_tts_onnx.py` generation loop) remain greyed/not installed.

## 9. Deferred queue (user will specify later — do not start unprompted)

- **VB-5** STT adapter in-memory (faster-whisper; Parakeet ONNX optional).
- **VB-6** Voice commands: push-to-talk → pause/resume/next/prev/page/speed
  with confirmation + keyboard fallback.
- **VB-7** MCP server for our reader (Voicebox binding pattern; tools like
  `speak`, `read_document`, per-client voice pinning).
- **VB-8** *(decision gate)* Voicebox sidecar HTTP-engine spike — only if the
  user explicitly relaxes constraint §2.1. Default: do not build.
- Voice effects (pitch/reverb/…) — only as isolated optional dep (§2.5).
- Audiobook/export, personalities/LLM rewrite, multilingual — out of scope
  unless the user reopens the original spec.

## 10. Lessons learned (don't reintroduce)

1. **Seek deadlock:** async consumer + thread producer over `asyncio.Queue` —
   the consumer must check cancellation on *timeout*, and the producer must
   always enqueue the sentinel. Never `thread.join()` on the event loop.
2. **UI transport:** always generation-guard WebSocket handlers; a closed
   socket’s `onclose` must not touch state belonging to its replacement.
   Pause = `AudioContext.suspend()` + a real Resume path (same button).
3. **Cleaner:** some editions print the running header *below* the body —
   bands must be learned from body extent, not fixed percentages alone.
   Heading-sized Roman numerals are chapter headings, not page numbers;
   drop caps are body text, not headings.
4. **Pocket upstream quirks:** loader hardcodes FP32 filenames for
   `mimi_encoder`/`text_conditioner` (download script includes them);
   predefined voice embeddings live in a gated repo (401 without token).
5. **Junco:** use only in-memory APIs (`stream()`/call), never `save()`;
   instance is shared across connections → thread lock in adapter.

## 11. Update protocol (for future agents)

After each ticket lands: (1) move it from “QUEUED” to a dated entry in the
Applied work log with commit hash + verification evidence; (2) update §6 if
risks changed; (3) tick its status in §7; (4) keep §2 constraints intact —
any change to them needs explicit user approval recorded here.
