const {test, expect} = require('../../frontend/node_modules/@playwright/test');

test('preview both downloads at phone width then return to the current reader position', async ({page, request}) => {
  const created = await (await request.post('/api/demo?sample=moon')).json();
  const endpoint = '/api/books/' + created.id;
  const read = async () => (await request.get(endpoint)).json();
  try {
    await expect.poll(async () => (await read()).status, {timeout: 60000}).toBe('ready');
    const before = await read();
    const projectIds = async () => (await (await request.get('/api/books')).json()).map(book => book.id).sort();
    const projects = await projectIds();
    await page.setViewportSize({width: 360, height: 780});
    await page.goto('/#' + created.id);
    await page.locator('.chapter-list button').nth(2).click();
    const position = page.getByTestId('reader-page-position');
    await expect(position).toContainText('Page');
    const label = await position.innerText();
    const renders = [];
    page.on('request', req => {
      if (req.url().endsWith(endpoint + '/screen')) renders.push(req.postDataJSON());
    });
    await page.getByRole('button', {name:'File preview'}).click();
    const dialog = page.getByRole('dialog');
    await expect(dialog.locator('.file-frame img')).toBeVisible();
    expect(renders).toHaveLength(1);
    await dialog.getByLabel('Preview format').selectOption('kepub');
    await expect(dialog.getByRole('img', {name:/KEPUB screen/})).toBeVisible();
    await dialog.getByLabel('Screen size').selectOption('large');
    await dialog.getByLabel('Larger type').check();
    await expect(dialog.locator('.file-frame img')).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    // Close while MuPDF still owns the book lock, then immediately reopen.
    const previous = page.waitForRequest(req => req.url().endsWith(endpoint + '/screen') && req.postDataJSON().screen);
    await dialog.getByLabel('Previous file screen').click();
    await previous;
    expect(renders).toHaveLength(5);
    await page.keyboard.press('Escape');
    await expect(position).toHaveText(label);
    await page.getByRole('button', {name:'File preview'}).click();
    await expect(dialog.locator('.file-frame img')).toBeVisible();
    expect(renders).toHaveLength(6);
    expect(renders[5]).toEqual(renders[0]);
    await page.keyboard.press('Escape');
    await expect(position).toHaveText(label);
    expect(await projectIds()).toEqual(projects);
    expect((await read()).updated_at).toBe(before.updated_at);
    await page.getByRole('tab', {name:'Book details'}).click();
    await page.getByLabel('Book title',{exact:true}).fill('Unsaved local edit');
    await page.getByRole('tab', {name:'Reading preview'}).click();
    await expect(page.getByRole('button',{name:'File preview'})).toBeDisabled();
  } finally { await request.delete(endpoint); }
});

test('links in both saved files take the reader to a later note and back', async ({page, request}) => {
  const created = await (await request.post('/api/demo?sample=moon')).json();
  const endpoint = '/api/books/' + created.id;
  const read = async () => (await request.get(endpoint)).json();
  try {
    await expect.poll(async () => (await read()).status, {timeout: 60000}).toBe('ready');
    const chapters = [{id:'logbook', title:'Logbook', source_page:2, blocks:[
      {id:'reference', type:'paragraph', source_page:2, text:'Beacon1',
        runs:[{text:'Beacon'}, {text:'1', superscript:true, note_id:'note-2-1'}]},
      ...Array.from({length:12}, (_, i) => ({id:'text-' + i, type:'paragraph', source_page:2,
        text:'The lights by the river beckoned us home to the harbour. '.repeat(4).trim()})),
      {id:'note-2-1', type:'footnote', source_page:2, text:'1 Charted on Tuesday.'},
    ]}];
    expect((await request.put(endpoint, {data:{chapters}})).ok()).toBe(true);
    expect((await request.post(endpoint + '/export', {data:{format:'both'}})).ok()).toBe(true);
    await expect.poll(async () => (await read()).status, {timeout: 60000}).toBe('ready');
    const saved = await read();
    await page.setViewportSize({width:360, height:780});
    await page.goto('/#' + created.id);
    await page.getByRole('button', {name:'File preview'}).click();
    const dialog = page.getByRole('dialog');
    const link = dialog.getByRole('button', {name:/Link to screen/});
    for (const format of ['EPUB', 'KEPUB']) {
      if (format === 'KEPUB') await dialog.getByLabel('Preview format').selectOption('kepub');
      const frame = dialog.getByRole('img', {name:new RegExp('^' + format + ' screen ')});
      await expect(frame).toBeVisible();
      const start = (await frame.getAttribute('alt')).split(' ').pop();
      const destination = (await link.getAttribute('aria-label')).split(' ').pop();
      expect(Number(destination)).toBeGreaterThan(Number(start));
      await link.click();
      await expect(frame).toHaveAttribute('alt', format + ' screen ' + destination);
      await expect(link).toHaveAccessibleName('Link to screen ' + start);
      await link.click();
      await expect(frame).toHaveAttribute('alt', format + ' screen ' + start);
      await link.click();
      await expect(frame).toHaveAttribute('alt', format + ' screen ' + destination);
      await dialog.getByRole('button', {name:'Return'}).click();
      await expect(frame).toHaveAttribute('alt', format + ' screen ' + start);
    }
    expect(await read()).toEqual(saved);
  } finally { await request.delete(endpoint); }
});

