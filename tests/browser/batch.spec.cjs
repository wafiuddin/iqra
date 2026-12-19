const { test: base, expect } = require('../../frontend/node_modules/@playwright/test');
const { execFileSync } = require('node:child_process');
const path = require('node:path');

function story(title, pages = 2) {
  return execFileSync(path.resolve(__dirname, '../../.venv/bin/python'), ['-c', `
import pymupdf, sys
title, pages = sys.argv[1:]
with pymupdf.open() as doc:
    doc.set_metadata({"title": title, "author": "Iqra Studio"})
    doc.new_page().insert_text((64, 140), title, fontsize=22)
    for n in range(1, int(pages)):
        page = doc.new_page()
        page.insert_text((64, 230), f"The keeper lit a blue lantern on the evening of day {n}.")
        page.insert_text((64, 260), "Three little boats came safely into the harbour.")
    sys.stdout.buffer.write(doc.tobytes(deflate=True))
`, title, String(pages)]);
}

const file = (name, buffer) => ({ name, buffer, mimeType: 'application/pdf' });

const test = base.extend({
  imports: async ({ page, request }, use) => {
    const created = [];
    const idFor = name => created.find(book => book.filename === name)?.id;
    // Record server-issued IDs before the UI can cancel a row. Keep other
    // projects off this shelf, including when multiple suites share a server.
    await page.route('**/api/books*', async route => {
      const req = route.request();
      if (new URL(req.url()).pathname !== '/api/books') return route.continue();
      const response = await route.fetch();
      if (req.method() === 'POST' && response.status() === 202) {
        created.push(await response.json());
      }
      if (req.method() === 'GET') {
        const shelf = (await response.json()).filter(book => idFor(book.filename) === book.id);
        return route.fulfill({ response, json: shelf });
      }
      await route.fulfill({ response });
    });
    const queue = page.getByRole('region', { name: 'Import queue', exact: true });
    const row = name => queue.locator(`[data-filename="${name}"]`);
    const action = (name, verb) => row(name).getByRole('button', { name: verb + ' ' + name, exact: true });
    const endpoint = name => '/api/books/' + idFor(name);
    const read = async name => (await request.get(endpoint(name))).json();
    const ready = name => expect(row(name)).toContainText('Ready', { timeout: 75000 });
    const input = page.locator('input[type="file"][accept*="pdf"]');
    try {
      await use({ queue, row, action, input, created, idFor, endpoint, read, ready });
    } finally {
      if (!page.isClosed()) {
        await page.goto('about:blank');
        await page.unrouteAll({ behavior: 'wait' });
      }
      for (const { id } of created) {
        const url = '/api/books/' + id;
        let removed = await request.delete(url);
        if (removed.status() === 409) {
          await request.post(url + '/cancel');
          removed = await request.delete(url);
        }
        expect.soft(removed.status()).toBe(204);
      }
    }
  },
});

test('a mixed import queue survives reload and retries one cancelled PDF at mobile width', async ({ page, request, imports }) => {
  test.setTimeout(180000);
  const first = 'The harbour.pdf';
  const retry = 'Blue lanterns and the very long voyage home from the lighthouse.pdf';
  const bad = 'Not a PDF.pdf';
  const damaged = 'Missing pages.pdf';
  const last = 'Little boats.pdf';
  const source = story('The Blue Lantern');
  const { queue, row, action, input, created, idFor, endpoint, read, ready } = imports;
  const fits = async () => {
    await expect.poll(() => queue.evaluate(region => {
      const width = window.innerWidth;
      const items = region.querySelectorAll('[data-filename], button');
      return document.documentElement.scrollWidth <= width + 1 && [...items].every(item => {
        const bounds = item.getBoundingClientRect();
        return bounds.left >= -1 && bounds.right <= width + 1;
      });
    })).toBe(true);
  };
  await page.setViewportSize({ width: 360, height: 760 });
  await page.goto('/');
  await expect(input).toHaveJSProperty('multiple', true);
  await input.setInputFiles([
    file(first, story('The Harbour', 8)), file(retry, source), file(bad, Buffer.from('Invalid header')),
    file(damaged, Buffer.from('%PDF-1.5\nMissing page tree')), file(last, story('Little Boats')),
  ]);
  await expect(queue).toBeVisible();
  await expect.poll(() => idFor(retry)).toBeTruthy();
  await action(retry, 'Cancel').click();
  await expect(row(retry)).toContainText('Cancelled');
  expect((await read(retry)).batch_status).toBe('cancelled');
  await expect(row(bad)).toContainText('Rejected');
  await expect(row(damaged)).toContainText('Failed', { timeout: 60000 });
  await ready(first);
  await ready(last);
  expect(created).toHaveLength(4);
  expect(idFor(bad)).toBeUndefined();
  const earlier = (await read(first)).exports.epub;
  const earlierBytes = await (await request.get(earlier)).body();
  await fits();

  await page.reload();
  await expect(row(retry)).toContainText('Cancelled');
  await expect(row(damaged)).toContainText('Failed');
  await ready(last);
  await action(retry, 'Retry').click();
  await ready(retry);
  await fits();
  const completed = await read(retry);
  expect(created).toHaveLength(4);
  expect(completed.batch_status).toBe('complete');
  expect(completed.validation.status).toBe('passed');
  expect(completed.chapters.flatMap(c => c.blocks).some(b => b.text?.includes('a blue lantern'))).toBe(true);
  expect((await (await request.get(endpoint(retry) + '/source')).body()).equals(source)).toBe(true);
  expect((await (await request.get(earlier)).body()).equals(earlierBytes)).toBe(true);
  await action(retry, 'Open').click();
  await expect(page).toHaveURL(new RegExp('#' + completed.id + '$'));
  await expect(page.getByRole('tab', { name: 'Edit chapters' })).toBeVisible();
});

test('pausing lets an accepted book finish and dismissing the queue keeps both books', async ({ page, imports }) => {
  test.setTimeout(170000);
  const { queue, row, input, created, ready, read } = imports;
  const first = 'Sunrise.pdf';
  const second = 'Sunset.pdf';
  const button = name => queue.getByRole('button', { name, exact: true });
  // Hold the first transfer until Pause is clicked. Both requests still
  // reach the real upload endpoint and run through the conversion worker.
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  await page.route('**/api/books?batch_id=*', async route => {
    await gate;
    await route.fallback();
  }, { times: 1 });
  await page.goto('/');
  try {
    await input.setInputFiles([file(first, story('Sunrise')), file(second, story('Sunset'))]);
    await expect(row(first)).toContainText('Uploading');
    await button('Pause uploads').click();
    await expect(button('Resume uploads')).toBeVisible();
  } finally {
    release();
  }
  await ready(first);
  await expect(row(second)).toContainText('Waiting');
  expect(created.map(book => book.filename)).toEqual([first]);
  await expect(button('Dismiss queue')).toHaveCount(0);
  await button('Resume uploads').click();
  await ready(second);
  expect(created.map(book => book.filename)).toEqual([first, second]);
  expect(created[0].batch_id).toBe(created[1].batch_id);
  await button('Dismiss queue').click();
  await expect(queue).toHaveCount(0);
  await page.reload();
  const shelf = page.getByRole('region', { name: 'Your bookshelf' });
  for (const name of [first, second]) {
    const saved = await read(name);
    expect(saved.batch_status).toBe('complete');
    await expect(shelf.getByRole('button', { name: 'Open ' + saved.metadata.title, exact: true })).toBeVisible();
  }
  await expect(queue).toHaveCount(0);
});
