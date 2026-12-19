import type { Block } from './types';

type Run = NonNullable<Block['runs']>[number];

// The reader and exporter apply the same check. Never use stale offsets
// from a legacy book to attach formatting or links to unrelated words.
function validRuns(block: Block) {
  return block.runs?.map(run => run.text).join('') === block.text ? block.runs : undefined;
}

function spliceBounds(before: string, after: string, caret?: number) {
  let start = 0, end = before.length, nextEnd = after.length;
  while (start < end && start < nextEnd && before[start] === after[start]) start++;
  // In a repeated sequence the caret disambiguates which occurrence was
  // deleted or inserted. Textarea offsets and slice() are both UTF-16.
  if (caret !== undefined && caret < start && caret + end >= nextEnd
      && before.slice(caret + end - nextEnd) === after.slice(caret)) start = caret;
  while (end > start && nextEnd > start && before[end - 1] === after[nextEnd - 1]) {
    end--;
    nextEnd--;
  }
  // Two different emoji can share one surrogate. Keep both halves together.
  if (start && /[\uDC00-\uDFFF]/.test(before[start])) start--;
  if (end < before.length && /[\uDC00-\uDFFF]/.test(before[end])) { end++; nextEnd++; }
  return { start, end, inserted: after.slice(start, nextEnd) };
}

function compact(runs: Run[]) {
  const result: Run[] = [];
  for (const run of runs) {
    const last = result.at(-1);
    if (last && !last.note_id && !run.note_id && !!last.bold === !!run.bold
        && !!last.italic === !!run.italic && !!last.superscript === !!run.superscript) {
      last.text += run.text;
    } else result.push(run);
  }
  return result.some(run => run.bold || run.italic || run.superscript) ? result : undefined;
}

/** Apply a single textarea edit, keeping the original runs outside its bounds. */
export function editInline(block: Block, text: string, saved?: Block, caret?: number): Block {
  // Both restoring the block and typing the saved text back undo a broken link.
  if (saved?.id === block.id && text === saved.text) return { ...block, text, runs: validRuns(saved) };
  if (block.text === text) return block;
  const runs = validRuns(block);
  if (!runs?.length) return { ...block, text, runs: undefined };

  const { start, end, inserted } = spliceBounds(block.text, text, caret);
  const left: Run[] = [], right: Run[] = [];
  let offset = 0, replacement: Run = { text: inserted };
  for (const run of runs) {
    const from = offset, to = offset + run.text.length;
    offset = to;
    const overlaps = start < to && end > from;
    // A reference is atomic. A surviving digit of "12" must never link to
    // note 12 when the reader changes it to "1", "13" or "123".
    const touchesNumber = (to === start && /^\p{Nd}/u.test(inserted) && !/\p{Nd}/u.test(block.text[to]))
      || (from === end && /\p{Nd}$/u.test(inserted) && !/\p{Nd}/u.test(block.text[from - 1]));
    const style = run.note_id && (overlaps || touchesNumber)
      ? { bold: run.bold, italic: run.italic } : run;
    if (start > from) left.push({ ...style, text: run.text.slice(0, start - from) });
    if (end < to) right.push({ ...style, text: run.text.slice(Math.max(0, end - from)) });

    // Keep a correction inside a single styled word in that style. Extending
    // its spelling one letter at a time should not create plain-text islands.
    const extendsWord = start === end && (run.bold || run.italic) && /^[\p{L}\p{M}]+$/u.test(inserted)
      && ((to === start && /[\p{L}\p{M}]$/u.test(run.text))
        || (from === start && /^[\p{L}\p{M}]/u.test(run.text)));
    if (!run.note_id && ((overlaps && start >= from && end <= to) || extendsWord)) {
      replacement = { ...run, text: inserted };
    }
  }
  if (inserted) left.push(replacement);
  return { ...block, text, runs: compact(left.concat(right)) };
}

/** Labels for saved footnote references no longer linked in this draft. */
export function changedReferences(saved: Block | undefined, current: Block): string[] {
  if (!saved?.runs || saved.id !== current.id || saved === current) return [];
  const references = validRuns(saved)?.filter(run => run.note_id && run.superscript);
  if (!references?.length) return [];
  const remaining = new Map(validRuns(current)?.filter(run => run.superscript).map(run => [run.note_id, run.text]));
  return references.filter(run => remaining.get(run.note_id) !== run.text).map(run => run.text);
}
