const { test, expect } = require('../../frontend/node_modules/@playwright/test');

async function makeBook(request) {
  const response = await request.post('/api/demo');
  expect(response.status()).toBe(202);
  const initial = await response.json();
  await expect.poll(async () => (await (await request.get('/api/books/' + initial.id)).json()).status,
    { timeout: 60000 }).toBe('ready');
  return (await request.get('/api/books/' + initial.id)).json();
}

test('PDF suggestions and choosing a cover preserve unsaved book details', async ({ page, request }) => {
  const book = await makeBook(request);
  const id = book.id;
  let searchRequests = 0;
  const selected = { ...book, cover: { source: 'openlibrary', cover_id: 120123, title: 'A cover edition',
    author: 'Catalog author', source_url: 'https://openlibrary.org/works/OL11W' },
    exports: {}, validation: { status: 'not_run', engine: '', messages: [] } };
  const cover = await (await request.get(`/api/books/${id}/assets/cover.jpg`)).body();
  await page.route(`**/api/books/${id}/cover-search`, async route => {
    searchRequests += 1;
    expect(route.request().postDataJSON()).toEqual({ title: 'My unsaved title', author: 'Iqra Studio' });
    await route.fulfill({ json: { provider: 'Open Library', candidates: [{ cover_id: 120123,
      title: 'A cover edition', author: 'Catalog author', year: 2001,
      source_url: 'https://openlibrary.org/works/OL11W', thumbnail_url: `/api/books/${id}/cover-candidates/120123` }] } });
  });
  await page.route(`**/api/books/${id}/cover-candidates/120123`, route => route.fulfill({ contentType: 'image/jpeg', body: cover }));
  await page.route(`**/api/books/${id}/cover`, route => route.fulfill({ json: selected }));
  await page.route(`**/api/books/${id}/cover/reset`, route => route.fulfill({ json: { ...book, cover: { source: 'pdf', page: 1 }, exports: {} } }));
  try {
    await page.goto('/#' + id);
    await page.getByRole('tab', { name: 'Book details', exact: true }).click();
    await page.getByLabel('Book title', { exact: true }).fill('My unsaved title');
    await page.getByLabel('Author', { exact: true }).fill('My unsaved author');
    await page.getByRole('button', { name: 'Detect from PDF', exact: true }).click();
    await expect(page.getByRole('button', { name: 'Use detected author', exact: true })).toBeVisible();
    await expect(page.getByLabel('Book title', { exact: true })).toHaveValue('My unsaved title');
    await expect(page.getByLabel('Author', { exact: true })).toHaveValue('My unsaved author');
    await page.getByRole('button', { name: 'Use detected author', exact: true }).click();
    await expect(page.getByLabel('Author', { exact: true })).toHaveValue('Iqra Studio');
    expect(searchRequests).toBe(0);
    await page.getByRole('button', { name: 'Choose a cover', exact: true }).click();
    await expect(page.getByRole('dialog')).toBeVisible();
    await expect(page.getByLabel('Search title', { exact: true })).toHaveValue('My unsaved title');
    expect(searchRequests).toBe(0); // Opening the panel itself is offline.
    await page.getByRole('button', { name: 'Search covers', exact: true }).click();
    await expect(page.getByRole('button', { name: 'Use this cover', exact: true })).toBeVisible();
    await expect(page.getByRole('link', { name: 'Book record', exact: true })).toHaveAttribute('href', 'https://openlibrary.org/works/OL11W');
    await page.screenshot({ path: 'test-results/cover-discovery-desktop.png', fullPage: true });
    await page.getByRole('button', { name: 'Use this cover', exact: true }).click();
    await expect(page.getByRole('dialog')).toHaveCount(0);
    await expect(page.getByLabel('Book title', { exact: true })).toHaveValue('My unsaved title');
    await expect(page.getByLabel('Author', { exact: true })).toHaveValue('Iqra Studio');
    await expect(page.getByRole('button', { name: 'Save book details', exact: true })).toBeEnabled();
    await page.getByRole('button', { name: 'Restore PDF cover', exact: true }).click();
    await expect(page.getByLabel('Book title', { exact: true })).toHaveValue('My unsaved title');
    await page.getByRole('button', { name: 'Save book details', exact: true }).click();
    await expect(page.getByText('All changes saved.', { exact: true })).toBeVisible();
    const saved = await (await request.get('/api/books/' + id)).json();
    expect(saved.metadata.title).toBe('My unsaved title');
    expect(saved.metadata.author).toBe('Iqra Studio');
    expect(searchRequests).toBe(1);
  } finally {
    await request.delete('/api/books/' + id);
  }
});

test('mobile cover search explains no results and network failures without changing the book', async ({ page, request }) => {
  const book = await makeBook(request);
  const id = book.id;
  let attempt = 0;
  await page.route(`**/api/books/${id}/cover-search`, route => {
    attempt += 1;
    return attempt === 1
      ? route.fulfill({ json: { provider: 'Open Library', candidates: [], message: 'No matching covers were found. Try changing the title or author.' } })
      : route.fulfill({ status: 503, json: { detail: 'Open Library is temporarily unavailable. Please try again.' } });
  });
  try {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/#' + id);
    await page.getByRole('tab', { name: 'Book details', exact: true }).click();
    await page.getByRole('button', { name: 'Choose a cover', exact: true }).click();
    await page.getByRole('button', { name: 'Search covers', exact: true }).click();
    await expect(page.getByRole('dialog')).toContainText(/No matching covers|No covers found|No covers yet/i);
    await page.getByLabel('Search title', { exact: true }).fill('Another title');
    await page.getByRole('button', { name: 'Search covers', exact: true }).click();
    await expect(page.getByRole('dialog')).toContainText('Open Library is temporarily unavailable. Please try again.');
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
    await page.screenshot({ path: 'test-results/cover-discovery-mobile.png', fullPage: true });
    const unchanged = await (await request.get('/api/books/' + id)).json();
    expect(unchanged.metadata).toEqual(book.metadata);
    expect(unchanged.cover).toEqual(book.cover);
  } finally {
    await request.delete('/api/books/' + id);
  }
});
