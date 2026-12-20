import type { Book } from './types';

type Activity = { at: number; page: number };

// A shelf summary has no chapters. Keep its hint separate from the reader's
// exact character / spread anchor, which is still the sole resume target.
export function readingActivity(book: Book): Activity | null {
  try {
    const saved = JSON.parse(localStorage.getItem(`iqra-activity-${book.id}`) || 'null');
    if (saved?.revision !== (book.extraction_revision || 'legacy')) return null;
    const { at, page } = saved;
    if (!Number.isSafeInteger(at) || at <= 0 || !Number.isInteger(page)
      || page < (book.settings.start_page ?? 1) || page > (book.settings.end_page ?? book.stats.total_pages ?? 1500)) return null;
    return { at, page };
  } catch { return null; }
}

export function recordReading(book: Book, page: number) {
  try {
    localStorage.setItem(`iqra-activity-${book.id}`, JSON.stringify({
      at: Date.now(), page, revision: book.extraction_revision || 'legacy',
    }));
  } catch { /* The reader remains usable with browser storage disabled. */ }
}
