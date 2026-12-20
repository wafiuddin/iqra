const { test, expect } = require('../../frontend/node_modules/@playwright/test');

const epub = '/api/books/export-check/download/epub';
const kepub = '/api/books/export-check/download/kepub';
const validation = {
  status: 'passed', engine: 'EPUBCheck', messages: [],
  content: { epub: { blocks: 8, images: 2 }, kepub: { blocks: 8, images: 2 } },
};

async function studio(page, changes = {}) {
  const writes = [];
  const book = {
    id: 'export-check', status: 'ready', filename: 'Dawn.pdf', stage: 'Ready', progress: 100,
    created_at: '2026-01-01', updated_at: '2026-01-01',
    metadata: { title: 'Dawn', author: 'Mira', language: 'en', description: '' },
    settings: { mode: 'auto', cover_page: null, start_page: 1, line_height: 1.55 },
    stats: { pages: 1, total_pages: 1, images: 1, chapters: 1, words: 5 },
    cover: { source: 'none' }, warnings: [],
    chapters: [{ id: 'intro', title: 'Dawn', source_page: 1,
      blocks: [{ id: 'one', type: 'paragraph', source_page: 1, text: 'The day had just begun.' }] }],
    exports: { epub, kepub }, validation, ...changes,
  };
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname;
    const method = route.request().method();
    if (method === 'PUT' && path === '/api/books/' + book.id) {
      const edit = route.request().postDataJSON();
      writes.push([method, edit.metadata.title]);
      Object.assign(book, edit, { exports: {}, validation: { status: 'not_run', messages: [] } });
      return route.fulfill({ json: book });
    }
    if (method === 'POST' && path === '/api/books/' + book.id + '/export') {
      writes.push([method, route.request().postDataJSON().format]);
      Object.assign(book, { exports: { epub }, validation: { ...validation, content: { epub: { blocks: 1, images: 0 } } } });
      return route.fulfill({ json: { ...book, status: 'exporting', stage: 'Preparing export', progress: 20 } });
    }
    if (method !== 'GET') return route.fulfill({ status: 405 });
    if (path === '/api/health') return route.fulfill({ json: { status: 'ok', kepubify: true, ocr_languages: [] } });
    if (path === '/api/library/folder') return route.fulfill({ json: {
      path: '', auto: true, format: 'both', available: false, chooser: false, revision: '',
    } });
    if (path === '/api/books') return route.fulfill({ json: [book] });
    if (path === '/api/books/' + book.id) return route.fulfill({ json: book });
    if (path.endsWith('/metadata-scan')) return route.fulfill({ json: { status: 'idle' } });
    return route.fulfill({ status: 404 });
  });
  await page.goto('/#' + book.id);
  return writes;
}

async function openExport(page) {
  await page.getByRole('button', { name: 'Export book', exact: true }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toBeVisible();
  return dialog;
}

const check = dialog => dialog.getByRole('region', { name: 'Saved content check' });

test('matches each archive against the saved book and clears stale results after editing', async ({ page }) => {
  const writes = await studio(page);
  const dialog = await openExport(page);
  await expect(dialog.getByRole('heading')).toHaveText('Ready for your e-reader');
  const result = check(dialog);
  await expect(result).toContainText('Matched your saved book');
  await expect(result.getByRole('listitem')).toHaveText([/EPUB\s*8 blocks · 2 images/, /KEPUB\s*8 blocks · 2 images/]);
  await expect(result).toContainText('Check OCR accuracy against the PDF');
  await page.keyboard.press('Escape');
  await page.getByRole('tab', { name: 'Book details' }).click();
  await page.getByLabel('Book title', { exact: true }).fill('New dawn');
  await openExport(page);
  await expect(dialog).toContainText('Your current edits will be saved');
  await expect(dialog.getByRole('link')).toHaveCount(0);
  await expect(check(dialog)).toHaveCount(0);
  await expect(dialog).not.toContainText('checks passed');
  await dialog.getByRole('radio', { name: /Widely supported/ }).check();
  await dialog.getByRole('button', { name: 'Make my ebook', exact: true }).click();
  await expect(dialog).toBeHidden();
  await expect(check(dialog)).toContainText('1 block · 0 images');
  await expect(check(dialog)).not.toContainText('KEPUB');
  expect(writes).toEqual([['PUT', 'New dawn'], ['POST', 'epub']]);
});

test('320px export fits a single checked file and omits counts for absent downloads', async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 320, height: 700 });
  await studio(page, { exports: { epub }, validation: { ...validation, content: {
    epub: { blocks: 1, images: 0 }, kepub: { blocks: 123, images: 22 },
  } } });
  const dialog = await openExport(page);
  const result = check(dialog);
  await result.scrollIntoViewIfNeeded();
  await expect(result.getByRole('listitem')).toHaveCount(1);
  await expect(result).toContainText('1 block · 0 images');
  await expect(result).not.toContainText('KEPUB');
  await expect(dialog.getByRole('link', { name: /Download EPUB/ })).toBeVisible();
  expect(await dialog.evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
  expect(await result.evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
  await page.screenshot({ path: testInfo.outputPath('matched-content-mobile.png') });
});

test('a failed pair keeps the usable download and report without claiming success', async ({ page }) => {
  await studio(page, { exports: { epub }, error: 'KEPUB needs attention.',
    validation: { ...validation, status: 'failed', messages: ['KEPUB content differs.'] } });
  const dialog = await openExport(page);
  await expect(dialog.getByRole('heading')).toHaveText('Export book');
  await expect(dialog.getByRole('alert')).toHaveText('KEPUB needs attention.');
  await expect(dialog.getByRole('link', { name: /Download EPUB/ })).toBeVisible();
  await expect(check(dialog)).toHaveCount(0);
  await expect(dialog).not.toContainText('Your next read is ready');
  await dialog.getByText('View validation report').click();
  await expect(dialog.getByText('KEPUB content differs.')).toBeVisible();
});

for (const [name, changes, message] of [
  ['older edition', { validation: { ...validation, content: undefined } }, 'EPUBCheck checks passed.'],
  ['unchecked edition', { validation: { ...validation, status: 'not_run' } }, 'Full EPUB validation has not run.'],
  ['failed operation', { error: 'Export interrupted.' }, 'Export interrupted.'],
]) {
  test(name + ' never infers a content match', async ({ page }) => {
    await studio(page, changes);
    const dialog = await openExport(page);
    await expect(dialog).toContainText(message);
    await expect(check(dialog)).toHaveCount(0);
  });
}
