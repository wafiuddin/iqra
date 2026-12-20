import { useEffect, useRef, useState, type ReactNode } from 'react';
import { AlertCircle, ArrowRight, BookImage, Check, ExternalLink, FileSearch, Globe2, ImageOff, LoaderCircle, LockKeyhole, RotateCcw, Search, Upload, X } from 'lucide-react';
import { api } from './api';
import type { Book, CoverCandidate, DetectedField, MetadataDetection, MetadataScan } from './types';

function sourceLabel(field: DetectedField) {
  const names = { pdf_metadata: 'Embedded PDF details', page_text: 'Printed text', ocr: 'Recognized scan text', filename: 'Filename fallback', none: 'Not found' };
  return `${names[field.source]}${field.page ? ` · page ${field.page}` : ''}`;
}

function contributorCredit(field?: DetectedField) {
  return field?.role === 'editor' || field?.role === 'compiler' ? field.role : undefined;
}

function NameChoices({ field, printed, current, disabled, choose }: {
  field: DetectedField; printed: string; current: string; disabled: boolean; choose: (name: string) => void;
}) {
  return <div className="detected-field">
    <div className="detected-field-label"><span>AUTHOR</span><small className="detection-review">Check name</small></div>
    <strong dir="auto">{printed}</strong>
    <p>{sourceLabel(field)} · {field.confidence} confidence in the byline</p>
    <p>“Oleh” can mean “by” or be a first name. Choose the name for your book.</p>
    <div className="byline-choices" role="group" aria-label="Choose author">
      {[field.value, printed].map(name => <button key={name} type="button" disabled={disabled}
        aria-pressed={current === name} onClick={() => { if (current !== name) choose(name); }}>
        <bdi>{name}</bdi>
        {current === name ? <Check size={16} aria-hidden="true"/> : <ArrowRight size={15} aria-hidden="true"/>}
      </button>)}
    </div>
  </div>;
}

