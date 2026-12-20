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
    await expect(page.getByRole('progressbar', { name: 'Exporting ebook' })).toBeVisible();
    await expect(page.getByRole('dialog')).toHaveCount(0);
    await expect(page.getByRole('dialog').getByRole('link', { name: /Download KEPUB/ })).toBeVisible({ timeout: 60000 });
    const book = await (await request.get('/api/books/' + id)).json();
    expect(book.validation.status).toBe('passed');
    expect(book.validation.engine).toBe('EPUBCheck');
    const savedBlocks = book.chapters.flatMap(c => c.blocks);
    const counts = {blocks: savedBlocks.length, images: savedBlocks.filter(b => b.type === 'image').length};
    expect(book.validation.content).toEqual({epub: counts, kepub: counts});
    const report = page.getByRole('region', {name:'Saved content check'});
    await expect(report.getByRole('listitem')).toHaveCount(2);
    await expect(report).toContainText(counts.blocks + ' blocks');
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

for (const [sample, language, direction, category] of [
  ['arabic', 'ar', 'rtl', 'Arabic & Jawi'], ['jawi', 'ms-Arab', 'rtl', 'Arabic & Jawi'],
  ['comic', 'en', 'ltr', 'Comics & manga'], ['manga', 'en', 'rtl', 'Comics & manga'],
]) {
  test(`${sample} opens the converted example, tracks the PDF and keeps a local copy`, async ({ page, request }) => {
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    const created = await visitFreshShelf(page);
    const button = name => page.getByRole('button', { name, exact: true });
    await button('Samples').click();
    await button(category).click();
    const card = page.locator(`.sample-card[data-color="${sample}"]`);
    await expect.poll(() => card.locator('img').evaluate(image => image.naturalWidth)).toBeGreaterThan(300);
    await card.click();
    try {
      const source = page.getByRole('spinbutton', { name: 'Source page' });
      await expect(source).toHaveValue('2', { timeout: 60000 });
      const id = new URL(page.url()).hash.slice(1);
      expect(created.has(id)).toBe(true);
      const book = await (await request.get('/api/books/' + id)).json();
      expect(book.sample).toBe(sample);
      expect(book.metadata.language).toBe(language);
      expect(book.validation.status).toBe('passed');
      const links = page.getByRole('navigation', { name: 'Sample downloads' });
      for (const [label, endpoint] of [['Source PDF', '/api/books/' + id + '/source'], ['EPUB', book.exports.epub], ['KEPUB', book.exports.kepub]]) {
        const link = links.getByRole('link', { name: label, exact: true });
        await expect(link).toHaveAttribute('href', endpoint);
        const pending = page.waitForEvent('download');
        await link.click();
        const download = await pending;
        expect(await download.failure()).toBeNull();
        expect(fs.readFileSync(await download.path()).equals(await (await request.get(endpoint)).body())).toBe(true);
      }
      await expect(page.locator('.iqra-reader')).toHaveAttribute('data-reading-direction', direction);
      const fixed = language === 'en';
      for (const number of [1, 2, 3, 4]) {
        await source.fill(String(number));
        const preview = page.locator('.source-image img');
        await expect(preview).toHaveAttribute('alt', 'Original PDF page ' + number);
        await expect.poll(() => preview.evaluate(img => img.complete && img.naturalWidth > 0)).toBe(true);
        expect(await preview.evaluate(img => {
          const frame = img.closest('.source-image').getBoundingClientRect();
          const sheet = img.getBoundingClientRect();
          return sheet.bottom <= frame.bottom && sheet.right <= frame.right;
        })).toBe(true);
        if (fixed) {
          const image = page.locator('.sheet-view img');
          await expect(image).toHaveAttribute('src', new RegExp('page-' + number + '[.]jpg'));
          await expect.poll(() => image.evaluate(img => img.naturalHeight)).toBe(1800);
          await expect(image).toHaveCSS('object-fit', 'contain');
          await expect(page.getByTestId('reader-page-position')).toHaveText('Page ' + number + ' of 4');
        } else if (number > 1) {
          const body = page.locator('.ereader-content');
          await expect(body).toHaveAttribute('lang', language);
          await expect(body.locator('h1')).toHaveAttribute('dir', 'rtl');
          const actual = await body.locator('[data-block-id]').allTextContents();
          expect(actual).toEqual(book.chapters[number - 1].blocks.map(block => block.text));
          await expect(page.locator('.ereader-page-footer')).toContainText('Chapter ' + (number-1) + ' of 3');
        }
      }
      await source.fill('2');
      if (fixed) {
        await page.keyboard.press('Tab');
        await page.locator('.ereader-viewport').focus();
        await page.keyboard.press(direction === 'rtl' ? 'ArrowLeft' : 'ArrowRight');
        await expect(source).toHaveValue('3');
        await button('Zoom in').click();
        await expect(page.locator('.sheet-view')).toHaveClass(/zoomed/);
        await expect.poll(() => page.locator('.sheet-view').evaluate(v => v.scrollWidth / v.clientWidth)).toBeGreaterThan(1.8);
        await page.keyboard.press('Escape');
        await expect(button('Zoom in')).toBeVisible();
        await page.reload();
        await expect(page.getByTestId('reader-page-position')).toHaveText('Page 3 of 4');
        await button('Compare PDF').click();
        await expect(source).toHaveValue('3');
      }
      await button('Reader').click();
      await page.setViewportSize({ width: 320, height: 720 });
      await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(1);
      expect(await page.locator('.ereader-viewport').evaluate(view =>
        view.getBoundingClientRect().bottom <= document.querySelector('.ereader-page-footer').getBoundingClientRect().top + 1)).toBe(true);
      if (fixed) {
        const sheet = page.locator('.sheet-view');
        await sheet.scrollIntoViewIfNeeded();
        const box = await sheet.boundingBox();
        await sheet.click({ position: { x: box.width * (direction === 'rtl' ? .1 : .9), y: box.height / 2 } });
        await expect(page.getByTestId('reader-page-position')).toHaveText('Page 4 of 4');
        await page.getByRole('tab', { name: 'Book details' }).click();
        await page.getByRole('combobox', { name: /Page turns/ }).selectOption(direction === 'rtl' ? 'ltr' : 'rtl');
        await button('Save book details').click();
        await expect(page.getByText('All changes saved.', { exact: true })).toBeVisible();
        await page.getByRole('tab', { name: 'Reading preview' }).click();
        await expect(page.locator('.iqra-reader')).toHaveAttribute('data-reading-direction', direction === 'rtl' ? 'ltr' : 'rtl');
        await expect(page.locator('.sample-outcome')).toContainText(direction === 'rtl' ? 'Left to right' : 'Right to left');
        await expect(page.locator('.sample-outcome')).not.toContainText(direction === 'rtl' ? 'Right to left' : 'Left to right');
        await expect(links.getByRole('link')).toHaveCount(1);
      }
      await button('Back to your library').click();
      await button('Samples').click();
      await card.click();
      await expect(page.getByRole('tab', { name: 'Reading preview' })).toBeVisible();
      expect(new URL(page.url()).hash).toBe('#' + id);
      expect(created.size).toBe(1);
      expect(errors).toEqual([]);
    } finally {
      for (const id of created) await request.delete('/api/books/' + id);
    }
  });
}
