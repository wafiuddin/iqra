const { test, expect } = require('../../frontend/node_modules/@playwright/test');

const button = (page, name) => page.getByRole('button', { name, exact: true });
const quality = (dialog, name) => dialog.getByRole('group', { name: 'Export quality' }).getByRole('radio', { name });
async function open(page) {
  await button(page, 'Export book').click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toBeVisible();
  return dialog;
}

async function savedBook(page, { kepub = true, fail = false } = {}) {
  const id = 'sizing';
  const endpoint = '/api/books/' + id;
  const book = {
    id, filename: 'River.pdf', status: 'ready', created_at: '2026-01-01', updated_at: '2026-01-01T01:30:00+08:00',
    metadata: { title: 'River', author: 'Mira', description: '', language: 'en' },
    settings: { mode: 'auto', start_page: 1, cover_page: null, line_height: 1.55 },
    stats: { pages: 1, chapters: 1, images: 0, words: 4 }, warnings: [],
    chapters: [{ id: 'dawn', title: 'Dawn', source_page: 1,
      blocks: [{ id: 'line', type: 'paragraph', source_page: 1, text: 'The ferry arrived early.' }] }],
    exports: { epub: endpoint + '/download/epub' }, validation: { status: 'passed', engine: 'EPUBCheck', messages: [] },
  };
  const writes = [], requests = [];
  await page.route('**/api/**', route => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    if (request.method() !== 'GET') {
      writes.push(path);
      return route.fulfill({ status: 405 });
    }
    if (path === '/api/health') return route.fulfill({ json: { kepubify: kepub, ocr_languages: [] } });
    if (path === '/api/library/folder') return route.fulfill({ json: {
      path: '', auto: true, format: 'both', available: false, chooser: false, revision: '',
    } });
    if (path === '/api/books') return route.fulfill({ json: [book] });
    if (path === endpoint) return route.fulfill({ json: book });
    if (path === endpoint + '/metadata-scan') return route.fulfill({ json: { status: 'idle' } });
    if (path === endpoint + '/export-sizes') {
      requests.push(url.searchParams.get('updated_at'));
      if (fail) return route.fulfill({ status: 503 });
      return route.fulfill({ json: {
        current: { epub: 524288 }, quality: 'original',
        estimates: { compact: { epub: 102400, kepub: 103424 }, balanced: { epub: 204800, kepub: 205824 },
          original: { epub: 524288, kepub: 525312 } },
      } });
    }
    return route.fulfill({ status: 404 });
  });
  await page.goto('/#' + id);
  return { book, requests, writes };
}

test('compare three presets on a phone without replacing an earlier download', async ({ page }, info) => {
  const { book, requests, writes } = await savedBook(page);
  await page.setViewportSize({ width: 320, height: 720 });
  const dialog = await open(page);
  const saved = dialog.getByRole('region', { name: 'Available downloads' });
  const link = saved.getByRole('link', { name: /Download EPUB/ });
  await expect(link).toContainText('512 KiB');
  await expect(saved).toContainText('Original quality');
  await expect(quality(dialog, /Balanced/)).toBeChecked();
  await expect(dialog.getByRole('status')).toHaveText('EPUB ≈ 200 KiB · KEPUB ≈ 201 KiB');
  await expect(quality(dialog, /401 KiB/)).toBeChecked();
  await quality(dialog, /Balanced/).focus();
  await page.keyboard.press('ArrowLeft');
  await expect(quality(dialog, /Compact/)).toBeChecked();
  await dialog.getByRole('radio', { name: /For devices that support KEPUB/ }).check();
  await expect(quality(dialog, /101 KiB/)).toBeChecked();
  await expect(dialog.getByRole('status')).toHaveText('KEPUB ≈ 101 KiB');
  await expect(link).toHaveAttribute('href', book.exports.epub);
  await expect(saved).toContainText('Original quality');
  await expect(dialog).toContainText('Export again to apply Compact');
  expect(requests).toEqual([book.updated_at]);
  expect(writes).toEqual([]);
  expect(await dialog.evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
  await page.screenshot({ path: info.outputPath('preset-phone.png') });
  await page.keyboard.press('Escape');
  await page.getByRole('tab', { name: 'Book details' }).click();
  await page.getByLabel('Book title', { exact: true }).fill('River at dawn');
  await open(page);
  await expect(dialog.getByRole('link')).toHaveCount(0);
  await expect(dialog).toContainText('Estimates use the last saved version.');
  expect(writes).toEqual([]);
});

test('a size lookup failure keeps EPUB available when KEPUB is missing', async ({ page }) => {
  const { writes } = await savedBook(page, { kepub: false, fail: true });
  const dialog = await open(page);
  await expect(dialog.getByRole('status')).toContainText('Sizes unavailable');
  await expect(dialog.getByRole('radio', { name: /Widely supported/ })).toBeChecked();
  await expect(dialog.getByRole('radio', { name: /For devices that support KEPUB/ })).toBeDisabled();
  await expect(button(dialog, 'Make my ebook')).toBeEnabled();
  await expect(dialog.getByRole('link', { name: /Download EPUB/ })).toBeVisible();
  expect(writes).toEqual([]);
});

test('exporting a new quality keeps the saved chapters and reports the actual file size', async ({ page, request }, info) => {
  const created = await (await request.post('/api/demo?sample=jawi')).json();
  const endpoint = '/api/books/' + created.id;
  const read = async () => (await request.get(endpoint)).json();
  try {
    await expect.poll(async () => (await read()).status, { timeout: 60000 }).toBe('ready');
    const prior = await read();
    await page.goto('/#' + created.id);
    const dialog = await open(page);
    await expect(quality(dialog, /Balanced/)).toBeChecked();
    for (const [format, url] of Object.entries(prior.exports)) {
      const bytes = (await (await request.get(url)).body()).length;
      await expect(dialog.locator('a[href="' + url + '"]')).toHaveAttribute('title', bytes.toLocaleString() + ' bytes');
    }
    await dialog.getByRole('radio', { name: /Widely supported/ }).check();
    await quality(dialog, /Compact/).check();
    await expect(dialog.getByRole('status')).toHaveText(/^EPUB ≈ /);
    await dialog.screenshot({ path: info.outputPath('preset-desktop.png') });
    const posted = page.waitForRequest(req => req.method() === 'POST' && new URL(req.url()).pathname === endpoint + '/export');
    await button(dialog, 'Make my ebook').click();
    expect((await posted).postDataJSON()).toMatchObject({ format: 'epub', quality: 'compact' });
    await expect(dialog).toBeHidden();
    const saved = dialog.getByRole('region', { name: 'Available downloads' });
    await expect(saved).toContainText('Compact', { timeout: 60000 });
    await expect(saved.getByRole('link')).toHaveCount(1);
    await expect(dialog.getByRole('radio', { name: /Widely supported/ })).toBeChecked();
    await expect(dialog.getByRole('status')).toHaveText(/^EPUB ≈ [^·]+$/);
    const updated = await read();
    expect(updated.settings.export_quality).toBe('compact');
    expect(updated.extraction_revision).toBe(prior.extraction_revision);
    expect(updated.chapters).toEqual(prior.chapters);
    expect(updated.validation.status).toBe('passed');
    const bytes = (await (await request.get(updated.exports.epub)).body()).length;
    await expect(saved.getByRole('link')).toHaveAttribute('title', bytes.toLocaleString() + ' bytes');
    await page.reload();
    await open(page);
    await expect(quality(dialog, /Compact/)).toBeChecked();
  } finally {
    await request.delete(endpoint);
  }
});
