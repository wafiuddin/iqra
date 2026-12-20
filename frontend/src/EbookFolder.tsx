import { createContext, useContext, useEffect, useRef, useState } from 'react';
import { AlertCircle, ArrowRight, Check, FolderCheck, FolderHeart, FolderOpen, LoaderCircle, Settings2 } from 'lucide-react';
import { api } from './api';
import Modal from './Modal';
import type { Book } from './types';
import './ebook-folder.css';

type Folder = {
  path: string; auto: boolean; format: 'epub' | 'kepub' | 'both';
  available: boolean; chooser: boolean; revision: string;
};
const endpoint = '/library/folder';

// A new destination invalidates the old receipts. A manual retry replaces
// only the receipt for that exact book version, including in the studio.
type Receipt = Pick<Book, 'id' | 'updated_at' | 'folder_copy'>;
export const FolderUpdates = createContext<(receipt?: Receipt) => void>(() => {});

function formatsFor(book: Book, format: Folder['format']) {
  return (['epub', 'kepub'] as const).filter(key => book.exports[key] && (format === 'both' || key === format));
}

async function copyBook(book: Book, revision: string, signal?: AbortSignal) {
  const { files } = await api<{ files: Book['exports'] }>(`/books/${book.id}/save-copy`, {
    method: 'POST', signal, body: JSON.stringify({ updated_at: book.updated_at, revision }),
  });
  if (!files?.epub && !files?.kepub) throw new Error('No files were saved for this book.');
  return files;
}

function useFolder() {
  const [folder, setFolder] = useState<Folder>();
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const request = new AbortController();
    api<Folder>(endpoint, { signal: request.signal }).then(result => {
      if (!request.signal.aborted) setFolder(result);
    }).catch(() => {
      if (!request.signal.aborted) setFailed(true);
    });
    return () => request.abort();
  }, [attempt]);
  const retry = () => { setFailed(false); setAttempt(n => n + 1); };
  return { folder, failed, retry };
}

function Retry({ onRetry }: { onRetry: () => void }) {
  return <div className="ebook-folder-retry">
    <span>Couldn’t check your ebook folder.</span>
    <button className="text-button" onClick={onRetry}>Try again</button>
  </div>;
}

type SettingsProps = { books?: Book[]; onClose: () => void; onSaved?: (message: string) => void };
type CopyReport = { summary: string; failures: { title: string; reason: string }[] };

export function FolderSettings(props: SettingsProps) {
  const { folder, failed, retry } = useFolder();
  return <Modal title="Library settings" onClose={props.onClose}>
    {folder ? <FolderForm {...props} folder={folder}/> : failed ? <Retry onRetry={retry}/> :
      <p role="status" className="modal-intro">Checking your ebook folder…</p>}
  </Modal>;
}

