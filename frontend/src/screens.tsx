import { t } from './i18n';
import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import * as Tabs from '@radix-ui/react-tabs';
import * as Toggle from '@radix-ui/react-toggle';
import * as Select from '@radix-ui/react-select';
import { useStore, type SkipSettings } from './store';
import { api, ApiError, isAndroidLocal } from './api/client';
import { audioToWav24k } from './platform/wav';
import { Button, Card, Modal } from './ui';
import type { EngineId } from './api/types';

const field = 'min-h-11 border-[3px] border-ink bg-paper px-3';
const tab = 'min-h-11 border-[3px] border-ink px-3 font-extrabold data-[state=active]:bg-orange';
const ACCEPT = '.pdf,.epub,.docx,.html,.htm,.txt';

export function Library() {
  const s = useStore(), nav = useNavigate();
  const [error, setError] = useState(''), [paste, setPaste] = useState(''), [path, setPath] = useState('');
  const open = async (f?: File | Blob, name?: string) => {
    if (!f) return;
    setError('');
    const ok = await s.openUpload(f, name ?? (f instanceof File ? f.name : 'document'));
    if (ok) nav('/reader'); else setError('✕ The document could not be opened. Check the server and try again.');
  };
  const openFromPath = async () => {
    if (!path.trim()) return;
    setError('');
    const ok = await s.openPath(path.trim());
    if (ok) nav('/reader'); else setError('✕ Could not open that path on the server machine.');
  };
  const resume = (sessionId: string) => {
    if (sessionId !== s.sessionId) { s.set({ sessionId }); void s.processCurrent(); }
    nav('/reader');
  };
  return <><h1>{t('Library')}</h1>
    <label onDragOver={e => e.preventDefault()} onDrop={e => { e.preventDefault(); open(e.dataTransfer.files[0]); }}
      className="mb-4 block cursor-pointer border-4 border-dashed border-ink bg-paper p-10 text-center text-xl font-black focus-within:bg-lime">
      {t('Choose a PDF, EPUB, DOCX, HTML or TXT file')}
      <input type="file" accept={ACCEPT} className="sr-only" onChange={e => void open(e.target.files?.[0])} />
    </label>
    <div className="mb-4 flex flex-wrap gap-2">
      <input aria-label={t('File path on the server')} placeholder={t('…or paste a path on this machine, e.g. /home/me/book.pdf')}
        value={path} onChange={e => setPath(e.target.value)} onKeyDown={e => { if (e.key === 'Enter') void openFromPath(); }} className={field + ' min-w-0 flex-1'} />
      <Button onClick={() => void openFromPath()} disabled={!path.trim()}>{t('Open path')}</Button>
    </div>
    {s.busy && <div role="status">{s.busy}<progress className="block w-full" /></div>}
    <p role="alert" className="text-error">{t(error)}</p>
    <textarea aria-label={t('Paste text')} placeholder={t('Or paste text here')} value={paste}
      onChange={e => setPaste(e.target.value)} className={field + ' block w-full'} />
    <Button className="my-3 w-full sm:w-auto" disabled={!paste.trim()}
      onClick={() => void open(new Blob([paste], { type: 'text/plain' }), 'Pasted text.txt')}>{t('Read pasted text')}</Button>
    {!s.library.length && <Card><h2 className="text-xl font-black">{t('No documents yet')}</h2>
      <Button kind="primary" onClick={() => void open(new Blob(['This is a sample document. Press Play in the reader to hear it.'], { type: 'text/plain' }), 'Sample.txt')}>
        {t('Try a sample')}</Button></Card>}
    <div className="flex flex-col gap-x-6 sm:flex-row sm:flex-wrap">
      {s.library.map(d => (
        <Card key={d.sessionId} className="sm:w-72">
          <h2 className="text-xl font-black">{d.title}</h2>
          <p>{t('Opened')} {new Date(d.opened).toLocaleDateString(s.lang)}</p>
          {d.sessionId === s.sessionId && s.docInfo && <p>{t('Pages')}: {s.docInfo.page_count}</p>}
          {d.sessionId === s.sessionId && <progress aria-label={t('Progress')} className="my-2 w-full border-[3px] border-ink accent-orange"
            max={Math.max(1, s.chunks.length)} value={s.index + 1} />}
          <Button onClick={() => resume(d.sessionId)}>{t('Resume')}</Button>
        </Card>
      ))}
    </div></>;
}

