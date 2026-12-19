const { test, expect } = require('../../frontend/node_modules/@playwright/test');

const jawi = 'اين اياله چريتا ڤينديق تنتڠ سبواه ڤرڤوستاکاءن. ڤمباچ ممباچ دڠن تنڠ دان مڠيڠتي تمڤت باچاءن مريک. ';
const arabic = 'هذه فقرة تجريبية عن مكتبة هادئة وقراءة الكتب. يحتفظ القارئ بمكانه بين الصفحات ويعود إلى النص بسهولة. ';

async function makeBook(request, language) {
  const created = await (await request.post('/api/demo')).json();
  try {
    await expect.poll(async () => (await (await request.get(`/api/books/${created.id}`)).json()).status,
      { timeout: 90000 }).toBe('ready');
    const book = await (await request.get(`/api/books/${created.id}`)).json();
    const text = language.startsWith('ms') ? jawi : arabic;
    const firstRuns = [{ text: 'اين چريتا د ' }, { text: 'Kuala Lumpur 2026', bold: true },
      { text: ' دان چاتتن باچاءن' }, { text: '12', superscript: true, note_id: 'note-2-12' }, { text: '.' }];
    const filler = (prefix, source_page, count) => Array.from({ length: count }, (_, index) => ({
      id: `${prefix}-${index}`, type: 'paragraph', source_page, text: text.repeat(4),
    }));
    const chapters = [{ id: 'rtl-contents', title: 'فهرس المكتبة', source_page: 1, blocks: [
      { id: 'rtl-title', type: 'heading', level: 1, text: 'فهرس المكتبة', source_page: 1 },
      { id: 'rtl-toc-same', type: 'toc-entry', text: 'القراءة الأولى — Chapter A', page_label: '١٢', target_page: 2, source_page: 1 },
      { id: 'rtl-toc-cross', type: 'toc-entry', text: 'القراءة الثانية — Chapter B', page_label: '24', target_page: 4, source_page: 1 },
      { id: 'rtl-mixed', type: 'paragraph', text: firstRuns.map(run => run.text).join(''), runs: firstRuns, source_page: 1 },
      ...filler('rtl-before', 1, 18),
      { id: 'rtl-destination', type: 'heading', level: 2, text: 'بداية القراءة الأولى', source_page: 2 },
      ...filler('rtl-after', 2, 5),
      { id: 'note-2-12', type: 'footnote', text: '12. هذه ملاحظة تجريبية محفوظة مع النص الأصلي.', source_page: 2 },
    ] }, { id: 'rtl-second', title: 'القراءة الثانية', source_page: 3, blocks: [
      { id: 'rtl-second-title', type: 'heading', level: 1, text: 'القراءة الثانية', source_page: 3 },
      ...filler('rtl-second-before', 3, 5),
      { id: 'rtl-cross-destination', type: 'heading', level: 2, text: 'بداية القراءة الثانية', source_page: 4 },
      ...filler('rtl-second-after', 4, 4),
    ] }];
    const response = await request.put(`/api/books/${book.id}`, { data: {
      metadata: { ...book.metadata, title: 'RTL reading fixture', language },
      settings: { ...book.settings, alignment: 'left' }, chapters,
    } });
    expect(response.ok(), await response.text()).toBe(true);
    return response.json();
  } catch (error) {
    await request.delete(`/api/books/${created.id}`);
    throw error;
  }
}

async function anchor(page, id) {
  return page.evaluate(bookId => JSON.parse(localStorage.getItem(`iqra-reading-${bookId}`)), id);
}

