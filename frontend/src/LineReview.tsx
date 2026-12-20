import { useRef, useState } from 'react';
import { ScanText, Search } from 'lucide-react';
import { FindDialog } from './FindInBook';
import type { BookMatch } from './bookSearch';
import { api } from './api';
import { editInline } from './inlineEdits';
import Modal from './Modal';
import ReadingPair from './ReadingPair';
import type { Book } from './types';
import './lineReview.css';

interface Line {
  number: number; block: string; image: string; text: string;
  retry: string | null; reason: string;
}
type Report = { lines: Line[]; skipped: number };
type Props = {
  book: Book; page: number; disabled: boolean; dirty: boolean;
  updateDraft: (fn: (draft: Book) => Book) => void;
  onPick: (match: BookMatch) => void;
};

function applyLines(book: Book, lines: Line[], edits: Record<number, string>) {
  const chapters = book.chapters?.map(chapter => ({ ...chapter, blocks: chapter.blocks.map(block => {
    // Work backwards so adjacent edits keep their original offsets, even when
    // a corrected line now contains the same words as a second line.
    const patches = lines.filter(line => line.block === block.id && edits[line.number] !== undefined)
      .map(line => ({ line, offset: block.text.indexOf(line.text) }))
      .sort((a, b) => b.offset - a.offset);
    let current = block;
    for (const { offset, line } of patches) {
      if (offset < 0 || !current.text.startsWith(line.text, offset)) continue;
      const replacement = edits[line.number].trim();
      const text = current.text.slice(0, offset) + replacement + current.text.slice(offset + line.text.length);
      current = editInline(current, text, block, offset + replacement.length);
    }
    return current;
  }) }));
  return { ...book, chapters };
}

export default function LineReview({ book, page, disabled, dirty, updateDraft, onPick }: Props) {
  const [search, setSearch] = useState<string>();
  const field = useRef<HTMLTextAreaElement>(null);
  const comparison = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState('');
  const [index, setIndex] = useState(0);
  const [edits, setEdits] = useState<Record<number, string>>({});
  const [pending, setPending] = useState(false);

  if (book.settings.ocr === 'off'
      || !book.warnings.some(w => w.code === 'ocr_review' && w.pages.includes(page))
      || !book.chapters?.some(c => c.blocks.some(b => b.source_page <= page
        && (b.source_end_page ?? b.source_page) >= page
        && ['paragraph', 'quote', 'list-item', 'footnote'].includes(b.type)
        && !b.runs?.some(r => r.note_id)))) return null;

  async function compare() {
    setPending(true); setError(''); setReport(null); setIndex(0); setEdits({}); setOpen(true);
    try {
      const data = await api<Report>('/books/' + book.id + '/line-review', {
        method: 'POST', body: JSON.stringify({ page, updated_at: book.updated_at }),
      });
      setReport(data);
    } catch (err) { setError((err as Error).message); }
    finally { setPending(false); }
  }

  const lines = report?.lines ?? [];
  const line = lines[index];
  const editsCount = Object.keys(edits).length;
  const invalid = Object.values(edits).some(value => !value.trim());
  function findOtherUses() {
    if (!field.current || editsCount) return;
    const { value, selectionStart, selectionEnd } = field.current;
    const word = value.slice(selectionStart, selectionEnd).trim()
      || comparison.current?.querySelector('.line-pair > div:first-child mark')?.textContent
      || line.text.split(/\s+/u)[0];
    const cleaned = word.replace(/^[\p{P}]+|[\p{P}]+$/gu, '');
    setSearch(Array.from(cleaned || word).slice(0, 100).join(''));
  }
  function edit(text: string) {
    const next = { ...edits };
    if (text.trim() === line.text) delete next[line.number];
    else next[line.number] = text;
    setEdits(next);
  }

  return <div className="line-control">
    <button type="button" className="text-button" disabled={dirty || disabled || pending}
      onClick={() => void compare()}><ScanText size={15}/>Check OCR lines</button>
    {open && search !== undefined && <FindDialog chapters={book.chapters || []} initialQuery={search}
      onClose={() => setSearch(undefined)}
      onPick={match => { setSearch(undefined); setOpen(false); onPick(match); }}/>}
    {open && search === undefined && <Modal title={'Check OCR on page ' + page} kicker="COMPARE WITH YOUR PDF"
      onClose={() => { if (!editsCount || confirm('Discard these line corrections?')) setOpen(false); }}>
      <div className="line-review" ref={comparison}>
        {pending && <p role="status">Reading the scan again on this device…</p>}
        {error && <p role="alert">{error}</p>}
        {report && !line && <p>No lines matched the saved text unambiguously. Use Edit chapters to make a correction.</p>}
        {line && <>
          <label className="field"><span>Scan line · flagged lines first</span>
            <select value={index} onChange={e => setIndex(Number(e.target.value))}>
              {lines.map((item, i) => <option key={item.number} value={i}>
                Line {item.number} · {edits[item.number] !== undefined ? 'Edited' : item.reason || 'Review'}
              </option>)}
            </select>
          </label>
          <div key={line.number} className="line-clip" tabIndex={0}
            dir={/[\u0600-\u06ff]/u.test(line.text) ? 'rtl' : 'ltr'}>
            <img src={line.image} alt={'Scan of line ' + line.number}/>
          </div>
          <ReadingPair saved={line.text} retry={line.retry}/>
          <label className="field"><span>Correction</span>
            <textarea key={line.number} ref={field} aria-label="Correction" dir="auto" rows={2} value={edits[line.number] ?? line.text}
              onChange={e => edit(e.target.value)}/>
          </label>
          <div className="line-actions">
            {line.retry && line.retry !== line.text && <button className="text-button"
              onClick={() => edit(line.retry!)}>Use new reading</button>}
            <button className="text-button" onClick={() => edit(line.text)}>Keep saved text</button>
            {!editsCount && <button className="text-button" type="button" onClick={findOtherUses}>
              <Search size={15} aria-hidden/>Find other uses</button>}
            <button className="text-button" disabled={index === lines.length - 1}
              onClick={() => setIndex(index + 1)}>Next line</button>
          </div>
          <p>Check the scan before accepting a change. You can review your draft before saving.
            {!!report?.skipped && ' Some lines could not be matched safely or exceeded the review limit.'}</p>
          {invalid && <p role="alert">A correction cannot be empty.</p>}
          <button className="button primary" disabled={!editsCount || invalid || disabled || dirty}
            onClick={() => { updateDraft(draft => applyLines(draft, lines, edits)); setOpen(false); }}>
            Apply {editsCount} {editsCount === 1 ? 'correction' : 'corrections'} to draft
          </button>
        </>}
      </div>
    </Modal>}
  </div>;
}
