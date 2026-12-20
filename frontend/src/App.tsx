import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Undo2, ArrowDown, ArrowDownToLine, ArrowLeft, ArrowRight, ArrowUp, BookMarked, BookOpen, Check, CheckCheck, ChevronLeft, ChevronRight, CircleHelp, FileText, Library, LoaderCircle, LockKeyhole, Plus, RotateCcw, Save, ScanText, Settings2, ShieldCheck, Sparkles, Split, Tablet, Trash2, Type, WandSparkles, X, AlertCircle, ExternalLink } from 'lucide-react';
import { api } from './api';
import ReaderPreview, { hasCoverSection, isRtlLanguage, pageEdition, savedChapter, savedSourcePage, turnsRightToLeft } from './ReaderPreview';
import ConversionCard from './ConversionCard';
import IqraLogo from './IqraLogo';
import { Bookshelf, formatOf, LibraryNav, type Shelf } from './Bookshelf';
import Modal from './Modal';
import FilePreview from './FilePreview';
import FindInBook from './FindInBook';
import type { BookMatch } from './bookSearch';
import ExportCheck from './ExportCheck';
import { changedReferences, editInline } from './inlineEdits';
import ReviewQueue from './ReviewQueue';
import LineReview from './LineReview';
import PageRetry from './PageRetry';
import PreviewChanges from './PreviewChanges';
import { useImportQueue } from './ImportQueue';
import { BookCoverPanel, MetadataDiscovery } from './BookDiscovery';
import { busyBook, defaults, type Block, type Book, type Chapter, type Health, type Settings } from './types';

