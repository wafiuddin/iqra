const { test, expect } = require('../../frontend/node_modules/@playwright/test');
const { execFileSync } = require('node:child_process');
const path = require('node:path');

const passage = 'A quiet station stood beside the river. Readers followed the railway through orchards and small towns, keeping their place as the printed pages became a flowing book. ';

async function makeSemanticBook(request) {
  const source = execFileSync(path.resolve(__dirname, '../../.venv/bin/python'), ['-c', [
    'import sys, pymupdf',
    'doc = pymupdf.open()',
    'for number in range(1, 7):',
    '    page = doc.new_page()',
    '    page.insert_text((55, 100), f"Semantic fixture source page {number}", fontsize=18)',
    '    page.insert_text((55, 150), "Original sample prose for contents and index navigation tests.", fontsize=12)',
    'doc.set_metadata({"title": "Semantic navigation fixture", "author": "Iqra tests"})',
    'sys.stdout.buffer.write(doc.tobytes())',
    'doc.close()',
  ].join('\n')]);
  const response = await request.post('/api/books', { multipart: { file: {
    name: 'semantic-fixture.pdf', mimeType: 'application/pdf', buffer: source,
  } } });
  expect(response.status()).toBe(202);
  const created = await response.json();
  await expect.poll(async () => (await (await request.get(`/api/books/${created.id}`)).json()).status,
    { timeout: 90000 }).toBe('ready');
  const book = await (await request.get(`/api/books/${created.id}`)).json();
  expect(book.stats.total_pages).toBeGreaterThanOrEqual(6);
  const filler = (prefix, sourcePage, count = 10) => Array.from({ length: count }, (_, i) => ({
    id: `${prefix}-${i}`, type: 'paragraph', source_page: sourcePage, text: `${i + 1}. ${passage.repeat(3)}`,
  }));
  const chapters = [
    { id: 'printed-contents', title: 'Printed contents', source_page: 1, blocks: [
      { id: 'contents-heading', type: 'heading', level: 1, source_page: 1, text: 'Printed contents' },
      { id: 'toc-same', type: 'toc-entry', source_page: 1, text: 'Introduction', page_label: 'xii', target_page: 2 },
      { id: 'toc-cross', type: 'toc-entry', source_page: 1, text: 'Maps & <Memories>', page_label: '27', target_page: 4, level: 2 },
      { id: 'toc-missing', type: 'toc-entry', source_page: 1, text: 'Omitted appendix', page_label: 'vi', target_page: book.stats.total_pages },
      ...filler('front-matter', 1),
      { id: 'same-target', type: 'heading', level: 2, source_page: 2, text: 'Introduction destination' },
      ...filler('introduction', 2, 4),
    ] },
    { id: 'railways', title: 'Railways and memories', source_page: 3, blocks: [
      { id: 'body-heading', type: 'heading', level: 1, source_page: 3, text: 'Railways and memories' },
      ...filler('body-before', 3),
      { id: 'cross-target', type: 'heading', level: 2, source_page: 4, text: 'Maps and memories destination' },
      ...filler('body-after', 4, 5),
    ] },
    { id: 'printed-index', title: 'Index', source_page: 5, blocks: [
      { id: 'index-heading', type: 'heading', level: 1, source_page: 5, text: 'Index' },
      ...Array.from({ length: 65 }, (_, i) => ({ id: `index-${i}`, type: 'index-entry', source_page: 5,
        level: i % 3 + 1, text: `${i === 0 ? 'Railways' : i === 1 ? 'East coast branch' : `Station ${i}`}, ${20 + i}–${24 + i}, ${37 + i}; routes, letters, and memories of the journey` })),
    ] },
  ];
  const saved = await request.put(`/api/books/${book.id}`, { data: { chapters } });
  expect(saved.ok()).toBe(true);
  return saved.json();
}

async function storedAnchor(page, id) {
  return page.evaluate(bookId => JSON.parse(localStorage.getItem(`iqra-reading-${bookId}`)), id);
}

async function firstCharacterIsInReader(page, blockId) {
  return page.evaluate(id => {
    const viewport = document.querySelector('.ereader-viewport');
    const block = document.querySelector(`[data-block-id="${id}"]`);
    if (!viewport || !block) return false;
    const node = document.createTreeWalker(block, NodeFilter.SHOW_TEXT).nextNode();
    if (!node || !node.textContent.length) return false;
    const range = document.createRange(); range.setStart(node, 0); range.setEnd(node, 1);
    const rect = range.getBoundingClientRect(), view = viewport.getBoundingClientRect();
    return rect.left >= view.left - 1 && rect.right <= view.right + 1 && rect.top >= view.top - 1 && rect.bottom <= view.bottom + 1;
  }, blockId);
}

async function expectDestination(page, book, blockId, chapterTitle) {
  await expect(page.locator('.ereader-running-head')).toHaveText(chapterTitle);
  await expect.poll(async () => firstCharacterIsInReader(page, blockId)).toBe(true);
  await expect.poll(async () => (await storedAnchor(page, book.id))?.blockId).toBe(blockId);
  expect(new URL(page.url()).hash).toBe('#' + book.id);
  await expect.poll(async () => Number((await page.getByTestId('reader-page-position').innerText()).match(/Page (\d+)/)?.[1] || 0)).toBeGreaterThan(1);
}

