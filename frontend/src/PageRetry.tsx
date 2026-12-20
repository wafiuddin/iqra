import { useEffect, useRef, useState, type ReactNode } from 'react';
import { RotateCcw } from 'lucide-react';
import Modal from './Modal';
import { carryReviews } from './ReviewQueue';
import { pageEdition, turnsRightToLeft } from './ReaderPreview';
import type { Block, Book } from './types';
import { api } from './api';
import './retry.css';

type Proposal = {
  token: string; pages: number[]; images: Record<string, string>;
  reconstructed: boolean; uncertain_pages: number[];
  replacement: Block[]; warnings: Book['warnings'];
};
type Props = {
  book: Book; page: number; disabled: boolean; dirty: boolean;
  languagePicker: (code: string, select: (code: string) => void) => ReactNode;
  beforeApply: () => void; onApplied: (book: Book) => void;
};

function Excerpt({ rows, image }: { rows: Block[]; image: (name: string) => string }) {
  return <div className="retry-excerpt" tabIndex={0}>{rows.map(row => <div key={row.id}>
    {row.src && <img src={image(row.src)} alt={row.alt || 'PDF page ' + row.source_page}/>}
    {row.text && <p dir="auto">{row.type === 'heading' ? <strong>{row.text}</strong> : row.text} {row.page_label}</p>}
  </div>)}</div>;
}

