import { useMemo, useState } from 'react';
import { Check, ChevronDown, ScanText, Undo2 } from 'lucide-react';
import type { Book } from './types';
import './review.css';

type Note = Book['warnings'][number];
const reminders = new Set(['ocr_review', 'rtl_review', 'scan_illustrations']);
export const needsReview = (note: Note) => note.severity === 'warning' && !reminders.has(note.code);

function priority(note: Note) {
  if (['ocr_failed', 'ocr_unavailable', 'ocr_disabled', 'complex_reflow', 'contents_review'].includes(note.code)) return 0;
  if (needsReview(note)) return 1;
  return note.severity === 'warning' ? 2 : 3;
}

function groupNotes(book: Book) {
  const pages = new Map<number, Note[]>();
  const general: Note[] = [];
  const first = book.settings.start_page || 1;
  const last = book.settings.end_page || book.stats.total_pages || first + book.stats.pages - 1;
  for (const note of book.warnings) {
    if (!note.pages?.length) general.push(note);
    for (const page of new Set(note.pages || [])) {
      if (page < first || page > last) continue;
      const notes = pages.get(page) || [];
      notes.push(note);
      pages.set(page, notes);
    }
  }
  const groups = [...pages].map(([page, notes]) => {
    notes.sort((a, b) => priority(a) - priority(b));
    return { page, notes, rank: priority(notes[0]) };
  }).sort((a, b) => a.rank - b.rank || a.page - b.page);
  return { groups, general };
}

function loadProgress(key: string): number[] {
  try {
    const saved = JSON.parse(localStorage.getItem(key) || '[]');
    return Array.isArray(saved) ? [...new Set<number>(saved.filter(Number.isInteger))] : [];
  } catch { return []; }
}

function reviewKey(book: Book) {
  return 'iqra-review-' + book.id + '-' + (book.extraction_revision || 'legacy');
}

// Only a confirmed page retry calls this. A rebuild starts with an empty
// revision and undo can still read the untouched previous revision.
export function carryReviews(before: Book, after: Book, replaced: number[]) {
  if (before.id !== after.id || reviewKey(before) === reviewKey(after)
    || after.previous_edition?.extraction_revision !== (before.extraction_revision || 'legacy')) return;
  const reviewed = loadProgress(reviewKey(before)).filter(page => !replaced.includes(page));
  if (!reviewed.length) return;
  const wanted = new Set(reviewed);
  function evidence(book: Book) {
    const rows = new Map<number, unknown[]>();
    for (const { page, notes } of groupNotes(book).groups) {
      if (!wanted.has(page)) continue;
      rows.set(page, notes.map(n => [n.code, n.severity, n.message]));
    }
    for (const chapter of book.chapters || []) {
      for (const block of chapter.blocks) {
        for (let n = block.source_page; n <= (block.source_end_page ?? block.source_page); n++) {
          rows.get(n)?.push([chapter.id, block]);
        }
      }
    }
    return rows;
  }
  const saved = evidence(before), updated = evidence(after);
  const kept = reviewed.filter(page => saved.has(page) && updated.has(page)
    && JSON.stringify(saved.get(page)) === JSON.stringify(updated.get(page)));
  try { localStorage.setItem(reviewKey(after), JSON.stringify(kept)); }
  catch { /* The original review list remains available for undo. */ }
}

export default function ReviewQueue({ book, current, comparing, onCompare }: {
  book: Book; current: number; comparing: boolean; onCompare: (page: number) => void;
}) {
  const key = reviewKey(book);
  const { groups, general } = useMemo(() => groupNotes(book), [book]);
  const [open, setOpen] = useState(false);
  const [done, setDone] = useState(() => loadProgress(key));
  const [temporary, setTemporary] = useState(false);
  const reviewed = new Set(done);
  const issues = groups.filter(g => g.rank < 2);
  const pending = issues.filter(g => !reviewed.has(g.page));
  const active = comparing && groups.find(g => g.page === current);
  const next = pending[0] || groups.find(g => !reviewed.has(g.page)) || groups[0];

  function visit(page: number) {
    setOpen(true);
    onCompare(page);
  }
  function update(pages: number[]) {
    setDone(pages);
    try { localStorage.setItem(key, JSON.stringify(pages)); }
    catch { setTemporary(true); }
  }
  function advance(mark: boolean) {
    if (mark) update([...done, current]);
    const index = groups.findIndex(g => g.page === current);
    const rest = [...groups.slice(index + 1), ...groups.slice(0, index)];
    const target = rest.find(g => g.rank < 2 && !reviewed.has(g.page))
      || (active && active.rank >= 2 && rest.find(g => !reviewed.has(g.page)));
    if (target) visit(target.page);
  }
  const remaining = groups.filter(g => !reviewed.has(g.page)).length;
  const count = pending.length
    ? pending.length + (pending.length === 1 ? ' page to check' : ' pages to check')
    : issues.length ? 'Review complete' : 'Conversion notes';
  const canAdvance = (active && active.rank >= 2 ? remaining : pending.length) > Number(!reviewed.has(current));

  return <section className="review" aria-label="Notes from your conversion">
    <div className="review-row">
      <button className="review-toggle" aria-expanded={open} onClick={() => setOpen(!open)}>
        <ScanText size={18}/><strong>{count}</strong><ChevronDown size={16} className={open ? 'rotated' : ''}/>
      </button>
      {!!pending.length && !open && <button className="text-button" onClick={() => visit(pending[0].page)}>
        {done.length ? 'Resume review' : 'Start review'}
      </button>}
      {open && !!done.length && <button className="text-button" onClick={() => {
        const last = done[done.length - 1];
        update(done.slice(0, -1)); visit(last);
      }}><Undo2 size={15}/>Undo review</button>}
    </div>
    {open && <div className="review-content">
      {general.map(n => <p key={n.code}>{n.message}</p>)}
      {next && <>
        <div className="review-row">
          <select aria-label="Review page" value={active ? current : ''} onChange={e => visit(Number(e.target.value))}>
            <option value="" disabled>Choose a page</option>
            {[issues, groups.filter(g => g.rank >= 2)].map((list, i) => !!list.length &&
              <optgroup key={i} label={i ? 'Recognition and layout notes' : 'Check these pages'}>
                {list.map(g => <option key={g.page} value={g.page}>
                  Page {g.page}{reviewed.has(g.page) ? ' · Reviewed' : ''}{g.rank === 0 ? ' · Priority' : ''}
                </option>)}
              </optgroup>)}
          </select>
          {!active ? <button className="button small secondary" onClick={() => visit(next.page)}>Compare page {next.page}</button> : <>
            {canAdvance && <button className="text-button" onClick={() => advance(false)}>Next issue</button>}
            <button className="button small secondary" onClick={() => reviewed.has(current)
              ? update(done.filter(p => p !== current)) : advance(true)}>
              <Check size={15}/>{reviewed.has(current) ? 'Reopen page' : 'Mark reviewed'}
            </button>
          </>}
        </div>
        <div aria-live="polite">
          {active && active.notes.map(n => <p key={n.code}>{n.message}</p>)}
          <small>{groups.length - remaining} of {groups.length} pages reviewed. {temporary ? 'Progress is temporary in this browser.' : 'Review is optional.'}</small>
        </div>
      </>}
    </div>}
  </section>;
}
