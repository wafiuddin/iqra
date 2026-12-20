// Folder writes and the operating system picker are intercepted in these tests.
// The server-side delivery tests exercise real files under a temporary root.
const { test, expect } = require('../../frontend/node_modules/@playwright/test');
const path = require('node:path');
const button = (root, name) => root.getByRole('button', { name, exact: true });
const settings = page => page.getByRole('dialog', { name: 'Library settings' });

async function library(page, { configured = false, fail = false, offline = false } = {}) {
  const writes = [];
  const books = ['moon', 'tide', 'cloud', 'garden'].map((id, i) => ({
    id, filename: id + '.pdf', ...(i === 3 ? { sample: 'garden' } : {}),
    ...(offline && !i ? { folder_copy: { revision: 'folder1', error: 'Folder copy failed.' } } : {}),
    metadata: { title: ['The Moonlight Post Office', 'The Pocket Ocean', 'A Map of the Clouds', 'The Midnight Garden'][i],
      author: 'Iqra Studio', language: 'en' },
    status: 'ready', created_at: '2026-01-0' + (4 - i), updated_at: 'v1', extraction_revision: 'edition-1',
    settings: { mode: 'auto', start_page: 1, cover_page: 1, line_height: 1.55 },
    stats: { pages: 3, chapters: 3, words: 190, images: 0 }, warnings: [],
    exports: i === 2 ? {} : { epub: '/api/books/' + id + '/download/epub', kepub: '/api/books/' + id + '/download/kepub' },
    validation: { status: 'passed', engine: 'EPUBCheck', messages: [] },
  }));
  let folder = { path: configured ? '/Volumes/Books' : '', auto: true, format: 'both', revision: 'folder1',
    available: configured && !offline, chooser: true };
  await page.route('**/api/**', async route => {
    const req = route.request();
    const url = new URL(req.url()).pathname;
    const post = req.method() !== 'GET';
    const json = req.postData() ? req.postDataJSON() : null;
    if (post) writes.push([url, json]);
    const send = data => route.fulfill({ json: data });
    if (url === '/api/health') return send({ kepubify: true, epubcheck: true, ocr_languages: [] });
    if (url === '/api/books') return send(books);
    if (url === '/api/library/folder/choose') return send({ path: '/Volumes/Books' });
    if (url === '/api/library/folder') {
      if (post) folder = { ...folder, ...json, available: !!json.path, revision: 'folder2' };
      return send(folder);
    }
    const book = books.find(item => item.id === url.split('/')[3]);
    if (book && url.endsWith('/assets/cover.jpg')) return route.fulfill({
      path: path.resolve(__dirname, '../../frontend/src/brand/samples/' + book.id + '.svg'),
      contentType: 'image/svg+xml',
    });
    if (book && url.endsWith('/shelf')) {
      book.shelf = { ...json, revision: 'saved' };
      return send(book.shelf);
    }
    if (book && url.endsWith('/save-copy')) {
      if (fail && book.id === 'tide') return route.fulfill({ status: 409, json: { detail: 'The drive is disconnected.' } });
      return send({ files: { epub: book.metadata.title + '.epub' } });
    }
    if (url.endsWith('/notebook')) return send({ revision: 0, entries: [] });
    if (book && url.endsWith('/' + book.id)) return send({ ...book, chapters: [1, 2, 3].map(n => ({
      id: 'chapter' + n, title: 'Letter ' + n, source_page: n,
      blocks: [{ id: 'block' + n, type: 'paragraph', text: 'The moon has sent you letter number ' + n + '.', source_page: n }],
    })) });
    return route.fulfill({ status: 404, json: { detail: 'Unsupported' } });
  });
  await page.goto('/');
  await expect(page.locator('.book-card')).toHaveCount(4);
  return writes;
}

