import { useEffect, useRef, useState } from 'react';
import {
  ArrowDownToLine, ArrowRight, ArrowUpDown, BookHeart, BookOpen, BookOpenText, ChevronDown,
  CircleHelp, Dices, Ellipsis, FolderCog, Heart, LayoutGrid, Library, List, LoaderCircle, Moon,
  Search, SearchX, ShieldCheck, Sparkles, Sun, Trash2, Upload, X,
} from 'lucide-react';
import IqraLogo from './IqraLogo';
import LibraryScene from './LibraryScene';
import LibraryTools from './LibraryTools';
import Modal from './Modal';
import { busyBook, type Book } from './types';

export type Shelf = 'all' | 'favorites' | 'samples';
type ShelfNav = { shelf: Shelf; onChange: (shelf: Shelf) => void; onGuide: () => void };
type Props = {
  shelf: Shelf;
  books: Book[];
  action: string;
  onShelf: (shelf: Shelf) => void;
  onChoose: () => void;
  onUpload: (files: FileList) => void;
  queue: React.ReactNode;
  onOpen: (id: string) => void;
  onSample: (id: string) => void;
  onDelete: (book: Book) => void;
  onRestored: (book: Book) => void;
};

type Sample = { id: string; title: string; description: string; cover: string; format?: string; detail?: string; lang?: string };
const samples: Sample[] = [
  { id: 'moon', title: 'The Moonlight Post Office', description: 'A squirrel, a lost letter and a delivery to the moon.', cover: new URL('./brand/samples/moon.svg', import.meta.url).href },
  { id: 'tide', title: 'The Pocket Ocean', description: 'A tiny boat in Lina’s pocket needs a lighthouse to guide it home.', cover: new URL('./brand/samples/tide.svg', import.meta.url).href },
  { id: 'cloud', title: 'A Map of the Clouds', description: 'Nora and her grandfather chase a missing mountain by balloon.', cover: new URL('./brand/samples/cloud.svg', import.meta.url).href },
  { id: 'garden', title: 'The Midnight Garden', description: 'At midnight, a cat takes Sami to hear the flowers sing.', cover: new URL('./brand/samples/garden.svg', import.meta.url).href },
  { id: 'arabic', title: 'بستان الغيوم', lang: 'ar', format: 'Arabic', description: 'The Orchard of Clouds · Zahra grows a rain cloud on her rooftop.', cover: new URL('./brand/samples/arabic.jpg', import.meta.url).href },
  { id: 'jawi', title: 'ڤراهو کچيل ميرا', lang: 'ms-Arab', format: 'Malay · Jawi', description: 'Perahu Kecil Mira · Fireflies guide a paper boat across the river.', cover: new URL('./brand/samples/jawi.jpg', import.meta.url).href },
  { id: 'comic', title: 'Bolt and the Last Star', format: 'Comic', detail: 'Color', description: 'A little robot chases a runaway star across the night sky.', cover: new URL('./brand/samples/comic.jpg', import.meta.url).href },
  { id: 'manga', title: 'The Paper Crane', format: 'Manga', detail: 'Right to left', description: 'A fox follows a paper bird through a moonlit storm.', cover: new URL('./brand/samples/manga.jpg', import.meta.url).href },
];

export const formatOf = (id?: string) => samples.find(sample => sample.id === id)?.format;
type Selection = Book | Sample;
const titleOf = (item: Selection) => 'metadata' in item ? item.metadata.title || item.filename : item.title;

function load(key: string) {
  try { return JSON.parse(localStorage.getItem('iqra-' + key) || 'null'); }
  catch { return null; }
}
function store(key: string, value: unknown) {
  try { localStorage.setItem('iqra-' + key, JSON.stringify(value)); }
  catch { /* Preferences remain usable for this session with storage blocked. */ }
}

export function LibraryNav({ shelf, onChange, onGuide }: ShelfNav) {
  return <>
    <nav className="shelf-tabs breadcrumb" aria-label="Main navigation">
      {([['all', Library, 'Your library'], ['favorites', Heart, 'Favorites'], ['samples', BookOpenText, 'Samples']] as const).map(([id, Icon, label]) =>
        <button key={id} className={shelf === id ? 'nav-item active' : 'nav-item'} aria-current={shelf === id ? 'page' : undefined} onClick={() => onChange(id)}>
          <Icon size={17} aria-hidden/>{label}
        </button>)}
    </nav>
    <div className="shelf-help">
      <span><ShieldCheck size={16}/>Local &amp; private</span>
      <button onClick={onGuide}><CircleHelp size={17}/>How it works</button>
    </div>
  </>;
}