export function MetadataDiscovery({ book, disabled, onApply }: { book: Book; disabled: boolean; onApply: (field: 'title' | 'author', value: string) => void }) {
  const [suggestions, setSuggestions] = useState<MetadataDetection | undefined>(book.metadata_detection);
  const [scan, setScan] = useState<MetadataScan | null>(null);
  const [error, setError] = useState('');
  const requests = useRef(new Set<AbortController>());
  const pollTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const generation = useRef(0);
  const mounted = useRef(true);
  const pending = scan?.status === 'queued' || scan?.status === 'processing';

  function acceptScan(next: MetadataScan) {
    setScan(next);
    if (next.status === 'ready') {
      setSuggestions(next.result);
      setError(next.result ? '' : 'The metadata search finished without a result. Try again.');
    } else if (next.status === 'error') {
      setError(next.error || 'The metadata search stopped. You can try again.');
    } else {
      setError('');
      if (next.status === 'queued' || next.status === 'processing') {
        setSuggestions(undefined);
        pollTimer.current = setTimeout(() => void readScan(false), 1200);
      }
    }
  }
  async function readScan(initial: boolean) {
    const token = generation.current;
    const controller = new AbortController(); requests.current.add(controller);
    try {
      const next = await api<MetadataScan>(`/books/${book.id}/metadata-scan`, { signal: controller.signal });
      if (mounted.current && !controller.signal.aborted && token === generation.current) acceptScan(next);
    } catch (e) {
      if (mounted.current && !controller.signal.aborted && token === generation.current && !initial) {
        setError(`Could not check progress. Retrying… ${(e as Error).message}`);
        pollTimer.current = setTimeout(() => void readScan(false), 2500);
      }
    } finally { requests.current.delete(controller); }
  }
  useEffect(() => {
    mounted.current = true;
    void readScan(true);
    return () => {
      mounted.current = false;
      generation.current += 1;
      clearTimeout(pollTimer.current);
      requests.current.forEach(controller => controller.abort());
      requests.current.clear();
    };
    // Each book gets its own keyed component. Restore an existing background scan
    // without restarting it when the user returns to this tab.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [book.id]);
  async function detect() {
    if (pending || disabled) return;
    generation.current += 1;
    const token = generation.current;
    clearTimeout(pollTimer.current);
    requests.current.forEach(controller => controller.abort());
    requests.current.clear();
    const controller = new AbortController(); requests.current.add(controller);
    setSuggestions(undefined); setError('');
    setScan({ status: 'queued', stage: 'Starting metadata search', progress: 0, pages_scanned: 0, total_pages: book.stats.total_pages || book.stats.pages });
    try {
      const next = await api<MetadataScan>(`/books/${book.id}/metadata-scan`, { method: 'POST', signal: controller.signal });
      if (mounted.current && !controller.signal.aborted && token === generation.current) acceptScan(next);
    } catch (e) {
      if (mounted.current && !controller.signal.aborted && token === generation.current) {
        setScan(null); setError((e as Error).message);
      }
    } finally { requests.current.delete(controller); }
  }
  const scanProgress = Math.min(100, Math.max(0, scan?.progress || 0));
  const search = suggestions?.search;
  const credit = contributorCredit(suggestions?.author);
  const found = suggestions?.author.ambiguous_name ? 'Title found. Check the author name.'
    : credit ? `Title and ${credit} credit found.` : 'Title and author found.';
  const endMessage = search?.stop_reason === 'found' ? found : search?.stop_reason === 'end' ? 'Reached the end of the PDF.' : 'Search stopped before reaching the end.';
  return <section className="metadata-discovery" aria-label="PDF title and author detection">
    <div className="discovery-heading"><div><FileSearch size={20}/><span><strong>Title & author</strong><small>Detected from your PDF. Apply the details you want.</small></span></div><button className="button secondary small" disabled={disabled || pending} onClick={() => void detect()}>{pending ? <LoaderCircle size={15} className="spin"/> : <FileSearch size={15}/>}Detect from PDF</button></div>
    {pending && scan && <div className="metadata-scan-progress" role="status" aria-live="polite"><div><LoaderCircle size={17} className="spin"/><strong>{scan.stage || 'Looking for the title and author…'}</strong></div><p>Checked {scan.pages_scanned || 0} of {scan.total_pages || book.stats.total_pages || book.stats.pages} pages</p><div className="metadata-progress-track" role="progressbar" aria-label="Metadata search progress" aria-valuemin={0} aria-valuemax={100} aria-valuenow={scanProgress}><span style={{ width: `${Math.max(2, scanProgress)}%` }}/></div><small>Checks later pages until both details are found. You can leave this tab while it runs.</small></div>}
    {error && <p className="discovery-error" role="alert"><AlertCircle size={15}/>{error}</p>}
    {scan?.status === 'error' && scan.total_pages > 0 && <p className="discovery-hint">Search stopped after checking {scan.pages_scanned || 0} of {scan.total_pages} pages.</p>}
    {suggestions ? <div className="detected-fields">{(['title', 'author'] as const).map(name => {
      const field = suggestions[name];
      const matches = !!field.value && field.value === book.metadata[name];
      const role = name === 'author' ? contributorCredit(field) : undefined;
      if (name === 'author' && !role && field.ambiguous_name && field.value && field.evidence && field.evidence !== field.value) {
        return <NameChoices key={name} field={field} printed={field.evidence} current={book.metadata.author}
          disabled={disabled || pending} choose={value => onApply('author', value)}/>;
      }
      return <div className="detected-field" key={name}><div className="detected-field-label"><span>{name === 'title' ? 'TITLE' : role ? `${role.toUpperCase()} CREDIT` : 'AUTHOR'}</span>{field.value && <small className={field.confidence === 'low' ? 'detection-review' : ''}>{field.confidence === 'high' ? 'Strong signal' : field.confidence === 'medium' ? 'Suggested' : 'Please check'}</small>}</div><strong>{field.value || 'No reliable suggestion'}</strong><p>{sourceLabel(field)}</p>{role && <p className="editor-credit-note">Credited as {role}. Applying this fills the Author field.</p>}{field.evidence && <details className="detection-evidence"><summary>View source text</summary><p>{field.evidence}</p></details>}{field.value && (matches ? <span className="detection-current"><Check size={13}/>Matches current {name}</span> : <button className="text-button" disabled={disabled || pending} onClick={() => onApply(name, field.value)}>{role ? `Use ${role} credit` : `Use detected ${name}`}<ArrowRight size={13}/></button>)}</div>;
    })}</div> : !pending && <p className="discovery-hint">Find the title and author in your PDF, including later pages.</p>}
    {search && <div className={`metadata-search-summary ${!search.complete ? 'incomplete' : ''}`}><p>Checked {search.pages_scanned} of {search.total_pages} pages. {endMessage}</p>{search.message && <small>{search.message}</small>}</div>}
    {suggestions && <p className="discovery-hint">Applying a suggestion updates your draft. Save when you’re ready.</p>}
  </section>;
}

function SourceLink({ href, children }: { href?: string; children: ReactNode }) {
  let safe = false;
  try { const url = new URL(href || ''); safe = url.protocol === 'https:' && url.hostname === 'openlibrary.org' && !url.username && !url.password; } catch { /* No source link. */ }
  return safe ? <a href={href} target="_blank" rel="noreferrer" className="cover-source-link">{children}<ExternalLink size={12}/></a> : null;
}

type CoverActions = { onSelect: (id: number | string) => Promise<void>; onReset: () => Promise<void>; onUpload?: (file: File) => Promise<void> };

export function BookCoverPanel({ book, disabled, onSelect, onReset, onUpload }: { book: Book; disabled: boolean } & CoverActions) {
  const [open, setOpen] = useState(false);
  const [error, setError] = useState('');
  const [resetting, setResetting] = useState(false);
  const mounted = useRef(true);
  const resetLock = useRef(false);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const custom = !!book.cover && !['pdf', 'none'].includes(book.cover.source);
  const hasCover = book.cover?.source !== 'none' && (custom || book.settings.cover_page !== null);
  const source = book.cover?.source === 'openlibrary' ? 'Open Library' : '';
  async function reset() {
    if (disabled || resetLock.current) return;
    resetLock.current = true; setResetting(true); setError('');
    try { await onReset(); }
    catch (e) { if (mounted.current) setError((e as Error).message); }
    finally { resetLock.current = false; if (mounted.current) setResetting(false); }
  }
  return <aside className="details-aside cover-details-panel">
    <div className="cover-preview-group"><div className="detail-cover">{hasCover ? <CurrentCover key={`${book.id}-${book.updated_at}`} src={`/api/books/${book.id}/assets/cover.jpg?v=${encodeURIComponent(book.updated_at)}`} title={book.metadata.title}/> : <div className="current-cover-empty"><BookImage size={32}/><span>No cover yet</span></div>}</div><div className="cover-caption"><span>YOUR COVER</span><p>{source ? `From ${source}` : book.cover?.source === 'upload' ? 'Your uploaded image' : custom ? 'Saved cover' : book.settings.cover_page ? `PDF page ${book.settings.cover_page}` : 'Pick a cover for your bookshelf.'}</p>{source && <SourceLink href={book.cover?.source_url}>Book record</SourceLink>}</div></div>
    <div className="cover-discovery-actions"><button className="button secondary full-width" disabled={disabled} onClick={() => setOpen(true)}><BookImage size={16}/>Choose a cover</button>{custom && <button className="text-button reset-cover" disabled={disabled || resetting} onClick={() => void reset()}>{resetting ? <LoaderCircle size={14} className="spin"/> : <RotateCcw size={14}/>}Restore PDF cover</button>}{error && <p role="alert" className="discovery-error"><AlertCircle size={15}/>{error}</p>}<p>Search book covers or add your own image.</p></div>
    <div className="local-note"><LockKeyhole size={18}/><div><strong>Your PDF stays on this device</strong><p>Only your title and author are sent when you search online.</p></div></div>
    {open && <CoverSearch key={book.id} book={book} disabled={disabled} onSelect={onSelect} onUpload={onUpload} onClose={() => setOpen(false)}/>}
  </aside>;
}

function CurrentCover({ src, title }: { src: string; title: string }) {
  const [failed, setFailed] = useState(false);
  return failed ? <div className="current-cover-empty"><ImageOff size={30}/><span>Cover preview unavailable</span></div> : <img src={src} alt={`Cover of ${title}`} onError={() => setFailed(true)}/>;
}

function candidateKey(candidate: CoverCandidate) { return candidate.candidate_id || candidate.cover_id || ''; }

function CoverSearch({ book, disabled, onSelect, onUpload, onClose }: { book: Book; disabled: boolean; onSelect: CoverActions['onSelect']; onUpload?: CoverActions['onUpload']; onClose: () => void }) {
  const [title, setTitle] = useState(book.metadata.title);
  const [author, setAuthor] = useState(book.metadata.author);
  const [results, setResults] = useState<CoverCandidate[]>([]);
  const [searched, setSearched] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [searching, setSearching] = useState(false);
  const [choosing, setChoosing] = useState<number | string | null>(null);
  const requestRef = useRef<AbortController | null>(null);
  const operation = useRef(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const mounted = useRef(true);
  const busy = searching || choosing !== null || disabled;
  const googleImages = `https://www.google.com/search?tbm=isch&q=${encodeURIComponent([title.trim(), author.trim(), 'book cover'].filter(Boolean).join(' '))}`;
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; requestRef.current?.abort(); }; }, []);
  async function search(event: React.FormEvent) {
    event.preventDefault(); if (busy || operation.current || !title.trim()) return;
    operation.current = true;
    const controller = new AbortController(); requestRef.current = controller;
    setSearching(true); setError(''); setResults([]); setSearched(false); setMessage('');
    try {
      const response = await api<{ provider: string; candidates: CoverCandidate[]; message?: string }>(`/books/${book.id}/cover-search`, { method: 'POST', body: JSON.stringify({ title: title.trim(), author: author.trim() }), signal: controller.signal });
      if (mounted.current && !controller.signal.aborted) { setResults(response.candidates); setSearched(true); setMessage(response.message || ''); }
    } catch (e) { if (mounted.current && !controller.signal.aborted) setError((e as Error).message); }
    finally { operation.current = false; if (mounted.current && !controller.signal.aborted) setSearching(false); }
  }
  async function select(candidate: CoverCandidate) {
    if (busy || operation.current || !candidateKey(candidate)) return;
    operation.current = true; setChoosing(candidateKey(candidate)); setError('');
    try { await onSelect(candidateKey(candidate)); if (mounted.current) onClose(); }
    catch (e) { if (mounted.current) setError((e as Error).message); }
    finally { operation.current = false; if (mounted.current) setChoosing(null); }
  }
  async function upload(file?: File) {
    if (!file || !onUpload || busy || operation.current) return;
    if (file.size > 8 * 1024 * 1024) { setError('Choose an image smaller than 8 MB.'); return; }
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) { setError('Choose a JPG, PNG, or WebP image.'); return; }
    operation.current = true; setChoosing('upload'); setError('');
    try { await onUpload(file); if (mounted.current) onClose(); }
    catch (e) { if (mounted.current) setError((e as Error).message); }
    finally { operation.current = false; if (mounted.current) setChoosing(null); }
  }
  return <DiscoveryDialog title="Choose a cover" onClose={onClose}>
    <p className="modal-intro">Find your edition. Or give it a cover of your own.</p>
    <form className="cover-search-form" onSubmit={event => void search(event)}><div className="cover-query-fields"><label className="field"><span>Search title</span><input value={title} maxLength={500} disabled={busy} onChange={e => setTitle(e.target.value)} required/></label><label className="field"><span>Search author</span><input value={author} maxLength={500} disabled={busy} onChange={e => setAuthor(e.target.value)} placeholder="Optional"/></label></div><div className="cover-search-footer"><p><LockKeyhole size={14}/>Searches Open Library. Your PDF stays here.</p><button className="button primary small" type="submit" disabled={busy || !title.trim()}>{searching ? <LoaderCircle size={16} className="spin"/> : <Search size={16}/>}Search covers</button></div></form>
    <div className="cover-alternatives"><a className="button secondary small" href={googleImages} target="_blank" rel="noreferrer"><Globe2 size={15}/>Google Images<ExternalLink size={13}/></a>{onUpload && <><button className="button secondary small" disabled={busy} onClick={() => fileInput.current?.click()}>{choosing === 'upload' ? <LoaderCircle size={15} className="spin"/> : <Upload size={15}/>}Upload cover</button><input ref={fileInput} type="file" hidden accept="image/jpeg,image/png,image/webp" aria-label="Cover image file" onChange={event => { const file = event.target.files?.[0]; event.target.value = ''; void upload(file); }}/></>}<p>{onUpload ? 'Found one on Google? Save the image, then upload it here. JPG, PNG or WebP · up to 8 MB.' : 'Google Images opens in a new tab.'}</p></div>
    {error && <div className="discovery-error cover-search-error" role="alert"><AlertCircle size={17}/><span>{error}</span></div>}
    {searching ? <div className="cover-search-state" role="status"><LoaderCircle size={27} className="spin"/><h3>Finding covers…</h3><p>Checking Open Library.</p></div> : !searched ? <div className="cover-search-state"><BookImage size={32} strokeWidth={1.3}/><h3>A cover for your next read</h3><p>Search with the title and author above.</p></div> : results.length === 0 ? <div className="cover-search-state" role="status"><Search size={29}/><h3>No covers found</h3><p>{message || 'Try a shorter title, search Google Images, or upload a cover.'}</p></div> : <><div className="cover-results-heading"><strong>{results.length} cover {results.length === 1 ? 'suggestion' : 'suggestions'}</strong><span>Choose the edition you want.</span></div>{message && <p className="cover-result-note">{message}</p>}<div className="cover-results">{results.map(candidate => <CandidateCard key={candidateKey(candidate)} candidate={candidate} selected={book.cover?.candidate_id ? book.cover.candidate_id === candidateKey(candidate) : candidate.cover_id !== undefined && book.cover?.source === 'openlibrary' && book.cover?.cover_id === candidate.cover_id} busy={busy} choosing={choosing === candidateKey(candidate)} onChoose={() => void select(candidate)}/>)}</div></>}
    <div className="cover-credit"><span>Covers from <a href="https://openlibrary.org" target="_blank" rel="noreferrer">Open Library<ExternalLink size={11}/></a></span><span>Your cover is saved locally and included in your ebook.</span></div>
  </DiscoveryDialog>;
}

