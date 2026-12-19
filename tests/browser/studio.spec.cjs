const { test, expect } = require('../../frontend/node_modules/@playwright/test');
const fs = require('node:fs');
const path = require('node:path');

// Sample cards reopen saved copies. Only show projects created by this test.
async function visitFreshShelf(page) {
  const created = new Set();
  await page.route('**/api/demo*', async route => {
    const response = await route.fetch();
    if (response.status() === 202) created.add((await response.json()).id);
    await route.fulfill({ response });
  });
  await page.route('**/api/books', async route => {
    if (route.request().method() !== 'GET') return route.continue();
    if (!created.size) return route.fulfill({ json: [] });
    const response = await route.fetch();
    await route.fulfill({ json: (await response.json()).filter(book => created.has(book.id)) });
  });
  await page.goto('/');
  return created;
}

test('desktop studio edits a real PDF and downloads validated EPUB and KEPUB', async ({ page, request }, testInfo) => {
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const created = await visitFreshShelf(page);
  await expect(page.getByRole('heading', { name: /Big stories/ })).toBeVisible();
  await page.screenshot({ path: 'test-results/library-desktop.png', fullPage: true });
  await page.getByRole('button', { name: 'Try a sample book' }).click();
  await expect(page.getByRole('tab', { name: 'Edit chapters' })).toBeVisible({ timeout: 60000 });
  const id = new URL(page.url()).hash.slice(1);
  expect(created.has(id)).toBe(true);
  try {
    await page.locator('.chapter-list button').nth(1).click();
    await page.getByRole('button', { name: 'Compare PDF', exact: true }).click();
    await expect(page.getByLabel('Source page', { exact: true })).toHaveValue('2');
    await expect(page.locator('.source-image img')).toBeVisible();
    await page.screenshot({ path: 'test-results/studio-compare.png', fullPage: true });
    await page.getByRole('tab', { name: 'Edit chapters' }).click();
    const correction = 'A carefully edited paragraph. This exact text must survive the ebook export.';
    await page.getByLabel('Block 2 text', { exact: true }).fill(correction);
    await page.getByRole('tab', { name: 'Book details' }).click();
    await page.getByLabel('Book title', { exact: true }).fill('Browser-tested edition');
    await page.getByRole('button', { name: 'Save book details' }).click();
    await expect(page.getByRole('heading', { name: 'Browser-tested edition', exact: true })).toBeVisible();
    await expect(page.getByText('All changes saved.', { exact: true })).toBeVisible();
    await page.reload();
    await expect(page.getByRole('heading', { name: 'Browser-tested edition', exact: true })).toBeVisible();
    await page.getByRole('button', { name: 'Export book', exact: true }).click();
    await expect(page.getByRole('dialog')).toBeVisible();
    await page.getByRole('button', { name: 'Make my ebooks', exact: true }).click();
    await expect(page.getByRole('dialog').getByRole('link', { name: /Download KEPUB/ })).toBeVisible({ timeout: 60000 });
    const book = await (await request.get('/api/books/' + id)).json();
    expect(book.validation.status).toBe('passed');
    expect(book.validation.engine).toBe('EPUBCheck');
    expect(book.validation.messages.join('\n')).toContain('KEPUB:');
    expect(book.chapters.flatMap(c => c.blocks).some(b => b.text === correction)).toBe(true);
    for (const format of ['EPUB', 'KEPUB']) {
      const downloadPromise = page.waitForEvent('download');
      await page.getByRole('dialog').getByRole('link', { name: new RegExp('Download ' + format) }).click();
      const download = await downloadPromise;
      expect(download.suggestedFilename()).toMatch(format === 'KEPUB' ? /\.kepub\.epub$/ : /\.epub$/);
      const saved = testInfo.outputPath(download.suggestedFilename());
      await download.saveAs(saved);
      expect(fs.readFileSync(saved).subarray(0, 2).toString()).toBe('PK');
    }
    await page.screenshot({ path: 'test-results/export-desktop.png', fullPage: true });
    expect(errors).toEqual([]);
  } finally {
    await request.delete('/api/books/' + id);
  }
});