export function Reader() {
  const s = useStore();
  if (!s.docInfo || !s.chunks.length) return <><h1>{t('Reader')}</h1><Link to="/" className="underline">{t('Open a document')}</Link></>;
  const chunks = s.chunks;
  const page = chunks[s.index]?.page_start ?? 1;
  const pages = [...new Set(chunks.map(x => x.page_start))];
  const to = (pred: (x: typeof chunks[number]) => boolean) => { const n = chunks.findIndex(pred); if (n >= 0) s.seek(n); };
  const skippedEntries = Object.entries(s.skippedByReason);
  const panel = () => (
    <Tabs.Root dir={s.lang === 'ar' ? 'rtl' : 'ltr'} defaultValue="pages" className="w-full">
      <Tabs.List className="mb-3 flex gap-2">
        {['pages', 'contents', 'skipped'].map(v => (
          <Tabs.Trigger key={v} value={v} className={tab}>{t(v[0].toUpperCase() + v.slice(1))}</Tabs.Trigger>
        ))}
      </Tabs.List>
      <Tabs.Content value="pages" className="max-h-96 overflow-auto">
        {pages.map(p => <Button key={p} kind={p === page ? 'primary' : 'ghost'} className="m-1" onClick={() => to(x => x.page_start === p)}>{p}</Button>)}
      </Tabs.Content>
      <Tabs.Content value="contents">
        {chunks.map((x, i) => x.boundary === 'heading' &&
          <Button key={i} className="mb-2 block" onClick={() => s.seek(i)}>{x.text}</Button>)}
        {!chunks.some(x => x.boundary === 'heading') && <p>{t('No headings found.')}</p>}
      </Tabs.Content>
      <Tabs.Content value="skipped">
        {!skippedEntries.length && !s.flagged.length && t('Nothing skipped.')}
        {skippedEntries.map(([reason, items]) => (
          <div key={reason}>
            <h2 className="font-black">{reason} ({items.length})</h2>
            {items.slice(0, 60).map(it => (
              <div key={it.block_id} className="mb-3">
                <p>page {it.page}: {it.text}</p>
                <Button onClick={() => void s.restoreSkip(it.fingerprint)}>{t('Restore this')}</Button>{' '}
                <Button onClick={() => void s.alwaysSkip(it.text)}>{t('Always skip')}</Button>
              </div>
            ))}
          </div>
        ))}
        {s.flagged.length > 0 && <div><h2 className="font-black">{t('Kept — low confidence')}</h2>
          {s.flagged.slice(0, 30).map(it => <div key={it.block_id} className="mb-3"><p>page {it.page}: {it.text}</p></div>)}
        </div>}
      </Tabs.Content>
    </Tabs.Root>
  );
  return <><h1>{s.docInfo.title || t('Reader')}</h1>
    <Modal title={t('In this document')} full trigger={<Button className="mb-4 w-full sm:w-auto xl:hidden">{t('Pages, contents and skipped')}</Button>}>{panel()}</Modal>
    <div className="flex flex-col-reverse items-start gap-6 xl:flex-row">
      <Card className="w-full max-w-[68ch] bg-paper text-[20px] font-semibold leading-[1.8] sm:p-10">
        <div dir="auto">
          {chunks.map((x, i) => x.page_start === page && (
            <span key={i} role="button" tabIndex={0} aria-current={i === s.index}
              onClick={() => s.seek(i)} onKeyDown={e => e.key === 'Enter' && s.seek(i)}
              className={'cursor-pointer box-decoration-clone ' +
                (x.boundary === 'heading' ? 'mb-4 block font-display text-[32px] font-extrabold leading-tight ' : '') +
                (i === s.index ? 'bg-lime underline decoration-4 underline-offset-4' : 'hover:underline')}>
              {x.text}{' '}
            </span>
          ))}
        </div>
      </Card>
      <div className="hidden w-72 xl:block">{panel()}</div>
    </div></>;
}

