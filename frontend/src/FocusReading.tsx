import { useLayoutEffect, useRef, useState } from 'react';
import { Maximize2, Minimize2 } from 'lucide-react';
import './focusReading.css';

// Keep the existing columns and all return anchors mounted. Making the
// surrounding studio inert also leaves the notebook portal available.
export default function FocusReading({ closeLayer }: { closeLayer: () => boolean }) {
  const [active, setActive] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const topLayer = useRef(closeLayer);
  topLayer.current = closeLayer;
  useLayoutEffect(() => {
    const button = trigger.current;
    const reader = button?.closest<HTMLElement>('.iqra-reader');
    if (!active || !button || !reader) return;
    const previous = document.body.style.overflow;
    const scroll = window.scrollY;
    const peers: HTMLElement[] = [];
    for (let here: HTMLElement = reader; here.parentElement && here.parentElement !== document.body; here = here.parentElement) {
      for (const sibling of here.parentElement.children) {
        if (sibling !== here && sibling instanceof HTMLElement && !sibling.inert) {
          sibling.inert = true;
          peers.push(sibling);
        }
      }
    }
    reader.classList.add('focused-reader');
    document.body.style.overflow = 'hidden';
    button.focus({ preventScroll: true });
    function keyboard(event: KeyboardEvent) {
      if (event.key !== 'Escape' || event.isComposing || document.querySelector('[aria-modal="true"]')) return;
      event.preventDefault();
      if (!topLayer.current()) setActive(false);
    }
    document.addEventListener('keydown', keyboard);
    return () => {
      document.removeEventListener('keydown', keyboard);
      for (const peer of peers) peer.inert = false;
      reader.classList.remove('focused-reader');
      document.body.style.overflow = previous;
      if (button.isConnected) {
        window.scrollTo({ top: scroll, behavior: 'instant' });
        button.focus({ preventScroll: true });
      }
    };
  }, [active]);
  const label = active ? 'Exit focus' : 'Focus mode';
  return <button ref={trigger} className="reader-settings-button focus-toggle" aria-label={label}
    title={label} aria-pressed={active} onClick={() => setActive(!active)}>
    {active ? <><Minimize2 size={16} aria-hidden/><span>Exit focus</span></> : <Maximize2 size={16} aria-hidden/>}
  </button>;
}
