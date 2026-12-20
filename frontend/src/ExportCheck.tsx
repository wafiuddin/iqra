import type { Book } from './types';
import './export-check.css';

const count = (value: number, label: string) => `${value.toLocaleString()} ${label}${value === 1 ? '' : 's'}`;

export default function ExportCheck({ book }: { book: Book }) {
  const matches = (['epub', 'kepub'] as const).flatMap(format => {
    const result = book.validation.content?.[format];
    if (!book.exports[format] || !result) return [];
    return <li key={format}>
      <strong>{format.toUpperCase()}</strong>
      <span>{count(result.blocks, 'block')} · {count(result.images, 'image')}</span>
    </li>;
  });
  if (!matches.length) return null;
  return <section className="export-check" aria-label="Saved content check">
    <strong>Matched your saved book</strong>
    <ul>{matches}</ul>
    <p>Each use of an image counts as one block. Check OCR accuracy against the PDF.</p>
  </section>;
}