export function Voices() {
  const s = useStore(), [q, setQ] = useState(''), [sort, setSort] = useState('newest');
  const profiles = (s.catalog?.profiles ?? []).filter(v => v.name.toLowerCase().includes(q.toLowerCase()));
  const sorted = [...profiles].sort((a, b) => sort === 'name' ? a.name.localeCompare(b.name) : b.created_at.localeCompare(a.created_at));
  // Single-audio controller: exactly one preview plays at a time; pressing
  // play again (or another preview) stops the current one first — samples
  // can never overlap.
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const objectUrlRef = useRef<string | null>(null);
  const [playingKey, setPlayingKey] = useState<string | null>(null);
  const [loadingKey, setLoadingKey] = useState<string | null>(null);
  const stopAudio = () => {
    if (audioRef.current) { audioRef.current.pause(); audioRef.current = null; }
    s.stopPreview();
    if (window.speechSynthesis) speechSynthesis.cancel();
    if (objectUrlRef.current) { URL.revokeObjectURL(objectUrlRef.current); objectUrlRef.current = null; }
    setPlayingKey(null); setLoadingKey(null);
  };
  useEffect(() => () => {
    if (audioRef.current) audioRef.current.pause();
    if (objectUrlRef.current) URL.revokeObjectURL(objectUrlRef.current);
  }, []);
  const playSample = async (id: string) => {
    const key = `profile:${id}`;
    if (playingKey === key) { stopAudio(); return; }
    stopAudio();
    const src = isAndroidLocal() ? await api.localSampleObjectUrl(id) : api.voiceSampleUrl(id);
    const a = new Audio(src);
    audioRef.current = a;
    setPlayingKey(key);
    a.onended = () => { if (audioRef.current === a) { audioRef.current = null; setPlayingKey(null); } };
    a.play().catch(() => {
      if (audioRef.current === a) { audioRef.current = null; setPlayingKey(null); }
      s.set({ toast: 'The sample could not play.' });
    });
  };
  const previewPreset = async (p: { engine: EngineId; voice: string }) => {
    const key = `preset:${p.engine}:${p.voice}`;
    if (playingKey === key || loadingKey === key) { stopAudio(); return; }
    stopAudio();
    if (isAndroidLocal()) {
      if (p.engine !== 'system' && p.engine !== 'kokoro') {
        s.set({ toast: 'Engine previews arrive in phase 2 on Android — preview the system or Kokoro voices instead.' });
        return;
      }
      setPlayingKey(key);
      try {
        await s.previewVoice('Hello. This is a preview of the selected voice.', p.voice, p.engine);
      } finally {
        setPlayingKey(prev => (prev === key ? null : prev));
      }
      return;
    }
    if (p.engine === 'system') {
      const u = new SpeechSynthesisUtterance('Hello. This is a preview of the selected voice.');
      const match = speechSynthesis.getVoices().find(v => v.name === p.voice);
      if (match) u.voice = match;
      setPlayingKey(key);
      u.onend = () => setPlayingKey(prev => (prev === key ? null : prev));
      u.onerror = () => setPlayingKey(prev => (prev === key ? null : prev));
      speechSynthesis.speak(u);
      return;
    }
    setLoadingKey(key);
    try {
      const blob = await api.previewVoice(p.engine, p.voice);
      const url = URL.createObjectURL(blob);
      objectUrlRef.current = url;
      const a = new Audio(url);
      audioRef.current = a;
      setPlayingKey(key);
      a.onended = () => {
        URL.revokeObjectURL(url);
        if (objectUrlRef.current === url) objectUrlRef.current = null;
        if (audioRef.current === a) { audioRef.current = null; setPlayingKey(null); }
      };
      await a.play();
    } catch (e) {
      s.set({ toast: e instanceof ApiError ? e.message : 'Preview failed.' });
    } finally {
      setLoadingKey(prev => (prev === key ? null : prev));
    }
  };
  const presets = Object.entries(s.catalog?.engines ?? {})
    .flatMap(([engineId, info]) => info.presets
      .filter(p => p.label.toLowerCase().includes(q.toLowerCase()))
      .map(p => ({ engine: engineId as EngineId, available: info.available, label: p.label, voice: p.id, group: info.label })));
  return <><h1>{t('Voices')}</h1>
    {s.catalogError && <p role="alert" className="text-error">{s.catalogError}</p>}
    {!sorted.length && <Card><h2 className="text-xl font-black">{t('No voices registered')}</h2>
      <Link to="/sampler" className="inline-block border-[3px] border-ink bg-orange px-4 py-2 font-extrabold">{t('Add your first voice')}</Link></Card>}
    {!!(sorted.length || presets.length) && <>
      <div className="mb-6 flex flex-wrap gap-3">
        <input aria-label={t('Search voices')} placeholder={t('Search voices')} value={q} onChange={e => setQ(e.target.value)} className={field} />
        <Select.Root value={sort} onValueChange={setSort}>
          <Select.Trigger aria-label={t('Sort')} className={field}><Select.Value /> ▾</Select.Trigger>
          <Select.Portal><Select.Content className="border-[3px] border-ink bg-paper"><Select.Viewport>
            {[['newest', 'Newest'], ['name', 'Name']].map(([v, l]) => (
              <Select.Item key={v} value={v} className="cursor-pointer px-4 py-2 data-[highlighted]:bg-lime">
                <Select.ItemText>{t(l)}</Select.ItemText>
              </Select.Item>))}
          </Select.Viewport></Select.Content></Select.Portal>
        </Select.Root>
      </div>
      <div className="flex flex-col gap-x-6 sm:flex-row sm:flex-wrap">
        {sorted.map(v => (
          <Card key={v.id} className="sm:w-72">
            <h2 className="text-xl font-black">{v.name}</h2>
            {s.engine === 'pocket' && s.voice === v.id && <p className="mb-2 bg-green px-2 text-beige">✓ {t('Active')}</p>}
            <p className="font-mono text-sm">{v.duration_seconds.toFixed(1)} s · {v.source}</p>
            <div className="mt-2 flex flex-wrap gap-2">
              <Button onClick={() => void playSample(v.id)}>{playingKey === `profile:${v.id}` ? '⏹ ' + t('Stop') : t('Play sample')}</Button>
              <Button kind="secondary" onClick={() => s.setEngineVoice('pocket', v.id)}>{t('Set active')}</Button>
              {!isAndroidLocal() &&
                <a className="inline-flex min-h-11 items-center border-[3px] border-ink bg-paper px-4 font-extrabold shadow-hard"
                  href={api.voiceExportUrl(v.id)}>{t('Export')}</a>}
              <Modal title={t('Delete') + ': ' + v.name} trigger={<Button>{t('Delete')}</Button>}>
                <p>{v.description || t('No description')}</p>
                <Button kind="destructive" onClick={() => void s.deleteVoice(v.id)}>⚠ {t('Delete voice')}</Button>
              </Modal>
            </div>
          </Card>
        ))}
      </div>
      <h2 className="mb-3 mt-8 text-xl font-black">{t('Preset voices')}</h2>
      <div className="flex flex-col gap-x-6 sm:flex-row sm:flex-wrap">
        {presets.map(p => (
          <Card key={`${p.engine}:${p.voice}`} className="sm:w-72">
            <h2 className="text-xl font-black">{p.label}</h2>
            <p className="font-mono text-sm">{p.group}{p.available ? '' : ' — ' + t('not installed')}</p>
            <div className="mt-2 flex flex-wrap gap-2">
              <Button kind={s.engine === p.engine && s.voice === p.voice ? 'secondary' : 'ghost'}
                disabled={!p.available} onClick={() => s.setEngineVoice(p.engine, p.voice)}>
                {s.engine === p.engine && s.voice === p.voice ? '✓ ' : ''}{t('Set active')}
              </Button>
              <Button disabled={!p.available}
                onClick={() => void previewPreset(p)}>
                {loadingKey === `preset:${p.engine}:${p.voice}` ? t('Loading…')
                  : playingKey === `preset:${p.engine}:${p.voice}` ? '⏹ ' + t('Stop')
                  : '▶ ' + t('Preview')}
              </Button>
            </div>
          </Card>
        ))}
      </div>
    </>}</>;
}