function Welcome({ action, onChoose, onUpload, onSample }: Pick<Props, 'action' | 'onChoose' | 'onUpload' | 'onSample'>) {
  const [dragging, setDragging] = useState(false);
  const [night, setNight] = useState(() => load('night-sky') === true);
  const switchScene = () => { store('night-sky', !night); setNight(!night); };
  const sceneLabel = night ? 'Change illustration to daylight' : 'Change illustration to moonlight';
  return <section aria-label="Import a PDF" className={`library-heading dropzone sample-invitation${night ? ' night-sky' : ''}${dragging ? ' dragging' : ''}`}
    onDragOver={event => {
      if (event.dataTransfer.types.includes('Files')) { event.preventDefault(); setDragging(true); }
    }}
    onDragLeave={event => {
      if (!(event.relatedTarget instanceof Node) || !event.currentTarget.contains(event.relatedTarget)) setDragging(false);
    }}
    onDrop={event => { event.preventDefault(); setDragging(false); if (!action) onUpload(event.dataTransfer.files); }}>
    <LibraryScene/>
    <div className="welcome-copy">
      <div className="eyebrow"><Sparkles size={16} strokeWidth={2}/>PDF to ebook</div>
      <h1>Big stories. <em>Small screens<span>.</span></em></h1>
      <p>Turn a PDF into an EPUB or KEPUB for your <span className="device-name">e-reader.</span></p>
      <div className="welcome-actions">
        <button className="button primary" disabled={!!action} onClick={onChoose}>
          {action === 'Importing PDF' ? <LoaderCircle className="spin" size={18}/> : <Upload size={18}/>}Choose a PDF
        </button>
        <button className="button sample-button" disabled={!!action} onClick={() => onSample('moon')}>
          {action === 'Preparing sample' ? <LoaderCircle className="spin" size={18}/> : <BookOpen size={18}/>}Try a sample book
        </button>
      </div>
      <span className="file-hint"><span>Drop one or more PDFs <span aria-hidden>·</span> </span>100 MB each</span>
    </div>
    <button className="scene-switch" onClick={switchScene} title={sceneLabel} aria-label={sceneLabel}>
      {night ? <Sun size={18}/> : <Moon size={17}/>}
    </button>
    {dragging && <div className="drop-message"><Upload size={32}/>Drop to import your books</div>}
  </section>;
}

function Cover({ item }: { item: Selection }) {
  const [failed, setFailed] = useState(false);
  const src = 'cover' in item && typeof item.cover === 'string' ? item.cover
    : 'metadata' in item && item.cover?.source !== 'none' && item.status !== 'processing' && item.status !== 'queued'
      ? `/api/books/${item.id}/assets/cover.jpg?v=${encodeURIComponent(item.updated_at)}` : null;
  return <span className="book-cover">
    {src && !failed ? <img src={src} alt="" loading="lazy" onError={() => setFailed(true)}/> :
      <span className="cover-placeholder"><BookOpen size={26}/><strong dir="auto">{titleOf(item)}</strong><span>✦</span></span>}
  </span>;
}

function BookActions({ book, disabled, onDelete }: { book: Book; disabled: boolean; onDelete: Props['onDelete'] }) {
  const menu = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open) return;
    function outside(e: Event) { if (!menu.current?.contains(e.target as Node)) setOpen(false); }
    document.addEventListener('pointerdown', outside);
    document.addEventListener('focusin', outside);
    return () => {
      document.removeEventListener('pointerdown', outside);
      document.removeEventListener('focusin', outside);
    };
  }, [open]);
  return <div className="book-actions" ref={menu} onKeyDown={e => {
    if (e.key === 'Escape') { setOpen(false); trigger.current?.focus(); }
  }}>
    <button aria-expanded={open} ref={trigger} className="icon-button" title="Book actions" aria-label={`Actions for ${titleOf(book)}`} onClick={() => setOpen(!open)}><Ellipsis size={20}/></button>
    {open && <div className="book-actions-panel">
      {(['epub', 'kepub'] as const).map(format => book.exports?.[format] &&
        <a key={format} href={book.exports[format]} download onClick={() => setOpen(false)}><ArrowDownToLine size={16}/>Download {format.toUpperCase()}</a>)}
      <button disabled={disabled || busyBook(book)} aria-label={`Delete ${titleOf(book)}`} onClick={() => { setOpen(false); trigger.current?.focus(); onDelete(book); }}><Trash2 size={16}/>Delete book</button>
    </div>}
  </div>;
}

