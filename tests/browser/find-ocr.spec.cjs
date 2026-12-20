const {test,expect} = require('../../frontend/node_modules/@playwright/test');

test('compare repeated OCR words without accepting a correction or changing the source',async({page})=>{
  const saved='وصلنا إلى الشاطى.';
  const book={id:'local',status:'ready',updated_at:'before',filename:'Story.pdf',
    metadata:{title:'The beach',language:'ar'},settings:{mode:'auto',ocr:'auto',start_page:1,cover_page:null},
    validation:{status:'not_run',messages:[]},exports:{},stats:{pages:2,words:6,chapters:2},
    warnings:[{code:'ocr_review',pages:[1,2],message:'Look at the scan.',severity:'info'}],
    chapters:[1,2].map(n=>({id:'c'+n,title:'Chapter '+n,source_page:n,
      blocks:[{id:'b'+n,type:'paragraph',source_page:n,text:n===1?saved:'رأينا الشَّاطِى.'}]}))};
  const changes=[];
  await page.route('**/api/**',route=>{
    const req=route.request(), {pathname}=new URL(req.url());
    if(pathname.includes('/assets/'))return route.fulfill({contentType:'image/svg+xml',body:'<svg xmlns="http://www.w3.org/2000/svg" width="300" height="420"/>'});
    if(pathname.endsWith('/line-review')) return route.fulfill({json:{skipped:0,lines:[
      {number:1,block:'b1',image:'data:image/svg+xml,<svg xmlns="http://www.w3.org/2000/svg"/>',text:saved,
       retry:'وصلنا إلى الشاطئ.',reason:'Check the final hamza'}]}});
    if(req.method()!=='GET')changes.push(req.method());
    return route.fulfill({json:pathname==='/api/books'?[book]:pathname.endsWith('/local')?book:{}});
  });
  await page.setViewportSize({width:360,height:760});
  await page.goto('/#local');
  const button=name=>page.getByRole('button',{name,exact:true});
  await button('Compare PDF').click();
  await button('Check OCR lines').click();
  await button('Use new reading').click();
  await expect(button('Find other uses')).toHaveCount(0);
  await button('Keep saved text').click();
  await button('Find other uses').click();
  await expect(page.getByRole('searchbox')).toHaveValue('الشاطى');
  await expect(page.locator('.book-find mark')).toHaveText(['الشاطى','الشَّاطِى']);
  await page.keyboard.press('Escape');
  const correction=page.getByLabel('Correction',{exact:true});
  await expect(correction).toHaveValue(saved);
  await correction.evaluate(el=>el.setSelectionRange(0,5));
  await button('Find other uses').click();
  await expect(page.getByRole('searchbox')).toHaveValue('وصلنا');
  await page.keyboard.press('Escape');
  await button('Find other uses').click();
  await page.getByRole('button',{name:/PDF p. 2/}).click();
  await expect(page.getByLabel('Source page',{exact:true})).toHaveValue('2');
  await expect.poll(()=>page.evaluate(()=>Array.from(CSS.highlights.get('iqra-passage')||[])[0]?.toString())).toBe('الشَّاطِى');
  expect(changes).toEqual([]);
});
