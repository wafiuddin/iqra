const {test,expect} = require('../../frontend/node_modules/@playwright/test');
const {execFileSync} = require('node:child_process');
const path = require('node:path');

for (const [language,title,author] of [
  ['ms','Kisah Laut Biru','Aisyah binti Musa'],
  ['id','Langit di Atas Kota','Dewi Lestari'],
  ['ar','نور القمر','عمر بن علي'],
  ['ms-Arab','ڤراهو کچيل ميرا','محمد بن عبدالله'],
]) test('find the full title page behind a half-title · ' + language, async ({page,request},info) => {
  const cwd = path.resolve(__dirname,'../..');
  const rtl = language === 'ar' || language === 'ms-Arab';
  const moduleName = rtl ? 'test_rtl_credits' : 'test_multilingual_credits';
  const buffer = execFileSync(path.join(cwd,'.venv/bin/python'), ['-c',
    "import sys;sys.path.insert(0,'tests');from "+moduleName+" import credit_pdf;sys.stdout.buffer.write(credit_pdf(sys.argv[1]))",
    language], {cwd,maxBuffer:8*1024*1024});
  const upload = await request.post('/api/books', {multipart:{
    file:{name:'stories.pdf',mimeType:'application/pdf',buffer},
    settings: JSON.stringify({ocr:'off'}),
  }});
  expect(upload.status()).toBe(202);
  const {id} = await upload.json();
  const url = '/api/books/'+id;
  const read = async ()=>(await request.get(url)).json();
  try {
    await expect.poll(async ()=>(await read()).status,{timeout:60000}).toBe('ready');
    const book = await read();
    expect(book.metadata).toMatchObject({title,author,language});
    expect(book.metadata_detection.author.page).toBe(3);
    expect(book.validation.status).toBe('passed');
    expect(Object.keys(book.exports).sort()).toEqual(['epub','kepub']);
    await page.goto('/#'+id);
    await page.getByRole('button',{name:'Compare PDF'}).click();
    await page.getByLabel('Source page',{exact:true}).fill('3');
    await page.locator('.source-image img').evaluate(img=>img.decode());
    await expect(page.locator('.ereader-content')).toContainText(author);
    await expect(page.locator('.iqra-reader')).toHaveAttribute('data-reading-direction',rtl?'rtl':'ltr');
    await page.locator('.reader-stage').screenshot({path:info.outputPath(language+'.png')});
    await page.setViewportSize({width:360,height:780});
    await page.getByRole('tab',{name:'Book details'}).click();
    await expect(page.getByLabel('Author',{exact:true})).toHaveValue(author);
    await expect(page.getByLabel('Book title',{exact:true})).toHaveValue(title);
    expect(await read()).toEqual(book);
    expect(await (await request.get(url+'/source')).body()).toEqual(buffer);
  } finally { await request.delete(url); }
});

test('an English credit keeps Oleh as a given name in the book and details',async({page,request})=>{
  const cwd=path.resolve(__dirname,'../..');
  const buffer=execFileSync(path.join(cwd,'.venv/bin/python'),['-c',
    "import sys;sys.path.insert(0,'tests');from test_credit_ambiguity import name_pdf;sys.stdout.buffer.write(name_pdf())"],{cwd});
  const upload=await request.post('/api/books',{multipart:{
    file:{name:'journey.pdf',mimeType:'application/pdf',buffer},settings:JSON.stringify({ocr:'off',cover_page:null})}});
  expect(upload.status()).toBe(202);
  const url='/api/books/'+(await upload.json()).id;
  const read=async()=>(await request.get(url)).json();
  try{
    await expect.poll(async()=>(await read()).status,{timeout:60000}).toBe('ready');
    const saved=await read();
    expect(saved.metadata).toMatchObject({title:'A Journey Home',author:'Oleh Koval'});
    expect(saved.validation.status).toBe('passed');
    expect(Object.keys(saved.exports).sort()).toEqual(['epub','kepub']);
    await page.goto('/#'+saved.id);
    await expect(page.locator('.ereader-content')).toContainText('By Oleh Koval');
    await page.getByRole('tab',{name:'Book details'}).click();
    await expect(page.getByLabel('Author',{exact:true})).toHaveValue('Oleh Koval');
    expect(await read()).toEqual(saved);
  }finally{await request.delete(url);}
});