function BookCard({ book, color, disabled, favorite, onFavorite, onOpen, onDelete }: {
  book: Book; color: string; disabled: boolean; favorite: boolean; onFavorite: () => void;
  onOpen: Props['onOpen']; onDelete: Props['onDelete'];
}) {
  const title = titleOf(book);
  const busy = busyBook(book);
  const problem = book.status === 'error' || !!book.error;
  const status = busy ? 'Converting' : problem ? 'Needs attention' : book.exports?.kepub ? 'KEPUB ready' : book.exports?.epub ? 'EPUB ready' : 'Review & export';
  const label = favorite ? `Remove ${title} from favorites` : `Add ${title} to favorites`;
  return <article className="book-card" data-color={color}>
    <button className="book-open" disabled={disabled} aria-label={`Open ${title}`} onClick={() => onOpen(book.id)}>
      <Cover key={book.updated_at} item={book}/>
      <span className="book-copy">
        <strong dir="auto" lang={book.metadata.language} title={title}>{title}</strong>
        <span className="book-author" dir="auto">{book.metadata.author || 'Author not set'}</span>
      </span>
      <span className="book-info">
        {!!book.stats.pages && <span>{book.stats.pages.toLocaleString()} PDF {book.stats.pages === 1 ? 'page' : 'pages'}</span>}
        <span className={`shelf-status${problem ? ' issue' : ''}`}>{busy && <LoaderCircle size={12} className="spin"/>}{status}</span>
      </span>
    </button>
    <button className="heart-button" aria-pressed={favorite} aria-label={label} title={label} onClick={onFavorite}>
      <Heart size={17} fill={favorite ? 'currentColor' : 'none'}/>
    </button>
    <BookActions book={book} disabled={disabled} onDelete={onDelete}/>
  </article>;
}

const sorts = { newest: 'Newest first', oldest: 'Oldest first', title: 'Title A–Z', author: 'Author A–Z' };
type Order = keyof typeof sorts;
function sortBy(order: Order) {
  return (a: Book, b: Book) => {
    if (order === 'title' || order === 'author') {
      const label = (book: Book) => order === 'author' ? book.metadata.author : titleOf(book);
      return label(a).localeCompare(label(b), undefined, { numeric: true, sensitivity: 'base' });
    }
    return (order === 'oldest' ? 1 : -1) * a.created_at.localeCompare(b.created_at);
  };
}

