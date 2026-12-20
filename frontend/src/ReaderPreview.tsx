import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from 'react';
import { ArrowLeft, ArrowRight, Check, ChevronDown, Minus, Plus, RotateCcw, Settings2, X, ZoomIn, ZoomOut } from 'lucide-react';
import type { Block, Book } from './types';
import type { BookMatch } from './bookSearch';
import './reader.css';
import FocusReading from './FocusReading';
import { recordReading } from './readingActivity';
import Notebook, { type Place } from './Notebook';
import IqraLogo from './IqraLogo';

type Anchor = { chapterId: string; blockId: string; offset: number };
type Preferences = { fontSize: number; margin: number; lineHeight: number; font: 'serif' | 'sans-serif'; theme: 'paper' | 'sepia' | 'night' };
const initialPreferences: Preferences = { fontSize: 19, margin: 28, lineHeight: 1.6, font: 'serif', theme: 'paper' };
function readJSON(key: string) { try { return JSON.parse(localStorage.getItem(key) || 'null'); } catch { return null; } }
function remember(key: string, value: unknown) { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* Reading still works if browser storage is unavailable. */ } }
export function savedChapter(book: Book): number {
  const saved = readJSON(`iqra-reading-${book.id}`) as Anchor | null;
  return Math.max(0, book.chapters?.findIndex(c => c.id === saved?.chapterId) ?? 0);
}
export function savedSourcePage(book: Book, chapterIndex: number) {
  const saved = readJSON(`iqra-reading-${book.id}`) as Anchor | null;
  const chapter = book.chapters?.[chapterIndex];
  return chapter?.blocks.find(block => chapter.id === saved?.chapterId && block.id === saved.blockId)?.source_page
    ?? chapter?.source_page ?? book.settings.start_page ?? 1;
}
function savedPreferences(): Preferences {
  const saved = readJSON('iqra-reader-preferences') || {};
  return { fontSize: Math.max(14, Math.min(32, Number(saved.fontSize) || 19)), margin: Math.max(12, Math.min(52, Number(saved.margin) || 28)), lineHeight: Math.max(1.3, Math.min(2, Number(saved.lineHeight) || 1.6)), font: saved.font === 'sans-serif' ? 'sans-serif' : 'serif', theme: ['paper', 'sepia', 'night'].includes(saved.theme) ? saved.theme : 'paper' };
}
// A quotation may use a different script from the surrounding book.
// Ignore leading numbers and punctuation. Neutral lines inherit the book.
function passageDirection(text: string, rtl: boolean) {
  const first = text.match(/\p{L}/u)?.[0];
  if (!first) return rtl ? 'rtl' : 'ltr';
  return /[\p{Script=Arabic}\p{Script=Hebrew}\p{Script=Syriac}\p{Script=Thaana}\p{Script=Nko}\p{Script=Adlam}\p{Script=Hanifi_Rohingya}\p{Script=Mandaic}\p{Script=Samaritan}]/u.test(first) ? 'rtl' : 'ltr';
}

function textNodes(element: Element): Text[] {
  const walk = document.createTreeWalker(element, NodeFilter.SHOW_TEXT); const nodes: Text[] = [];
  for (let node = walk.nextNode(); node; node = walk.nextNode()) if (node.textContent?.length) nodes.push(node as Text);
  return nodes;
}
function markPassage(element: HTMLElement, match: BookMatch) {
  // The search uses the same UTF-16 units as DOM Range and textarea selections.
  // Preserve inline runs and the column widths used to restore reading position.
  if (typeof Highlight !== 'undefined' && CSS.highlights) {
    const range = document.createRange();
    let offset = 0;
    for (const node of textNodes(element)) {
      if (match.start >= offset && match.start < offset + node.length) range.setStart(node, match.start - offset);
      if (match.end <= offset + node.length) {
        range.setEnd(node, match.end - offset);
        CSS.highlights.set('iqra-passage', new Highlight(range));
        return () => { CSS.highlights.delete('iqra-passage'); };
      }
      offset += node.length;
    }
  }
  element.classList.add('found-passage');
  return () => element.classList.remove('found-passage');
}

function pointRange(node: Text, offset: number) {
  const range = document.createRange(); const start = Math.min(Math.max(0, offset), Math.max(0, node.length - 1));
  range.setStart(node, start); range.setEnd(node, Math.min(node.length, start + 1)); return range;
}

export function isRtlLanguage(language: string): boolean {
  const parts = language.trim().replace(/_/g, '-').toLowerCase().split('-');
  if (!/^[a-z]{2,8}$/.test(parts[0])) return false;
  // An explicit script takes precedence: Malay Jawi is ms-Arab, while a
  // romanized Arabic edition may correctly declare ar-Latn.
  let script: string | undefined;
  for (const part of parts.slice(1, 5)) {
    if (/^[a-z]{4}$/.test(part)) { script = part; break; }
    // Script subtags precede a region, variant, extension, or private-use tag.
    if (!/^[a-z]{3}$/.test(part)) break;
  }
  if (script) return ['arab', 'hebr', 'syrc', 'thaa', 'nkoo', 'adlm', 'rohg', 'samr', 'mand'].includes(script);
  return ['ar', 'ara', 'arb', 'fa', 'fas', 'per', 'he', 'heb', 'iw', 'ur', 'urd', 'ps', 'pus',
    'sd', 'snd', 'ug', 'uig', 'yi', 'yid', 'ji', 'dv', 'div', 'syr', 'ckb', 'nqo', 'ks', 'arc'].includes(parts[0]);
}

