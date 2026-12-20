/** Match complete words so Arabic joins and combining marks stay in one text run.
 * Review lines are capped at 512 characters. Skip highlighting on longer legacy data.
 */
function differences(saved: string, proposed: string) {
  const left = saved.split(/(\s+)/u);
  const right = proposed.split(/(\s+)/u);
  const a = left.filter((_, i) => i % 2 === 0);
  const b = right.filter((_, i) => i % 2 === 0);
  const matched = [new Set<number>(), new Set<number>()];
  const lengths = Array.from({ length: a.length + 1 }, () => new Uint16Array(b.length + 1));
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) {
      lengths[i][j] = a[i] === b[j] ? 1 + lengths[i + 1][j + 1]
        : Math.max(lengths[i + 1][j], lengths[i][j + 1]);
    }
  }
  let i = 0, j = 0;
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) {
      matched[0].add(i++);
      matched[1].add(j++);
    } else if (lengths[i + 1][j] >= lengths[i][j + 1]) i++;
    else j++;
  }
  return [left, right].map((words, side) => words.map((word, index) =>
    !word || index % 2 || matched[side].has(index / 2) ? word : <mark key={index}>{word}</mark>));
}

export default function ReadingPair({ saved, retry }: { saved: string; retry: string | null }) {
  const differing = retry && saved !== retry && Math.max(saved.length, retry.length) <= 512;
  const [before, after] = differing ? differences(saved, retry) : [saved, retry];
  return <div className="line-pair">
    <div><strong>Saved text</strong><p dir="auto">{before}</p></div>
    <div><strong>New reading</strong><p dir="auto">{after || 'No clear second reading.'}</p></div>
  </div>;
}
