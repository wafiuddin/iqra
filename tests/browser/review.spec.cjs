const { test, expect } = require('../../frontend/node_modules/@playwright/test');

test('review covers every selected page, groups overlaps, and resumes by revision without writes', async ({page}) => {
  const pages = Array.from({length:35}, (_,i) => i+5);
  const book = {
    id:'review', status:'ready', filename:'test.pdf', updated_at:'2026-01-01',
    metadata:{title:'A rainy day',language:'ar',author:'Iqra Studio'},
    settings:{start_page:5,end_page:39,cover_page:null,alignment:'left',paragraph_spacing:'indented'},
    stats:{pages:35,total_pages:45,words:600,chapters:1},
    exports:{epub:'/api/books/review/download/epub'},validation:{status:'passed',messages:[]},
    chapters:[{id:'chapter1',source_page:5,title:'Rain',blocks:pages.map(n=>({
      id:'c'+n,source_page:n,text:'القراءة في المساء '+n,type:'paragraph'
    }))}],
    warnings:[
      {severity:'warning',pages:[4,...pages,40],code:'ocr_review',message:'Check punctuation.'},
      {severity:'warning',pages:[7,10,18,39],code:'columns',message:'Check the columns.'},
      {severity:'warning',pages:[39],code:'ocr_failed',message:'Recognition failed.'},
      {severity:'info',pages:[],code:'general',message:'This note covers the whole book.'},
    ],
  };
  const writes=[];
  await page.route('**/api/**',route=>{
    if(route.request().method()!=='GET')writes.push(route.request().method());
    const path=new URL(route.request().url()).pathname;
    if(path.includes('/assets/')) return route.fulfill({contentType:'image/svg+xml',body:'<svg xmlns="http://www.w3.org/2000/svg" width="100" height="160"/>'});
    return route.fulfill({json:path.endsWith('/books')?[]:path.endsWith('/review')?book:{}});
  });
  const button=name=>page.getByRole('button',{name,exact:true});
  const source=page.getByLabel('Source page',{exact:true});
  const select=page.getByLabel('Review page',{exact:true});
  await page.goto('/#review');
  await button('Start review').click();
  await expect(source).toHaveValue('39');
  await expect(page.locator('.iqra-reader')).toHaveAttribute('data-reading-direction','rtl');
  await expect(page.locator('.review p')).toHaveText(['This note covers the whole book.','Recognition failed.','Check the columns.','Check punctuation.']);
  expect(await select.locator('optgroup option').evaluateAll(options=>options.map(o=>+o.value).sort((a,b)=>a-b))).toEqual(pages);
  await button('Mark reviewed').click();
  await expect(source).toHaveValue('7');
  await button('Next issue').click();
  await expect(source).toHaveValue('10');
  await button('Undo review').click();
  await expect(source).toHaveValue('39');
  await button('Mark reviewed').click();
  await select.selectOption('36');
  await expect(source).toHaveValue('36');
  await page.setViewportSize({width:320,height:740});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth)).toBeLessThanOrEqual(1);
  book.updated_at='2026-02-01';
  await page.reload();
  await button('Resume review').click();
  await expect(source).toHaveValue('7');
  await select.selectOption('39');
  await expect(button('Reopen page')).toBeVisible();
  book.extraction_revision='fresh';
  await page.reload();
  await button('Start review').click();
  await expect(source).toHaveValue('39');
  book.warnings=book.warnings.slice(0,1);
  await page.reload();
  await button('Conversion notes').click();
  await expect(button('Start review')).toHaveCount(0);
  await expect(select.locator('optgroup option')).toHaveCount(35);
  expect(writes).toEqual([]);
});
