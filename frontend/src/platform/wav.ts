// WAV encoding helpers for voice samples (Sampler screen).
// Converts any decodable audio (mic recording, uploaded file) to a
// 24 kHz mono PCM16 WAV blob the backend voice-profile API accepts.

export async function audioToWav24k(blob: Blob): Promise<Blob> {
  const ac = new AudioContext();
  try {
    const buffer = await ac.decodeAudioData(await blob.arrayBuffer());
    return encodeWav24k(buffer);
  } finally {
    await ac.close().catch(() => undefined);
  }
}

export function encodeWav24k(buffer: AudioBuffer): Blob {
  const targetRate = 24000;
  // mix down to mono
  const channels = buffer.numberOfChannels;
  const srcLen = buffer.length;
  const mono = new Float32Array(srcLen);
  for (let c = 0; c < channels; c++) {
    const data = buffer.getChannelData(c);
    for (let i = 0; i < srcLen; i++) mono[i] += data[i] / channels;
  }
  // linear resample to 24 kHz
  const ratio = buffer.sampleRate / targetRate;
  const outLen = Math.max(1, Math.floor(srcLen / ratio));
  const out = new Float32Array(outLen);
  for (let i = 0; i < outLen; i++) {
    const pos = i * ratio;
    const i0 = Math.floor(pos);
    const i1 = Math.min(srcLen - 1, i0 + 1);
    const frac = pos - i0;
    out[i] = mono[i0] * (1 - frac) + mono[i1] * frac;
  }
  const bytesPerSample = 2;
  const dataSize = outLen * bytesPerSample;
  const ab = new ArrayBuffer(44 + dataSize);
  const view = new DataView(ab);
  const writeStr = (off: number, s: string) => { for (let i = 0; i < s.length; i++) view.setUint8(off + i, s.charCodeAt(i)); };
  writeStr(0, 'RIFF'); view.setUint32(4, 36 + dataSize, true); writeStr(8, 'WAVE');
  writeStr(12, 'fmt '); view.setUint32(16, 16, true);
  view.setUint16(20, 1, true); // PCM
  view.setUint16(22, 1, true); // mono
  view.setUint32(24, targetRate, true);
  view.setUint32(28, targetRate * bytesPerSample, true);
  view.setUint16(32, bytesPerSample, true);
  view.setUint16(34, 16, true);
  writeStr(36, 'data'); view.setUint32(40, dataSize, true);
  let off = 44;
  for (let i = 0; i < outLen; i++, off += 2) {
    const s = Math.max(-1, Math.min(1, out[i]));
    view.setInt16(off, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return new Blob([ab], { type: 'audio/wav' });
}