export default function PageRetry({book, page, disabled, dirty, languagePicker, beforeApply, onApplied}: Props) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState('');
  const [message, setMessage] = useState('');
  const [split, setSplit] = useState(50);
  const [mode, setMode] = useState('reflow');
  const [language, setLanguage] = useState(book.settings.ocr_language);
  const [preview, setPreview] = useState<Proposal | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const outstanding = useRef<string | null>(null);
  const path = '/books/' + book.id + '/page-retry';
  const original = (name: string) => '/api/books/' + book.id + '/assets/' + encodeURIComponent(name);
  const [landscape, setLandscape] = useState(false);
  const eligible = pageEdition(book) && !(book.cover?.source === 'pdf' && book.settings.cover_page === page)
    && book.chapters?.some(c => c.blocks.some(b => b.src === 'page-' + page + '.jpg'));
  useEffect(() => {
    setLandscape(false);
    if (!eligible) return;
    const sheet = new Image();
    sheet.onload = () => setLandscape(sheet.naturalWidth > sheet.naturalHeight);
    sheet.src = '/api/books/' + book.id + '/assets/source-' + page + '.jpg';
    return () => { sheet.onload = null; };
  }, [book.id, eligible, page]);
  const current = book.chapters?.flatMap(c => c.blocks).filter(b => preview?.pages.includes(b.source_page)) ?? [];
  const uncertain = preview?.uncertain_pages ?? [];
  const outside = uncertain.filter(n => !preview?.pages.includes(n));

  const linkCount = (rows: Block[]) => rows.reduce((n, b) =>
    n + Number(!!b.target_page) + (b.runs?.filter(run => run.note_id).length ?? 0), 0);
  async function tryPage() {
    setBusy('Preparing a preview…'); setMessage('');
    try {
      setPreview(null); setConfirmed(false);
      const result = await api<Proposal>(path, { method:'POST', body:JSON.stringify({
        page, mode, ocr_language:language, updated_at:book.updated_at,
        split_percent: mode === 'split' ? split : undefined,
      })});
      outstanding.current = result.token;
      setPreview(result);
    } catch (e) { setMessage((e as Error).message); }
    finally { setBusy(''); }
  }
  async function apply() {
    if (!preview || busy || (uncertain.length && !confirmed)) return;
    setBusy('Checking your downloads…'); setMessage('');
    beforeApply();
    try {
      const confirmation = uncertain.length ? '?confirm_boundaries=true' : '';
      const next = await api<Book>(path + '/' + preview.token + confirmation, {method:'POST'});
      carryReviews(book, next, preview.pages);
      setOpen(false); onApplied(next);
    } catch (e) { setMessage((e as Error).message); }
    finally { setBusy(''); setPreview(null); }
  }
  async function cancel() {
    if (busy) return;
    if (outstanding.current) {
      setBusy('Closing preview…');
      await api(path + '/' + outstanding.current, {method:'DELETE'}).catch(() => {});
      outstanding.current = null;
    }
    setBusy(''); setOpen(false); setMessage(''); setMode('reflow'); setSplit(50); setPreview(null);
  }
  return <div className="retry-control">
    {landscape && <button className="text-button" disabled={dirty || disabled}
      onClick={() => {setMode('split'); setOpen(true);}}>Split spread</button>}
    {dirty && <span>Save edits first</span>}
    <button className="text-button" disabled={dirty || disabled} onClick={() => setOpen(true)}>
      <RotateCcw size={14}/>Retry page
    </button>
    {open && <Modal title={'Retry page ' + page} kicker="COMPARE WITH YOUR PDF" onClose={cancel}>
      <div className="retry-panel">
        <p>Preview a replacement before changing your saved book.</p>
        <div className="retry-method">
          <label className="field"><span>Page format</span>
            <select disabled={!!busy} value={mode} onChange={e => { setMode(e.target.value); setPreview(null); }}>
              <option value="reflow">Reflow PDF text</option>
              <option value="ocr">Recognize text with OCR</option>
              <option value="facsimile">Keep the original page image</option>
              {landscape && <option value="split">Split spread into two pages</option>}
            </select>
          </label>
          {mode === 'ocr' && <fieldset disabled={!!busy}>{languagePicker(language, code => { setLanguage(code); setPreview(null); })}</fieldset>}
          <button className="button secondary small" disabled={!!busy} onClick={tryPage}>Preview change</button>
        </div>
        {mode === 'split' && <div className="spread-adjust">
          <p>Read the {turnsRightToLeft(book) ? 'right' : 'left'} half first. Move the line into the gutter or keep the whole drawing.</p>
          <div className="spread-guide">
            <img alt="Original spread" src={original('page-' + page + '.jpg')}/>
            <span style={{ left: split + '%' }}/>
          </div>
          <label>Split position · {split}% from the left
            <input type="range" min={1} max={99} step={1} dir="ltr" disabled={!!busy} value={split}
              aria-label="Split position" aria-valuetext={split + '% from the left'}
              onChange={e => { setSplit(Number(e.target.value)); setPreview(null); }}/>
          </label>
          <button type="button" className="text-button" disabled={!!busy || split === 50}
            onClick={() => { setSplit(50); setPreview(null); }}>Center line</button>
        </div>}
        {message && <p role="alert">{message}</p>}
        {busy && <p role="status">{busy}</p>}
        {preview && <>
          {preview.reconstructed && <p>Iqra checked nearby PDF pages to find where paragraphs in this older edition end.</p>}
          {preview.pages.length > 1 && <p className="retry-warning">A paragraph or note may join PDF pages {preview.pages.join(', ')}. Review them together.</p>}
          {linkCount(current) > linkCount(preview.replacement) &&
            <p className="retry-warning">This change removes one or more contents or footnote links.</p>}
          <div className="retry-panes">
            <section><h3>Original PDF</h3><div className="retry-excerpt" tabIndex={0}>{preview.pages.map(n =>
              <img key={n} src={original('source-' + n + '.jpg')} alt={'Original page ' + n}/>)}</div></section>
            <section><h3>Saved edition</h3><Excerpt rows={current} image={original}/></section>
            <section><h3>New version</h3><Excerpt rows={preview.replacement} image={name => preview.images[name]}/></section>
          </div>
          {!!uncertain.length && <>
            <p className="retry-warning">The saved text differs from a fresh reading on PDF pages {uncertain.join(', ')}. Check the first and last sentences before replacing text.</p>
            {outside.map(n => <div key={n} className="retry-panes">
              <section><h3>PDF page {n}</h3><div className="retry-excerpt" tabIndex={0}>
                <img src={original('source-' + n + '.jpg')} alt={'Original page ' + n}/>
              </div></section>
              <section><h3>Page {n} stays unchanged</h3>
                <Excerpt rows={book.chapters?.flatMap(c => c.blocks).filter(b => b.source_page === n) ?? []} image={original}/>
              </section>
            </div>)}
            <label><input type="checkbox" checked={confirmed} disabled={!!busy}
              onChange={event => setConfirmed(event.target.checked)}/> I checked that this change keeps each paragraph and note together.</label>
          </>}
          {preview.warnings.filter(w => w.severity === 'warning').map(w => <p key={w.code}>{w.message}</p>)}
          <p>This replaces edits on {preview.pages.length === 1 ? 'this page' : 'these pages'} and {book.previous_edition ? 'the older undo point' : 'saves one undo point'}.</p>
        </>}
        <div className="retry-actions">
          <button className="button secondary small" disabled={!!busy} onClick={cancel}>Cancel</button>
          {preview && <button className="button primary small" disabled={!!busy || (!!uncertain.length && !confirmed)} onClick={apply}>
            {preview.pages.length === 1 ? 'Replace page' : 'Replace ' + preview.pages.length + ' pages'}
          </button>}
        </div>
      </div>
    </Modal>}
  </div>;
}
