import { useEffect, useRef, useState, type RefObject } from 'react';
import { createPortal } from 'react-dom';
import { Download, ArrowLeft, ArrowUpRight, Bookmark, BookmarkPlus, NotebookPen, Pencil, Quote, Trash2 } from 'lucide-react';
import { api } from './api';
import type { Book, Chapter } from './types';
import Modal from './Modal';
import './notebook.css';

export type Place = { chapterId: string; blockId: string; start: number };
type Entry = {
  id: string; kind: 'bookmark' | 'passage'; chapter_title: string; page: number; end_page: number;
  side?: 'left' | 'right'; quote: string; note: string; target?: Place | null;
};
type Notes = { revision: number; entries: Entry[] };
type Candidate = { place: Place; quote: string };
type Reader = {
  book: Book; chapter: Chapter; dirty: boolean; kepub: boolean; viewport: RefObject<HTMLDivElement | null>;
  location: () => Place; fixed?: boolean;
  visit: (page: number, place?: Place, quote?: string) => void;
};

// Range.toString counts the same UTF-16 units as the editor, even when
// inline emphasis or a reference splits a word over several text nodes.
function passage(viewport: HTMLElement | null, chapter: Chapter): Candidate | string | undefined {
  const selection = window.getSelection();
  if (!viewport || !selection?.rangeCount || selection.isCollapsed) return;
  const range = selection.getRangeAt(0);
  if (!viewport.contains(range.startContainer) && !viewport.contains(range.endContainer)) return;
  const parent = range.startContainer.nodeType === Node.TEXT_NODE
    ? range.startContainer.parentElement : range.startContainer as Element;
  const row = parent?.closest<HTMLElement>('[data-block-id]');
  const block = chapter.blocks.find(item => item.id === row?.dataset.blockId);
  if (!row || !block || !row.contains(range.endContainer)) return 'Select text inside one paragraph.';
  const quote = range.toString().trim();
  if (!quote) return;
  if (quote.length > 1800) return 'Select up to 1,800 characters in one paragraph.';
  const before = range.cloneRange();
  before.selectNodeContents(row);
  before.setEnd(range.startContainer, range.startOffset);
  const start = before.toString().length + range.toString().indexOf(quote);
  if (!block.text.startsWith(quote, start)) return 'Select just the text, without the page number.';
  return { place: { chapterId: chapter.id, blockId: block.id, start }, quote };
}

function locationText(entry: Entry) {
  const where = entry.end_page > entry.page ? 'PDF pp. ' + entry.page + '–' + entry.end_page : 'PDF p. ' + entry.page;
  return entry.side ? where + ' · ' + entry.side + ' half' : where;
}

export default function Notebook(props: Reader) {
  const { viewport, chapter, location, fixed, dirty } = props;
  const [selected, setSelected] = useState(false);
  const [opened, setOpened] = useState<{ bookmark: Place; selection?: Candidate | string }>();
  const pending = useRef<Candidate | string | undefined>(undefined);
  useEffect(() => {
    if (fixed || opened) return;
    function update() {
      const selection = window.getSelection();
      setSelected(!!(selection && !selection.isCollapsed && viewport.current?.contains(selection.anchorNode)));
    }
    update();
    document.addEventListener('selectionchange', update);
    return () => document.removeEventListener('selectionchange', update);
  }, [viewport, fixed, opened]);
  function selection() { return fixed || dirty ? undefined : passage(viewport.current, chapter); }
  const label = selected && !dirty ? 'Save passage' : 'Notebook';
  return <>
    <button className={'reader-settings-button notebook-open' + (selected ? ' has-passage' : '')}
      title={label} aria-label={label} aria-haspopup="dialog" aria-expanded={!!opened}
      onPointerDown={() => { pending.current = selection(); }}
      onPointerCancel={() => { pending.current = undefined; }}
      onClick={e => {
        const current = e.detail && pending.current ? pending.current : selection();
        pending.current = undefined;
        setOpened({ bookmark: location(), selection: current });
        window.getSelection()?.removeAllRanges();
      }}>
      <NotebookPen size={16} aria-hidden/><span>{label}</span>
    </button>
    {opened && createPortal(<NotebookDialog {...props} {...opened} close={() => setOpened(undefined)}/>, document.body)}
  </>;
}

