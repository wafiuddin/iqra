const { test, expect } = require('../../frontend/node_modules/@playwright/test');

// Exercise the real application UI without creating, editing, or deleting library books.
const previewBook = {
  id: 'branding-preview', filename: 'A quiet chapter.pdf', status: 'ready', stage: 'Ready to review', progress: 100,
  created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z',
  metadata: { title: 'A quiet chapter', author: 'Mira Tan', language: 'en', description: '' },
  settings: { mode: 'auto', remove_headers: true, dehyphenate: true, detect_chapters: true, include_images: true,
    ocr: 'auto', ocr_language: 'eng', start_page: 1, end_page: null, cover_page: 1,
    paragraph_spacing: 'indented', font_family: 'serif', alignment: 'left', line_height: 1.55 },
  stats: { pages: 1, total_pages: 1, words: 26, chapters: 1, images: 0, ocr_pages: 0, preserved_pages: 0 },
  warnings: [], cover: { source: 'pdf', page: 1 },
  chapters: [{ id: 'chapter-one', title: 'A quiet chapter', source_page: 1, blocks: [
    { id: 'heading-one', type: 'heading', level: 1, source_page: 1, text: 'A quiet chapter' },
    { id: 'paragraph-one', type: 'paragraph', source_page: 1,
      text: 'A book opens a small window in an ordinary day. Take a comfortable seat, turn the page, and let the story find its own pace.' },
  ] }],
  exports: { epub: '/api/books/branding-preview/download/epub', kepub: '/api/books/branding-preview/download/kepub' },
  validation: { status: 'passed', engine: 'EPUBCheck', messages: [] },
};

async function readOnlyPreview(page) {
  const unexpected = [];
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.route('**/api/**', route => {
    const request = route.request();
    const pathname = new URL(request.url()).pathname;
    if (request.method() !== 'GET') {
      unexpected.push(`${request.method()} ${pathname}`);
      return route.fulfill({ status: 405, json: { detail: 'This UI fixture is read-only.' } });
    }
    if (pathname === '/api/health') return route.fulfill({ json: {
      status: 'ok', app: 'Iqra', kepubify: true, ocr: true, ocr_languages: ['eng'], epubcheck: true,
    } });
    if (pathname === '/api/library/folder') return route.fulfill({ json: {
      path: '', auto: true, format: 'both', available: false, chooser: false, revision: '',
    } });
    if (pathname === '/api/books') return route.fulfill({ json: [previewBook] });
    if (pathname === `/api/books/${previewBook.id}`) return route.fulfill({ json: previewBook });
    if (pathname === `/api/books/${previewBook.id}/export-sizes`) return route.fulfill({ json: {
      quality: 'original', current: { epub: 181000, kepub: 182000 },
      estimates: { compact: { epub: 121000, kepub: 122000 }, balanced: { epub: 161000, kepub: 162000 },
        original: { epub: 181000, kepub: 182000 } },
    } });
    if (pathname === `/api/books/${previewBook.id}/metadata-scan`) return route.fulfill({ json: {
      status: 'idle', stage: '', progress: 0, pages_scanned: 0, total_pages: 0,
    } });
    if (pathname.startsWith(`/api/books/${previewBook.id}/assets/`)) return route.fulfill({
      contentType: 'image/svg+xml',
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="300" height="440" viewBox="0 0 300 440"><rect width="300" height="440" fill="#f6f4eb"/><rect x="22" y="22" width="256" height="396" rx="4" fill="none" stroke="#294b67" stroke-width="3"/><path d="M65 120Q105 104 150 124Q195 104 235 120V300Q193 282 150 302Q107 282 65 300Z" fill="#dce6ed" stroke="#294b67" stroke-width="3"/><path d="M150 124V302" stroke="#294b67" stroke-width="3"/></svg>',
    });
    unexpected.push(`${request.method()} ${pathname}`);
    return route.fulfill({ status: 404, json: { detail: 'Unknown UI fixture route.' } });
  });
  return { unexpected, errors };
}

async function expectFits(page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
  const brand = await page.locator('.wordmark').boundingBox();
  const viewport = page.viewportSize();
  expect(brand).not.toBeNull();
  expect(brand.width).toBeGreaterThan(30);
  expect(brand.height).toBeGreaterThan(20);
  expect(brand.x).toBeGreaterThanOrEqual(0);
  expect(brand.x + brand.width).toBeLessThanOrEqual(viewport.width + 1);
}

