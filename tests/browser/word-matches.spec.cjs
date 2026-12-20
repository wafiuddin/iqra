const {test,expect}=require('../../frontend/node_modules/@playwright/test');
const {searchBook}=require('../../frontend/src/bookSearch.ts');
async function matches(text,query,options,skip=0){
  const result=await searchBook([{title:'Words',id:'chapter',blocks:[
    {id:'row',text,source_page:1}]}],query,skip,new AbortController().signal,options);
  return {total:result.total,hits:result.hits.map(({match:m})=>text.slice(m.start,m.end))};
}
const exact={whole:true,caseSensitive:true};

test('short disputed words stay separate from Malay compounds and embedded text',async()=>{
  const text='Ia la La LA laut pelaut la-la LA_la la1 la’s (la) laku.';
  expect((await matches(text,'la')).total).toBeGreaterThan(8);
  expect((await matches(text,'la',{whole:true})).hits).toEqual(['la','La','LA','la']);
  expect((await matches(text,'la',exact)).hits).toEqual(['la','la']);
  expect((await matches(text,'Ia',exact)).hits).toEqual(['Ia']);
  expect((await matches('anak-anak dan anak','anak',exact)).hits).toEqual(['anak']);
});
test('whole phrase offsets include original marks, whitespace and astral characters',async()=>{
  const text='🌙 شَاطِئٌ   جَمِيلٌ وشارع ڤاڬي. شاطئ جميلان 𐐀la.';
  expect((await matches(text,'شاطئ جميل',exact)).hits).toEqual(['شَاطِئٌ   جَمِيلٌ']);
  expect((await matches(text,'la',exact)).hits).toEqual([]);
  expect((await matches(text,'ڤاڬي',exact)).hits).toEqual(['ڤاڬي']);
  expect((await matches(text,'فاڬي',exact)).total).toBe(0);
});
test('filter before pagination and retain original accented characters',async()=>{
  expect(await matches('Laut la lalala '.repeat(44),'la',exact,40)).toEqual({total:44,hits:Array(4).fill('la')});
  expect((await matches('cafe café cafe\u0301','cafe',exact)).hits).toEqual(['cafe']);
  expect((await matches('Été été','Été',exact)).hits).toEqual(['Été']);
});

test('phone filters reset pagination and select the right word in the editor',async({page})=>{
  const text='Laut La lalala la laku. '.repeat(41);
  const book={id:'story',status:'ready',updated_at:'abc',filename:'Story.pdf',
    metadata:{title:'Harbour',language:'id'},settings:{mode:'auto',ocr:'off',start_page:1},
    stats:{pages:1,chapters:1,words:205},warnings:[],exports:{},validation:{status:'not_run'},
    chapters:[{id:'c',title:'Jetty',source_page:1,blocks:[{type:'paragraph',id:'b',source_page:1,text}]}]};
  await page.route('**/api/**',route=>route.fulfill({json:route.request().url().endsWith('/story')?book:[]}));
  await page.setViewportSize({width:320,height:760});
  await page.goto('/#story');
  await page.getByRole('tab',{name:'Edit chapters'}).click();
  await page.getByRole('button',{name:'Find in book'}).click();
  const d=page.getByRole('dialog');
  await d.getByRole('searchbox').fill('la');
  await d.getByRole('button',{name:'Show more'}).click();
  await expect(d.getByRole('status')).toContainText('41–80');
  await d.getByLabel('Whole words').check();
  await expect(d.getByRole('status')).toContainText('1–40 of 82');
  await d.getByLabel('Match case').check();
  await expect(d.getByRole('status')).toContainText('1–40 of 41');
  expect(await d.evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true);
  await d.locator('li button').first().click();
  const field=page.locator('[data-edit-id="b"]');
  await expect(field).toBeFocused();
  expect(await field.evaluate(el=>el.selectionStart)).toBe(text.indexOf(' la ')+1);
  await expect(field).toHaveValue(text);
});
