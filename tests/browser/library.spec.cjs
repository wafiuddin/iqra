const { test, expect } = require('../../frontend/node_modules/@playwright/test');

function book(id, title, author, day, status = 'ready') {
  const date = `2026-01-0${day}T12:00:00Z`;
  return {
    id, filename: `${id}.pdf`, status, created_at: date, updated_at: date,
    stage: status === 'ready' ? 'Ready to review' : 'Reading PDF', progress: status === 'ready' ? 100 : 12,
    metadata: { title, author, language: 'en', description: '' },
    settings: { cover_page: 1, start_page: 1 }, cover: { source: 'pdf', page: 1 },
    stats: { pages: 12, total_pages: 12, words: 2400, chapters: status === 'ready' ? 3 : 0, images: 1 },
    exports: status === 'ready' ? { epub: `/api/books/${id}/download/epub` } : {},
    validation: { status: 'not_run', engine: '', messages: [] }, warnings: [],
  };
}

const ruby = book('red-draft', 'Ruby Bay', 'Bea Tan', 5);
const blue = book('winter', 'Blue Hills', 'Zara Lee', 4);
const gold = book('morning', 'Golden Sun', 'Ada Rose', 3);
const button = (scope, name) => scope.getByRole('button', { name, exact: typeof name === 'string' });

// Keep these interactions local, even when the browser is pointed at a real library.
async function visitLibrary(page, books) {
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.route('**/api/**', route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (request.method() === 'GET') {
      if (path === '/api/health') return route.fulfill({ json: {
        status: 'ok', app: 'Iqra', kepubify: true, epubcheck: true, ocr: true,
        ocr_languages: ['eng'], ocr_auto_languages: ['eng'],
      } });
      if (path === '/api/books') return route.fulfill({ json: books });
      if (path.endsWith('/assets/cover.jpg')) {
        if (path.includes('/missing/')) return route.fulfill({ status: 404, body: '' });
        return route.fulfill({
          contentType: 'image/svg+xml',
          body: '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="300"><rect width="200" height="300" fill="#264F68"/></svg>',
        });
      }
    }
    errors.push(`${request.method()} ${path}`);
    return route.fulfill({ status: 405, json: { detail: 'Read-only library fixture' } });
  });
  await page.goto('/');
  await expect(button(page, 'Try a sample book')).toBeVisible();
  return errors;
}

async function expectBooks(page, books) {
  const covers = page.locator('.book-card .book-open');
  await expect(covers).toHaveCount(books.length);
  for (const [index, item] of books.entries()) {
    await expect(covers.nth(index)).toHaveAccessibleName(`Open ${item.metadata.title}`);
  }
}

async function expectFits(page) {
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(1);
}

async function expectCoverFits(scope) {
  const image = scope.locator('.book-cover > img');
  await image.scrollIntoViewIfNeeded();
  await expect(image).toBeVisible();
  await expect.poll(() => scope.evaluate(root => {
    const frame = root.querySelector('.book-cover');
    const img = frame.querySelector('img');
    if (!img?.complete || !img.naturalWidth || !img.naturalHeight) return ['cover did not load'];
    const area = frame.getBoundingClientRect();
    const cover = img.getBoundingClientRect();
    const issues = [];
    if (cover.left < area.left - 1 || cover.right > area.right + 1 ||
        cover.top < area.top - 1 || cover.bottom > area.bottom + 1) issues.push('cover exceeds its frame');
    for (const item of root.querySelectorAll('button, .book-copy, .surprise-pick h3')) {
      // The grid heart is intentionally drawn over the book.
      if (item.contains(img) || item.matches('.book-grid .heart-button')) continue;
      const box = item.getBoundingClientRect();
      if (Math.min(cover.bottom, box.bottom) - Math.max(cover.top, box.top) > 1 &&
          Math.min(cover.right, box.right) - Math.max(cover.left, box.left) > 1) {
        issues.push('cover overlaps ' + (item.getAttribute('aria-label') || item.textContent));
      }
    }
    return issues;
  }), { message: 'Keep the loaded cover inside its frame and clear of text and actions' }).toEqual([]);
}

test('the illustration switches between moonlight and daylight and remembers the choice', async ({ page }) => {
  const errors = await visitLibrary(page, [ruby]);
  const stars = page.locator('.library-scene .night-stars');
  const moonlight = button(page, 'Change illustration to moonlight');
  const daylight = button(page, 'Change illustration to daylight');
  await expect(stars).toHaveCSS('opacity', '0');
  await moonlight.press('Enter');
  await expect(stars).toHaveCSS('opacity', '1');
  await page.reload();
  await expect(daylight).toBeVisible();
  await expect(stars).toHaveCSS('opacity', '1');
  await daylight.click();
  await expect(stars).toHaveCSS('opacity', '0');
  await page.reload();
  await expect(moonlight).toBeVisible();
  expect(errors).toEqual([]);
});

