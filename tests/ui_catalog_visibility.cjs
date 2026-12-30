const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright'),assert=require('node:assert/strict');let browser;
(async()=>{
 browser=await chromium.launch({executablePath:process.env.CHROME_EXECUTABLE});const p=await browser.newPage({viewport:{width:1440,height:950}}),errors=[];p.on('pageerror',e=>errors.push(e.message));
 await p.goto(process.env.AV_QA_URL||'http://127.0.0.1:18811/center/actors/1');await p.locator('#workspace-scan').click();await p.locator('#catalog-filters').waitFor();
 assert.equal(await p.locator('[data-catalog-code="MIDE-975"]').count(),1);assert.equal(await p.locator('[data-catalog-code="MIDE-974"]').count(),0);
 await p.locator('[data-catalog-status="added"]').click();assert.equal(await p.locator('[data-catalog-code]:disabled').count(),2);assert.equal(await p.locator('.catalog-detail-link').count(),2);
 await p.locator('#catalog-filters [name=q]').fill('mide974');await p.locator('#catalog-filters button').first().click();
 assert.equal(await p.locator('[data-catalog-code]').count(),1);assert.ok(await p.locator('[data-catalog-code="MIDE-974"]').isDisabled());assert.match(await p.locator('.catalog-review-row').innerText(),/已在本演员作品中/);
 await p.locator('.catalog-detail-link').click();await p.locator('#detail-content[data-detail-ready=true]').waitFor();assert.equal(await p.locator('#detail-code').textContent(),'MIDE-974');
 await p.goto('http://127.0.0.1:18811/center/actors/1');await p.locator('#workspace-scan').click();await p.locator('#catalog-filters').waitFor();
 let calls=0;p.on('request',r=>{if(r.url().includes('/catalog-previews/'))calls++;});await p.locator('#catalog-select-all').click();assert.equal(await p.locator('[data-catalog-code]:checked').count(),1);await p.locator('#catalog-clear').click();assert.equal(await p.locator('[data-catalog-code]:checked').count(),0);assert.equal(calls,0);
 await p.setViewportSize({width:390,height:844});await p.locator('[data-catalog-status="all"]').click();assert.equal(await p.locator('[data-catalog-code]').count(),3);assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 if(process.env.AV_QA_OUTPUT)await p.screenshot({path:process.env.AV_QA_OUTPUT+'/catalog.png'});
 assert.deepEqual(errors,[]);console.log(JSON.stringify({missingAddedAll:true,exactCodeFindsExisting:true,existingDisabled:true,detailsLink:true,noSelectionRequests:true,mobile:true,pageErrors:errors}));await browser.close();
})().catch(async e=>{console.error(e);await browser?.close();process.exitCode=1;});
