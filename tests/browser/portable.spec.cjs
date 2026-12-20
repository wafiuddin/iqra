const { test, expect } = require('../../frontend/node_modules/@playwright/test');
const { execFileSync } = require('node:child_process');
const { readFile } = require('node:fs/promises');
const path = require('node:path');

const python = path.resolve(__dirname, '../../.venv/bin/python');

test('back up manga, restore a separate copy and download both exact KEPUBs', async ({ page, request }) => {
  test.setTimeout(150000);
  const created = new Set();
  const button = name => page.getByRole('button', { name, exact: true });
  const title = 'The Paper Crane';
  try {
    const demo = await request.post('/api/demo?sample=manga');
    expect(demo.status()).toBe(202);
    const { id } = await demo.json();
    created.add(id);
    const read = async () => (await request.get('/api/books/' + id)).json();
    await expect.poll(async () => (await read()).status, { timeout: 60000 }).toBe('ready');
    const original = await read();
    expect(original.page_progression).toBe('rtl');

    // Never offer any other project for backup or bulk selection.
    await page.route('**/api/books', async route => {
      const books = await (await route.fetch()).json();
      await route.fulfill({ json: books.filter(book => created.has(book.id)) });
    });
    await page.route('**/api/library/usage', async route => {
      const usage = await (await route.fetch()).json();
      const books = usage.books.filter(book => created.has(book.id));
      await route.fulfill({ json: { books, total: books.reduce((sum, row) => sum + row.total, 0) } });
    });
    await page.goto('/');
    await button('Manage library').click();
    const saving = page.waitForEvent('download');
    await button('Back up ' + title).click();
    const backup = await saving;
    expect(backup.suggestedFilename()).toBe('book.iqra.zip');

    const choosing = page.waitForEvent('filechooser');
    await button('Restore backup').click();
    const restoring = page.waitForResponse('**/api/restore', { timeout: 60000 });
    await (await choosing).setFiles({
      name: backup.suggestedFilename(), mimeType: 'application/zip', buffer: await readFile(await backup.path()),
    });
    const response = await restoring;
    expect(response.status()).toBe(201);
    const copy = await response.json();
    created.add(copy.id);
    expect(copy.id).not.toBe(id);
    expect(copy.page_progression).toBe('rtl');
    expect(copy.chapters).toEqual(original.chapters);
    await expect(button('Open ' + title)).toHaveCount(2);

    await button('Manage library').click();
    await button('Download ebooks').click();
    await page.getByLabel('Ebook format').selectOption('kepub');
    await expect(page.getByRole('checkbox', { name: title })).toHaveCount(2);
    await expect(page.getByText(/2 of 2 selected/)).toBeVisible();
    const submitting = page.waitForRequest('**/api/library/download');
    const downloading = page.waitForEvent('download');
    await button('Download ZIP').click();
    const { ids, format } = (await submitting).postDataJSON();
    expect(format).toBe('kepub');
    expect([...ids].sort()).toEqual([...created].sort());
    const bundle = await downloading;
    expect(bundle.suggestedFilename()).toBe('iqra-kepub.zip');

    // Read the real download in place. Duplicate titles need unique filenames
    // and the two fresh book IDs must yield different KEPUBs in request order.
    const entries = JSON.parse(execFileSync(python, ['-c', `
import base64, json, sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as archive:
    print(json.dumps([[i.filename, base64.b64encode(archive.read(i)).decode()] for i in archive.infolist()]))
`, await bundle.path()], { maxBuffer: 16 * 1024 * 1024 }));
    expect(entries.map(([name]) => name)).toEqual([title + '.kepub.epub', title + ' (2).kepub.epub']);
    const contents = entries.map(([, data]) => Buffer.from(data, 'base64'));
    expect(contents[0].equals(contents[1])).toBe(false);
    for (const [index, key] of ids.entries()) {
      const file = await request.get('/api/books/' + key + '/download/kepub');
      expect(file.ok()).toBe(true);
      expect(contents[index].equals(await file.body())).toBe(true);
    }
  } finally {
    const deleted = await Promise.all([...created].map(id => request.delete('/api/books/' + id)));
    for (const response of deleted) expect(response.status()).toBe(204);
  }
});
