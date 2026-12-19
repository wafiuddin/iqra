const { test, expect } = require('../../frontend/node_modules/@playwright/test');

async function bookFixture(request) {
  const book = await (await request.post('/api/demo')).json();
  await expect.poll(async () => (await (await request.get('/api/books/' + book.id)).json()).status,
    { timeout: 60000 }).toBe('ready');
  return (await request.get('/api/books/' + book.id)).json();
}

const idle = { status: 'idle', stage: '', progress: 0, pages_scanned: 0, total_pages: 0 };
const found = {
  title: { value: 'The Hidden Orchard', source: 'page_text', confidence: 'medium', page: 12 },
  author: { value: 'Clara Rivers', source: 'page_text', confidence: 'high', page: 12 },
  search: { pages_scanned: 12, total_pages: 12, complete: true, stop_reason: 'found' },
};

test('metadata scan shows progress, resumes after reload, and applies late-page suggestions explicitly', async ({ page, request }) => {
  const book = await bookFixture(request);
  let started = false;
  let finish = false;
  await page.route(`**/api/books/${book.id}/metadata-scan`, route => {
    if (route.request().method() === 'POST') {
      started = true;
      return route.fulfill({ status: 202, json: { status: 'queued', stage: 'Waiting to scan PDF', progress: 0, pages_scanned: 0, total_pages: 12 } });
    }
    return route.fulfill({ json: !started ? idle : !finish
      ? { status: 'processing', stage: 'Reading page 4 of 12', progress: 33, pages_scanned: 4, total_pages: 12 }
      : { status: 'ready', stage: 'Title and author found', progress: 100, pages_scanned: 12, total_pages: 12, result: found } });
  });
  try {
    await page.goto('/#' + book.id);
    await page.getByRole('tab', { name: 'Book details', exact: true }).click();
    await page.getByRole('button', { name: 'Detect from PDF', exact: true }).click();
    await expect(page.getByText('Checked 4 of 12 pages', { exact: false })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Detect from PDF', exact: true })).toBeDisabled();
    await expect(page.getByLabel('Book title', { exact: true })).toHaveValue(book.metadata.title);
    await page.reload();
    await page.getByRole('tab', { name: 'Book details', exact: true }).click();
    await expect(page.getByText('Checked 4 of 12 pages', { exact: false })).toBeVisible();
    await page.screenshot({ path: 'test-results/metadata-scan-progress.png', fullPage: true });
    finish = true;
    await expect(page.getByRole('button', { name: 'Use detected title', exact: true })).toBeVisible();
    await expect(page.getByLabel('Book title', { exact: true })).toHaveValue(book.metadata.title);
    await expect(page.getByLabel('Author', { exact: true })).toHaveValue(book.metadata.author);
    await page.getByRole('button', { name: 'Use detected title', exact: true }).click();
    await page.getByRole('button', { name: 'Use detected author', exact: true }).click();
    await expect(page.getByLabel('Book title', { exact: true })).toHaveValue('The Hidden Orchard');
    await expect(page.getByLabel('Author', { exact: true })).toHaveValue('Clara Rivers');
    expect((await (await request.get('/api/books/' + book.id)).json()).metadata).toEqual(book.metadata);
    await page.getByRole('button', { name: 'Save book details', exact: true }).click();
    await expect(page.getByText('All changes saved.', { exact: true })).toBeVisible();
    expect((await (await request.get('/api/books/' + book.id)).json()).metadata.title).toBe('The Hidden Orchard');
  } finally {
    await request.delete('/api/books/' + book.id);
  }
});

test('exhausted and failed metadata scans report their boundary without replacing saved details', async ({ page, request }) => {
  const book = await bookFixture(request);
  let attempts = 0;
  await page.route(`**/api/books/${book.id}/metadata-scan`, route => {
    if (route.request().method() === 'POST') {
      attempts += 1;
      return route.fulfill({ status: 202, json: { status: 'queued', stage: 'Waiting to scan', progress: 0, pages_scanned: 0, total_pages: 12 } });
    }
    return route.fulfill({ json: attempts === 0 ? idle : attempts === 1
      ? { status: 'ready', stage: 'Reached the end of the PDF', progress: 100, pages_scanned: 12, total_pages: 12,
          result: { title: { value: 'Archive scan', source: 'filename', confidence: 'low' },
            author: { value: '', source: 'none', confidence: 'low' },
            search: { pages_scanned: 12, total_pages: 12, complete: true, stop_reason: 'end' } } }
      : { status: 'error', stage: 'Scan interrupted', progress: 0, pages_scanned: 0, total_pages: 12,
          error: 'The PDF scan was interrupted. Try again.' } });
  });
  try {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/#' + book.id);
    await page.getByRole('tab', { name: 'Book details', exact: true }).click();
    await page.getByRole('button', { name: 'Detect from PDF', exact: true }).click();
    await expect(page.getByText(/Reached the end of the PDF/).last()).toBeVisible();
    await expect(page.getByRole('button', { name: 'Use detected author', exact: true })).toHaveCount(0);
    await expect(page.getByLabel('Author', { exact: true })).toHaveValue(book.metadata.author);
    await page.getByRole('button', { name: 'Detect from PDF', exact: true }).click();
    await expect(page.getByRole('alert')).toContainText('The PDF scan was interrupted. Try again.');
    await expect(page.getByRole('button', { name: 'Detect from PDF', exact: true })).toBeEnabled();
    expect((await (await request.get('/api/books/' + book.id)).json()).metadata).toEqual(book.metadata);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
  } finally {
    await request.delete('/api/books/' + book.id);
  }
});