test('after following a note, compare layouts at the same end of the saved chapter',async({page,request})=>{
  const created=await (await request.post('/api/demo?sample=moon')).json();
  const endpoint='/api/books/'+created.id;
  const read=async()=>(await request.get(endpoint)).json();
  try{
    await expect.poll(async()=>(await read()).status,{timeout:60000}).toBe('ready');
    const chapters=[{id:'log',title:'Voyage',source_page:2,blocks:[
      {id:'reference',type:'paragraph',source_page:2,text:'Beacon1',
        runs:[{text:'Beacon'},{text:'1',superscript:true,note_id:'note-2-1'}]},
      ...Array.from({length:12},(_,i)=>({id:'p-'+i,type:'paragraph',source_page:2,
        text:'They watched the lights and crossed the bay. '.repeat(5).trim()})),
      {id:'note-2-1',type:'footnote',source_page:2,text:'1 Late in the afternoon.'},
    ]}];
    expect((await request.put(endpoint,{data:{chapters}})).ok()).toBe(true);
    expect((await request.post(endpoint+'/export',{data:{format:'both'}})).ok()).toBe(true);
    await expect.poll(async()=>(await read()).status,{timeout:60000}).toBe('ready');
    const saved=await read();
    await page.goto('/#'+created.id);
    await page.getByRole('button',{name:'File preview'}).click();
    const d=page.getByRole('dialog');
    const frame=d.locator('.file-frame img');
    await d.getByRole('button',{name:/Link to screen/}).click();
    const final=d.getByLabel('Next file screen');
    const verify=async format=>{
      await expect(frame).toHaveAccessibleName(new RegExp('^'+format+' screen'));
      await expect(final).toBeDisabled();
      await expect(d.getByRole('button',{name:/Link to screen/})).toHaveCount(1);
    };
    await verify('EPUB');
    const original=await frame.getAttribute('src');
    await d.getByLabel('Preview format').selectOption('kepub');
    await verify('KEPUB');
    await expect(d.getByRole('button',{name:'Return'})).toHaveCount(0);
    await d.getByLabel('Screen size').selectOption('large');
    await verify('KEPUB');
    await d.getByLabel('Larger type').check();
    await verify('KEPUB');
    await d.getByLabel('Larger type').uncheck();
    await d.getByLabel('Screen size').selectOption('compact');
    await d.getByLabel('Preview format').selectOption('epub');
    await verify('EPUB');
    expect(await frame.getAttribute('src')).toBe(original);
    await page.keyboard.press('Escape');
    expect(await read()).toEqual(saved);
  }finally{await request.delete(endpoint);}
});

test('return from a note through its chapter to printed contents in both saved files',async({page,request})=>{
  const created=await (await request.post('/api/demo?sample=moon')).json();
  const url='/api/books/'+created.id;
  const read=async()=>(await request.get(url)).json();
  try{
    await expect.poll(async()=>(await read()).status,{timeout:60000}).toBe('ready');
    const chapters=[
      {id:'map',title:'Contents',source_page:2,blocks:[
        {id:'crossing',type:'toc-entry',text:'Crossing',source_page:2,target_page:3,page_label:'12'}]},
      {id:'cross',title:'Crossing',source_page:3,blocks:[
        {id:'light',type:'paragraph',source_page:3,text:'Beacon1',
          runs:[{text:'Beacon'},{text:'1',superscript:true,note_id:'note-3-1'}]},
        ...Array.from({length:10},(_,i)=>({id:'t-'+i,type:'paragraph',source_page:3,
          text:'The moon lit the vessel. '.repeat(8).trim()})),
        {id:'note-3-1',type:'footnote',source_page:3,text:'1 Near the old port.'},
      ]}];
    expect((await request.put(url,{data:{chapters}})).ok()).toBe(true);
    expect((await request.post(url+'/export',{data:{format:'both'}})).ok()).toBe(true);
    await expect.poll(async()=>(await read()).status,{timeout:60000}).toBe('ready');
    const saved=await read();
    await page.goto('/#'+created.id);
    await page.getByRole('button',{name:'File preview'}).click();
    const d=page.getByRole('dialog');
    const frame=d.locator('.file-frame img');
    const link=d.getByRole('button',{name:/Link to screen/}).first();
    const back=d.getByRole('button',{name:'Return'});
    for(const format of ['EPUB','KEPUB']){
      if(format==='KEPUB') await d.getByLabel('Preview format').selectOption('kepub');
      await expect(frame).toHaveAccessibleName(new RegExp('^'+format+' screen '));
      const start=await frame.getAttribute('alt');
      const jump=async()=>{
        const dest=format+' screen '+(await link.getAttribute('aria-label')).split(' ').pop();
        await link.click();
        await expect(frame).toHaveAttribute('alt',dest);
        return dest;
      };
      const chapter=await jump();
      const note=await jump();
      expect(new Set([start,chapter,note]).size).toBe(3);
      if(format==='EPUB') await back.click();
      else expect(await jump()).toBe(chapter);
      await expect(frame).toHaveAttribute('alt',chapter);
      await back.click();
      await expect(frame).toHaveAttribute('alt',start);
      await expect(back).toHaveCount(0);
    }
    expect(await read()).toEqual(saved);
  }finally{await request.delete(url);}
});
