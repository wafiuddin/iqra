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

test('review an ambiguous byline without overwriting a manual credit, then save both downloads', async ({page, request}, info) => {
  const cwd = path.resolve(__dirname, '../..');
  const python = path.join(cwd, '.venv/bin/python');
  const source = execFileSync(python, ['-c',
    "import sys;sys.path.insert(0,'tests');from test_credit_ambiguity import name_pdf;sys.stdout.buffer.write(name_pdf(['Oleh Koval'], None))"], {cwd});
  const upload = await request.post('/api/books', {multipart: {
    file: {name:'journey.pdf', mimeType:'application/pdf', buffer:source},
    settings: JSON.stringify({ocr:'off', cover_page:null}),
  }});
  expect(upload.status()).toBe(202);
  const {id} = await upload.json();
  const url = '/api/books/' + id;
  const read = async () => (await request.get(url)).json();
  const ready = () => expect.poll(async () => (await read()).status, {timeout:60000}).toBe('ready');
  try {
    await ready();
    expect((await read()).metadata.author).toBe('Koval');
    await page.goto('/#' + id);
    await expect(page.locator('.ereader-content')).toContainText('Oleh Koval');
    await page.setViewportSize({width:320, height:780});
    await page.getByRole('tab', {name:'Book details'}).click();
    const panel = page.getByRole('region', {name:'PDF title and author detection'});
    const choices = panel.getByRole('group', {name:'Choose author'});
    const author = page.getByLabel('Author', {exact:true});
    const shorter = choices.getByRole('button', {name:'Koval', exact:true});
    const full = choices.getByRole('button', {name:'Oleh Koval', exact:true});
    await expect(panel).toContainText('Printed text · page 1 · high confidence in the byline');
    await expect(shorter).toHaveAttribute('aria-pressed', 'true');
    await expect(full).toHaveAttribute('aria-pressed', 'false');
    await author.fill('My own credit');
    await panel.getByRole('button', {name:'Detect from PDF'}).click();
    await expect(choices.getByRole('button', {pressed:false})).toHaveCount(2);
    await expect(author).toHaveValue('My own credit');
    await expect(panel).toContainText('Title found. Check the author name.');
    await full.press('Enter');
    await expect(full).toBeFocused();
    await expect(full).toHaveAttribute('aria-pressed', 'true');
    await expect(author).toHaveValue('Oleh Koval');
    await shorter.click();
    await expect(author).toHaveValue('Koval');
    await full.click();
    expect((await read()).metadata.author).toBe('Koval');
    expect(await panel.evaluate(el => el.scrollWidth <= el.clientWidth && el.getBoundingClientRect().right <= innerWidth)).toBe(true);
    await panel.screenshot({path:info.outputPath('byline-choices.png')});
    await page.getByRole('button', {name:'Save book details'}).click();
    await expect.poll(async () => (await read()).metadata.author).toBe('Oleh Koval');
    const books = await (await request.get('/api/books')).json();
    expect(books.find(book => book.id === id).metadata.author).toBe('Oleh Koval');
    expect((await request.post(url + '/export', {data:{format:'both'}})).status()).toBe(202);
    await ready();
    const book = await read();
    expect(book.validation.status).toBe('passed');
    for (const format of ['epub', 'kepub']) {
      const input = await (await request.get(book.exports[format])).body();
      const creator = execFileSync(python, ['-c', `
import io, sys, zipfile
from xml.etree import ElementTree as ET
with zipfile.ZipFile(io.BytesIO(sys.stdin.buffer.read())) as z:
    package = ET.fromstring(z.read('EPUB/package.opf'))
    print(package.find('.//{*}creator').text)
`], {input, encoding:'utf8'}).trim();
      expect(creator).toBe('Oleh Koval');
    }
    expect((await (await request.get(url + '/source')).body()).equals(source)).toBe(true);
  } finally { await request.delete(url); }
});