function FolderForm({ folder, books = [], onClose, onSaved }: SettingsProps & { folder: Folder }) {
  const updated = useContext(FolderUpdates);
  const [path, setPath] = useState(folder.path);
  const [auto, setAuto] = useState(folder.auto);
  const [format, setFormat] = useState(folder.format);
  const [pending, setPending] = useState<'choosing' | 'saving'>();
  const [error, setError] = useState('');
  const [selection, setSelection] = useState<Book[]>([]);
  const [copying, setCopying] = useState(0);
  const [report, setReport] = useState<CopyReport>();
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);
  const disconnect = !!folder.path && !path;
  const offline = !!path && path === folder.path && !folder.available;
  const changed = path !== folder.path || auto !== folder.auto || format !== folder.format;
  // Freeze the books and versions at opt-in. A conversion finishing later
  // must never join the selection without another explicit choice.
  const candidates = selection.length ? selection : books.filter(book => !book.sample && book.status === 'ready' &&
    !book.error && (!book.batch_status || book.batch_status === 'complete') &&
    book.validation?.status === 'passed' && formatsFor(book, format).length);
  const copiesOnly = !!selection.length && !changed;
  const canSubmit = !pending && (changed || offline || copiesOnly) && (!!path.trim() || disconnect);
  function selectPath(value: string) {
    setSelection([]);
    setPath(value);
    setError('');
  }
  async function choose() {
    setPending('choosing');
    setError('');
    const { signal } = request.current = new AbortController();
    try {
      const result = await api<{ path: string | null }>(endpoint + '/choose', { method: 'POST', signal });
      if (!signal.aborted && result.path) selectPath(result.path);
    } catch (e) {
      if (!signal.aborted) setError((e as Error).message);
    } finally {
      if (!signal.aborted) setPending(undefined);
    }
  }
  async function save() {
    if (!canSubmit) return;
    setPending('saving');
    setError('');
    const { signal } = request.current = new AbortController();
    try {
      const saved = copiesOnly ? folder : await api<Folder>(endpoint, {
        method: 'PUT', signal, body: JSON.stringify({ path, auto, format, revision: folder.revision }),
      });
      if (!copiesOnly) updated();
      const failures: CopyReport['failures'] = [];
      for (const [index, book] of selection.entries()) {
        if (signal.aborted) return;
        setCopying(index + 1);
        try {
          await copyBook(book, saved.revision, signal);
        } catch (e) {
          failures.push({ title: book.metadata.title || book.filename, reason: (e as Error).message });
        }
      }
      if (signal.aborted) return;
      const count = selection.length;
      const summary = count ? `Saved ${count - failures.length} of ${count} ${count === 1 ? 'book' : 'books'} to your ebook folder.` :
        disconnect ? 'Folder disconnected. Saved books stay in place.' : 'Ebook folder saved.';
      if (!copiesOnly || count > failures.length) onSaved?.(summary);
      if (failures.length) setReport({ summary, failures });
      else onClose();
    } catch (e) {
      if (!signal.aborted) { setError((e as Error).message); setPending(undefined); }
    }
  }
  if (report) return <div className="ebook-folder-form">
    <p role="alert" className="inline-note"><AlertCircle size={16} aria-hidden/>
      {copiesOnly ? '' : 'Ebook folder saved. '}{report.summary}
    </p>
    <ul className="ebook-copy-failures" aria-label="Books that could not be saved">
      {report.failures.map(({ title, reason }, i) => <li key={i}><strong dir="auto">{title}</strong> {reason}</li>)}
    </ul>
    <button className="button secondary" autoFocus onClick={onClose}>Close</button>
  </div>;
  return <form className="ebook-folder-form" onSubmit={event => { event.preventDefault(); void save(); }}>
    <div className="ebook-folder-intro">
      <span><FolderHeart size={25} aria-hidden/></span>
      <p>Keep copies of finished ebooks in a folder you choose. Your PDFs, edits and notes stay in Iqra.</p>
    </div>

    <div>
      <div className="ebook-folder-label">
        <label htmlFor="ebook-path">Ebook folder</label>
        {folder.path && <button type="button" className="text-button" disabled={!!pending}
          onClick={() => selectPath(disconnect ? folder.path : '')}>{disconnect ? 'Undo' : 'Disconnect folder'}</button>}
      </div>
      <div className="ebook-folder-path">
        <input id="ebook-path" placeholder="~/Books" value={path} dir="ltr" disabled={!!pending}
          spellCheck={false} autoCapitalize="off" autoComplete="off" aria-describedby="ebook-path-hint"
          onChange={event => selectPath(event.target.value)}/>
        {folder.chooser && <button type="button" className="button secondary small" disabled={!!pending} onClick={choose}>
          {pending === 'choosing' ? <LoaderCircle className="spin" size={16} aria-hidden/> : <FolderOpen size={16} aria-hidden/>}
          Choose folder
        </button>}
      </div>
      <p id="ebook-path-hint" aria-live="polite">
        {disconnect ? 'Save settings to disconnect. Files already in this folder will stay there.' :
          offline ? 'Folder unavailable. Reconnect the drive or choose another folder.' :
          'Enter the full path to an existing folder. Iqra keeps earlier copies.'}
      </p>
    </div>

    <fieldset disabled={!!pending || disconnect}>
      <legend>Files to save</legend>
      <div className="ebook-folder-formats">
        {(['epub', 'kepub', 'both'] as const).map(value =>
          <label key={value}>
            <input type="radio" name="folder-format" checked={value === format} value={value}
              onChange={() => { setFormat(value); setSelection([]); }}/>
            {value === 'both' ? 'Both' : value.toUpperCase()}
          </label>)}
      </div>
      <p>Only formats you export will be copied.</p>
    </fieldset>
    <label className="ebook-folder-auto">
      <input type="checkbox" checked={auto} disabled={!!pending || disconnect} aria-labelledby="ebook-auto-label"
        aria-describedby="ebook-auto-hint" onChange={event => setAuto(event.target.checked)}/>
      <span>
        <strong id="ebook-auto-label">Save automatically</strong>
        <span id="ebook-auto-hint">Copy new conversions and exports. Save sample books manually.</span>
      </span>
    </label>
    {!!path.trim() && !!candidates.length && <label className="ebook-folder-auto">
      <input type="checkbox" checked={!!selection.length} disabled={!!pending} aria-labelledby="ebook-copy-label"
        aria-describedby="ebook-copy-hint" onChange={event => setSelection(event.target.checked ? candidates : [])}/>
      <span>
        <strong id="ebook-copy-label">Save {candidates.length} existing {candidates.length === 1 ? 'book' : 'books'} too</strong>
        <span id="ebook-copy-hint">Copies ready downloads once. Skips samples.</span>
      </span>
    </label>}
    {!!copying && <p role="status">Saving book {copying} of {selection.length}… Closing stops further copies.</p>}
    {error && <p className="inline-note" role="alert"><AlertCircle size={16} aria-hidden/>{error}</p>}
    <div className="ebook-folder-actions">
      <button type="button" className="button secondary" onClick={() => { request.current?.abort(); onClose(); }}>Cancel</button>
      <button type="submit" className="button primary" disabled={!canSubmit}>
        {pending === 'saving' ? <LoaderCircle className="spin" size={16} aria-hidden/> : <Check size={16} aria-hidden/>}
        {copiesOnly ? 'Save copies' : 'Save settings'}
      </button>
    </div>
  </form>;
}