async function tapRightEdgeLink(page, context, selector) {
  const link = page.locator(selector);
  await link.scrollIntoViewIfNeeded();
  const rect = await link.boundingBox();
  const viewport = await page.locator('.ereader-viewport').boundingBox();
  const x = rect.x + rect.width - 4, y = rect.y + rect.height / 2;
  expect((x - viewport.x) / viewport.width).toBeGreaterThan(.82);
  const touch = await context.newCDPSession(page);
  await touch.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y }] });
  await touch.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
  await touch.detach();
}

test('printed contents links navigate within and across chapters without changing the book hash', async ({ page, request, context }) => {
  const book = await makeSemanticBook(request);
  try {
    await page.goto('/#' + book.id);
    await expect(page.getByTestId('reader-page-position')).toHaveText(/Page 1 of/);
    const sameLink = page.locator('[data-block-id="toc-same"] a');
    const crossLink = page.locator('[data-block-id="toc-cross"] a');
    await expect(sameLink).toHaveText('Introduction xii');
    await expect(crossLink).toHaveText('Maps & <Memories> 27');
    await expect(page.locator('[data-block-id="toc-missing"] a')).toHaveCount(0);
    await expect(page.locator('[data-block-id="toc-missing"]')).toHaveText('Omitted appendix vi');
    await expect.poll(async () => (await storedAnchor(page, book.id))?.chapterId).toBe('printed-contents');
    const contentsAnchor = await storedAnchor(page, book.id);
    await page.screenshot({ path: 'test-results/semantic-contents-desktop.png', fullPage: true });

    // The full-width contents link extends into the reader's edge-turn zone.
    // It must follow the link rather than advance another reader page.
    await tapRightEdgeLink(page, context, '[data-block-id="toc-same"] a');
    await expectDestination(page, book, 'same-target', 'Printed contents');
    await page.getByRole('button', { name: 'Back to contents', exact: true }).click();
    await expect(page.getByTestId('reader-page-position')).toHaveText(/Page 1 of/);
    await expect(sameLink).toBeInViewport();
    await expect.poll(async () => storedAnchor(page, book.id)).toEqual(contentsAnchor);
    await expect(page.getByRole('button', { name: 'Back to contents', exact: true })).toHaveCount(0);

    await crossLink.focus();
    await page.keyboard.press('Enter');
    await expectDestination(page, book, 'cross-target', 'Railways and memories');
    await page.getByRole('button', { name: 'Back to contents', exact: true }).click();
    await expect(page.locator('.ereader-running-head')).toHaveText('Printed contents');
    await expect(page.getByTestId('reader-page-position')).toHaveText(/Page 1 of/);
    await expect(crossLink).toBeInViewport();
    await expect.poll(async () => storedAnchor(page, book.id)).toEqual(contentsAnchor);

    // A followed source-page link must be the persisted destination after reload.
    await crossLink.focus();
    await page.keyboard.press('Enter');
    await expectDestination(page, book, 'cross-target', 'Railways and memories');
    await page.reload();
    await expectDestination(page, book, 'cross-target', 'Railways and memories');
    await expect(page.getByRole('button', { name: 'Back to contents', exact: true })).toHaveCount(0);
  } finally { await request.delete(`/api/books/${book.id}`); }
});

test('index indentation and reader footer remain separate after resizing and larger text', async ({ page, request }) => {
  const book = await makeSemanticBook(request);
  try {
    await page.goto('/#' + book.id);
    await page.locator('.chapter-list button').nth(2).click();
    await expect(page.locator('.ereader-running-head')).toHaveText('Index');
    const indent = await page.locator('[data-block-id="index-0"]').evaluate(element => {
      const second = document.querySelector('[data-block-id="index-2"]');
      return { parent: parseFloat(getComputedStyle(element).paddingInlineStart),
        child: parseFloat(getComputedStyle(second).paddingInlineStart), hanging: parseFloat(getComputedStyle(element).textIndent) };
    });
    expect(indent.child).toBeGreaterThan(indent.parent);
    expect(indent.hanging).toBeLessThan(0);
    await expect(page.locator('.reader-index-entry a')).toHaveCount(0);
    const position = page.getByTestId('reader-page-position');
    const beforePages = Number((await position.innerText()).match(/of (\d+)/)?.[1]);
    expect(beforePages).toBeGreaterThan(1);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.locator('[aria-controls="reading-preferences"]').click();
    for (let i = 0; i < 7; i++) await page.getByRole('button', { name: 'Increase reader text size' }).click();
    await expect.poll(async () => Number((await position.innerText()).match(/of (\d+)/)?.[1])).toBeGreaterThan(beforePages);
    await page.getByRole('button', { name: 'Close reader settings' }).click();
    await page.getByRole('button', { name: 'Next page', exact: true }).click();
    const geometry = await page.evaluate(() => {
      const viewport = document.querySelector('.ereader-viewport').getBoundingClientRect();
      const footer = document.querySelector('.ereader-page-footer').getBoundingClientRect();
      return { contentBottom: viewport.bottom, footerTop: footer.top, footerHeight: footer.height,
        documentWidth: document.documentElement.scrollWidth, viewportWidth: innerWidth };
    });
    expect(geometry.contentBottom).toBeLessThanOrEqual(geometry.footerTop + .5);
    expect(geometry.footerHeight).toBeGreaterThan(25);
    expect(geometry.documentWidth).toBeLessThanOrEqual(geometry.viewportWidth + 1);
    expect(new URL(page.url()).hash).toBe('#' + book.id);
    await page.screenshot({ path: 'test-results/semantic-index-mobile.png', fullPage: true });
  } finally { await request.delete(`/api/books/${book.id}`); }
});
