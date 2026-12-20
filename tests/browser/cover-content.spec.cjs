const { test, expect } = require('../../frontend/node_modules/@playwright/test');
const { execFileSync } = require('node:child_process');
const path = require('node:path');

test('a map used as cover remains reachable from the reader and both downloaded files', async ({ page, request }) => {
  const root = path.resolve(__dirname, '../..');
  const pdf = execFileSync(path.join(root, '.venv/bin/python'), ['-B', '-c', [
    'import sys',
    'sys.path.insert(0, "tests")',
    'from test_cover_content import map_pdf',
    'sys.stdout.buffer.write(map_pdf())',
  ].join('\n')], { cwd: root });
  const uploaded = await request.post('/api/books', { multipart: {
    file: { name: 'map.pdf', mimeType: 'application/pdf', buffer: pdf },
    settings: JSON.stringify({ cover_page: 2 }),
  } });
  expect(uploaded.status()).toBe(202);
  const { id } = await uploaded.json();
  const endpoint = '/api/books/' + id;
  const read = async () => (await request.get(endpoint)).json();
  try {
    await expect.poll(async () => (await read()).status, { timeout: 60000 }).toBe('ready');
    const saved = await read();
    await page.route('**/api/books', async route => {
      const books = await (await route.fetch()).json();
      await route.fulfill({ json: books.filter(book => book.id === id) });
    });
    await page.goto('/#' + id);
    const printed = page.getByRole('link', { name: /Harbour map/ });
    await printed.click();
    await expect(page.locator('figure img[src$="/page-2.jpg"]')).toBeVisible();
    await page.getByRole('button', { name: 'Back to contents' }).click();
    await expect(printed).toBeVisible();

    await page.getByRole('button', { name: 'File preview' }).click();
    const dialog = page.getByRole('dialog');
    const links = dialog.getByRole('button', { name: /^Link to screen / });
    for (const format of ['EPUB', 'KEPUB']) {
      if (format === 'KEPUB') await dialog.getByLabel('Preview format').selectOption('kepub');
      const frame = dialog.getByRole('img', { name: new RegExp('^' + format + ' screen ') });
      await expect(frame).toBeVisible();
      const start = await frame.getAttribute('alt');
      // One tab stop per printed row, regardless of how many boxes MuPDF returned.
      await expect(links).toHaveCount(3);
      const labels = await links.evaluateAll(rows => rows.map(row => row.getAttribute('aria-label')));
      const targets = labels.map(label => Number(label.split(' ').pop()));
      expect(targets[0]).toBeGreaterThan(Number(start.split(' ').pop()));
      expect(targets[1]).toBeGreaterThan(targets[0]);
      expect(targets[2]).toBeGreaterThan(targets[1]);
      const target = targets[0];
      const mapLink = links.first();
      await dialog.getByLabel('Larger type').focus();
      await page.keyboard.press('Tab');
      await expect(mapLink).toBeFocused();
      await page.keyboard.press('Enter');
      await expect(frame).toHaveAttribute('alt', format + ' screen ' + target);
      // The harbour's dark sea is absent from the neighbouring pages of prose.
      const sea = await frame.evaluate(async image => {
        await image.decode();
        const canvas = document.createElement('canvas');
        const context = canvas.getContext('2d');
        context.drawImage(image, 0, 0, canvas.width, canvas.height);
        const pixels = context.getImageData(0, 0, canvas.width, canvas.height).data;
        let dark = 0;
        for (let i = 0; i < pixels.length; i += 4) if (pixels[i] < 120) dark++;
        return dark / (canvas.width * canvas.height);
      });
      expect(sea).toBeGreaterThan(0.1);
      await dialog.getByRole('button', { name: 'Return', exact: true }).click();
      await expect(frame).toHaveAttribute('alt', start);
      await expect(mapLink).toHaveAccessibleName(labels[0]);
    }
    await page.keyboard.press('Escape');
    await expect(printed).toBeVisible();
    expect(await read()).toEqual(saved);
  } finally {
    expect((await request.delete(endpoint)).status()).toBe(204);
  }
});
