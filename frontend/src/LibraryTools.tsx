import { useEffect, useRef, useState } from 'react';
import { ArchiveRestore, Download, HardDrive } from 'lucide-react';
import Modal from './Modal';
import { api } from './api';
import type { Book } from './types';
import './library-tools.css';

type Usage = { books: { id: string; source: number; current: number; undo: number; total: number }[]; total: number };
type Format = 'epub' | 'kepub';
type Props = { books: Book[]; onRestored: (book: Book) => void; onClose: () => void };
const limit = 200;
const title = (book: Book) => book.metadata.title || book.filename;
const ready = (book: Book) => book.status === 'ready' && !!book.stats.chapters;

function size(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  const unit = Math.min(4, Math.floor(Math.log2(bytes) / 10));
  return `${Number((bytes / 1024 ** unit).toFixed(1))} ${['B', 'KiB', 'MiB', 'GiB', 'TiB'][unit]}`;
}

// Check the response before starting a download so a failed request stays in the dialog.
async function download(path: string, filename: string, signal: AbortSignal, options: RequestInit = {}) {
  const response = await fetch('/api' + path, { ...options, signal });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(typeof data.detail === 'string' ? data.detail : 'Could not prepare the ZIP. Try again.');
  }
  const blob = await response.blob();
  if (signal.aborted) return;
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 30000);
}

export default function LibraryTools({ books, onRestored, onClose }: Props) {
  const file = useRef<HTMLInputElement>(null);
  const request = useRef<AbortController | null>(null);
  const [usage, setUsage] = useState<Usage>();
  const [usageError, setUsageError] = useState(false);
  const [bundle, setBundle] = useState(false);
  const [format, setFormat] = useState<Format>('epub');
  const [selection, setSelection] = useState<string[] | null>(null);
  const [pending, setPending] = useState('');
  const [error, setError] = useState('');
  const sizes = new Map(usage?.books.map(item => [item.id, item]));
  const eligible = books.filter(book => ready(book) && !book.error && book.validation.status === 'passed'
    && (!book.batch_status || book.batch_status === 'complete') && book.exports[format]);
  const ids = eligible.map(book => book.id);
  const selected = selection ? ids.filter(id => selection.includes(id)) : ids.slice(0, limit);

  useEffect(() => {
    const controller = new AbortController();
    request.current = controller;
    api<Usage>('/library/usage', { signal: controller.signal }).then(setUsage).catch(() => {
      if (!controller.signal.aborted) setUsageError(true);
    });
    return () => controller.abort();
  }, []);

  async function run(message: string, operation: () => Promise<void>) {
    setPending(message);
    setError('');
    try { await operation(); }
    catch (err) { setError(err instanceof Error ? err.message : 'Try again.'); }
    finally { setPending(''); }
  }

  function restore(archive: File) {
    if (!/\.zip$/i.test(archive.name) || !archive.size || archive.size > 512 * 1024 ** 2) {
      setError('Choose an Iqra backup ZIP up to 512 MiB.');
      return;
    }
    const body = new FormData();
    body.append('file', archive);
    // A restore creates a new book. Refresh the shelf even if the dialog has since closed.
    void run('Restoring a new copy…', async () => onRestored(await api<Book>('/restore', { method: 'POST', body })));
  }

  return <Modal title="Manage library" kicker="IQRA · ON THIS DEVICE" onClose={onClose}>
    <div className="library-tools">
      <div className="library-tool-switch" role="group" aria-label="Library tools">
        {['Storage & backups', 'Download ebooks'].map((label, index) =>
          <button key={label} aria-pressed={bundle === Boolean(index)} disabled={!!pending}
            onClick={() => { setBundle(Boolean(index)); setError(''); }}>{label}</button>)}
      </div>
      {pending && <p role="status">{pending}</p>}
      {error && <p role="alert">{error}</p>}
      {!bundle ? <>
        <div className="library-tool-row">
          <strong role="status"><HardDrive size={17} aria-hidden/>
            {usage ? size(usage.total) + ' used' : usageError ? 'Storage unavailable' : 'Checking storage…'}
          </strong>
          <input type="file" hidden ref={file} disabled={!!pending} accept=".zip,application/zip" aria-label="Iqra backup ZIP"
            onChange={event => {
              const archive = event.target.files?.[0];
              event.target.value = '';
              if (archive) restore(archive);
            }}/>
          <button className="button secondary small" disabled={!!pending} onClick={() => file.current?.click()}>
            <ArchiveRestore size={16} aria-hidden/>Restore backup
          </button>
        </div>
        <p>Backups include your PDF and edits. Keep them private. Restoring an Iqra ZIP (up to 512 MiB) adds a new copy.</p>
        {!books.length ? <p>Your library is empty.</p> :
          <ul className="library-tool-list" aria-label="Storage by book">
            {books.map(book => {
              const item = sizes.get(book.id);
              return <li key={book.id}>
                <div className="library-tool-row">
                  <bdi>{title(book)}</bdi>
                  {ready(book) ? <button className="text-button" aria-label={'Back up ' + title(book)} disabled={!!pending}
                    onClick={() => run('Preparing backup…', () => download('/books/' + book.id + '/backup', 'book.iqra.zip', request.current!.signal))}>
                    <Download size={15} aria-hidden/>Back up
                  </button> : <small>Backup unavailable</small>}
                </div>
                {item && <p><b>{size(item.total)}</b> · <span>PDF {size(item.source)}</span> · <span>Current {size(item.current)}</span> · <span>Undo {size(item.undo)}</span></p>}
              </li>;
            })}
          </ul>}
      </> : <>
        <div className="library-tool-row">
          <select aria-label="Ebook format" disabled={!!pending} value={format}
            onChange={event => { setFormat(event.target.value as Format); setSelection(null); setError(''); }}>
            <option value="epub">EPUB</option>
            <option value="kepub">KEPUB</option>
          </select>
          <button className="button primary small" disabled={!selected.length || !!pending}
            onClick={() => run('Preparing ebooks…', () => download('/library/download', 'iqra-' + format + '.zip', request.current!.signal, {
              method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ format, ids: selected }),
            }))}><Download size={16} aria-hidden/>Download ZIP</button>
        </div>
        {!eligible.length ? <p role="status">No {format.toUpperCase()} files ready. Export a book in this format and check that it passes validation.</p> : <>
          <div className="library-tool-row">
            <p role="status">{selected.length} of {ids.length} selected · Up to {limit} per ZIP</p>
            <button className="text-button" disabled={!!pending} onClick={() => setSelection(selected.length ? [] : null)}>
              {selected.length ? 'Clear selection' : ids.length > limit ? 'Select first 200' : 'Select all'}
            </button>
          </div>
          <ul className="library-tool-list" aria-label="Completed exports">
            {eligible.map(book => {
              const checked = selected.includes(book.id);
              return <li key={book.id}><label>
                <input type="checkbox" checked={checked} disabled={!!pending || (!checked && selected.length >= limit)}
                  onChange={() => setSelection(checked ? selected.filter(id => id !== book.id) : [...selected, book.id])}/>
                <bdi>{title(book)}</bdi>
              </label></li>;
            })}
          </ul>
        </>}
      </>}
    </div>
  </Modal>;
}
