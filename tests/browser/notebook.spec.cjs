const {test,expect}=require('../../frontend/node_modules/@playwright/test');
const {execFileSync}=require('node:child_process');
const path=require('node:path');
const synthetic=program=>execFileSync(path.resolve(__dirname,'../../.venv/bin/python'),['-c',program],
  {cwd:path.resolve(__dirname,'../..')});

async function importStory(request, bytes, run) {
  const upload=await request.post('/api/books',{multipart:{
    file:{name:'notebook.pdf',mimeType:'application/pdf',buffer:bytes},
    settings:JSON.stringify({ocr:'off'})}});
  expect(upload.status()).toBe(202);
  const {id}=await upload.json();
  const url='/api/books/'+id;
  const read=async()=>(await request.get(url)).json();
  try {
    await expect.poll(async()=>(await read()).status,{timeout:60000}).toBe('ready');
    await run({id,url,read});
  } finally { await request.delete(url); }
}

async function selectPassage(page) {
  return page.locator('p[data-block-id]').filter({hasText:'lantern'}).first().evaluate(p=>{
    const walk=document.createTreeWalker(p,NodeFilter.SHOW_TEXT);
    let node;
    const range=new Range();
    while((node=walk.nextNode())){
      if(node.data.includes('lantern')) range.setStart(node,node.data.indexOf('lantern'));
      if(node.data.includes('jetty')) {range.setEnd(node,node.data.indexOf('jetty')+5);break;}
    }
    const selection=window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    return selection.toString();
  });
}

const story=()=>synthetic([
  'import sys,pymupdf as fitz','doc=fitz.open()',
  'page=doc.new_page(width=510,height=650)',
  'page.insert_htmlbox((55,90,455,520),"<p>A small <b>lantern</b> glowed above the <i>jetty</i> in the evening.</p><p>The children followed a line of lights along the harbour wall.</p>",css="p {font-size:14pt; margin-bottom:20pt;}")',
  'page=doc.new_page(width=510,height=650)',
  'page.insert_text((50,100),"The sky brightened as the ferry reached the shore.",fontsize=14)',
  'doc.set_metadata({"title":"Lights across the bay","author":"Iqra Studio"})',
  'doc.set_toc([[1,"The lantern",1],[1,"The crossing",2]])',
  'sys.stdout.buffer.write(doc.tobytes())',
].join('\n'));

