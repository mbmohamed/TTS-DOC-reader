import { t } from './i18n';
import { useEffect, useRef, useState } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router-dom';
import * as Slider from '@radix-ui/react-slider';
import { useStore } from './store';
import { AudioLines, BookOpen, Library, Mic, Pause, Play, Settings, Square } from 'lucide-react';
import { Button, Modal, Tip } from './ui';
import type { EngineId } from './api/types';

const nav = [['/', 'Library', Library], ['/reader', 'Reader', BookOpen], ['/voices', 'Voices', AudioLines], ['/sampler', 'Record', Mic], ['/settings', 'Settings', Settings]] as const;

interface VoiceChoice { engine: EngineId; voice: string; label: string; group: string }

function voiceChoices(s: ReturnType<typeof useStore.getState>): VoiceChoice[] {
  const out: VoiceChoice[] = [];
  const cat = s.catalog;
  if (!cat) return out;
  for (const p of cat.profiles) out.push({ engine: 'pocket', voice: p.id, label: p.name, group: 'My voices (Pocket clone)' });
  for (const [engineId, info] of Object.entries(cat.engines)) {
    for (const preset of info.presets) {
      out.push({
        engine: engineId as EngineId, voice: preset.id,
        label: preset.label + (preset.gender ? ` (${preset.gender})` : ''),
        group: info.label,
      });
    }
  }
  return out;
}

