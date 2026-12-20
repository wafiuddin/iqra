import { useEffect, useRef, useState } from 'react';
import { Pause, Play, Sparkles } from 'lucide-react';
import type { AnimationItem } from 'lottie-web';
import type { Book } from './types';
import ReadingScene from './ReadingScene';
import './conversion.css';

function ConversionArt() {
  const mount = useRef<HTMLDivElement>(null);
  const [player, setPlayer] = useState<AnimationItem | null>(null);
  const [paused, setPaused] = useState(false);

  useEffect(() => {
    const container = mount.current!;
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
    let animation: AnimationItem | undefined;
    let disposed = false;

    async function syncMotion() {
      if (reduced.matches) {
        animation?.destroy();
        animation = undefined;
        setPlayer(null);
        return;
      }
      // The full illustration and the real progress are independent of the player.
      try {
        const { turnPages } = await import('./brand/pageTurn');
        if (disposed || reduced.matches || animation) return;
        animation = turnPages(container);
        setPlayer(animation);
      } catch {
        // A stale or unavailable chunk should leave a complete, still scene.
        container.replaceChildren();
      }
    }

    void syncMotion();
    reduced.addEventListener('change', syncMotion);
    return () => {
      disposed = true;
      reduced.removeEventListener('change', syncMotion);
      animation?.destroy();
    };
  }, []);

  useEffect(() => {
    if (!player) return;
    const update = () => {
      if (paused || document.hidden) player.pause();
      else player.play();
    };
    update();
    document.addEventListener('visibilitychange', update);
    return () => document.removeEventListener('visibilitychange', update);
  }, [player, paused]);

  const label = paused ? 'Resume animation' : 'Pause animation';
  return <div className="conversion-landscape">
    <div className="conversion-art" aria-hidden="true" data-playing={!!player && !paused}>
      <ReadingScene/>
      <div className="conversion-motion" ref={mount}/>
    </div>
    {player && <button type="button" className="conversion-toggle" aria-label={label}
      title={label} onClick={() => setPaused(value => !value)}>
      {paused ? <Play size={15} fill="currentColor"/> : <Pause size={15} strokeWidth={3}/>}
    </button>}
  </div>;
}

export default function ConversionCard({ book }: { book: Book }) {
  const title = book.metadata.title || book.filename;
  const phase = book.status === 'queued' ? 'In the queue' : book.status === 'exporting' ? 'Exporting ebook' : 'Converting PDF';
  const percent = Math.max(0, Math.min(100, Math.round(book.progress || 0)));

  return <section className="conversion-card" aria-labelledby="conversion-title">
    <ConversionArt/>
    <div className="conversion-details">
      <div className="conversion-phase"><Sparkles size={15} aria-hidden/>{phase}</div>
      <h1 id="conversion-title" dir="auto" lang={book.metadata.language} title={title}>{title}</h1>
      <div className="conversion-meter">
        <div className="conversion-stage">
          <span role="status">{book.stage || 'Preparing your book…'}</span>
          <strong>{percent}%</strong>
        </div>
        <div className="conversion-track" role="progressbar" aria-label={phase}
          aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>
          <div key={book.status} style={{ transform: `scaleX(${percent / 100})` }}/>
        </div>
      </div>
      <p>You can browse your library while Iqra works.</p>
    </div>
  </section>;
}