type Tab = 'preview' | 'edit' | 'details' | 'settings';
const asset = (id: string, name: string) => `/api/books/${id}/assets/${encodeURIComponent(name)}`;
const number = (n?: number) => (n || 0).toLocaleString();
const deviceName = <span className="device-name">e-reader</span>;
const IconButton = ({ children, label, ...props }: React.ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) => <button className="icon-button" type="button" title={label} aria-label={label} {...props}>{children}</button>;
const Field = ({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) => <label className="field"><span>{label}</span>{children}{hint && <small>{hint}</small>}</label>;

const ocrNames: Record<string, string> = {
  eng: 'English', msa: 'Malay', ind: 'Indonesian', chi_sim: 'Chinese (simplified)',
  chi_tra: 'Chinese (traditional)', ara: 'Arabic', jawi: 'Jawi (Malay)', jpn: 'Japanese', deu: 'German', fra: 'French', spa: 'Spanish',
};

function RecognitionLanguage({ health, value, onChange }: { health: Health | null; value: string; onChange: (value: string) => void }) {
  const installed = health?.ocr_languages ?? [];
  const automatic = health?.ocr_auto_languages ?? [];
  const label = (code: string) => code.split('+').map(part => ocrNames[part] ?? part).join(' + ');
  const available = value === 'auto' ? automatic.length > 0 : value.split('+').every(code => installed.includes(code));
  const names = new Intl.ListFormat('en-GB').format(automatic.map(code => code === 'jawi' ? 'Jawi' : label(code)));
  const hint = !health?.ocr ? undefined
    : !available ? 'Choose an installed language to recognize scanned pages.'
    : value === 'auto' ? `Checks for ${names}.`
    : value === 'jawi' ? 'For printed Malay in Arabic script. Check the dots and spelling against the PDF.'
    : value === 'ara' ? 'For printed Arabic. Check diacritics and numbers against the PDF.'
    : automatic.length > 1 ? 'Choose Automatic for multilingual scans.' : undefined;
  return <Field label="Recognition language" hint={hint}>
    <select aria-label="Recognition language" value={value} onChange={event => onChange(event.target.value)}>
      <option value="auto" disabled={!automatic.length}>Automatic</option>
      {[...new Set([...automatic, ...installed, value])].filter(code => code !== 'auto').map(code =>
        <option key={code} value={code}>{label(code)}</option>
      )}
    </select>
  </Field>;
}

// Keep the current reading key compatible with earlier versions. The undo
// point is per revision so that a failed rebuild cannot erase a prior anchor.
function editionPosition(book: Book, restore = false) {
  const active = 'iqra-reading-' + book.id;
  const checkpoint = active + '-' + (book.extraction_revision || 'legacy');
  try {
    const anchor = localStorage.getItem(restore ? checkpoint : active);
    const destination = restore ? active : checkpoint;
    if (anchor) localStorage.setItem(destination, anchor);
    else localStorage.removeItem(destination);
  } catch { /* The saved book still works when browser storage is disabled. */ }
}

function sourceChapter(chapters: Chapter[], page: number, blockId?: string) {
  // Match the page-list rule in the downloads. An earlier paragraph may
  // end on this page even though another chapter starts here.
  let match = blockId ? chapters.findIndex(c => c.blocks.some(b => b.id === blockId)) : -1;
  if (match < 0) match = chapters.findIndex(c => c.blocks.some(b => b.source_page === page));
  if (match < 0) match = chapters.findIndex(c => c.blocks.some(b =>
    b.source_page < page && (b.source_end_page ?? b.source_page) >= page));
  return match;
}

export default function App() {
  const [books, setBooks] = useState<Book[]>([]);
  const [book, setBook] = useState<Book | null>(null);
  const [draft, setDraft] = useState<Book | null>(null);
  const [settings, setSettings] = useState<Settings>(defaults);
  const [health, setHealth] = useState<Health | null>(null);
  const [loading, setLoading] = useState(true);
  const [action, setAction] = useState('');
  const [error, setError] = useState('');
  const [toast, setToast] = useState('');
  const [dirty, setDirty] = useState(false);
  const dirtyRef = useRef(false);
  const [tab, setTab] = useState<Tab>('preview');
  const [chapterIndex, setChapterIndex] = useState(0);
  const [spreadSide, setSpreadSide] = useState<'left' | 'right'>();
  const [sourcePage, setSourcePage] = useState(1);
  const sourcePageRef = useRef(sourcePage);
  sourcePageRef.current = sourcePage;
  const firstSampleView = useRef<string | null>(null);
  const pendingExtraction = useRef<string | null>(null);
  const [findTarget, setFindTarget] = useState<BookMatch>();
  const [sourceJump, setSourceJump] = useState<{ bookId: string; page: number; request: number; blockId?: string } | null>(null);
  const [preview, setPreview] = useState<'book' | 'compare'>('book');
  const [exportOpen, setExportOpen] = useState(false);
  // Return to the downloads dialog only if the reader stayed with this book.
  useEffect(() => { setExportOpen(false); }, [book?.id]);
  const [exportFormat, setExportFormat] = useState('both');
  const [guideOpen, setGuideOpen] = useState(false);
  const [shelf, setShelf] = useState<Shelf>('all');
  const fileRef = useRef<HTMLInputElement>(null);
  const bookRef = useRef<Book | null>(null);


  const acceptBook = useCallback((next: Book) => { setBook(next); setDraft(structuredClone(next)); setSettings({ ...defaults, ...next.settings }); setDirty(false); dirtyRef.current = false; bookRef.current = next; }, []);
  const refreshLibrary = useCallback(async () => { const result = await api<Book[]>('/books'); setBooks(result); }, []);
  const openBook = useCallback(async (id: string, compare = false) => {
    if (dirtyRef.current && !confirm('Leave this book and discard unsaved edits?')) return;
    setAction('Opening book'); setError('');
    try {
      const next = await api<Book>(`/books/${id}`); setPreview(compare ? 'compare' : 'book'); setSourceJump(null); acceptBook(next); const resume = savedChapter(next); setChapterIndex(resume); setSourcePage(savedSourcePage(next, resume)); setTab('preview'); window.history.replaceState(null, '', `#${id}`);
    } catch (e) { setError((e as Error).message); }
    finally { setAction(''); }
  }, [acceptBook]);

  useEffect(() => {
    Promise.all([refreshLibrary(), api<Health>('/health').then(setHealth)]).then(() => {
      const id = window.location.hash.slice(1); if (/^[\w-]+$/.test(id)) void openBook(id);
    }).catch(e => setError(`Could not connect to Iqra. ${e.message}`)).finally(() => setLoading(false));
  }, [refreshLibrary, openBook]);
  useEffect(() => {
    const route = () => {
      const id = window.location.hash.slice(1);
      const current = bookRef.current?.id;
      if (id === current || (id && !/^[\w-]+$/.test(id))) return;
      // Changing the fragment bypasses the browser's unload prompt. Give
      // the notebook a chance to keep its draft before starting navigation.
      if (current && !window.dispatchEvent(new Event('iqra:leave-book', { cancelable: true }))) {
        window.history.replaceState(window.history.state, '', '#' + current);
        return;
      }
      if (id) void openBook(id);
      else if (!dirtyRef.current) { setBook(null); setDraft(null); bookRef.current = null; }
    };
    window.addEventListener('hashchange', route);
    return () => window.removeEventListener('hashchange', route);
  }, [openBook]);
  useEffect(() => { if (!toast) return; const timer = setTimeout(() => setToast(''), 4500); return () => clearTimeout(timer); }, [toast]);
  useEffect(() => { const handler = (event: BeforeUnloadEvent) => { if (dirtyRef.current) { event.preventDefault(); event.returnValue = ''; } }; window.addEventListener('beforeunload', handler); return () => window.removeEventListener('beforeunload', handler); }, []);
  useEffect(() => {
    if (!busyBook(book)) return;
    if (book?.status === 'queued' || book?.status === 'processing') pendingExtraction.current = book.id;
    let active = true;
    const timer = setInterval(async () => {
      try {
        const next = await api<Book>(`/books/${book!.id}`);
        if (!active) return;
        acceptBook(next);
        if (!busyBook(next)) {
          // An extraction can finish through exporting -> ready. Track the job,
          // rather than its final phase, so the old PDF page cannot survive a rebuild.
          const rebuilt = pendingExtraction.current === next.id;
          const first = next.settings.start_page || 1;
          const last = next.settings.end_page || next.stats.total_pages || next.stats.pages || first;
          // Start new examples on the first interior sheet. Reopening a
          // sample follows the same saved reading position as any other book.
          const example = firstSampleView.current === next.id;
          const interior = example ? next.chapters?.flatMap(c => c.blocks)
            .find(block => block.source_page > first)?.source_page : undefined;
          if (example) firstSampleView.current = null;
          const requested = interior ?? (rebuilt ? first : sourcePageRef.current);
          const selected = Math.max(first, Math.min(last, requested));
          if (rebuilt && next.error && next.chapters?.length) {
            const resume = savedChapter(next);
            setChapterIndex(resume);
            setSourcePage(savedSourcePage(next, resume));
            setSourceJump(null);
          } else if (rebuilt || selected !== sourcePageRef.current) {
            sourcePageRef.current = selected;
            setSourcePage(selected);
            if (interior) setChapterIndex(Math.max(0, next.chapters?.findIndex(c =>
              c.blocks.some(b => b.source_page === selected)) ?? 0));
            else if (rebuilt) setChapterIndex(0);
            setSourceJump({ bookId: next.id, page: selected, request: Date.now() });
          }
          if (rebuilt) pendingExtraction.current = null;
          await refreshLibrary();
          if (next.error) setError(next.error);
          if (next.status === 'ready' && !next.error && !example) setToast(next.exports?.kepub || next.exports?.epub ? 'Your ebook files are ready to download.' : 'Your book is ready to review.');
        }
      } catch (e) { if (active) setError((e as Error).message); }
    }, 1200);
    return () => { active = false; clearInterval(timer); };
  }, [book?.id, book?.status, acceptBook, refreshLibrary]);

  // A reader can leave a conversion running and browse the rest of the shelf.
  useEffect(() => {
    if (book || !books.some(busyBook)) return;
    const timer = setInterval(() => {
      void refreshLibrary().catch(e => setError(e.message));
    }, 2500);
    return () => clearInterval(timer);
  }, [book, books, refreshLibrary]);

  const markDirty = () => { setDirty(true); dirtyRef.current = true; };
  const updateDraft = (fn: (current: Book) => Book) => { setDraft(current => current ? fn(current) : current); markDirty(); };
  const updateSettings = (patch: Partial<Settings>) => { setSettings(s => ({ ...s, ...patch })); };
  const settingsChanged = !!book && JSON.stringify(settings) !== JSON.stringify({ ...defaults, ...book.settings });
  const activeBook = draft || book;
  const chapters = activeBook?.chapters || [];
  const chapter = chapters[chapterIndex] || chapters[0];
  const isBusy = busyBook(book) || !!action;
  const exportsPassed = book?.status === 'ready' && !book.error && !isBusy && !dirty && book.validation?.status === 'passed';
  const warnings = activeBook?.warnings || [];
  const fixed = !!activeBook && pageEdition(activeBook);
  const coverCount = activeBook && hasCoverSection(activeBook) ? 1 : 0;
  const firstSourcePage = activeBook?.settings.start_page || 1;
  const lastSourcePage = activeBook?.settings.end_page || activeBook?.stats.total_pages || activeBook?.stats.pages || 1;

  const acceptImport = useCallback((next: Book) => {
    setBooks(items => [next, ...items.filter(b => b.id !== next.id)]);
  }, []);
  const queue = useImportQueue(books, acceptImport, openBook);
  function selectFiles(selection: FileList | null) {
    const files = Array.from(selection ?? []);
    if (fileRef.current) fileRef.current.value = '';
    if (files.length > 1) {
      setError('');
      queue.add(files);
    } else void upload(files[0]);
  }

  async function upload(file?: File) {
    if (!file) return;
    if (!file.name.toLowerCase().endsWith('.pdf')) { setError('Choose a PDF file to make an ebook.'); return; }
    if (file.size > 100 * 1024 * 1024) { setError('This PDF is larger than 100 MB. Split it into smaller books before importing.'); return; }
    if (dirty && !confirm('Import another PDF and discard unsaved edits?')) return;
    setAction('Importing PDF'); setError('');
    try {
      const data = new FormData(); data.append('file', file);
      const next = await api<Book>('/books', { method: 'POST', body: data });
      acceptBook(next); setChapterIndex(0); setSourcePage(next.chapters?.[0]?.source_page || next.settings.start_page || 1); setTab('preview'); window.history.replaceState(null, '', `#${next.id}`); await refreshLibrary();
    } catch (e) { setError((e as Error).message); }
    finally { setAction(''); if (fileRef.current) fileRef.current.value = ''; }
  }
  async function demo(sample: string) {
    const existing = books.find(item => item.sample === sample && item.status !== 'error');
    const compare = !!formatOf(sample) && window.matchMedia('(min-width: 1150px)').matches;
    if (existing) return openBook(existing.id, compare);
    setAction('Preparing sample'); setError('');
    try {
      const endpoint = sample === 'moon' ? '/demo' : `/demo?sample=${encodeURIComponent(sample)}`;
      const next = await api<Book>(endpoint, { method: 'POST' });
      firstSampleView.current = formatOf(sample) ? next.id : null;
      setPreview(compare ? 'compare' : 'book');
      setSourceJump(null);
      acceptBook(next);
      setChapterIndex(0);
      setSourcePage(next.settings.start_page || 1);
      setTab('preview');
      window.history.replaceState(null, '', `#${next.id}`);
      await refreshLibrary();
    } catch (e) { setError((e as Error).message); }
    finally { setAction(''); }
  }
  async function save(): Promise<Book | null> {
    if (!draft) return null;
    setAction('Saving'); setError('');
    try {
      const next = await api<Book>(`/books/${draft.id}`, { method: 'PUT', body: JSON.stringify({ metadata: draft.metadata, settings: draft.settings, chapters: draft.chapters }) });
      acceptBook(next); await refreshLibrary(); setToast('Book saved.'); return next;
    } catch (e) { setError((e as Error).message); return null; } finally { setAction(''); }
  }
  async function reprocess() {
    if (!book) return;
    const summary = dirty ? 'Your edits will be saved first. ' : '';
    const previous = book.previous_edition ? 'This replaces the older undo point.' : 'You can undo one rebuild.';
    if (book.chapters?.length && !confirm(summary + 'Rebuild chapters and text from the PDF? Saved details and custom covers stay. ' + previous)) return;
    const saved = dirty ? await save() : book;
    if (!saved) return;
    editionPosition(saved);
    const proposed = { ...settings, ...Object.fromEntries(
      (['font_family', 'paragraph_spacing', 'line_height', 'alignment', 'page_direction'] as const)
        .map(field => [field, saved.settings[field] ?? defaults[field]])) };
    setAction('Rebuilding'); setError('');
    try {
      const next = await api<Book>(`/books/${book.id}/reprocess`, { method: 'POST', body: JSON.stringify({ settings: proposed }) });
      pendingExtraction.current = next.id;
      acceptBook(next); setChapterIndex(0); setSourcePage(next.settings.start_page || 1); setTab('preview');
    } catch (e) { setError((e as Error).message); } finally { setAction(''); }
  }
  async function restoreEdition() {
    if (!book?.previous_edition || isBusy || dirty) return;
    if (!confirm('Restore the previous edition? This replaces the current chapters, settings, cover and downloads.')) return;
    setAction('Restoring'); setError('');
    try {
      const next = await api<Book>(`/books/${book.id}/undo-rebuild`, { method: 'POST' });
      editionPosition(next, true);
      acceptBook(next);
      const resume = savedChapter(next);
      setSourceJump(null); setChapterIndex(resume); setSourcePage(savedSourcePage(next, resume));
      setTab('preview'); setToast('Previous edition restored.');
      await refreshLibrary();
    } catch (e) { setError((e as Error).message); }
    finally { setAction(''); }
  }
  async function exportBook() {
    if (!book) return;
    if (dirty && !(await save())) return;
    setAction('Preparing export'); setError('');
    try { acceptBook(await api<Book>(`/books/${book.id}/export`, { method: 'POST', body: JSON.stringify({ format: exportFormat }) })); }
    catch (e) { setError((e as Error).message); } finally { setAction(''); }
  }
  async function updateCover(coverId?: number | string) {
    if (!book || isBusy) return;
    const id = book.id;
    setAction('Updating cover');
    try {
      const next = await api<Book>(`/books/${id}/cover${coverId === undefined ? '/reset' : ''}`, { method: 'POST', ...(coverId === undefined ? {} : { body: JSON.stringify(typeof coverId === 'string' ? { candidate_id: coverId } : { cover_id: coverId }) }) });
      // Cover requests must not replace unsaved text, typography, or metadata.
      const merge = (current: Book | null) => current?.id === id ? { ...current, cover: next.cover, updated_at: next.updated_at, exports: next.exports, validation: next.validation, error: next.error } : current;
      if (bookRef.current?.id === id) {
        bookRef.current = merge(bookRef.current);
        setBook(merge); setDraft(merge);
        setToast(coverId === undefined ? 'PDF cover restored. Export again to update your ebook.' : 'Cover saved. Export again to include it in your ebook.');
      }
      await refreshLibrary();
    } finally { setAction(current => current === 'Updating cover' ? '' : current); }
  }
  async function uploadCover(file: File) {
    if (!book || isBusy) return;
    const id = book.id; setAction('Updating cover');
    try {
      const data = new FormData(); data.append('file', file);
      const next = await api<Book>(`/books/${id}/cover/upload`, { method: 'POST', body: data });
      const merge = (current: Book | null) => current?.id === id ? { ...current, cover: next.cover, updated_at: next.updated_at, exports: next.exports, validation: next.validation, error: next.error } : current;
      if (bookRef.current?.id === id) { bookRef.current = merge(bookRef.current); setBook(merge); setDraft(merge); setToast('Cover saved. Export again to include it.'); }
      await refreshLibrary();
    } finally { setAction(current => current === 'Updating cover' ? '' : current); }
  }
  function toLibrary() {
    if (dirty && !confirm('Return to your library and discard unsaved edits?')) return;
    setShelf('all'); setPreview('book'); setSourceJump(null); setBook(null); setDraft(null); setDirty(false); dirtyRef.current = false; bookRef.current = null; window.history.replaceState(null, '', window.location.pathname); void refreshLibrary();
  }
  async function deleteBook(item: Book) {
    if (!confirm(`Delete “${item.metadata.title || item.filename}” and its local files, including any notebook? This cannot be undone.`)) return;
    setAction('Deleting book'); setError('');
    try { await api(`/books/${item.id}`, { method: 'DELETE' }); if (book?.id === item.id) { setDirty(false); dirtyRef.current = false; toLibrary(); } await refreshLibrary(); setToast('Book deleted.'); }
    catch (e) { setError((e as Error).message); } finally { setAction(''); }
  }
  useEffect(() => { setFindTarget(undefined); }, [book?.id, book?.extraction_revision, tab]);
  function pickPassage(match: BookMatch) {
    const index = chapters.findIndex(c => c.id === match.chapterId);
    const block = chapters[index]?.blocks.find(b => b.id === match.blockId);
    if (!block || match.end > block.text.length) return;
    setSourceJump(null);
    setChapterIndex(index);
    setSourcePage(block.source_page);
    if (tab === 'edit') {
      // Wait until the modal restores focus and the selected chapter is mounted.
      requestAnimationFrame(() => {
        const field = document.querySelector<HTMLTextAreaElement>(`[data-edit-id="${CSS.escape(block.id)}"]`);
        if (!field) return;
        field.focus({ preventScroll: true });
        field.setSelectionRange(match.start, match.end);
        field.scrollIntoView({ block: 'center' });
      });
    } else {
      setFindTarget(match);
    }
  }
  function changeChapter(index: number) { setFindTarget(undefined); setChapterIndex(index); setSourcePage(chapters[index]?.source_page || 1); }
  function navigatePage(page: number, compare = false, blockId?: string) {
    setFindTarget(undefined);
    let match = sourceChapter(chapters, page, blockId);
    if (match < 0) { for (let i = chapters.length - 1; i >= 0; i--) { if (chapters[i].source_page <= page) { match = i; break; } } }
    setChapterIndex(Math.max(0, match)); setSourcePage(page); if (activeBook) setSourceJump({ bookId: activeBook.id, page, request: Date.now(), blockId }); if (compare) setPreview('compare'); setTab('preview');
  }
  function showSourcePage(page: number) { navigatePage(page, true); }
  function editChapter(patch: Partial<Chapter>) { updateDraft(b => ({ ...b, chapters: b.chapters?.map((c, i) => i === chapterIndex ? { ...c, ...patch } : c) })); }
  const savedBlocks = useMemo(() => new Map(book?.chapters?.flatMap(c =>
    c.blocks.map(block => [block.id, block] as const))), [book?.chapters]);
  function editBlock(index: number, patch: Partial<Block>, caret?: number) {
    const original = chapter.blocks[index];
    const edited = patch.text === undefined ? original : editInline(original, patch.text, savedBlocks.get(original.id), caret);
    editChapter({ blocks: chapter.blocks.map((block, i) => i === index ? { ...edited, ...patch } : block) });
  }
  function referenceWarning(block: Block, index: number) {
    const saved = savedBlocks.get(block.id);
    const labels = changedReferences(saved, block);
    if (!saved || !labels.length) return null;
    return <div className="review-row reference-change" role="status">
      <span>{labels.length === 1 ? 'Footnote' : 'Footnotes'} {labels.join(', ')} {labels.length === 1 ? 'is' : 'are'} no longer linked. Check the note text before export.</span>
      <button className="text-button" onClick={() => editBlock(index, {text:saved.text})}>Restore block text</button>
    </div>;
  }
  function moveBlock(index: number, delta: number) { const blocks = [...chapter.blocks]; [blocks[index], blocks[index + delta]] = [blocks[index + delta], blocks[index]]; editChapter({ blocks }); }
  function splitChapter(index: number) {
    const title = prompt('Name the new chapter', chapter.blocks[index].type === 'heading' ? chapter.blocks[index].text : 'New chapter'); if (!title?.trim()) return;
    const newChapter = { id: crypto.randomUUID(), title: title.trim(), source_page: chapter.blocks[index].source_page, blocks: chapter.blocks.slice(index) };
    updateDraft(b => { const all = [...(b.chapters || [])]; all.splice(chapterIndex, 1, { ...chapter, blocks: chapter.blocks.slice(0, index) }, newChapter); return { ...b, chapters: all }; });
    setChapterIndex(chapterIndex + 1);
  }

  return <div className={book ? 'app-shell' : 'library-shell'}>
    <aside className={book ? 'sidebar' : 'library-masthead'}>
      <button className="wordmark" onClick={toLibrary} aria-label="Iqra library"><IqraLogo decorative/></button>
      {book ? <>
      <span className="studio-label">GOOD BOOKS. ANYWHERE.</span>
      <nav className="main-nav" aria-label="Main navigation">
        <button className="nav-item" onClick={toLibrary}><Library size={19}/>Your library<span className="nav-count">{books.length}</span></button>
        <button className="nav-item active" onClick={() => setTab('preview')}><BookMarked size={19}/>Book studio</button>
        <button className="nav-item" onClick={() => setGuideOpen(true)}><CircleHelp size={19}/>How it works</button>
      </nav>
      <div className="sidebar-bottom"><div className="sidebar-bookmark"><BookOpen size={25}/><span>Just one<br/>more page.</span><Sparkles size={14}/></div><div className="privacy"><LockKeyhole size={14}/><span>Your PDFs stay here.</span></div><p>Private conversion.<br/>No account needed.</p></div>
      </> : <LibraryNav shelf={shelf} onChange={setShelf} onGuide={() => setGuideOpen(true)}/>}
    </aside>
    <main className={book ? 'main-content' : 'library-content'}>
      {book && <header className="topbar"><div className="breadcrumb"><BookMarked size={16} aria-hidden/><strong>Book studio</strong></div><div className="topbar-actions"><span className="offline-label"><ShieldCheck size={15}/>Local & private</span><button className="button primary small" disabled={isBusy} onClick={() => fileRef.current?.click()}><Plus size={17}/>Import PDF</button></div></header>}
      <input ref={fileRef} className="visually-hidden" type="file" accept="application/pdf,.pdf" multiple={!book} aria-label="Upload PDF" onChange={e => selectFiles(e.target.files)}/>
      {error && <div role="alert" className="error-banner"><AlertCircle size={19}/><span>{error}</span><IconButton label="Dismiss error" onClick={() => setError('')}><X size={17}/></IconButton></div>}
      {loading ? <div className="loading-state"><LoaderCircle className="spin"/><p>Opening your library…</p></div> : !book ?
        <Bookshelf shelf={shelf} books={books} action={action} onShelf={setShelf}
          onChoose={() => fileRef.current?.click()} onUpload={selectFiles} queue={queue.panel} onOpen={openBook}
          onSample={demo} onDelete={deleteBook} onRestored={acceptImport}/> : activeBook && <div className="studio-page">
        <button className="back-link" onClick={toLibrary}><ArrowLeft size={14}/>Back to your library</button>
        <Workflow stage={book.status === 'exporting' ? 3 : busyBook(book) ? 1 : 2}/>
        {busyBook(book) ? <ConversionCard book={book}/> : <>
          <div className="book-heading"><div><div className="eyebrow">REVIEW, THEN MAKE IT YOURS</div><h1 dir="auto" lang={activeBook.metadata.language}>{activeBook.metadata.title || activeBook.filename}</h1><div className="book-subtitle"><span>{activeBook.metadata.author || 'Add an author in Book details'}</span><span className="separator">·</span><span>{number(activeBook.stats?.pages)} pages</span><span className="separator">·</span><span>{fixed ? 'Fixed layout' : `${number(activeBook.stats?.words)} words`}</span></div></div><div className="book-heading-actions"><span className={`save-status ${dirty ? 'unsaved' : ''}`}>{dirty ? 'Unsaved edits' : <><CheckCheck size={14}/>Saved locally</>}</span>{dirty && <button className="button secondary small" disabled={isBusy} onClick={() => void save()}><Save size={16}/>Save</button>}<button className={`button ${book.exports?.kepub && !dirty ? 'secondary' : 'primary'} small`} disabled={isBusy || !chapters.length} onClick={() => setExportOpen(true)}><ArrowDownToLine size={16}/>Export book</button>{book.exports?.kepub && !dirty && !isBusy && <a className="button primary small" href={book.exports.kepub} download><ArrowDownToLine size={16}/>Download KEPUB</a>}</div></div>
          {(book.status === 'error' || book.error) && <div className="error-banner"><AlertCircle size={20}/><div><strong>This book needs a little attention.</strong><p>{book.error || book.stage || 'Conversion did not finish. Adjust settings and try again.'}</p></div><button className="button secondary small" onClick={() => setTab('settings')}>Review settings</button></div>}
          <div className="studio-tabs" role="tablist" aria-label="Book workspace">{([['preview', BookOpen, 'Reading preview'], ['edit', Type, 'Edit chapters'], ['details', FileText, 'Book details'], ['settings', Settings2, 'Conversion']] as const).map(([value, Icon, label]) => <button key={value} role="tab" aria-selected={tab === value} className={tab === value ? 'selected' : ''} onClick={() => setTab(value)}><Icon size={17}/>{label}</button>)}{!warnings.length && <span className="review-tag"><span className="live-dot"/>Ready for your review</span>}</div>
          {activeBook.previous_edition && <div className="review review-row">
            <span>{dirty ? 'Save your edits before restoring.' : `Previous edition · ${activeBook.previous_edition.pages} PDF pages`}</span>
            <button className="text-button" disabled={isBusy || dirty} onClick={() => void restoreEdition()}><Undo2 size={15}/>Undo rebuild</button>
          </div>}
          {warnings.length > 0 && <ReviewQueue key={activeBook.id + (activeBook.extraction_revision || 'legacy')}
            book={activeBook} current={sourcePage} comparing={tab === 'preview' && preview === 'compare'}
            onCompare={showSourcePage}/>}
          {activeBook.sample && tab === 'preview' && <div className="sample-outcome">
            <div>
              <strong>{formatOf(activeBook.sample) || 'Short story'}</strong>
              <span>{fixed ? 'Fixed pages' : 'Reflowable text'} · {turnsRightToLeft(activeBook) ? 'Right to left' : 'Left to right'}</span>
            </div>
            <nav aria-label="Sample downloads">
              <a href={`/api/books/${activeBook.id}/source`} download={activeBook.filename}><ArrowDownToLine size={15}/>Source PDF</a>
              {!dirty && (['epub', 'kepub'] as const).map(format => activeBook.exports?.[format] &&
                <a key={format} href={activeBook.exports[format]} download><ArrowDownToLine size={15}/>{format.toUpperCase()}</a>)}
            </nav>
          </div>}
          {(tab === 'preview' || tab === 'edit') && <div className={`workspace ${tab === 'edit' ? 'editing' : ''}`}>
            <aside className="contents-panel"><div className="panel-heading"><span>CONTENTS</span><span>{chapters.length - coverCount}</span></div>
              {!fixed && <FindInBook key={activeBook.id} chapters={chapters} onPick={pickPassage} onApply={next => {
                setFindTarget(undefined);
                updateDraft(b => ({ ...b, chapters: next }));
                return () => {
                  setDraft(b => b?.chapters === next ? { ...b, chapters } : b);
                  setDirty(dirty); dirtyRef.current = dirty;
                };
              }}/>}
              <div className="chapter-list">{chapters.map((c, i) => <button key={c.id} className={i === chapterIndex ? 'chapter active' : 'chapter'} onClick={() => changeChapter(i)}><span className="chapter-number">{i < coverCount ? <BookOpen size={13}/> : String(i + 1 - coverCount).padStart(2, '0')}</span><span><bdi lang={activeBook.metadata.language} dir="auto">{i < coverCount ? 'Cover' : c.title}</bdi><small>Source page {c.source_page}</small></span><ChevronRight size={13}/></button>)}</div><div className="contents-note"><BookMarked size={18}/><p>{fixed ? 'Use the slider to jump to a page.' : 'Chapter titles appear in your ebook’s table of contents.'}</p></div></aside>
            {tab === 'preview' ? <section className="preview-panel"><div className="preview-toolbar"><div className="segmented"><button className={preview === 'book' ? 'selected' : ''} onClick={() => setPreview('book')}><Tablet size={15}/>Reader</button><button className={preview === 'compare' ? 'selected' : ''} onClick={() => setPreview('compare')}><Split size={15}/>Compare PDF</button></div><FilePreview key={activeBook.id} book={activeBook} source={sourcePage} side={spreadSide} dirty={dirty}/></div>
              <div className={`reader-stage ${preview === 'compare' ? 'comparing' : ''}`}>
                {preview === 'compare' && <div className="source-preview"><div className="source-toolbar"><span>ORIGINAL PDF</span><div><IconButton label="Previous source page" disabled={sourcePage <= firstSourcePage} onClick={() => showSourcePage(sourcePage - 1)}><ChevronLeft size={16}/></IconButton><label>Page <input aria-label="Source page" type="number" min={firstSourcePage} max={lastSourcePage} value={sourcePage} onChange={e => showSourcePage(Math.max(firstSourcePage, Math.min(lastSourcePage, Number(e.target.value))))}/></label><IconButton label="Next source page" disabled={sourcePage >= lastSourcePage} onClick={() => showSourcePage(sourcePage + 1)}><ChevronRight size={16}/></IconButton></div></div><div className="source-image"><SourceImage key={`${activeBook.id}-${sourcePage}-${activeBook.updated_at}`} src={asset(activeBook.id, `source-${sourcePage}.jpg`)} page={sourcePage} id={activeBook.id}/></div>
                  <LineReview key={activeBook.id + '-' + sourcePage} book={activeBook} page={sourcePage} disabled={isBusy} dirty={dirty} updateDraft={updateDraft} onPick={pickPassage}/>
                  <PageRetry key={activeBook.id + activeBook.extraction_revision + '-' + sourcePage} book={activeBook} page={sourcePage} disabled={isBusy} dirty={dirty}
                    languagePicker={(value, onChange) => <RecognitionLanguage health={health} value={value} onChange={onChange}/>}
                    beforeApply={() => editionPosition(activeBook)}
                    onApplied={next => {
                      acceptBook(next); showSourcePage(sourcePage); setToast('Page updated. Downloads checked.');
                      void refreshLibrary();
                    }}/>
                </div>}
                <ReaderPreview dirty={dirty} kepub={!!health?.kepubify} onNotebookVisit={(page, place, quote) => {
                  if (!place) showSourcePage(page);
                  else if (fixed) navigatePage(page, false, place.blockId);
                  else pickPassage({ ...place, end: place.start + (quote?.length ?? 0) });
                }} key={activeBook.id + (activeBook.extraction_revision || 'legacy')} book={activeBook} findTarget={findTarget} chapterIndex={chapterIndex} sourcePage={sourcePage} onVisibleSource={setSourcePage} onSpreadSide={setSpreadSide} onChapterChange={changeChapter} onNavigatePage={(page, blockId) => navigatePage(page, false, blockId)} sourceTarget={sourceJump?.bookId === activeBook.id ? sourceJump : undefined}/>
              </div><div className="reader-bottom"><span>{fixed ? 'Each illustrated page keeps its original proportions.' : <>Pages adapt to this preview. Your {deviceName}’s page count may differ.</>}</span><button className="text-button" onClick={() => setTab('details')}>Book details & cover<ArrowRight size={14}/></button></div>
            </section> : <section className="editor-panel">{chapter ? <><div className="editor-heading"><div><div className="eyebrow">{chapterIndex < coverCount ? 'COVER' : `CHAPTER ${chapterIndex + 1 - coverCount}`}</div><input dir="auto" aria-label="Chapter title" className="chapter-title-input" value={chapter.title} onChange={e => editChapter({ title: e.target.value })}/><p>Edit the text, then save your book. Changes are included in your next export.</p></div><button className="button secondary small" onClick={() => editChapter({ blocks: [...chapter.blocks, { id: crypto.randomUUID(), type: 'paragraph', text: '', source_page: chapter.source_page }] })}><Plus size={16}/>Paragraph</button></div><div className="block-list">{chapter.blocks.map((block, i) => <div className={`edit-block ${block.type === 'image' ? 'image-edit-block' : ''}`} key={block.id}><div className="block-toolbar"><select aria-label={`Block ${i + 1} type`} disabled={block.type === 'image'} value={block.type} onChange={e => editBlock(i, { type: e.target.value as Block['type'], ...(e.target.value === 'heading' ? { level: 2 } : {}) })}><option value="paragraph">Paragraph</option><option value="heading">Heading</option><option value="quote">Quotation</option><option value="list-item">List item</option><option value="toc-entry">Contents entry</option><option value="index-entry">Index entry</option><option value="footnote">Footnote</option>{block.type === 'image' && <option value="image">{block.image_role === 'publisher-mark' ? 'Publisher logo' : 'Image'}</option>}</select><span>PDF p. {block.source_page}</span><div className="block-actions"><IconButton label={`Move block ${i + 1} up`} disabled={i === 0} onClick={() => moveBlock(i, -1)}><ArrowUp size={14}/></IconButton><IconButton label={`Move block ${i + 1} down`} disabled={i === chapter.blocks.length - 1} onClick={() => moveBlock(i, 1)}><ArrowDown size={14}/></IconButton><IconButton label={`Start a new chapter at block ${i + 1}`} disabled={i === 0} onClick={() => splitChapter(i)}><Split size={14}/></IconButton><IconButton label={`Delete block ${i + 1}`} onClick={() => { if (confirm('Remove this block? You can discard unsaved edits to restore it.')) editChapter({ blocks: chapter.blocks.filter((_, index) => index !== i) }); }}><Trash2 size={14}/></IconButton></div></div>{block.type === 'image' ? <><img src={asset(activeBook.id, block.src || '')} alt={block.alt || 'Extracted page image'}/><Field label="Image description"><input dir="auto" value={block.alt || ''} onChange={e => editBlock(i, { alt: e.target.value })}/></Field>{block.image_role !== 'publisher-mark' && <Field label="Caption"><textarea data-edit-id={block.id} dir="auto" value={block.text || ''} rows={3} onChange={e => editBlock(i, { text: e.target.value })}/></Field>}</> : <><textarea data-edit-id={block.id} dir="auto" aria-label={`Block ${i + 1} text`} value={block.text} rows={Math.max(2, Math.min(10, Math.ceil(block.text.length / 90)))} onChange={e => editBlock(i, { text: e.target.value }, e.target.selectionStart)}/>{referenceWarning(block, i)}{(block.type === 'toc-entry' || block.type === 'index-entry') && <div className="entry-fields"><Field label="Indent level"><select aria-label={`Block ${i + 1} indent level`} value={block.level || 1} onChange={e => editBlock(i, { level: Number(e.target.value) })}>{[1, 2, 3, 4, 5, 6].map(level => <option key={level} value={level}>{level}</option>)}</select></Field>{block.type === 'toc-entry' && <><Field label="Printed page"><input aria-label={`Block ${i + 1} printed page`} value={block.page_label || ''} onChange={e => editBlock(i, { page_label: e.target.value })}/></Field><Field label="Link to PDF page"><input type="number" min={1} max={activeBook.stats.total_pages || activeBook.stats.pages} aria-label={`Block ${i + 1} destination page`} value={block.target_page || ''} onChange={e => editBlock(i, { target_page: e.target.value ? Number(e.target.value) : undefined })}/></Field></>}</div>}</>}</div>)}</div></> : <div className="no-content"><p>No chapters to edit yet.</p></div>}</section>}
          </div>}
          {tab === 'details' && <div className="details-layout"><section className="form-panel"><div className="section-heading"><div><h2>Book details</h2><p>The cover and information you’ll see in your {deviceName} library.</p></div></div><MetadataDiscovery key={activeBook.id} book={activeBook} disabled={isBusy} onApply={(field, value) => updateDraft(b => ({ ...b, metadata: { ...b.metadata, [field]: value } }))}/><div className="form-grid"><Field label="Book title"><input dir="auto" value={activeBook.metadata.title} onChange={e => updateDraft(b => ({ ...b, metadata: { ...b.metadata, title: e.target.value } }))}/></Field><Field label="Author"><input dir="auto" placeholder="Author’s name" value={activeBook.metadata.author} onChange={e => updateDraft(b => ({ ...b, metadata: { ...b.metadata, author: e.target.value } }))}/></Field><Field label="Book language" hint="Use en, ms or id for English, Malay or Indonesian. Use ar for Arabic and ms-Arab for Jawi."><input placeholder="en" value={activeBook.metadata.language} onChange={e => updateDraft(b => ({ ...b, metadata: { ...b.metadata, language: e.target.value } }))}/></Field><Field label="Description"><textarea dir="auto" rows={4} placeholder="A few words about this book…" value={activeBook.metadata.description} onChange={e => updateDraft(b => ({ ...b, metadata: { ...b.metadata, description: e.target.value } }))}/></Field></div><h3 className="subheading">Reading style</h3><p className="muted">Saved in your ebook. Your {deviceName} can override these styles.</p><div className="two-columns">
            <Field label="Page turns" hint="Choose right to left for manga if the PDF gives no direction.">
              <select value={activeBook.settings.page_direction || 'auto'} onChange={e => updateDraft(b => ({ ...b, settings: { ...b.settings, page_direction: e.target.value as Settings['page_direction'] } }))}>
                <option value="auto">Automatic · PDF or language</option>
                <option value="ltr">Left to right</option>
                <option value="rtl">Right to left</option>
              </select>
            </Field>
            {!fixed && <><Field label="Type style"><select value={activeBook.settings.font_family} onChange={e => updateDraft(b => ({ ...b, settings: { ...b.settings, font_family: e.target.value as Settings['font_family'] } }))}><option value="serif">Classic serif</option><option value="sans-serif">Clean sans serif</option></select></Field><Field label="Paragraph style"><select value={activeBook.settings.paragraph_spacing} onChange={e => updateDraft(b => ({ ...b, settings: { ...b.settings, paragraph_spacing: e.target.value as Settings['paragraph_spacing'] } }))}><option value="indented">Bookish · first-line indents</option><option value="spaced">Airy · space between paragraphs</option></select></Field><Field label="Alignment"><select value={activeBook.settings.alignment} onChange={e => updateDraft(b => ({ ...b, settings: { ...b.settings, alignment: e.target.value as Settings['alignment'] } }))}><option value="justify">Justified</option><option value="left">{isRtlLanguage(activeBook.metadata.language) ? 'Right aligned' : 'Left aligned'}</option></select></Field><Field label={`Line spacing · ${activeBook.settings.line_height.toFixed(2)}`}><input type="range" min="1.2" max="2" step="0.05" value={activeBook.settings.line_height} onChange={e => updateDraft(b => ({ ...b, settings: { ...b.settings, line_height: Number(e.target.value) } }))}/></Field></>}</div><div className="form-footer"><span>{dirty ? 'Your changes are not saved yet.' : 'All changes saved.'}</span><button className="button primary" disabled={!dirty || isBusy} onClick={() => void save()}><Save size={16}/>Save book details</button></div></section><BookCoverPanel key={activeBook.id} book={activeBook} disabled={isBusy} onSelect={updateCover} onUpload={uploadCover} onReset={() => updateCover()}/></div>}
          {tab === 'settings' && <div className="settings-layout"><section className="form-panel"><div className="section-heading"><div><h2>Conversion settings</h2><p>Automatic works for most books. Rebuild only when you need a different result.</p></div></div>
            {!fixed && chapters.length > 0 && <PreviewChanges key={activeBook.id + activeBook.updated_at}
              book={activeBook} page={sourcePage} disabled={isBusy}
              hint={dirty ? 'Save your edits before previewing changes.' : settingsChanged ? 'Use your saved settings to compare the current edition.' : ''}
              onApplied={(next, pages) => {
                editionPosition(activeBook);
                acceptBook(next); setFindTarget(undefined); setSourceJump(null);
                if (pages.includes(sourcePage)) {
                  const index = sourceChapter(next.chapters || [], sourcePage);
                  setChapterIndex(index < 0 ? savedChapter(next) : index);
                  setSourceJump({bookId:next.id, page:sourcePage, request:Date.now()});
                }
                setTab('preview'); setToast('Selected changes applied. Downloads checked.');
                void refreshLibrary();
              }}/>}
            <div className="mode-options">{([{ value: 'auto', icon: WandSparkles, title: 'Intelligent balance', tag: 'RECOMMENDED', description: 'Reflow text and preserve difficult pages as images when needed.' }, { value: 'reflow', icon: Type, title: 'Reflow the text', description: 'Adjustable text for novels and simple books. Review complex layouts.' }, { value: 'facsimile', icon: FileText, title: 'Preserve every page', description: 'Keep the original appearance as page images. Text size won’t reflow.' }] as const).map(m => <button key={m.value} className={`mode-option ${settings.mode === m.value ? 'selected' : ''}`} onClick={() => updateSettings({ mode: m.value })}><div className="mode-icon"><m.icon size={22}/></div><span><strong>{m.title} {'tag' in m && <small>{m.tag}</small>}</strong><span>{m.description}</span></span><div className="radio-dot">{settings.mode === m.value && <div/>}</div></button>)}</div>
            <h3 className="subheading">Clean up the pages</h3><div className="toggle-list">{([{ key: 'remove_headers', title: 'Remove repeating headers & page numbers', hint: 'Detect repeated text in page margins.' }, { key: 'dehyphenate', title: 'Reconnect words split across lines', hint: 'Join words broken by line-end hyphens.' }, { key: 'detect_chapters', title: 'Find chapters automatically', hint: 'Use PDF bookmarks and detected headings.' }, { key: 'include_images', title: 'Keep illustrations', hint: 'Include extracted images with the text.' }] as const).map(t => <label className="toggle-row" key={t.key}><span><strong>{t.title}</strong><small>{t.hint}</small></span><input type="checkbox" className="switch" checked={settings[t.key]} onChange={e => updateSettings({ [t.key]: e.target.checked })}/></label>)}</div>
            <h3 className="subheading">Scans & text recognition</h3>
            <div className="two-columns">
              <Field label="OCR mode">
                <select value={settings.ocr} onChange={e => updateSettings({ ocr: e.target.value as Settings['ocr'] })}>
                  <option value="auto">Automatic · when text is missing</option>
                  <option value="always">Always recognize text</option>
                  <option value="off">Off</option>
                </select>
              </Field>
              <RecognitionLanguage health={health} value={settings.ocr_language} onChange={ocr_language => updateSettings({ ocr_language })}/>
            </div>
            {health && !health.ocr && <p className="inline-note"><AlertCircle size={16}/>OCR is unavailable. Scanned pages will be kept as images.</p>}
            <h3 className="subheading">Choose your pages</h3><div className="three-columns"><Field label="First page"><input type="number" min={1} value={settings.start_page} onChange={e => updateSettings({ start_page: Number(e.target.value) || 1 })}/></Field><Field label="Last page" hint="Leave empty for all remaining pages."><input type="number" min={settings.start_page} placeholder="Last page" value={settings.end_page || ''} onChange={e => updateSettings({ end_page: e.target.value ? Number(e.target.value) : null })}/></Field><Field label="Cover page" hint={activeBook.cover?.source === 'openlibrary' ? 'Used when you restore the PDF cover. Your online cover stays selected during rebuilding.' : 'Leave empty for no cover.'}><input type="number" min={1} placeholder="No cover" value={settings.cover_page || ''} onChange={e => updateSettings({ cover_page: e.target.value ? Number(e.target.value) : null })}/></Field></div><div className="form-footer"><span>The previous edition stays available for one undo.</span><button className="button primary" disabled={isBusy} onClick={() => void reprocess()}><RotateCcw size={16}/>{settingsChanged ? 'Apply & rebuild book' : 'Rebuild book'}</button></div>
          </section><aside className="settings-aside"><div className="tip-card"><ScanText size={26} strokeWidth={1.3}/><h3>Check before you export.</h3><p>PDF layouts do not always convert neatly.</p><p>Compare with the PDF. Check chapter breaks, reading order, and any flagged pages.</p><button className="text-button" onClick={() => { setTab('preview'); setPreview('compare'); }}>Compare with your PDF<ArrowRight size={15}/></button></div><div className="engine-status"><span className="eyebrow">YOUR LOCAL TOOLKIT</span><p><Check size={16}/>PDF extraction</p><p>{health?.ocr ? <Check size={16}/> : <AlertCircle size={16}/>}Scan recognition {health?.ocr ? 'ready' : 'unavailable'}</p><p>{health?.kepubify ? <Check size={16}/> : <AlertCircle size={16}/>}KEPUB conversion {health?.kepubify ? 'ready' : 'unavailable'}</p><p>{health?.epubcheck ? <Check size={16}/> : <AlertCircle size={16}/>}EPUBCheck {health?.epubcheck ? 'ready' : 'unavailable'}</p></div><a className="text-button source-link" href={`/api/books/${activeBook.id}/source`} target="_blank" rel="noreferrer"><ExternalLink size={15}/>Open original PDF</a></aside></div>}
        </>}
      </div>}
    </main>
    {toast && <div role="status" className="toast"><Check size={18}/>{toast}<IconButton label="Dismiss notification" onClick={() => setToast('')}><X size={15}/></IconButton></div>}
    {exportOpen && book && !busyBook(book) && <Modal title={exportsPassed && book.exports?.epub && book.exports?.kepub ? 'Ready for your e-reader' : 'Export book'} onClose={() => setExportOpen(false)}><p className="modal-intro">Choose a format your {deviceName} supports, then download.</p><div className="export-choices">{[{ value: 'kepub', title: 'KEPUB', hint: 'For devices that support KEPUB', icon: Tablet }, { value: 'epub', title: 'EPUB', hint: 'Widely supported', icon: BookOpen }, { value: 'both', title: 'The complete pair', hint: 'Both files, ready for your library', icon: Library }].map(o => <label key={o.value} className={`export-choice ${exportFormat === o.value ? 'selected' : ''}`}><input type="radio" name="format" value={o.value} checked={exportFormat === o.value} disabled={isBusy || (o.value !== 'epub' && !health?.kepubify)} onChange={() => setExportFormat(o.value)}/><o.icon size={22}/><span><strong>{o.title}</strong><small>{o.hint}</small></span>{exportFormat === o.value && <Check size={18}/>}</label>)}</div>{!health?.kepubify && <p className="inline-note">KEPUB conversion is not installed. Standard EPUB is available.</p>}{dirty && <p className="inline-note"><Save size={15}/>Your current edits will be saved before exporting.</p>}<button className="button primary full-width" disabled={isBusy || (exportFormat !== 'epub' && !health?.kepubify)} onClick={() => void exportBook()}><WandSparkles size={17}/>Make my ebook{exportFormat === 'both' ? 's' : ''}<ArrowRight size={17}/></button>
      {book.error && <p role="alert" className="inline-note"><AlertCircle size={16}/>{book.error}</p>}{book.validation?.status === 'failed' && !book.exports?.epub && !book.exports?.kepub && <div className="validation-details"><strong>Validation report</strong><pre>{book.validation.messages.join('\n')}</pre></div>}
      {!dirty && !isBusy && (book.exports?.epub || book.exports?.kepub) && <div className="download-section">
        <div className="download-title"><ArrowDownToLine size={18}/><strong>Available downloads</strong></div>
        {book.exports.epub && <a className="download-link" href={book.exports.epub} download><BookOpen size={18}/><span>Download EPUB<small>Standard ebook</small></span><ArrowDownToLine size={18}/></a>}
        {book.exports.kepub && <a className="download-link" href={book.exports.kepub} download><Tablet size={18}/><span>Download KEPUB<small>KEPUB · .kepub.epub</small></span><ArrowDownToLine size={18}/></a>}
        {exportsPassed && <div className="validation-note"><ShieldCheck size={16}/>{book.validation.engine} checks passed.</div>}
        {book.validation?.status === 'failed' && <div className="validation-note"><AlertCircle size={16}/>Validation found issues.{book.validation.messages.length > 0 && ' Review the report below.'}</div>}
        {(!book.validation || book.validation.status === 'not_run') && <div className="validation-note"><AlertCircle size={16}/>Full EPUB validation has not run.</div>}
        {exportsPassed && <ExportCheck book={book}/>}
        {book.validation?.messages?.length > 0 && <details className="validation-details"><summary>View validation report</summary><pre>{book.validation.messages.join('\n')}</pre></details>}
        <p className="transfer-note">If your {deviceName} supports USB transfers, copy the file to the device and safely eject it. Keep the <code>.kepub.epub</code> extension for KEPUB.</p>
      </div>}
    </Modal>}
    {guideOpen && <Modal title="A small guide to a good ebook." onClose={() => setGuideOpen(false)}><div className="guide-steps"><div><span>01</span><section><h3>Start with your PDF</h3><p>Import a textbook, scanned document, or illustrated PDF. Automatic mode reflows readable text and preserves difficult pages when needed.</p></section></div><div><span>02</span><section><h3>Give it an editorial eye</h3><p>Compare the reading preview with the PDF. Correct text and chapter names, set your author and language, and review conversion notes. Scans, tables, mathematics, and footnotes need particular care.</p></section></div><div><span>03</span><section><h3>Make it feel like a book</h3><p>Choose a PDF cover page or find a cover online, then set paragraph style and line spacing. Reflowed text adapts to your {deviceName}’s font settings. Page images keep the original layout at a fixed text size.</p></section></div><div><span>04</span><section><h3>Take it to your {deviceName}</h3><p>Export EPUB for broad support, or KEPUB for devices that support it. Follow your {deviceName}’s transfer instructions, then check a few chapters on the device before settling in.</p></section></div></div><div className="guide-note"><LockKeyhole size={19}/><p>Your PDF stays on this device. If you search for a cover, Open Library or Google Images receives the title and author you enter.</p></div></Modal>}
  </div>;
}

function Workflow({ stage }: { stage: 1 | 2 | 3 }) {
  return <ol className="workflow" aria-label="Bookmaking steps">{['Import', 'Review', 'Export'].map((label, i) => <li key={label} className={i + 1 === stage ? 'current' : i + 1 < stage ? 'complete' : ''} aria-current={i + 1 === stage ? 'step' : undefined}><span>{i + 1 < stage ? <Check size={13}/> : i + 1}</span><strong>{label}</strong>{i < 2 && <ChevronRight size={13}/>}</li>)}</ol>;
}
function SourceImage({ src, page, id }: { src: string; page: number; id: string }) {
  const [failed, setFailed] = useState(false);
  return failed ? <div className="source-unavailable"><FileText size={25}/><p>This page preview is unavailable.</p><a href={`/api/books/${id}/source#page=${page}`} target="_blank" rel="noreferrer">Open the original PDF<ExternalLink size={14}/></a></div> : <a className="source-sheet" href={`/api/books/${id}/source#page=${page}`} target="_blank" rel="noreferrer" title="Open the PDF at this page">
    <img src={src} alt={`Original PDF page ${page}`} onError={() => setFailed(true)}/>
  </a>;
}
