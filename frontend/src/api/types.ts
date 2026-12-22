// Wire types mirror the backend contract in docs/API.md.
// The API client (api/client.ts) is the only place that knows these shapes;
// components consume them as domain types.
export interface EnginePreset { id: string; label: string; gender?: string; language?: string }
export interface EngineInfo {
  id: string; label: string; available: boolean; clone: boolean;
  presets: EnginePreset[]; note: string;
}
export interface VoiceProfile {
  id: string; name: string; description: string; language: string;
  duration_seconds: number; sample_rate: number; source: string;
  created_at: string; clone_supported: boolean;
}
export interface VoiceCatalog {
  engines: Record<string, EngineInfo>;
  profiles: VoiceProfile[];
}
export interface DocInfo { title: string; author: string; page_count: number; source_path: string }
export interface OpenResponse { session_id: string; info: DocInfo }
export type Boundary = 'sentence' | 'paragraph' | 'heading';
export interface Chunk {
  index: number; text: string; page_start: number; page_end: number; boundary: Boundary;
}
export interface SkipRecord {
  block_id: string; page: number; reason: string; text: string;
  score: number; features: Record<string, unknown>; action: string; fingerprint: string;
}
export interface ProcessResult {
  info: DocInfo; intro_text: string; chunks: Chunk[];
  skipped_by_reason: Record<string, SkipRecord[]>; skipped_count: number; flagged: SkipRecord[];
}
/** Backend cleaner toggles (POST /api/process `config`). */
export interface ProcessConfig {
  skip_footnotes?: boolean; skip_bibliography?: boolean;
  skip_table_of_contents?: boolean; skip_dedications?: boolean;
  skip_captions?: boolean; announce_figures?: boolean; skip_sidebars?: boolean;
  learned_boilerplate_midpage?: 'keep_flagged' | 'skip';
}
export type Transport = 'idle' | 'playing' | 'paused';
export type EngineId = 'junco' | 'pocket' | 'kokoro' | 'system';
