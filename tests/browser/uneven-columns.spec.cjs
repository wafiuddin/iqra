const { test, expect } = require('../../frontend/node_modules/@playwright/test');
const { execFileSync } = require('node:child_process');
const path = require('node:path');
const root = path.resolve(__dirname,'../..');

test('unequal columns read down each side at desktop and phone widths', async ({page,request}, testInfo) => {
  const pdf = execFileSync(path.join(root,'.venv/bin/python'), ['-c', `
import sys
sys.path.insert(0,'tests')
from test_uneven_columns import newspaper_pdf
sys.stdout.buffer.write(newspaper_pdf())
`], {cwd:root});
  const upload = await request.post('/api/books',{multipart:{
    file:{name:'ferries.pdf',mimeType:'application/pdf',buffer:pdf},
    settings:JSON.stringify({cover_page:null}),
  }});
  expect(upload.status()).toBe(202);
  const {id} = await upload.json();
  const endpoint = '/api/books/'+id;
  const read = async () => (await request.get(endpoint)).json();
  try {
    await expect.poll(async () => (await read()).status,{timeout:60000}).toBe('ready');
    const saved = await read();
    expect(saved.warnings.some(item=>item.code === 'columns')).toBeTruthy();
    expect(saved.stats.preserved_pages).toBe(0);
    expect(saved.validation.content.epub.blocks).toBe(25);
    expect(saved.validation.content.kepub).toEqual(saved.validation.content.epub);
    await page.goto('/#'+id);
    await page.getByRole('button',{name:'Compare PDF'}).click();
    const rows = page.locator('.ereader-content p[data-block-id]');
    const order = ['L','R'].flatMap(side=>Array.from({length:12},(_,i)=>side+String(i+1).padStart(2,'0')));
    await expect(rows).toHaveCount(order.length);
    await page.locator('.source-image img').evaluate(img=>img.decode());
    await page.locator('.reader-stage').screenshot({path:testInfo.outputPath('columns.png')});
    for(const width of [1280,360]){
      await page.setViewportSize({width,height:840});
      expect((await rows.allTextContents()).map(text=>text.slice(0,3))).toEqual(order);
      const open = page.getByRole('button',{name:'Find in book'});
      await open.click();
      const search = page.getByRole('searchbox');
      await search.fill('R01');
      await search.press('Enter');
      await expect.poll(() => page.evaluate(() =>
        Array.from(CSS.highlights.get('iqra-passage') || [])[0]?.toString())).toBe('R01');
      await expect(page.locator('.ereader-viewport')).toBeFocused();
      await expect(rows.nth(12)).toBeInViewport();
      expect(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
    }
    expect(await read()).toEqual(saved);
    expect(await (await request.get(endpoint+'/source')).body()).toEqual(pdf);
  } finally {
    await request.delete(endpoint);
  }
});
