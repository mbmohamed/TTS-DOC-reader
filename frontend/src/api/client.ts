// HTTP client for the TTS-DOC-reader backend (docs/API.md).
// Base URL: VITE_API_BASE_URL when the frontend is served separately;
// empty string = same origin (Vite dev proxy or FastAPI-served build).
import type { OpenResponse, ProcessConfig, ProcessResult, VoiceCatalog, VoiceProfile } from './types';
import { ApiError } from './errors';
import { isAndroidLocal, localAlwaysSkip, localCreateVoice, localDeleteVoice, localProcess, localRestore, localSampleObjectUrl, localUpload, localVoices, LOCAL_SESSION } from './localAndroid';

export { ApiError, isAndroidLocal };

const BASE: string = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? '';

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, { ...init, headers: { ...init?.headers } });
  } catch {
    throw new ApiError(0, 'Cannot reach the reader backend. Is the server running on port 8765?');
  }
  const data = await res.json().catch(() => ({} as Record<string, unknown>));
  if (!res.ok) throw new ApiError(res.status, String((data as { error?: string }).error ?? `Request failed (${res.status})`));
  return data as T;
}

export const api = {
  catalog(): Promise<VoiceCatalog> { return isAndroidLocal() ? localVoices() : request('/api/engines'); },
  voices(): Promise<VoiceCatalog> { return isAndroidLocal() ? localVoices() : request('/api/voices'); },
  health(): Promise<{ ok: boolean }> { return isAndroidLocal() ? Promise.resolve({ ok: true }) : request('/api/health'); },

  openPath(path: string): Promise<OpenResponse> {
    if (isAndroidLocal()) return Promise.reject(new ApiError(400, 'Opening by path is desktop-only — pick a file on Android.'));
    return request('/api/open-path', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path }),
    });
  },
  upload(file: File | Blob, filename: string): Promise<OpenResponse> {
    if (isAndroidLocal()) return localUpload(file, filename);
    const fd = new FormData();
    fd.append('file', file instanceof File ? file : new File([file], filename, { type: file.type || 'application/octet-stream' }), filename);
    return request('/api/upload', { method: 'POST', body: fd });
  },
  process(sessionId: string, opts: { config?: ProcessConfig; readTitleAuthor?: boolean } = {}): Promise<ProcessResult> {
    if (isAndroidLocal()) return localProcess(opts.config ?? {});
    return request('/api/process', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId, config: opts.config ?? {}, read_title_and_author: opts.readTitleAuthor ?? false }),
    });
  },
  restoreSkip(sessionId: string, fingerprint: string): Promise<unknown> {
    if (isAndroidLocal()) return localRestore(fingerprint);
    return request('/api/profile/restore', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId, fingerprint }),
    });
  },
  alwaysSkip(sessionId: string, pattern: string): Promise<unknown> {
    if (isAndroidLocal()) return localAlwaysSkip(pattern);
    return request('/api/profile/always-skip', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId, pattern }),
    });
  },
  createVoice(file: File | Blob, name: string, description = ''): Promise<{ profile: VoiceProfile }> {
    if (isAndroidLocal()) return localCreateVoice(file, name, description);
    const fd = new FormData();
    fd.append('file', file instanceof File ? file : new File([file], 'sample.wav', { type: 'audio/wav' }), file instanceof File ? file.name : 'sample.wav');
    fd.append('name', name);
    fd.append('description', description);
    return request('/api/voices', { method: 'POST', body: fd });
  },
  deleteVoice(id: string): Promise<unknown> {
    return isAndroidLocal() ? localDeleteVoice(id) : request(`/api/voices/${id}`, { method: 'DELETE' });
  },
  importVoice(file: File): Promise<{ profile: VoiceProfile }> {
    if (isAndroidLocal()) return Promise.reject(new ApiError(503, 'Voice import arrives in phase 2 on Android.'));
    const fd = new FormData(); fd.append('file', file);
    return request('/api/voices/import', { method: 'POST', body: fd });
  },
  /** Object URL for a locally-stored sample (Android mode). */
  localSampleObjectUrl(id: string): Promise<string> { return localSampleObjectUrl(id); },
  async previewVoice(engine: string, voice: string, text = ''): Promise<Blob> {
    if (isAndroidLocal()) throw new ApiError(503, 'Engine previews arrive in phase 2 on Android — preview system voices instead.');
    let res: Response;
    try {
      res = await fetch(`${BASE}/api/voices/preview`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ engine, voice, text }),
      });
    } catch {
      throw new ApiError(0, 'Cannot reach the reader backend. Is the server running on port 8765?');
    }
    if (!res.ok) {
      const data = await res.json().catch(() => ({} as Record<string, unknown>));
      throw new ApiError(res.status, String((data as { error?: string }).error ?? `Preview failed (${res.status})`));
    }
    return res.blob();
  },
  voiceSampleUrl(id: string): string { return `${BASE}/api/voices/${id}/sample`; },
  voiceExportUrl(id: string): string { return `${BASE}/api/voices/${id}/export`; },
};

export function playbackWsUrl(sessionId: string, q: { engine: string; voice: string; speed: number; start: number }): string {
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
  const host = BASE ? new URL(BASE).host : location.host;
  const p = new URLSearchParams({
    engine: q.engine, voice: q.voice || '', speed: String(q.speed), start: String(q.start),
  });
  return `${proto}//${host}/ws/play/${sessionId}?${p.toString()}`;
}