test('collections survive a reload and combine with status, favorites and search', async ({ page }, info) => {
  const writes = await library(page);
  const title = 'The Moonlight Post Office';
  await button(page, 'Organize ' + title).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('radio', { name: 'Want to read' }).check();
  const input = dialog.getByLabel('Collection name');
  await input.fill('Evening reads');
  await input.press('Enter');
  await input.fill('قصص');
  await button(dialog, 'Save changes').click();
  await expect(dialog).toBeHidden();
  expect(writes).toEqual([['/api/books/moon/shelf', { status: 'want', collections: ['Evening reads', 'قصص'], revision: '' }]]);
  await page.reload();
  await button(page, 'Want to read').click();
  await expect(page.locator('.book-card')).toHaveCount(1);
  await button(page, 'All books').click();
  await page.getByLabel('Filter by collection').selectOption('evening reads');
  await expect(page.locator('.book-card')).toHaveCount(1);
  await page.getByLabel('Search your books').fill('قصص');
  await expect(button(page, 'Open ' + title)).toBeVisible();
  await button(page, 'Add ' + title + ' to favorites').click();
  await button(page, 'Favorites').click();
  await button(page, 'Finished').click();
  await button(page, 'Clear filters').click();
  await button(page, 'Organize ' + title).click();
  await button(dialog, 'Evening reads').click();
  await button(dialog, 'Save changes').click();
  await expect(dialog).toBeHidden();
  expect(writes[1][1]).toMatchObject({ revision: 'saved', collections: ['قصص'] });
  await button(page, 'Your library').click();
  await page.getByLabel('Filter by collection').selectOption('قصص');
  await expect(page.locator('.book-card')).toHaveCount(1);
});

test('read opens in focus, keeps the real anchor and resumes from the library', async ({ page }, info) => {
  await library(page);
  await button(page, 'Read The Moonlight Post Office').click();
  await expect(button(page, 'Exit focus')).toBeVisible();
  await button(page, 'Next page').click();
  await expect.poll(() => page.evaluate(() => JSON.parse(localStorage.getItem('iqra-activity-moon'))?.page)).toBe(2);
  await page.keyboard.press('Escape');
  await button(page, 'Back to your library').click();
  await expect(page.getByRole('button', { name: /Continue reading .*PDF page 2/ })).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: info.outputPath('shelf.png'), fullPage: true, animations: 'disabled' });
  await button(page, 'Reading').click();
  await expect(page.locator('.book-card')).toHaveCount(1);
  await button(page, 'All books').click();
  await page.reload();
  await page.getByRole('button', { name: /Continue reading/ }).click();
  await expect(button(page, 'Exit focus')).toBeVisible();
  await expect(page.getByText('The moon has sent you letter number 2.')).toBeVisible();
  await page.keyboard.press('Escape');
  await page.getByRole('tab', { name: 'Book details' }).click();
  await page.getByRole('tab', { name: 'Reading preview' }).click();
  await expect(button(page, 'Focus mode')).toBeVisible();
  await button(page, 'Back to your library').click();
  await button(page, 'Organize The Moonlight Post Office').click();
  await page.getByRole('radio', { name: 'Finished' }).check();
  await button(page.getByRole('dialog'), 'Save changes').click();
  await expect(page.getByRole('button', { name: /Continue reading/ })).toHaveCount(0);
});

