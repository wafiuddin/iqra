const { test, expect } = require('../../frontend/node_modules/@playwright/test');

const lead = 'The ferry carries a basket of flowers past the old jetty. '.repeat(105);
const phrase = 'Copper Lantern';
const arabic = 'عَلَى الشَّـاطِئِ';
const body = lead + phrase + ' ' + lead;

async function fixture(page, request) {
  const project = await (await request.post('/api/demo?sample=moon')).json();
  const endpoint = '/api/books/' + project.id;
  const read = async () => (await request.get(endpoint)).json();
  await expect.poll(async () => (await read()).status, {timeout:60000}).toBe('ready');
  const source = await read();
  const picture = source.chapters.flatMap(c => c.blocks).find(b => b.type === 'image' && b.source_page > 1);
  const chapters = [
    {id:'first', title:'First', source_page:2, blocks:[
      {id:'intro', type:'paragraph', source_page:2, text:'This is the first chapter.'},
    ]},
    {id:'second', title:'Night crossing', source_page:2, blocks:[
      {id:'long', type:'paragraph', source_page:2, text:body, runs:[
        {text:lead}, {text:'Copper ', italic:true}, {text:'Lantern', bold:true}, {text:' '+lead},
      ]},
      {id:'rtl', type:'paragraph', source_page:3, text:'🌊 ' + arabic + ' · ڤاڬي'},
      {id:'note', type:'footnote', source_page:3, text:'4 A signal at twilight.'},
      {...picture, id:'art', text:'Drawing of oars.'},
    ]},
  ];
  const response = await request.put(endpoint,{data:{chapters}});
  expect(response.ok()).toBe(true);
  const saved = await response.json();
  await page.goto('/#' + project.id);
  return {endpoint, saved, read};
}

async function find(page, query) {
  await page.getByRole('button',{name:'Find in book'}).click();
  const dialog = page.getByRole('dialog',{name:'Find in book'});
  const input = dialog.getByRole('searchbox');
  await expect(input).toBeFocused();
  await input.fill(query);
  return dialog;
}

async function visibleRange(page) {
  return page.evaluate(() => {
    const highlight = CSS.highlights.get('iqra-passage');
    if (!highlight) return '';
    const range = Array.from(highlight)[0];
    const rect = range.getClientRects()[0];
    const view = document.querySelector('.ereader-viewport').getBoundingClientRect();
    return rect.left >= view.left - 1 && rect.left < view.right && rect.top >= view.top - 1
      && rect.bottom <= view.bottom + 1 ? range.toString() : '';
  });
}

test('find a styled phrase on a shared PDF page, resize, resume and follow a note', async ({page,request}) => {
  const {endpoint, saved, read} = await fixture(page,request);
  try {
    const calls = [];
    page.on('request', req => { if (req.method() !== 'GET') calls.push(req.method()); });
    const dialog = await find(page,'copper lantern');
    await expect(dialog.locator('mark')).toHaveText(phrase);
    await dialog.getByRole('searchbox').press('Enter');
    await expect.poll(() => visibleRange(page)).toBe(phrase);
    const anchor = () => page.evaluate(id => JSON.parse(localStorage.getItem('iqra-reading-'+id)), saved.id);
    await expect.poll(anchor).toEqual({chapterId:'second',blockId:'long',offset:lead.length});
    await page.setViewportSize({width:390,height:844});
    await page.locator('[aria-controls="reading-preferences"]').click();
    await page.getByRole('button',{name:'Increase reader text size'}).click();
    await page.getByRole('button',{name:'Close reader settings'}).click();
    await expect.poll(() => visibleRange(page)).toBe(phrase);
    await page.reload();
    await expect(page.locator('[data-block-id="long"]')).toBeAttached();
    await expect.poll(anchor).toEqual({chapterId:'second',blockId:'long',offset:lead.length});
    // The site opens at the top of the studio after reload. Check the start
    // of the exact phrase in its original column inside the reader.
    await page.locator('.ereader-viewport').scrollIntoViewIfNeeded();
    const start = page.locator('[data-block-id="long"] span').filter({hasText:'Copper'});
    await expect(start).toBeInViewport();
    const notes = await find(page,'twilight');
    await notes.locator('mark').click();
    await expect.poll(() => visibleRange(page)).toBe('twilight');
    expect(calls).toEqual([]);
    expect(await read()).toEqual(saved);
  } finally {
    await request.delete(endpoint);
  }
});

