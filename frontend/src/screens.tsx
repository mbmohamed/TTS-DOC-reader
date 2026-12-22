import { t } from './i18n';
import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import * as Tabs from '@radix-ui/react-tabs';
import * as Toggle from '@radix-ui/react-toggle';
import * as Select from '@radix-ui/react-select';
import { clean, newDoc, useDoc, useStore } from './store';
import { Button, Card, Modal } from './ui';
const field = 'min-h-11 border-[3px] border-ink bg-paper px-3';
const tab = 'min-h-11 border-[3px] border-ink px-3 font-extrabold data-[state=active]:bg-orange';

export function Library() {
  const s = useStore(), nav = useNavigate(), [error, setError] = useState(''), [busy, setBusy] = useState(false), [paste, setPaste] = useState('');
  const load = (title: string, raw: string) => { if (!raw.trim()) return setError('✕ No text found. Choose another file.'); s.open(newDoc(title, raw)); nav('/reader'); };
  const open = async (f?: File) => {
    if (!f) return;
    if (!/\.(txt|html?|docx)$/i.test(f.name)) return setError('✕ PDF and EPUB are not supported yet. Use TXT, HTML or DOCX.');
    setBusy(true); setError('');
    try {
      if (/docx$/i.test(f.name)) { const m = await import('mammoth'); load(f.name, (await m.default.extractRawText({ arrayBuffer: await f.arrayBuffer() })).value); }
      else { const t = await f.text(); load(f.name, /html?$/i.test(f.name) ? [...new DOMParser().parseFromString(t, 'text/html').querySelectorAll('h1,h2,h3,p,li')].map(e => e.textContent).join('\n') : t); }
    } catch { setError('✕ The file could not be read. Try saving it again.'); } finally { setBusy(false); }
  };
  return <><h1>{t('Library')}</h1>
    <label onDragOver={e => e.preventDefault()} onDrop={e => { e.preventDefault(); open(e.dataTransfer.files[0]); }} className="mb-4 block cursor-pointer border-4 border-dashed border-ink bg-paper p-10 text-center text-xl font-black focus-within:bg-lime">{t('Choose a TXT, HTML or DOCX file')}<input type="file" accept=".txt,.html,.htm,.docx" className="sr-only" onChange={e => open(e.target.files?.[0])} /></label>
    {busy && <div role="status">{t('Reading file')}<progress className="block w-full" /></div>}<p role="alert" className="text-error">{t(error)}</p>
    <textarea aria-label={t('Paste text')} placeholder={t('Or paste text here')} value={paste} onChange={e => setPaste(e.target.value)} className={field + ' block w-full'} /><Button className="my-3 w-full sm:w-auto" disabled={!paste.trim()} onClick={() => load('Pasted text', paste)}>{t('Read pasted text')}</Button>
    {!s.docs.length && <Card><h2 className="text-xl font-black">{t('No documents yet')}</h2><Button kind="primary" onClick={() => load('Sample', 'This is a sample. Press Play to hear it.')}>{t('Try a sample')}</Button></Card>}
    <div className="flex flex-col gap-x-6 sm:flex-row sm:flex-wrap">{s.docs.map(d => { const c = clean(d, s.skip).sents; return <Card key={d.id} className="sm:w-72"><h2 className="text-xl font-black">{d.title}</h2><p>{t('Pages')}: {c.at(-1)?.page ?? 0}. {t('Opened')} {new Date(d.opened).toLocaleDateString(s.lang)}</p>
      <progress aria-label={t('Progress')} className="my-2 w-full border-[3px] border-ink accent-orange" max={c.length} value={d.index + 1} /><Button onClick={() => { s.open(d); nav('/reader'); }}>{t('Resume')}</Button></Card>; })}</div></>;
}

