const {test,expect} = require('../../frontend/node_modules/@playwright/test');
const {execFileSync} = require('node:child_process');
const root = require('node:path').resolve(__dirname,'../..');

const button=(page,name)=>page.getByRole('button',{name,exact:true});
const settings=page=>page.getByRole('tab',{name:'Conversion',exact:true}).click();
const open=page=>button(page,'Preview changes').click();

test('check only the selected changes on a narrow screen and preserve the other 99 reviews',async({page},info)=>{
  const pages=Array.from({length:100},(_,i)=>i+1);
  const original={id:'original',filename:'journal.pdf',updated_at:'initial',status:'ready',
    metadata:{title:'The log',language:'en',author:'Iqra'},stats:{pages:100,total_pages:100,words:200,chapters:100},
    chapters:pages.map(n=>({id:'c'+n,title:'Day '+n,source_page:n,blocks:[{
      id:'b'+n,type:'paragraph',text:'Saved text '+n+'.',source_page:n}]})),
    warnings:[{code:'columns',message:'Check both columns.',pages,severity:'warning'}],
    validation:{status:'passed',messages:[]},exports:{},settings:{start_page:1,cover_page:null,ocr:'off',mode:'auto'}};
  // Older editions can carry formatting from before the last manual edit.
  original.chapters[48].blocks[0].runs=[{text:'Reflowed text 49.',bold:true}];
  const rep=n=>[{id:'new'+n,type:'paragraph',text:'Reflowed text '+n+'.',source_page:n}];
  const groups=[49,50].map(n=>({chapter:n-1,pages:[n],saved:original.chapters[n-1].blocks,replacement:rep(n),
    images:{},warnings:[],uncertain_pages:n===50?[49]:[]}));
  const art={id:'art',type:'image',text:'',source_page:49,src:'banner.png',alt:'Two boats by a jetty.'};
  groups[0].saved.push(art);
  groups[0].replacement.push({...art,alt:''});
  groups[0].images['banner.png']='/api/books/original/assets/banner.png';
  groups[0].changes={saved:[0,1],replacement:[0,1]};
  let book=original, discarded=0;
  const writes=[];
  await page.route('**/api/**',async route=>{
    const req=route.request(), {pathname}=new URL(req.url());
    if(pathname.includes('/assets/'))return route.fulfill({contentType:'image/svg+xml',
      body:'<svg xmlns="http://www.w3.org/2000/svg" width="240" height="360"><text x="14" y="48">Journal</text></svg>'});
    if(req.method()==='GET')return route.fulfill({json:pathname.endsWith('/original')?book:pathname==='/api/books'?[book]:{}});
    if(req.method()==='DELETE'){ discarded++;return route.fulfill({status:204}); }
    if(pathname.endsWith('/preview-changes'))return route.fulfill({json:{updated_at:book.updated_at,token:'ready',unchanged:[51],skipped:[],groups}});
    if(pathname.endsWith('/ready')){
      writes.push(req.postDataJSON());
      book=structuredClone(original);
      book.chapters[49].blocks=rep(50);
      book.updated_at='changed';
      book.extraction_revision='accepted';
      book.previous_edition={extraction_revision:'legacy',title:'The log',pages:100,chapters:100};
    }else if(pathname.endsWith('/undo-rebuild'))book=original;
    else return route.abort();
    return route.fulfill({json:book});
  });
  await page.setViewportSize({width:360,height:790});
  const anchor={chapterId:'c50',blockId:'b50',offset:0};
  await page.addInitScript(({anchor,pages})=>{
    localStorage.setItem('iqra-review-original-legacy',JSON.stringify(pages));
    localStorage.setItem('iqra-reading-original',JSON.stringify(anchor));
  },{anchor,pages});
  await page.goto('/#original');
  await settings(page);
  const preview=async()=>{
    await open(page);
    const dialog=page.getByRole('dialog');
    await expect(dialog.getByLabel('From page')).toHaveValue('50');
    await dialog.getByLabel('From page').fill('40');
    await expect(button(page,'Compare pages')).toBeDisabled();
    await dialog.getByLabel('From page').fill('49');
    await dialog.getByLabel('Through page').fill('51');
    await button(page,'Compare pages').click();
    const saved=dialog.locator('.change-group').first().locator('.retry-panes > section').nth(1);
    await expect(saved).toContainText('Saved text 49.',{timeout:3000});
    await expect(saved).not.toContainText('Reflowed text 49.');
    await expect(dialog.locator('.change-description')).toHaveText([
      'Image description · Two boats by a jetty.', 'Image description · None']);
    await expect(dialog).toContainText('Reflowed text 50.');
    await expect(dialog).toContainText('Unchanged pages · 51');
    expect(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true);
    await expect(button(page,'Apply selected changes')).toBeDisabled();
    return dialog;
  };
  await preview();
  await page.keyboard.press('Escape');
  await expect.poll(()=>discarded).toBe(1);
  expect(writes).toEqual([]);
  const d=await preview();
  await d.getByLabel('Replace saved content on page 50').check();
  await button(d,'Previous difference in Saved edition').press('Enter');
  await expect(d.locator('.change-mark[aria-current=true]')).toContainText('Two boats by a jetty.');
  await button(d,'Previous difference in New version').press('Enter');
  await expect(d.locator('.change-mark[aria-current=true] .change-description')).toHaveText([
    'Image description · Two boats by a jetty.', 'Image description · None']);
  await expect(d.getByLabel('Replace saved content on page 50')).toBeChecked();
  await expect(button(page,'Apply selected changes')).toBeDisabled();
  await d.getByLabel('I checked the paragraph and note boundaries.').check();
  await page.screenshot({path:info.outputPath('phone-preview.png')});
  await button(page,'Apply selected changes').click();
  await expect(page.locator('.ereader-content')).toContainText('Reflowed text 50.');
  expect(writes).toEqual([{selected:[50],confirm_boundaries:true}]);
  expect(await page.evaluate(()=>JSON.parse(localStorage.getItem('iqra-review-original-accepted')))).toEqual(pages.filter(n=>n!==50));
  page.once('dialog',dia=>dia.accept());
  await button(page,'Undo rebuild').click();
  await expect(page.locator('.ereader-content')).toContainText('Saved text 50.');
  expect(await page.evaluate(()=>JSON.parse(localStorage.getItem('iqra-reading-original')))).toEqual(anchor);
  await page.getByRole('tab',{name:'Edit chapters'}).click();
  await page.locator('[data-edit-id="b50"]').fill('My unsaved change.');
  await settings(page);
  await expect(button(page,'Preview changes')).toBeDisabled();
  await page.getByRole('tab',{name:'Edit chapters'}).click();
  await expect(page.locator('[data-edit-id="b50"]')).toHaveValue('My unsaved change.');
});

