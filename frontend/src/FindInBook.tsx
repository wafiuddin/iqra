import { useEffect, useRef, useState } from 'react';
import { Search } from 'lucide-react';
import Modal from './Modal';
import { pageSize, searchBook, searchText, type BookMatch, type SearchResults } from './bookSearch';
import type { Chapter } from './types';
import './findInBook.css';

type Props = { chapters: Chapter[]; onPick: (match: BookMatch) => void };

export default function FindInBook({ chapters, onPick }: Props) {
  const [open, setOpen] = useState(false);
  return <>
    <button type="button" className="find-trigger" aria-haspopup="dialog" aria-expanded={open}
      onClick={() => setOpen(true)}><Search size={15} aria-hidden/>Find in book</button>
    {open && <FindDialog chapters={chapters} onClose={() => setOpen(false)}
      onPick={match => { setOpen(false); onPick(match); }}/>}
  </>;
}

export function FindDialog({ chapters, onPick, onClose, initialQuery = '' }: Props & {
  onClose: () => void; initialQuery?: string;
}) {
  const field = useRef<HTMLInputElement>(null);
  const first = useRef<HTMLButtonElement>(null);
  const afterSearch = useRef<'pick' | 'focus' | undefined>(undefined);
  const [query, setQuery] = useState(initialQuery);
  const [whole, setWhole] = useState(false);
  const [matchMarks, setMatchMarks] = useState(false);
  const [caseSensitive, setCaseSensitive] = useState(false);
  const [skip, setSkip] = useState(0);
  const [results, setResults] = useState<SearchResults>();
  const active = !!searchText(query).trim();
  useEffect(() => { field.current?.focus(); }, []);

  useEffect(() => {
    if (!active) return;
    const task = new AbortController();
    const timer = window.setTimeout(async () => {
      const next = await searchBook(chapters, query, skip, task.signal, { whole, caseSensitive, matchMarks });
      if (!task.signal.aborted && next) setResults(next);
    }, 100);
    return () => { clearTimeout(timer); task.abort(); };
  }, [chapters, query, active, skip, whole, caseSensitive, matchMarks]);

  useEffect(() => {
    if (!results) return;
    const action = afterSearch.current;
    afterSearch.current = undefined;
    if (action === 'pick' && results.hits.length) onPick(results.hits[0].match);
    if (action === 'focus') first.current?.focus();
  }, [results, onPick]);

  function changePage(offset: number) {
    afterSearch.current = 'focus';
    setResults(undefined);
    setSkip(offset);
  }

  function restart() {
    afterSearch.current = undefined;
    setSkip(0);
    setResults(undefined);
  }
  const total = results?.total ?? 0;
  const status = !active ? 'Search the text and captions in every chapter.'
    : !results ? 'Searching…' : !total ? 'No matches.'
    : total > pageSize ? `${skip + 1}–${skip + results.hits.length} of ${total} matches`
    : total === 1 ? '1 match' : `${total} matches`;
  return <Modal title="Find in book" onClose={onClose} kicker="IQRA · ON THIS DEVICE">
    <div className="book-find">
      <div className="book-find-field">
        <Search size={17} aria-hidden/>
        <input ref={field} type="search" dir="auto" aria-label="Search book text" placeholder="Word or phrase"
          value={query} maxLength={200} autoComplete="off" spellCheck={false}
          onChange={event => {
            restart();
            setQuery(event.target.value);
          }}
          onKeyDown={event => {
            if (event.key !== 'Enter' || event.nativeEvent.isComposing || !active) return;
            event.preventDefault();
            if (!results) afterSearch.current = 'pick';
            else if (results.hits.length) onPick(results.hits[0].match);
          }}/>
      </div>
      <div className="book-find-options">
        <label><input type="checkbox" checked={whole}
          onChange={e=>{ restart(); setWhole(e.target.checked); }}/>Whole words</label>
        <label><input type="checkbox" checked={caseSensitive}
          onChange={e=>{ restart(); setCaseSensitive(e.target.checked); }}/>Match case</label>
        {(matchMarks || /\p{Script=Arabic}/u.test(query)) && <label>
          <input type="checkbox" checked={matchMarks}
            onChange={e=>{ restart(); setMatchMarks(e.target.checked); }}/>Match Arabic marks
        </label>}
      </div>
      <p role="status">{status}</p>
      {results && total > 0 && <>
        <ol aria-label="Matches" start={skip + 1}>
          {results.hits.map(({ match, title, page, text }, index) =>
            <li key={skip + index}>
              <button type="button" ref={index === 0 ? first : undefined} onClick={() => onPick(match)}>
                <span className="book-find-place"><bdi>{title}</bdi><span>PDF p. {page}</span></span>
                <Snippet text={text} match={match}/>
              </button>
            </li>)}
        </ol>
        {total > pageSize && <div className="book-find-pages">
          <button type="button" className="text-button" disabled={!skip}
            onClick={() => changePage(skip - pageSize)}>Previous</button>
          <button type="button" className="text-button" disabled={skip + pageSize >= total}
            onClick={() => changePage(skip + pageSize)}>Show more</button>
        </div>}
      </>}
    </div>
  </Modal>;
}

function Snippet({ text, match: { start, end } }: { text: string; match: BookMatch }) {
  let left = Math.max(0, start - 46), right = Math.min(text.length, end + 54);
  // Avoid clipping an emoji between the high and low surrogate.
  if (left && /[\uDC00-\uDFFF]/.test(text[left])) left--;
  if (right < text.length && /[\uDC00-\uDFFF]/.test(text[right])) right++;
  return <span className="book-find-snippet" dir="auto">
    {left > 0 && '…'}{text.slice(left, start)}<mark>{text.slice(start, end)}</mark>{text.slice(end, right)}{right < text.length && '…'}
  </span>;
}