type Edit = { id?: string; original: string; note: string; quote: string; place?: Place };
function NotebookDialog({ book, kepub, bookmark, fixed, selection, dirty, visit, close }: Reader & {
  bookmark: Place; selection?: Candidate | string; close: () => void;
}) {
  const endpoint = '/books/' + book.id + '/notebook';
  const [notes, setNotes] = useState<Notes>();
  const [edit, setEdit] = useState<Edit | undefined>(() => typeof selection === 'object'
    ? { ...selection, original: '', note: '' } : undefined);
  const [error, setError] = useState(typeof selection === 'string' ? selection : '');
  const [pending, setPending] = useState(false);
  const [savingFile, setSavingFile] = useState('');
  const [notice, setNotice] = useState('');
  const [query, setQuery] = useState('');
  const field = useRef<HTMLTextAreaElement>(null);
  const add = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLUListElement>(null);

  useEffect(() => {
    const request = new AbortController();
    api<Notes>(endpoint + '?updated_at=' + encodeURIComponent(book.updated_at), { signal: request.signal }).then(setNotes).catch(e => {
      if (!request.signal.aborted) setError(e.message);
    });
    return () => request.abort();
  }, [endpoint, book.updated_at]);
  const unsaved = pending || (!!edit && edit.note !== edit.original);
  useEffect(() => {
    if (!unsaved) return;
    function warn(e: BeforeUnloadEvent) { e.preventDefault(); e.returnValue = ''; }
    function changeBook(event: Event) {
      if (pending || !confirm('Discard this unsaved note?')) event.preventDefault();
    }
    window.addEventListener('beforeunload', warn);
    window.addEventListener('iqra:leave-book', changeBook);
    return () => {
      window.removeEventListener('beforeunload', warn);
      window.removeEventListener('iqra:leave-book', changeBook);
    };
  }, [unsaved, pending]);
  useEffect(() => {
    if (edit) field.current?.focus();
    else add.current?.focus();
  }, [!!edit, !!notes]);

  function leave(back = false) {
    if (pending || (edit && edit.note !== edit.original && !confirm('Discard this unsaved note?'))) return;
    if (back) { setEdit(undefined); setError(''); }
    else close();
  }

  async function write(remove?: Entry) {
    if (!notes || pending || dirty) return;
    if (remove && !confirm('Remove this entry and its note from your notebook?')) return;
    const id = remove?.id || edit?.id;
    const place = edit?.place;
    const body = {
      updated_at: book.updated_at, revision: notes.revision,
      ...(edit && { note: edit.note }),
      ...(edit && place && { kind: edit.quote ? 'passage' : 'bookmark', quote: edit.quote,
        chapter_id: place.chapterId, block_id: place.blockId, start: place.start }),
    };
    setPending(true); setError(''); setNotice('');
    try {
      const next = await api<Notes>(endpoint + (id ? '/' + id : ''), {
        method: remove ? 'DELETE' : id ? 'PUT' : 'POST', body: JSON.stringify(body),
      });
      setNotes(next); setEdit(undefined); setQuery('');
      setNotice(remove ? 'Entry removed.' : id ? 'Note updated.' : edit?.quote ? 'Passage saved.' : 'Bookmark saved.');
      if (!id) list.current?.scrollTo(0, 0);
    } catch (e) { setError((e as Error).message); }
    finally { setPending(false); }
  }

  async function download(format: 'epub' | 'kepub') {
    if (!notes || pending || dirty) return;
    setPending(true); setError(''); setNotice(''); setSavingFile(format.toUpperCase());
    try {
      const response = await fetch('/api' + endpoint + '/download/' + format, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ updated_at: book.updated_at, revision: notes.revision }),
      });
      if (!response.ok) {
        const reason = await response.json().catch(() => null);
        throw new Error(reason?.detail || 'Could not download this notebook.');
      }
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      const title = book.metadata.title.replace(/[\\/:*?"<>|\p{Cc}]/gu, '').trim();
      link.download = 'Reading notes - ' + (Array.from(title).slice(0, 44).join('') || 'Iqra')
        + (format === 'kepub' ? '.kepub.epub' : '.epub');
      link.href = url;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 30000);
      setNotice('Notebook checked. Download started.');
    } catch (e) { setError((e as Error).message); }
    finally { setSavingFile(''); setPending(false); }
  }

  const entries = notes?.entries.slice().reverse().filter(item =>
    [item.chapter_title, item.quote, item.note, locationText(item)].some(value =>
      value.toLowerCase().includes(query.trim().toLowerCase()))) ?? [];
  const title = !edit ? 'Reading notebook' : edit.id ? 'Edit note' : edit.quote ? 'Save passage' : 'Bookmark this page';
  return <Modal title={title} kicker="IQRA · PRIVATE NOTES" onClose={() => leave()}>
    <div className="notebook">
      {error && <p role="alert">{error}</p>}
      {notice && !edit && <p role="status">{notice}</p>}
      {!notes && !error && <p role="status">Opening notebook…</p>}
      {notes && dirty && <p>Save your book edits before adding notes or opening a passage.</p>}
      {notes && (edit ? <>
        {edit.quote && <blockquote dir="auto">{edit.quote}</blockquote>}
        <label className="field"><span>Your note · optional</span>
          <textarea dir="auto" ref={field} rows={4} maxLength={1200} placeholder="What stood out to you?"
            value={edit.note} disabled={pending} onChange={e => setEdit({ ...edit, note: e.target.value })}/>
        </label>
        <div className="notebook-actions">
          <button className="text-button" disabled={pending} onClick={() => leave(true)}><ArrowLeft size={15}/>Notebook</button>
          <button className="button primary small" disabled={pending || dirty} onClick={() => void write()}>
            {pending ? 'Saving…' : edit.id ? 'Update note' : edit.quote ? 'Save passage' : 'Save bookmark'}
          </button>
        </div>
      </> : <>
        <div className="notebook-actions">
          <strong>{notes.entries.length === 1 ? '1 entry' : notes.entries.length + ' entries'}</strong>
          <button className="button secondary small" disabled={dirty || pending} ref={add}
            onClick={() => { setError(''); setEdit({ original: '', note: '', quote: '', place: bookmark }); }}>
            <BookmarkPlus size={16} aria-hidden/>Bookmark here</button>
        </div>
        {!notes.entries.length && <div className="notebook-empty">
          <NotebookPen size={29} aria-hidden/>
          <strong>Keep your place</strong>
          <p>{fixed ? 'Bookmark a page or a half of a spread.' : 'Select text in one paragraph and choose Save passage. Or bookmark the current screen.'}</p>
        </div>}
        {notes.entries.length > 3 && <input type="search" className="notebook-search" dir="auto"
          value={query} aria-label="Search notebook" placeholder="Find a passage or note" onChange={e => setQuery(e.target.value)}/>}
        {notes.entries.length > 0 && !entries.length && <p>No matching notes.</p>}
        {!!entries.length && <ul ref={list} aria-label="Saved entries">
          {entries.map(item => {
            const place = item.target;
            const canCompare = item.page >= (book.settings.start_page || 1)
              && item.page <= (book.settings.end_page || book.stats.total_pages || book.stats.pages);
            return <li key={item.id}>
              <div className="notebook-location">
                {item.quote ? <Quote size={16} aria-hidden/> : <Bookmark size={16} aria-hidden/>}
                <bdi>{item.chapter_title}</bdi><span>{locationText(item)}</span>
              </div>
              {item.quote && <blockquote dir="auto">{item.quote}</blockquote>}
              {item.note && <p className="notebook-thought" dir="auto">{item.note}</p>}
              {!place && <p>Original position unavailable in this edition.</p>}
              <div className="notebook-actions">
                <button className="text-button" disabled={pending || dirty || (!place && !canCompare)}
                  onClick={() => { close(); visit(item.page, place ?? undefined, item.quote); }}>
                  {place ? item.quote ? 'Read passage' : 'Go to bookmark' : canCompare ? 'View PDF page' : 'Outside this edition'}
                  <ArrowUpRight size={15} aria-hidden/>
                </button>
                <div>
                  <button className="icon-button" aria-label="Edit note" title="Edit note" disabled={pending || dirty}
                    onClick={() => { setError(''); setEdit({ id: item.id, original: item.note, note: item.note, quote: item.quote }); }}>
                    <Pencil size={16} aria-hidden/></button>
                  <button className="icon-button" aria-label="Remove entry" title="Remove entry" disabled={pending || dirty}
                    onClick={() => void write(item)}><Trash2 size={16} aria-hidden/></button>
                </div>
              </div>
            </li>;
          })}
        </ul>}
        {!!notes.entries.length && <div className="notebook-export">
          <div><Download size={16} aria-hidden/><strong>Download notes</strong></div>
          {savingFile ? <p role="status">Checking {savingFile}…</p> : <div>
            <button className="text-button" disabled={pending || dirty} onClick={() => void download('epub')}>EPUB</button>
            {kepub && <button className="text-button" disabled={pending || dirty} onClick={() => void download('kepub')}>KEPUB</button>}
          </div>}
        </div>}
        <p className="notebook-hint">Private notes stay out of your book and backups. Deleting this book removes its notebook.</p>
      </>)}
    </div>
  </Modal>;
}
