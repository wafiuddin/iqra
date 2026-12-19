const { test, expect } = require('../../frontend/node_modules/@playwright/test');

const noteId = 'note-2-1';
const noteText = '1 The lantern chart was copied from an original sketch. This note belongs to the marked sentence.';
const prose = 'The path curved gently along the hillside, passing gardens and quiet houses before reaching the old stone bridge. '
  + 'Mira paused to study the map while the morning light spread across the valley. Every turn revealed a different view, '
  + 'but the river remained beside her, guiding the walk toward the small village beyond the trees.';

async function insideReader(locator) {
  return locator.evaluate(element => {
    const bounds = element.getBoundingClientRect();
    const view = document.querySelector('.ereader-viewport').getBoundingClientRect();
    return bounds.width > 0 && bounds.height > 0
      && bounds.left >= view.left - 1 && bounds.right <= view.right + 1
      && bounds.top >= view.top - 1 && bounds.bottom <= view.bottom + 1;
  });
}

test('a footnote opens at its actual reader page and returns to the marked text', async ({ page, request }) => {
  const created = await request.post('/api/demo');
  expect(created.status()).toBe(202);
  const initial = await created.json();
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  try {
    await expect.poll(async () => (await (await request.get(`/api/books/${initial.id}`)).json()).status,
      { timeout: 90000 }).toBe('ready');
    const paragraph = index => ({ id: `prose-${index}`, type: 'paragraph', source_page: 2, text: prose });
    const chapters = [{ id: 'annotated-walk', title: 'The annotated walk', source_page: 2, blocks: [
      { id: 'walk-title', type: 'heading', level: 1, source_page: 2, text: 'The annotated walk' },
      ...Array.from({ length: 6 }, (_, index) => paragraph(index)),
      { id: 'marked-sentence', type: 'paragraph', source_page: 2,
        text: 'The lantern chart marks a quiet crossing1 beside the river.',
        runs: [{ text: 'The lantern chart marks a quiet crossing' },
          { text: '1', superscript: true, note_id: noteId }, { text: ' beside the river.' }] },
      ...Array.from({ length: 20 }, (_, index) => paragraph(index + 6)),
      { id: noteId, type: 'footnote', source_page: 2, text: noteText },
    ] }];
    const saved = await request.put(`/api/books/${initial.id}`, { data: { chapters } });
    expect(saved.ok()).toBe(true);
    const stored = await saved.json();
    expect(stored.chapters[0].blocks.find(block => block.id === 'marked-sentence').runs[1].note_id).toBe(noteId);
    expect(stored.chapters[0].blocks.at(-1).type).toBe('footnote');

    await page.goto('/#' + initial.id);
    const position = page.getByTestId('reader-page-position');
    await expect(position).toHaveText(/Page 1 of \d+/);
    const total = Number((await position.innerText()).match(/of (\d+)/)[1]);
    expect(total).toBeGreaterThan(3);
    const reference = page.locator('.ereader-content').getByLabel('Read note 1', { exact: true });
    await expect(reference).toHaveCount(1);
    // Navigate with the reader controls; DOM visibility alone does not detect
    // text clipped in an off-screen CSS column.
    for (let turn = 0; turn < total && !await insideReader(reference); turn += 1) {
      const before = await position.innerText();
      await page.getByRole('button', { name: 'Next page', exact: true }).click();
      await expect(position).not.toHaveText(before);
    }
    expect(await insideReader(reference)).toBe(true);
    const originalPosition = await position.innerText();
    expect(Number(originalPosition.match(/Page (\d+)/)[1])).toBeGreaterThan(1);

    await reference.click();
    await expect(position).not.toHaveText(originalPosition);
    const note = page.locator(`.ereader-content [data-block-id="${noteId}"]`);
    await expect(note).toContainText(noteText);
    await expect.poll(() => insideReader(note)).toBe(true);
    await page.getByRole('button', { name: 'Back to text', exact: true }).click();
    await expect(position).toHaveText(originalPosition);
    await expect.poll(() => insideReader(reference)).toBe(true);
    expect(errors).toEqual([]);
  } finally {
    await request.delete(`/api/books/${initial.id}`);
  }
});