export function pageEdition(book: Book) {
  return !!book.chapters?.some(c => c.blocks.length) && book.chapters.every(chapter =>
    chapter.blocks.every(b => b.type === 'image' && !b.text && [`page-${b.source_page}.jpg`, `page-${b.source_page}-left.png`, `page-${b.source_page}-right.png`].includes(b.src ?? "")));
}

export function hasCoverSection(book: Book) {
  const first = book.chapters?.[0]?.blocks;
  return (book.chapters?.length ?? 0) > 1 &&
    (!book.cover || book.cover.source === 'pdf') && first?.length === 1 &&
    first[0].src === `page-${book.settings.cover_page}.jpg` && !first[0].text;
}

export function turnsRightToLeft(book: Book) {
  const preference = book.settings.page_direction;
  if (preference && preference !== 'auto') return preference === 'rtl';
  return book.page_progression ? book.page_progression === 'rtl' : isRtlLanguage(book.metadata.language);
}

type ReaderProps = {
  book: Book; chapterIndex: number; sourcePage: number;
  startFocused?: boolean;
  onChapterChange: (index: number) => void;
  onNavigatePage: (page: number, blockId?: string) => void;
  onSpreadSide: (side?: 'left' | 'right') => void;
  onVisibleSource: (page: number) => void;
  dirty: boolean;
  kepub: boolean;
  onNotebookVisit: (page: number, place?: Place, quote?: string) => void;
  findTarget?: BookMatch;
  sourceTarget?: { page: number; request: number; blockId?: string };
};

export default function ReaderPreview(props: ReaderProps) {
  return pageEdition(props.book) ? <PageReader {...props}/> : <TextReader {...props}/>;
}