test('actual file upload, range settings, preview and editing work together', async ({ page, request }) => {
  const sample = await (await request.post('/api/demo')).json();
  await expect.poll(async () => (await (await request.get('/api/books/' + sample.id)).json()).status, { timeout: 60000 }).toBe('ready');
  const source = await (await request.get('/api/books/' + sample.id + '/source')).body();
  let id;
  try {
    await page.goto('/');
    await page.getByLabel('Upload PDF', { exact: true }).setInputFiles({ name: 'Uploaded sample.pdf', mimeType: 'application/pdf', buffer: source });
    await expect(page.getByRole('tab', { name: 'Conversion', exact: true })).toBeVisible({ timeout: 60000 });
    id = new URL(page.url()).hash.slice(1);
    await page.getByRole('tab', { name: 'Conversion', exact: true }).click();
    const language = page.getByRole('combobox', { name: 'Recognition language' });
    await expect(language).toHaveValue('auto');
    const health = await (await request.get('/api/health')).json();
    const multilingual = ['eng', 'msa', 'ind'].every(code => health.ocr_languages.includes(code));
    if (multilingual) {
      const names = { eng: 'English', msa: 'Malay', ind: 'Indonesian', ara: 'Arabic', jawi: 'Jawi (Malay)' };
      const labels = new Intl.ListFormat('en-GB').format(health.ocr_auto_languages.map(code => code === 'jawi' ? 'Jawi' : names[code]));
      await expect(page.getByText(`Checks for ${labels}.`)).toBeVisible();
      for (const code of ['ara', 'jawi']) {
        if (health.ocr_languages.includes(code)) {
          await language.selectOption({ label: names[code] });
          await expect(language).toHaveValue(code);
        }
      }
      await language.selectOption({ label: 'Malay' });
      await expect(language).toHaveValue('msa');
      await language.selectOption({ label: 'Indonesian' });
      await expect(language).toHaveValue('ind');
    }
    await page.getByLabel('First page', { exact: true }).fill('4');
    await page.getByLabel('Last page', { exact: false }).fill('5');
    page.once('dialog', dialog => dialog.accept());
    await page.getByRole('button', { name: 'Apply & rebuild book' }).click();
    await expect(page.getByRole('tab', { name: 'Reading preview' })).toBeVisible({ timeout: 60000 });
    await page.getByRole('button', { name: 'Compare PDF', exact: true }).click();
    await expect(page.getByLabel('Source page', { exact: true })).toHaveValue('4');
    const rebuilt = await (await request.get('/api/books/' + id)).json();
    expect(rebuilt.settings.ocr_language).toBe(multilingual ? 'ind' : 'auto');
    await expect(page.getByRole('button', { name: 'Previous source page', exact: true })).toBeDisabled();
    await page.getByRole('button', { name: 'Next source page', exact: true }).click();
    await expect(page.getByLabel('Source page', { exact: true })).toHaveValue('5');
    await expect(page.getByRole('button', { name: 'Next source page', exact: true })).toBeDisabled();
    await expect(page.locator('.source-image img')).toBeVisible();
    await page.getByRole('tab', { name: 'Book details' }).click();
    await page.getByLabel('Author', { exact: true }).fill('Range review');
    await page.getByRole('button', { name: 'Save book details' }).click();
    await expect(page.getByText('All changes saved.', { exact: true })).toBeVisible();
  } finally {
    if (id) await request.delete('/api/books/' + id);
    await request.delete('/api/books/' + sample.id);
  }
});

test('mobile library and studio fit the viewport', async ({ page, request }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const created = await visitFreshShelf(page);
  await expect(page.getByRole('heading', { name: /Big stories/ })).toBeVisible();
  await page.screenshot({ path: 'test-results/library-mobile.png', fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
  const sample = page.locator('.sample-card').filter({ hasText: 'The Pocket Ocean' });
  await page.getByRole('button', { name: 'Samples', exact: true }).click();
  await sample.click();
  await expect(page.getByRole('tab', { name: 'Reading preview' })).toBeVisible({ timeout: 60000 });
  const id = new URL(page.url()).hash.slice(1);
  expect(created.has(id)).toBe(true);
  try {
    await expect(page.getByRole('heading', { name: 'The Pocket Ocean', exact: true }).first()).toBeVisible();
    await page.getByRole('button', { name: 'Back to your library' }).click();
    await expect(page.getByRole('button', { name: 'Open The Pocket Ocean' })).toBeVisible();
    await page.getByRole('button', { name: 'Actions for The Pocket Ocean' }).click();
    const download = page.waitForEvent('download');
    await page.getByRole('link', { name: 'Download EPUB' }).click();
    expect((await download).suggestedFilename()).toMatch(/\.epub$/);
    await page.getByRole('button', { name: 'Samples', exact: true }).click();
    await sample.click();
    await expect(page.getByRole('tab', { name: 'Reading preview' })).toBeVisible();
    expect(new URL(page.url()).hash).toBe('#' + id);
    expect(created.size).toBe(1);
    await page.locator('.chapter-list button').nth(1).click();
    await page.screenshot({ path: 'test-results/studio-mobile.png', fullPage: true });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
    await page.getByRole('button', { name: 'Export book', exact: true }).click();
    await expect(page.getByRole('dialog')).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
  } finally {
    await request.delete('/api/books/' + id);
  }
});
