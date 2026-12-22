// Pure TypeScript: reuse unchanged in Expo.
export type Doc = { id: number; title: string; raw: string; index: number; opened: number; patterns: string[]; restored: string[] };
export type Voice = { id: number; name: string; desc: string; seconds?: number; blob?: Blob };
export type Skip = { pageNumbers: boolean; publisher: boolean; citations: boolean; bibliography: boolean };
export const defaults = ['all rights reserved', '^(downloaded|scanned|digitized|uploaded) (from|by)', '^printed in', '^https?://\\S+$'];
export function clean(d: Doc | undefined, skip: Skip) {
  const sents: { t: string; page: number; para: number; head: boolean }[] = [], skipped: { line: string; why: string }[] = [];
  if (!d) return { sents, skipped };
  const sheets = d.raw.split('\f'); let para = 0, bib = false;
  sheets.forEach((sheet, p) => sheet.split(/\n+/).map(l => l.trim()).filter(Boolean).forEach(line => {
    if (/^(references|bibliography)$/i.test(line)) bib = true;
    const match = (x: string) => { try { return new RegExp(x, 'i').test(line); } catch { return false; } };
    const why = skip.bibliography && bib ? 'Bibliography' : skip.pageNumbers && /^(page\s+)?[-– ]*(\d+|[ivxl]{2,})[-– ]*(of\s+\d+)?$/i.test(line) ? 'Page number' : skip.publisher && d.patterns.some(match) ? 'Pattern match' : '';
    if (why && !d.restored.includes(line)) { skipped.push({ line, why }); return; }
    const text = (skip.citations ? line.replace(/\s*\[\d+(,\s*\d+)*\]/g, '') : line).replace(/\b(Dr|Mr|Mrs|Fig|al|e\.g|i\.e|[A-Z])\./g, '$1\u0001').replace(/(\d)\.(\d)/g, '$1\u0001$2');
    const head = line.length < 60 && !/[.!?:]$/.test(line), page = sheets.length > 1 ? p + 1 : Math.floor(para / 8) + 1;
    (text.match(/[^.!?]+[.!?]*/g) ?? []).forEach(t => t.trim() && sents.push({ t: t.replace(/\u0001/g, '.').trim(), page, para, head }));
    para++;
  }));
  return { sents, skipped };
}
export const newDoc = (title: string, raw: string): Doc => ({ id: Date.now(), title, raw, index: 0, opened: Date.now(), patterns: defaults, restored: [] });