function Controls() {
  const reading = useLocation().pathname === '/reader';
  const s = useStore();
  const [voiceOpen, setVoiceOpen] = useState(false);
  const chunks = s.chunks;
  const i = Math.min(s.index, Math.max(0, chunks.length - 1));
  const cur = chunks[i];
  const jumpBoundary = (kind: 'page' | 'para', dir: number) => {
    if (!cur) return;
    const key = kind === 'page' ? (c: typeof cur) => c.page_start : (c: typeof cur) => c.boundary;
    const target = kind === 'page' ? cur.page_start + dir : undefined;
    let n = -1;
    if (kind === 'page') {
      n = chunks.findIndex((c, idx) => idx > i && (dir > 0 ? c.page_start === target : c.page_start === target));
      if (n < 0 && dir < 0) { // previous page = first chunk of the page before current's page
        const prevPage = chunks[i - 1]?.page_start;
        n = prevPage !== undefined ? chunks.findIndex(c => c.page_start === prevPage) : -1;
      }
    } else {
      n = dir > 0
        ? chunks.findIndex((c, idx) => idx > i && c.boundary === 'paragraph')
        : (() => { let last = -1; chunks.forEach((c, idx) => { if (idx < i && c.boundary === 'paragraph') last = idx; }); return last; })();
    }
    if (n >= 0) s.go(n);
    void key;
  };
  const time = (to: number) => {
    const sec = Math.round(chunks.slice(0, to).reduce((a, x) => a + x.text.split(' ').length, 0) / (2.7 * s.speed));
    return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, '0')}`;
  };
  const k = (label: string, icon: string, f: () => void) => (
    <Tip label={t(label)}><Button aria-label={t(label)} className="!px-2 !shadow-none border-s-0 first:border-s-[3px]" onClick={f}>{icon}</Button></Tip>
  );
  const box = 'flex items-center shadow-hard';
  const choices = voiceChoices(s);
  const activeChoice = choices.find(c => c.engine === s.engine && c.voice === s.voice);
  const engineInfo = s.catalog?.engines[s.engine];
  return <div className="flex flex-wrap items-center justify-center gap-x-5 gap-y-3 sm:justify-start">
    <div dir="ltr" className={box}>
      {k('Previous page', '⇤', () => jumpBoundary('page', -1))}
      {k('Previous paragraph', '«', () => jumpBoundary('para', -1))}
      {k('Previous sentence', '‹', () => s.go(i - 1))}
      <Button kind={reading ? 'primary' : 'ghost'} className="w-28 border-s-0 text-xl !shadow-none" disabled={!chunks.length}
        onClick={() => void s.playToggle()}>
        {s.transport === 'playing' ? <Pause className="inline" size={20} /> : <Play className="inline" size={20} />}
        {' '}{t(s.transport === 'playing' ? 'Pause' : s.transport === 'paused' ? 'Resume' : 'Play')}
      </Button>
      <Tip label={t('Stop')}><Button aria-label={t('Stop')} className="!px-2 !shadow-none border-s-0" disabled={s.transport === 'idle'} onClick={() => void s.stop()}><Square size={16} /></Button></Tip>
      {k('Next sentence', '›', () => s.go(i + 1))}
      {k('Next paragraph', '»', () => jumpBoundary('para', 1))}
      {k('Next page', '⇥', () => jumpBoundary('page', 1))}
    </div>
    <div dir="ltr" className={box}>
      {k('Slower', '−', () => s.setSpeed(s.speed - 0.25))}
      <span className="flex h-11 w-16 items-center justify-center border-y-[3px] border-ink font-mono">{s.speed}×</span>
      {k('Faster', '+', () => s.setSpeed(s.speed + 0.25))}
    </div>
    <Modal title={t('Choose voice')} open={voiceOpen} onOpenChange={setVoiceOpen}
      trigger={<Button>{t('Voice')}: {activeChoice?.label ?? engineInfo?.label ?? t('System')}</Button>}>
      {s.catalogError && <p role="alert" className="text-error">{s.catalogError}</p>}
      {Array.from(new Set(choices.map(c => c.group))).map(group => (
        <div key={group} className="mb-3">
          <h3 className="font-black">{group}</h3>
          {choices.filter(c => c.group === group).map(c => (
            <Button key={`${c.engine}:${c.voice}`} className="mb-2 w-full" kind={c.engine === s.engine && c.voice === s.voice ? 'secondary' : 'ghost'}
              onClick={() => { s.setEngineVoice(c.engine, c.voice); setVoiceOpen(false); }}>
              {c.engine === s.engine && c.voice === s.voice && '✓ '}{c.label}
            </Button>
          ))}
        </div>
      ))}
      {!choices.length && <p>{t('Loading voices…')}</p>}
    </Modal>
    <div dir="ltr" className="flex w-full items-center gap-3">
      <Slider.Root className="relative flex h-11 flex-1 items-center" min={0} max={Math.max(0, chunks.length - 1)} value={[i]}
        onValueCommit={([n]) => s.go(n)}>
        <Slider.Track className="relative h-4 flex-1 border-[3px] border-ink bg-beige">
          <Slider.Range className="absolute h-full bg-orange" />
        </Slider.Track>
        <Slider.Thumb aria-label={t('Position')} className="block h-7 w-4 border-[3px] border-ink bg-orange" />
      </Slider.Root>
      <span className="font-mono text-sm">≈{time(i)} / {time(chunks.length)}</span>
    </div>
  </div>;
}

export default function Layout() {
  const s = useStore();
  const [bar, setBar] = useState(true);
  const foot = useRef<HTMLElement>(null);
  const [pad, setPad] = useState(200);
  const path = useLocation().pathname;
  const reading = path === '/reader';
  const i = Math.min(s.index, Math.max(0, s.chunks.length - 1));
  const text = s.chunks[i]?.text;
  const engineInfo = s.catalog?.engines[s.engine];

  useEffect(() => { void s.loadCatalog(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (el.closest('input,textarea,[role=slider],[role=dialog],[role=combobox]') || (el.closest('button') && !el.dataset.s && e.code === 'Space')) return;
      const x = useStore.getState();
      if (e.code === 'Space') { e.preventDefault(); void x.playToggle(); }
      if (e.key === 'ArrowRight') x.go(x.index + 1);
      if (e.key === 'ArrowLeft') x.go(x.index - 1);
      if (e.key === '[') x.setSpeed(x.speed - 0.25);
      if (e.key === ']') x.setSpeed(x.speed + 0.25);
      if (e.key === '?') x.set({ help: true });
    };
    addEventListener('keydown', key);
    return () => removeEventListener('keydown', key);
  }, []);

  useEffect(() => {
    if (!foot.current) return;
    const o = new ResizeObserver(() => setPad(foot.current!.offsetHeight + 80));
    o.observe(foot.current);
    return () => o.disconnect();
  }, [s.ready]);

  useEffect(() => {
    document.documentElement.lang = s.lang;
    document.documentElement.dir = s.lang === 'ar' ? 'rtl' : 'ltr';
  }, [s.lang]);

  if (!s.ready) return <p role="status" className="m-8 h-24 border-4 border-ink bg-disabled p-4">{t('Loading your library…')}</p>;

  const statusLine = s.catalogError
    ? s.catalogError
    : `${engineInfo?.label ?? s.engine} · ${t(s.transport === 'playing' ? 'Playing' : s.transport)}`;

  return <div style={{ paddingBottom: pad }} className="sm:ps-20 xl:ps-52">
    <nav aria-label="Main" className="fixed inset-x-0 bottom-0 z-20 flex border-t-4 border-ink bg-ink pb-[env(safe-area-inset-bottom)] sm:inset-y-0 sm:end-auto sm:w-20 sm:flex-col sm:gap-2 sm:border-0 sm:p-1 xl:w-52">
      {nav.map(([to, label, Icon]) => (
        <NavLink key={to} to={to} className={({ isActive }) =>
          `flex h-16 flex-1 flex-col items-center justify-center text-[13px] font-extrabold sm:flex-none xl:h-12 xl:flex-row xl:justify-start xl:gap-3 xl:px-3 xl:text-base ${isActive ? 'bg-orange text-ink' : 'text-paper'}`}>
          <Icon aria-hidden size={24} />{t(label)}
        </NavLink>
      ))}
    </nav>
    <header className="sticky top-0 z-10 flex min-h-14 items-center border-b-4 border-ink bg-beige px-4 pt-[env(safe-area-inset-top)] text-xl font-black sm:hidden">
      {t(nav.find(n => n[0] === path)?.[1] ?? '')}
    </header>
    <header className="hidden items-center justify-between border-b-4 border-ink px-4 py-1 sm:flex">
      <span>{bar && (s.docInfo?.title || t('No document open'))}</span>
      <Button aria-expanded={bar} onClick={() => setBar(!bar)}>{t(bar ? 'Hide title' : 'Show title')}</Button>
    </header>
    {(() => {
      const Icon = nav.find(n => n[0] === path)?.[2];
      return Icon && <Icon aria-hidden strokeWidth={1.25} style={{ bottom: pad - 16 }} className="pointer-events-none fixed -end-6 -z-10 h-64 w-64 text-orange opacity-25 sm:h-96 sm:w-96" />;
    })()}
    <main className="p-4 sm:p-8"><Outlet /></main>
    {s.busy && <div role="status" className="fixed start-4 top-4 z-50 border-4 border-ink bg-paper p-3 shadow-hard">{s.busy}</div>}
    {s.toast && (
      <div role="status" className="fixed end-4 top-4 z-50 max-w-xs border-4 border-ink bg-lime p-3 shadow-hard">
        {t(s.toast)} <Button onClick={() => s.set({ toast: '' })}>{t('Dismiss')}</Button>
      </div>
    )}
    <p aria-live="polite" className="sr-only">{s.transport === 'playing' ? t('Playing') + ': ' + (text ?? '') : t('Paused')}</p>
    <footer ref={foot} className="fixed inset-x-0 bottom-[calc(68px+env(safe-area-inset-bottom))] border-t-4 border-ink bg-paper p-3 sm:bottom-0 sm:start-20 xl:start-52">
      <div className="hidden sm:block">
        <Controls />
        <p className="mt-3 text-sm">{statusLine}{engineInfo && !engineInfo.available ? ' — ' + engineInfo.note : ''}</p>
      </div>
      <div className="flex items-center gap-3 sm:hidden">
        <Modal title={t('Now reading')} full trigger={
          <button className="min-h-12 min-w-0 flex-1 text-start">
            <span className="block truncate font-extrabold">{text ?? t('Nothing to read')}</span>
            <span className="text-sm underline">{t('Open player')}</span>
          </button>}>
          <p dir="auto" className="mb-6 min-h-32 bg-lime p-4 text-[20px]">{text}</p>
          <Controls />
          <p className="mt-4 text-sm">{statusLine}</p>
        </Modal>
        <Button kind={reading ? 'primary' : 'ghost'} aria-label={t(s.transport === 'playing' ? 'Pause' : 'Play')}
          className="h-14 w-14 !px-0" disabled={!s.chunks.length} onClick={() => void s.playToggle()}>
          {s.transport === 'playing' ? <Pause className="mx-auto" /> : <Play className="mx-auto" />}
        </Button>
      </div>
    </footer>
    <Modal title={t('Keyboard shortcuts')} open={s.help} onOpenChange={help => s.set({ help })}>
      <p>{t('Space: play, pause or resume. Arrows: previous or next sentence. [ and ]: speed. ?: this help.')}</p>
    </Modal>
  </div>;
}
