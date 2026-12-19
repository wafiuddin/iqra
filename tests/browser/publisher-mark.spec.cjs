const { test, expect } = require('../../frontend/node_modules/@playwright/test');
const { execFileSync } = require('node:child_process');
const path = require('node:path');

const markAlt = 'LANTERN PRESS publisher mark';

async function makePublisherBook(request) {
  const source = execFileSync(path.resolve(__dirname, '../../.venv/bin/python'), ['-c', [
    'import io, sys, pymupdf',
    'from PIL import Image, ImageDraw',
    'image = Image.new("RGB", (600, 180), "white")',
    'draw = ImageDraw.Draw(image)',
    'draw.rectangle((15, 25, 145, 155), fill="#176b63")',
    'draw.polygon([(35, 57), (76, 70), (76, 130), (35, 117)], fill="white")',
    'draw.polygon([(85, 70), (126, 57), (126, 117), (85, 130)], fill="#e9e4f2")',
    'draw.text((172, 62), "LANTERN PRESS", fill="#302d40", font_size=32)',
    'pixels = io.BytesIO(); image.save(pixels, "PNG")',
    'doc = pymupdf.open(); page = doc.new_page()',
    'page.insert_text((60, 100), "The Lantern Atlas", fontsize=24)',
    'page.insert_text((60, 145), "By Mira Tan", fontsize=14)',
    'page.insert_image(pymupdf.Rect(60, 210, 360, 300), stream=pixels.getvalue())',
    'page.insert_text((60, 345), "Original publication details follow the publisher artwork.", fontsize=12)',
    'doc.set_metadata({"title": "The Lantern Atlas", "author": "Mira Tan"})',
    'sys.stdout.buffer.write(doc.tobytes()); doc.close()',
  ].join('\n')]);
  const response = await request.post('/api/books', { multipart: {
    file: { name: 'publisher-mark-fixture.pdf', mimeType: 'application/pdf', buffer: source },
    settings: '{"mode":"reflow","cover_page":null}',
  } });
  expect(response.status()).toBe(202);
  const created = await response.json();
  try {
    await expect.poll(async () => (await (await request.get(`/api/books/${created.id}`)).json()).status,
      { timeout: 90000 }).toBe('ready');
    const book = await (await request.get(`/api/books/${created.id}`)).json();
    const artwork = book.chapters.flatMap(chapter => chapter.blocks).find(block => block.type === 'image');
    expect(artwork?.src).toBeTruthy();
    // The extractor owns recognition; this fixture isolates the image role through
    // real API storage, reader layout, and editing using its original local asset.
    const chapters = [{ id: 'title-page', title: 'The Lantern Atlas', source_page: 1, blocks: [
      { id: 'title', type: 'heading', level: 1, text: 'The Lantern Atlas', source_page: 1 },
      { id: 'author', type: 'paragraph', text: 'By Mira Tan', source_page: 1 },
      { id: 'publisher', type: 'image', text: '', src: artwork.src, alt: markAlt, image_role: 'publisher-mark', source_page: 1 },
      { id: 'publication', type: 'paragraph', text: 'Publication details follow the original publisher mark.', source_page: 1 },
    ] }];
    const saved = await request.put(`/api/books/${created.id}`, { data: { chapters } });
    expect(saved.ok()).toBe(true);
    return saved.json();
  } catch (error) {
    await request.delete(`/api/books/${created.id}`);
    throw error;
  }
}

