const { test, expect } = require('../../frontend/node_modules/@playwright/test');

async function sample(request) {
  const created = await (await request.post('/api/demo')).json();
  await expect.poll(async () => (await (await request.get(`/api/books/${created.id}`)).json()).status, { timeout: 90000 }).toBe('ready');
  return (await request.get(`/api/books/${created.id}`)).json();
}

async function openText(page, book) {
  await page.goto('/#' + book.id);
  const chapter = book.chapters.findIndex(c => c.blocks.some(block => block.type === 'paragraph'));
  await page.locator('.chapter-list button').nth(chapter).click();
  await expect(page.getByTestId('reader-page-position')).toHaveText(/Page \d+ of \d+/);
  return chapter;
}

async function footerGeometry(page) {
  return page.evaluate(() => {
    const viewport = document.querySelector('.ereader-viewport').getBoundingClientRect();
    const footer = document.querySelector('.ereader-page-footer').getBoundingClientRect();
    return { contentBottom: viewport.bottom, footerTop: footer.top, footerHeight: footer.height,
      pageWidth: document.documentElement.scrollWidth, windowWidth: innerWidth };
  });
}

async function readerContrast(page) {
  return page.evaluate(() => {
    const rgb = value => value.match(/[\d.]+/g).slice(0, 3).map(Number);
    const luminance = values => values.map(v => { v /= 255; return v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }).reduce((sum, v, i) => sum + v * [.2126, .7152, .0722][i], 0);
    const background = luminance(rgb(getComputedStyle(document.querySelector('.ereader-display')).backgroundColor));
    return ['.ereader-content', '.ereader-running-head', '.ereader-page-footer'].map(selector => {
      const color = luminance(rgb(getComputedStyle(document.querySelector(selector)).color));
      return (Math.max(color, background) + .05) / (Math.min(color, background) + .05);
    });
  });
}

test('reader turns real pages, resumes after reload, and repaginates larger text', async ({ page, request }) => {
  const book = await sample(request);
  try {
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    await openText(page, book);
    const position = page.getByTestId('reader-page-position');
    await expect.poll(async () => Number((await position.innerText()).match(/of (\d+)/)[1])).toBeGreaterThan(1);
    const edge = page.locator('.page-edge');
    await expect(edge).toHaveCount(0);
    await page.getByRole('button', { name: 'Next page', exact: true }).click();
    await expect(position).toHaveText(/Page 2 of/);
    await expect(edge).toHaveAttribute('data-side', 'right');
    await expect(edge).toHaveCSS('pointer-events', 'none');
    expect(await page.locator('.ereader-content').evaluate(el => el.getAnimations().length)).toBe(0);
    const savedPosition = await position.innerText();
    const anchor = await page.evaluate(id => JSON.parse(localStorage.getItem(`iqra-reading-${id}`)), book.id);
    expect(anchor.chapterId).toBeTruthy();
    expect(anchor.blockId).toBeTruthy();
    await page.reload();
    await expect(position).toHaveText(savedPosition);
    await expect(edge).toHaveCount(0);
    await page.keyboard.press('ArrowLeft');
    await expect(position).toHaveText(/Page 1 of/);
    await expect(edge).toHaveAttribute('data-side', 'left');
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.keyboard.press('ArrowRight');
    await expect(position).toHaveText(savedPosition);
    await expect(edge).toBeHidden();
    await page.keyboard.press('ArrowRight');
    await expect(position).not.toHaveText(savedPosition);
    await page.locator('[aria-controls="reading-preferences"]').click();
    const countBefore = Number((await position.innerText()).match(/of (\d+)/)[1]);
    for (let i = 0; i < 7; i++) await page.getByRole('button', { name: 'Increase reader text size' }).click();
    await expect.poll(async () => Number((await position.innerText()).match(/of (\d+)/)[1])).toBeGreaterThan(countBefore);
    const geometry = await footerGeometry(page);
    expect(geometry.contentBottom).toBeLessThanOrEqual(geometry.footerTop + .5);
    expect(geometry.footerHeight).toBeGreaterThan(25);
  } finally { await request.delete(`/api/books/${book.id}`); }
});

test('touch pagination and all reader themes stay readable on mobile', async ({ page, request, context }) => {
  const book = await sample(request);
  try {
    await page.setViewportSize({ width: 390, height: 844 });
    await openText(page, book);
    const viewport = page.locator('.ereader-viewport');
    await viewport.scrollIntoViewIfNeeded();
    const before = await page.getByTestId('reader-page-position').innerText();
    const rect = await viewport.boundingBox();
    const touch = await context.newCDPSession(page);
    await touch.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: rect.x + rect.width * .85, y: rect.y + rect.height * .5 }] });
    for (let step = 1; step <= 6; step++) await touch.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x: rect.x + rect.width * (.85 - .1 * step), y: rect.y + rect.height * .5 }] });
    await touch.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
    await expect(page.getByTestId('reader-page-position')).not.toHaveText(before);
    await page.locator('[aria-controls="reading-preferences"]').click();
    for (const theme of ['paper', 'sepia', 'night']) {
      await page.getByRole('button', { name: `${theme} theme`, exact: true }).click();
      for (const ratio of await readerContrast(page)) expect(ratio).toBeGreaterThanOrEqual(4.5);
    }
    const geometry = await footerGeometry(page);
    expect(geometry.pageWidth).toBeLessThanOrEqual(geometry.windowWidth + 1);
    expect(geometry.contentBottom).toBeLessThanOrEqual(geometry.footerTop + .5);
  } finally { await request.delete(`/api/books/${book.id}`); }
});

test('long titles and superscript references render while source comparison follows a page jump', async ({ page, request }) => {
  const book = await sample(request);
  try {
    const longTitle = 'An unusually long chapter title that must fit the running header without colliding with the reading controls';
    const chapter = book.chapters.find(c => c.blocks.some(block => block.type === 'paragraph'));
    chapter.title = longTitle;
    const paragraph = chapter.blocks.find(block => block.type === 'paragraph');
    paragraph.text = 'A source reference1 belongs to the story.';
    paragraph.runs = [{ text: 'A source reference' }, { text: '1', superscript: true }, { text: ' belongs to the story.' }];
    const saved = await request.put(`/api/books/${book.id}`, { data: { chapters: book.chapters } });
    expect(saved.ok()).toBe(true);
    await openText(page, book);
    const reference = page.locator('.ereader-content span').filter({ hasText: /^1$/ }).first();
    await expect(reference).toHaveCSS('vertical-align', 'super');
    expect(await reference.evaluate(el => parseFloat(getComputedStyle(el).fontSize) < parseFloat(getComputedStyle(el.parentElement).fontSize))).toBe(true);
    await expect(page.locator('.ereader-running-head')).toHaveAttribute('title', longTitle);
    expect(await page.locator('.ereader-running-head').evaluate(el => getComputedStyle(el).textOverflow)).toBe('ellipsis');
    await page.getByRole('button', { name: 'Compare PDF', exact: true }).click();
    const target = book.chapters.at(-1).source_page;
    await page.getByLabel('Source page', { exact: true }).fill(String(target));
    await expect(page.locator('.source-image img')).toHaveAttribute('src', new RegExp(`source-${target}\\.jpg`));
    await expect(page.locator('.ereader-running-head')).toHaveText(book.chapters.at(-1).title);
    const geometry = await footerGeometry(page);
    expect(geometry.contentBottom).toBeLessThanOrEqual(geometry.footerTop + .5);
  } finally { await request.delete(`/api/books/${book.id}`); }
});
