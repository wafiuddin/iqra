const { test, expect } = require('../../frontend/node_modules/@playwright/test');

const button = (page, name) => page.getByRole('button', { name, exact: true });
const activity = page => page.evaluate(() => JSON.parse(localStorage.getItem('iqra-activity-ferry')));
const passage = 'Copper Lantern';
const lead = 'The ferry carries a basket of flowers past the old jetty. '.repeat(105);

async function open(page, art = false) {
  const blocks = art ? [
    [1, 'page-1.jpg'], [2, 'page-2-left.png'], [2, 'page-2-right.png'], [3, 'page-3.jpg'],
  ].map(([source_page, src], i) => ({ id: 'sheet-' + i, type: 'image', source_page, src, text: '' })) : [{
    id: 'text', type: 'paragraph', source_page: 1, text: lead + passage + ' ' + lead,
    runs: [{ text: lead }, { text: 'Copper ', italic: true }, { text: 'Lantern', bold: true }, { text: ' ' + lead }],
  }];
  const book = {
    id: 'ferry', status: 'ready', updated_at: 'abc', filename: 'ferry.pdf',
    metadata: { title: 'Night crossing', language: 'en' },
    settings: { mode: art ? 'facsimile' : 'auto', ocr: 'off', start_page: 1, cover_page: null,
      page_direction: art ? 'rtl' : 'ltr', alignment: 'left', paragraph_spacing: 'indented' },
    stats: { pages: art ? 3 : 1, chapters: 1, words: art ? 0 : 2102 },
    warnings: [], exports: {}, validation: { status: 'not_run' },
    chapters: [{ id: 'river', title: 'The last ferry', source_page: 1, blocks }],
  };
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname;
    if (path.includes('/assets/')) return route.fulfill({ contentType: 'image/svg+xml',
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="600"><rect width="400" height="600" fill="#bcd9ef"/></svg>' });
    const json = path.endsWith('/notebook') ? { revision: 0, entries: [] } :
      path.endsWith('/ferry') ? book : path === '/api/books' ? [book] : {};
    return route.fulfill({ json });
  });
  await page.goto('/#ferry');
  await expect(page.getByTestId('reader-page-position')).toHaveText(/Page 1 of/);
  await page.evaluate(() => document.fonts.ready.then(() => true));
}

async function checkFrame(page) {
  await expect(page.locator('.ereader-page-footer')).toBeInViewport({ ratio: .98 });
  await expect.poll(() => page.evaluate(() => {
    const view = document.querySelector('.ereader-viewport').getBoundingClientRect();
    const footer = document.querySelector('.ereader-page-footer').getBoundingClientRect();
    const reader = document.querySelector('.iqra-reader');
    return view.bottom <= footer.top + 1 && footer.height > 25 &&
      reader.scrollWidth <= reader.clientWidth + 1 && document.documentElement.scrollWidth <= innerWidth + 1;
  })).toBe(true);
}

async function checkPassage(page) {
  // The same block spans many columns. Check the exact character, not the paragraph box.
  await expect.poll(() => page.evaluate(() => {
    const range = Array.from(CSS.highlights.get('iqra-passage') || [])[0];
    const rect = range?.getClientRects()[0];
    const view = document.querySelector('.ereader-viewport').getBoundingClientRect();
    return rect && rect.left >= view.left - 1 && rect.left < view.right &&
      rect.top >= view.top - 1 && rect.bottom <= view.bottom + 1 ? range.toString() : '';
  })).toBe(passage);
  expect(await page.evaluate(() => JSON.parse(localStorage.getItem('iqra-reading-ferry'))))
    .toEqual({ chapterId: 'river', blockId: 'text', offset: lead.length });
}

