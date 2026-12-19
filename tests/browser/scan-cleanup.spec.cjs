const { test, expect } = require('../../frontend/node_modules/@playwright/test');
const { execFileSync } = require('node:child_process');
const path = require('node:path');

const root = path.resolve(__dirname, '../..');
const python = path.join(root, '.venv/bin/python');

function sidewaysScan() {
  return JSON.parse(execFileSync(python, ['-c', `
import base64, json, pymupdf
from tests.test_scan_cleanup import PASSAGES, scan
with pymupdf.open() as doc:
    scan(doc, "eng", -90)
    doc.set_metadata({"title": "The Winter Bakery", "author": "Iqra Studio"})
    print(json.dumps({"paragraphs": PASSAGES["eng"],
                      "pdf": base64.b64encode(doc.tobytes(deflate=True)).decode()}))
`], { cwd: root }));
}

function exportedParagraphs(bytes) {
  return JSON.parse(execFileSync(python, ['-c', `
from io import BytesIO
import json, sys, zipfile
from xml.etree import ElementTree as ET
with zipfile.ZipFile(BytesIO(sys.stdin.buffer.read())) as archive:
    root = ET.fromstring(archive.read("EPUB/chapter-1.xhtml"))
    print(json.dumps(["".join(p.itertext()) for p in root.findall(".//{*}p")]))
`], { input: bytes }));
}

test('a sideways scan reads upright in the mobile preview and both downloads', async ({ page, request }) => {
  const health = await (await request.get('/api/health')).json();
  test.skip(!health.ocr_languages.includes('eng'), 'Install the English OCR model');
  const { paragraphs, pdf } = sidewaysScan();
  const source = Buffer.from(pdf, 'base64');
  const upload = await request.post('/api/books', { multipart: {
    file: { name: 'winter-bakery.pdf', mimeType: 'application/pdf', buffer: source },
    settings: JSON.stringify({ cover_page: null, ocr_language: 'eng' }),
  } });
  expect(upload.status()).toBe(202);
  const { id } = await upload.json();
  const endpoint = '/api/books/' + id;
  const read = async () => (await request.get(endpoint)).json();
  try {
    await expect.poll(async () => (await read()).status, { timeout: 60000 }).toBe('ready');
    const book = await read();
    expect(book.stats.ocr_pages).toBe(1);
    expect(book.stats.preserved_pages).toBe(0);
    expect(book.warnings.map(w => w.code)).toEqual(expect.arrayContaining(['ocr_review', 'ocr_cleanup']));
    if (health.epubcheck) expect(book.validation.status).toBe('passed');
    expect(book.chapters.flatMap(chapter => chapter.blocks.map(block => block.text))).toEqual(paragraphs);
    expect((await (await request.get(endpoint + '/source')).body()).equals(source)).toBe(true);
    for (const format of ['epub', 'kepub']) {
      const download = await request.get(book.exports[format]);
      expect(download.ok()).toBe(true);
      expect(exportedParagraphs(await download.body())).toEqual(paragraphs);
    }

    await page.setViewportSize({ width: 350, height: 740 });
    await page.goto('/#' + id);
    const prose = page.locator('.ereader-content p[data-block-id]');
    await expect(prose).toHaveText(paragraphs);
    await page.locator('[aria-controls="reading-preferences"]').click();
    for (let i = 0; i < 3; i++) await page.getByRole('button', { name: 'Increase reader text size' }).click();
    await page.getByRole('button', { name: 'Close reader settings' }).click();
    const position = page.getByTestId('reader-page-position');
    await expect(position).toHaveText(/Page 1 of [2-9]/);
    const total = Number((await position.innerText()).split(' of ')[1]);
    for (let i = 2; i <= total; i++) {
      await page.getByRole('button', { name: 'Next page', exact: true }).click();
      await expect(position).toHaveText('Page ' + i + ' of ' + total);
    }
    // Check the last word itself. A paragraph box can span off-screen columns.
    await expect.poll(() => prose.last().evaluate(p => {
      const range = document.createRange();
      range.selectNodeContents(p);
      const last = Array.from(range.getClientRects()).at(-1);
      const view = document.querySelector('.ereader-viewport').getBoundingClientRect();
      const footer = document.querySelector('.ereader-page-footer').getBoundingClientRect();
      return last.right <= view.right + 1 && last.left >= view.left - 1 &&
        last.bottom <= view.bottom + 1 && view.bottom <= footer.top + 1;
    })).toBe(true);
  } finally {
    await request.delete(endpoint);
  }
});