export function Reader() {
  const s = useStore(), { doc, sents, skipped } = useDoc();
  if (!doc) return <><h1>{t('Reader')}</h1><Link to="/" className="underline">{t('Open a document')}</Link></>;
  const page = sents[doc.index]?.page ?? 1, pages = [...new Set(sents.map(x => x.page))];
  const to = (p: (x: typeof sents[number]) => boolean) => s.go(sents.findIndex(p));
  const panel = () => (
      <Tabs.Root dir={s.lang === 'ar' ? 'rtl' : 'ltr'} defaultValue="pages" className="w-full">
        <Tabs.List className="mb-3 flex gap-2">{['pages', 'contents', 'skipped'].map(v => <Tabs.Trigger key={v} value={v} className={tab}>{t(v[0].toUpperCase() + v.slice(1))}</Tabs.Trigger>)}</Tabs.List>
        <Tabs.Content value="pages" className="max-h-96 overflow-auto">{pages.map(p => <Button key={p} kind={p === page ? 'primary' : 'ghost'} className="m-1" onClick={() => to(x => x.page === p)}>{p}</Button>)}</Tabs.Content>
        <Tabs.Content value="contents">{sents.map((x, i) => x.head && <Button key={i} className="mb-2 block" onClick={() => s.go(i)}>{x.t}</Button>)}</Tabs.Content>
        <Tabs.Content value="skipped">{!skipped.length && t('Nothing skipped.')}{[...new Set(skipped.map(k => k.why))].map(why => <div key={why}><h2 className="font-black">{t(why)}</h2>{skipped.filter(k => k.why === why).map((k, i) => <div key={i} className="mb-3"><p>{k.line}</p><Button onClick={() => s.patch({ restored: [...doc.restored, k.line] })}>{t('Restore this')}</Button> <Button onClick={() => s.patch({ patterns: [...doc.patterns, '^' + k.line.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/\d+/g, '\\d+') + '$'] })}>{t('Always skip')}</Button></div>)}</div>)}</Tabs.Content>
      </Tabs.Root>
  );
  return <><h1>{doc.title}</h1><Modal title={t('In this document')} full trigger={<Button className="mb-4 w-full sm:w-auto xl:hidden">{t('Pages, contents and skipped')}</Button>}>{panel()}</Modal>
    <div className="flex flex-col-reverse items-start gap-6 xl:flex-row">
      <Card className="w-full max-w-[68ch] bg-paper text-[20px] font-semibold leading-[1.8] sm:p-10"><div dir="auto">{sents.map((x, i) => x.page === page && <span key={i} role="button" tabIndex={0} aria-current={i === doc.index} onClick={() => s.go(i)} onKeyDown={e => e.key === 'Enter' && s.go(i)} className={'cursor-pointer box-decoration-clone ' + (x.head ? 'mb-4 block font-display text-[32px] font-extrabold leading-tight ' : '') + (i === doc.index ? 'bg-lime underline decoration-4 underline-offset-4' : 'hover:underline')}>{x.t}{' '}</span>)}</div></Card>
      <div className="hidden w-72 xl:block">{panel()}</div></div></>;
}

export function Voices() {
  const s = useStore(), [q, setQ] = useState(''), [sort, setSort] = useState('newest');
  const list = s.voices.filter(v => v.name.toLowerCase().includes(q.toLowerCase())).sort((a, b) => sort === 'name' ? a.name.localeCompare(b.name) : b.id - a.id);
  const play = (b: Blob) => { const url = URL.createObjectURL(b), a = new Audio(url); a.onended = () => URL.revokeObjectURL(url); a.play().catch(() => s.set({ toast: 'The sample could not play. Record it again.' })); };
  const edit = (id: number, p: object) => s.set({ voices: s.voices.map(v => v.id === id ? { ...v, ...p } : v) });
  return <><h1>{t('Voices')}</h1>{!s.voices.length ? <Card><h2 className="text-xl font-black">{t('No voices registered')}</h2><Link to="/sampler" className="inline-block border-[3px] border-ink bg-orange px-4 py-2 font-extrabold">{t('Add your first voice')}</Link></Card> : <>
    <div className="mb-6 flex flex-wrap gap-3"><input aria-label={t('Search voices')} placeholder={t('Search voices')} value={q} onChange={e => setQ(e.target.value)} className={field} />
    <Select.Root value={sort} onValueChange={setSort}><Select.Trigger aria-label={t('Sort')} className={field}><Select.Value /> ▾</Select.Trigger><Select.Portal><Select.Content className="border-[3px] border-ink bg-paper"><Select.Viewport>{[['newest', 'Newest'], ['name', 'Name']].map(([v, l]) => <Select.Item key={v} value={v} className="cursor-pointer px-4 py-2 data-[highlighted]:bg-lime"><Select.ItemText>{t(l)}</Select.ItemText></Select.Item>)}</Select.Viewport></Select.Content></Select.Portal></Select.Root></div>
    <div className="flex flex-col gap-x-6 sm:flex-row sm:flex-wrap">{list.map(v => <Card key={v.id} className="sm:w-72"><h2 className="text-xl font-black">{v.name}</h2>{v.id === s.active && <p className="mb-2 bg-green px-2 text-beige">✓ {t('Active')}</p>}
      <div className="flex flex-wrap gap-2"><Button onClick={() => v.blob && play(v.blob)}>{t('Play sample')}</Button><Button kind="secondary" onClick={() => s.use(v.id)}>{t('Set active')}</Button>
        <Modal title={t('Voice details')} trigger={<Button>{t('Details')}</Button>}><label>{t('Name')}<input value={v.name} onChange={e => edit(v.id, { name: e.target.value })} className={field + ' block w-full'} /></label><p>{v.desc || t('No description')}</p><p className="font-mono">{v.seconds?.toFixed(1)} s, {((v.blob?.size ?? 0) / 1024).toFixed(0)} KB</p></Modal>
        <Modal title={t('Delete') + ': ' + v.name} trigger={<Button>{t('Delete')}</Button>}><Button kind="destructive" onClick={() => s.set({ voices: s.voices.filter(x => x.id !== v.id), active: s.active === v.id ? 0 : s.active })}>⚠ {t('Delete voice')}</Button></Modal></div></Card>)}</div></>}</>;
}

