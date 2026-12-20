import type { Chapter } from './types';

export type BookMatch = { chapterId: string; blockId: string; start: number; end: number };
type Hit = { match: BookMatch; title: string; page: number; text: string };
export type SearchResults = { total: number; hits: Hit[] };
export const pageSize = 40;

// Compatibility decomposition expands Arabic presentation forms and ligatures.
// Ignore elongation and vocalization while retaining distinctive Jawi letters.
const arabicMark = /[\u064b-\u065f\u0670\u06d6-\u06dc\u06df-\u06e4\u06e7-\u06e8\u06ea-\u06ed]/u;
const arabicMarks = new RegExp(arabicMark.source, 'gu');

export function searchText(value: string, caseSensitive = false, matchMarks = false) {
  const text = value.normalize('NFKD');
  const normalized = (caseSensitive ? text : text.toLowerCase()).replace(/\s+/gu, ' ')
    .replace(/[\u00ad\u0640\u200c\u200d]/gu, '');
  return matchMarks ? normalized : normalized.replace(arabicMarks, '').replace(/\u0671/g, 'ا');
}

// Selections and reader anchors use UTF-16 offsets into the original text.
// Only map occurrences on the requested results page. Keep combining marks
// with their base, even when the query omits the final vowel of a word.
function originalRanges(text: string, folded: string, offsets: number[], length: number, caseSensitive: boolean, matchMarks: boolean) {
  if (text.length === folded.length && (caseSensitive ? text : text.toLowerCase()) === folded) {
    return offsets.map(start => ({ start, end: start + length }));
  }
  const ranges: { start: number; end: number }[] = [];
  let cursor = 0, start = 0;
  for (const part of text.matchAll(/\s+|\S\p{M}*/gu)) {
    const raw = part.index!;
    const next = cursor + searchText(part[0], caseSensitive, matchMarks).length;
    while (ranges.length < offsets.length) {
      const offset = offsets[ranges.length];
      if (offset >= next) break;
      if (offset >= cursor) start = raw;
      if (offset + length > next) break;
      ranges.push({ start, end: raw + part[0].length });
    }
    if (ranges.length === offsets.length) break;
    cursor = next;
  }
  return ranges;
}

// Test boundaries on folded text, preserving apostrophes and printed compounds.
// A Unicode letter can occupy two UTF-16 units on either side of the match.
const attachedLeft = /[\p{L}\p{M}\p{N}\p{Pc}]['’‐‑-]?$/u;
const attachedRight = /^['’‐‑-]?[\p{L}\p{M}\p{N}\p{Pc}]/u;

export function wholeAt(text: string, start: number, end: number) {
  return !attachedLeft.test(text.slice(Math.max(0, start - 3), start))
    && !attachedRight.test(text.slice(end, end + 3));
}

/** Count literal, non-overlapping matches in reading order without storing an index. */
export async function searchBook(chapters: Chapter[], query: string, skip: number, signal: AbortSignal,
    { whole = false, caseSensitive = false, matchMarks = false } = {}) {
  const needle = searchText(query, caseSensitive, matchMarks).trim();
  const result: SearchResults = { total: 0, hits: [] };
  if (!needle) return result;
  let slice = performance.now();
  for (const chapter of chapters) {
    for (const block of chapter.blocks) {
      if (performance.now() - slice >= 6) {
        await new Promise(resolve => setTimeout(resolve, 0));
        slice = performance.now();
      }
      if (signal.aborted) return;
      const text = block.text;
      if (!text) continue;
      const folded = searchText(text, caseSensitive, matchMarks);
      const offsets: number[] = [];
      for (let i = folded.indexOf(needle); i >= 0;) {
        const end = i + needle.length;
        // A trailing mark belongs to the final letter even in a partial-word
        // search. Never highlight an unmarked prefix of a marked letter.
        if (matchMarks && arabicMark.test(folded.charAt(end))) {
          i = folded.indexOf(needle, i + 1);
          continue;
        }
        if (whole && !wholeAt(folded, i, end)) {
          i = folded.indexOf(needle, i + 1);
          continue;
        }
        if (result.total >= skip && result.total < skip + pageSize) offsets.push(i);
        result.total++;
        i = folded.indexOf(needle, end);
      }
      if (!offsets.length) continue;
      for (const range of originalRanges(text, folded, offsets, needle.length, caseSensitive, matchMarks)) {
        const match = { chapterId: chapter.id, blockId: block.id, ...range };
        result.hits.push({ match, title: chapter.title, page: block.source_page, text });
      }
    }
  }
  return result;
}
