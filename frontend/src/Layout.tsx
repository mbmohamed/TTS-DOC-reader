import { t } from './i18n';
import { useEffect, useRef, useState } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router-dom';
import * as Slider from '@radix-ui/react-slider';
import { useDoc, useStore } from './store';
import { speak } from './platform/speech';
import { AudioLines, BookOpen, Library, Mic, Pause, Play, Settings } from 'lucide-react';
import { Button, Modal, Tip } from './ui';
const nav = [['/', 'Library', Library], ['/reader', 'Reader', BookOpen], ['/voices', 'Voices', AudioLines], ['/sampler', 'Record', Mic], ['/settings', 'Settings', Settings]] as const;
function Controls() {
  const reading = useLocation().pathname === '/reader';
  const s = useStore(), { doc, sents } = useDoc(), i = doc?.index ?? 0, cur = sents[i];
  const jump = (key: 'para' | 'page', dir: number) => { if (!cur) return; const n = sents.findIndex(x => x[key] === cur[key] + dir); if (n >= 0) s.go(n); };
  const time = (to: number) => { const sec = Math.round(sents.slice(0, to).reduce((a, x) => a + x.t.split(' ').length, 0) / (2.7 * s.speed)); return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, '0')}`; };
  const k = (label: string, icon: string, f: () => void) => <Tip label={t(label)}><Button aria-label={t(label)} className="!px-2 !shadow-none border-s-0 first:border-s-[3px]" onClick={f}>{icon}</Button></Tip>;
  const box = 'flex items-center shadow-hard';
  return <div className="flex flex-wrap items-center justify-center gap-x-5 gap-y-3 sm:justify-start">
    <div dir="ltr" className={box}>{k('Previous page', '⇤', () => jump('page', -1))}{k('Previous paragraph', '«', () => jump('para', -1))}{k('Previous sentence', '‹', () => s.go(i - 1))}
      <Button kind={reading ? 'primary' : 'ghost'} className="w-28 border-s-0 text-xl !shadow-none" disabled={!cur} onClick={() => s.set({ playing: !s.playing })}>{t(s.playing ? 'Pause' : 'Play')}</Button>
      {k('Next sentence', '›', () => s.go(i + 1))}{k('Next paragraph', '»', () => jump('para', 1))}{k('Next page', '⇥', () => jump('page', 1))}</div>
    <div dir="ltr" className={box}>{k('Slower', '−', () => s.set({ speed: Math.max(0.5, s.speed - 0.25) }))}<span className="flex h-11 w-16 items-center justify-center border-y-[3px] border-ink font-mono">{s.speed}×</span>{k('Faster', '+', () => s.set({ speed: Math.min(3, s.speed + 0.25) }))}</div>
    <Modal title={t('Choose voice')} trigger={<Button>{t('Voice')}: {s.voices.find(v => v.id === s.active)?.name ?? t('System')}</Button>}>
      {[{ id: 0, name: t('System') }, ...s.voices].map(v => <Button key={v.id} className="mb-2 w-full" kind={v.id === s.active ? 'secondary' : 'ghost'} onClick={() => s.use(v.id)}>{v.id === s.active && '✓ '}{v.name}</Button>)}</Modal>
    <div dir="ltr" className="flex w-full items-center gap-3">
      <Slider.Root className="relative flex h-11 flex-1 items-center" min={0} max={Math.max(0, sents.length - 1)} value={[i]} onValueChange={([n]) => s.go(n)}>
        <Slider.Track className="relative h-4 flex-1 border-[3px] border-ink bg-beige"><Slider.Range className="absolute h-full bg-orange" /></Slider.Track><Slider.Thumb aria-label={t('Position')} className="block h-7 w-4 border-[3px] border-ink bg-orange" /></Slider.Root>
      <span className="font-mono text-sm">≈{time(i)} / {time(sents.length)}</span></div>
  </div>;
}
export default function Layout() {
  const s = useStore(), { doc, sents } = useDoc(), [bar, setBar] = useState(true), foot = useRef<HTMLElement>(null), [pad, setPad] = useState(200), path = useLocation().pathname, reading = path === '/reader', i = doc?.index ?? 0, text = sents[i]?.t;
  useEffect(() => {
    if (!s.playing || !text) return;
    const stop = speak(text, s.speed, () => i < sents.length - 1 ? s.go(i + 1) : s.set({ playing: false }));
    if (!stop) s.set({ playing: false, toast: 'No on-device voice found. Install an English system voice, then press Play.' });
    return stop ?? undefined;
  }, [s.playing, s.speed, s.cur, i, text]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement; if (el.closest('input,textarea,[role=slider],[role=dialog],[role=combobox]') || (el.closest('button') && !el.dataset.s && e.code === 'Space')) return;
      const x = useStore.getState(), n = x.docs.find(d => d.id === x.cur)?.index ?? 0;
      if (e.code === 'Space') { e.preventDefault(); x.set({ playing: !x.playing }); }
      if (e.key === 'ArrowRight') x.go(n + 1);
      if (e.key === 'ArrowLeft') x.go(n - 1);
      if (e.key === '[') x.set({ speed: Math.max(0.5, x.speed - 0.25) });
      if (e.key === ']') x.set({ speed: Math.min(3, x.speed + 0.25) });
      if (e.key === '?') x.set({ help: true });
    };
    addEventListener('keydown', key); return () => removeEventListener('keydown', key);
  }, []);
  useEffect(() => {
    if (!foot.current) return;
    const o = new ResizeObserver(() => setPad(foot.current!.offsetHeight + 80)); o.observe(foot.current); return () => o.disconnect();
  }, [s.ready]);
  useEffect(() => { document.documentElement.lang = s.lang; document.documentElement.dir = s.lang === 'ar' ? 'rtl' : 'ltr'; }, [s.lang]);
  if (!s.ready) return <p role="status" className="m-8 h-24 border-4 border-ink bg-disabled p-4">{t('Loading your library…')}</p>;
  return <div style={{ paddingBottom: pad }} className="sm:ps-20 xl:ps-52">
    <nav aria-label="Main" className="fixed inset-x-0 bottom-0 z-20 flex border-t-4 border-ink bg-ink pb-[env(safe-area-inset-bottom)] sm:inset-y-0 sm:end-auto sm:w-20 sm:flex-col sm:gap-2 sm:border-0 sm:p-1 xl:w-52">
      {nav.map(([to, label, Icon]) => <NavLink key={to} to={to} className={({ isActive }) => `flex h-16 flex-1 flex-col items-center justify-center text-[13px] font-extrabold sm:flex-none xl:h-12 xl:flex-row xl:justify-start xl:gap-3 xl:px-3 xl:text-base ${isActive ? 'bg-orange text-ink' : 'text-paper'}`}><Icon aria-hidden size={24} />{t(label)}</NavLink>)}
    </nav>
    <header className="sticky top-0 z-10 flex min-h-14 items-center border-b-4 border-ink bg-beige px-4 pt-[env(safe-area-inset-top)] text-xl font-black sm:hidden">{t(nav.find(n => n[0] === path)?.[1] ?? '')}</header>
    <header className="hidden items-center justify-between border-b-4 border-ink px-4 py-1 sm:flex"><span>{bar && (doc?.title ?? t('No document open'))}</span><Button aria-expanded={bar} onClick={() => setBar(!bar)}>{t(bar ? 'Hide title' : 'Show title')}</Button></header>
    {(() => { const Icon = nav.find(n => n[0] === path)?.[2]; return Icon && <Icon aria-hidden strokeWidth={1.25} style={{ bottom: pad - 16 }} className="pointer-events-none fixed -end-6 -z-10 h-64 w-64 text-orange opacity-25 sm:h-96 sm:w-96" />; })()}
    <main className="p-4 sm:p-8"><Outlet /></main>
    {s.toast && <div role="status" className="fixed end-4 top-4 z-50 max-w-xs border-4 border-ink bg-lime p-3 shadow-hard">{t(s.toast)} <Button onClick={() => s.set({ toast: '' })}>{t('Dismiss')}</Button></div>}
    <p aria-live="polite" className="sr-only">{s.playing ? t('Playing') + ': ' + text : t('Paused')}</p>
    <footer ref={foot} className="fixed inset-x-0 bottom-[calc(68px+env(safe-area-inset-bottom))] border-t-4 border-ink bg-paper p-3 sm:bottom-0 sm:start-20 xl:start-52">
      <div className="hidden sm:block"><Controls /><p className="mt-3 text-sm">{t('System voice. The neural engine is not connected yet.')}</p></div>
      <div className="flex items-center gap-3 sm:hidden">
        <Modal title={t('Now reading')} full trigger={<button className="min-h-12 min-w-0 flex-1 text-start"><span className="block truncate font-extrabold">{text ?? t('Nothing to read')}</span><span className="text-sm underline">{t('Open player')}</span></button>}>
          <p dir="auto" className="mb-6 min-h-32 bg-lime p-4 text-[20px]">{text}</p><Controls /><p className="mt-4 text-sm">{t('System voice. The neural engine is not connected yet.')}</p></Modal>
        <Button kind={reading ? 'primary' : 'ghost'} aria-label={t(s.playing ? 'Pause' : 'Play')} className="h-14 w-14 !px-0" disabled={!text} onClick={() => s.set({ playing: !s.playing })}>{s.playing ? <Pause className="mx-auto" /> : <Play className="mx-auto" />}</Button>
      </div>
    </footer>
    <Modal title={t('Keyboard shortcuts')} open={s.help} onOpenChange={help => s.set({ help })}><p>{t('Space: play or pause. Arrows: previous or next sentence. [ and ]: speed. ?: this help.')}</p></Modal>
  </div>;
}
