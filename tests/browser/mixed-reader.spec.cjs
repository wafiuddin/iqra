const {test,expect}=require('../../frontend/node_modules/@playwright/test');
const text='هنا يفوز «عمرو» و(زيد).';
const passage='ڤراهو کچيل ميرا.';
test('a Latin-first sentence uses the bundled font only for Arabic and Jawi',async({page})=>{
  const runs=[{text:'A4 (2026) '},{text:'ڤراهو',bold:true},{text:' or '},{text:'زَيْد',italic:true},{text:'.'}];
  const sentence=runs.map(r=>r.text).join('');
  const book={id:'story',status:'ready',updated_at:'abc',filename:'Coast.pdf',
    metadata:{title:'Coastal towns',language:'ms-Latn'},settings:{mode:'auto',ocr:'off',start_page:1,alignment:'left'},
    stats:{pages:1,chapters:1,words:5},warnings:[],exports:{},validation:{status:'not_run'},
    chapters:[{id:'c',title:'Field guide',source_page:1,blocks:[
      {id:'inline',type:'paragraph',source_page:1,text:sentence,runs},
    ]}]};
  await page.route('**/api/**',r=>r.fulfill({json:r.request().url().endsWith('/story')?book:[]}));
  await page.goto('/#story');
  const row=page.locator('p[data-block-id=inline]');
  await expect(row).toHaveText(sentence);
  await expect(row).toHaveCSS('direction','ltr');
  // A machine's fallback font can hide a missing webfont. Ask Chrome which
  // face actually painted each span after both settings changes.
  const client=await page.context().newCDPSession(page);
  await client.send('DOM.enable');
  await client.send('CSS.enable');
  const {root}=await client.send('DOM.getDocument');
  async function fonts(index){
    const {nodeId}=await client.send('DOM.querySelector',{
      nodeId:root.nodeId,selector:'p[data-block-id=inline] span:nth-child('+index+')',
    });
    return (await client.send('CSS.getPlatformFontsForNode',{nodeId})).fonts;
  }
  await page.locator('[aria-controls="reading-preferences"]').click();
  for(const family of ['sans-serif','serif']){
    await page.getByLabel('Typeface').selectOption(family);
    await expect(row).toHaveCSS('font-family',family==='serif'?/Georgia/:/Arial/);
    await page.evaluate(()=>document.fonts.ready);
    const latin=await fonts(1);
    expect(latin.length).toBeGreaterThan(0);
    expect(latin.every(f=>!f.isCustomFont)).toBe(true);
    for(const i of [2,4]){
      const faces=await fonts(i);
      expect(faces.some(f=>f.isCustomFont&&/Naskh/.test(f.familyName)&&f.glyphCount>0)).toBe(true);
    }
  }
  await client.detach();
});

test('Arabic punctuation and Jawi flow right to left within a left-to-right book',async({page},info)=>{
  const block=(id,text,type='paragraph')=>({id,text,type,source_page:1});
  const book={id:'story',status:'ready',updated_at:'abc',filename:'Bilingual.pdf',
    metadata:{title:'Mixed scripts',language:'ms'},settings:{mode:'auto',ocr:'off',start_page:1,alignment:'left'},
    stats:{pages:1,chapters:1,words:205},warnings:[],exports:{},validation:{status:'not_run'},
    chapters:[{id:'c',title:'١٢. حكاية قصيرة',source_page:1,blocks:[
      block('en','We read together.'), block('a',text),block('id','Bahasa Indonesia.'),
      block('j',passage),block('ms','12. Kisah قريب.'),block('num','١٢٣'),block('arab','١. رمز A4 وكتب EPUB 2026.'),
      block('end','Evening came to the harbour. '.repeat(90)),
      {...block('image',passage,'image'),src:'art.jpg',alt:'Lantern'},
    ]}]};
  await page.route('**/api/**',r=>r.request().url().includes('/assets/')?r.fulfill({contentType:'image/svg+xml',
      body:'<svg xmlns="http://www.w3.org/2000/svg" width="140" height="100"/>'}):r.fulfill({json:r.request().url().endsWith('/story')?book:[]}));
  await page.goto('/#story');
  const reader=page.locator('.iqra-reader'), view=reader.locator('.ereader-viewport');
  await expect(reader).toHaveAttribute('data-reading-direction','ltr');
  const item=id=>reader.locator('[data-block-id="'+id+'"]');
  await expect(item('a')).toHaveCSS('direction','rtl',{timeout:3000});
  for(const el of [item('a'),item('j'),item('arab'),item('image').locator('figcaption'),item('title-c'),reader.locator('.ereader-running-head')]){
    await expect(el).toHaveCSS('direction','rtl');
    await expect(el).toHaveCSS('font-family',/Iqra Naskh/);
  }
  for(const id of ['en','id','ms','num'])await expect(item(id)).toHaveCSS('direction','ltr');
  await expect(item('j')).toHaveCSS('text-align','start');
  await page.evaluate(()=>document.fonts.ready);
  const order=await item('a').evaluate(el=>{
    const node=el.firstChild;
    return ['(','ز',')','.'].map(char=>{
      const range=document.createRange(), at=node.textContent.lastIndexOf(char);
      range.setStart(node,at);range.setEnd(node,at+1);return range.getBoundingClientRect().left;
    });
  });
  expect(order).toEqual([...order].sort((a,b)=>b-a));
  await reader.screenshot({path:info.outputPath('bilingual.png')});
  await view.focus();
  await page.keyboard.press('ArrowRight');
  await expect(page.getByTestId('reader-page-position')).toHaveText(/Page 2 of/);
  await page.setViewportSize({width:360,height:800});
  await page.locator('[aria-controls="reading-preferences"]').click();
  await page.getByRole('button',{name:'Increase reader text size'}).click();
  await page.getByRole('button',{name:'Close reader settings'}).click();
  await page.getByRole('button',{name:'Find in book'}).click();
  await page.getByRole('searchbox').fill('ڤراهو');
  await page.getByRole('searchbox').press('Enter');
  await expect(item('j')).toBeInViewport();
  await expect(item('j')).toHaveText(passage);
  await expect(reader).toHaveAttribute('data-reading-direction','ltr');
});