async function expectOutlinedBrand(page) {
  const brand = page.getByRole('button', { name: /Iqra.*library|library.*Iqra/i });
  await expect(brand).toBeVisible();
  await expect(brand.locator('svg')).toHaveCount(1);
  await expect(brand.locator('svg text, svg foreignObject')).toHaveCount(0);
  expect(await brand.locator('svg path[d]').count()).toBeGreaterThan(0);
  const artwork = await brand.locator('svg').evaluate(svg => {
    const box = svg.getBBox();
    const view = svg.viewBox.baseVal;
    const text = [];
    const walker = document.createTreeWalker(svg.closest('button'), NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      if (node.parentElement.closest('svg')) continue;
      const range = document.createRange(); range.selectNodeContents(node);
      if ([...range.getClientRects()].some(rect => rect.width > 0 && rect.height > 0)) text.push(node.textContent);
    }
    return { width: box.width, height: box.height, visibleLabel: text.join(''),
      contained: box.x >= view.x - 1 && box.y >= view.y - 1
        && box.x + box.width <= view.x + view.width + 1 && box.y + box.height <= view.y + view.height + 1 };
  });
  expect(artwork.width).toBeGreaterThan(0);
  expect(artwork.height).toBeGreaterThan(0);
  expect(artwork.contained, 'Outlined letters should not be clipped by the SVG viewBox').toBe(true);
  expect(artwork.visibleLabel).not.toMatch(/[a-z]/i);
  await expect(page.locator('.breadcrumb')).not.toContainText(/iqra/i);
  const footerMark = page.locator('.library-footer .iqra-wordmark');
  await expect(footerMark).toHaveCount(1);
  await expect(footerMark.locator('text, foreignObject')).toHaveCount(0);
  expect(await footerMark.locator('path[d]').count()).toBeGreaterThan(0);
  const before = await brand.screenshot({ animations: 'disabled' });
  const fontOverride = await page.addStyleTag({ content: '.wordmark, .wordmark * { font-family: monospace !important; }' });
  expect(await brand.screenshot({ animations: 'disabled' })).toEqual(before);
  await fontOverride.evaluate(element => element.remove());
  return brand;
}

async function expectReadablePalette(page) {
  const samples = await page.evaluate(() => {
    const canvas = document.createElement('canvas'); canvas.width = canvas.height = 1;
    const context = canvas.getContext('2d');
    const rgba = value => {
      context.clearRect(0, 0, 1, 1); context.fillStyle = value; context.fillRect(0, 0, 1, 1);
      const color = [...context.getImageData(0, 0, 1, 1).data]; color[3] /= 255; return color;
    };
    const over = (top, bottom) => top.slice(0, 3).map((channel, i) => channel * top[3] + bottom[i] * (1 - top[3]));
    const background = element => {
      const chain = []; for (let current = element; current; current = current.parentElement) chain.unshift(current);
      return chain.reduce((color, current) => over(rgba(getComputedStyle(current).backgroundColor), color), [255, 255, 255]);
    };
    const luminance = color => color.map(channel => {
      const c = channel / 255; return c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4;
    }).reduce((sum, channel, i) => sum + channel * [.2126, .7152, .0722][i], 0);
    return ['.library-heading .eyebrow', '.library-heading p', '.nav-item.active', '.sample-invitation p',
      '.file-hint', '.dropzone .button.primary'].map(selector => {
      const element = document.querySelector(selector);
      const backdrop = background(element);
      const text = over(rgba(getComputedStyle(element).color), backdrop);
      const a = luminance(text), b = luminance(backdrop);
      return { selector, ratio: (Math.max(a, b) + .05) / (Math.min(a, b) + .05) };
    });
  });
  for (const sample of samples) expect(sample.ratio, `${sample.selector} text contrast`).toBeGreaterThanOrEqual(4.5);
}

async function expectGenericReaderCopy(page) {
  expect(await page.locator('body').innerText()).not.toMatch(/\bkobo\b/i);
}

