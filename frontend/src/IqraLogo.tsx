import { compactViewBox, wordmarkPaths, wordmarkViewBox } from './brand/wordmark';

const compactPaths = wordmarkPaths.filter(path => !path.accent);

/** Shaped Arabic letterforms, stored as paths so the mark also works offline. */
export default function IqraLogo({ decorative = false, compact = false }: { decorative?: boolean; compact?: boolean }) {
  return <svg
    className="iqra-wordmark" viewBox={compact ? compactViewBox : wordmarkViewBox}
    fill="currentColor" focusable="false" role={decorative ? undefined : 'img'}
    aria-label={decorative ? undefined : 'Iqra · اقرأ'} aria-hidden={decorative || undefined}
  >
    {(compact ? compactPaths : wordmarkPaths).map((path, index) =>
      <path key={index} d={path.d} transform={path.transform} fill={path.accent ? 'var(--accent)' : undefined}/>
    )}
  </svg>;
}
