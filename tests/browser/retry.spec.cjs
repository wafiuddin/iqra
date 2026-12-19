const { test, expect } = require('../../frontend/node_modules/@playwright/test');

test('retry compares, cancels, replaces and undoes the selected source page', async ({page, request}) => {
  const {id} = await (await request.post('/api/demo?sample=moon')).json();
  const url = '/api/books/' + id;
  const read = async () => (await request.get(url)).json();
  const button = name => page.getByRole('button', {name, exact:true});
  try {
    await expect.poll(async () => (await read()).status, {timeout:60000}).toBe('ready');
    const original = await read();
    await page.goto('/#' + id);
    await button('Compare PDF').click();
    const source = page.getByLabel('Source page',{exact:true});
    await source.fill('2');
    await button('Retry page').click();
    await page.getByLabel('Page format').selectOption('ocr');
    await page.getByLabel('Recognition language').selectOption('eng');
    await button('Preview change').click();
    await expect(page.locator('.retry-panes')).toContainText(/moon/i, {timeout:45000});
    await page.setViewportSize({width:350,height:740});
    const dialog = page.getByRole('dialog');
    expect(await dialog.evaluate(el => el.scrollWidth-el.clientWidth)).toBeLessThanOrEqual(1);
    await dialog.getByRole('button',{name:'Cancel'}).click();
    await expect(dialog).toHaveCount(0);
    expect(await read()).toEqual(original);
    await button('Retry page').click();
    await page.getByLabel('Page format').selectOption('facsimile');
    await button('Preview change').click();
    await expect(page.locator('.retry-panes img')).toHaveCount(2);
    for (const width of [1240, 350]) {
      await page.setViewportSize({width,height:740});
      await expect.poll(() => page.locator('.retry-excerpt img').evaluateAll(images =>
        images.length === 2 && images.every(img => {
          const pane = img.closest('.retry-excerpt');
          return img.naturalHeight > 0 && pane.scrollHeight <= pane.clientHeight + 1;
        }))).toBe(true);
    }
    await button('Replace page').click();
    await expect(dialog).toHaveCount(0, {timeout:60000});
    await expect(source).toHaveValue('2');
    const after = await read();
    expect(after.validation.status).toBe('passed');
    expect(after.chapters.flatMap(c=>c.blocks).find(b=>b.source_page===2).src).toBe('page-2.jpg');
    await expect(page.locator('.iqra-reader img[src*="page-2.jpg"]')).toHaveCount(1);
    page.once('dialog', dialog => dialog.accept());
    await button('Undo rebuild').click();
    await expect(button('Undo rebuild')).toHaveCount(0);
    expect((await read()).chapters).toEqual(original.chapters);
  } finally { await request.delete(url); }
});
