# TTS-DOC-reader HTTP/WebSocket API

For linking a custom frontend (e.g. a React template) to this backend.
The built-in single-page UI at `/` is a reference client, not required.

- **Base URL:** `http://127.0.0.1:8765` (server binds localhost only)
- **CORS:** allowed for any `http://localhost:<port>` / `http://127.0.0.1:<port>`
  origin (e.g. Vite dev server). No credentials/cookies; no auth.
- **Audio guarantee:** synthesized audio is streamed to the client in memory
  only. The server never writes synthesized audio to disk.
- **Errors:** JSON `{"error": "message"}` with a suitable HTTP status
  (400 validation, 404 missing session/profile/file).

## Catalog & health

### `GET /api/health`
`{ok, engines, espeak_ng}` — engine availability probe.

### `GET /api/engines` and `GET /api/voices`
Same engine catalog; `/api/voices` also lists voice profiles.

```jsonc
{
  "engines": {
    "junco":  {"id":"junco","label":"Junco (fast, default)","available":true,
               "clone":false,"presets":[{"id":"junco","label":"Junco (fixed voice)"}],"note":"…"},
    "pocket": {"id":"pocket","label":"Pocket (quality)","available":true,"clone":true,
               "presets":[{"id":"alba","label":"alba"}, …], "note":"…"},
    "kokoro": {"id":"kokoro","label":"Kokoro (presets)","available":false,"clone":false,
               "presets":[{"id":"af_heart","label":"Heart","gender":"female","language":"en"}, …], "note":"…"},
    "system": {"id":"system","label":"Browser/system voice","available":true,"clone":false,
               "presets":[{"id":"default","label":"System default"}], "note":"…"}
  },
  "profiles": [ { "id": "<32-hex>", "name": "Morgan", "description": "", "language": "en",
                   "duration_seconds": 8.2, "sample_rate": 24000, "source": "upload",
                   "created_at": "…", "clone_supported": true } ]
}
```

## Voice profiles (VB-1)

User voice samples only (never synthesized book audio). WAV, 3–30 s,
≤25 MB; server normalizes to 24 kHz mono.

| Method & path | Body | Response |
|---|---|---|
| `POST /api/voices` | multipart: `file` (.wav), `name`, `description?` | `{profile}` |
| `GET /api/voices/{id}` | — | `{profile}` |
| `GET /api/voices/{id}/sample` | — | the sample WAV (`audio/wav`, user recording) for preview |
| `DELETE /api/voices/{id}` | — | `{ok:true}` |
| `GET /api/voices/{id}/export` | — | ZIP (`profile.json` + `sample.wav`) attachment |
| `POST /api/voices/import` | multipart `file` (ZIP from export) | `{profile}` (new id) |

## Documents

### `POST /api/open-path`
`{"path": "/abs/path/book.pdf"}` → `{session_id, info:{title,author,page_count,source_path}}`
(PDF/EPUB/DOCX/HTML/TXT, read from the server's local filesystem.)

### `POST /api/upload`
Multipart `file` → same response (bytes held in memory server-side).

### `POST /api/process`
`{"session_id": "…", "read_title_and_author": false, "config": {

  "skip_footnotes": true, "skip_bibliography": true,
  "skip_table_of_contents": true, "skip_dedications": false,
  "skip_captions": true, "announce_figures": false, "skip_sidebars": true,
  "learned_boilerplate_midpage": "keep_flagged",
  "band_fraction": 0.10, "furniture_ratio": 0.30, "furniture_min_pages": 3
}}`
(config keys optional; unknown keys ignored.)

→ `{info, intro_text, chunks:[{index,text,page_start,page_end,boundary}],
skipped_by_reason:{reason:[{block_id,page,reason,text,score,features,action,fingerprint}]},
skipped_count, flagged:[…]}`

Chunk `index` is the stable seek handle. `boundary ∈ sentence|paragraph|heading`.

### Per-document corrections (persisted per doc)

- `POST /api/profile/restore` `{"session_id","fingerprint"}` — keep blocks
  matching a skipped block's fingerprint on future processes.
- `POST /api/profile/always-skip` `{"session_id","pattern"}` — add a regex
  (invalid regex is escaped) to this document's skip patterns.
Then re-call `/api/process`.

## Playback — WebSocket

`WS /ws/play/{session_id}?engine=junco|pocket|kokoro|system|fake&voice=<voice>&speed=1.0&start=<chunkIndex>`

**Voice values:** engine preset id (e.g. `af_heart`), a voice-profile id
(32-hex; cloned via Pocket, honest notice + default voice on other engines),
a local WAV path (Pocket cloning), or empty/`default`.

**Server → client, in order per chunk:** JSON
`{"type":"chunk","index":N,"text":"…","page":P,"boundary":"…"}` **then** one
binary message containing that chunk's WAV bytes (44.1 kHz mono PCM16,
decoded in memory by the client). Before the first chunk:
`{"type":"meta","engine":…,"sample_rate":…,"events":[…notices…],
"total_chunks":N,"voices":[…],"voice_profiles":[…]}`.
With `engine=system`, chunks arrive as `{"type":"text_chunk",…}` and no
binary follows (client speaks via `speechSynthesis`).
Terminal messages: `{"type":"done","stats":{…}}`,
`{"type":"notice","message":"…"}` (e.g. slow-engine switch to Junco),
`{"type":"error","message":"…"}`.

**Client → server (JSON):** `{"action":"stop"}`,
`{"action":"seek","index":N}` (starts a new generation at chunk N on the
same socket). Pause is client-side (suspend your `AudioContext` /
`speechSynthesis.pause()`); the server's 3-chunk prefetch queue applies
backpressure automatically. Recommended client pattern (see the built-in
UI): on seek, close and reconnect with a new `start` — and generation-guard
every handler so a stale socket can't kill the new stream.

## Engines (server-side requirements)

| engine id | needs |
|---|---|
| `junco` (default) | `pip install -e ".[junco]"` (bundled weights) |
| `pocket` | `scripts/download_models.py --pocket --approve-download`; predefined voices additionally need gated `kyutai/pocket-tts` access (`HF_TOKEN`) — cloned profiles don't |
| `kokoro` | `pip install -e ".[kokoro]"` + `scripts/download_models.py --kokoro --approve-download` |
| `system` | nothing (client-side speech) |

Unknown/unavailable engines fall back automatically
(requested → Junco → system) with notices in the `meta.events` array.