test('navigate a split and swap on a phone without selecting or losing a page',async({page,request},info)=>{
  const buffer=execFileSync(root+'/.venv/bin/python',['-c',`
import pymupdf,sys
with pymupdf.open() as pdf:
    for n in range(1,4):
        p=pdf.new_page()
        lines=["The rain had stopped by the time we reached the bridge.",
               "Only the tops of the earliest houses were visible.",
               "A red lantern lit the bend in the river.",
               "The green door creaked open.",
               "My sister came out with a smile."] if n==2 else [
               f"Day {n} began beneath the wide night sky.",
               f"The guide marked stop {n} on the map."]
        for i,line in enumerate(lines):
            p.insert_text((50,150+100*i),line)
    sys.stdout.buffer.write(pdf.tobytes())
`],{cwd:root});
  const upload=await request.post('/api/books',{multipart:{file:{name:'rain.pdf',mimeType:'application/pdf',buffer},
    settings:JSON.stringify({cover_page:null})}});
  expect(upload.status()).toBe(202);
  const endpoint='/api/books/'+(await upload.json()).id;
  const read=async()=>(await request.get(endpoint)).json();
  const ready=()=>expect.poll(async()=>(await read()).status,{timeout:60000}).toBe('ready');
  const rows=book=>book.chapters.flatMap(c=>c.blocks).filter(b=>b.source_page===2);
  const downloads=async book=>Promise.all(['epub','kepub'].map(async fmt=>(await request.get(book.exports[fmt])).body()));
  try {
    await ready();
    const draft=await read(), printed=rows(draft).map(b=>b.text);
    expect(printed).toHaveLength(5);
    const [first,second,,door,sister]=rows(draft);
    first.text+=' '+second.text;
    [door.text,sister.text]=[sister.text,door.text];
    for(const chapter of draft.chapters) chapter.blocks=chapter.blocks.filter(b=>b!==second);
    expect((await request.put(endpoint,{data:{chapters:draft.chapters}})).ok()).toBe(true);
    expect((await request.post(endpoint+'/export',{data:{format:'both'}})).ok()).toBe(true);
    await ready();
    const saved=await read(), previous=await downloads(saved);
    await page.setViewportSize({width:320,height:740});
    await page.goto('/#'+draft.id);
    await settings(page);
    await open(page);
    const dialog=page.getByRole('dialog');
    await dialog.getByLabel('From page').fill('2');
    await dialog.getByLabel('Through page').fill('2');
    await button(page,'Compare pages').click();
    const choice=dialog.getByLabel('Replace saved content on page 2');
    await expect(choice).not.toBeChecked({timeout:30000});
    await expect(dialog.locator('.change-nav small')).toHaveText(['3 changes','4 changes']);
    await expect(dialog.getByText(printed[2])).toHaveCount(2);
    const old=dialog.getByRole('region',{name:'Saved edition'});
    const proposed=dialog.getByRole('region',{name:'New version'});
    const source=dialog.getByRole('link',{name:'Original page 2'});
    const next=button(dialog,'Next difference in New version');
    const current=proposed.locator('[aria-current=true]');
    for (const i of [0,1,3,4,0]) {
      await next.press('Enter');
      await expect(next).toBeFocused();
      await expect(current).toContainText(printed[i]);
      await expect(current.locator('small').first()).toBeInViewport();
    }
    await expect(choice).not.toBeChecked();
    await expect(old.locator('[aria-current=true]')).toHaveCount(0);
    await expect(source).toHaveAttribute('href',endpoint+'/source#page=2');
    await choice.check();
    await expect(dialog.getByLabel(/Keep saved paragraph/)).toHaveCount(0);
    await dialog.getByLabel('Show only passages to review').check();
    await expect(dialog.getByText(printed[2])).toHaveCount(0);
    await button(dialog,'Previous difference in Saved edition').press('Space');
    await expect(old.locator('[aria-current=true]')).toContainText(printed[3]);
    await expect(choice).toBeChecked();
    expect(await dialog.evaluate(d=>d.scrollWidth<=d.clientWidth+1)).toBe(true);
    await page.screenshot({path:info.outputPath('split-phone.png')});
    await button(page,'Apply selected changes').click();
    await expect(button(page,'Undo rebuild')).toBeVisible({timeout:60000});
    const updated=await read();
    expect(rows(updated).map(b=>b.text)).toEqual(printed);
    expect(updated.validation.status).toBe('passed');
    expect(updated.validation.content.epub).toEqual(updated.validation.content.kepub);
    page.once('dialog',d=>d.accept());
    await button(page,'Undo rebuild').click();
    await expect(button(page,'Undo rebuild')).toHaveCount(0,{timeout:30000});
    const restored=await read(), files=await downloads(restored);
    expect(restored.chapters).toEqual(saved.chapters);
    for(let i=0;i<2;i++) expect(files[i].equals(previous[i])).toBe(true);
    expect(await (await request.get(endpoint+'/source')).body()).toEqual(buffer);
  } finally { await request.delete(endpoint); }
});