test('book actions use the saved downloads, close on Escape and respect canceled deletion', async ({ page }) => {
  const both = { ...ruby, exports: { ...ruby.exports, kepub: `/api/books/${ruby.id}/download/kepub` } };
  const errors = await visitLibrary(page, [both, blue]);
  const actions = button(page, 'Actions for Ruby Bay');
  await actions.press('Enter');
  await expect(actions).toHaveAttribute('aria-expanded', 'true');
  for (const [format, url] of Object.entries(both.exports)) {
    const link = page.getByRole('link', { name: `Download ${format.toUpperCase()}`, exact: true });
    await expect(link).toHaveAttribute('href', url);
    await expect(link).toHaveAttribute('download', /.*/);
  }
  await page.keyboard.press('Tab');
  await expect(page.getByRole('link', { name: 'Download EPUB', exact: true })).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(actions).toHaveAttribute('aria-expanded', 'false');
  await expect(actions).toBeFocused();

  const other = button(page, 'Actions for Blue Hills');
  await other.click();
  await expect(page.getByRole('link', { name: 'Download EPUB', exact: true })).toHaveAttribute('href', blue.exports.epub);
  await expect(page.getByRole('link', { name: 'Download KEPUB', exact: true })).toHaveCount(0);
  let confirmation;
  page.once('dialog', async dialog => {
    confirmation = { type: dialog.type(), message: dialog.message() };
    await dialog.dismiss();
  });
  await button(page, 'Delete Blue Hills').click();
  expect(confirmation).toEqual({ type: 'confirm', message: expect.stringContaining('Blue Hills') });
  await expect(other).toHaveAttribute('aria-expanded', 'false');
  await expect(other).toBeFocused();
  await expectBooks(page, [both, blue]);
  expect(errors).toEqual([]);
});

test('the shelf searches titles, authors and filenames, sorts books and remembers the chosen view', async ({ page }) => {
  const errors = await visitLibrary(page, [ruby, blue, gold]);
  await expect(page.locator('.book-grid')).toBeVisible();
  await expectBooks(page, [ruby, blue, gold]);
  const search = page.getByLabel('Search your books');
  for (const [query, match] of [['HILLS', blue], ['ada rose', gold], ['red-draft', ruby]]) {
    await search.fill(query);
    await expectBooks(page, [match]);
  }
  await search.fill('unmatched query');
  await expectBooks(page, []);
  await button(page, 'Clear search').click();
  await expect(search).toHaveValue('');
  const sort = page.getByRole('combobox', { name: 'Sort books' });
  for (const [label, order] of [
    ['Oldest first', [gold, blue, ruby]], ['Title A–Z', [blue, gold, ruby]],
    ['Newest first', [ruby, blue, gold]], ['Author A–Z', [gold, ruby, blue]],
  ]) {
    await sort.selectOption({ label });
    await expectBooks(page, order);
  }
  await button(page, 'List view').click();
  await expect(page.locator('.book-list')).toBeVisible();
  await page.reload();
  await expect(page.locator('.book-list')).toBeVisible();
  await expect(sort).toHaveValue('author');
  await expectBooks(page, [gold, ruby, blue]);
  await button(page, 'Grid view').click();
  await expect(page.locator('.book-grid')).toBeVisible();
  expect(errors).toEqual([]);
});

test('keyboard favorites survive reload and can be removed from the filtered shelf', async ({ page }) => {
  const errors = await visitLibrary(page, [ruby, blue, gold]);
  await button(page, 'Add Blue Hills to favorites').press('Space');
  const remove = button(page, 'Remove Blue Hills from favorites');
  await expect(remove).toBeVisible();
  await page.reload();
  await expect(remove).toBeVisible();
  await button(page, /^Favorites\b/).press('Enter');
  await expectBooks(page, [blue]);
  await remove.click();
  await expectBooks(page, []);
  await button(page, /^Your library\b/).click();
  await expectBooks(page, [ruby, blue, gold]);
  await expect(button(page, 'Add Blue Hills to favorites')).toBeVisible();
  expect(errors).toEqual([]);
});