test('picker is a draft until saved, bulk copies skip samples and use the committed revision', async ({ page }, info) => {
  const writes = await library(page);
  await button(page, 'Library settings').click();
  const dialog = settings(page);
  await button(dialog, 'Choose folder').click();
  await expect(dialog.getByLabel('Ebook folder', { exact: true })).toHaveValue('/Volumes/Books');
  const consent = dialog.getByRole('checkbox', { name: 'Save 2 existing books too' });
  await expect(consent).not.toBeChecked();
  await consent.check();
  await dialog.getByRole('radio', { name: 'EPUB', exact: true }).check();
  await expect(consent).not.toBeChecked();
  await consent.check();
  await dialog.screenshot({ path: info.outputPath('settings.png'), animations: 'disabled' });
  expect(writes).toHaveLength(1);
  await button(dialog, 'Save settings').click();
  await expect(dialog).toBeHidden();
  expect(writes.map(([url]) => url)).toEqual(['/api/library/folder/choose', '/api/library/folder',
    '/api/books/moon/save-copy', '/api/books/tide/save-copy']);
  expect(writes[1][1]).toEqual({ path: '/Volumes/Books', revision: 'folder1', auto: true, format: 'epub' });
  expect(writes[2][1]).toEqual({ updated_at: 'v1', revision: 'folder2' });
  await button(page, 'Actions for The Moonlight Post Office').click();
  await button(page, 'Ebook folder').click();
  await button(page, 'Save to folder').click();
  await expect(page.getByRole('dialog')).toContainText('The Moonlight Post Office.epub');
  await button(page, 'Close dialog').click();
  await button(page, 'Actions for The Moonlight Post Office').click();
  await button(page, 'Ebook folder').click();
  await expect(page.getByRole('dialog')).toContainText('Saved to folder');
  await button(page, 'Close dialog').click();
  await button(page, 'Library settings').click();
  await button(dialog, 'Disconnect folder').click();
  await button(dialog, 'Save settings').click();
  await expect(dialog).toBeHidden();
  expect(writes.at(-1)[1].path).toBe('');
});

test('an offline folder can be retried without opening the converter or losing the book', async ({ page }) => {
  await library(page, { configured: true, offline: true });
  await expect(page.locator('.folder-problem')).toHaveCount(1);
  await button(page, 'List view').click();
  await button(page, 'Actions for The Moonlight Post Office').click();
  await button(page, 'Ebook folder').click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText('Folder unavailable');
  await button(dialog, 'Save to folder').click();
  await expect(dialog).toContainText('Saved to folder');
  await button(page, 'Close dialog').click();
  await expect(page.locator('.folder-problem')).toHaveCount(0);
  await expect(button(page, 'Read The Moonlight Post Office')).toBeVisible();
});

test('a partial bulk copy reports only failed titles and never changes settings', async ({ page }) => {
  const writes = await library(page, { configured: true, fail: true });
  await button(page, 'Library settings').click();
  await settings(page).getByRole('checkbox', { name: 'Save 2 existing books too' }).check();
  await button(settings(page), 'Save copies').click();
  await expect(settings(page).getByRole('alert')).toContainText('Saved 1 of 2 books');
  await expect(settings(page).getByRole('list')).toContainText('The Pocket Ocean');
  expect(writes.map(([url]) => url)).toEqual(['/api/books/moon/save-copy', '/api/books/tide/save-copy']);
});

test('small screens keep the shelf, organizer and folder path within reach', async ({ page }, info) => {
  await page.setViewportSize({ width: 320, height: 700 });
  await library(page, { configured: true });
  const fits = () => expect.poll(() => page.evaluate(() => Math.max(
    document.documentElement.scrollWidth - innerWidth,
    ...[...document.querySelectorAll('[role="dialog"],.book-card')].map(el => el.scrollWidth - el.clientWidth),
  ))).toBeLessThanOrEqual(1);
  await fits();
  await page.screenshot({ path: info.outputPath('mobile.png'), fullPage: true, animations: 'disabled' });
  await button(page, 'Minimize converter').click();
  await page.reload();
  await expect(button(page, 'Expand converter')).toBeVisible();
  await expect(button(page, 'Choose a PDF')).toBeVisible();
  await fits();
  await button(page, 'Expand converter').click();
  await button(page, 'Organize The Pocket Ocean').click();
  await page.getByLabel('Collection name').fill('س'.repeat(55));
  await button(page.getByRole('dialog'), 'Add').click();
  await fits();
  await button(page.getByRole('dialog'), 'Save changes').click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await fits();
  await button(page, 'List view').click();
  await fits();
  await button(page, 'Library settings').click();
  await expect(page.locator('.toast')).toBeHidden();
  await settings(page).getByLabel('Ebook folder', { exact: true }).fill('/Volumes/' + 'folder'.repeat(45));
  await fits();
  await settings(page).getByRole('checkbox', { name: 'Save automatically' }).uncheck();
  await page.screenshot({ path: info.outputPath('folder-phone.png'), animations: 'disabled' });
});