test('fresh comparison of a real PDF can reject a stale proposal and apply only the chosen page',async({page,request},info)=>{
  const buffer=execFileSync(root+'/.venv/bin/python',['-c',`
import pymupdf,sys
with pymupdf.open() as pdf:
    for n in range(1,6):
        page=pdf.new_page()
        page.insert_text((50,170),f"Entry {n} describes the boats anchored along the shore.")
        page.insert_text((50,280),f"A small lamp marked the jetty on day {n}.")
    sys.stdout.buffer.write(pdf.tobytes())
`],{cwd:root});
  const response=await request.post('/api/books',{multipart:{file:{name:'journal.pdf',mimeType:'application/pdf',buffer},
    settings:JSON.stringify({cover_page:null})}});
  expect(response.status()).toBe(202);
  const endpoint='/api/books/'+(await response.json()).id;
  const read=async()=>(await request.get(endpoint)).json();
  try{
    await expect.poll(async()=>(await read()).status,{timeout:60000}).toBe('ready');
    const book=await read();
    const blocks=book.chapters.flatMap(c=>c.blocks);
    blocks.find(b=>b.source_page===2).text='A deliberate change.';
    blocks.find(b=>b.source_page===3).text='Bad third page.';
    const edit=async()=>{ expect((await request.put(endpoint,{data:{chapters:book.chapters}})).ok()).toBe(true); };
    await edit();
    const prepare=async()=>{
      await page.goto('/#'+book.id);
      await settings(page);
      await open(page);
      const dialog=page.getByRole('dialog');
      await dialog.getByLabel('From page').fill('2');
      await dialog.getByLabel('Through page').fill('4');
      await button(page,'Compare pages').click();
      await expect(dialog).toContainText('Bad third page.',{timeout:30000});
      const group=dialog.locator('.change-group').filter({hasText:'Bad third page.'});
      const focus=dialog.getByLabel('Show only passages to review');
      await expect(focus).not.toBeChecked();
      await expect(group.locator('.change-mark p')).toHaveText(['Bad third page.',
        'Entry 3 describes the boats anchored along the shore.']);
      await expect(group).toContainText('A small lamp');
      await focus.check();
      await expect(group).not.toContainText('A small lamp');
      await expect(group.locator('.change-mark')).toHaveCount(2);
      await expect(group.getByRole('img')).toBeVisible();
      await expect(button(page,'Apply selected changes')).toBeDisabled();
      await dialog.getByLabel('Replace saved content on page 3').check();
      return dialog;
    };
    const dialog=await prepare();
    blocks.find(b=>b.source_page===4).text='A later edit.';
    await edit();
    await button(page,'Apply selected changes').click();
    await expect(dialog.getByRole('alert')).toBeVisible();
    await expect(button(page,'Apply selected changes')).toBeDisabled();
    await button(page,'Cancel').click();
    await page.reload();
    await prepare();
    await page.screenshot({path:info.outputPath('desktop-preview.png')});
    await button(page,'Apply selected changes').click();
    await expect(button(page,'Undo rebuild')).toBeVisible({timeout:60000});
    const updated=await read();
    const words=updated.chapters.flatMap(c=>c.blocks).map(b=>b.text);
    expect(words).toContain('A deliberate change.');
    expect(words).toContain('A later edit.');
    expect(words).toContain('Entry 3 describes the boats anchored along the shore.');
    expect(words).not.toContain('Bad third page.');
    expect(updated.validation.content.epub).toEqual(updated.validation.content.kepub);
    expect(await (await request.get(endpoint+'/source')).body()).toEqual(buffer);
  }finally{ await request.delete(endpoint); }
});

