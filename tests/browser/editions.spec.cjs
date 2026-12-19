const { test, expect } = require('../../frontend/node_modules/@playwright/test');

test('undo a rebuild restores the saved Jawi correction and reading position', async ({ page, request }) => {
  test.setTimeout(150000);
  const {id} = await (await request.post('/api/demo?sample=jawi')).json();
  const url = '/api/books/' + id;
  const read = async () => (await request.get(url)).json();
  const tab = name => page.getByRole('tab', { name });
  const button = name => page.getByRole('button', { name, exact: true });
  const anchor = () => page.evaluate(id => JSON.parse(localStorage.getItem('iqra-reading-' + id)), id);
  try {
    await expect.poll(async () => (await read()).status, {timeout:60000}).toBe('ready');
    const original = await read();
    const index = original.chapters.findLastIndex(ch => ch.blocks.some(b => b.type === 'paragraph'));
    const chapter = original.chapters[index];
    const block = chapter.blocks.findIndex(b => b.type === 'paragraph');
    const correction = 'ڤڠݢيلن دري بولن';
    await page.goto('/#' + id);
    await page.locator('.chapter-list button').nth(index).click();
    await expect.poll(async () => (await anchor())?.chapterId).toBe(chapter.id);
    const position = await anchor();
    await tab('Edit chapters').click();
    const text = page.getByLabel('Block ' + (block+1) + ' text', {exact:true});
    await text.fill(correction);
    await tab('Conversion').click();
    page.once('dialog', dialog => dialog.dismiss());
    await button('Rebuild book').click();
    await tab('Edit chapters').click();
    await expect(text).toHaveValue(correction);
    await tab('Conversion').click();
    page.once('dialog', dialog => dialog.accept());
    await button('Rebuild book').click();
    await expect(button('Undo rebuild')).toBeVisible({timeout:60000});
    expect((await read()).extraction_revision).not.toBe(original.extraction_revision);
    await page.reload();
    page.once('dialog', dialog => dialog.accept());
    await button('Undo rebuild').click();
    await expect(button('Undo rebuild')).toHaveCount(0);
    await expect.poll(anchor).toEqual(position);
    await tab('Edit chapters').click();
    await expect(text).toHaveValue(correction);
    const restored = await read();
    expect(restored.extraction_revision).toBe(original.extraction_revision);
    expect(restored.exports).toEqual({});
    expect((await request.post(url + '/undo-rebuild')).status()).toBe(409);
  } finally {
    await request.delete(url);
  }
});
