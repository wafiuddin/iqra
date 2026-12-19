const { test, expect } = require('../../frontend/node_modules/@playwright/test');

async function makeBook(request) {
  const response = await request.post('/api/demo');
  expect(response.status()).toBe(202);
  const book = await response.json();
  await expect.poll(async () => (await (await request.get('/api/books/' + book.id)).json()).status,
    { timeout: 60000 }).toBe('ready');
  return (await request.get('/api/books/' + book.id)).json();
}

test('Open Library selection, Google Images shortcut, and local upload preserve unsaved details', async ({ page, request }) => {
  const book = await makeBook(request);
  const id = book.id;
  const pixels = await (await request.get(`/api/books/${id}/assets/cover.jpg`)).body();
  let searches = 0;
  let selections = 0;
  const selected = { ...book, updated_at: new Date().toISOString(), cover: {
    source: 'openlibrary', cover_id: 42, candidate_id: 'openlibrary:42', title: 'The Moonlight Post Office',
    author: 'Iqra Studio', source_url: 'https://openlibrary.org/works/OL42W',
  }, exports: {}, validation: { status: 'not_run', engine: '', messages: [] } };
  await page.route(`**/api/books/${id}/cover-search`, route => {
    searches += 1;
    expect(route.request().postDataJSON()).toEqual({ title: 'My annotated edition', author: 'My editor credit' });
    return route.fulfill({ json: {
      provider: 'Open Library',
      candidates: [{ candidate_id: 'openlibrary:42', cover_id: 42, source: 'openlibrary', provider: 'Open Library',
        title: 'The Moonlight Post Office', author: 'Iqra Studio', year: 2026,
        source_url: 'https://openlibrary.org/works/OL42W',
        thumbnail_url: `/api/books/${id}/cover-candidates/openlibrary%3A42` }],
    } });
  });
  await page.route(`**/api/books/${id}/cover-candidates/**`, route => route.fulfill({ contentType: 'image/jpeg', body: pixels }));
  await page.route(`**/api/books/${id}/cover`, route => {
    selections += 1;
    expect(route.request().postDataJSON()).toEqual({ candidate_id: 'openlibrary:42' });
    return route.fulfill({ json: selected });
  });
  try {
    await page.goto('/#' + id);
    await page.getByRole('tab', { name: 'Book details', exact: true }).click();
    await page.getByLabel('Book title', { exact: true }).fill('My annotated edition');
    await page.getByLabel('Author', { exact: true }).fill('My editor credit');
    await page.getByRole('button', { name: 'Choose a cover', exact: true }).click();
    const dialog = page.getByRole('dialog', { name: 'Choose a cover', exact: true });
    await expect(dialog).toBeVisible();
    expect(searches).toBe(0);
    const googleLink = await dialog.getByRole('link', { name: 'Google Images' }).getAttribute('href');
    const googleURL = new URL(googleLink);
    expect(googleURL.origin).toBe('https://www.google.com');
    expect(googleURL.searchParams.get('tbm')).toBe('isch');
    expect(googleURL.searchParams.get('q')).toBe('My annotated edition My editor credit book cover');
    await dialog.getByRole('button', { name: 'Search covers', exact: true }).click();
    await expect(dialog).not.toContainText('Google Books');
    await expect(dialog.getByRole('button', { name: 'Use this cover', exact: true })).toBeEnabled();
    await expect(dialog.locator('.cover-candidate')).toHaveCount(1);
    await expect(dialog.getByRole('link', { name: 'Book record', exact: true })).toHaveAttribute('href', 'https://openlibrary.org/works/OL42W');
    await page.screenshot({ path: 'test-results/iqra-cover-providers-desktop.png', fullPage: true });
    await page.setViewportSize({ width: 390, height: 844 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
    await page.screenshot({ path: 'test-results/iqra-cover-providers-mobile.png', fullPage: true });
    await dialog.getByRole('button', { name: 'Use this cover', exact: true }).click();
    await expect(dialog).toHaveCount(0);
    expect(selections).toBe(1);
    await expect(page.getByLabel('Book title', { exact: true })).toHaveValue('My annotated edition');
    await expect(page.getByLabel('Author', { exact: true })).toHaveValue('My editor credit');
    await expect(page.getByText('From Open Library', { exact: true })).toBeVisible();

    // This upload uses the real local API, not a mocked selection response.
    await page.getByRole('button', { name: 'Choose a cover', exact: true }).click();
    await page.getByLabel('Cover image file', { exact: true }).setInputFiles({ name: 'my-cover.jpg', mimeType: 'image/jpeg', buffer: pixels });
    await expect(page.getByRole('dialog')).toHaveCount(0);
    await expect(page.getByText('Your uploaded image', { exact: true })).toBeVisible();
    await expect(page.getByLabel('Book title', { exact: true })).toHaveValue('My annotated edition');
    await expect(page.getByLabel('Author', { exact: true })).toHaveValue('My editor credit');
    const beforeSave = await (await request.get('/api/books/' + id)).json();
    expect(beforeSave.cover.source).toBe('upload');
    expect(beforeSave.metadata).toEqual(book.metadata);
    expect(searches).toBe(1);
    await page.getByRole('button', { name: 'Save book details', exact: true }).click();
    await expect(page.getByText('All changes saved.', { exact: true })).toBeVisible();
    const saved = await (await request.get('/api/books/' + id)).json();
    expect(saved.metadata.title).toBe('My annotated edition');
    expect(saved.metadata.author).toBe('My editor credit');
  } finally {
    await request.delete('/api/books/' + id);
  }
});
