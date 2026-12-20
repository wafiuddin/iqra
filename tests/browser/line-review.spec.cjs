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
    await expect(dialog.locator('.line-pair p').first()).toHaveText(paragraphs[2]);
    await expect(dialog.locator('.line-pair p').first().locator('mark')).toContainText(['10']);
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

test('a disputed final hamza stays optional through cancellation, draft and both files', async ({ page, request }) => {
  const languages = (await (await request.get('/api/health')).json()).ocr_languages;
  test.skip(!languages.includes('ara'), 'Install Arabic OCR');
  const source = execFileSync(python, ['-c', `
import sys, tempfile
from pathlib import Path
sys.path.insert(0, "tests")
from test_line_review_matrix import printed_page
with tempfile.TemporaryDirectory() as temp:
    sys.stdout.buffer.write(printed_page(Path(temp), "ara").read_bytes())
`], { cwd: root, maxBuffer: 8 * 1024 * 1024 });
  const upload = await request.post('/api/books', { multipart: {
    file: { name: 'harbour.pdf', mimeType: 'application/pdf', buffer: source },
    settings: JSON.stringify({ cover_page: null }),
  } });
  expect(upload.status()).toBe(202);
  const { id } = await upload.json();
  const endpoint = '/api/books/' + id;
  const read = async () => (await request.get(endpoint)).json();
  const paragraphs = book => book.chapters.flatMap(c => c.blocks.map(b => b.text));
  try {
    await expect.poll(async () => (await read()).status, { timeout: 60000 }).toBe('ready');
    const before = await read();
    const expected = paragraphs(before);
    const row = expected.findIndex(text => text.includes('الشاطى.'));
    expect(row).toBeGreaterThanOrEqual(0);
    expected[row] = expected[row].replace('الشاطى.', 'الشاطئ.');
    await page.goto('/#' + id);
    await page.getByRole('button', { name: 'Compare PDF' }).click();
    const dialog = page.getByRole('dialog');
    for (const discard of [true, false]) {
      await page.getByRole('button', { name: 'Check OCR lines' }).click();
      const chooser = dialog.getByRole('combobox');
      await expect(chooser).toBeVisible({timeout: 30000});
      await chooser.selectOption({label: 'Line 3 · Check the final hamza'});
      await page.setViewportSize({width: 360, height: 780});
      await expect(dialog.locator('.line-pair mark')).toHaveText(['الشاطى.', 'الشاطئ.']);
      await expect(dialog.locator('.line-pair p').last()).toHaveText(expected[row]);
      expect(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
      const edit = dialog.getByLabel('Correction', {exact:true});
      await expect(edit).toHaveValue(paragraphs(before)[row]);
      await dialog.getByRole('button', { name: 'Use new reading' }).click();
      await expect(edit).toHaveValue(expected[row]);
      if (discard) {
        page.once('dialog', warning => warning.accept());
        await page.keyboard.press('Escape');
        await expect(dialog).toHaveCount(0);
      } else {
        await dialog.getByRole('button', { name: 'Apply 1 correction to draft' }).click();
      }
      expect(await read()).toEqual(before);
    }
    await page.getByRole('button', {name:'Save', exact:true}).click();
    await expect.poll(async () => paragraphs(await read())).toEqual(expected);
    expect((await read()).exports).toEqual({});
    const exported = await request.post(endpoint + '/export', {data:{format:'both'}});
    expect(exported.status()).toBe(202);
    await expect.poll(async () => (await read()).status, {timeout:60000}).toBe('ready');
    const saved = await read();
    expect(saved.validation.status).toBe('passed');
    for (const format of ['epub','kepub']) {
      expect(saved.validation.content[format].blocks).toBe(expected.length);
      const bytes = await (await request.get(saved.exports[format])).body();
      const rows = execFileSync(python, ['-c', `
from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZipFile
import sys,json
with ZipFile(BytesIO(sys.stdin.buffer.read())) as archive:
    root = ET.fromstring(archive.read("EPUB/chapter-1.xhtml"))
    print(json.dumps(["".join(p.itertext()) for p in root.findall(".//{*}p")]))
`], {input: bytes});
      expect(JSON.parse(rows)).toEqual(expected);
    }
    expect(await (await request.get(endpoint + '/source')).body()).toEqual(source);
  } finally {
    await request.delete(endpoint);
  }
});