test('find preserves Jawi letters, selects exact marked Arabic, includes drafts and pages long lists', async ({page,request}) => {
  await page.setViewportSize({width:360,height:780});
  const {endpoint, saved, read} = await fixture(page,request);
  try {
    const dialog = await find(page,'ferry');
    await expect(dialog.locator('mark')).toHaveCount(40);
    await dialog.getByRole('button',{name:'Show more'}).click();
    await expect(dialog.getByRole('status')).toHaveText('41–80 of 210 matches');
    await expect(dialog.getByRole('listitem').first().getByRole('button')).toBeFocused();
    await dialog.getByRole('searchbox').fill('فاڬي');
    await expect(dialog.getByRole('status')).toHaveText('No matches.');
    await dialog.getByRole('searchbox').fill('ڤاڬي');
    await expect(dialog.locator('mark')).toHaveText('ڤاڬي');
    expect(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
    await page.keyboard.press('Escape');
    await page.getByRole('tab',{name:'Edit chapters'}).click();
    const editor = await find(page,'على الشاطئ');
    await expect(editor.locator('mark')).toHaveText(arabic);
    await editor.locator('mark').click();
    const field = page.locator('[data-edit-id="rtl"]');
    await expect(field).toBeFocused();
    expect(await field.evaluate(el=>el.value.slice(el.selectionStart, el.selectionEnd))).toBe(arabic);
    await field.fill('Unsaved driftwood.');
    const other = await find(page,'oars');
    await other.locator('mark').click();
    await expect(page.locator('[data-edit-id="art"]')).toBeFocused();
    const draft = await find(page,'driftwood');
    await expect(draft.locator('mark')).toHaveText('driftwood');
    await page.keyboard.press('Escape');
    expect(await read()).toEqual(saved);
    expect(await page.evaluate(() => JSON.stringify(localStorage))).not.toContain('driftwood');
  } finally {
    await request.delete(endpoint);
  }
});

test('distinguish hamza and vowel marks while preserving the original editor selection',async({page,request},info)=>{
  const {endpoint,saved,read}=await fixture(page,request);
  try {
    await page.setViewportSize({width:320,height:760});
    await page.getByRole('tab',{name:'Edit chapters'}).click();
    const original=await find(page,'ڤاڬي');
    await original.locator('mark').click();
    const field=page.locator('[data-edit-id="rtl"]');
    const forms=['أمل','ا\u0654مل','امل','أَمَل','أملُ','أمـل','ٱمل'];
    await field.fill('🌙 '+forms.join(' · ')+' · ڤاڬي');
    const dialog=await find(page,'امل');
    await expect(dialog.locator('mark')).toHaveText(forms);
    await dialog.getByLabel('Match Arabic marks').check({timeout:3000});
    await expect(dialog.locator('mark')).toHaveText(['امل']);
    await dialog.getByRole('searchbox').fill('أمل');
    await expect(dialog.locator('mark')).toHaveText(['أمل','ا\u0654مل','أمـل']);
    await dialog.getByLabel('Whole words').check();
    await expect(dialog.locator('mark')).toHaveText(['أمل','ا\u0654مل','أمـل']);
    await dialog.getByRole('searchbox').fill('أملُ');
    await expect(dialog.locator('mark')).toHaveText(['أملُ']);
    expect(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true);
    await dialog.screenshot({path:info.outputPath('marks.png')});
    await dialog.locator('mark').click();
    await expect(field).toBeFocused();
    expect(await field.evaluate(el=>el.value.slice(el.selectionStart,el.selectionEnd))).toBe('أملُ');
    const again=await find(page,'امل');
    await expect(again.getByLabel('Match Arabic marks')).not.toBeChecked();
    await expect(again.locator('mark')).toHaveText(forms);
    expect(await read()).toEqual(saved);
  } finally { await request.delete(endpoint); }
});