export function Sampler() {
  const s = useStore(), [rec, setRec] = useState<MediaRecorder | null>(null), [level, setLevel] = useState(0), [sec, setSec] = useState(0), [error, setError] = useState(''), [done, setDone] = useState(false);
  const [name, setName] = useState(''), [desc, setDesc] = useState(''), [ok, setOk] = useState(false);
  const [res, setRes] = useState<{ blob: Blob; seconds: number; clip: boolean; noisy: boolean; wave: number[] } | null>(null);
  useEffect(() => () => { if (rec?.state === 'recording') rec.stop(); }, [rec]);
  const review = async (blob: Blob) => {
    const ac = new AudioContext();
    try {
      const b = await ac.decodeAudioData(await blob.arrayBuffer()), d = b.getChannelData(0), size = Math.floor(d.length / 60);
      const rms = Array.from({ length: 60 }, (_, i) => Math.sqrt(d.subarray(i * size, (i + 1) * size).reduce((a, x) => a + x * x, 0) / size));
      setRes({ blob, seconds: b.duration, clip: d.filter(x => Math.abs(x) > 0.99).length / d.length > 0.001, noisy: [...rms].sort((a, c) => a - c)[6] > 0.03, wave: rms });
    } catch { setError('✕ Audio could not be decoded. Try a WAV file.'); } finally { ac.close(); }
  };
  const record = async () => {
    setError(''); setDone(false); setRes(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true }), m = new MediaRecorder(stream), ac = new AudioContext(), an = ac.createAnalyser(), buf = new Float32Array(an.fftSize), chunks: Blob[] = [], start = Date.now();
      ac.createMediaStreamSource(stream).connect(an);
      const t = setInterval(() => { an.getFloatTimeDomainData(buf); setLevel(Math.max(...buf)); setSec(Math.floor((Date.now() - start) / 1000)); }, 100);
      m.ondataavailable = e => chunks.push(e.data);
      m.onstop = () => { clearInterval(t); ac.close(); stream.getTracks().forEach(x => x.stop()); setRec(null); setLevel(0); review(new Blob(chunks, { type: m.mimeType })); };
      m.start(); setRec(m);
    } catch { setError('✕ Microphone unavailable. Allow access, or upload a file.'); }
  };
  const pass = !!res && res.seconds >= 10 && !res.clip && !res.noisy;
  const mark = (good: boolean, label: string) => <p>{good ? '✓ ' + t('Pass') : '✕ ' + t('Fail')}: {label}</p>;
  return <><h1>{t('Add a voice')}</h1>
    <Card><h2 className="text-xl font-black">{t('1. Record or upload')}</h2><p>{t('Read aloud for 10 to 15 seconds.')}</p><meter aria-label={t('Input level')} className="h-6 w-full" max={1} value={level} />
      <Button className="mb-2 mt-4 w-full" kind={pass ? 'ghost' : 'primary'} onClick={() => rec ? rec.stop() : record()}>{t(rec ? 'Stop' : 'Record')}</Button> <span className="block text-center font-mono">{sec}s</span>
      <label className="mt-3 block">{t('Upload audio')}<input type="file" accept="audio/*" onChange={e => { const f = e.target.files?.[0]; if (f) { setError(''); setDone(false); review(f); } }} /></label><p role="alert" className="text-error">{t(error)}</p></Card>
    {res && <Card><h2 className="text-xl font-black">{t('2. Review')}</h2><div role="img" aria-label={t('Waveform')} className="flex h-20 items-center gap-px">{res.wave.map((v, i) => <i key={i} className="flex-1 bg-ink" style={{ height: Math.min(100, 4 + v * 300) + '%' }} />)}</div>
      {mark(res.seconds >= 10, t('length') + ' ' + res.seconds.toFixed(1) + ' s')}{mark(!res.clip, t('clipping'))}{mark(!res.noisy, t('background noise (estimate)'))}<p>{t('Sample rate: not checked')}</p>{!pass && <Button onClick={record}>{t('Re-record')}</Button>}</Card>}
    {pass && <Card><h2 className="text-xl font-black">{t('3. Name and register')}</h2><input aria-label={t('Voice name')} placeholder={t('Voice name')} value={name} onChange={e => setName(e.target.value)} className={field + ' block'} /><input aria-label={t('Description')} placeholder={t('Description')} value={desc} onChange={e => setDesc(e.target.value)} className={field + ' my-2 block'} />
      <label className="mb-2 block"><input type="checkbox" checked={ok} onChange={e => setOk(e.target.checked)} />{t('I have permission to use this voice')}</label>
      <Button kind="primary" disabled={!ok || !name.trim()} onClick={() => { s.set({ voices: [...s.voices, { id: Date.now(), name: name.trim(), desc, blob: res!.blob, seconds: res!.seconds }] }); setRes(null); setName(''); setDesc(''); setOk(false); setDone(true); }}>{t('Register voice')}</Button></Card>}
    {done && <p role="status">✓ {t('Voice registered.')} <Link to="/voices" className="underline">{t('View voices')}</Link></p>}</>;
}

