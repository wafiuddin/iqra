const { test, expect } = require('../../frontend/node_modules/@playwright/test');
const { execFileSync } = require('node:child_process');
const path = require('node:path');
const root = path.resolve(__dirname, '../..');

test('a cropped half-turn keeps displayed paragraph order in comparison and both downloads', async ({page, request}, testInfo) => {
  const data = JSON.parse(execFileSync(path.join(root,'.venv/bin/python'), ['-c', `
import sys, json, base64
sys.path.insert(0, 'tests')
from test_rotated_prose import rotated_pdf, PARAGRAPHS
print(json.dumps(dict(pdf=base64.b64encode(rotated_pdf(180, cropped=True)).decode(), text=PARAGRAPHS)))
`], {cwd:root}));
  const source = Buffer.from(data.pdf, 'base64');
  const upload = await request.post('/api/books', {multipart:{
    file:{name:'compass.pdf',mimeType:'application/pdf',buffer:source},
    settings:JSON.stringify({cover_page:null}),
  }});
  expect(upload.status()).toBe(202);
  const {id} = await upload.json();
  const endpoint = '/api/books/'+id;
  const read = async () => (await request.get(endpoint)).json();
  try {
    await expect.poll(async () => (await read()).status,{timeout:60000}).toBe('ready');
    const book = await read();
    const expected = {blocks:data.text.length,images:0};
    expect(book.validation.content).toEqual({epub:expected,kepub:expected});
    await page.goto('/#'+id);
    await page.getByRole('button',{name:'Compare PDF'}).click();
    const sourceImage = page.locator('.source-image img');
    await expect(sourceImage).toBeVisible();
    await sourceImage.evaluate(img => img.decode());
    await expect(page.locator('.ereader-content p[data-block-id]')).toHaveText(data.text);
    await expect(page.locator('.ereader-content p[data-block-id]').nth(2).locator('span')).toHaveCSS('font-style','italic');
    await page.locator('.reader-stage').screenshot({path:testInfo.outputPath('comparison.png')});
    await page.getByRole('button',{name:'Find in book'}).click();
    await page.getByRole('searchbox').fill('lighthouse');
    await expect(page.locator('.book-find mark')).toHaveText('lighthouse');
    await page.keyboard.press('Escape');
    expect(await (await request.get(endpoint+'/source')).body()).toEqual(source);
    expect(await read()).toEqual(book);
  } finally {
    await request.delete(endpoint);
  }
});