export function FolderSave({ book, onSettings }: { book: Book; onSettings?: () => void }) {
  const { folder, failed, retry } = useFolder();
  const [pending, setPending] = useState(false);
  const updated = useContext(FolderUpdates);
  const [result, setResult] = useState<Book['folder_copy']>();
  if (failed) return <Retry onRetry={retry}/>;
  if (!folder) return null;
  if (!folder.path) return onSettings ? <div className="ebook-folder-link">
    <FolderOpen size={15} aria-hidden/>Choose an ebook folder in
    <button className="text-button" onClick={onSettings}>Library settings<ArrowRight size={14} aria-hidden/></button>
  </div> : null;

  const record = result || book.folder_copy;
  const current = record?.revision === folder.revision ? record : undefined;
  const names = Object.values(current?.files || {});
  const formats = formatsFor(book, folder.format);
  // A reader may reconnect a drive after opening this dialog. Let them retry
  // and use the latest save response in preference to the initial check.
  const warning = !formats.length ? `Export ${folder.format.toUpperCase()} or change your folder settings.` :
    !folder.available && !result ? 'Folder unavailable. Reconnect it and try again or choose another folder.' : current?.error;
  const saved = !!names.length && !warning;

  async function saveCopy(revision: string) {
    setPending(true);
    try {
      const files = await copyBook(book, revision);
      updated({ id: book.id, updated_at: book.updated_at, folder_copy: { revision, files } });
      setResult({ revision, files });
    } catch (e) {
      setResult({ revision, error: (e as Error).message });
    } finally {
      setPending(false);
    }
  }
  return <div className="ebook-folder-copy">
    <div className="ebook-folder-summary">
      {saved ? <FolderCheck size={18} aria-hidden/> : <FolderOpen size={18} aria-hidden/>}
      <div>
        <strong>{saved ? 'Saved to folder' : formats.length ? `${formats.join(' + ').toUpperCase()} copy` : 'Ebook folder'}</strong>
        <span title={folder.path}><bdi dir="ltr">{folder.path}</bdi></span>
      </div>
      {onSettings && <button className="icon-button" aria-label="Library settings" title="Library settings" onClick={onSettings}>
        <Settings2 size={17} aria-hidden/>
      </button>}
      {!!formats.length && <button className="button secondary small" disabled={pending} onClick={() => saveCopy(folder.revision)}>
        {pending && <LoaderCircle size={14} className="spin" aria-hidden/>}Save to folder
      </button>}
    </div>
    <div aria-live="polite">
      {warning ? <p className="inline-note"><AlertCircle size={16} aria-hidden/>{warning}</p> :
        names.map(name => <bdi key={name}>{name}</bdi>)}
    </div>
  </div>;
}
