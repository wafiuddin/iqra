import { useEffect, useRef, useState } from 'react';
import { ArrowLeft, Undo2 } from 'lucide-react';
import { pageSize } from './bookSearch';
import { findCorrections, replaceSelected, snippetContext, type Batch } from './corrections';
import type { Chapter } from './types';

export type ApplyCorrections = (next: Chapter[]) => () => void;

export default function ReviewCorrections({ chapters, word, onApply, onBack, onClose }: {
  chapters: Chapter[]; word: string; onApply: ApplyCorrections; onBack: () => void; onClose: () => void;
}) {
  const [offset, setOffset] = useState(0);
  const [batch, setBatch] = useState<Batch>();
  const [value, setValue] = useState('');
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [error, setError] = useState('');
  const [success, setSuccess] = useState<{ total: number; undo: () => void }>();
  const input = useRef<HTMLInputElement>(null);
  const done = useRef<HTMLButtonElement>(null);
  const replacement = value.trim();

  useEffect(() => {
    if (success) { done.current?.focus(); return; }
    const controller = new AbortController();
    setBatch(undefined);
    setSelected(new Set());
    setError('');
    input.current?.focus();
    void findCorrections(chapters, word, offset, controller.signal).then(result => {
      if (!controller.signal.aborted) setBatch(result);
    });
    return () => controller.abort();
  }, [chapters, word, offset, success]);

  if (success) return <div className="book-find">
    <strong role="status">{success.total === 1 ? '1 correction' : success.total + ' corrections'} in your draft</strong>
    <p>Save your book to keep the changes.</p>
    <div className="book-find-pages">
      <button className="text-button" onClick={() => { success.undo(); setSuccess(undefined); }}><Undo2 size={15}/>Undo corrections</button>
      <button ref={done} className="button primary small" onClick={onClose}>Done</button>
    </div>
  </div>;

  function apply() {
    if (!batch) return;
    const next = replaceSelected(chapters, batch.hits.filter((_, i) => selected.has(i)), word, replacement);
    if (!next) { setError('Could not apply these corrections together. Try a shorter edit.'); return; }
    setSuccess({ total: selected.size, undo: onApply(next) });
  }
  const hits = batch?.hits ?? [];
  const all = hits.length && hits.length === selected.size;
  return <div className="book-find correction-review">
    <button className="text-button" onClick={onBack}><ArrowLeft size={14}/>Back to matches</button>
    <p>Only whole words with the same spelling, case and marks in prose. Numbered references and changes across styles are skipped.</p>
    <label className="field"><span>Replace <bdi>“{word}”</bdi> with</span>
      <input ref={input} dir="auto" value={value} maxLength={200} autoComplete="off" spellCheck={false}
        placeholder="Correct spelling" onChange={e => {
          if (selected.size && replacement !== e.target.value.trim()) setSelected(new Set());
          setError('');
          setValue(e.target.value);
        }}/>
    </label>
    <div className="book-find-pages">
      <p role="status">{!batch ? 'Looking for exact matches…' : !hits.length ? 'No editable matches. Try Edit chapters.'
        : batch.total > pageSize ? (offset + 1) + '–' + (offset + hits.length) + ' of ' + batch.total
        : batch.total === 1 ? '1 exact match' : batch.total + ' exact matches'}</p>
      {!!hits.length && <button className="text-button" onClick={() => setSelected(new Set(all ? [] : hits.keys()))}>
        {all ? 'Clear selection' : 'Select shown'}</button>}
    </div>
    {!!hits.length && <ol aria-label="Exact matches" key={offset}>
      {hits.map(({ block, title, start, end }, i) => {
        const { before, after } = snippetContext(block.text, start, end, 42, 44);
        return <li key={i}><label>
          <input type="checkbox" checked={selected.has(i)} onChange={() => {
            const next = new Set(selected);
            if (next.has(i)) next.delete(i); else next.add(i);
            setSelected(next);
          }}/>
          <span><span className="book-find-place"><bdi>{title}</bdi><span>PDF p. {block.source_page}</span></span>
            <span className="book-find-snippet" dir="auto">
              {before}<mark>{selected.has(i) && replacement ? replacement : word}</mark>{after}
            </span>
          </span>
        </label></li>;
      })}
    </ol>}
    {batch && batch.total > pageSize && <div className="book-find-pages">
      <button className="text-button" disabled={!offset || !!selected.size} onClick={() => setOffset(offset - pageSize)}>Previous</button>
      <button className="text-button" disabled={offset + pageSize >= batch.total || !!selected.size} onClick={() => setOffset(offset + pageSize)}>Show more</button>
    </div>}
    {error && <p role="alert">{error}</p>}
    {!!hits.length && <button className="button primary small" onClick={apply}
      disabled={!selected.size || !replacement || replacement === word}>Apply {selected.size || ''} to draft</button>}
  </div>;
}
