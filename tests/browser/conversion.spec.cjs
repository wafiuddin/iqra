const { test, expect } = require('../../frontend/node_modules/@playwright/test');

// Hold each phase until its assertions finish. The real studio poll picks up each change.
async function openJob(page, overrides = {}) {
  const job = {
    id: 'conversion-preview', filename: 'Cloud atlas.pdf', status: 'queued', stage: 'Waiting to process', progress: 0,
    created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z',
    metadata: { title: 'Cloud atlas', author: '', language: 'en', description: '' },
    settings: { mode: 'auto', start_page: 1, cover_page: null, page_direction: 'auto' },
    stats: { pages: 0, words: 0, chapters: 0, images: 0, ocr_pages: 0, preserved_pages: 0 },
    chapters: [], warnings: [], exports: {}, cover: { source: 'none' },
    validation: { status: 'not_run', engine: '', messages: [] }, ...overrides,
  };
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.route('**/api/**', route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (request.method() === 'GET') {
      if (path === '/api/health') return route.fulfill({ json: { status: 'ok', ocr_languages: ['eng'] } });
      if (path === '/api/books') return route.fulfill({ json: [job] });
      if (path === '/api/books/' + job.id) return route.fulfill({ json: job });
    }
    errors.push(request.method() + ' ' + path);
    return route.abort();
  });
  await page.goto('/#' + job.id);
  const card = page.locator('.conversion-card');
  await expect(card).toBeVisible();
  return { job, errors, card, motion: card.locator('.conversion-motion svg') };
}

async function expectProgress(card, stage, percent) {
  await expect(card).toContainText(stage);
  await expect(card.getByRole('progressbar')).toHaveAttribute('aria-valuenow', String(percent));
  await expect(card.getByText(percent + '%', { exact: true })).toBeVisible();
}

test('conversion follows worker progress through export and returns to the reader', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  const { job, errors, card, motion } = await openJob(page, { progress: -1 });
  await expectProgress(card, job.stage, 0);
  await expect(page.locator('.studio-page')).toContainText(job.metadata.title);

  Object.assign(job, { status: 'processing', stage: 'Reading page 7 of 12', progress: 61 });
  await expectProgress(card, job.stage, 61);
  await expect(card.locator('.conversion-art')).toHaveAttribute('aria-hidden', 'true');
  await expect(motion).toBeVisible();
  // A shared tangent array can send one corner hundreds of pixels off the
  // book even when the SVG mounts and appears to be moving.
  const bounds = await motion.evaluate(async svg => {
    const end = performance.now() + 3100;
    let left = Infinity, right = 0, top = Infinity, bottom = 0;
    while (performance.now() < end) {
      await new Promise(requestAnimationFrame);
      const box = svg.getBBox();
      if (!box.width && !box.height) continue; // Only the still book shows between turns.
      left = Math.min(left, box.x);
      right = Math.max(right, box.x + box.width);
      top = Math.min(top, box.y);
      bottom = Math.max(bottom, box.y + box.height);
    }
    return { left, right, top, bottom };
  });
  expect(bounds.left).toBeGreaterThan(285);
  expect(bounds.left).toBeLessThan(320);
  expect(bounds.right).toBeGreaterThan(480);
  expect(bounds.right).toBeLessThan(515);
  expect(bounds.top).toBeGreaterThan(130);
  expect(bounds.top).toBeLessThan(150);
  expect(bounds.bottom).toBeLessThan(245);

  await card.getByRole('button', { name: 'Pause animation' }).click();
  const paused = await motion.innerHTML();
  Object.assign(job, { status: 'exporting', stage: 'Typesetting your ebook', progress: 20 });
  await expectProgress(card, job.stage, 20);
  expect(await motion.innerHTML()).toEqual(paused);
  await card.getByRole('button', { name: 'Resume animation' }).click();
  await expect.poll(async () => (await motion.innerHTML()) !== paused).toBe(true);
  Object.assign(job, { stage: 'Checking EPUB standards', progress: 101 });
  await expectProgress(card, job.stage, 100);

  Object.assign(job, { status: 'ready', stage: 'Ready to review', progress: 100,
    stats: { ...job.stats, pages: 12, chapters: 1, words: 4 },
    chapters: [{ id: 'one', title: 'Sky', source_page: 1, blocks: [
      { id: 'first', type: 'paragraph', source_page: 1, text: 'The clouds drifted east.' },
    ] }],
  });
  await expect(card).toHaveCount(0);
  await expect(page.getByTestId('reader-page-position')).toBeVisible();
  expect(errors).toEqual([]);
});

test('a narrow conversion view honors changes to reduced motion without losing progress', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  await page.emulateMedia({ reducedMotion: 'reduce' });
  const title = 'FieldNotes'.repeat(15);
  const { job, errors, card, motion } = await openJob(page, {
    filename: title + '.pdf', metadata: { title, author: '', language: 'en', description: '' },
    status: 'processing', stage: 'Recognizing text on page 32', progress: 37,
  });
  await expectProgress(card, job.stage, 37);
  await expect(page.locator('.studio-page')).toContainText(title);
  await expect(motion).toHaveCount(0);
  await expect(card.locator('.conversion-art svg').first()).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await expect(motion).toBeVisible();
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await expect(motion).toHaveCount(0);
  await expect(card.locator('.conversion-art svg').first()).toBeVisible();
  await expectProgress(card, job.stage, 37);
  expect(errors).toEqual([]);
});

test('progress works even when the animation cannot load', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  let blocked = false;
  await page.route('**/*pageTurn*', route => {
    blocked = true;
    return route.abort();
  });
  const { job, card, motion, errors } = await openJob(page);
  await expect.poll(() => blocked).toBe(true);
  Object.assign(job, { status: 'processing', stage: 'Reading page 10 of 24', progress: 21 });
  await expectProgress(card, job.stage, 21);
  await expect(card.locator('.conversion-art > svg')).toBeVisible();
  await expect(motion).toHaveCount(0);
  await expect(card.getByRole('button', { name: 'Pause animation' })).toHaveCount(0);
  expect(errors).toEqual([]);
});
