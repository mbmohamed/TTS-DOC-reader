// Detection + async call correlation for the Android native bridge.
// The bridge is injected by the Android WebView shell (mobile/) before
// page scripts run; in a desktop browser it is simply absent.
export interface AndroidBridgeApi {
  ping(): string;
  ttsVoices(engineId: string): string;
  ttsSpeak(utteranceId: string, text: string, rate: number, voiceId: string, engineId: string): void;
  ttsStop(engineId: string): void;
  extractAndProcess(callId: string, name: string, base64Data: string, configJson: string): void;
  processBlocks(callId: string, blocksJson: string, configJson: string, title: string, author: string, pageCount: number): void;
}

declare global {
  interface Window {
    AndroidBridge?: AndroidBridgeApi;
    __bridgeResolve?: (callId: string, payloadJson: string) => void;
    __ttsDone?: (id: string) => void;
    __ttsError?: (id: string, message: string) => void;
    __ttsReady?: (ready: boolean) => void;
  }
}

export function getBridge(): AndroidBridgeApi | undefined {
  try {
    return window.AndroidBridge;
  } catch {
    return undefined;
  }
}

export function isAndroidLocal(): boolean {
  const b = getBridge();
  if (!b) return false;
  try {
    return b.ping() === 'android';
  } catch {
    return false;
  }
}

let seq = 0;
const pending = new Map<string, { resolve: (v: unknown) => void; reject: (e: Error) => void }>();

export function callBridge<T>(invoke: (callId: string) => void): Promise<T> {
  const bridge = getBridge();
  if (!bridge) return Promise.reject(new Error('Android bridge unavailable'));
  window.__bridgeResolve = (callId, payloadJson) => {
    const p = pending.get(callId);
    if (!p) return;
    pending.delete(callId);
    try {
      const data = JSON.parse(payloadJson) as Record<string, unknown>;
      if (typeof data.error === 'string') p.reject(new Error(data.error));
      else p.resolve(data as T);
    } catch {
      p.reject(new Error('Android processing failed.'));
    }
  };
  const callId = `call-${++seq}`;
  return new Promise<T>((resolve, reject) => {
    pending.set(callId, { resolve: resolve as (v: unknown) => void, reject });
    invoke(callId);
  });
}

export function arrayBufferToBase64(buf: ArrayBuffer): string {
  const bytes = new Uint8Array(buf);
  let binary = '';
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(binary);
}