async function anchorVisible(page, saved) {
  return page.evaluate(position => {
    const block = document.querySelector(`[data-block-id="${position.blockId}"]`);
    const view = document.querySelector('.ereader-viewport');
    if (!block || !view) return false;
    const walker = document.createTreeWalker(block, NodeFilter.SHOW_TEXT);
    let remaining = position.offset, node;
    while ((node = walker.nextNode())) {
      if (remaining < node.length) break;
      remaining -= node.length;
    }
    if (!node) return false;
    const range = document.createRange();
    range.setStart(node, remaining); range.setEnd(node, Math.min(node.length, remaining + 1));
    const character = range.getBoundingClientRect(), viewport = view.getBoundingClientRect();
    return character.left >= viewport.left - 1 && character.right <= viewport.right + 1
      && character.top >= viewport.top - 1 && character.bottom <= viewport.bottom + 1;
  }, saved);
}

async function swipeRight(page, context) {
  const viewport = page.locator('.ereader-viewport');
  await viewport.scrollIntoViewIfNeeded();
  const rect = await viewport.boundingBox();
  const touch = await context.newCDPSession(page);
  await touch.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: rect.x + rect.width * .2, y: rect.y + rect.height * .5 }] });
  for (let step = 1; step <= 6; step++) {
    await touch.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x: rect.x + rect.width * (.2 + .1 * step), y: rect.y + rect.height * .5 }] });
  }
  await touch.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
  await touch.detach();
}

test('Malay Jawi reads right to left with mirrored controls, mixed text, and stable long-chapter anchors', async ({ page, request, context }) => {
  const book = await makeBook(request, 'ms-Arab');
  try {
    await page.goto('/#' + book.id);
    const reader = page.locator('.iqra-reader');
    const position = page.getByTestId('reader-page-position');
    await expect(reader).toHaveAttribute('data-reading-direction', 'rtl');
    await expect(page.locator('[data-block-id="rtl-mixed"]')).toHaveAttribute('dir', 'rtl');
    await expect(page.locator('[data-block-id="rtl-mixed"]')).toHaveCSS('text-align', 'start');
    await expect(page.locator('.ereader-content')).toHaveAttribute('lang', 'ms-Arab');
    await expect(page.locator('.ereader-content')).toHaveCSS('direction', 'ltr');
    expect(await page.locator('.ereader-content').evaluate(element => getComputedStyle(element).fontFamily)).toContain('Geeza Pro');
    await expect.poll(async () => Number((await position.innerText()).match(/of (\d+)/)?.[1] || 0)).toBeGreaterThan(8);
    const next = page.getByRole('button', { name: 'Next page', exact: true });
    const previous = page.getByRole('button', { name: 'Previous page', exact: true });
    expect((await next.boundingBox()).x).toBeLessThan((await previous.boundingBox()).x);
    await expect(page.getByLabel('Chapter reading progress', { exact: true })).toHaveAttribute('dir', 'rtl');
    await expect(page.locator('[data-block-id="rtl-mixed"]')).toHaveText(book.chapters[0].blocks[3].text);
    const latin = page.locator('[data-block-id="rtl-mixed"] span').filter({ hasText: /^Kuala Lumpur 2026$/ });
    expect(await latin.evaluate(element => {
      const node = element.firstChild, first = document.createRange(), second = document.createRange();
      first.setStart(node, 0); first.setEnd(node, 1); second.setStart(node, 1); second.setEnd(node, 2);
      return first.getBoundingClientRect().left < second.getBoundingClientRect().left;
    })).toBe(true);

    await page.locator('.ereader-viewport').focus();
    await page.keyboard.press('ArrowLeft');
    await expect(position).toHaveText(/Page 2 of/);
    await expect(page.locator('.page-edge')).toHaveAttribute('data-side', 'left');
    await page.keyboard.press('ArrowRight');
    await expect(position).toHaveText(/Page 1 of/);
    await next.click();
    await expect(position).toHaveText(/Page 2 of/);
    const saved = await anchor(page, book.id), savedPosition = await position.innerText();
    await expect.poll(() => anchorVisible(page, saved)).toBe(true);
    await page.reload();
    await expect(position).toHaveText(savedPosition);
    expect(await anchor(page, book.id)).toEqual(saved);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.locator('[aria-controls="reading-preferences"]').click();
    await page.getByRole('button', { name: 'Increase reader text size' }).click();
    await page.getByRole('button', { name: 'Increase reader text size' }).click();
    await page.getByRole('button', { name: 'Close reader settings' }).click();
    await expect.poll(() => anchorVisible(page, saved)).toBe(true);
    expect(await anchor(page, book.id)).toEqual(saved);
    const beforeSwipe = Number((await position.innerText()).match(/Page (\d+)/)[1]);
    await swipeRight(page, context);
    await expect(position).toHaveText(new RegExp(`Page ${beforeSwipe + 1} of`));
    const geometry = await page.evaluate(() => ({
      contentBottom: document.querySelector('.ereader-viewport').getBoundingClientRect().bottom,
      footerTop: document.querySelector('.ereader-page-footer').getBoundingClientRect().top,
      width: document.documentElement.scrollWidth, screen: innerWidth,
    }));
    expect(geometry.contentBottom).toBeLessThanOrEqual(geometry.footerTop + 1);
    expect(geometry.width).toBeLessThanOrEqual(geometry.screen + 1);
    await page.screenshot({ path: 'test-results/jawi-reader-mobile.png', fullPage: true });
  } finally { await request.delete(`/api/books/${book.id}`).catch(() => {}); }
});

