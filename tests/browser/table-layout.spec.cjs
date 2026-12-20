const { test, expect } = require('../../frontend/node_modules/@playwright/test');
const { execFileSync } = require('node:child_process');
const path = require('node:path');

test('a table stays with its caption between columns after a contents jump and font resize', async ({page, request}) => {
  const root = path.resolve(__dirname, '../..');
  const source = execFileSync(path.join(root, '.venv/bin/python'), ['-c',
    "import sys, runpy; sys.stdout.buffer.write(runpy.run_path('tests/test_table_layout.py')['table_pdf']())",
  ], { cwd: root });
  const upload = await request.post('/api/books', {multipart: {
    file: {name: 'island-journal.pdf', mimeType: 'application/pdf', buffer: source},
    settings: JSON.stringify({cover_page: null}),
  }});
  expect(upload.status()).toBe(202);
  const {id} = await upload.json();
  const url = '/api/books/' + id;
  try {
    await expect.poll(async () => (await (await request.get(url)).json()).status, {timeout: 60000}).toBe('ready');
    await page.goto('/#' + id);
    const jump = page.locator('.reader-toc-row').filter({hasText: 'Observations from the islands'});
    const view = page.locator('.ereader-viewport');
    for (const width of [1360, 360]) {
      await page.setViewportSize({width, height: 840});
      await jump.click();
      if (width === 360) {
        await page.locator('[aria-controls="reading-preferences"]').click();
        for (let i = 0; i < 4; i++) await page.getByRole('button', {name: 'Increase reader text size'}).click();
        await page.getByRole('button', {name: 'Close reader settings'}).click();
      }
      await expect(view.locator('figure')).toHaveCount(1);
      await expect(view.locator('figcaption')).toHaveText('Table 1. Nesting survey by month.');
      await expect(view.locator('figure img')).toHaveAttribute('alt', /Osprey \| 37 \| May/);
      await expect(view).toContainText(/North.*East.*Table 1.*South.*West/s);
      await view.locator('figure img').evaluate(img => img.decode());
      const position = page.getByTestId('reader-page-position');
      await expect(position).toHaveText(/Page 1 of /);
      // Turn real pages rather than inspecting the offscreen DOM alone.
      let visible = false;
      const count = Number((await position.innerText()).split(' of ')[1]);
      for (let n = 1; n <= count; n++) {
        await expect(position).toHaveText('Page ' + n + ' of ' + count);
        visible = await view.evaluate(el => {
          const screen = el.getBoundingClientRect();
          const image = el.querySelector('figure img').getBoundingClientRect();
          const caption = el.querySelector('figcaption').getBoundingClientRect();
          return image.width > screen.width * .55 && image.bottom <= caption.top + 1 &&
            [image, caption].every(r => r.height > 0 && r.left >= screen.left - 1 && r.right <= screen.right + 1 &&
              r.top >= screen.top - 1 && r.bottom <= screen.bottom + 1);
        });
        if (visible || n === count) break;
        await page.getByRole('button', {name: 'Next page', exact: true}).click();
      }
      expect(visible).toBe(true);
      await page.getByRole('button', {name: 'Back to contents'}).click();
      await expect(jump).toBeVisible();
    }
  } finally {
    await request.delete(url);
  }
});