export function Sampler() {
  const s = useStore(), nav = useNavigate();
  const [rec, setRec] = useState<MediaRecorder | null>(null);
  const [level, setLevel] = useState(0), [sec, setSec] = useState(0);
  const [error, setError] = useState(''), [done, setDone] = useState(false);
  const [name, setName] = useState(''), [desc, setDesc] = useState(''), [ok, setOk] = useState(false);
  const [res, setRes] = useState<{ blob: Blob; seconds: number; clip: boolean; noisy: boolean; wave: number[] } | null>(null);
  useEffect(() => () => { if (rec?.state === 'recording') rec.stop(); }, [rec]);
  const review = async (blob: Blob) => {
    const ac = new AudioContext();
    try {
      const b = await ac.decodeAudioData(await blob.arrayBuffer());
      const d = b.getChannelData(0);
      const size = Math.max(1, Math.floor(d.length / 60));
      const rms = Array.from({ length: 60 }, (_, i) => {
        const seg = d.subarray(i * size, (i + 1) * size);
        return Math.sqrt(seg.reduce((a, x) => a + x * x, 0) / Math.max(1, seg.length));
      });
      setRes({
        blob, seconds: b.duration,
        clip: d.filter(x => Math.abs(x) > 0.99).length / d.length > 0.001,
        noisy: [...rms].sort((a, c) => a - c)[6] > 0.03, wave: rms,
      });
    } catch {
      setError('✕ Audio could not be decoded. Try a WAV file.');
    } finally { await ac.close().catch(() => undefined); }
  };
  const record = async () => {
    setError(''); setDone(false); setRes(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const m = new MediaRecorder(stream);
      const ac = new AudioContext();
      const an = ac.createAnalyser();
      const buf = new Float32Array(an.fftSize);
      const parts: Blob[] = [];
      const start = Date.now();
      ac.createMediaStreamSource(stream).connect(an);
      const timer = setInterval(() => {
        an.getFloatTimeDomainData(buf);
        setLevel(Math.max(...Array.from(buf)));
        setSec(Math.floor((Date.now() - start) / 1000));
      }, 100);
      m.ondataavailable = e => parts.push(e.data);
      m.onstop = () => {
        clearInterval(timer);
        void ac.close().catch(() => undefined);
        stream.getTracks().forEach(x => x.stop());
        setRec(null); setLevel(0);
        void review(new Blob(parts, { type: m.mimeType }));
      };
      m.start();
      setRec(m);
    } catch {
      setError('✕ Microphone unavailable. Allow access, or upload a file.');
    }
  };
  const pass = !!res && res.seconds >= 3 && res.seconds <= 30 && !res.clip && !res.noisy;
  const mark = (good: boolean, label: string) => <p>{good ? '✓ ' + t('Pass') : '✕ ' + t('Fail')}: {label}</p>;
  const register = async () => {
    if (!res || !pass || !name.trim()) return;
    try {
      const wav = await audioToWav24k(res.blob);
      const profile = await s.createVoice(wav, name.trim(), desc.trim());
      if (profile) {
        s.setEngineVoice('pocket', profile.id);
        setRes(null); setName(''); setDesc(''); setOk(false); setDone(true);
        nav('/voices');
      }
    } catch {
      setError('✕ The recording could not be converted. Try a WAV upload instead.');
    }
  };
  return <><h1>{t('Add a voice')}</h1>
    <Card><h2 className="text-xl font-black">{t('1. Record or upload')}</h2>
      <p>{t('Read aloud for 5 to 15 seconds (3 to 30 accepted).')}</p>
      <meter aria-label={t('Input level')} className="h-6 w-full" max={1} value={level} />
      <Button className="mb-2 mt-4 w-full" kind={pass ? 'ghost' : 'primary'} onClick={() => rec ? rec.stop() : void record()}>
        {t(rec ? 'Stop' : 'Record')}</Button> <span className="block text-center font-mono">{sec}s</span>
      <label className="mt-3 block">{t('Upload audio')}
        <input type="file" accept="audio/*" onChange={e => { const f = e.target.files?.[0]; if (f) { setError(''); setDone(false); void review(f); } }} />
      </label><p role="alert" className="text-error">{t(error)}</p></Card>
    {res && <Card><h2 className="text-xl font-black">{t('2. Review')}</h2>
      <div role="img" aria-label={t('Waveform')} className="flex h-20 items-center gap-px">
        {res.wave.map((v, i) => <i key={i} className="flex-1 bg-ink" style={{ height: Math.min(100, 4 + v * 300) + '%' }} />)}
      </div>
      {mark(res.seconds >= 3 && res.seconds <= 30, t('length') + ' ' + res.seconds.toFixed(1) + ' s')}
      {mark(!res.clip, t('clipping'))}{mark(!res.noisy, t('background noise (estimate)'))}
      {!pass && <Button onClick={() => void record()}>{t('Re-record')}</Button>}</Card>}
    {pass && <Card><h2 className="text-xl font-black">{t('3. Name and register')}</h2>
      <input aria-label={t('Voice name')} placeholder={t('Voice name')} value={name} onChange={e => setName(e.target.value)} className={field + ' block'} />
      <input aria-label={t('Description')} placeholder={t('Description')} value={desc} onChange={e => setDesc(e.target.value)} className={field + ' my-2 block'} />
      <label className="mb-2 block"><input type="checkbox" checked={ok} onChange={e => setOk(e.target.checked)} />{t('I have permission to use this voice')}</label>
      <Button kind="primary" disabled={!ok || !name.trim() || !!s.busy} onClick={() => void register()}>{t('Register voice')}</Button></Card>}
    {done && <p role="status">✓ {t('Voice registered.')} <Link to="/voices" className="underline">{t('View voices')}</Link></p>}</>;
}

