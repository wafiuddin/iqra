import { useState } from 'react';
import { ArrowRight, BookCheck, BookOpen, Bookmark, Check, ChevronDown, Folder, Layers, Plus } from 'lucide-react';
import { api } from './api';
import Modal from './Modal';
import { readingActivity } from './readingActivity';
import type { Book, Membership } from './types';
import './reading-shelf.css';

type Activity = ReturnType<typeof readingActivity>;
export type StatusFilter = 'all' | Exclude<Membership['status'], 'auto'>;
export type Organize = (id: string, membership: Membership) => void;
const states = [
  ['want', 'Want to read', Bookmark], ['reading', 'Reading', BookOpen], ['finished', 'Finished', BookCheck],
] as const;
const filters = [['all', 'All books', Layers], ...states] as const;
const choices = [['auto', 'Automatic', Layers], ...states] as const;
const normalized = (name: string) => name.normalize().trim().replace(/\s+/g, ' ');
export const groupKey = (name: string) => normalized(name).toLowerCase();

export function namesFor(books: Book[]) {
  const names = new Map<string, string>();
  for (const book of books) for (const name of book.shelf?.collections ?? []) names.set(groupKey(name), name);
  return [...names.values()].sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
}

export function shelfEntry(book: Book) {
  const activity = readingActivity(book);
  const selected = book.shelf?.status || 'auto';
  const status: Membership['status'] = selected !== 'auto' ? selected : activity ? 'reading' : 'auto';
  return { activity, status, label: states.find(([id]) => id === status)?.[1] };
}

type Filters = {
  counts: Record<StatusFilter, number>; status: StatusFilter; group: string; names: string[];
  onStatus: (status: StatusFilter) => void; onGroup: (group: string) => void;
};
export function ShelfFilters({ counts, status, group, names, onStatus, onGroup }: Filters) {
  return <div className="reading-filters">
    <div role="group" aria-label="Reading status" className="reading-states">
      {filters.map(([key, label, Icon]) => <button key={key} aria-pressed={status === key} aria-label={label}
        onClick={() => onStatus(key)}><Icon size={15} aria-hidden/>{label}<small>{counts[key]}</small></button>)}
    </div>
    {names.length > 0 && <label className="collection-select"><Folder size={16} aria-hidden/>
      <select aria-label="Filter by collection" value={group} onChange={event => onGroup(event.target.value)}>
        <option value="">All collections</option>
        {names.map(name => <option dir="auto" key={name} value={groupKey(name)}>{name}</option>)}
      </select><ChevronDown size={14} aria-hidden/>
    </label>}
  </div>;
}

export function ContinueReading({ book, activity, disabled, onRead }: {
  book: Book; activity: NonNullable<Activity>; disabled: boolean; onRead: (id: string) => void;
}) {
  const first = book.settings.start_page || 1;
  const last = book.settings.end_page || book.stats.total_pages || first + book.stats.pages - 1;
  const progress = Math.min(100, Math.max(1, (activity.page - first + 1) * 100 / Math.max(1, last - first + 1)));
  const title = book.metadata.title || book.filename;
  return <button className="resume-story" disabled={disabled} onClick={() => onRead(book.id)}
    aria-label={`Continue reading ${title}, PDF page ${activity.page}`}>
    <span className="resume-label"><BookOpen size={18} aria-hidden/>Continue reading</span>
    <strong dir="auto">{title}</strong>
    <span className="resume-place">
      <span aria-hidden className="resume-track"><span style={{ width: progress + '%' }}/></span>
      PDF page {activity.page}{last >= activity.page && first === 1 && ` of ${last}`}
    </span>
    <ArrowRight size={19} aria-hidden/>
  </button>;
}

export function OrganizeBook({ book, names, onDone, onClose }: {
  book: Book; names: string[]; onDone: Organize; onClose: () => void;
}) {
  const [status, setStatus] = useState(book.shelf?.status || 'auto');
  const [selected, setSelected] = useState(book.shelf?.collections || []);
  const [draft, setDraft] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const labels = new Map(names.map(name => [groupKey(name), name]));
  for (const name of selected) labels.set(groupKey(name), name);
  const has = (name: string) => selected.some(item => groupKey(item) === groupKey(name));
  const pending = normalized(draft);
  const withDraft = pending && !has(pending) ? [...selected, labels.get(groupKey(pending)) || pending] : selected;
  function add() {
    setSelected(withDraft);
    setDraft('');
  }
  async function save() {
    if (saving) return;
    setSaving(true);
    setError('');
    try {
      const membership = await api<Membership>('/books/' + book.id + '/shelf', {
        method: 'PUT', body: JSON.stringify({ status, collections: withDraft, revision: book.shelf?.revision ?? '' }),
      });
      onDone(book.id, membership);
      onClose();
    } catch (e) {
      setError((e as Error).message);
      setSaving(false);
    }
  }
  return <Modal title="Organize book" kicker="YOUR LIBRARY" onClose={() => { if (!saving) onClose(); }}>
    <div className="organize-book">
      <p className="organize-title" dir="auto">{book.metadata.title || book.filename}</p>
      <fieldset disabled={saving}>
        <legend>Reading status</legend>
        <div className="organize-options">
          {choices.map(([key, label, Icon]) => <label key={key}>
            <input type="radio" name="reading-status" checked={status === key} onChange={() => setStatus(key)}/>
            <Icon size={17} aria-hidden/>{label}
          </label>)}
        </div>
        <p>Automatic adds a book to Reading when you use Read or turn a page in this browser.</p>
      </fieldset>
      <fieldset disabled={saving}>
        <legend>Collections</legend>
        <div className="collection-input">
          <input value={draft} aria-label="Collection name" placeholder="New collection name" maxLength={60} dir="auto"
            onChange={event => setDraft(event.target.value)}
            onKeyDown={event => { if (event.key === 'Enter' && !event.nativeEvent.isComposing) { event.preventDefault(); add(); } }}/>
          <button className="button secondary small" onClick={add} disabled={!pending || withDraft.length > 24}>
            <Plus size={16} aria-hidden/>Add
          </button>
        </div>
        {labels.size > 0 && <div className="collection-labels">
          {[...labels].map(([key, name]) => <button key={key} aria-pressed={has(name)} onClick={() =>
            setSelected(has(name) ? selected.filter(item => groupKey(item) !== key) : [...selected, name])}>
            {has(name) && <Check size={14} aria-hidden/>}<bdi>{name}</bdi>
          </button>)}
        </div>}
        <p>Choose as many as you like, up to 24. Removing the last book clears a collection.</p>
      </fieldset>
      {error && <p className="inline-note" role="alert">{error}</p>}
      <div className="organize-actions">
        <button className="button secondary" disabled={saving} onClick={onClose}>Cancel</button>
        <button className="button primary" disabled={saving || withDraft.length > 24} onClick={save}>
          {saving ? 'Saving…' : 'Save changes'}
        </button>
      </div>
    </div>
  </Modal>;
}
