// Fully-offline Android mode: document processing via the native bridge
// (Kotlin extraction/cleaning/normalizing/segmenting) and voice profiles
// in IndexedDB (Dexie). Activated only when the AndroidBridge is present;
// the desktop/backend API path in client.ts is untouched.
import Dexie, { type Table } from 'dexie';
import { arrayBufferToBase64, callBridge, getBridge, isAndroidLocal } from './androidBridge';
import { ApiError } from './errors';
import type { OpenResponse, ProcessConfig, ProcessResult, VoiceCatalog, VoiceProfile } from './types';
import { bridgeVoices } from '../platform/androidPlayer';

export { isAndroidLocal };

interface LocalProfile {
  id: string; name: string; description: string; seconds: number;
  blob: Blob; createdAt: string; source: string;
}

class VoiceDb extends Dexie {
  profiles!: Table<LocalProfile, string>;
  constructor() {
    super('tts-voices');
    this.version(1).stores({ profiles: 'id, createdAt' });
  }
}
const db = new VoiceDb();

let currentFile: { name: string; bytes: ArrayBuffer } | null = null;
let cachedBlocksJson: string | null = null;
let cachedMeta: { title: string; author: string; pageCount: number } = { title: '', author: '', pageCount: 0 };
let restored: string[] = [];
let extraPatterns: string[] = [];
const sampleUrls = new Map<string, string>();

export const LOCAL_SESSION = 'local-document';

export async function localUpload(file: File | Blob, filename: string): Promise<OpenResponse> {
  currentFile = { name: filename, bytes: await file.arrayBuffer() };
  cachedBlocksJson = null;
  restored = [];
  extraPatterns = [];
  return {
    session_id: LOCAL_SESSION,
    info: { title: filename, author: '', page_count: 0, source_path: filename },
  };
}

export async function localProcess(config: ProcessConfig): Promise<ProcessResult> {
  const bridge = getBridge();
  if (!bridge) throw new ApiError(0, 'Android bridge unavailable.');
  const cfg = {
    ...config,
    restored_fingerprints: restored,
    extra_patterns: extraPatterns,
  };
  const cfgJson = JSON.stringify(cfg);
  let result: ProcessResult & { blocks?: string };
  if (cachedBlocksJson) {
    result = await callBridge<ProcessResult & { blocks?: string }>((callId) =>
      bridge.processBlocks(callId, cachedBlocksJson as string, cfgJson, cachedMeta.title, cachedMeta.author, cachedMeta.pageCount));
  } else {
    if (!currentFile) throw new ApiError(400, 'No document selected.');
    const b64 = arrayBufferToBase64(currentFile.bytes);
    result = await callBridge<ProcessResult & { blocks?: string }>((callId) =>
      bridge.extractAndProcess(callId, currentFile?.name ?? 'document', b64, cfgJson));
  }
  if (typeof result.blocks === 'string') {
    cachedBlocksJson = result.blocks;
    cachedMeta = {
      title: result.info.title, author: result.info.author, pageCount: result.info.page_count,
    };
  }
  const { blocks: _blocks, ...rest } = result;
  return rest;
}

export async function localRestore(fingerprint: string): Promise<void> {
  if (!restored.includes(fingerprint)) restored.push(fingerprint);
}

export async function localAlwaysSkip(pattern: string): Promise<void> {
  let pat = pattern;
  try { new RegExp(pat); } catch { pat = pat.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }
  if (pat && !extraPatterns.includes(pat)) extraPatterns.push(pat);
}

function toBackendProfile(p: LocalProfile): VoiceProfile {
  return {
    id: p.id, name: p.name, description: p.description, language: 'en',
    duration_seconds: p.seconds, sample_rate: 24000, source: p.source,
    created_at: p.createdAt, clone_supported: true,
  };
}

// Web preset catalogues, mirrored for display parity (greyed "not installed"
// on Android until the phase-2 ONNX engines land — names are attributed
// exactly as on the web, but no audio is faked for them).
const POCKET_PRESETS = ['alba', 'azelma', 'cosette', 'eponine', 'fantine', 'javert', 'jean', 'marius']
  .map(id => ({ id, label: id }));
