const {test,expect} = require('../../frontend/node_modules/@playwright/test');
const {execFileSync} = require('node:child_process');
const path = require('node:path');

async function compare(page,request,info,fixture,review) {
  const cwd=path.resolve(__dirname,'../..');
  const {data,expected}=JSON.parse(execFileSync(path.join(cwd,'.venv/bin/python'), ['-c',`
import sys,json,base64
sys.path.insert(0,'tests')
${fixture}
print(json.dumps(dict(data=base64.b64encode(pdf).decode(),expected=expected)))
`], {cwd,maxBuffer:8*1024*1024}));
  const buffer=Buffer.from(data,'base64');
  const response=await request.post('/api/books',{multipart:{file:{name:'harbour.pdf',mimeType:'application/pdf',buffer},
    settings:JSON.stringify({cover_page:null,ocr:'off'})}});
  expect(response.status()).toBe(202);
  const endpoint='/api/books/'+(await response.json()).id;
  const read=async()=>(await request.get(endpoint)).json();
  try{
    await expect.poll(async()=>(await read()).status,{timeout:60000}).toBe('ready');
    const book=await read();
    const blocks=book.chapters.flatMap(c=>c.blocks);
    expect(book.validation.status).toBe('passed');
    for(const fmt of ['epub','kepub']) expect(book.validation.content[fmt]).toEqual({blocks:blocks.length,images:0});
    await page.goto('/#'+book.id);
    await page.getByRole('button',{name:'Compare PDF'}).click();
    await page.locator('.source-image img').evaluate(img=>img.decode());
    await review(blocks,expected,page.locator('.ereader-content'));
    await page.locator('.reader-stage').screenshot({path:info.outputPath('proof.png')});
    expect(await read()).toEqual(book);
    expect(await (await request.get(endpoint+'/source')).body()).toEqual(buffer);
  }finally{ await request.delete(endpoint); }
}

test('preserve the styled occurrence, sentence breaks and superscript',async({page,request},info)=>{
  await compare(page,request,info,`
from test_inline_styles import log_pdf
pdf,expected=log_pdf(),"Call west or west before sunset. Wait! Then listen.1"
`,async(blocks,expected,view)=>{
    expect(blocks[1].text).toBe(expected);
    const row=view.locator('p').filter({hasText:expected});
    await expect(row).toHaveText(expected);
    await expect(row.getByText('west',{exact:true})).toHaveCSS('font-weight','700');
    await expect(row.getByText('or west before',{exact:true})).toHaveCSS('font-weight','400');
    await expect(row.getByText('sunset. Wait! Then listen.',{exact:true})).toHaveCSS('font-style','italic');
    await expect(row.getByText('1',{exact:true})).toHaveCSS('vertical-align','super');
  });
});

test('a printed compound keeps every hyphen across a page turn',async({page,request},info)=>{
  await compare(page,request,info,`
from test_long_compounds import compound_pdf,EXPECTED
pdf,expected=compound_pdf(),EXPECTED
`,async(blocks,expected,view)=>{
    expect(blocks.map(b=>b.text)).toEqual([expected]);
    expect(blocks[0].source_end_page).toBe(2);
    await expect(view.locator('p')).toHaveText(expected);
    await expect(view.locator('span').filter({hasText:'the-art engine.'})).toHaveCSS('font-style','italic');
    await page.getByLabel('Source page',{exact:true}).fill('2');
    await expect(view.locator('p')).toBeInViewport();
    await page.getByRole('button',{name:'Find in book'}).click();
    await page.getByRole('searchbox').fill('state-of-the-art');
    await expect(page.getByRole('dialog').locator('mark')).toHaveCount(2);
    await page.keyboard.press('Escape');
  });
});

test('a plain second note has its own text and return beside the PDF',async({page,request},info)=>{
  await compare(page,request,info,`
from test_plain_notes import notes_pdf, FIRST, SECOND
pdf,expected=notes_pdf(mixed=True),["1 " + FIRST,"2. " + SECOND]
`,async(blocks,expected,view)=>{
    expect(blocks.filter(b=>b.type==='footnote').map(b=>b.text)).toEqual(expected);
    await expect(view.locator('aside')).toHaveText(expected);
    const position=page.getByTestId('reader-page-position');
    await expect(position).toHaveText(/^Page 1 of \d+$/);
    const start=await position.innerText();
    const reference=view.getByLabel('Read note 2',{exact:true});
    await expect(reference).toHaveAttribute('href','#note-1-2');
    await reference.click();
    const note=view.locator('aside[aria-current="true"]');
    await expect(note).toHaveText(expected[1]);
    await expect(note).toBeInViewport();
    await expect(note.getByText('ground after the storm.',{exact:false})).toHaveCSS('font-style','italic');
    await page.getByRole('button',{name:'Back to text',exact:true}).click();
    await expect(position).toHaveText(start);
    await expect(reference).toBeInViewport();
  });
});

test('alternating print footers no longer interrupt the story at page turns',async({page,request},info)=>{
  await compare(page,request,info,`
from test_numbered_margins import margin_pdf, expected
pdf,expected=margin_pdf(),expected()
`,async(blocks,expected,view)=>{
    expect(blocks.map(b=>b.text)).toEqual(expected);
    expect(blocks[2]).toMatchObject({source_page:1,source_end_page:2});
    expect(blocks[3].source_page).toBe(2);
    await expect(view.locator('p')).toHaveText(expected);
    await page.getByLabel('Source page',{exact:true}).fill('2');
    await expect(view.locator('p').nth(3)).toBeInViewport();
    await page.getByRole('button',{name:'Find in book'}).click();
    const input=page.getByRole('searchbox');
    await input.fill('THE MIDNIGHT FERRIES');
    await expect(page.getByRole('dialog').getByRole('status')).toHaveText('No matches.');
    await input.fill('through the narrow channel');
    await expect(page.getByRole('dialog').locator('mark')).toHaveCount(5);
    await input.press('Enter');
    await expect(view.locator('p').nth(2)).toBeInViewport();
    await page.locator('.source-image img').evaluate(img=>img.decode());
  });
});

test('a note-heavy page keeps the three prose lines, caption and both return paths',async({page,request},info)=>{
  await compare(page,request,info,`
from test_plain_notes import note_heavy_pdf, SECOND
pdf=note_heavy_pdf()
expected=["The lighthouse was built to guide fishing boats home.1","The old charts show a distant building.2",
          "The harbour light shone out across the water.","3. The wooden lighthouse.",
          "1 The harbour register was signed on 1 June 1931, before the storm.","2. "+SECOND]
`,async(blocks,expected,view)=>{
    expect(blocks.map(b=>b.text)).toEqual(expected);
    expect(blocks.map(b=>b.type)).toEqual([...Array(4).fill('paragraph'),'footnote','footnote']);
    await expect(view.locator('p[data-block-id]')).toHaveText(expected.slice(0,4));
    await expect(view.locator('aside')).toHaveText(expected.slice(4));
    for(const n of [1,2]){
      const mark=view.getByRole('link',{name:'Read note '+n,exact:true});
      await mark.click();
      const note=view.locator('aside[aria-current="true"]');
      await expect(note).toHaveText(expected[3+n]);
      await expect(note).toBeInViewport();
      await page.getByRole('button',{name:'Back to text'}).click();
      await expect(mark).toBeInViewport();
    }
  });
});