for (const [label,fixture] of [
  ['one page','from test_mixed_prose import mixed_pdf,PHRASES as lines'],
  ['wrapped','from test_mixed_wrapping import wrapped_pdf as mixed_pdf,WRAPPED as lines'],
  ['different pages','from test_mixed_epub import mixed_pdf,LATIN,ARABIC,JAWI; lines=LATIN+ARABIC+JAWI'],
]) test('source, reader and both files keep mixed passages · '+label,async({page,request},info)=>{
  const separate = label === 'different pages';
  const {execFileSync}=require('node:child_process');
  const root=require('node:path').resolve(__dirname,'../..');
  const {data,lines}=JSON.parse(execFileSync(root+'/.venv/bin/python',['-c',`
import sys,json,base64
sys.path.insert(0,'tests')
${fixture}
data=mixed_pdf(${separate?'"ms"':''})
print(json.dumps(dict(data=base64.b64encode(data).decode(),lines=lines)))
`],{cwd:root,maxBuffer:8*1024*1024}));
  const buffer=Buffer.from(data,'base64');
  const upload=await request.post('/api/books',{multipart:{
    file:{name:'coast.pdf',mimeType:'application/pdf',buffer},settings:JSON.stringify({cover_page:null})}});
  expect(upload.status()).toBe(202);
  const {id}=await upload.json();
  const endpoint='/api/books/'+id;
  const read=async()=>(await request.get(endpoint)).json();
  try{
    await expect.poll(async()=>(await read()).status,{timeout:60000}).toBe('ready');
    const b=await read();
    const blocks=b.chapters.flatMap(c=>c.blocks);
    expect(blocks.map(row=>row.text)).toEqual(lines);
    expect(b.stats.preserved_pages).toBe(0);
    expect(b.validation.content.epub).toEqual({blocks:lines.length,images:0});
    expect(b.validation.content.kepub).toEqual(b.validation.content.epub);
    await page.goto('/#'+id);
    await page.getByRole('button',{name:'Compare PDF'}).click();
    const input=page.getByLabel('Source page',{exact:true});
    for(const n of (separate?[1,2,3]:[1])){
      if(n>1)await input.fill(String(n));
      const nodes=page.locator('.ereader-content p[data-block-id]');
      const expected=blocks.filter(row=>row.source_page===n);
      await expect(nodes).toHaveText(expected.map(row=>row.text));
      for(const [i,row] of expected.entries()){
        await expect(nodes.nth(i)).toHaveCSS('direction',/^[\u0600-\u06ff]/u.test(row.text)?'rtl':'ltr');
      }
      await page.locator('.source-image img').evaluate(img=>img.decode());
      await page.locator('.reader-stage').screenshot({path:info.outputPath('coast-'+n+'.png')});
    }
    expect(await read()).toEqual(b);
    expect(await (await request.get(endpoint+'/source')).body()).toEqual(buffer);
  }finally{await request.delete(endpoint);}
});