test('desktop Arabic artwork stays font independent, readable, and keyboard navigable', async ({ page }, testInfo) => {
  const audit = await readOnlyPreview(page);
  await page.goto('/');
  await expect(page.getByRole('heading', { name: /Big stories/ })).toBeVisible();
  await expectOutlinedBrand(page);
  await expectFits(page);
  await expectReadablePalette(page);
  await expectGenericReaderCopy(page);
  await page.screenshot({ path: testInfo.outputPath('branding-desktop.png'), fullPage: true });

  await page.goto('/#' + previewBook.id);
  await expect(page.getByRole('tab', { name: 'Reading preview', exact: true })).toBeVisible();
  await expect(page.locator('.ereader-bezel').getByRole('img', { name: /Iqra/ })).toBeVisible();
  await expect(page.locator('.ereader-bezel svg text')).toHaveCount(0);
  await page.keyboard.press('Tab');
  const brand = page.getByRole('button', { name: /Iqra.*library|library.*Iqra/i });
  await expect(brand).toBeFocused();
  const focus = await brand.evaluate(element => {
    const style = getComputedStyle(element);
    return { visible: element.matches(':focus-visible'), width: parseFloat(style.outlineWidth), style: style.outlineStyle };
  });
  expect(focus.visible).toBe(true);
  expect(focus.width).toBeGreaterThanOrEqual(2);
  expect(focus.style).not.toBe('none');
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', { name: /Big stories/ })).toBeVisible();
  expect(new URL(page.url()).hash).toBe('');
  await page.keyboard.press('Tab');
  await expect(page.getByRole('button', { name: /Your library/ })).toBeFocused();
  expect(audit.unexpected).toEqual([]);
  expect(audit.errors).toEqual([]);
});

