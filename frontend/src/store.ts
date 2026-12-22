import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import { clean, newDoc, type Doc, type Voice, type Skip } from './core/reader';
import { createStorage } from './platform/storage';
export * from './core/reader';
const sample = newDoc('Sample document', 'The quiet library\n\nA good reading voice does not hurry. It pauses where the writer paused.\n\n12\n\nDownloaded from example.org\n\nDr. Lee measured a 3.5% change [4]. The rest stayed the same.');
const init = { lang: 'en' as import('./core/i18n').Lang, docs: [sample], cur: sample.id, voices: [] as Voice[], active: 0, speed: 1, engine: 'lite' as 'lite' | 'quality', threads: 4, skip: { pageNumbers: true, publisher: true, citations: true, bibliography: true } as Skip };
type State = typeof init & { playing: boolean; toast: string; help: boolean; ready: boolean;
  set: (p: Partial<State>) => void; patch: (p: Partial<Doc>) => void; go: (i: number) => void; open: (d: Doc) => void; use: (id: number) => void; reset: () => void };
const storage = createStorage<typeof init>();
export const useStore = create<State>()(persist((set, get) => ({
  ...init, playing: false, toast: '', help: false, ready: false, set,
  patch: p => set(s => ({ docs: s.docs.map(d => d.id === s.cur ? { ...d, ...p } : d) })),
  go: i => { const s = get(), n = clean(s.docs.find(d => d.id === s.cur), s.skip).sents.length; s.patch({ index: Math.max(0, Math.min(n - 1, i)) }); },
  open: d => set(s => ({ docs: [{ ...d, opened: Date.now() }, ...s.docs.filter(x => x.id !== d.id)], cur: d.id, playing: false })),
  use: id => set(s => id && s.engine === 'lite' ? { active: id, engine: 'quality', toast: 'Switched to the quality engine: the lite engine cannot use registered voices.' } : { active: id }),
  reset: () => set({ ...init, docs: [], playing: false, toast: 'All saved data cleared.' }),
}), { name: 'state', storage, partialize: s => Object.fromEntries(Object.keys(init).map(k => [k, s[k as keyof State]])) as typeof init, onRehydrateStorage: () => () => queueMicrotask(() => useStore.setState({ ready: true })) }));
export const useDoc = () => { const s = useStore(), doc = s.docs.find(d => d.id === s.cur); return { doc, ...clean(doc, s.skip) }; };
