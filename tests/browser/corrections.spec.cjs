const { test, expect } = require('../../frontend/node_modules/@playwright/test');
const { execFileSync } = require('node:child_process');
const { resolve } = require('node:path');
const { findCorrections, replaceSelected, snippetContext } = require('../../frontend/src/corrections.ts');
const python = resolve(__dirname, '../../.venv/bin/python');
const story = (...blocks) => [{ title: 'Sea', blocks: blocks.map((b,i)=>({ type:'paragraph', id:'b'+i, ...b })) }];
const matches = (book, text, offset = 0) => findCorrections(book, text, offset, new AbortController().signal);

test('exact review keeps marks, letters, joins, case and ligatures distinct', async () => {
  const cases = [
    ['la', 'la La Ia la-la lala la\u00adla la’la la\u0301 la\u200dla', 1],
    ['شاطئ', 'شاطئ الشاطئ شاطئٌ شَاطِئ شاطئ\u200cها', 1],
    ['ڤاڬي', '🌙 ڤاڬي فاڬي ڤاڬي.', 2],
    ['final', 'final ﬁnal FINAL final.', 2],
    ['air laut', 'air  laut air laut air lautan', 1],
    ['a a', 'xa a a', 1],
  ];
  for (const [word,text,count] of cases) {
    const chapters=story({text});
    const {hits,total}=await matches(chapters,word);
    expect(total).toBe(count);
    expect(hits.map(hit=>text.slice(hit.start,hit.end))).toEqual(Array(count).fill(word));
  }
});
test('a rejected style crossing leaves a later complete phrase available',async()=>{
  const chapters=story({text:'a a a',runs:[{text:'a ',bold:true},{text:'a a',italic:true}]});
  const {hits}=await matches(chapters,'a a');
  expect(hits.map(h=>[h.start,h.end,h.run])).toEqual([[2,5,1]]);
  const [changed]=replaceSelected(chapters,hits,'a a','aa');
  expect(changed.blocks[0].runs).toEqual([{text:'a ',bold:true},{text:'aa',italic:true}]);
});
test('dense styling scans each run a bounded number of times',async()=>{
  let reads=0;
  const runs=Array.from({length:10000},()=>({get text(){reads++;return 'one ';}}));
  const batch=await matches(story({text:'one '.repeat(runs.length),runs}),'one',9960);
  expect(batch.total).toBe(10000);
  expect(batch.hits.map(h=>h.run)).toEqual(Array.from({length:40},(_,i)=>i+9960));
  expect(reads).toBeLessThan(runs.length*10);
});
test('find and correction snippets keep emoji and attached marks at both edges',()=>{
  for(const glyph of ['🌙','👩🏽‍🚀','شَ','🇲🇾']) {
    const left=glyph+'x'.repeat(41), right='y'.repeat(43)+glyph;
    const text='..'+left+'word'+right+'..';
    const start=2+left.length;
    expect(snippetContext(text,start,start+4,42,44)).toEqual({before:'…'+left,after:right+'…'});
    expect(snippetContext(text,0,text.length,42,44)).toEqual({before:'',after:''});
  }
});
test('a batch preserves runs and refuses stale, structural and oversized corrections',async()=>{
  const chapters=story({text:'one one 1',runs:[{text:'one one',italic:true},{text:' '},{text:'1',note_id:'note-1-1',superscript:true}]},
    {type:'heading',text:'one'}, {type:'toc-entry',text:'one'}, {type:'footnote',text:'one'},
    {text:'one',runs:[{text:'o',italic:true},{text:'ne'}]}, {text:'one',runs:[{text:'old'}]},
    {text:'one',runs:[{text:'one',superscript:true}]});
  const {hits}=await matches(chapters,'one');
  expect(hits).toHaveLength(2);
  expect((await matches(chapters,'1')).total).toBe(0);
  const next=replaceSelected(chapters,hits,'one','seven');
  expect(next[0].blocks[0].runs).toEqual([{text:'seven seven',italic:true},{text:' '},{text:'1',note_id:'note-1-1',superscript:true}]);
  expect(next[0].blocks.slice(1)).toEqual(chapters[0].blocks.slice(1));
  expect(replaceSelected(structuredClone(chapters),hits,'one','two')).toBeUndefined();
  expect(replaceSelected(chapters,hits,'one','\0')).toBeUndefined();
  const full=story({text:'one '.repeat(50000)});
  const later=await matches(full,'one',40);
  expect(later.hits[0].start).toBe(160);
  expect(later.hits).toHaveLength(40);
  expect(replaceSelected(full,later.hits,'one','seven')).toBeUndefined();
});
test('select corrections on a phone, undo without losing an earlier edit and save both ebooks', async ({page,request})=>{
  test.setTimeout(120000);
  const source=execFileSync(python,['-c',[
    'import sys,pymupdf as fitz','d=fitz.open()','p=d.new_page()',
    'p.insert_htmlbox((50,95,520,530),"<p>The <i>ligbt</i> and the ligbt reflected on the harbour.</p><p>The ligbt in the cabin stayed warm and still.</p>",css="p {font-size:14pt; margin-bottom:22pt;}")',
    'd.set_metadata({"title":"Harbour Days","author":"Iqra Studio"})','sys.stdout.buffer.write(d.tobytes())'
  ].join('\n')]);
  const upload=await request.post('/api/books',{multipart:{
    file:{name:'lights.pdf',mimeType:'application/pdf',buffer:source},settings:JSON.stringify({cover_page:null,ocr:'off'})}});
  expect(upload.status()).toBe(202);
  const endpoint='/api/books/'+(await upload.json()).id;
  const read=async()=>(await request.get(endpoint)).json();
  const ready=()=>expect.poll(async()=>(await read()).status,{timeout:60000}).toBe('ready');
  const button=name=>page.getByRole('button',{name,exact:true});
  try {
    await ready();
    const initial=await read();
    await page.setViewportSize({width:320,height:740});
    await page.goto('/#'+initial.id);
    await page.getByRole('tab',{name:'Edit chapters'}).click();
    await page.getByLabel('Chapter title',{exact:true}).fill('The harbour');
    await button('Find in book').click();
    await page.getByRole('searchbox').fill('ligbt');
    await button('Review corrections').click();
    const dialog=page.getByRole('dialog');
    await dialog.getByPlaceholder('Correct spelling').fill('light');
    await button('Select shown').click();
    await dialog.getByRole('checkbox').nth(1).uncheck();
    await expect(dialog.locator('mark')).toHaveText(['light','ligbt','light']);
    await dialog.getByPlaceholder('Correct spelling').fill('lights');
    await expect(dialog.getByRole('checkbox',{checked:true})).toHaveCount(0);
    await expect(dialog.getByRole('button',{name:/Apply .*to draft/})).toBeDisabled();
    await expect(dialog.locator('mark')).toHaveText(['ligbt','ligbt','ligbt']);
    await dialog.getByPlaceholder('Correct spelling').fill('light');
    await button('Select shown').click();
    await dialog.getByRole('checkbox').nth(1).uncheck();
    expect(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true);
    await button('Apply 2 to draft').click();
    await button('Undo corrections').click();
    await expect(page.getByLabel('Chapter title',{exact:true})).toHaveValue('The harbour');
    await expect(page.locator('[data-edit-id]').first()).toHaveValue(/ligbt and the ligbt/);
    await button('Select shown').click();
    await button('Apply 3 to draft').click();
    await button('Done').click();
    expect((await read()).chapters).toEqual(initial.chapters);
    await button('Save').click();
    await expect(page.getByText('Saved locally',{exact:true})).toBeVisible();
    await page.getByRole('tab',{name:'Reading preview'}).click();
    await expect(page.locator('.ereader-content')).toContainText('light and the light');
    expect((await request.post(endpoint+'/export',{data:{format:'both'}})).status()).toBe(202);
    await ready();
    const saved=await read();
    expect(saved.validation.status).toBe('passed');
    for (const format of ['epub','kepub']) {
      const bytes=await (await request.get(saved.exports[format])).body();
      execFileSync(python,['-c',[
        'import io,sys,zipfile,xml.etree.ElementTree as ET',
        'with zipfile.ZipFile(io.BytesIO(sys.stdin.buffer.read())) as z:',
        '    root=ET.fromstring(z.read("EPUB/chapter-1.xhtml"))',
        '    text="".join(root.itertext())',
        '    assert "ligbt" not in text and text.count("light")==3, text',
        '    assert "".join(root.find(".//{*}em").itertext())=="light"'
      ].join('\n')],{input:bytes});
    }
    expect((await (await request.get(endpoint+'/source')).body()).equals(source)).toBe(true);
  } finally { await request.delete(endpoint); }
});
