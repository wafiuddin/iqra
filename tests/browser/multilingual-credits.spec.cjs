const {test,expect} = require('../../frontend/node_modules/@playwright/test');
const {execFileSync} = require('node:child_process');
const path = require('node:path');

for (const [language,title,author] of [
  ['ms','Kisah Laut Biru','Aisyah binti Musa'],
  ['id','Langit di Atas Kota','Dewi Lestari'],
]) test('find the full title page behind a publisher credit · ' + language, async ({page,request},info) => {
  const cwd = path.resolve(__dirname,'../..');
  const buffer = execFileSync(path.join(cwd,'.venv/bin/python'), ['-c',
    "import sys;sys.path.insert(0,'tests');from test_multilingual_credits import credit_pdf;sys.stdout.buffer.write(credit_pdf(sys.argv[1]))",
    language], {cwd});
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
    await page.locator('.reader-stage').screenshot({path:info.outputPath(language+'.png')});
    await page.setViewportSize({width:360,height:780});
    await page.getByRole('tab',{name:'Book details'}).click();
    await expect(page.getByLabel('Author',{exact:true})).toHaveValue(author);
    await expect(page.getByLabel('Book title',{exact:true})).toHaveValue(title);
    expect(await read()).toEqual(book);
    expect(await (await request.get(url+'/source')).body()).toEqual(buffer);
  } finally { await request.delete(url); }
});
