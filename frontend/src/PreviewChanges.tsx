import { useEffect, useId, useRef, useState } from 'react';
import { ChevronDown, ChevronUp, Columns2 } from 'lucide-react';
import { api } from './api';
import { carryReviews } from './ReviewQueue';
import type { Block, Book } from './types';
import Modal from './Modal';
import './previewChanges.css';

type Group = {
  pages: number[]; chapter: number; saved: Block[]; replacement: Block[];
  images: Record<string, string>; warnings: Book['warnings']; uncertain_pages: number[];
  changes?: { saved: number[]; replacement: number[] };
  keepable?: number[];
};
type Proposal = {
  token: string; updated_at: string; groups: Group[]; unchanged: number[];
  skipped: { pages: number[]; reason: string }[];
};
type Props = {
  book: Book; page: number; disabled: boolean; hint: string;
  onApplied: (book: Book, pages: number[]) => void;
};

function Side({ title, rows, url, changes, focus, retained = [], keepable, onKeep }: {
  title?: string; rows: Block[]; url: (name: string) => string; changes?: number[]; focus?: boolean;
  retained?: number[]; keepable?: number[]; onKeep?: (index: number, keep: boolean) => void;
}) {
  const review = changes && new Set(changes);
  const excerpt = useRef<HTMLDivElement>(null);
  const id = useId();
  const [cursor, setCursor] = useState(-1);
  const current = changes?.[cursor];

  function jump(direction: 1 | -1) {
    if (!changes?.length || !excerpt.current) return;
    const next = (cursor < 0 ? direction === 1 ? 0 : changes.length - 1 :
      (cursor + direction + changes.length) % changes.length);
    const pane = excerpt.current;
    const target = pane.querySelector<HTMLElement>(`[data-index="${changes[next]}"]`);
    if (!target) return;
    // Scroll only this side. A split or join has no reliable counterpart.
    pane.scrollTop += target.getBoundingClientRect().top - pane.getBoundingClientRect().top - 12;
    pane.parentElement?.scrollIntoView({block:'nearest'});
    setCursor(next);
  }

  return <>
    {title && <div className="change-heading">
      <h3>{title}</h3>
      {changes && <div className="change-nav">
        <small aria-live="polite" aria-atomic="true">
          {current === undefined ? `${changes.length} ${changes.length === 1 ? 'change' : 'changes'}` :
            <>{cursor + 1} of {changes.length}<span className="visually-hidden">
              {' · '}{title} · {rows[current].type.replace('-', ' ')} {current + 1} · PDF page {rows[current].source_page}
            </span></>}
        </small>
        {changes.length > 1 && <button className="icon-button" type="button" onClick={()=>jump(-1)}
          aria-controls={id} aria-label={'Previous difference in ' + title} title="Previous difference"><ChevronUp size={18} aria-hidden/></button>}
        {!!changes.length && <button className="icon-button" type="button" onClick={()=>jump(1)}
          aria-controls={id} aria-label={'Next difference in ' + title} title="Next difference"><ChevronDown size={18} aria-hidden/></button>}
      </div>}
    </div>}
    <div id={id} ref={excerpt} className="retry-excerpt" tabIndex={0} role={title ? 'region' : undefined} aria-label={title}>
    {focus && review?.size === 0 && <p>No passages on this side.</p>}
    {rows.map((row, index) => focus && review && !review.has(index) ? null :
      <div key={index} data-index={index} aria-current={index === current || undefined}
        className={review?.has(index) ? 'change-mark' : undefined}>
      {review?.has(index) && <small>
        {retained.includes(index) ? (onKeep ? 'Keeping' : 'Skipping') : 'Review'} · {row.type.replace('-', ' ')} {index + 1}
      </small>}
      {row.src && <img src={url(row.src)} alt={row.alt || 'Page ' + row.source_page}/>}
      {row.src && review?.has(index) &&
        <p className="change-description">Image description · <bdi>{row.alt || 'None'}</bdi></p>}
      <p dir="auto">
        {row.runs?.length && row.runs.map(run=>run.text).join('') === row.text ? row.runs.map((r, i) => <span key={i}
          style={{ fontStyle:r.italic ? 'italic' : undefined, fontWeight:r.bold ? 'bold' : undefined }}>
          {r.superscript ? <sup>{r.text}</sup> : r.text}
          {r.note_id && <small> (note {r.text})</small>}
        </span>) : row.type === 'heading' ? <strong>{row.text}</strong> : row.text}
        {row.page_label && ' ' + row.page_label}
        {row.target_page && <small> → PDF p. {row.target_page}</small>}
      </p>
      {onKeep && keepable?.includes(index) && <label>
        <input type="checkbox" checked={retained.includes(index)}
          onChange={e => onKeep(index, e.target.checked)}/>Keep saved paragraph {index + 1}
      </label>}
    </div>)}
    </div>
  </>;
}