function CandidateCard({ candidate, selected, busy, choosing, onChoose }: { candidate: CoverCandidate; selected: boolean; busy: boolean; choosing: boolean; onChoose: () => void }) {
  const [failed, setFailed] = useState(false);
  const localThumbnail = candidate.thumbnail_url.startsWith('/api/') ? candidate.thumbnail_url : '';
  return <article className={`cover-candidate ${selected ? 'current' : ''}`}><div className="candidate-art">{failed || !localThumbnail ? <div className="candidate-missing"><ImageOff size={26}/><span>Preview unavailable</span></div> : <img src={localThumbnail} alt={`${candidate.title} cover suggestion`} onError={() => setFailed(true)}/>}{selected && <span className="candidate-current"><Check size={12}/>Current cover</span>}</div><div className="candidate-details"><span className="candidate-provider">{candidate.provider || 'Open Library'}</span><h3>{candidate.title}</h3><p>{candidate.author || 'Author not listed'}</p><small>{candidate.year ? `Published ${candidate.year}` : 'Year not listed'}</small><SourceLink href={candidate.source_url}>Book record</SourceLink></div><button className="button secondary small full-width" disabled={busy || selected || failed || !localThumbnail} onClick={onChoose}>{choosing ? <LoaderCircle className="spin" size={14}/> : selected ? <Check size={14}/> : <BookImage size={14}/>} {choosing ? 'Saving…' : selected ? 'Selected' : 'Use this cover'}</button></article>;
}

