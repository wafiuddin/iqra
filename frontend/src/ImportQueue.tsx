import { useEffect, useRef, useState } from 'react';
import { CheckCircle2, CircleAlert, FileText, LoaderCircle, X } from 'lucide-react';
import { api } from './api';
import type { Book } from './types';
import './queue.css';

type Pending = {
  id: string; batch: string; file: File;
  status: 'Waiting' | 'Uploading' | 'Rejected' | 'Cancelled';
  error?: string;
};

const hiddenKey = 'iqra-dismissed-imports';
function hiddenBatches(): string[] {
  try {
    const ids = JSON.parse(localStorage.getItem(hiddenKey) ?? '[]');
    return Array.isArray(ids) ? ids.filter(id => typeof id === 'string') : [];
  } catch { return []; }
}

export function useImportQueue(books: Book[], accept: (book: Book) => void, open: (id: string) => void) {
  const [files, setFiles] = useState<Pending[]>([]);
  const [paused, setPaused] = useState(false);
  const [hidden, setHidden] = useState(hiddenBatches);
  const [acting, setActing] = useState<string[]>([]);
  const [error, setError] = useState('');
  const sending = useRef(false);
  const waiting = files.some(f => f.status === 'Waiting');
  const unsent = waiting || files.some(f => f.status === 'Uploading');
  const update = (id: string, patch: Partial<Pending>) =>
    setFiles(list => list.map(f => f.id === id ? {...f, ...patch} : f));

  function add(pdfs: File[]) {
    const batch = crypto.randomUUID();
    setError('');
    setFiles(list => [...list, ...pdfs.map(file => ({
      id: crypto.randomUUID(), batch, file, status:'Waiting' as const,
    }))]);
  }

  useEffect(() => {
    if (!unsent) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ''; };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [unsent]);

  // Send one file at a time. Once accepted, the local server owns the job and
  // the browser can release its File. The original upload limits still apply.
  useEffect(() => {
    const row = files.find(f => f.status === 'Waiting');
    if (paused || !row || sending.current) return;
    sending.current = true;
    update(row.id, {status:'Uploading'});
    void (async () => {
      try {
        if (row.file.size > 100 * 1024 * 1024) throw new Error('The limit is 100 MB per PDF.');
        const data = new FormData();
        data.append('file', row.file);
        const result = await api<Book>('/books?batch_id=' + row.batch, {method:'POST', body:data});
        accept(result);
        setFiles(list => list.filter(f => f.id !== row.id));
      } catch (e) { update(row.id, {status:'Rejected', error:(e as Error).message}); }
      finally { sending.current = false; }
    })();
  }, [files, paused, accept]);

  const saved = books.filter(b => b.batch_id && !hidden.includes(b.batch_id)).reverse();
  const ready = saved.filter(b => b.batch_status === 'complete' && !b.error).length;
  const running = saved.some(b => b.batch_status === 'pending');

  async function act(book: Book, action: 'retry' | 'cancel') {
    setActing(ids => [...ids, book.id]); setError('');
    try { accept(await api<Book>('/books/' + book.id + '/' + action, {method:'POST'})); }
    catch (e) { setError((e as Error).message); }
    finally { setActing(ids => ids.filter(id => id !== book.id)); }
  }
  function dismiss() {
    const ids = [...new Set([...hidden, ...saved.map(b => b.batch_id!)])];
    setHidden(ids); setFiles([]); setPaused(false);
    try { localStorage.setItem(hiddenKey, JSON.stringify(ids)); } catch { /* Hide for this session. */ }
  }

  const count = files.length + saved.length;
  const panel = count > 0 && <section className="import-queue" aria-label="Import queue">
    <header>
      <h2>Import queue</h2>
      <span role="status">{ready} of {count} ready</span>
      {(waiting || paused) && <button className="text-button" onClick={() => setPaused(!paused)}>
        {paused ? 'Resume uploads' : 'Pause uploads'}
      </button>}
      {!unsent && !running && <button className="text-button" onClick={dismiss}><X size={14}/>Dismiss queue</button>}
    </header>
    {unsent && <p>Keep this tab open until uploads finish. Accepted PDFs convert one at a time.</p>}
    {error && <p role="alert">{error}</p>}
    <ul>{saved.map(book => {
      const pending = book.batch_status === 'pending';
      const done = book.batch_status === 'complete';
      const status = done ? book.error ? 'Check export' : 'Ready'
        : pending ? book.stage : book.batch_status === 'cancelled' ? 'Cancelled' : 'Failed';
      const label = done ? 'Open' : pending ? 'Cancel' : 'Retry';
      return <li key={book.id} data-filename={book.filename}>
        {pending ? <LoaderCircle className="spin"/> : done && !book.error ? <CheckCircle2/> : <CircleAlert/>}
        <div><strong>{book.filename}</strong><span>{status}{pending && ' · ' + Math.round(book.progress || 0) + '%'}</span>
          {pending && <progress aria-label={'Progress for ' + book.filename} value={book.progress || 0} max={100}/>}
          {book.error && book.batch_status !== 'cancelled' && <small>{book.error}</small>}
        </div>
        <button className="button secondary small" disabled={acting.includes(book.id)}
          aria-label={label + ' ' + book.filename}
          onClick={() => done ? open(book.id) : void act(book, pending ? 'cancel' : 'retry')}>{label}</button>
      </li>;
    })}
    {files.map(row => <li key={row.id} data-filename={row.file.name}>
      <FileText/><div><strong>{row.file.name}</strong><span>{row.status}</span>{row.error && <small>{row.error}</small>}</div>
      {row.status !== 'Uploading' && <button className="button secondary small"
        aria-label={(row.status === 'Waiting' ? 'Cancel ' : 'Retry ') + row.file.name}
        onClick={() => update(row.id, {status:row.status === 'Waiting' ? 'Cancelled' : 'Waiting', error:undefined})}>
        {row.status === 'Waiting' ? 'Cancel' : 'Retry'}
      </button>}
    </li>)}</ul>
  </section>;
  return { add, panel };
}
