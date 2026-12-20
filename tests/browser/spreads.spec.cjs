const {test, expect} = require('../../frontend/node_modules/@playwright/test');
const {execFileSync} = require('node:child_process');
const path = require('node:path');

for (const rtl of [true,false]) test('split spread keeps both halves and reading position ' + (rtl ? 'RTL' : 'LTR'), async ({page,request}) => {
  const pdf = execFileSync(path.resolve(__dirname,'../../.venv/bin/python'), ['-c',
    'import sys; sys.path.insert(0, "tests"); from test_spreads import spread_pdf; sys.stdout.buffer.write(spread_pdf(*[sys.argv[1], int(sys.argv[2])]))',
    rtl?'rtl':'ltr',rtl?'90':'0'], {cwd:path.resolve(__dirname,'../..')});
  const response = await request.post('/api/books',{multipart:{file:{name:'split.pdf', mimeType:'application/pdf',buffer:pdf}}});
  const {id} = await response.json();
  const url = '/api/books/'+id;
  const read = async ()=>(await request.get(url)).json();
  const button = name => page.getByRole('button',{name,exact:true});
  const image = page.locator('.sheet-view img');
  const pos = page.getByTestId('reader-page-position');
  try {
    await expect.poll(async ()=>(await read()).status,{timeout:60000}).toBe('ready');
    if (rtl) await page.setViewportSize({width:390,height:844});
    await page.goto('/#'+id);
    await button('Compare PDF').click();
    await expect(button('Split spread')).toHaveCount(0);
    await button('Next page').click();
    await expect(image).toHaveAttribute('src',/page-2\.jpg/);
    await button('Split spread').click();
    await button('Preview change').click();
    await expect(page.locator('.retry-panes section').last().locator('img')).toHaveCount(2);
    const slider = page.getByRole('slider', {name: 'Split position'});
    await slider.focus();
    await slider.press('ArrowRight');
    await expect(slider).toHaveValue('51');
    await expect(button('Replace page')).toHaveCount(0);
    await button('Preview change').click();
    await button('Replace page').click();
    await expect(pos).toHaveText('Page 2 of 4',{timeout:60000});
    await expect(image).toHaveAttribute('src',rtl?/page-2-right.png/:/page-2-left.png/);
    await page.keyboard.press(rtl?'ArrowLeft':'ArrowRight');
    await expect(pos).toHaveText('Page 3 of 4');
    await expect(image).toHaveAttribute('src',rtl?/page-2-left.png/:/page-2-right.png/);
    await expect(page.getByLabel('Source page',{exact:true})).toHaveValue('2');
    await page.reload();
    await expect(pos).toHaveText('Page 3 of 4');
    const dialog = page.getByRole('dialog');
    await button('File preview').click();
    await expect(dialog.locator('.file-frame img')).toHaveAccessibleName('EPUB screen 3',{timeout:5000});
    await dialog.getByLabel('Preview format').selectOption('kepub');
    await expect(dialog.locator('.file-frame img')).toHaveAccessibleName('KEPUB screen 3');
    await page.keyboard.press('Escape');
    await expect(pos).toHaveText('Page 3 of 4');
    await button('Zoom in').click();
    await expect(page.locator('.sheet-view')).toHaveClass(/zoomed/);
    await button('Fit page').click();
    await button('Next page').click();
    await expect(image).toHaveAttribute('src',/page-3\.jpg/);
    await button('Previous page').click();
    await expect(pos).toHaveText('Page 3 of 4');
    expect(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth)).toBeLessThanOrEqual(1);
    page.once('dialog', d=>d.accept());
    await button('Undo rebuild').click();
    await expect(pos).toHaveText('Page 2 of 3');
    await expect(image).toHaveAttribute('src',/page-2\.jpg/);
  } finally { await request.delete(url); }
});