test('save a styled passage, return across chapters, edit and remove a local note',async({page,request},info)=>{
  const original=story();
  const dialog=page.getByRole('dialog');
  const button=name=>page.getByRole('button',{name,exact:true});
  const quote='lantern glowed above the jetty';
  const thought='Di tepi laut · ڤاڬي 🌙';
  await importStory(request,original,async({id,url,read})=>{
    const saved=await read();
    const downloads=await Promise.all(Object.values(saved.exports).map(async path=>(await request.get(path)).body()));
    await page.goto('/#'+id);
    await expect(page.locator('.ereader-viewport')).toBeVisible();
    await expect(page.locator('.ereader-content')).toContainText(quote);
    expect(await selectPassage(page)).toBe(quote);
    await button('Save passage').click();
    await expect(dialog.locator('blockquote')).toHaveText(quote);
    await expect(dialog.getByRole('textbox')).toBeFocused();
    const guarded=()=>page.evaluate(()=>!window.dispatchEvent(new Event('beforeunload',{cancelable:true})));
    expect(await guarded()).toBe(false);
    await dialog.getByRole('textbox').fill(thought);
    expect(await guarded()).toBe(true);
    await dialog.getByRole('button',{name:'Save passage'}).click();
    await expect(dialog.getByRole('status')).toHaveText('Passage saved.');
    await expect(dialog.getByRole('listitem')).toContainText(thought);
    expect(await guarded()).toBe(false);
    await dialog.screenshot({path:info.outputPath('notebook.png')});
    await page.keyboard.press('Escape');
    await expect(button('Notebook')).toBeFocused();
    await page.locator('.chapter-list button').last().click();
    await expect(page.locator('.ereader-content')).toContainText('the ferry');
    await page.reload();
    await page.setViewportSize({width:320,height:740});
    await button('Notebook').click();
    await expect(dialog.locator('blockquote')).toHaveText(quote);
    await button('Read passage').click();
    await expect(page.locator('.ereader-viewport')).toBeFocused();
    await expect.poll(()=>page.evaluate(()=>Array.from(CSS.highlights.get('iqra-passage')||[],String))).toEqual([quote]);
    const anchor=()=>page.evaluate(id=>JSON.parse(localStorage.getItem('iqra-reading-'+id)),id);
    const at=await anchor();
    expect(at.offset).toBeGreaterThan(0);
    await button('Notebook').click();
    await button('Edit note').click();
    expect(await anchor()).toEqual(at);
    await dialog.getByRole('textbox').fill('For my reading group.');
    await button('Update note').click();
    await expect(dialog).toContainText('For my reading group.');
    await button('Bookmark here').click();
    await button('Save bookmark').click();
    await expect(dialog.getByRole('listitem')).toHaveCount(2);
    expect(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true);
    await page.screenshot({path:info.outputPath('notes-phone.png')});
    page.once('dialog',d=>d.accept());
    await button('Remove entry').first().click();
    await expect(dialog.getByRole('listitem')).toHaveCount(1);
    await expect(dialog.locator('blockquote')).toHaveText(quote);
    await dialog.getByRole('button',{name:'Edit note'}).click();
    await dialog.getByRole('textbox').fill('The harbour in the moonlight.\nڤاڬي 🌙');
    await button('Update note').click();
    await expect(dialog.getByRole('status')).toHaveText('Note updated.');
    for (const format of ['EPUB','KEPUB']) {
      const [file]=await Promise.all([
        page.waitForEvent('download',{timeout:45000}),
        dialog.getByRole('button',{name:format,exact:true}).click()
      ]);
      expect(file.suggestedFilename()).toBe('Reading notes - Lights across the bay'+(format==='KEPUB'?'.kepub.epub':'.epub'));
      execFileSync(path.resolve(__dirname,'../../.venv/bin/python'),['-c',[
        'import sys,zipfile,pymupdf,xml.etree.ElementTree as ET',
        'data=open(sys.argv[1],"rb").read()',
        'with zipfile.ZipFile(sys.argv[1]) as z:',
        '    root=ET.fromstring(z.read("EPUB/chapter-1.xhtml"))',
        '    text="".join(root.itertext())',
        '    assert text.count("lantern glowed above the jetty")==1',
        '    assert "The harbour in the moonlight." in text and "ڤاڬي 🌙" in text',
        '    assert "children followed" not in text',
        '    assert "EPUB/fonts/NotoNaskhArabic-Regular.otf" in z.namelist()',
        'with pymupdf.open(stream=data,filetype="epub") as d:',
        '    d.layout(width=320,height=460,fontsize=19)',
        '    visible=" ".join(" ".join(p.get_text() for p in d).split())',
        '    assert "lantern glowed above the jetty" in visible,visible',
        '    assert "The harbour in the moonlight." in visible,visible',
      ].join('\n'),await file.path()]);
    }
    expect(await read()).toEqual(saved);
    for(const [i,file] of Object.values(saved.exports).entries())
      expect((await (await request.get(file)).body()).equals(downloads[i])).toBe(true);
    expect((await (await request.get(url+'/source')).body()).equals(original)).toBe(true);
  });
});

