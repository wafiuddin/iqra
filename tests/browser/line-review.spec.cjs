const { test, expect } = require('../../frontend/node_modules/@playwright/test');
const { execFileSync } = require('node:child_process');
const path = require('node:path');
const root = path.resolve(__dirname, '../..');
const python = path.join(root, '.venv/bin/python');

function skewedScan() {
  return execFileSync(python, ['-c', `
import sys, pymupdf
from tests.test_scan_cleanup import scan
with pymupdf.open() as doc:
    scan(doc, "eng", -5)
    doc.set_metadata({"title": "Dawn at the Bakery", "author": "Iqra Studio"})
    sys.stdout.buffer.write(doc.tobytes(deflate=True))
`], { cwd: root });
}

test('one disputed OCR line can be checked against its crop and saved without changing its neighbors', async ({ page, request }) => {
  const health = await (await request.get('/api/health')).json();
  test.skip(!health.ocr_languages.includes('eng'), 'Install English OCR');
  const source = skewedScan();
  const upload = await request.post('/api/books', { multipart: {
    file: { name: 'bakery.pdf', mimeType: 'application/pdf', buffer: source },
    settings: JSON.stringify({ cover_page: null }),
  } });
  expect(upload.status()).toBe(202);
  const { id } = await upload.json();
  const endpoint = '/api/books/' + id;
  const read = async () => (await request.get(endpoint)).json();
  try {
    await expect.poll(async () => (await read()).status, { timeout: 60000 }).toBe('ready');
    const book = await read();
    const paragraphs = book.chapters[0].blocks.map(b => b.text);
    expect(paragraphs[2]).toContain('10');
    await page.goto('/#' + id);
    await page.getByRole('button', { name: 'Compare PDF' }).click();
    await page.getByRole('button', { name: 'Check OCR lines' }).click();
    const dialog = page.getByRole('dialog');
    const chooser = dialog.getByRole('combobox');
    await expect(chooser).toBeVisible({ timeout: 30000 });
    await chooser.selectOption({ label: 'Line 3 · Check the numbers' });
    await expect.poll(() => dialog.locator('.line-clip img').evaluate(image => image.naturalWidth)).toBeGreaterThan(250);
    await page.setViewportSize({ width: 360, height: 760 });
    expect(await dialog.evaluate(element => element.scrollWidth <= element.clientWidth + 1)).toBe(true);
    const input = dialog.getByLabel('Correction', { exact: true });
    await expect(input).toHaveValue(paragraphs[2]);
    await dialog.getByRole('button', { name: 'Use new reading' }).click();
    await expect(input).toHaveValue(/to cross/);
    await dialog.getByRole('button', { name: 'Keep saved text' }).click();
    await expect(input).toHaveValue(paragraphs[2]);
    await dialog.getByRole('button', { name: 'Use new reading' }).click();
    paragraphs[2] = await input.inputValue();
    await dialog.getByRole('button', { name: 'Apply 1 correction to draft' }).click();
    await expect(page.locator('.ereader-content p[data-block-id]')).toHaveText(paragraphs);
    expect(await read()).toEqual(book);
    await page.getByRole('button', { name: 'Save', exact: true }).click();
    await expect.poll(async () => (await read()).chapters[0].blocks.map(b => b.text)).toEqual(paragraphs);
    expect((await read()).exports).toEqual({});
    expect(await (await request.get(endpoint + '/source')).body()).toEqual(source);
  } finally {
    await request.delete(endpoint);
  }
});
