const { test, expect } = require('../../frontend/node_modules/@playwright/test');

function book(id, title = id) {
  const date = '2026-01-25T00:00:00Z';
  return {
    id, filename: id + '.pdf', status: 'ready', created_at: date, updated_at: date,
    metadata: { title, author: 'Ali', language: 'en' }, cover: { source: 'none' },
    stats: { pages: 7, chapters: 2 }, exports: { epub: '/epub', kepub: '/kepub' },
    validation: { status: 'passed' }, warnings: [],
  };
}
const button = (scope, name) => scope.getByRole('button', { name, exact: true });
const backup = { name: 'book.iqra.zip', mimeType: 'application/zip', buffer: Buffer.from('fixture') };

// All requests stay inside this page. The backend tests check real ZIP contents and restore integrity.
async function openShelf(page, books, options = {}) {
  const requests = [];
  await page.route('**/api/**', route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === '/api/health') return route.fulfill({ json: { status: 'ok', ocr_languages: [] } });
    if (path === '/api/books') return route.fulfill({ json: books });
    requests.push(request);
    if (path === '/api/library/usage') {
      if (options.unavailable) return route.fulfill({ status: 500, json: { detail: 'Unavailable' } });
      const rows = books.map(({ id }) => ({ id, source: 1024, current: 2048, undo: 1024, total: 4096 }));
      return route.fulfill({ json: { books: rows, total: rows.length * 4096 } });
    }
    if (path === '/api/restore') {
      if (options.invalid) return route.fulfill({ status: 400, json: { detail: 'Invalid backup.' } });
      return route.fulfill({ status: 201, json: { ...book('restored', 'The new copy'), exports: {} } });
    }
    if (path.endsWith('/backup') || path === '/api/library/download') {
      if (options.busy) return route.fulfill({ status: 409, json: { detail: 'This book is busy.' } });
      return route.fulfill({ contentType: 'application/zip', body: backup.buffer });
    }
    return route.fulfill({ status: 405, json: { detail: 'Unexpected request' } });
  });
  await page.goto('/');
  const trigger = button(page, 'Manage library');
  await expect(trigger).toBeVisible();
  expect(requests).toHaveLength(0);
  await trigger.click();
  const dialog = page.getByRole('dialog', { name: 'Manage library' });
  await expect(dialog).toBeVisible();
  return { requests, dialog, trigger };
}

test('storage, optional backup, validated exports and selection reset', async ({ page }) => {
  const options = { busy: true };
  const { dialog, requests, trigger } = await openShelf(page, [
    book('red', 'Red hill'), { ...book('blue'), exports: { epub: '/epub' } },
    { ...book('bad'), validation: { status: 'failed' } }, { ...book('pending'), batch_status: 'pending' },
    { ...book('failed'), status: 'error' },
  ], options);
  await expect(dialog.getByText('20 KiB used')).toBeVisible();
  await expect(dialog.getByText('4 KiB · PDF 1 KiB · Current 2 KiB · Undo 1 KiB')).toHaveCount(5);
  expect(requests.every(req => req.url().endsWith('/library/usage'))).toBe(true);
  await expect(button(dialog, 'Back up failed')).toHaveCount(0);
  await button(dialog, 'Back up Red hill').click();
  await expect(dialog.getByRole('alert')).toHaveText('This book is busy.');
  options.busy = false;
  const backingUp = page.waitForEvent('download');
  await button(dialog, 'Back up Red hill').click();
  expect((await backingUp).suggestedFilename()).toBe('book.iqra.zip');
  expect(requests.at(-1).url()).toMatch(/\/api\/books\/red\/backup$/);
  await button(dialog, 'Download ebooks').click();
  await expect(dialog.getByRole('checkbox')).toHaveCount(2);
  await button(dialog, 'Clear selection').click();
  await expect(button(dialog, 'Download ZIP')).toBeDisabled();
  await dialog.getByRole('checkbox', { name: 'blue' }).check();
  const downloading = page.waitForEvent('download');
  await button(dialog, 'Download ZIP').click();
  expect((await downloading).suggestedFilename()).toBe('iqra-epub.zip');
  expect(requests.at(-1).postDataJSON()).toEqual({ format: 'epub', ids: ['blue'] });
  await dialog.getByLabel('Ebook format').selectOption('kepub');
  await expect(dialog.getByRole('checkbox')).toHaveCount(1);
  await expect(dialog.getByRole('checkbox', { name: 'Red hill' })).toBeChecked();
  await page.keyboard.press('Escape');
  await expect(trigger).toBeFocused();
  await trigger.click();
  await expect(dialog.getByText('20 KiB used')).toBeVisible();
  await button(dialog, 'Download ebooks').click();
  await expect(dialog.getByLabel('Ebook format')).toHaveValue('epub');
  await expect(dialog.getByText('2 of 2 selected', { exact: false })).toBeVisible();
});

test('restore works from a 320px empty shelf even if usage failed', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  const options = { invalid: true, unavailable: true };
  const { requests, dialog } = await openShelf(page, [], options);
  await expect(dialog.getByText('Storage unavailable')).toBeVisible();
  await expect(dialog.getByText('Your library is empty.')).toBeVisible();
  await button(dialog, 'Download ebooks').click();
  await expect(dialog.getByText(/No EPUB files ready/)).toBeVisible();
  await expect(button(dialog, 'Download ZIP')).toBeDisabled();
  await button(dialog, 'Storage & backups').click();
  expect(await dialog.evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
  const input = dialog.locator('input[type=file]');
  await input.setInputFiles({ ...backup, name: 'wrong.pdf' });
  await expect(dialog.getByRole('alert')).toContainText('512 MiB');
  expect(requests.some(req => req.method() === 'POST')).toBe(false);
  await input.setInputFiles(backup);
  await expect(dialog.getByRole('alert')).toHaveText('Invalid backup.');
  options.invalid = false;
  const chooser = page.waitForEvent('filechooser');
  await button(dialog, 'Restore backup').click();
  await (await chooser).setFiles(backup);
  await expect(dialog).toBeHidden();
  await expect(button(page, 'Open The new copy')).toBeVisible();
  const request = requests.at(-1);
  expect(request.method()).toBe('POST');
  expect(request.postDataBuffer().toString()).toContain('name="file"; filename="book.iqra.zip"');
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(1);
});

test('ebook bundles are limited to 200 books and allow changing the selection', async ({ page }) => {
  const { dialog, requests } = await openShelf(page, Array.from({ length: 201 }, (_, i) => book('title-' + i)));
  await button(dialog, 'Download ebooks').click();
  await dialog.getByLabel('Ebook format').selectOption('kepub');
  const checkboxes = dialog.getByRole('checkbox');
  await expect(checkboxes.last()).toBeDisabled();
  await checkboxes.first().uncheck();
  await checkboxes.last().check();
  const downloading = page.waitForEvent('download');
  await button(dialog, 'Download ZIP').click();
  expect((await downloading).suggestedFilename()).toBe('iqra-kepub.zip');
  const { format, ids } = requests.at(-1).postDataJSON();
  expect(format).toBe('kepub');
  expect(ids).toHaveLength(200);
  expect(ids).not.toContain('title-0');
  expect(ids).toContain('title-200');
});