test('bookmark one half of an RTL spread and open that half after a reload',async({page,request},info)=>{
  const pdf=synthetic('import sys; sys.path.insert(0,"tests"); from test_spreads import spread_pdf; sys.stdout.buffer.write(spread_pdf("rtl",90))');
  const button=name=>page.getByRole('button',{name,exact:true});
  await importStory(request,pdf,async({id})=>{
    await page.setViewportSize({width:360,height:780});
    await page.goto('/#'+id);
    await button('Compare PDF').click();
    await button('Next page').click();
    await button('Split spread').click();
    await button('Preview change').click();
    await button('Replace page').click();
    const image=page.locator('.sheet-view img');
    await expect(image).toHaveAttribute('src',/page-2-right.png/,{timeout:60000});
    await button('Next page').click();
    await expect(image).toHaveAttribute('src',/page-2-left.png/);
    await button('Notebook').click();
    await button('Bookmark here').click();
    await page.getByRole('dialog').getByRole('textbox').fill('Look again at this panel.');
    await button('Save bookmark').click();
    await expect(page.getByRole('dialog')).toContainText('PDF p. 2 · left half');
    await page.keyboard.press('Escape');
    await button('Previous page').click();
    await expect(image).toHaveAttribute('src',/page-2-right.png/);
    await page.reload();
    await expect(image).toHaveAttribute('src',/page-2-right.png/);
    await button('Notebook').click();
    await button('Go to bookmark').click();
    await expect(image).toHaveAttribute('src',/page-2-left.png/);
    await expect(page.getByTestId('reader-page-position')).toHaveText('Page 3 of 4');
    await page.locator('.iqra-reader').screenshot({path:info.outputPath('marked-half.png')});
  });
});

test('a change of book address asks before discarding a note and releases focus mode',async({page,request})=>{
  const button=name=>page.getByRole('button',{name,exact:true});
  const dialog=page.getByRole('dialog');
  const thought='Ask about the light on the jetty.';
  await importStory(request,story(),async({id,url,read})=>{
    await page.goto('/#'+id);
    await button('Focus mode').click();
    await button('Notebook').click();
    await button('Bookmark here').click();
    await dialog.getByRole('textbox').fill(thought);
    const messages=[];
    page.on('dialog',async prompt=>{
      messages.push(prompt.message());
      if(messages.length===1) await prompt.dismiss();
      else await prompt.accept();
    });
    const route=hash=>page.evaluate(hash=>new Promise(resolve=>{
      window.addEventListener('hashchange',()=>resolve(location.hash),{once:true});
      location.hash=hash;
    }),hash);
    expect(await route('#another-book')).toBe('#'+id);
    expect(messages).toEqual(['Discard this unsaved note?']);
    await expect(dialog.getByRole('textbox')).toHaveValue(thought);
    await expect(page.locator('.focused-reader')).toBeVisible();
    expect(await route('')).toBe('');
    expect(messages).toHaveLength(2);
    await expect(dialog).toHaveCount(0);
    await expect(page.locator('.focused-reader')).toHaveCount(0);
    await expect.poll(()=>page.evaluate(()=>getComputedStyle(document.body).overflowY)).not.toBe('hidden');
    const data=await request.get(url+'/notebook',{params:{updated_at:(await read()).updated_at}});
    expect((await data.json()).entries).toEqual([]);
  });
});

test('a notebook save holds the current address only until the write completes',async({page,request})=>{
  const button=name=>page.getByRole('button',{name,exact:true});
  const dialog=page.getByRole('dialog');
  await importStory(request,story(),async({id,url})=>{
    await page.goto('/#'+id);
    await button('Notebook').click();
    await button('Bookmark here').click();
    const prompts=[];
    page.on('dialog',async d=>{prompts.push(d.message()); await d.accept();});
    let capture;
    const held=new Promise(resolve=>{capture=resolve;});
    await page.route('**'+url+'/notebook',route=>capture(route),{times:1});
    await button('Save bookmark').click();
    const response=await held;
    const library=()=>page.evaluate(()=>new Promise(resolve=>{
      window.addEventListener('hashchange',()=>resolve(location.hash),{once:true});
      location.hash='';
    }));
    try {
      expect(await library()).toBe('#'+id);
      await expect(dialog).toBeVisible();
    } finally { await response.continue(); }
    await expect(dialog.getByRole('status')).toHaveText('Bookmark saved.');
    expect(await library()).toBe('');
    await expect(dialog).toHaveCount(0);
    expect(prompts).toEqual([]);
  });
});
