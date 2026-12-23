// Android TTS player: same transport semantics as the WebSocket player,
// driven chunk-by-chunk through the native bridge (Android system TTS).
// Pause stops the current utterance and resume re-speaks its chunk —
// Android TTS has no true mid-utterance pause.
import { getBridge, isAndroidLocal } from '../api/androidBridge';
import type { ConnectParams, PlayerCallbacks } from './player';
import type { Chunk, Transport } from '../api/types';

const PAUSED = Symbol('paused');

export class AndroidPlayer {
  private transport: Transport = 'idle';
  private gen = 0;
  private chunks: Chunk[] = [];
  private index = 0;
  private rate = 1;
  private voiceId = '';
  private engine = 'system';
  private pending = new Map<string, { resolve: () => void; reject: (e: unknown) => void }>();
  private hooksRegistered = false;
  private noticedEngine = false;

  constructor(private cb: PlayerCallbacks) {}

  private setTransport(t: Transport) {
    this.transport = t;
    this.cb.onTransport(t);
  }

  private registerHooks() {
    if (this.hooksRegistered) return;
    this.hooksRegistered = true;
    window.__ttsDone = (id) => {
      const p = this.pending.get(id);
      if (p) { this.pending.delete(id); p.resolve(); }
    };
    window.__ttsError = (id) => {
      const p = this.pending.get(id);
      if (p) { this.pending.delete(id); p.reject(new Error('tts-error')); }
    };
  }

  private speakOnce(id: string, text: string): Promise<void> {
    const bridge = getBridge();
    if (!bridge) return Promise.reject(new Error('Android bridge unavailable'));
    return new Promise<void>((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      // System voices must exist on-device; neural preset ids pass through
      // to their engine (Kokoro) which validates them itself.
      const voice = this.engine === 'system'
        ? (bridgeVoices('system').some(v => v.id === this.voiceId) ? this.voiceId : '')
        : this.voiceId;
      bridge.ttsSpeak(id, text, this.rate, voice, this.engine);
    });
  }

  private rejectAllPending() {
    for (const [, p] of this.pending) p.reject(PAUSED);
    this.pending.clear();
  }

  private async runLoop(gen: number): Promise<void> {
    while (gen === this.gen && this.transport === 'playing') {
      const chunk = this.chunks[this.index];
      if (!chunk) { this.setTransport('idle'); return; }
      this.cb.onIndex(chunk.index);
      try {
        await this.speakOnce(`chunk-${this.index}-${gen}`, chunk.text);
      } catch (e) {
        if (e === PAUSED || gen !== this.gen || this.transport !== 'playing') return;
        this.setTransport('idle');
        this.cb.onError('Speech stopped — is an offline English voice installed?');
        return;
      }
      if (gen !== this.gen || this.transport !== 'playing') return;
      this.index++;
    }
  }

  connect(params: ConnectParams): void {
    this.registerHooks();
    this.gen++;
    this.chunks = params.chunks ?? [];
    this.index = params.start;
    this.rate = params.speed;
    this.voiceId = params.voice;
    this.engine = params.engine;
    if (this.engine !== 'system' && this.engine !== 'kokoro' && !this.noticedEngine) {
      this.noticedEngine = true;
      this.cb.onNotice('On Android, playback uses the system voice for now (Junco/Pocket engines arrive in phase 2).');
    }
    this.setTransport('playing');
    void this.runLoop(this.gen);
  }

  async pause(): Promise<void> {
    if (this.transport !== 'playing') return;
    this.setTransport('paused');
    getBridge()?.ttsStop(this.engine);
    this.rejectAllPending();
  }

  async resume(): Promise<void> {
    if (this.transport !== 'paused') return;
    this.setTransport('playing');
    void this.runLoop(this.gen);
  }

  async stop(): Promise<void> {
    this.gen++;
    getBridge()?.ttsStop(this.engine);
    this.rejectAllPending();
    this.setTransport('idle');
  }

  updateParams(patch: Partial<ConnectParams>): void {
    if (patch.speed !== undefined) this.rate = patch.speed;
    if (patch.voice !== undefined) this.voiceId = patch.voice;
    if (patch.engine !== undefined) this.engine = patch.engine;
  }

  async seekTo(index: number): Promise<void> {
    this.index = index;
    if (this.transport === 'idle') { this.cb.onIndex(index); return; }
    this.gen++;
    getBridge()?.ttsStop(this.engine);
    this.rejectAllPending();
    this.setTransport('playing');
    void this.runLoop(this.gen);
  }

  /** One-shot preview line; stops ongoing playback. Resolves when finished/stopped. */
  async preview(text: string, voiceId: string, rate = 1, engine = 'system'): Promise<void> {
    this.registerHooks();
    await this.stop();
    this.voiceId = voiceId;
    this.engine = engine;
    this.rate = rate;
    try {
      await this.speakOnce('preview', text);
    } catch { /* stopped or error: preview callers surface errors separately */ }
  }

  stopPreview(): void {
    getBridge()?.ttsStop(this.engine);
    const p = this.pending.get('preview');
    if (p) { this.pending.delete('preview'); p.resolve(); }
  }
}

export function bridgeVoices(engine = 'system'): { id: string; label: string }[] {
  if (!isAndroidLocal()) return [];
  try {
    return JSON.parse(getBridge()?.ttsVoices(engine) ?? '[]') as { id: string; label: string }[];
  } catch {
    return [];
  }
}