export default function PreviewChanges({book, page, disabled, hint, onApplied}: Props) {
  const [open, setOpen] = useState(false);
  const [first, setFirst] = useState('');
  const [last, setLast] = useState('');
  const [result, setResult] = useState<Proposal>();
  const [chosen, setChosen] = useState<number[]>([]);
  const [focus, setFocus] = useState(false);
  const [kept, setKept] = useState<Record<number, number[]>>({});
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState<'reading' | 'saving'>();
  const [error, setError] = useState('');
  const ticket = useRef(0);
  const current = useRef('');
  const path = '/books/' + book.id + '/preview-changes';
  const start = book.settings.start_page || 1;
  const end = book.settings.end_page || book.stats.total_pages || (start + book.stats.pages - 1);
  const valid = Number.isInteger(+first) && Number.isInteger(+last)
    && +first >= start && +first <= +last && +last <= end && +last - +first < 8;
  const asset = (name: string) => '/api/books/' + book.id + '/assets/' + encodeURIComponent(name);
  const selected = result?.groups.filter(group => chosen.includes(group.pages[0])) || [];
  const uncertain = selected.some(group => group.uncertain_pages.length);
  const keep = selected.flatMap(({pages:[page]}) => kept[page]?.length ? [{page,indices:kept[page]}] : []);
  const redundant = selected.some(group => group.keepable?.length &&
    kept[group.pages[0]]?.length === group.keepable.length);
  const canApply = result?.token && result.updated_at === book.updated_at && !busy
    && !disabled && !hint && selected.length && !redundant && (!uncertain || confirmed);

  useEffect(() => {
    const discard = () => {
      ticket.current++;
      const token = current.current;
      current.current = '';
      if (token) void api(path + '/' + token, { method:'DELETE', keepalive:true }).catch(() => {});
    };
    const hide = () => { discard(); setOpen(false); };
    window.addEventListener('pagehide', hide);
    return () => { window.removeEventListener('pagehide', hide); discard(); };
  }, [path]);

  function close() {
    if (busy === 'saving') return;
    ticket.current++;
    const token = current.current;
    current.current = '';
    if (token) void api(path + '/' + token, { method:'DELETE' }).catch(() => {});
    setOpen(false); setResult(undefined); setBusy(undefined);
  }

  async function preview() {
    if (!valid || busy || disabled || hint) return;
    const request = ++ticket.current;
    setBusy('reading'); setError(''); setChosen([]); setKept({}); setConfirmed(false); setFocus(false);
    try {
      const response = await api<Proposal>(path, { method:'POST', body:JSON.stringify({
        updated_at:book.updated_at, start_page:+first, end_page:+last,
      })});
      if (ticket.current !== request) {
        if (response.token) await api(path + '/' + response.token, { method:'DELETE' });
        return;
      }
      current.current = response.token;
      setResult(response);
    } catch (err) {
      if (ticket.current === request) setError((err as Error).message);
    } finally {
      if (ticket.current === request) setBusy(undefined);
    }
  }

  async function apply() {
    if (!canApply || !result) return;
    setBusy('saving'); setError('');
    const pages = selected.flatMap(g => g.pages);
    // The request owns this single-use token now. A simultaneous pagehide
    // must not try to cancel the same staged edition.
    current.current = '';
    try {
      const next = await api<Book>(path + '/' + result.token, { method:'POST',
        body:JSON.stringify({ selected:chosen, confirm_boundaries:uncertain && confirmed,
          ...(keep.length ? {keep} : {}) }) });
      carryReviews(book, next, pages);
      setOpen(false); onApplied(next, pages);
    } catch (err) {
      setResult({ ...result, token:'' });
      setError((err as Error).message + ' Close this preview and check the saved edition before trying again.');
    }
    finally { setBusy(undefined); }
  }

  return <div className="preview-launch">
    <button className="button secondary small" type="button" disabled={disabled || !!hint}
      onClick={() => {
        const chapter = book.chapters?.find(c => c.blocks.some(b => b.source_page === page));
        const through = chapter?.blocks.at(-1);
        setFirst(String(page));
        setLast(String(Math.min(page + 7, end, Math.max(page, through?.source_end_page || through?.source_page || page))));
        setResult(undefined); setError(''); setOpen(true);
      }}><Columns2 size={16}/>Preview changes</button>
    <span>{hint || 'Compare up to eight pages before replacing any text.'}</span>
    {open && <Modal title="Preview changes" kicker="YOUR SAVED EDITION" onClose={close}>
      <div className="retry-panel change-panel">
        {!result && <>
          <p>Check up to eight PDF pages using your saved settings. Iqra keeps joined paragraphs and notes together.</p>
          <div className="change-range">
            <label className="field"><span>From page</span><input type="number" min={start} max={end}
              disabled={!!busy} value={first} onChange={e => setFirst(e.target.value)}/></label>
            <label className="field"><span>Through page</span><input type="number" min={+first || start} max={end}
              disabled={!!busy} value={last} onChange={e => setLast(e.target.value)}/></label>
          </div>
          {!valid && <p role="alert">Choose one to eight pages within PDF pages {start}–{end}.</p>}
        </>}
        {result && <>
          <p role="status">{result.groups.length ? 'Only the changes you choose will replace saved work.' :
            result.skipped.length ? 'No replacements available in this range.' : 'The pages match your saved edition.'}</p>
          {!!result.unchanged.length && <p>Unchanged pages · {result.unchanged.join(', ')}</p>}
          {result.groups.some(g => g.changes) && <label>
            <input type="checkbox" checked={focus} onChange={e=>setFocus(e.target.checked)}/>
            Show only passages to review
          </label>}
          {result.skipped.map((item,i) => <p key={i}>Skipped · {item.pages.join(', ')} — {item.reason}</p>)}
          {result.groups.map(group => {
            const key = group.pages[0];
            const retaining = chosen.includes(key) && !!group.keepable?.length;
            const retained = kept[key] || [];
            const outside = group.uncertain_pages.filter(p => !group.pages.includes(p));
            return <section key={key} className="change-group">
              <h3>PDF {group.pages.length > 1 ? 'pages' : 'page'} {group.pages.join(', ')} · <bdi>{book.chapters?.[group.chapter]?.title}</bdi></h3>
              {!!group.keepable?.length && <p>{retaining
                ? 'Tick a saved paragraph to keep it. The other changes will apply.'
                : 'Select this page below to keep individual paragraphs.'}</p>}
              <div className="retry-panes">
                <section><h3>Original PDF</h3><div className="retry-excerpt" tabIndex={0}>
                  {group.pages.map(p => <a key={p} href={'/api/books/' + book.id + '/source#page=' + p} target="_blank" rel="noreferrer">
                    <img src={asset('source-' + p + '.jpg')} alt={'Original page ' + p}/></a>)}
                </div></section>
                <section><Side title="Saved edition" key={String(focus)} rows={group.saved}
                  changes={group.changes?.saved} focus={focus} url={asset}
                  keepable={busy ? undefined : group.keepable} retained={retained}
                  onKeep={retaining ? (i, checked) => {
                    setKept({...kept,[key]:checked ? [...retained,i] : retained.filter(n=>n!==i)});
                    setConfirmed(false);
                  } : undefined}/></section>
                <section><Side title="New version" key={String(focus)} rows={group.replacement}
                  changes={group.changes?.replacement} focus={focus} retained={retained} url={name => group.images[name]}/></section>
              </div>
              {group.warnings.filter(w=>w.severity === 'warning').map((w,i)=><p key={i}>{w.message}</p>)}
              {!!group.uncertain_pages.length && <p className="retry-warning">
                Check paragraph and note boundaries on PDF pages {group.uncertain_pages.join(', ')}.</p>}
              {outside.map(p => <details key={p}><summary>Page {p} stays unchanged</summary>
                <Side rows={book.chapters?.flatMap(c=>c.blocks).filter(b=>b.source_page===p) || []} url={asset}/>
              </details>)}
              <label><input type="checkbox" disabled={!!busy} checked={chosen.includes(key)}
                onChange={event => {
                  setChosen(event.target.checked ? [...chosen,key] : chosen.filter(n => n !== key));
                  setKept({...kept,[key]:[]});
                  setConfirmed(false);
                }}/> Replace saved content on {group.pages.length > 1 ? 'pages' : 'page'} {group.pages.join(', ')}</label>
            </section>;
          })}
          {redundant && <p role="alert">Uncheck a page if you want to keep all of its paragraphs.</p>}
          {uncertain && <label><input type="checkbox" checked={confirmed} disabled={!!busy}
            onChange={event=>setConfirmed(event.target.checked)}/> I checked the paragraph and note boundaries.</label>}
          {!!chosen.length && <p>{book.previous_edition ? 'This replaces the older undo point.' : 'You can undo this update once.'}</p>}
        </>}
        {busy && <p role="status">{busy === 'saving' ? 'Checking new downloads…' : 'Comparing a temporary copy…'}</p>}
        {error && <p role="alert">{error}</p>}
        <div className="retry-actions">
          <button type="button" className="button secondary small" disabled={busy === 'saving'} onClick={close}>Cancel</button>
          {result ? !!result.groups.length && <button type="button" className="button primary small" disabled={!canApply}
            onClick={apply}>Apply selected changes</button> :
            <button type="button" className="button primary small" disabled={!!busy || !valid} onClick={preview}>Compare pages</button>}
        </div>
      </div>
    </Modal>}
  </div>;
}