test('focus enlarges the mounted reader and keeps an exact styled passage across resizing and Escape', async ({ page }, info) => {
  await open(page);
  await button(page, 'Find in book').click();
  const search = page.getByRole('searchbox', { name: 'Search book text' });
  await search.fill(passage);
  await search.press('Enter');
  await checkPassage(page);
  const view = page.locator('.ereader-viewport');
  const original = await view.elementHandle();
  const width = (await view.boundingBox()).width;
  await button(page, 'Focus mode').click();
  await expect(button(page, 'Exit focus')).toBeVisible();
  await expect.poll(async () => (await view.boundingBox()).width).toBeGreaterThan(width);
  await checkFrame(page);
  await checkPassage(page);
  expect(await page.locator('.find-trigger').evaluate(el => {
    el.focus();
    return !!el.closest('[inert]') && document.activeElement !== el;
  })).toBe(true);
  await page.screenshot({path:info.outputPath('focus-desktop.png')});
  await page.setViewportSize({ width: 320, height: 740 });
  await checkFrame(page);
  await checkPassage(page);
  await page.locator('[aria-controls="reading-preferences"]').click();
  await button(page, 'night theme').click();
  await button(page, 'Increase reader text size').click();
  await page.keyboard.press('Escape');
  await expect(page.locator('#reading-preferences')).toHaveCount(0);
  await expect(button(page, 'Exit focus')).toBeVisible();
  await checkFrame(page);
  await checkPassage(page);
  await page.screenshot({path:info.outputPath('focus-phone.png')});
  await page.keyboard.press('Escape');
  await expect(button(page, 'Focus mode')).toBeFocused();
  await checkPassage(page);
  expect(await view.evaluate((node, initial) => node === initial, original)).toBe(true);
});

test('previewing a conversion leaves the shelf untouched until an intentional page turn', async ({ page }) => {
  await open(page);
  await expect(button(page, 'Next page')).toBeEnabled();
  expect(await activity(page)).toBeNull();
  await button(page, 'Next page').click();
  await expect(page.getByTestId('reader-page-position')).toHaveText(/Page 2 of/);
  const saved = await activity(page);
  expect(saved).toEqual({ at: expect.any(Number), page: 1, revision: 'legacy' });
  const position = page.getByTestId('reader-page-position');
  const before = await position.textContent();
  await page.setViewportSize({ width: 390, height: 780 });
  await expect(position).not.toHaveText(before);
  expect(await activity(page)).toEqual(saved);
});

test('phone focus keeps RTL spread halves, controls and notebook Escape independent', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 740 });
  await open(page, true);
  const image = page.locator('.sheet-view img');
  const position = page.getByTestId('reader-page-position');
  const footerFits = () => page.locator('.ereader-page-footer').evaluate(footer =>
    footer.getBoundingClientRect().bottom <= footer.parentElement.getBoundingClientRect().bottom);
  expect(await footerFits()).toBe(true);
  expect(await activity(page)).toBeNull();
  await button(page, 'Focus mode').click();
  await expect(button(page, 'Exit focus')).toBeVisible();
  expect((await activity(page)).page).toBe(1);
  await checkFrame(page);
  await page.keyboard.press('ArrowLeft');
  await expect(position).toHaveText('Page 2 of 4');
  await expect(image).toHaveAttribute('src', /page-2-right\.png/);
  await button(page, 'Notebook').click();
  const notebook = page.getByRole('dialog', { name: 'Reading notebook' });
  await expect(button(notebook, 'Bookmark here')).toBeEnabled();
  await page.keyboard.press('ArrowLeft');
  await page.keyboard.press('Escape');
  await expect(notebook).toHaveCount(0);
  await expect(button(page, 'Exit focus')).toBeVisible();
  await expect(position).toHaveText('Page 2 of 4');
  await button(page, 'Next page').click();
  await expect(image).toHaveAttribute('src', /page-2-left\.png/);
  // Sheet three is still the second PDF page.
  expect((await activity(page)).page).toBe(2);
  await button(page, 'Zoom in').click();
  await expect(page.locator('.sheet-view')).toHaveClass(/zoomed/);
  await page.keyboard.press('Escape');
  await expect(button(page, 'Zoom in')).toBeVisible();
  await expect(button(page, 'Exit focus')).toBeVisible();
  await page.setViewportSize({ width: 740, height: 320 });
  await checkFrame(page);
  await button(page, 'Exit focus').click();
  await expect(button(page, 'Focus mode')).toBeFocused();
  await expect(position).toHaveText('Page 3 of 4');
  await expect(image).toHaveAttribute('src', /page-2-left\.png/);
});
