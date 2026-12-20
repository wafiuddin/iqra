// Check the generated gallery directly from disk with network access disabled.
const assert = require('node:assert/strict');
const {statSync} = require('node:fs');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const {chromium} = require('../frontend/node_modules/playwright');
const {use} = require('../playwright.config.cjs');

async function check(directory) {
  const browser = await chromium.launch(use.launchOptions);
  try {
    const page = await browser.newPage({offline:true, viewport:{width:1250,height:1040}});
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    page.on('console', message => { if (message.type() === 'error') errors.push(message.text()); });
    page.on('request', request => {
      if (!request.url().startsWith('file:')) errors.push('External request attempted');
    });
    await page.goto(pathToFileURL(path.resolve(directory,'index.html')).href);
    const select = page.getByRole('combobox');
    const panels = await page.getByRole('article').all();
    assert.equal(panels.length,2);
    const count = await select.locator('option').count();
    assert.equal(count,11);

    async function verify() {
      await page.evaluate(async () => {
        await Promise.all([...document.images].map(img => img.decode()));
        for (const element of [document.documentElement,...document.querySelectorAll('article')]) {
          if (element.scrollWidth > element.clientWidth + 1) throw Error('Horizontal overflow');
        }
      });
    }

    let views = 0;
    for (let example=0; example<count; example++) {
      await select.selectOption(String(example));
      for (const format of ['EPUB','KEPUB']) {
        const toggle = page.getByRole('button',{name:format,exact:true});
        await toggle.click();
        assert.equal(await toggle.getAttribute('aria-pressed'),'true');
        await verify();
        for (const link of await page.locator('a').all()) {
          assert(statSync(path.join(directory,await link.getAttribute('href'))).size > 64);
        }
        for (const panel of panels) {
          const [back,next] = await panel.getByRole('button').all();
          let steps = 0;
          while (await back.isEnabled()) {
            assert(++steps < 100,'Previous did not reach the first screen');
            await back.click();
          }
          do {
            await verify();
            views++;
            if (!await next.isEnabled()) break;
            assert(++steps < 200,'Next did not reach the last screen');
            await next.click();
          } while (true);
        }
        await page.setViewportSize({width:320,height:740});
        await verify();
        await page.setViewportSize({width:1250,height:1040});
      }
    }
    assert.deepEqual(errors,[]);
    console.log(`${count} examples, ${views} screen views, both formats at 320 and 1250 px. No external requests.`);
  } finally { await browser.close(); }
}

if (!process.argv[2]) throw Error('Supply the directory produced by check_proof_books.py');
check(process.argv[2]).catch(error => { console.error(error); process.exitCode = 1; });
