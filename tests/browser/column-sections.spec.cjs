const { test, expect } = require('../../frontend/node_modules/@playwright/test');
const { execFileSync } = require('node:child_process');
const path = require('node:path');

test('the reader follows both pairs of columns and finds each transition after resizing', async ({page, request}, testInfo) => {
  const root = path.resolve(__dirname, '../..');
  const {encoded, order, emphasis} = JSON.parse(execFileSync(path.join(root, '.venv/bin/python'), ['-c', `
import base64, json, sys
sys.path.insert(0, 'tests')
from test_column_sections import valley_pdf, valley_order, EMPHASIS
print(json.dumps(dict(encoded=base64.b64encode(valley_pdf()).decode(), order=valley_order(), emphasis=sorted(EMPHASIS))))
`], {cwd: root}));
  const source = Buffer.from(encoded, 'base64');
  const upload = await request.post('/api/books', {multipart: {
    file: {name: 'valley.pdf', mimeType: 'application/pdf', buffer: source},
    settings: JSON.stringify({cover_page: null}),
  }});
  expect(upload.status()).toBe(202);
  const {id} = await upload.json();
  const endpoint = '/api/books/' + id;
  const read = async () => (await request.get(endpoint)).json();
  try {
    await expect.poll(async () => (await read()).status, {timeout: 60000}).toBe('ready');
    const saved = await read();
    expect(saved.chapters).toHaveLength(1);
    expect(saved.chapters[0].blocks.map(b => b.text)).toEqual(order);
    expect(saved.validation.status).toBe('passed');
    for (const fmt of ['epub', 'kepub']) {
      expect(saved.validation.content[fmt]).toEqual({blocks: order.length, images: 0});
    }
    await page.goto('/#' + id);
    await page.getByRole('button', {name: 'Compare PDF'}).click();
    await page.locator('.source-image img').evaluate(img => img.decode());
    const rows = page.locator('.ereader-content [data-block-id]');
    await expect(rows).toHaveText(order);
    const italic = await rows.locator('span').evaluateAll(spans =>
      spans.filter(s => getComputedStyle(s).fontStyle === 'italic').map(s => s.textContent.slice(0, 3)));
    expect(italic).toEqual(emphasis);
    for (const width of [1280, 360]) {
      await page.setViewportSize({width, height: 840});
      if (width === 360) {
        await page.locator('[aria-controls="reading-preferences"]').click();
        await page.getByRole('button', {name: 'Increase reader text size'}).click();
        await page.getByRole('button', {name: 'Close reader settings'}).click();
      }
      for (const target of ['A01', 'B01', 'JOURNEY', 'C01', 'D01']) {
        await page.getByRole('button', {name: 'Find in book'}).click();
        const input = page.getByRole('searchbox');
        await input.fill(target);
        await input.press('Enter');
        await expect.poll(() => page.evaluate(() => {
          const range = Array.from(CSS.highlights.get('iqra-passage') || [])[0];
          if (!range) return '';
          const rect = range.getClientRects()[0];
          const view = document.querySelector('.ereader-viewport').getBoundingClientRect();
          return rect.left >= view.left - 1 && rect.right <= view.right + 1 &&
            rect.top >= view.top - 1 && rect.bottom <= view.bottom + 1 ? range.toString() : '';
        })).toBe(target);
        if (width === 1280 && target === 'JOURNEY') {
          await page.locator('.reader-stage').screenshot({path: testInfo.outputPath('valley.png')});
        }
      }
    }
    expect(await read()).toEqual(saved);
    expect(await (await request.get(endpoint + '/source')).body()).toEqual(source);
  } finally {
    await request.delete(endpoint);
  }
});
