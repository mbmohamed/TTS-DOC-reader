# TTS-DOC-reader for Android (offline)

A lightweight, fully-offline Android app (13 MB debug APK) hosting the
**identical React frontend** from `../frontend` in a WebView. There is no
redesigned UI: the web UI is the app UI, responsively laid out as designed.
Kotlin underneath provides native services through a JavaScript bridge:

| Feature | Implementation |
|---|---|
| PDF (text layer) | PdfBox-Android with per-line positions |
| EPUB / DOCX / HTML / TXT | Zip/XML (EPUB, DOCX), Jsoup (HTML), plain text |
| Cleaning / normalizing / segmenting | Pure-Kotlin ports of the backend domain core (JVM-tested) |
| Playback | Android built-in TextToSpeech (offline with an installed English voice) via a chunk-sequencing controller with pause/seek/stop (same transport semantics as the web player) |
| Voice samples | Record/upload in the Sampler (WebView mic), stored on-device (IndexedDB), single-audio toggle playback |
| Network | **None** — the manifest has no `INTERNET` permission |

## Build

Prereqs: JDK 17, Android SDK 35 + build-tools 35 (this machine:
`/mnt/data2/android-sdk`, JDKs in `/usr/lib/jvm`).

```bash
# 1. Build the identical web frontend into mobile assets (relative base for file://)
cd ../frontend && VITE_BASE=./ npm install && VITE_BASE=./ npm run build

# 2. Build the APK (Gradle wrapper downloads Gradle 8.14.3 on first run)
cd ../mobile
JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 ANDROID_SDK_ROOT=/mnt/data2/android-sdk \
  ./gradlew assembleDebug testDebugUnitTest
# -> app/build/outputs/apk/debug/app-debug.apk  (~13 MB)

# 3. Install on a connected phone/emulator
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

`mobile/local.properties` (`sdk.dir=...`) is machine-specific and gitignored.

## Phase 1 scope & parity gaps (honest)

Phase 1 (this build) covers: document import (PDF/EPUB/DOCX/HTML/TXT +
pasted text), backend-parity cleaning/normalizing/segmenting on-device,
reader with page/contents/skipped views and restore/always-skip,
transport (play/pause/resume/stop/skip sentence·paragraph·page, speed,
slider seek, keyboard-free touch), system-voice selection + previews,
voice-sample recording/registration/playback, skip settings.

Not yet on Android (phase-2 tickets, see repo `llm_handoff.md`):
- Neural engines: Junco ONNX (needs an Android phonemizer path),
  Pocket TTS cloning, Kokoro presets — the engine port interface exists
  (`tts/TtsEngine`), currently only `SystemTtsEngine` is implemented;
  selecting Pocket/Kokoro voices in the UI honestly falls back to the
  system voice with a notice.
- OCR for scanned PDFs (tess-two ticket).
- Emulator/device E2E (APK verified structurally here; sideload-tested by user).