test('Arabic notes and contents restore their anchors, while explicit script tags control reading direction', async ({ page, request }) => {
  const book = await makeBook(request, 'ar');
  try {
    await page.goto('/#' + book.id);
    const position = page.getByTestId('reader-page-position');
    await expect(position).toHaveText(/Page 1 of/);
    await expect.poll(async () => (await anchor(page, book.id))?.blockId).toBeTruthy();
    const start = await anchor(page, book.id);
    await page.getByRole('link', { name: 'Read note 12', exact: true }).click();
    await expect(page.locator('[data-block-id="note-2-12"]')).toHaveAttribute('aria-current', 'true');
    await expect.poll(() => anchorVisible(page, { chapterId: 'rtl-contents', blockId: 'note-2-12', offset: 0 })).toBe(true);
    await page.getByRole('button', { name: 'Back to text', exact: true }).click();
    await expect(position).toHaveText(/Page 1 of/);
    expect(await anchor(page, book.id)).toEqual(start);
    await expect(page.locator('[data-block-id="rtl-toc-same"] bdi')).toHaveText('١٢');
    for (const [linkId, targetId, chapterId] of [
      ['rtl-toc-same', 'rtl-destination', 'rtl-contents'],
      ['rtl-toc-cross', 'rtl-cross-destination', 'rtl-second'],
    ]) {
      await page.locator(`[data-block-id="${linkId}"] a`).focus();
      await page.keyboard.press('Enter');
      await expect.poll(() => anchorVisible(page, { chapterId, blockId: targetId, offset: 0 })).toBe(true);
      expect(await anchor(page, book.id)).toEqual({ chapterId, blockId: targetId, offset: 0 });
      expect(new URL(page.url()).hash).toBe('#' + book.id);
      await page.getByRole('button', { name: 'Back to contents', exact: true }).click();
      await expect(position).toHaveText(/Page 1 of/);
      expect(await anchor(page, book.id)).toEqual(start);
    }
    await page.screenshot({ path: 'test-results/arabic-reader-desktop.png', fullPage: true });
    for (const [language, direction] of [['ms', 'ltr'], ['ms-Arab-MY', 'rtl'], ['ara', 'rtl'], ['he', 'rtl'], ['fa', 'rtl'], ['ur', 'rtl'], ['ar-Latn', 'ltr']]) {
      await page.getByRole('tab', { name: 'Book details', exact: true }).click();
      await page.getByLabel(/^Book language/).fill(language);
      await page.getByRole('tab', { name: 'Reading preview', exact: true }).click();
      await expect(page.locator('.iqra-reader')).toHaveAttribute('data-reading-direction', direction);
    }
  } finally { await request.delete(`/api/books/${book.id}`).catch(() => {}); }
});
