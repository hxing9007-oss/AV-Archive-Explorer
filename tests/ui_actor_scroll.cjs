const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');const assert=require('node:assert/strict');
let browser;
(async()=>{
 browser=await chromium.launch({executablePath:process.env.CHROME_EXECUTABLE});const page=await browser.newPage({viewport:{width:1440,height:950}});const errors=[];page.on('pageerror',e=>errors.push(e.message));
 const base=process.env.AV_QA_URL||'http://127.0.0.1:18810';
 await page.goto(base+'/center/actors/1');await page.waitForSelector('#actor-works-browser');const frame=page.frameLocator('#actor-works-browser');await frame.locator('[data-work-card]').first().waitFor();
 await page.waitForFunction(()=>{const e=document.querySelector('#actor-works-browser'),d=e.contentDocument;return d&&e.clientHeight>=d.body.scrollHeight-2;});
 assert.equal(await frame.locator('html').evaluate(e=>getComputedStyle(e).overflowY),'hidden');
 const initialHeight=await page.locator('#actor-works-browser').evaluate(e=>e.clientHeight);
 await page.locator('#actor-works-browser').scrollIntoViewIfNeeded();await page.mouse.move(700,700);const start=await page.evaluate(()=>scrollY);await page.mouse.wheel(0,400);await page.waitForTimeout(250);assert.ok(await page.evaluate(()=>scrollY)>start,'wheel over works scrolls the outer page');
 assert.equal(await frame.locator('html').evaluate(()=>scrollY),0,'embedded document must not scroll independently');
 await frame.locator('#work-query').fill('DEMO-001');await page.waitForTimeout(700);
 await page.waitForFunction(height=>document.querySelector('#actor-works-browser').clientHeight<height,initialHeight);
 assert.ok(await frame.locator('#pagination').isHidden(),'pagination can collapse without extra blank space');
 await frame.locator('#work-query').fill('');await frame.locator('[data-work-card]').nth(10).waitFor();
 await page.locator('#studio-view-toggle').click();await page.waitForTimeout(500);
 await page.waitForFunction(()=>{const e=document.querySelector('#actor-works-browser');return e.clientHeight>=e.contentDocument.body.scrollHeight-2;});
 // Metadata is neutral test data. Verify both languages remain visible.
 await page.goto(base+'/center/actors/2');await page.waitForSelector('#actor-works-browser');await frame.locator('[data-work-card]').waitFor();
 assert.match(await frame.locator('.card-title').textContent(),/旅途记录/);assert.match(await frame.locator('.card-subtitle').textContent(),/旅の記録/);
 await page.goto(base+'/works/DEMO-100');await page.waitForSelector('#detail-content[data-detail-ready=true]');assert.match(await page.locator('#detail-title').textContent(),/旅途记录/);assert.match(await page.locator('#detail-title-ja').textContent(),/旅の記録/);
 assert.match(await page.locator('#detail-genres').textContent(),/纪录片[\s\S]*ドキュメンタリー/);
 await page.setViewportSize({width:390,height:844});await page.goto(base+'/center/actors/1');await frame.locator('[data-work-card]').first().waitFor();
 await page.waitForFunction(()=>{const e=document.querySelector('#actor-works-browser');return e.clientHeight>=e.contentDocument.body.scrollHeight-2;});
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 if(process.env.AV_QA_OUTPUT)await page.screenshot({path:process.env.AV_QA_OUTPUT+'/single-scroll.png'});
 assert.deepEqual(errors,[]);console.log(JSON.stringify({singleOuterScroll:true,wheelForwarding:true,filterShrinksHeight:true,imageModeResizes:true,bilingualCards:true,bilingualDetail:true,mobile:true,pageErrors:errors}));await browser.close();
})().catch(async e=>{console.error(e);await browser?.close();process.exitCode=1;});
