const {test,expect}=require('../../frontend/node_modules/@playwright/test');

for(const mode of ['same chapter','new chapter','continuation only']) {
  test('prefer the first block starting on the requested source page · '+mode,async({page})=>{
    const toc={id:'toc',title:'Printed contents',source_page:1,blocks:[
      {id:'item',type:'toc-entry',text:'Shore',target_page:3,source_page:1}]};
    const cross={id:'cross',source_page:2,source_end_page:3,text:'The crossing was uneventful. '.repeat(130),type:'paragraph'};
    const marker={id:'target',source_page:3,text:'At the shore',type:'heading',level:2};
    const book={id:'shore',filename:'Book.pdf',status:'ready',updated_at:'1',metadata:{title:'Examples',language:'en'},
      settings:{mode:'auto',ocr:'off',start_page:1},warnings:[],exports:{},validation:{status:'not_run',messages:[]},
      stats:{pages:3,chapters:2,words:600},chapters:[
        toc,{id:'b',title:'River',source_page:2,blocks:mode==='same chapter'?[cross,marker]:[cross]},
        ...mode==='new chapter'?[{id:'c',title:'Shore',source_page:3,blocks:[marker]}]:[]]};
    await page.route('**/api/**',r=>r.fulfill({json:r.request().url().endsWith('/shore')?book:[]}));
    await page.goto('/#shore');
    const anchor=()=>page.evaluate(()=>JSON.parse(localStorage.getItem('iqra-reading-shore'))?.blockId);
    const expected=mode==='continuation only'?'cross':'target';
    for(const width of [1280,360]){
      await page.setViewportSize({width,height:840});
      await page.locator('a.reader-toc-row').click();
      await expect.poll(anchor,{timeout:3000}).toBe(expected);
      const block=page.locator('[data-block-id="'+expected+'"]');
      await expect.poll(()=>block.evaluate(el=>{
        const view=document.querySelector('.ereader-viewport').getBoundingClientRect();
        const start=el.getClientRects()[0];
        return start.x>=view.x-1 && start.x<view.right && start.top>=view.top-1 && start.top<view.bottom;
      })).toBe(true);
      await page.locator('.reader-return').click();
      await expect(page.locator('a.reader-toc-row')).toBeVisible();
    }
  });
}
