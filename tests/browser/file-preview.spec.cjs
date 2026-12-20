const {test, expect} = require('../../frontend/node_modules/@playwright/test');

test('preview both downloads at phone width then return to the current reader position', async ({page, request}) => {
  const created = await (await request.post('/api/demo?sample=moon')).json();
  const endpoint = '/api/books/' + created.id;
  const read = async () => (await request.get(endpoint)).json();
  try {
    await expect.poll(async () => (await read()).status, {timeout: 60000}).toBe('ready');
    const before = await read();
    await page.setViewportSize({width: 360, height: 780});
    await page.goto('/#' + created.id);
    await page.locator('.chapter-list button').nth(2).click();
    const position = page.getByTestId('reader-page-position');
    await expect(position).toContainText('Page');
    const label = await position.innerText();
    await page.getByRole('button', {name:'File preview'}).click();
    const dialog = page.getByRole('dialog');
    await expect(dialog.locator('.file-frame img')).toBeVisible();
    await dialog.getByLabel('Preview format').selectOption('kepub');
    await expect(dialog.getByRole('img', {name:/KEPUB screen/})).toBeVisible();
    await dialog.getByLabel('Screen size').selectOption('large');
    await dialog.getByLabel('Larger type').check();
    await expect(dialog.locator('.file-frame img')).toBeVisible();
    await dialog.getByLabel('Previous file screen').click();
    await expect(dialog.locator('.file-frame img')).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    await page.keyboard.press('Escape');
    await expect(position).toHaveText(label);
    expect((await read()).updated_at).toBe(before.updated_at);
    await page.getByRole('tab', {name:'Book details'}).click();
    await page.getByLabel('Book title',{exact:true}).fill('Unsaved local edit');
    await page.getByRole('tab', {name:'Reading preview'}).click();
    await expect(page.getByRole('button',{name:'File preview'})).toBeDisabled();
  } finally { await request.delete(endpoint); }
});
