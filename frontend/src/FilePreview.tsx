import { useEffect, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, ScanEye } from 'lucide-react';
import type { Book } from './types';
import { api } from './api';
import Modal from './Modal';
import { turnsRightToLeft } from './ReaderPreview';
import './filePreview.css';

type Location = { source: number; side?: 'left' | 'right' };

type Frame = {
  screen: number; total: number; image: string;
  position?: { remaining: number; progress: number };
  links: { screen: number; x: number; y: number; width: number; height: number }[];
};

function Display({ book, source, side, renders }: Location & { book: Book; renders: {current: Promise<void>} }) {
  const [format, setFormat] = useState(book.exports.epub ? 'epub' : 'kepub');
  const [size, setSize] = useState('compact');
  const [enlarged, setEnlarged] = useState(false);
  const [screen, setScreen] = useState<number>();
  const [position, setPosition] = useState<Frame['position']>();
  const [history, setHistory] = useState<number[]>([]);
  const back = history.at(-1);
  const [frame, setFrame] = useState<Frame>();
  const [error, setError] = useState('');
  const busy = !frame && !error;
  const rtl = turnsRightToLeft(book);

  useEffect(() => {
    if (!frame) return;
    const turn = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
      if ((event.target as HTMLElement).closest('input,textarea,select,[contenteditable="true"]')) return;
      const next = event.key === (rtl ? 'ArrowLeft' : 'ArrowRight') || event.key === 'PageDown';
      const prev = event.key === (rtl ? 'ArrowRight' : 'ArrowLeft') || event.key === 'PageUp';
      if (!next && !prev) return;
      event.preventDefault();
      const target = frame.screen + (next ? 1 : -1);
      if (target >= 1 && target <= frame.total) setScreen(target);
    };
    document.addEventListener('keydown', turn);
    return () => document.removeEventListener('keydown', turn);
  }, [frame, rtl]);

  useEffect(() => {
    let current = true;
    setFrame(undefined);
    setError('');
    // Aborting fetch doesn't release the renderer's book lock. Wait for any
    // prior dialog and skip requests discarded by StrictMode or a quick close.
    renders.current = renders.current.then(async () => {
      if (!current) return;
      try {
        const result = await api<Frame>('/books/' + book.id + '/screen', { method: 'POST',
          body: JSON.stringify({ format, size, enlarged, screen, source, side,
            position: screen === undefined ? position : undefined, version: book.updated_at }),
        });
        if (current) setFrame(result);
      } catch (e) {
        if (current) setError(e instanceof Error ? e.message : 'Could not render this screen.');
      }
    });
    return () => { current = false; };
  }, [book.id, book.updated_at, format, size, enlarged, source, side, screen, position, renders]);

  function start() {
    // When a reflow collapses an entire chapter to one screen, keep the
    // original fraction until the reader turns a page again.
    if (screen !== undefined && frame) setPosition(frame.position);
    setHistory([]);
    setScreen(undefined);
  }
  function follow(target: number) {
    if (!frame || target === frame.screen) return;
    // A note's own backlink should unwind one jump, without trapping
    // the reader in a permanent note / reference loop.
    setHistory(stack => stack.at(-1) === target ? stack.slice(0, -1)
      : [...stack.slice(-31), frame.screen]);
    setScreen(target);
  }
  return <div className="file-view">
    <div className="file-options">
      <select aria-label="Preview format" value={format} disabled={busy}
        onChange={e => { start(); setFormat(e.target.value); }}>
        {book.exports.epub && <option value="epub">EPUB</option>}
        {book.exports.kepub && <option value="kepub">KEPUB</option>}
      </select>
      <select aria-label="Screen size" value={size} disabled={busy}
        onChange={e => { start(); setSize(e.target.value); }}>
        <option value="compact">Compact · 360 × 740</option>
        <option value="large">Large · 758 × 1024</option>
      </select>
      <label><input type="checkbox" disabled={busy} checked={enlarged}
        onChange={e => { start(); setEnlarged(e.target.checked); }}/> Larger type</label>
    </div>
    {error && <p role="alert">{error}</p>}
    <div className="file-frame" aria-busy={busy}>
      {busy && <span role="status">Rendering the saved file…</span>}
      {frame && <div>
        <img src={frame.image} alt={format.toUpperCase() + ' screen ' + frame.screen}/>
        {frame.links.map((link, i) => <button key={i} aria-label={'Link to screen ' + link.screen}
          style={{ left: link.x * 100 + '%', top: link.y * 100 + '%', width: link.width * 100 + '%', height: link.height * 100 + '%' }}
          onClick={() => follow(link.screen)}/>)}
      </div>}
    </div>
    <div className="file-controls" dir={rtl ? 'rtl' : 'ltr'}>
      <button className="icon-button" aria-label="Previous file screen" disabled={!frame || frame.screen <= 1}
        onClick={() => frame && setScreen(frame.screen - 1)}>{rtl ? <ChevronRight size={18}/> : <ChevronLeft size={18}/>}</button>
      <span role="status" dir="ltr">{frame && 'Screen ' + frame.screen + ' of ' + frame.total}</span>
      <button className="icon-button" aria-label="Next file screen" disabled={!frame || frame.screen >= frame.total}
        onClick={() => frame && setScreen(frame.screen + 1)}>{rtl ? <ChevronLeft size={18}/> : <ChevronRight size={18}/>}</button>
      {back && <button className="text-button" disabled={!frame}
        onClick={() => { setScreen(back); setHistory(stack => stack.slice(0, -1)); }}>Return</button>}
    </div>
    <p>Grayscale simulation of the saved file. Your device may paginate differently.</p>
  </div>;
}

export default function FilePreview({ book, source, side, dirty }: Location & { book: Book; dirty: boolean }) {
  const [start, setStart] = useState<Location>();
  const renders = useRef(Promise.resolve());
  const available = !dirty && book.validation?.status === 'passed' && !!(book.exports?.epub || book.exports?.kepub);
  return <>
    <button className="text-button file-open" disabled={!available}
      title={available ? 'Inspect your saved EPUB or KEPUB' : 'Save and export this book first'}
      onClick={() => setStart({source, side})}><ScanEye size={16}/>File preview</button>
    {available && start && <Modal title="File preview" kicker="SIMULATED SCREEN" onClose={() => setStart(undefined)}>
      <Display book={book} {...start} renders={renders}/>
    </Modal>}
  </>;
}