async function expectCompactMark(page) {
  const image = page.locator('.ereader-content figure.publisher-mark img');
  await expect(image).toHaveCount(1);
  await expect.poll(async () => image.evaluate(element => element.complete && element.naturalWidth > 0)).toBe(true);
  await expect(page.getByTestId('reader-page-position')).toHaveText(/Page 1 of 1/);
  const geometry = await image.evaluate(element => {
    const rect = element.getBoundingClientRect();
    const figure = element.parentElement.getBoundingClientRect();
    const view = document.querySelector('.ereader-viewport').getBoundingClientRect();
    const author = document.querySelector('[data-block-id="author"]').getBoundingClientRect();
    const publication = document.querySelector('[data-block-id="publication"]').getBoundingClientRect();
    const footer = document.querySelector('.ereader-page-footer').getBoundingClientRect();
    return { width: rect.width, height: rect.height, top: rect.top, bottom: rect.bottom,
      figureHeight: figure.height, viewWidth: view.width, viewHeight: view.height, viewBottom: view.bottom,
      authorBottom: author.bottom, publicationTop: publication.top, publicationBottom: publication.bottom,
      footerTop: footer.top, sourceRatio: element.naturalWidth / element.naturalHeight,
      documentWidth: document.documentElement.scrollWidth, screenWidth: innerWidth };
  });
  expect(geometry.width).toBeLessThan(geometry.viewWidth * .7);
  expect(geometry.height).toBeGreaterThan(5);
  expect(geometry.figureHeight).toBeLessThan(geometry.viewHeight * .4);
  expect(geometry.width / geometry.height).toBeCloseTo(geometry.sourceRatio, 1);
  expect(geometry.top).toBeGreaterThanOrEqual(geometry.authorBottom);
  expect(geometry.bottom).toBeLessThanOrEqual(geometry.publicationTop);
  expect(geometry.publicationBottom).toBeLessThanOrEqual(geometry.viewBottom);
  expect(geometry.viewBottom).toBeLessThanOrEqual(geometry.footerTop + 1);
  expect(geometry.documentWidth).toBeLessThanOrEqual(geometry.screenWidth + 1);
}

test('publisher artwork stays compact and editable as an image without a duplicate heading', async ({ page, request }) => {
  const book = await makePublisherBook(request);
  const asset = `/api/books/${book.id}/assets/${encodeURIComponent(book.chapters[0].blocks[2].src)}`;
  try {
    const original = await (await request.get(asset)).body();
    await page.goto('/#' + book.id);
    await expect(page.locator('.ereader-content').getByRole('img', { name: markAlt, exact: true })).toBeVisible();
    await expect(page.locator('.ereader-content').getByRole('heading', { name: /LANTERN PRESS/i })).toHaveCount(0);
    await expectCompactMark(page);
    await page.screenshot({ path: 'test-results/publisher-mark-desktop.png', fullPage: true });

    await page.getByRole('tab', { name: 'Edit chapters', exact: true }).click();
    await expect(page.getByLabel('Block 3 type', { exact: true })).toBeDisabled();
    await expect(page.getByLabel('Block 3 type', { exact: true })).toHaveValue('image');
    await expect(page.getByLabel('Block 3 text', { exact: true })).toHaveCount(0);
    const newAlt = 'Lantern Press — original publisher artwork';
    await page.getByLabel('Image description', { exact: true }).fill(newAlt);
    await page.getByRole('button', { name: 'Save', exact: true }).click();
    await expect(page.locator('.save-status')).toHaveText('Saved locally');
    const saved = await (await request.get(`/api/books/${book.id}`)).json();
    expect(saved.chapters[0].blocks[2]).toMatchObject({ type: 'image', image_role: 'publisher-mark',
      src: book.chapters[0].blocks[2].src, alt: newAlt });
    expect(saved.chapters.flatMap(chapter => chapter.blocks).filter(block => block.type === 'heading' && /LANTERN PRESS/i.test(block.text))).toEqual([]);
    expect(await (await request.get(asset)).body()).toEqual(original);

    await page.getByRole('tab', { name: 'Reading preview', exact: true }).click();
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(page.locator('.ereader-content').getByRole('img', { name: newAlt, exact: true })).toBeVisible();
    await expectCompactMark(page);
    await page.screenshot({ path: 'test-results/publisher-mark-mobile.png', fullPage: true });
  } finally { await request.delete(`/api/books/${book.id}`); }
});
