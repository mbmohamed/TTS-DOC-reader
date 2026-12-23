#!/usr/bin/env bash
# One-time, user-approved Kokoro model download for the Android build.
# Source: k2-fsa/sherpa-onnx release "tts-models" (ONNX conversion of
# hexgrad/Kokoro-82M v1.0, Apache-2.0). Files land in
# app/src/main/assets/kokoro-multi-lang-v1_0/ (gitignored; bundled into
# the APK at build time so the app works fully offline).
set -euo pipefail

URL="https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/kokoro-multi-lang-v1_0.tar.bz2"
DEST="$(cd "$(dirname "$0")/.." && pwd)/app/src/main/assets/kokoro-multi-lang-v1_0"
mkdir -p "$DEST"
TMP="$(mktemp -d)"
echo "Downloading $URL (~350 MB)..."
curl -fL -o "$TMP/kokoro.tar.bz2" "$URL"
# Only the files the Android sherpa config uses (espeak-ng-data and zh
# lexicons/FSTs are not needed for English playback).
tar -xjf "$TMP/kokoro.tar.bz2" -C "$TMP" \
  kokoro-multi-lang-v1_0/model.onnx \
  kokoro-multi-lang-v1_0/voices.bin \
  kokoro-multi-lang-v1_0/tokens.txt \
  kokoro-multi-lang-v1_0/lexicon-us-en.txt \
  kokoro-multi-lang-v1_0/lexicon-gb-en.txt \
  kokoro-multi-lang-v1_0/espeak-ng-data \
  kokoro-multi-lang-v1_0/LICENSE
cp -r "$TMP"/kokoro-multi-lang-v1_0/* "$DEST"/
rm -rf "$TMP"
echo "Kokoro model ready in $DEST ($(du -sh "$DEST" | cut -f1))"