function Shelf({ shelf, action, books, onShelf, onSample, onOpen, onDelete, onRestored }: Props) {
  const [manage, setManage] = useState(false);
  const [favorites, setFavorites] = useState<string[]>(() => {
    const saved = load('favorites');
    return Array.isArray(saved) ? saved.filter(item => typeof item === 'string') : [];
  });
  const [view, setView] = useState(() => load('shelf-view') === 'list' ? 'list' : 'grid');
  const [order, setOrder] = useState<Order>(() => {
    const saved = load('shelf-sort');
    return Object.hasOwn(sorts, saved) ? saved : 'newest';
  });
  const [search, setSearch] = useState('');
  const searchBox = useRef<HTMLInputElement>(null);
  const [pick, setPick] = useState<Selection | null>(null);
  const showSamples = shelf === 'samples' || (shelf === 'all' && !books.length);
  const [category, setCategory] = useState('All');
  const visibleSamples = samples.filter(sample => {
    if (category === 'Arabic & Jawi') return sample.lang;
    if (category === 'Comics & manga') return sample.format && !sample.lang;
    return category === 'All' || !sample.format;
  });
  const heading = shelf === 'favorites' ? 'Favorites' : showSamples ? 'Sample books' : 'Your bookshelf';
  const Heading = shelf === 'all' ? 'h2' : 'h1';
  const colors = new Map(books.map((b, i) => [b.id, b.sample || samples[i % samples.length].id]));
  const collection = books.filter(b => shelf === 'all' || favorites.includes(b.id));
  const term = search.trim().toLocaleLowerCase();
  const results = collection.filter(b => [b.metadata.title, b.metadata.author, b.filename].some(value => value.toLocaleLowerCase().includes(term))).sort(sortBy(order));
  const choices: Selection[] = showSamples ? visibleSamples : results.filter(b => b.status === 'ready' && !b.error);
  function surprise() {
    const other = choices.filter(b => b.id !== pick?.id);
    if (other.length) setPick(other[Math.floor(Math.random() * other.length)]);
  }
  function toggleFavorite(id: string) {
    const next = favorites.includes(id) ? favorites.filter(item => item !== id) : [...favorites, id];
    setFavorites(next);
    store('favorites', next);
  }
  return <section className="library-section" aria-label={heading}>
    <div className="shelf-heading">
      <div className="shelf-title">
        <Heading>{heading}</Heading>
        {!showSamples && <span className="shelf-count" aria-live="polite">{results.length}</span>}
      </div>
      <div className="shelf-controls">
        {choices.length > 1 && <button className="surprise-button" disabled={!!action} onClick={surprise}><Dices size={18}/>Surprise me</button>}
        {!showSamples && !!collection.length && <>
          <div className="shelf-search"><Search size={16}/>
            <input ref={searchBox} placeholder="Find a book…" aria-label="Search your books" value={search} onChange={e => setSearch(e.target.value)}/>
            {search && <button aria-label="Clear search" onClick={() => { setSearch(''); searchBox.current?.focus(); }}><X size={16}/></button>}
          </div>
          <label className="shelf-sort"><ArrowUpDown size={15}/><select aria-label="Sort books" value={order} onChange={e => { setOrder(e.target.value as Order); store('shelf-sort', e.target.value); }}>
            {Object.entries(sorts).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
          </select><ChevronDown size={14}/></label>
          <div className="view-switch" role="group" aria-label="Display books">
            {([['grid', LayoutGrid, 'Grid view'], ['list', List, 'List view']] as const).map(([id, Icon, label]) =>
              <button key={id} aria-label={label} title={label} aria-pressed={view === id} onClick={() => { setView(id); store('shelf-view', id); }}><Icon size={17}/></button>)}
          </div>
        </>}
        <button className="manage-library" aria-label="Manage library" title="Manage library" aria-haspopup="dialog"
          disabled={!!action} onClick={() => setManage(true)}>
          <FolderCog size={18} aria-hidden/><span>Manage library</span>
        </button>
      </div>
    </div>
    {manage && <LibraryTools books={books} onClose={() => setManage(false)} onRestored={book => {
      setManage(false);
      setSearch('');
      onShelf('all');
      onRestored(book);
    }}/>}
    {showSamples ? <>
      <p className="sample-intro">Open a sample to compare the PDF with your ebook and download both formats.</p>
      <div className="sample-categories" role="group" aria-label="Sample categories">
        {['All', 'Short stories', 'Arabic & Jawi', 'Comics & manga'].map(label =>
          <button key={label} aria-pressed={category === label} onClick={() => setCategory(label)}>{label}</button>)}
      </div>
      <div className="sample-grid">{visibleSamples.map(sample =>
        <button className="sample-card" data-color={sample.id} disabled={!!action} key={sample.id} onClick={() => onSample(sample.id)}>
          <Cover item={sample}/>
          <span className="sample-format">{sample.format || 'Short story'}{sample.detail && ` · ${sample.detail}`}</span>
          <span className="book-copy"><strong dir="auto" lang={sample.lang || 'en'}>{sample.title}</strong><ArrowRight size={17}/></span>
          <span className="sample-description">{sample.description}</span>
        </button>)}</div>
    </> : results.length ?
      <div className={view === 'grid' ? 'book-grid' : 'book-list'}>{results.map(book =>
        <BookCard key={book.id} book={book} color={colors.get(book.id)!} disabled={!!action} onOpen={onOpen} onDelete={onDelete}
          favorite={favorites.includes(book.id)} onFavorite={() => toggleFavorite(book.id)}/>)}</div> :
      <div className="empty-shelf" role="status">{collection.length ? <>
        <SearchX size={30}/><h3>No matching books</h3><p>Try another title, author or filename.</p>
      </> : <>
        <BookHeart size={32}/><h3>Keep your favorite books here</h3><p>Tap the heart on a book to add it to this shelf.</p>
        <button className="text-button" onClick={() => onShelf('all')}>Browse your library<ArrowRight size={15}/></button>
      </>}</div>}
    {pick && <Modal title="Your surprise pick" kicker="FROM THE BOOKSHELF" onClose={() => setPick(null)}>
      <div className="surprise-pick" aria-live="polite" key={pick.id}>
        <Cover item={pick}/>
        <h3 dir="auto">{titleOf(pick)}</h3>
        <p dir="auto">{'metadata' in pick ? pick.metadata.author || pick.filename : pick.description}</p>
      </div>
      <div className="surprise-actions">
        <button className="button secondary" disabled={choices.length < 2} onClick={surprise}><Dices size={16}/>Pick another</button>
        <button className="button primary" disabled={!!action} onClick={() => {
          setPick(null);
          if ('metadata' in pick) onOpen(pick.id); else onSample(pick.id);
        }}>{'metadata' in pick ? 'Open book' : 'Read sample'}<ArrowRight size={16}/></button>
      </div>
    </Modal>}
  </section>;
}

export function Bookshelf(props: Props) {
  return <div className={props.books.length ? 'library-page has-books' : 'library-page'}>
    {props.shelf === 'all' && <Welcome {...props}/>}
    {props.shelf === 'all' && props.queue}
    <Shelf key={props.shelf} {...props}/>
    <footer className="library-footer"><span><IqraLogo decorative compact/>Read a little. Stay a while.</span>
      <span><ShieldCheck size={15}/>Your books stay on this device.</span>
    </footer>
  </div>;
}
