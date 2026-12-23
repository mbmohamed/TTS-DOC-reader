// Application state (zustand). Server owns documents/chunks/voices;
// this store owns UI session state and drives the BackendPlayer adapter.
// Persisted prefs only: language, speed, engine, voice, skip toggles.
import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import type { Lang } from './core/i18n';
import { api, ApiError } from './api/client';
import type {
  Chunk, DocInfo, EngineId, ProcessConfig, SkipRecord, Transport, VoiceCatalog,
} from './api/types';
import { BackendPlayer } from './platform/player';
import { AndroidPlayer } from './platform/androidPlayer';
import { isAndroidLocal } from './api/androidBridge';
import { createStorage } from './platform/storage';

export interface SessionDoc { sessionId: string; title: string; opened: number }
export type SkipSettings = Required<Pick<ProcessConfig,
  'skip_footnotes' | 'skip_bibliography' | 'skip_table_of_contents' | 'skip_dedications' | 'skip_captions' | 'skip_sidebars'>>;

const defaultSkip: SkipSettings = {
  skip_footnotes: true, skip_bibliography: true, skip_table_of_contents: true,
  skip_dedications: false, skip_captions: true, skip_sidebars: true,
};

interface State {
  lang: Lang; ready: boolean;
  catalog: VoiceCatalog | null; catalogError: string;
  sessionId: string | null; docInfo: DocInfo | null; library: SessionDoc[];
  chunks: Chunk[]; skippedByReason: Record<string, SkipRecord[]>; flagged: SkipRecord[]; introText: string;
  index: number; transport: Transport;
  speed: number; engine: EngineId; voice: string; skip: SkipSettings;
  busy: string; toast: string; help: boolean;
  set: (p: Partial<State>) => void;
  loadCatalog: () => Promise<void>;
  openUpload: (file: File | Blob, filename: string) => Promise<boolean>;
  openPath: (path: string) => Promise<boolean>;
  openPasted: (text: string) => Promise<boolean>;
  processCurrent: (keepIndex?: boolean) => Promise<void>;
  playToggle: () => Promise<void>;
  previewVoice: (text: string, voiceId: string, engine?: string) => Promise<void>;
  stopPreview: () => void;
  stop: () => Promise<void>;
  go: (i: number) => void;
  seek: (i: number) => void;
  setSpeed: (v: number) => void;
  setEngineVoice: (engine: EngineId, voice: string) => void;
  createVoice: (file: File | Blob, name: string, description?: string) => Promise<{ id: string } | null>;
  deleteVoice: (id: string) => Promise<void>;
  restoreSkip: (fingerprint: string) => Promise<void>;
  alwaysSkip: (pattern: string) => Promise<void>;
  resetPrefs: () => void;
}

type AnyPlayer = BackendPlayer | AndroidPlayer;
let player: AnyPlayer | null = null;
function getPlayer(): AnyPlayer {
  if (!player) {
    const callbacks = {
      onIndex: (index: number) => useStore.setState({ index }),
      onTransport: (transport: Transport) => useStore.setState({ transport }),
      onMeta: (events: string[]) => { if (events.length) useStore.setState({ toast: events.join(' ') }); },
      onNotice: (message: string) => useStore.setState({ toast: message }),
      onError: (message: string) => useStore.setState({ toast: message }),
    };
    player = isAndroidLocal() ? new AndroidPlayer(callbacks) : new BackendPlayer(callbacks);
  }
  return player;
}

const errText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong. Check the server log.');

