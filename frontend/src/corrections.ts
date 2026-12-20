import type { Block, Chapter } from './types';
import { pageSize, wholeAt } from './bookSearch';

type Correction = { block: Block; title: string; start: number; end: number; run?: number };
export type Batch = { total: number; hits: Correction[] };

const graphemes = typeof Intl.Segmenter === 'function' ? new Intl.Segmenter() : undefined;

// Keep emoji sequences and combining marks intact at both snippet edges.
export function snippetContext(text: string, start: number, end: number, leading = 46, trailing = 54) {
  let left = Math.max(0, start - leading), right = Math.min(text.length, end + trailing);
  if (graphemes && (left || right < text.length)) {
    const parts = graphemes.segment(text);
    if (left) left = parts.containing(left).index;
    if (right < text.length) {
      const last = parts.containing(right - 1);
      right = last.index + last.segment.length;
    }
  } else {
    if (left && /[\uDC00-\uDFFF]/.test(text[left])) left--;
    if (right < text.length && /[\uDC00-\uDFFF]/.test(text[right])) right++;
  }
  return {
    before: (left ? '…' : '') + text.slice(left, start),
    after: text.slice(end, right) + (right < text.length ? '…' : ''),
  };
}

// The ordinary search folds marks, spacing and ligatures. Never apply those
// offsets as a correction. Re-scan the original strings with literal boundaries.
export async function findCorrections(chapters: Chapter[], word: string, skip: number, signal: AbortSignal) {
  const batch: Batch = { total: 0, hits: [] };
  if (!/[\p{L}\p{N}]/u.test(word) || /\p{Cs}/u.test(word)) return batch;
  let slice = performance.now();
  for (const { title, blocks } of chapters) {
    for (const block of blocks) {
      if (performance.now() - slice >= 6) {
        await new Promise(resolve => setTimeout(resolve, 0));
        slice = performance.now();
      }
      if (signal.aborted) return;
      if (!['paragraph', 'quote', 'list-item'].includes(block.type)) continue;
      const { text, runs } = block;
      let start = text.indexOf(word);
      if (start < 0 || (runs?.length && runs.map(run => run.text).join('') !== text)) continue;
      let run = 0, from = 0;
      while (start >= 0) {
        const end = start + word.length;
        let editable = wholeAt(text, start, end) && !/[\u00ad\u200c\u200d]/u.test(text[start - 1] || '')
          && !/[\u00ad\u200c\u200d]/u.test(text[end] || '');
        if (editable && runs?.length) {
          // Matches arrive in order. Advance through styling only once.
          while (from + runs[run].text.length <= start) {
            from += runs[run].text.length;
            run++;
          }
          const current = runs[run];
          editable = end <= from + current.text.length && !current.note_id && !current.superscript;
        }
        if (editable) {
          if (batch.total >= skip && batch.hits.length < pageSize) {
            batch.hits.push({ block, title, start, end, run: runs?.length ? run : undefined });
          }
          batch.total++;
        }
        // A rejected phrase can overlap the next eligible one.
        start = text.indexOf(word, editable ? end : start + 1);
      }
    }
  }
  return batch;
}

function splice(text: string, start: number, end: number, value: string) {
  return text.slice(0, start) + value + text.slice(end);
}

export function replaceSelected(chapters: Chapter[], hits: Correction[], word: string, value: string) {
  if (!hits.length || !value.trim() || word === value || /[\p{Cc}\p{Cs}]/u.test(value)) return;
  const updates = new Map<Block, Block>();
  // Offsets from a single results page are in book order. Work right to left
  // so adjacent matches inside an italic word group keep the original style.
  for (const { block, start, end, run } of hits.slice().reverse()) {
    const current = updates.get(block) ?? block;
    if (current.text.slice(start, end) !== word) return;
    const text = splice(current.text, start, end, value);
    if (text.length > 200000) return;
    let runs = current.runs;
    if (run !== undefined && runs) {
      const preceding = runs.slice(0, run).reduce((length, item) => length + item.text.length, 0);
      runs = runs.map((item, i) => i === run
        ? { ...item, text: splice(item.text, start - preceding, end - preceding, value) } : item);
      if (runs.map(item => item.text).join('') !== text) return;
    }
    updates.set(block, { ...current, text, runs });
  }
  let applied = 0;
  const updated = chapters.map(chapter => {
    if (!chapter.blocks.some(block => updates.has(block))) return chapter;
    return { ...chapter, blocks: chapter.blocks.map(block => {
      if (!updates.has(block)) return block;
      applied++;
      return updates.get(block)!;
    }) };
  });
  return applied === updates.size ? updated : undefined;
}
