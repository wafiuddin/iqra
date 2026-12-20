const { test, expect } = require('../../frontend/node_modules/@playwright/test');

test('legacy comparison keeps 99 page reviews and restores the prior reading anchor on undo', async ({page}) => {
  const pages = Array.from({length: 100}, (_, i) => i + 1);
  const original = {
    id: 'older', filename: 'orchard.pdf', status: 'ready', updated_at: '2026-01-04',
    settings: {start_page: 1, end_page: null, cover_page: null, mode: 'auto', ocr_language: 'auto'},
    metadata: {title: 'Orchard birds', language: 'en', author: 'Iqra Studio'},
    stats: {pages: 100, total_pages: 100, words: 500, chapters: 100}, exports: {},
    validation: {status: 'not_run', messages: []},
    chapters: pages.map(n => ({id:'c'+n, source_page:n, title:'Day '+n,
      blocks:[{id:'b'+n, source_page:n, type:'paragraph', text:'A robin crossed the path on day '+n+'.'}]})),
    warnings: [{code: 'columns', message: 'Check reading order.', severity: 'warning', pages}],
  };
  original.chapters[48].blocks = [
    {id:'b49', source_page:49, type:'paragraph', text:'Corrected description.1',
      runs:[{text:'Corrected description.', italic:true}, {text:'1', superscript:true, note_id:'note-49-1'}]},
    {id:'note-49-1', source_page:49, type:'footnote', text:'1 Three birds appeared.'},
  ];
  const replacement = [{id:'retry-new', source_page:50, type:'paragraph', text:'A robin flew across the path.'}];
  const key = 'iqra-review-older-';
  const url = '/api/books/older';
  let book = original;
  const writes = [];
  await page.route('**/api/**', route => {
    const request = route.request();
    const {pathname, search} = new URL(request.url());
    if (request.method() === 'GET') {
      if (pathname.includes('/assets/')) return route.fulfill({contentType:'image/svg+xml',
        body: '<svg xmlns="http://www.w3.org/2000/svg" width="300" height="420"/>'});
      return route.fulfill({json:pathname === '/api/books' ? [book] : pathname === url ? book : {}});
    }
    writes.push(pathname + search);
    if (pathname === url + '/page-retry') return route.fulfill({json:{
      token:'preview', pages:[50], reconstructed:true, uncertain_pages:[49], replacement, warnings:[], images:{},
    }});
    if (pathname === url + '/page-retry/preview' && search === '?confirm_boundaries=true') {
      book = structuredClone(original);
      book.chapters[49].blocks = replacement;
      book.extraction_revision = 'new';
      book.previous_edition = {extraction_revision:'legacy', title:'Orchard birds', pages:100, chapters:100};
    } else if (pathname === url + '/undo-rebuild') book = original;
    else return route.abort();
    return route.fulfill({json:book});
  });
  const button = name => page.getByRole('button', {name, exact:true});
  const stored = name => page.evaluate(k => JSON.parse(localStorage.getItem(k)), name);
  const anchor = {chapterId:'c50', blockId:'b50', offset:0};
  await page.goto('/');
  await page.evaluate(({key, pages, anchor}) => {
    localStorage.setItem(key + 'legacy', JSON.stringify(pages));
    localStorage.setItem('iqra-reading-older', JSON.stringify(anchor));
  }, {key, pages, anchor});
  await page.goto('/#older');
  await button('Compare PDF').click();
  const source = page.getByLabel('Source page', {exact:true});
  await expect(source).toHaveValue('50');
  await button('Retry page').click();
  await button('Preview change').click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText('Corrected description.');
  await expect(dialog).toContainText('Page 49 stays unchanged');
  await expect(button('Replace page')).toBeDisabled();
  await dialog.getByRole('checkbox').check();
  await button('Replace page').click();
  await expect(dialog).toHaveCount(0);
  await expect(source).toHaveValue('50');
  expect(await stored(key+'new')).toEqual(pages.filter(n => n !== 50));
  expect(await stored(key+'legacy')).toEqual(pages);
  await page.reload();
  await button('Resume review').click();
  await expect(source).toHaveValue('50');
  await expect(page.locator('.review-content')).toContainText('99 of 100 pages reviewed');
  await source.fill('49');
  await page.locator('.reader-noteref').click();
  await button('Back to text').click();
  page.once('dialog', d => d.accept());
  await button('Undo rebuild').click();
  await expect(button('Undo rebuild')).toHaveCount(0);
  await expect.poll(() => stored('iqra-reading-older')).toEqual(anchor);
  await expect(source).toHaveValue('50');
  await page.locator('.review-toggle').click();
  await expect(page.locator('.review-content')).toContainText('100 of 100 pages reviewed');
  expect(writes).toEqual([url+'/page-retry',url+'/page-retry/preview?confirm_boundaries=true',url+'/undo-rebuild']);
});