function DiscoveryDialog({ title, children, onClose }: { title: string; children: ReactNode; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const close = useRef(onClose); close.current = onClose;
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    const overflow = document.body.style.overflow; document.body.style.overflow = 'hidden';
    ref.current?.querySelector<HTMLInputElement>('input')?.focus();
    const handle = (event: KeyboardEvent) => {
      if (event.key === 'Escape') close.current();
      if (event.key === 'Tab') {
        const targets = Array.from(ref.current?.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled):not([type="file"]), a[href]') || []);
        const first = targets[0], last = targets[targets.length - 1];
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
      }
    };
    document.addEventListener('keydown', handle);
    return () => { document.body.style.overflow = overflow; document.removeEventListener('keydown', handle); if (previous?.isConnected) previous.focus(); };
  }, []);
  return <div className="modal-backdrop" onMouseDown={event => { if (event.target === event.currentTarget) onClose(); }}><div className="modal discovery-modal" ref={ref} role="dialog" aria-modal="true" aria-label={title}><div className="modal-top"><span className="eyebrow"><Globe2 size={13}/>YOUR BOOK, YOUR COVER</span><button className="icon-button" aria-label="Close cover search" onClick={onClose}><X size={20}/></button></div><h2>{title}</h2>{children}</div></div>;
}