export function Settings() {
  const s = useStore(), { doc } = useDoc(), [pat, setPat] = useState('');
  let re: RegExp | null = null, bad = false; try { if (pat) re = new RegExp(pat, 'i'); } catch { bad = true; }
  const hits = re ? (doc?.raw.split(/\n+/).filter(l => re!.test(l)) ?? []) : [];
  const labels = { pageNumbers: 'Page numbers', publisher: 'Publisher text', citations: 'Reference numbers', bibliography: 'Bibliography' };
  return <><h1>{t('Settings')}</h1>
    <Card><h2 className="mb-2 text-xl font-black">{t('Language')}</h2><div className="flex flex-wrap gap-3">{([['en', 'English'], ['fr', 'Français'], ['ar', 'العربية']] as const).map(([id, n]) => <Button key={id} lang={id} aria-pressed={s.lang === id} kind={s.lang === id ? 'secondary' : 'ghost'} onClick={() => s.set({ lang: id })}>{s.lang === id && '✓ '}{n}</Button>)}</div></Card>
    <Card><h2 className="text-xl font-black">{t('Engine')}</h2><div className="flex gap-3">{(['lite', 'quality'] as const).map(e => <Button key={e} kind={s.engine === e ? 'secondary' : 'ghost'} aria-pressed={s.engine === e} onClick={() => s.set({ engine: e, ...(e === 'lite' && { active: 0 }) })}>{s.engine === e && '✓ '}{t(e === 'lite' ? 'Lite' : 'Quality')}</Button>)}</div>
      <label className="mt-3 block">{t('Threads')} {' '}<input type="number" min={1} max={8} value={s.threads} onChange={e => s.set({ threads: Math.max(1, Math.min(8, +e.target.value || 1)) })} className={field} /></label></Card>
    <Card><h2 className="text-xl font-black">{t('Skip while reading')}</h2><div>{(Object.keys(labels) as (keyof typeof labels)[]).map(k => <Toggle.Root key={k} pressed={s.skip[k]} onPressedChange={v => s.set({ skip: { ...s.skip, [k]: v } })} className="flex min-h-14 w-full items-center justify-between border-b-[3px] border-ink text-start font-extrabold">{t(labels[k])}<span className={'w-16 border-[3px] border-ink text-center ' + (s.skip[k] ? 'bg-lime' : 'bg-disabled')}>{t(s.skip[k] ? 'On' : 'Off')}</span></Toggle.Root>)}</div></Card>
    <Card><details><summary className="min-h-11 cursor-pointer text-xl font-black">{t('Advanced: skip patterns')}</summary>{doc?.patterns.map(p => <p key={p} className="font-mono text-sm">{p} <Button onClick={() => s.patch({ patterns: doc.patterns.filter(x => x !== p) })}>{t('Remove')}</Button></p>)}
      <input aria-label={t('New pattern')} placeholder={t('Pattern to test')} value={pat} onChange={e => setPat(e.target.value)} className={field} /> <Button disabled={!re || !doc} onClick={() => { s.patch({ patterns: [...doc!.patterns, pat] }); setPat(''); }}>{t('Add pattern')}</Button>
      <p role="status">{bad ? t('✕ Invalid pattern. Check brackets.') : pat ? t('matching lines') + ': ' + hits.length : ''}</p>{hits.slice(0, 5).map((h, i) => <p key={i}>{h}</p>)}</details></Card>
    <Card><h2 className="text-xl font-black">{t('Privacy')}</h2><p>{t('Documents and voices stay in this browser. No models are cached yet.')}</p><div className="flex flex-wrap gap-3">
      {([['Delete registered voices', () => s.set({ voices: [], active: 0 })], ['Clear all data', s.reset]] as [string, () => void][]).map(([l, f]) => <Modal key={l} title={t(l)} trigger={<Button>{t(l)}</Button>}><Button kind="destructive" onClick={f}>⚠ {t(l)}</Button></Modal>)}</div></Card></>;
}