test('mobile branding and reader copy fit library, studio, and dialogs without writes', async ({ page }, testInfo) => {
  const audit = await readOnlyPreview(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');
  await expect(page.getByRole('heading', { name: /Big stories/ })).toBeVisible();
  await expectOutlinedBrand(page);
  await expectFits(page);
  await expectGenericReaderCopy(page);
  await expect(page.locator('.library-heading p')).toContainText(/e.reader/i);
  await page.screenshot({ path: testInfo.outputPath('branding-mobile.png'), fullPage: true });

  await page.goto('/#' + previewBook.id);
  await expect(page.getByRole('tab', { name: 'Reading preview', exact: true })).toBeVisible();
  await page.setViewportSize({ width: 320, height: 700 });
  for (const name of ['Reading preview', 'Edit chapters', 'Book details', 'Conversion']) {
    await page.getByRole('tab', { name, exact: true }).click();
    await expectFits(page);
    await expectGenericReaderCopy(page);
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole('button', { name: 'Export book', exact: true }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText('KEPUB');
  await expect(dialog).toContainText('For devices that support KEPUB');
  await expect(dialog).toContainText('Widely supported');
  await expect(dialog).toContainText('.kepub.epub');
  await expectGenericReaderCopy(page);
  await expectFits(page);
  await page.screenshot({ path: testInfo.outputPath('branding-mobile-export.png'), fullPage: true });
  await page.setViewportSize({ width: 320, height: 700 });
  await expectFits(page);
  const heading = dialog.getByRole('heading', { name: 'Ready for your e-reader' });
  await expect(heading).toBeVisible();
  const titleLines = await heading.evaluate(element => {
    const range = document.createRange();
    range.selectNodeContents(element);
    return range.getClientRects().length;
  });
  expect(titleLines, 'Keep the short export title on one line at 320px').toBe(1);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  await page.getByRole('button', { name: 'How it works', exact: true }).click();
  await expect(dialog).toBeVisible();
  await expectGenericReaderCopy(page);
  await expectFits(page);
  await page.keyboard.press('Escape');
  await page.getByRole('button', { name: /Iqra.*library|library.*Iqra/i }).click();
  await expect(page.getByRole('heading', { name: /Big stories/ })).toBeVisible();
  expect(audit.unexpected).toEqual([]);
  expect(audit.errors).toEqual([]);
});

test('welcome, cover hover, and dialog motion respect the reduced-motion preference', async ({ page }) => {
  const audit = await readOnlyPreview(page);
  await page.setViewportSize({ width: 1440, height: 1050 });
  await page.addInitScript(() => {
    window.iqraMotionEvents = [];
    const elements = new WeakMap();
    let nextId = 0;
    for (const type of ['animationstart', 'animationend']) document.addEventListener(type, event => {
      const target = event.target;
      if (!(target instanceof Element)) return;
      const kind = target.closest('.book-mascot') ? 'welcome' : target.matches('.modal') ? 'modal' : null;
      if (!kind) return;
      if (!elements.has(target)) elements.set(target, ++nextId);
      const style = getComputedStyle(target);
      const index = style.animationName.split(',').map(value => value.trim()).indexOf(event.animationName);
      const valueAt = value => { const values = value.split(',').map(part => part.trim()); return values[Math.max(0, index) % values.length]; };
      const duration = valueAt(style.animationDuration);
      window.iqraMotionEvents.push({ kind, type, element: elements.get(target), name: event.animationName,
        durationMs: parseFloat(duration) * (duration.endsWith('ms') ? 1 : 1000),
        iterations: valueAt(style.animationIterationCount) });
    }, true);
  });
  const events = (kind, type) => page.evaluate(({ kind, type }) =>
    window.iqraMotionEvents.filter(event => event.kind === kind && event.type === type), { kind, type });
  const noAnimation = async locator => {
    const enabled = await locator.evaluate(root => [root, ...root.querySelectorAll('*')].filter(element => {
      const style = getComputedStyle(element);
      return style.animationName.split(',').some(name => name.trim() !== 'none')
        && style.animationDuration.split(',').some(duration => parseFloat(duration) > 0);
    }).length);
    expect(enabled, 'Reduced motion must disable animations, including delayed ones').toBe(0);
  };
  const imageOffset = image => image.evaluate(element => {
    const transform = getComputedStyle(element).transform;
    return transform === 'none' ? 0 : new DOMMatrixReadOnly(transform).m42;
  });

  for (const reducedMotion of ['no-preference', 'reduce']) {
    await page.emulateMedia({ reducedMotion });
    await page.goto('/');
    await expect(page.getByRole('heading', { name: /Big stories/ })).toBeVisible();
    const mascot = page.locator('.book-mascot');
    await mascot.scrollIntoViewIfNeeded();
    await expect(mascot).toBeInViewport();
    let welcomeStarts = [];
    if (reducedMotion === 'no-preference') {
      await expect.poll(async () => (await events('welcome', 'animationstart')).length).toBeGreaterThan(0);
      await expect.poll(() => mascot.evaluate(element => element.getAnimations({ subtree: true })
        .filter(animation => animation.playState === 'running' || animation.pending).length)).toBe(0);
      welcomeStarts = await events('welcome', 'animationstart');
      await expect.poll(async () => {
        const endings = await events('welcome', 'animationend');
        return welcomeStarts.every(start => endings.some(end => end.element === start.element && end.name === start.name));
      }).toBe(true);
      for (const start of welcomeStarts) {
        expect(start.iterations).toBe('1');
        expect(start.durationMs).toBeGreaterThan(0);
        expect(start.durationMs).toBeLessThanOrEqual(900);
      }
    }

    const cover = page.locator('.book-open').first();
    const image = cover.locator('.book-cover > img');
    await expect.poll(() => image.evaluate(element => element.complete && element.naturalWidth > 0)).toBe(true);
    await cover.scrollIntoViewIfNeeded();
    await page.mouse.move(0, 0);
    const before = await imageOffset(image);
    await cover.hover(); // This check is desktop-only; touch devices need no hover interaction.
    if (reducedMotion === 'no-preference') await expect.poll(() => imageOffset(image)).toBeLessThan(before - .5);
    else {
      expect(await imageOffset(image)).toBe(before);
      expect(await image.evaluate(element => getComputedStyle(element).transitionDuration
        .split(',').every(duration => parseFloat(duration) === 0))).toBe(true);
    }

    await page.getByRole('button', { name: 'How it works', exact: true }).click();
    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible();
    if (reducedMotion === 'no-preference') {
      await expect.poll(async () => (await events('modal', 'animationstart')).length).toBeGreaterThan(0);
      await expect.poll(async () => (await events('modal', 'animationend')).length).toBeGreaterThan(0);
      expect((await events('welcome', 'animationstart')).length, 'The welcome should not loop or restart on hover/modal actions').toBe(welcomeStarts.length);
    } else {
      await noAnimation(mascot);
      await noAnimation(dialog);
      expect(await events('welcome', 'animationstart')).toEqual([]);
      expect(await events('modal', 'animationstart')).toEqual([]);
    }
    await page.keyboard.press('Escape');
    await expect(dialog).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'How it works', exact: true })).toBeFocused();
  }
  expect(audit.unexpected).toEqual([]);
  expect(audit.errors).toEqual([]);
});