test('Surprise me rerolls between ready books and restores keyboard focus on Escape', async ({ page }) => {
  const errors = await visitLibrary(page, [
    ruby, blue, gold, book('busy', 'Unfinished', 'Ari', 2, 'processing'), book('failed', 'Needs repair', 'Bea', 1, 'error'),
  ]);
  // Only the first two matching books are ready. Golden Sun is ready but filtered out.
  await page.getByLabel('Search your books').fill('b');
  await expect(page.locator('.book-card')).toHaveCount(4);
  const surprise = button(page, 'Surprise me');
  await surprise.press('Enter');
  const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText(/Ruby Bay|Blue Hills/);
  await expect(button(dialog, 'Open book')).toBeVisible();
  const next = (await dialog.innerText()).includes('Ruby Bay') ? 'Blue Hills' : 'Ruby Bay';
  await button(dialog, 'Pick another').press('Enter');
  await expect(dialog).toContainText(next);
  await page.keyboard.press('Escape');
  await expect(dialog).toBeHidden();
  await expect(surprise).toBeFocused();
  expect(errors).toEqual([]);
});

test('narrow layouts fit a missing cover, long Arabic title, list rows and sample choices', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  const missing = book('missing', 'رحلة طويلة بين الجبال والبحار بحثاً عن مكتبة صغيرة', 'ليلى حسن', 6);
  missing.metadata.language = 'ar';
  const errors = await visitLibrary(page, [missing, ruby]);
  const open = button(page, `Open ${missing.metadata.title}`);
  await open.scrollIntoViewIfNeeded();
  await expect(open).toBeVisible();
  await expect(open.locator('.cover-placeholder')).toBeVisible();
  await expectFits(page);
  await button(page, 'List view').click();
  await expect(page.locator('.book-list')).toBeVisible();
  await expect(open).toBeVisible();
  await expectFits(page);
  await button(page, /^Samples\b/).click();
  await expect(page.locator('.sample-card')).toHaveCount(8);
  await expectFits(page);
  await button(page, 'Surprise me').click();
  await expect(button(page.getByRole('dialog'), 'Read sample')).toBeVisible();
  await expectFits(page);
  expect(errors).toEqual([]);
});

test('at 320px library and sample covers fit their frames and clear the surprise controls', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  await page.emulateMedia({ reducedMotion: 'reduce' });
  const errors = await visitLibrary(page, [ruby, blue]);
  await expectCoverFits(page.locator('.book-grid .book-card').first());
  await button(page, 'List view').click();
  await expectCoverFits(page.locator('.book-list .book-card').first());
  const dialog = page.getByRole('dialog');
  for (const label of ['Open book', 'Read sample']) {
    if (label === 'Read sample') {
      await button(page, /^Samples\b/).click();
      await expectCoverFits(page.locator('.sample-card').first());
    }
    await button(page, 'Surprise me').click();
    await expect(button(dialog, label)).toBeVisible();
    await expectCoverFits(dialog);
    await button(dialog, 'Pick another').click();
    await expectCoverFits(dialog);
    await page.keyboard.press('Escape');
    await expect(dialog).toBeHidden();
  }
  expect(errors).toEqual([]);
});

test('a new library offers eight filterable samples without creating any books', async ({ page }) => {
  const errors = await visitLibrary(page, []);
  await expect(page.locator('.sample-card')).toHaveCount(8);
  await expect(button(page, 'Choose a PDF')).toBeVisible();
  for (const [label, ids] of [
    ['Short stories', ['moon', 'tide', 'cloud', 'garden']],
    ['Arabic & Jawi', ['arabic', 'jawi']],
    ['Comics & manga', ['comic', 'manga']],
  ]) {
    await button(page, label).click();
    const cards = page.locator('.sample-card');
    await expect(cards).toHaveCount(ids.length);
    expect(await cards.evaluateAll(nodes => nodes.map(node => node.dataset.color))).toEqual(ids);
    await button(page, 'Surprise me').click();
    const title = await page.locator('.surprise-pick h3').innerText();
    expect(await cards.locator('strong').allInnerTexts()).toContain(title);
    await page.keyboard.press('Escape');
  }
  await button(page, 'All').click();
  await expect(page.locator('.sample-card')).toHaveCount(8);
  for (const width of [1440, 660, 390, 320]) {
    await page.setViewportSize({ width, height: 844 });
    await expectFits(page);
    if (width <= 660) {
      const hint = await page.locator('.file-hint').boundingBox();
      const plane = await page.locator('.fly-letter').boundingBox();
      expect(plane.y).toBeGreaterThan(hint.y + hint.height);
    }
  }
  expect(errors).toEqual([]);
});