export const useStore = create<State>()(persist((set, get) => ({
  lang: 'en', ready: false,
  catalog: null, catalogError: '',
  sessionId: null, docInfo: null, library: [],
  chunks: [], skippedByReason: {}, flagged: [], introText: '',
  index: 0, transport: 'idle',
  speed: 1, engine: 'junco', voice: '', skip: { ...defaultSkip },
  busy: '', toast: '', help: false,

  set: p => set(p),

  loadCatalog: async () => {
    try {
      const catalog = await api.voices();
      set({ catalog, catalogError: '' });
    } catch (e) {
      set({ catalogError: errText(e), toast: errText(e) });
    }
  },

  openUpload: async (file, filename) => {
    set({ busy: 'Reading file…' });
    try {
      const opened = await api.upload(file, filename);
      set(s => ({
        sessionId: opened.session_id, docInfo: opened.info, index: 0,
        library: [{ sessionId: opened.session_id, title: opened.info.title || filename, opened: Date.now() },
                  ...s.library.filter(x => x.sessionId !== opened.session_id)],
      }));
      await get().processCurrent();
      return true;
    } catch (e) {
      set({ toast: errText(e) }); return false;
    } finally { set({ busy: '' }); }
  },

  openPath: async (path) => {
    set({ busy: 'Opening document…' });
    try {
      const opened = await api.openPath(path);
      set(s => ({
        sessionId: opened.session_id, docInfo: opened.info, index: 0,
        library: [{ sessionId: opened.session_id, title: opened.info.title || path, opened: Date.now() },
                  ...s.library.filter(x => x.sessionId !== opened.session_id)],
      }));
      await get().processCurrent();
      return true;
    } catch (e) {
      set({ toast: errText(e) }); return false;
    } finally { set({ busy: '' }); }
  },

  openPasted: async (text) => {
    if (!text.trim()) return false;
    return get().openUpload(new Blob([text], { type: 'text/plain' }), 'Pasted text.txt');
  },

  processCurrent: async (keepIndex = false) => {
    const s = get();
    if (!s.sessionId) return;
    set({ busy: 'Cleaning document…' });
    try {
      const d = await api.process(s.sessionId, { config: { ...s.skip } });
      set(prev => ({
        docInfo: d.info, chunks: d.chunks, skippedByReason: d.skipped_by_reason,
        flagged: d.flagged, introText: d.intro_text,
        index: keepIndex ? Math.min(prev.index, Math.max(0, d.chunks.length - 1)) : 0,
      }));
    } catch (e) {
      set({ toast: errText(e) });
    } finally { set({ busy: '' }); }
  },

  playToggle: async () => {
    const s = get();
    const p = getPlayer();
    if (s.transport === 'playing') { await p.pause(); return; }
    if (s.transport === 'paused') { await p.resume(); return; }
    if (!s.sessionId || !s.chunks.length) { set({ toast: 'Open a document first.' }); return; }
    p.connect({
      sessionId: s.sessionId, engine: s.engine, voice: s.voice,
      speed: s.speed, start: s.index, introOffset: s.introText ? 1 : 0,
      chunks: s.chunks,
    });
  },

  previewVoice: async (text, voiceId, engine = 'system') => {
    const p = getPlayer();
    if (p instanceof AndroidPlayer) await p.preview(text, voiceId, get().speed, engine);
  },

  stopPreview: () => {
    const p = getPlayer();
    if (p instanceof AndroidPlayer) p.stopPreview();
    else if (window.speechSynthesis) speechSynthesis.cancel();
  },

  stop: async () => { await getPlayer().stop(); },

  go: (i) => {
    const s = get();
    const clamped = Math.max(0, Math.min(Math.max(0, s.chunks.length - 1), i));
    if (s.transport !== 'idle') { void getPlayer().seekTo(clamped); }
    else set({ index: clamped });
  },

  seek: (i) => {
    const s = get();
    const clamped = Math.max(0, Math.min(Math.max(0, s.chunks.length - 1), i));
    set({ index: clamped });
    if (s.sessionId && s.chunks.length) void getPlayer().seekTo(clamped);
  },

  setSpeed: (v) => {
    const speed = Math.min(3, Math.max(0.5, Math.round(v * 100) / 100));
    set({ speed });
    const s = get();
    if (s.transport !== 'idle') {
      const p = getPlayer();
      p.updateParams({ speed });
      void p.seekTo(s.index);
    }
  },

  setEngineVoice: (engine, voice) => {
    set({ engine, voice });
    const s = get();
    if (s.transport !== 'idle') {
      const p = getPlayer();
      p.updateParams({ engine, voice });
      void p.seekTo(s.index);
    }
  },

  createVoice: async (file, name, description = '') => {
    set({ busy: 'Registering voice…' });
    try {
      const { profile } = await api.createVoice(file, name, description);
      await get().loadCatalog();
      set({ toast: `Voice “${name}” registered.` });
      return profile; // fresh id from the server response — never a stale catalog snapshot
    } catch (e) {
      set({ toast: errText(e) }); return null;
    } finally { set({ busy: '' }); }
  },

  deleteVoice: async (id) => {
    try {
      await api.deleteVoice(id);
      const s = get();
      if (s.voice === id) set({ voice: '' });
      await get().loadCatalog();
      set({ toast: 'Voice profile deleted.' });
    } catch (e) { set({ toast: errText(e) }); }
  },

  restoreSkip: async (fingerprint) => {
    const s = get(); if (!s.sessionId) return;
    await getPlayer().stop();
    try { await api.restoreSkip(s.sessionId, fingerprint); await get().processCurrent(true); }
    catch (e) { set({ toast: errText(e) }); }
  },

  alwaysSkip: async (pattern) => {
    const s = get(); if (!s.sessionId) return;
    await getPlayer().stop();
    try { await api.alwaysSkip(s.sessionId, pattern); await get().processCurrent(true); }
    catch (e) { set({ toast: errText(e) }); }
  },

  resetPrefs: () => set({
    lang: 'en', speed: 1, engine: 'junco', voice: '', skip: { ...defaultSkip },
    toast: 'Preferences reset. (Server voice profiles are managed in the Voices tab.)',
  }),
}), {
  name: 'state',
  storage: createStorage<Partial<State>>(),
  partialize: s => ({
    lang: s.lang, speed: s.speed, engine: s.engine, voice: s.voice, skip: s.skip,
  }) as State,
  onRehydrateStorage: () => () => queueMicrotask(() => useStore.setState({ ready: true })),
}));
