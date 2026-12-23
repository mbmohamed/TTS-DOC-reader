// Backend streaming player (driven adapter).
//
// Implements the transport state machine proven in the built-in UI:
// generation-guarded WebSocket handlers (a stale socket can never kill a
// new stream), pause via AudioContext.suspend with a real resume path,
// seek = invalidate + close + reconnect at the target chunk, and a
// re-kicking playback pump. Audio arrives as in-memory WAV frames over
// the socket and is decoded/discarded in the browser — never persisted.
import { playbackWsUrl } from '../api/client';
import type { Transport } from '../api/types';

export interface PlayerCallbacks {
  onIndex(index: number): void;
  onTransport(t: Transport): void;
  onMeta(events: string[], engine: string): void;
  onNotice(message: string): void;
  onError(message: string): void;
}

export interface ConnectParams {
  sessionId: string; engine: string; voice: string; speed: number; start: number; introOffset: number;
  /** Local (Android) mode only: chunks are already in the client. */
  chunks?: import('../api/types').Chunk[];
}

interface QueuedItem { buf: AudioBuffer; api: number; gen: number }

export class BackendPlayer {
  private socket: WebSocket | null = null;
  private gen = 0;
  private transport: Transport = 'idle';
  private ctx: AudioContext | null = null;
  private queue: QueuedItem[] = [];
  private metaQueue: { api: number }[] = [];
  private decodeChain: Promise<void> = Promise.resolve();
  private pumping = false;
  private sources: AudioBufferSourceNode[] = [];
  private last: ConnectParams | null = null;

  constructor(private cb: PlayerCallbacks) {}

  private setTransport(t: Transport) {
    this.transport = t;
    this.cb.onTransport(t);
  }

  private ensureCtx(): AudioContext {
    if (!this.ctx) {
      const AC = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      this.ctx = new AC();
    }
    return this.ctx;
  }

  async pause(): Promise<void> {
    if (this.transport !== 'playing') return;
    if (window.speechSynthesis) speechSynthesis.pause();
    if (this.ctx) await this.ctx.suspend();
    this.setTransport('paused');
  }

  async resume(): Promise<void> {
    if (this.transport !== 'paused') return;
    if (window.speechSynthesis) speechSynthesis.resume();
    if (this.ctx) await this.ctx.resume();
    this.setTransport('playing');
  }

  async stop(): Promise<void> {
    this.gen++;
    this.closeSocket();
    await this.flushAudio();
    this.setTransport('idle');
  }

  /** Update connect params (speed/engine/voice) used by the next seek/reconnect. */
  updateParams(patch: Partial<ConnectParams>): void {
    if (this.last) this.last = { ...this.last, ...patch };
  }

  async seekTo(index: number): Promise<void> {
    if (!this.last) return;
    this.gen++;
    this.closeSocket();
    await this.flushAudio();
    this.connect({ ...this.last, start: index });
  }

  private closeSocket() {
    const s = this.socket;
    this.socket = null;
    if (s) {
      try { s.send(JSON.stringify({ action: 'stop' })); } catch { /* already closing */ }
      try { s.close(); } catch { /* ignore */ }
    }
  }

  private async flushAudio(): Promise<void> {
    this.queue = [];
    this.metaQueue = [];
    this.decodeChain = Promise.resolve();
    if (window.speechSynthesis) speechSynthesis.cancel();
    if (this.ctx && this.ctx.state === 'suspended') {
      try { await this.ctx.resume(); } catch { /* ignore */ }
    }
    for (const s of this.sources) { try { s.stop(); } catch { /* ignore */ } }
    this.sources = [];
  }

  private playBuffer(buf: AudioBuffer, api: number): Promise<void> {
    const ctx = this.ensureCtx();
    return new Promise(res => {
      const src = ctx.createBufferSource();
      src.buffer = buf;
      src.connect(ctx.destination);
      src.onended = () => {
        this.sources = this.sources.filter(s => s !== src);
        res();
      };
      this.sources.push(src);
      this.cb.onIndex(api);
      src.start();
    });
  }

  private pump(): void {
    if (this.pumping) return;
    this.pumping = true;
    void (async () => {
      try {
        while (this.queue.length) {
          const item = this.queue[0];
          if (item.gen !== this.gen) { this.queue.shift(); continue; }
          if (this.transport === 'idle') break;
          this.queue.shift();
          await this.playBuffer(item.buf, item.api);
        }
      } finally {
        this.pumping = false;
        if (this.queue.length && this.transport !== 'idle') this.pump();
      }
    })();
  }

  private speakText(text: string, api: number, speed: number, voiceName: string): void {
    const u = new SpeechSynthesisUtterance(text);
    const voices = speechSynthesis.getVoices();
    const match = voices.find(v => v.name === voiceName);
    if (match) u.voice = match;
    u.rate = speed;
    u.onstart = () => this.cb.onIndex(api);
    speechSynthesis.speak(u);
  }

  connect(params: ConnectParams): void {
    this.last = params;
    this.gen++;
    const myGen = this.gen;
    this.decodeChain = Promise.resolve();
    this.queue = [];
    this.metaQueue = [];
    const ws = new WebSocket(playbackWsUrl(params.sessionId, params));
    ws.binaryType = 'arraybuffer';
    this.socket = ws;
    this.setTransport('playing');

    ws.onmessage = (ev) => {
      if (myGen !== this.gen) return;
      if (ev.data instanceof ArrayBuffer) {
        const data = ev.data;
        this.decodeChain = this.decodeChain.then(async () => {
          if (myGen !== this.gen || this.transport === 'idle') return;
          try {
            const buf = await this.ensureCtx().decodeAudioData(data.slice(0));
            if (myGen !== this.gen) return;
            const meta = this.metaQueue.shift();
            if (!meta) return;
            this.queue.push({ buf, api: meta.api, gen: myGen });
            this.pump();
          } catch { /* corrupt frame: skip chunk audio, keep stream alive */ }
        });
        return;
      }
      let m: Record<string, unknown>;
      try { m = JSON.parse(String(ev.data)) as Record<string, unknown>; } catch { return; }
      const api = (typeof m.index === 'number' ? m.index : 0) - params.introOffset;
      if (m.type === 'meta') {
        const events = Array.isArray(m.events) ? m.events.map(String) : [];
        this.cb.onMeta(events, String(m.engine ?? params.engine));
      } else if (m.type === 'chunk') {
        this.metaQueue.push({ api });
      } else if (m.type === 'text_chunk') {
        this.speakText(String(m.text ?? ''), api, params.speed, params.voice);
      } else if (m.type === 'notice') {
        this.cb.onNotice(String(m.message ?? ''));
      } else if (m.type === 'done') {
        if (myGen === this.gen) this.setTransport('idle');
      } else if (m.type === 'error') {
        if (myGen === this.gen) {
          this.setTransport('idle');
          this.cb.onError(String(m.message ?? 'Playback error'));
        }
      }
    };
    ws.onclose = () => {
      if (myGen !== this.gen) return;
      if (this.transport !== 'idle') this.setTransport('idle');
    };
    ws.onerror = () => {
      if (myGen === this.gen) this.cb.onError('Connection error — is the server running?');
    };
  }
}
