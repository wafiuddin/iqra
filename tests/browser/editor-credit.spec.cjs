const { test, expect } = require('../../frontend/node_modules/@playwright/test');

for (const [role, prefix] of [['editor', 'Edited by'], ['compiler', 'Compiled by']]) {
test(`${role} credits are labelled accurately and applied without replacing an unsaved title`, async ({ page, request }) => {
  const created = await request.post('/api/demo');
  expect(created.status()).toBe(202);
  const initial = await created.json();
  await expect.poll(async () => (await (await request.get('/api/books/' + initial.id)).json()).status,
    { timeout: 60000 }).toBe('ready');
  const book = await (await request.get('/api/books/' + initial.id)).json();
  const contributors = 'Mira Tan and Daniel Lee';
  let started = false;
  await page.route(`**/api/books/${book.id}/metadata-scan`, route => {
    if (route.request().method() === 'POST') {
      started = true;
      return route.fulfill({ status: 202, json: {
        status: 'queued', stage: 'Waiting to scan PDF', progress: 0, pages_scanned: 0, total_pages: 8,
      } });
    }
    return route.fulfill({ json: started ? {
      status: 'ready', stage: 'Search complete', progress: 100, pages_scanned: 6, total_pages: 8,
      result: {
        title: { value: 'Collected Essays', source: 'ocr', confidence: 'high', page: 6 },
        author: { value: contributors, source: 'ocr', confidence: 'high', page: 6, role,
          evidence: `${prefix} ${contributors}` },
        search: { pages_scanned: 6, total_pages: 8, complete: true, stop_reason: 'found' },
      },
    } : { status: 'idle', stage: '', progress: 0, pages_scanned: 0, total_pages: 0 } });
  });
  try {
    await page.goto('/#' + book.id);
    await page.getByRole('tab', { name: 'Book details', exact: true }).click();
    await page.getByLabel('Book title', { exact: true }).fill('My annotated edition');
    await page.getByLabel('Author', { exact: true }).fill('My unsaved credit');
    await page.getByRole('button', { name: 'Detect from PDF', exact: true }).click();

    const panel = page.getByRole('region', { name: 'PDF title and author detection' });
    await expect(panel.getByRole('button', { name: `Use ${role} credit`, exact: true })).toBeVisible();
    await expect(panel.getByText(`${role.toUpperCase()} CREDIT`, { exact: true })).toBeVisible();
    await expect(panel.getByText(role === 'editor' ? 'COMPILER CREDIT' : 'EDITOR CREDIT', { exact: true })).toHaveCount(0);
    await expect(panel).toContainText(`Credited as ${role}. Applying this fills the Author field.`);
    await expect(panel).toContainText(`Checked 6 of 8 pages. Title and ${role} credit found.`);
    await expect(panel).not.toContainText('Title and author found.');
    await expect(panel.getByRole('button', { name: 'Use detected author', exact: true })).toHaveCount(0);
    await expect(page.getByLabel('Book title', { exact: true })).toHaveValue('My annotated edition');
    await expect(page.getByLabel('Author', { exact: true })).toHaveValue('My unsaved credit');

    await panel.getByRole('button', { name: `Use ${role} credit`, exact: true }).click();
    await expect(page.getByLabel('Author', { exact: true })).toHaveValue(contributors);
    await expect(page.getByLabel('Book title', { exact: true })).toHaveValue('My annotated edition');
    await expect(panel.getByRole('button', { name: 'Use detected title', exact: true })).toBeVisible();
    expect((await (await request.get('/api/books/' + book.id)).json()).metadata).toEqual(book.metadata);
    await page.screenshot({ path: `test-results/metadata-${role}-credit.png`, fullPage: true });

    await page.getByRole('button', { name: 'Save book details', exact: true }).click();
    await expect(page.getByText('All changes saved.', { exact: true })).toBeVisible();
    const saved = await (await request.get('/api/books/' + book.id)).json();
    expect(saved.metadata.title).toBe('My annotated edition');
    expect(saved.metadata.author).toBe(contributors);
  } finally {
    await request.delete('/api/books/' + book.id);
  }
});
}