test('keep one deliberate edit and refresh the other paragraph on the same page',async({page,request},info)=>{
  const buffer=execFileSync(root+'/.venv/bin/python',['-c',`
import pymupdf,sys
with pymupdf.open() as pdf:
    for n in range(1,5):
        p=pdf.new_page()
        p.insert_text((50,170),f"Entry {n} describes the boats anchored along the shore.")
        p.insert_text((50,280),f"A small lamp marked the jetty on day {n}.")
    sys.stdout.buffer.write(pdf.tobytes())
`],{cwd:root});
  const upload=await request.post('/api/books',{multipart:{file:{name:'corrections.pdf',mimeType:'application/pdf',buffer},
    settings:JSON.stringify({cover_page:null})}});
  expect(upload.status()).toBe(202);
  const endpoint='/api/books/'+(await upload.json()).id;
  const read=async()=>(await request.get(endpoint)).json();
  const ready=()=>expect.poll(async()=>(await read()).status,{timeout:60000}).toBe('ready');
  const rows=book=>book.chapters.flatMap(c=>c.blocks).filter(b=>b.source_page===2);
  const downloads=async book=>Promise.all(['epub','kepub'].map(async fmt=>(await request.get(book.exports[fmt])).body()));
  try {
    await ready();
    const draft=await read();
    const [first,second]=rows(draft);
    first.text=first.text.replace('boats','boat');
    first.runs=[{text:first.text,bold:true}];
    const printed=second.text;
    second.text=printed.replace('lamp','lump');
    expect((await request.put(endpoint,{data:{chapters:draft.chapters}})).ok()).toBe(true);
    expect((await request.post(endpoint+'/export',{data:{format:'both'}})).ok()).toBe(true);
    await ready();
    const saved=await read(), previous=await downloads(saved);
    await page.goto('/#'+saved.id);
    await settings(page);
    await open(page);
    const dialog=page.getByRole('dialog');
    await dialog.getByLabel('From page').fill('2');
    await dialog.getByLabel('Through page').fill('2');
    await button(page,'Compare pages').click();
    const choose=dialog.getByLabel('Replace saved content on page 2');
    await choose.check({timeout:30000});
    const retain=dialog.getByLabel('Keep saved paragraph 1');
    const other=dialog.getByLabel('Keep saved paragraph 2');
    await retain.check();
    await other.check();
    await expect(button(page,'Apply selected changes')).toBeDisabled();
    await expect(dialog.getByRole('alert')).toContainText('keep all');
    await choose.uncheck();
    await choose.check();
    await expect(retain).not.toBeChecked();
    await retain.check();
    await expect(dialog.getByText('Skipping · paragraph 1')).toBeVisible();
    await dialog.screenshot({path:info.outputPath('retain.png')});
    await page.setViewportSize({width:360,height:780});
    expect(await dialog.evaluate(d=>d.scrollWidth<=d.clientWidth+1)).toBe(true);
    await button(page,'Apply selected changes').click();
    await expect(button(page,'Undo rebuild')).toBeVisible({timeout:60000});
    const updated=await read();
    expect(rows(updated)[0]).toEqual(rows(saved)[0]);
    expect(rows(updated)[1].text).toBe(printed);
    expect(updated.validation.status).toBe('passed');
    expect(updated.validation.content.epub).toEqual(updated.validation.content.kepub);
    const current=await downloads(updated);
    for(let i=0;i<2;i++) expect(current[i].equals(previous[i])).toBe(false);
    page.once('dialog',d=>d.accept());
    await button(page,'Undo rebuild').click();
    await expect(button(page,'Undo rebuild')).toHaveCount(0,{timeout:30000});
    const restored=await read();
    expect(restored.chapters).toEqual(saved.chapters);
    const files=await downloads(restored);
    for(let i=0;i<2;i++) expect(files[i].equals(previous[i])).toBe(true);
    expect(await (await request.get(endpoint+'/source')).body()).toEqual(buffer);
  } finally { await request.delete(endpoint); }
});