function TextReader({ book, dirty, kepub, onNotebookVisit, chapterIndex, onChapterChange, onNavigatePage, sourceTarget, findTarget, onVisibleSource, startFocused }: ReaderProps) {
  const chapter = book.chapters?.[chapterIndex];
  const [preferences, setPreferences] = useState<Preferences>(savedPreferences);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [page, setPage] = useState(0);
  const [pages, setPages] = useState(1);
  const [turn, setTurn] = useState<{ id: number; side: 'left' | 'right' }>();
  const [dimensions, setDimensions] = useState({ width: 0, height: 0 });
  const [measured, setMeasured] = useState(false);
  const [contentsReturn, setContentsReturn] = useState<{ chapterIndex: number; anchor: Anchor } | null>(null);
  const [noteReturn, setNoteReturn] = useState<{ noteId: string; anchor: Anchor } | null>(null);
  const noteIds = useMemo(() => {
    const notes = new Set(chapter?.blocks.filter(b => b.type === 'footnote').map(b => b.id));
    const seen = new Set<string>();
    for (const block of chapter?.blocks || []) {
      if (!block.runs || !['paragraph', 'heading', 'quote', 'list-item'].includes(block.type)) continue;
      if (block.runs.map(run => run.text).join('') !== block.text) continue;
      for (const run of block.runs) {
        if (!run.superscript || !run.note_id) continue;
        if (seen.has(run.note_id)) notes.delete(run.note_id);
        seen.add(run.note_id);
      }
    }
    return notes;
  }, [chapter]);
  const viewportRef = useRef<HTMLDivElement>(null);
  const contentRef = useRef<HTMLDivElement>(null);
  const pageRef = useRef(0);
  const previousChapter = useRef('');
  const targetEdge = useRef<'first' | 'last' | null>(null);
  const anchorRef = useRef<Anchor | null>(readJSON(`iqra-reading-${book.id}`));
  // The first preview of a conversion can include a programmatic jump.
  // Only intentional navigation or entering focus starts a reading session.
  const lastRequest = useRef(sourceTarget?.request);
  const readingJump = useRef(false);
  const recordPosition = useCallback(() => {
    readingJump.current = false;
    if (!chapter) return;
    const anchor = anchorRef.current;
    const block = anchor?.chapterId === chapter.id ? chapter.blocks.find(b => b.id === anchor.blockId) : undefined;
    recordReading(book, block?.source_page ?? chapter.blocks[0]?.source_page ?? chapter.source_page);
  }, [book.id, book.extraction_revision, chapter]);
  const gesture = useRef<{ x: number; y: number } | null>(null);
  const restoreTimer = useRef(0);
  const rtl = turnsRightToLeft(book);
  const rtlText = isRtlLanguage(book.metadata.language);
  const direction = rtl ? 'rtl' : 'ltr';
  const rtlFont = preferences.font === 'serif' ? '"Iqra Naskh", "Noto Naskh Arabic", "Geeza Pro", Amiri, "Times New Roman", serif' : '"Noto Sans Arabic", "Iqra Naskh", Tahoma, Arial, sans-serif';
  const readingFont = rtlText ? rtlFont : preferences.font === 'serif' ? 'Georgia, "Times New Roman", serif' : 'Arial, sans-serif';

  // Physical columns always advance left-to-right, including for RTL books.
  // Text blocks have their own direction; keeping these independent preserves
  // column measurements and character anchors across a language/font change.
  // Anchors store a character offset rather than a page number, so resizing keeps your place.
  const columnForRect = useCallback((rect: DOMRect) => {
    const view = viewportRef.current; if (!view || !view.clientWidth) return 0;
    return Math.max(0, Math.floor((rect.left - view.getBoundingClientRect().left + pageRef.current * view.clientWidth + 1) / view.clientWidth));
  }, []);
  const captureAnchor = useCallback(() => {
    const content = contentRef.current; if (!content || !chapter) return;
    for (const block of content.querySelectorAll<HTMLElement>('[data-block-id]')) {
      let preceding = 0;
      const nodes = textNodes(block);
      for (const node of nodes) {
        const last = pointRange(node, node.length - 1).getBoundingClientRect();
        if (columnForRect(last) < pageRef.current) { preceding += node.length; continue; }
        let lo = 0, hi = Math.max(0, node.length - 1);
        while (lo < hi) { const mid = Math.floor((lo + hi) / 2); if (columnForRect(pointRange(node, mid).getBoundingClientRect()) < pageRef.current) lo = mid + 1; else hi = mid; }
        anchorRef.current = { chapterId: chapter.id, blockId: block.dataset.blockId!, offset: preceding + lo };
        remember(`iqra-reading-${book.id}`, anchorRef.current); return;
      }
      if (!nodes.length && columnForRect(block.getBoundingClientRect()) >= pageRef.current) {
        anchorRef.current = { chapterId: chapter.id, blockId: block.dataset.blockId!, offset: 0 };
        remember(`iqra-reading-${book.id}`, anchorRef.current); return;
      }
    }
  }, [book.id, chapter, columnForRect]);

  const paginate = useCallback(() => {
    const content = contentRef.current, view = viewportRef.current;
    if (!content || !view || !view.clientWidth || !chapter) return;
    const count = Math.max(1, Math.round(content.scrollWidth / view.clientWidth));
    let target = 0;
    let restoredAnchor = false;
    const isNewChapter = previousChapter.current !== chapter.id;
    if (isNewChapter && previousChapter.current) readingJump.current = true;
    if (isNewChapter && targetEdge.current) { target = targetEdge.current === 'last' ? count - 1 : 0; targetEdge.current = null; anchorRef.current = null; }
    else if (anchorRef.current?.chapterId === chapter.id) {
      const anchor = anchorRef.current;
      const block = Array.from(content.querySelectorAll<HTMLElement>('[data-block-id]')).find(element => element.dataset.blockId === anchor.blockId);
      if (block) {
        restoredAnchor = true;
        let remaining = anchor.offset; const nodes = textNodes(block); let rect = block.getBoundingClientRect();
        for (let i = 0; i < nodes.length; i++) { const node = nodes[i]; if (remaining < node.length || i === nodes.length - 1) { rect = pointRange(node, remaining).getBoundingClientRect(); break; } remaining -= node.length; }
        target = columnForRect(rect);
      }
    } else if (!isNewChapter) target = pageRef.current;
    previousChapter.current = chapter.id;
    target = Math.max(0, Math.min(count - 1, target));
    pageRef.current = target; content.style.transform = `translateX(${-target * view.clientWidth}px)`;
    setPages(count); setPage(target); setMeasured(true);
    window.cancelAnimationFrame(restoreTimer.current);
    // A backward turn can land at the end of the previous chapter. Wait
    // for its actual anchor before reporting the PDF page to the shelf.
    if (!restoredAnchor) restoreTimer.current = window.requestAnimationFrame(() => {
      captureAnchor();
      if (readingJump.current) recordPosition();
    });
    else if (readingJump.current) recordPosition();
  }, [chapter, columnForRect, captureAnchor, recordPosition]);

  useLayoutEffect(() => {
    const view = viewportRef.current; if (!view) return;
    const observer = new ResizeObserver(() => { setDimensions({ width: view.clientWidth, height: view.clientHeight }); });
    observer.observe(view); return () => observer.disconnect();
  }, []);
  useLayoutEffect(() => {
    setNoteReturn(null);
  }, [chapter?.id, sourceTarget?.request]);
  useLayoutEffect(() => {
    if (!sourceTarget || !chapter) return;
    const target = (sourceTarget.blockId && chapter.blocks.find(block => block.id === sourceTarget.blockId))
      || chapter.blocks.find(block => block.source_page === sourceTarget.page)
      || chapter.blocks.find(block => block.type !== 'footnote' && (block.source_end_page ?? block.source_page) >= sourceTarget.page)
      || chapter.blocks.filter(block => block.type !== 'footnote').at(-1) || chapter.blocks[0];
    if (target) {
      if (lastRequest.current !== sourceTarget.request) readingJump.current = true;
      lastRequest.current = sourceTarget.request;
      anchorRef.current = { chapterId: chapter.id, blockId: target.id, offset: 0 };
      remember(`iqra-reading-${book.id}`, anchorRef.current);
      targetEdge.current = null;
      paginate();
    }
  }, [sourceTarget?.request]);
  // Modal cleanup returns focus to the search button. Wait for that cleanup
  // before scrolling a chosen passage into view on a stacked phone layout.
  useEffect(() => {
    if (!findTarget || findTarget.chapterId !== chapter?.id) return;
    const element = contentRef.current?.querySelector<HTMLElement>(
      `[data-block-id="${CSS.escape(findTarget.blockId)}"]`);
    if (!element) return;
    setNoteReturn(null);
    setContentsReturn(null);
    readingJump.current = true;
    anchorRef.current = { chapterId: chapter.id, blockId: findTarget.blockId, offset: findTarget.start };
    remember(`iqra-reading-${book.id}`, anchorRef.current);
    targetEdge.current = null;
    paginate();
    const clear = findTarget.end > findTarget.start ? markPassage(element, findTarget) : undefined;
    const focus = requestAnimationFrame(() => {
      viewportRef.current?.focus({ preventScroll: true });
      viewportRef.current?.scrollIntoView({ block: 'nearest' });
    });
    return () => { cancelAnimationFrame(focus); clear?.(); };
  }, [findTarget, chapter?.id]);
  useLayoutEffect(() => {
    setMeasured(false); paginate();
    let live = true;
    void document.fonts.ready.then(() => { if (live) paginate(); });
    return () => { live = false; window.cancelAnimationFrame(restoreTimer.current); };
  }, [dimensions, preferences, chapter, paginate, rtl, readingFont]);
  useEffect(() => { remember('iqra-reader-preferences', preferences); }, [preferences]);
  const goToPage = useCallback((target: number) => {
    const value = Math.max(0, Math.min(pages - 1, target)); pageRef.current = value; setPage(value);
    if (contentRef.current && viewportRef.current) contentRef.current.style.transform = `translateX(${-value * viewportRef.current.clientWidth}px)`;
    captureAnchor();
    const block = chapter?.blocks.find(item => item.id === anchorRef.current?.blockId);
    if (block) {
      recordReading(book, block.source_page);
      onVisibleSource(block.source_page);
    }
  }, [pages, captureAnchor, chapter, onVisibleSource, book.id, book.extraction_revision]);
  const turnPage = useCallback((direction: 1 | -1) => {
    const target = page + direction;
    if (target >= 0 && target < pages) {
      goToPage(target);
    } else {
      const nextChapter = chapterIndex + direction;
      if (nextChapter < 0 || nextChapter >= (book.chapters?.length ?? 0)) return;
      targetEdge.current = direction === 1 ? 'first' : 'last';
      onChapterChange(nextChapter);
    }
    // Only explicit turns get a shadow. Never animate the columns used for measuring text.
    const side = (direction === 1) !== rtl ? 'right' : 'left';
    setTurn(last => ({ id: (last?.id ?? 0) + 1, side }));
  }, [page, pages, goToPage, chapterIndex, book.chapters?.length, onChapterChange, rtl]);
  useEffect(() => {
    const handleKey = (event: KeyboardEvent) => {
      if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || document.querySelector('[aria-modal="true"]') || settingsOpen) return;
      const target = event.target as HTMLElement;
      if (target.closest('input, textarea, select, [contenteditable="true"]')) return;
      if (event.key === (rtl ? 'ArrowLeft' : 'ArrowRight') || event.key === 'PageDown') { event.preventDefault(); turnPage(1); }
      if (event.key === (rtl ? 'ArrowRight' : 'ArrowLeft') || event.key === 'PageUp') { event.preventDefault(); turnPage(-1); }
    };
    document.addEventListener('keydown', handleKey); return () => document.removeEventListener('keydown', handleKey);
  }, [turnPage, rtl, settingsOpen]);
  const changePreferences = (patch: Partial<Preferences>) => { setPreferences(current => ({ ...current, ...patch })); };
  const jumpToAnchor = (anchor: Anchor) => {
    readingJump.current = true;
    anchorRef.current = anchor; targetEdge.current = null;
    remember(`iqra-reading-${book.id}`, anchor);
    paginate();
    viewportRef.current?.focus({ preventScroll: true });
  };
  const followNote = (noteId: string) => {
    if (!chapter || !noteIds.has(noteId)) return;
    captureAnchor();
    if (anchorRef.current) setNoteReturn({ noteId, anchor: anchorRef.current });
    jumpToAnchor({ chapterId: chapter.id, blockId: noteId, offset: 0 });
  };
  const followContents = (target: number) => {
    captureAnchor();
    if (anchorRef.current) setContentsReturn({ chapterIndex, anchor: { ...anchorRef.current } });
    onNavigatePage(target);
    viewportRef.current?.focus({ preventScroll: true });
  };
  const returnToContents = () => {
    if (!contentsReturn) return;
    readingJump.current = true;
    anchorRef.current = contentsReturn.anchor; targetEdge.current = null;
    remember(`iqra-reading-${book.id}`, contentsReturn.anchor);
    if (contentsReturn.chapterIndex === chapterIndex) paginate(); else onChapterChange(contentsReturn.chapterIndex);
    setContentsReturn(null); viewportRef.current?.focus({ preventScroll: true });
  };
  if (!chapter) return <div className="no-content">No reading content yet.</div>;
  const atStart = chapterIndex === 0 && page === 0;
  const atEnd = chapterIndex === (book.chapters?.length || 1) - 1 && page === pages - 1;
  const coverCount = hasCoverSection(book) ? 1 : 0;
  const chapterLabel = chapterIndex < coverCount ? 'Cover'
    : `Chapter ${chapterIndex + 1 - coverCount} of ${book.chapters!.length - coverCount}`;

  return <div className="iqra-reader" aria-label="Paginated ebook reader" data-reading-direction={direction}>
    {noteReturn
      ? <button className="reader-return" onClick={() => { jumpToAnchor(noteReturn.anchor); setNoteReturn(null); }}>{rtl ? <ArrowRight size={14}/> : <ArrowLeft size={14}/>}Back to text</button>
      : contentsReturn && <button className="reader-return" onClick={returnToContents}>{rtl ? <ArrowRight size={14}/> : <ArrowLeft size={14}/>}Back to contents</button>}
    <div className="reading-toolbar">
      <span><span className="reading-dot"/>Reading preview</span>
      <Notebook book={book} chapter={chapter} dirty={dirty} kepub={kepub} viewport={viewportRef} visit={onNotebookVisit}
        location={() => {
          const here = anchorRef.current;
          const current = here?.chapterId === chapter.id && chapter.blocks.find(b => b.id === here.blockId);
          return { chapterId: chapter.id, blockId: (current || chapter.blocks[0])?.id ?? '',
            start: current && here ? here.offset : 0 };
        }}/>
      <button className={`reader-settings-button ${settingsOpen ? 'active' : ''}`} onClick={() => setSettingsOpen(!settingsOpen)} aria-expanded={settingsOpen} aria-controls="reading-preferences"><Settings2 size={16}/>Aa<ChevronDown size={13}/></button>
      <FocusReading startFocused={startFocused} onEnter={recordPosition}
        closeLayer={() => { setSettingsOpen(false); return settingsOpen; }}/>
    </div>
    {settingsOpen && <section id="reading-preferences" className="reading-preferences" aria-label="Reader settings"><div className="preferences-heading"><strong>Make yourself comfortable</strong><button aria-label="Close reader settings" onClick={() => setSettingsOpen(false)}><X size={17}/></button></div><div className="preference-grid"><label>Text size<div className="font-adjust"><button aria-label="Decrease reader text size" disabled={preferences.fontSize <= 14} onClick={() => changePreferences({ fontSize: preferences.fontSize - 1 })}><Minus size={16}/></button><output>{preferences.fontSize}px</output><button aria-label="Increase reader text size" disabled={preferences.fontSize >= 32} onClick={() => changePreferences({ fontSize: preferences.fontSize + 1 })}><Plus size={16}/></button></div></label><label>Typeface<select value={preferences.font} onChange={e => changePreferences({ font: e.target.value as Preferences['font'] })}><option value="serif">Book serif</option><option value="sans-serif">Clear sans</option></select></label><label>Margins<input aria-label="Reader margins" type="range" min={12} max={52} step={4} value={preferences.margin} onChange={e => changePreferences({ margin: Number(e.target.value) })}/></label><label>Line spacing<input aria-label="Reader line spacing" type="range" min={1.3} max={2} step={0.1} value={preferences.lineHeight} onChange={e => changePreferences({ lineHeight: Number(e.target.value) })}/></label></div><div className="theme-picker" aria-label="Reader theme">{(['paper', 'sepia', 'night'] as const).map(theme => <button key={theme} className={`theme-swatch swatch-${theme}`} aria-label={`${theme} theme`} aria-pressed={preferences.theme === theme} onClick={() => changePreferences({ theme })}>{preferences.theme === theme && <Check size={13}/>}<span>{theme}</span></button>)}<button className="reset-reader" onClick={() => setPreferences(initialPreferences)}><RotateCcw size={13}/>Reset</button></div><p>Preview settings only. Your <span className="device-name">e-reader</span> has its own reading controls.</p></section>}
    <div className={`ereader-shell reader-theme-${preferences.theme}`}>
      <div className="ereader-display" style={{ '--reading-height': dimensions.height + 'px', '--reading-size': `${preferences.fontSize}px`, '--reading-margin': `${preferences.margin}px`, '--reading-leading': preferences.lineHeight, '--reading-align': book.settings.alignment === 'left' ? 'start' : book.settings.alignment, '--reading-font': readingFont, '--reading-rtl-font': rtlFont } as CSSProperties}>
        <div className="ereader-running-head" title={chapter.title} lang={book.metadata.language} dir={passageDirection(chapter.title, rtlText)}>{chapter.title}</div>
        <div className="ereader-viewport" ref={viewportRef} tabIndex={0} aria-label={`${chapterLabel}, page ${page + 1} of ${pages}. ${rtl ? 'Left Arrow: next page. Right Arrow: previous page.' : 'Right Arrow: next page. Left Arrow: previous page.'}`} onPointerDown={e => { gesture.current = (e.target as HTMLElement).closest('a, button') ? null : { x: e.clientX, y: e.clientY }; }} onPointerUp={e => {
          if (!gesture.current || !window.getSelection()?.isCollapsed) return;
          const dx = e.clientX - gesture.current.x, dy = e.clientY - gesture.current.y; gesture.current = null;
          if (Math.abs(dx) > 45 && Math.abs(dx) > Math.abs(dy) * 1.5) { turnPage((dx < 0) !== rtl ? 1 : -1); return; }
          if (Math.abs(dx) > 8 || Math.abs(dy) > 8) return;
          const rect = e.currentTarget.getBoundingClientRect(), fraction = (e.clientX - rect.left) / rect.width;
          if (fraction < .18) turnPage(rtl ? 1 : -1);
          else if (fraction > .82) turnPage(rtl ? -1 : 1);
        }} onPointerCancel={() => { gesture.current = null; }}>
          <div ref={contentRef} className={`ereader-content paragraphs-${book.settings.paragraph_spacing}`} lang={book.metadata.language} dir="ltr" style={{ transform: `translateX(${-page * dimensions.width}px)` }}
            onFocus={event => {
              // Tab can reach a link in another column. Keep the page counter
              // and reading position in sync with keyboard focus.
              const rect = event.target.getClientRects()[0];
              if (!rect) return;
              const column = columnForRect(rect);
              if (column !== pageRef.current) goToPage(column);
            }}>
            {chapter.blocks[0]?.type !== 'heading'
              && !(chapter.blocks[0]?.image_role === 'chapter-mark' && chapter.blocks[1]?.type === 'heading')
              && !chapter.blocks.slice(0, 4).some(block => block.type === 'heading' && block.text.replace(/\s+/g, ' ').trim().toLocaleLowerCase() === chapter.title.replace(/\s+/g, ' ').trim().toLocaleLowerCase()) && chapter.blocks.some(block => block.type !== 'image') && <h2 data-block-id={`title-${chapter.id}`} dir={passageDirection(chapter.title, rtlText)}>{chapter.title}</h2>}
            {chapter.blocks.map(block => <ReaderBlock key={block.id} block={block} book={book} rtl={rtlText} onImageLoad={paginate} onNavigatePage={followContents} noteIds={noteIds} onNote={followNote} activeNote={noteReturn?.noteId}/>)}
          </div>
        </div>
        <div className="ereader-page-footer" aria-live="polite"><span>{chapterLabel}</span><span data-testid="reader-page-position">{measured ? `Page ${page + 1} of ${pages}` : 'Laying out pages…'}</span></div>
        {turn && <span key={turn.id} className="page-edge" data-side={turn.side} aria-hidden="true"/>}
      </div><div className="ereader-bezel"><IqraLogo compact/><span>ONE PAGE AT A TIME</span></div>
    </div>
    <div className="page-turn-controls" dir={direction}><button className="page-turn" aria-label="Previous page" disabled={atStart} onClick={() => turnPage(-1)}>{rtl ? <ArrowRight size={18}/> : <ArrowLeft size={18}/>}<span>Previous</span></button><div className="chapter-progress"><label htmlFor="chapter-progress" dir="ltr">{Math.round((page + 1) / pages * 100)}% of chapter</label><input id="chapter-progress" aria-label="Chapter reading progress" aria-valuetext={`Page ${page + 1} of ${pages}`} dir={direction} type="range" min={1} max={pages} value={page + 1} disabled={pages === 1} onChange={e => goToPage(Number(e.target.value) - 1)}/></div><button className="page-turn" aria-label="Next page" disabled={atEnd} onClick={() => turnPage(1)}><span>Next</span>{rtl ? <ArrowLeft size={18}/> : <ArrowRight size={18}/>}</button></div>
    <p className="reader-help">{chapter.blocks.some(block => block.type === 'toc-entry' && block.target_page) && 'Tap a contents link to jump. '}{rtl ? 'Read right to left. Tap the left edge, swipe right, or press ← for the next page. Your place is saved.' : 'Tap an edge, swipe, or use ← → to turn pages. Your place is saved.'}</p>
  </div>;
}
function ReaderBlock({ block, book, rtl, onImageLoad, onNavigatePage, onNote, noteIds, activeNote }: {
  block: Block; book: Book; rtl: boolean; onImageLoad: () => void; onNavigatePage: (page: number) => void;
  onNote: (id: string) => void; noteIds: Set<string>; activeNote?: string;
}) {
  const attributes = { 'data-block-id': block.id, dir: passageDirection(block.text, rtl) };
  const content = block.runs?.length && block.runs.map(run => run.text).join('') === block.text ? block.runs.map((run, index) => {
    const style = { fontWeight: run.bold ? 'bold' : undefined, fontStyle: run.italic ? 'italic' : undefined, verticalAlign: run.superscript ? 'super' : undefined, fontSize: run.superscript ? '.75em' : undefined };
    const id = run.note_id;
    if (run.superscript && id && noteIds.has(id) && block.type !== 'toc-entry') {
      return <a key={index} className="reader-noteref" style={style} href={`#${id}`} aria-label={`Read note ${run.text}`} onClick={event => { event.preventDefault(); onNote(id); }}><bdi>{run.text}</bdi></a>;
    }
    return <span key={index} style={style}>{run.text}</span>;
  }) : block.text;
  if (block.type === 'footnote') return <aside {...attributes} id={block.id} className="reader-footnote" aria-current={activeNote === block.id || undefined}>{content}</aside>;
  if (block.type === 'image') return <figure {...attributes} className={block.image_role || (block.text ? 'reader-plate' : undefined)}><img src={`/api/books/${book.id}/assets/${encodeURIComponent(block.src || '')}`} alt={block.alt || 'Preserved PDF page'} onLoad={onImageLoad}/>{block.text && <figcaption>{content}</figcaption>}</figure>;
  if (block.type === 'heading') {
    const chapterLabel = /^(chapter|part|book|section)\s+[\divxlc]+[.\s]*$/i.test(block.text.trim());
    return block.level === 1 ? <h1 {...attributes} className={chapterLabel ? 'chapter-label' : undefined}>{content}</h1> : block.level === 2 ? <h2 {...attributes} className={chapterLabel ? 'chapter-label' : undefined}>{content}</h2> : <h3 {...attributes}>{content}</h3>;
  }
  if (block.type === 'quote') return <blockquote {...attributes}>{content}</blockquote>;
  if (block.type === 'toc-entry') {
    const linked = block.target_page && book.chapters?.some(chapter => chapter.blocks.some(item => item.source_page <= block.target_page! && (item.source_end_page ?? item.source_page) >= block.target_page!));
    const row = <><span className="reader-toc-title">{content}</span>{block.page_label && <span className="reader-toc-page">{'\u00a0\u00a0'}<bdi>{block.page_label}</bdi></span>}</>;
    return <div {...attributes} className="reader-toc-entry" style={{ paddingInlineStart: `${(block.level || 1) - 1}em` }}>{linked ? <a className="reader-toc-row" href={`#source-page-${block.target_page}`} onClick={event => { event.preventDefault(); onNavigatePage(block.target_page!); }}>{row}</a> : <span className="reader-toc-row">{row}</span>}</div>;
  }
  if (block.type === 'index-entry') return <div {...attributes} className="reader-index-entry" style={{ paddingInlineStart: `${block.level || 1}em` }}>{content}</div>;
  return <p {...attributes} className={block.type === 'list-item' ? 'reader-list-item' : undefined}>{content}</p>;
}