const KOKORO_PRESETS = [
  ['af_alloy', 'Alloy', 'female'], ['af_aoede', 'Aoede', 'female'], ['af_bella', 'Bella', 'female'],
  ['af_heart', 'Heart', 'female'], ['af_jessica', 'Jessica', 'female'], ['af_kore', 'Kore', 'female'],
  ['af_nicole', 'Nicole', 'female'], ['af_nova', 'Nova', 'female'], ['af_river', 'River', 'female'],
  ['af_sarah', 'Sarah', 'female'], ['af_sky', 'Sky', 'female'],
  ['am_adam', 'Adam', 'male'], ['am_echo', 'Echo', 'male'], ['am_eric', 'Eric', 'male'],
  ['am_fenrir', 'Fenrir', 'male'], ['am_liam', 'Liam', 'male'], ['am_michael', 'Michael', 'male'],
  ['am_onyx', 'Onyx', 'male'], ['am_puck', 'Puck', 'male'], ['am_santa', 'Santa', 'male'],
  ['bf_alice', 'Alice', 'female'], ['bf_emma', 'Emma', 'female'], ['bf_isabella', 'Isabella', 'female'],
  ['bf_lily', 'Lily', 'female'], ['bm_daniel', 'Daniel', 'male'], ['bm_fable', 'Fable', 'male'],
  ['bm_george', 'George', 'male'], ['bm_lewis', 'Lewis', 'male'],
].map(([id, label, gender]) => ({ id, label, gender, language: 'en' }));

export async function localVoices(): Promise<VoiceCatalog> {
  const profiles = (await db.profiles.orderBy('createdAt').toArray()).map(toBackendProfile);
  const systemVoices = bridgeVoices();
  const phase2 = 'Not installed on Android yet — arrives with the phase-2 ONNX engines.';
  return {
    profiles,
    engines: {
      junco: {
        id: 'junco', label: 'Junco (fast, default)', available: false, clone: false,
        presets: [{ id: 'junco', label: 'Junco (fixed voice)' }], note: phase2,
      },
      pocket: {
        id: 'pocket', label: 'Pocket (quality)', available: false, clone: true,
        presets: POCKET_PRESETS, note: `Cloned profiles are stored on-device; ${phase2}`,
      },
      kokoro: {
        id: 'kokoro', label: 'Kokoro (presets)', available: true, clone: false,
        presets: KOKORO_PRESETS, note: 'Bundled offline in the app (sherpa-onnx).',
      },
      system: {
        id: 'system', label: 'Android system voice', available: true, clone: false,
        presets: systemVoices.length
          ? systemVoices.map(v => ({ id: v.id, label: v.label }))
          : [{ id: 'default', label: 'System default' }],
        note: 'Spoken by Android TextToSpeech, fully offline with an installed English voice.',
      },
    },
  };
}

async function blobSeconds(blob: Blob): Promise<number> {
  const ac = new AudioContext();
  try {
    const buf = await ac.decodeAudioData(await blob.arrayBuffer());
    return Math.round(buf.duration * 100) / 100;
  } catch {
    return 0;
  } finally {
    await ac.close().catch(() => undefined);
  }
}

export async function localCreateVoice(file: File | Blob, name: string, description = ''): Promise<{ profile: VoiceProfile }> {
  const id = crypto.randomUUID().replace(/-/g, '');
  const blob = file instanceof Blob ? file : new Blob([file], { type: 'audio/wav' });
  const record: LocalProfile = {
    id, name: name.trim(), description: description.trim(),
    seconds: await blobSeconds(blob), blob,
    createdAt: new Date().toISOString(), source: 'upload',
  };
  await db.profiles.add(record);
  return { profile: toBackendProfile(record) };
}

export async function localDeleteVoice(id: string): Promise<void> {
  await db.profiles.delete(id);
  const url = sampleUrls.get(id);
  if (url) { URL.revokeObjectURL(url); sampleUrls.delete(id); }
}

export async function localSampleObjectUrl(id: string): Promise<string> {
  const cached = sampleUrls.get(id);
  if (cached) return cached;
  const rec = await db.profiles.get(id);
  if (!rec) throw new ApiError(404, 'Voice profile not found.');
  const url = URL.createObjectURL(rec.blob);
  sampleUrls.set(id, url);
  return url;
}
