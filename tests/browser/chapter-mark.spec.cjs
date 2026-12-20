const { test, expect } = require('../../frontend/node_modules/@playwright/test')
const { execFileSync } = require('node:child_process')
const path = require('node:path')

test('chapter artwork shares the opening screen with the heading and prose', async ({page, request}) => {
  const source = execFileSync(path.resolve(__dirname,'../../.venv/bin/python'), ['-c', `
import pymupdf as f, sys
doc=f.open()
page=doc.new_page(width=400, height=600)
art=f.open()
drawing=art.new_page(width=80, height=80)
drawing.insert_text((28,51), '3', fontsize=32)
page.insert_image(f.Rect(160,36,240,116),pixmap=drawing.get_pixmap())
page.insert_text((125,165), 'Under the Sky', fontsize=22)
page.insert_textbox(f.Rect(40,200,360,500), 'The sun was setting near the far hills. '*11, fontsize=12)
doc.set_toc([[1,'3 | Under the Sky',1]])
sys.stdout.buffer.write(doc.tobytes())
`])
  const response = await request.post('/api/books', {multipart:{
    file:{name:'night.pdf', mimeType:'application/pdf',buffer:source},
    settings:JSON.stringify({cover_page:null})
  }})
  expect(response.status()).toBe(202)
  const {id}=await response.json()
  const url='/api/books/'+id
  try {
    await expect.poll(async()=> (await (await request.get(url)).json()).status,{timeout:60000}).toBe('ready')
    const book=await (await request.get(url)).json()
    expect(book.chapters[0].blocks[0].image_role).toBe('chapter-mark')
    expect((await request.put(url,{data:{chapters:book.chapters}})).ok()).toBeTruthy()
    await page.goto('/#'+id)
    for(const width of [1280,350]) {
      await page.setViewportSize({width,height:820})
      await expect(page.locator('.ereader-content .chapter-mark img')).toBeVisible()
      await expect(page.locator('.ereader-content [data-block-id^="title-"]')).toHaveCount(0)
      await expect(page.locator('.ereader-content h1')).toHaveText("Under the Sky")
      await expect.poll(()=>page.locator('.ereader-viewport').evaluate(el=>{
        const bounds=el.getBoundingClientRect()
        const [art,heading,para]=['figure img','h1','p'].map(s=>el.querySelector(s)?.getClientRects()[0])
        return !!(art?.height && heading && para && art.height < bounds.height*.25 &&
          art.top>=bounds.top-1 && art.bottom<=heading.top && heading.bottom<=para.top &&
          para.top<bounds.bottom && [art,heading,para].every(r=>r.left>=bounds.left-1 && r.right<=bounds.right+1))
      })).toBe(true)
    }
  } finally { await request.delete(url) }
})