// Keep each preserved sheet intact. Only the visible page is decoded, even
// when the PDF has hundreds of panels and no chapter bookmarks.
function PageReader({ book, dirty, kepub, onNotebookVisit, sourcePage, sourceTarget, onNavigatePage, onSpreadSide, startFocused }: ReaderProps) {
  const rtl = turnsRightToLeft(book);
  const sheets = useMemo(() => book.chapters!.flatMap(chapter => {
    const rows = [...chapter.blocks];
    for (let i = 1; i < rows.length; i++) {
      const prev = rows[i - 1], next = rows[i];
      if (prev.source_page === next.source_page && prev.src?.endsWith(rtl ? '-left.png' : '-right.png')
          && next.src?.endsWith(rtl ? '-right.png' : '-left.png')) {
        [rows[i - 1], rows[i]] = [next, prev];
      }
    }
    return rows.map(block => ({ chapter, block }));
  }), [book.chapters, rtl]);
  const saved = useRef<Anchor | null>(readJSON(`iqra-reading-${book.id}`));
  const wanted = sourceTarget?.page === sourcePage ? sourceTarget.blockId : saved.current?.blockId;
  const exact = sheets.findIndex(s => s.block.source_page === sourcePage && s.block.id === wanted);
  const index = exact >= 0 ? exact : Math.max(0, sheets.findIndex(s => s.block.source_page === sourcePage));
  const { chapter, block } = sheets[index];
  const previousSheet = useRef(block.id);
  useLayoutEffect(() => {
    const side = block.src?.endsWith('-left.png') ? 'left' : block.src?.endsWith('-right.png') ? 'right' : undefined;
    onSpreadSide(side);
    return () => onSpreadSide(undefined);
  }, [block.src, onSpreadSide]);
  const [zoomed, setZoomed] = useState(false);
  const viewport = useRef<HTMLDivElement>(null);
  const gesture = useRef<{ x: number; y: number } | null>(null);
  const pageLabel = `Page ${index + 1} of ${sheets.length}`;
  const go = useCallback((target: number) => {
    if (sheets[target]) onNavigatePage(sheets[target].block.source_page, sheets[target].block.id);
  }, [sheets, onNavigatePage]);
  useLayoutEffect(() => {
    setZoomed(false);
    remember(`iqra-reading-${book.id}`, { chapterId: chapter.id, blockId: block.id, offset: 0 });
    if (previousSheet.current !== block.id) recordReading(book, block.source_page);
    previousSheet.current = block.id;
  }, [book.id, chapter.id, block.id]);
  useLayoutEffect(() => {
    const view = viewport.current;
    if (view) view.scrollTo(zoomed && rtl ? view.scrollWidth : 0, 0);
  }, [zoomed, index, rtl]);
  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || document.querySelector('[aria-modal="true"]')) return;
      if ((event.target as HTMLElement).closest('input,textarea,select,[contenteditable="true"]')) return;
      if (event.key === 'Escape') { setZoomed(false); return; }
      if (zoomed && event.key.startsWith('Arrow')) return;
      const next = event.key === (rtl ? 'ArrowLeft' : 'ArrowRight') || event.key === 'PageDown';
      const prev = event.key === (rtl ? 'ArrowRight' : 'ArrowLeft') || event.key === 'PageUp';
      if (next || prev) { event.preventDefault(); go(index + (next ? 1 : -1)); }
    };
    document.addEventListener('keydown', key);
    return () => document.removeEventListener('keydown', key);
  }, [index, rtl, go, zoomed]);
  const zoomLabel = zoomed ? 'Fit page' : 'Zoom in';
  return <div className="iqra-reader page-reader" aria-label="Illustrated ebook reader" data-reading-direction={rtl ? 'rtl' : 'ltr'}>
    <div className="reading-toolbar">
      <span><span className="reading-dot"/>Full-page preview</span>
      <Notebook book={book} chapter={chapter} dirty={dirty} kepub={kepub} fixed viewport={viewport} visit={onNotebookVisit}
        location={() => ({ chapterId: chapter.id, blockId: block.id, start: 0 })}/>
      <button className="reader-settings-button" onClick={() => { setZoomed(!zoomed); viewport.current?.focus({ preventScroll: true }); }}>
        {zoomed ? <ZoomOut size={16}/> : <ZoomIn size={16}/>}{zoomLabel}
      </button>
      <FocusReading startFocused={startFocused} onEnter={() => recordReading(book, block.source_page)}
        closeLayer={() => { setZoomed(false); return zoomed; }}/>
    </div>
    <div className="ereader-shell">
      <div className="ereader-display">
        <div className="ereader-running-head" dir="auto" lang={book.metadata.language}>{chapter.title}</div>
        <div className={`ereader-viewport sheet-view${zoomed ? ' zoomed' : ''}`} aria-label={pageLabel} tabIndex={0} ref={viewport}
          onPointerDown={e => { gesture.current = zoomed ? null : { x: e.clientX, y: e.clientY }; }}
          onPointerCancel={() => { gesture.current = null; }}
          onPointerUp={e => {
            if (!gesture.current) return;
            const dx = e.clientX - gesture.current.x, dy = e.clientY - gesture.current.y;
            gesture.current = null;
            const rect = e.currentTarget.getBoundingClientRect();
            const fraction = (e.clientX - rect.left) / rect.width;
            if (Math.abs(dx) > 45 && Math.abs(dx) > Math.abs(dy) * 1.5) go(index + ((dx < 0) !== rtl ? 1 : -1));
            else if (Math.abs(dx) <= 8 && Math.abs(dy) <= 8 && (fraction < .2 || fraction > .8)) go(index + ((fraction > .8) !== rtl ? 1 : -1));
          }}>
          <img key={block.id} draggable={false} data-block-id={block.id} alt={block.alt || pageLabel}
            src={`/api/books/${book.id}/assets/${encodeURIComponent(block.src!)}?v=${encodeURIComponent(book.updated_at)}`}/>
        </div>
        <div className="ereader-page-footer" aria-live="polite">
          <span>{rtl ? 'Right to left' : 'Left to right'}</span><span data-testid="reader-page-position">{pageLabel}</span>
        </div>
      </div>
      <div className="ereader-bezel"><IqraLogo compact/><span>ONE PAGE AT A TIME</span></div>
    </div>
    <div className="page-turn-controls" dir={rtl ? 'rtl' : 'ltr'}>
      <button className="page-turn" aria-label="Previous page" disabled={!index} onClick={() => go(index - 1)}>{rtl ? <ArrowRight size={18}/> : <ArrowLeft size={18}/>}<span>Previous</span></button>
      <div className="chapter-progress"><label htmlFor="sheet-progress" dir="ltr">{pageLabel}</label>
        <input id="sheet-progress" aria-label="Book reading progress" aria-valuetext={pageLabel} type="range" min="1" max={sheets.length} value={index + 1} disabled={sheets.length === 1} onChange={e => go(Number(e.target.value) - 1)}/>
      </div>
      <button className="page-turn" aria-label="Next page" disabled={index + 1 === sheets.length} onClick={() => go(index + 1)}><span>Next</span>{rtl ? <ArrowLeft size={18}/> : <ArrowRight size={18}/>}</button>
    </div>
    <p className="reader-help">{zoomed ? 'Scroll to see the whole page. Press Escape or choose Fit page to return.' : rtl ? 'Read right to left. Tap the left edge, swipe right or press ← to turn the page.' : 'Tap the right edge, swipe left or press → to turn the page.'}</p>
  </div>;
}