export function Settings() {
  const s = useStore();
  const [pat, setPat] = useState('');
  const [added, setAdded] = useState<string[]>([]);
  let re: RegExp | null = null, bad = false;
  try { if (pat) re = new RegExp(pat, 'i'); } catch { bad = true; }
  const hits = re ? s.chunks.filter(c => re!.test(c.text)) : [];
  const skipLabels: [keyof SkipSettings, string][] = [
    ['skip_footnotes', 'Footnotes'],
    ['skip_bibliography', 'Bibliography'],
    ['skip_table_of_contents', 'Table of contents'],
    ['skip_dedications', 'Dedications'],
    ['skip_captions', 'Figure & table captions'],
    ['skip_sidebars', 'Sidebars & marginalia'],
  ];
  const engines: [EngineId, string][] = [
    ['junco', 'Lite — Junco'], ['pocket', 'Quality — Pocket'], ['kokoro', 'Kokoro presets'], ['system', 'Browser voice'],
  ];
  return <><h1>{t('Settings')}</h1>
    <Card><h2 className="mb-2 text-xl font-black">{t('Language')}</h2>
      <div className="flex flex-wrap gap-3">
        {([['en', 'English'], ['fr', 'Français'], ['ar', 'العربية']] as const).map(([id, n]) => (
          <Button key={id} lang={id} aria-pressed={s.lang === id} kind={s.lang === id ? 'secondary' : 'ghost'}
            onClick={() => s.set({ lang: id })}>{s.lang === id && '✓ '}{n}</Button>
        ))}
      </div>
      <p className="mt-2 text-sm">{t('Interface language. Documents are read in English.')}</p></Card>
    <Card><h2 className="text-xl font-black">{t('Engine')}</h2>
      <div className="flex flex-wrap gap-3">
        {engines.map(([id, label]) => {
          const info = s.catalog?.engines[id];
          return <Button key={id} kind={s.engine === id ? 'secondary' : 'ghost'} aria-pressed={s.engine === id}
            disabled={info ? !info.available : false}
            onClick={() => s.setEngineVoice(id, '')}>{s.engine === id && '✓ '}{label}</Button>;
        })}
      </div>
      {s.catalogError && <p role="alert" className="text-error">{s.catalogError}</p>}</Card>
    <Card><h2 className="text-xl font-black">{t('Skip while reading')}</h2>
      <div>{skipLabels.map(([k, label]) => (
        <Toggle.Root key={k} pressed={s.skip[k]} onPressedChange={v => s.set({ skip: { ...s.skip, [k]: v } })}
          className="flex min-h-14 w-full items-center justify-between border-b-[3px] border-ink text-start font-extrabold">
          {t(label)}
          <span className={'w-16 border-[3px] border-ink text-center ' + (s.skip[k] ? 'bg-lime' : 'bg-disabled')}>{t(s.skip[k] ? 'On' : 'Off')}</span>
        </Toggle.Root>
      ))}</div>
      <p className="mt-2 text-sm">{t('Changes apply the next time the document is cleaned — reopen the document, or it re-cleans on next open.')}</p></Card>
    <Card><details><summary className="min-h-11 cursor-pointer text-xl font-black">{t('Advanced: skip patterns')}</summary>
      {added.map(p => <p key={p} className="font-mono text-sm">{p} <Button onClick={() => setAdded(added.filter(x => x !== p))}>{t('Remove')}</Button></p>)}
      <input aria-label={t('New pattern')} placeholder={t('Pattern to test')} value={pat} onChange={e => setPat(e.target.value)} className={field} />{' '}
      <Button disabled={!re || !s.sessionId}
        onClick={() => { void s.alwaysSkip(pat); setAdded([...added, pat]); setPat(''); }}>{t('Always skip in this document')}</Button>
      <p role="status">{bad ? t('✕ Invalid pattern. Check brackets.') : pat ? t('matching pieces') + ': ' + hits.length : t('Open a document first, then test a pattern against its text.')}</p>
      {hits.slice(0, 5).map((h, i) => <p key={i}>{h.text}</p>)}</details></Card>
    <Card><h2 className="text-xl font-black">{t('Privacy')}</h2>
      <p>{t('Documents are processed by the local reader server on this machine and are never uploaded anywhere. Voice samples you register are stored in its local voice library.')}</p>
      <div className="flex flex-wrap gap-3">
        <Modal title={t('Reset preferences')} trigger={<Button>{t('Reset preferences')}</Button>}>
          <Button kind="destructive" onClick={() => s.resetPrefs()}>⚠ {t('Reset preferences')}</Button>
        </Modal>
      </div></Card></>;
}
