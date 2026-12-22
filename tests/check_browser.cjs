/** Real Chromium tests against an independent copy of the demo in a temporary directory. */
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const sandbox=fs.mkdtempSync(path.join(os.tmpdir(),'studio-clean-'));
for (const name of ['studio','start_studio.py']) fs.cpSync(path.resolve(name),path.join(sandbox,name),
    {recursive:true,filter:f=>!f.includes('__pycache__')});
assert.deepEqual(fs.readdirSync(sandbox).sort(),['start_studio.py','studio']);
let server, browser, url;
async function boot(port=0){
  server=spawn('python3',['-B','start_studio.py','--port',String(port)],
    {cwd:sandbox,env:{PATH:process.env.PATH},stdio:['ignore','pipe','inherit']});
  const ready=await Promise.race([once(server.stdout,'data'),once(server,'exit').then(()=>{throw Error('Startup failed')})]);
  url=String(ready[0]).match(/http:\/\/localhost:\d+\//)[0];
}
async function stop(){
  if(server&&server.exitCode===null&&!server.signalCode){server.kill();await once(server,'exit')}
}
(async()=>{
  await boot();
  browser=await chromium.launch({executablePath:process.env.CHROMIUM});
  const context=await browser.newContext({viewport:{width:1366,height:768}});
  const errors=[];
  context.on('page',p=>{
    p.setDefaultTimeout(6000);p.on('pageerror',e=>{errors.push(e.message);console.error(e)});
  });
  const page=await context.newPage();
  const state=async()=>await (await page.request.get(url+'api/state')).json();
  const loaded=(p,g)=>p.waitForFunction(g=>document.querySelector('#jump').value===g&&
    document.querySelectorAll('.loading:not(:empty)').length===0&&document.querySelector('#message').textContent,g);
  const waitRev=async n=>page.waitForFunction(n=>document.querySelector('#saved').textContent==='Saved · r'+n,n);
  const press=key=>page.keyboard.press(key);
  const click=sel=>page.click(sel);
  const camera=(label,p=page)=>p.locator('#cList [role=option]').filter({hasText:label}).first().click();
  const echo=label=>page.locator('#rList [role=option]').filter({hasText:label}).first().click();
  const draw=async(sel,x,y,w,h)=>{
    const b=await page.locator(sel).boundingBox();
    const cx=b.x+b.width/2+x,cy=b.y+b.height/2+y;
    await page.mouse.move(cx,cy);await page.mouse.down();await page.mouse.move(cx+w,cy+h,{steps:5});await page.mouse.up();
  };
  await page.goto(url);await loaded(page,'0031');
  const snapshot=(await state()).snapshot;
  for (const p of ['.env','studio/store.py','api/../data','image/'+snapshot+'/radar/9999','image/'+snapshot+'/radar/0031.png','export/../index.py']){
    assert.equal((await page.request.get(url+p)).status(),404);
  }
  assert.equal((await page.request.post(url+'api/edit',{headers:{Origin:'https://invalid.invalid'},data:{}})).status(),403);
  const roundtrip=await page.evaluate(async()=>{
    const {Viewer}=await import('/viewer.js');
    const v=Object.create(Viewer.prototype);
    v.c=document.querySelector('#cam');v.im={width:1920,height:1080};
    v.x=836;v.y=495;v.z=1;v.paint=()=>{};
    const point=[170.1234,79.8921];
    let worst=0;
    for(const multiplier of [1,3.8,4,0.3,12,0.1]){
      const pivot=v.source(...point);
      v.zoom(multiplier,...point);
      const screen=v.screen([951.65,521.1,14.05,29.3]);
      const result=v.source(screen[0]+screen[2],screen[1]+screen[3]);
      worst=Math.max(worst,...v.source(...point).map((n,i)=>Math.abs(n-pivot[i])),
        Math.abs(result[0]-965.7),Math.abs(result[1]-550.4));
    }
    return worst;
  });
  assert(roundtrip<1e-8);
  console.log('PASS zoom round trip, maximum error (px)',roundtrip);
  const surface=await page.locator('#cam').boundingBox();
  const scale=Math.min(surface.width/1280,surface.height/720);
  await page.mouse.click(surface.x+surface.width/2+(420-640)*scale,surface.y+surface.height/2+(350-360)*scale);
  assert.match(await page.innerText('#camInfo'),/boat-0031/);
  await press('Escape');
  await click('#cam');await press('Control+a');await press('Space');
  assert.match(await page.innerText('#message'),/0 confirmed/);
  assert.equal((await state()).revision,0);await press('Escape');
  await camera(/^boat/);await echo(/simulation-boat/);await press('Space');
  assert.equal((await state()).revision,0);
  await click('#link');await waitRev(1);
  await camera(/sailboat/);await echo(/simulation-sailboat/);await click('#link');await waitRev(2);
  await page.selectOption('#filter','boat');await press('Control+a');await press('Space');await waitRev(3);
  assert.equal((await state()).state.obs['0031|sailboat-0031'].status,'PENDING');
  await press('Control+z');await waitRev(4);
  await page.selectOption('#filter','all');await press('Control+a');await press('Space');await waitRev(5);
  const matched=async()=>Object.values((await state()).state.obs).filter(o=>o.status==='MATCHED').length;
  assert.equal(await matched(),2);
  await press('Control+z');await waitRev(6);assert.equal(await matched(),0);
  await press('Control+Shift+z');await waitRev(7);assert.equal(await matched(),2);
  console.log('PASS isolated startup, restricted routes, filter, explicit adoption, batch undo/redo');
  await camera(/#001/);await press('g');
  const zoom=await page.innerText('#camera .zoom');
  await press('k');await loaded(page,'0032');
  await press('n');await press('Space');await press('Delete');assert.equal((await state()).revision,7);
  assert.equal(await page.isDisabled('#camDraw'),true);
  await click('#strip button:last-child');await loaded(page,'0061');assert(await page.isDisabled('#ahead'));
  await click('#strip button:first-child');await loaded(page,'0001');assert(await page.isDisabled('#back'));
  await press('Escape');await loaded(page,'0031');assert.equal(await page.innerText('#camera .zoom'),zoom);
  assert.match(await page.innerText('#camInfo'),/#001/);await press('0');
  await click('#note');await page.fill('#text','Vessel near buoy · 42°');await press('Space');await press('Control+Space');
  assert.equal(await page.inputValue('#jump'),'0031');await click('#saveNote');await waitRev(8);
  assert.equal((await state()).state.obs['0031|boat-0031'].notes.trim(),'Vessel near buoy · 42°');
  await page.evaluate(()=>{
    for(const opts of [{isComposing:true},{keyCode:229},{repeat:true}]){
      document.querySelector('#cam').dispatchEvent(new KeyboardEvent('keydown',{code:'KeyN',bubbles:true,...opts}));
    }
  });
  await click('#jump');await press('Control+a');await press('Space');await page.fill('#jump','0031');await press('Enter');
  await page.waitForTimeout(120);assert.equal(await page.inputValue('#jump'),'0031');
  await click('#help');await page.locator('#map button').filter({hasText:/^K$/}).click();await press('t');
  await click('#close');await press('t');await loaded(page,'0032');await press('Escape');await loaded(page,'0031');
  console.log('PASS preview bounds, view restoration, remapping, text, IME and repeat guards');
  await press('Control+Space');await loaded(page,'0032');await camera(/^boat/);
  await page.selectOption('#target','001');await click('#reuse');await waitRev(9);
  assert.equal((await state()).state.obs['0032|boat-0032'].target,'001');
  await press('r');await draw('#rad',-50,-50,20,18);await waitRev(10);
  let broken=true;
  await page.route('**/api/edit',async route=>{
    if(route.request().postDataJSON().op==='batch_confirm'){
      await new Promise(resolve=>setTimeout(resolve,200));
      if(broken)return route.fulfill({status:503,json:{error:'Injected save failure'}});
    }
    await route.continue();
  });
  await press('Space');await press('Control+Space');await press('Control+Space');await page.waitForSelector('#draft:not([hidden])');
  assert.equal(await page.inputValue('#jump'),'0032');assert.equal((await state()).revision,10);
  await page.reload();await loaded(page,'0032');assert(await page.isVisible('#draft'));
  broken=false;await click('#retry');await waitRev(11);
  await press('Control+z');await waitRev(12);
  await camera(/#001/);await press('Space');await press('Control+Space');await press('Control+Space');
  await loaded(page,'0033');await page.waitForTimeout(180);assert.equal(await page.inputValue('#jump'),'0033');
  assert.equal(await matched(),3);
  await page.unroute('**/api/edit');
  console.log('PASS cross-frame ID, delayed success, failed save, recovered draft, one queued advance');
  await press('c');await draw('#cam',-90,-10,52,22);await waitRev(14);
  await click('#edit');await page.selectOption('#cls','ship');await waitRev(15);
  assert.equal(Object.values((await state()).state.camera)[0].cls,'ship');
  await click('#edit');await draw('#cam',-67,1,7,9);await waitRev(16);
  await click('#select');await press('r');await draw('#rad',4,30,17,14);await waitRev(17);
  await click('#group');await draw('#rad',34,32,14,16);await waitRev(18);
  await press('Space');await waitRev(19);
  assert.equal(await matched(),4);await click('#separate');await waitRev(20);assert.equal(await matched(),3);
  await click('#unlink');await waitRev(21);
  assert.equal(Object.values((await state()).state.obs).filter(o=>o.status==='RADAR_ONLY').length,2);
  await press('p');await loaded(page,'0032');
  const other=await context.newPage();await other.goto(url);await loaded(other,'0032');
  await camera(/#001/);await press('u');await waitRev(22);
  await camera(/sailboat/,other);await other.keyboard.press('u');await other.waitForSelector('#draft:not([hidden])');
  await other.keyboard.press('Control+Space');assert.equal(await other.inputValue('#jump'),'0032');
  assert.equal((await state()).revision,22);
  await other.close();await page.close();
  const port=new URL(url).port;await stop();await boot(port);
  const reopened=await context.newPage();await reopened.goto(url);await loaded(reopened,'0032');
  assert(await reopened.isVisible('#draft'));
  reopened.once('dialog',d=>d.accept());await reopened.click('#retry');
  await reopened.waitForFunction(()=>document.querySelector('#saved').textContent==='Saved · r23');
  const saved=await (await reopened.request.get(url+'export/annotation_backup.json')).json();
  assert.equal(saved.state.obs['0032|sailboat-0032'].status,'UNCERTAIN');
  assert.equal(saved.state.obs['0032|boat-0032'].status,'UNCERTAIN');
  await reopened.click('#export');
  const download=reopened.waitForEvent('download');
  await reopened.click('a[href="/export/annotation_backup.json"]');
  const backupPath=await (await download).path();
  await reopened.click('#close');
  await camera(/sailboat/,reopened);
  await reopened.selectOption('#decision','REJECTED');
  await reopened.waitForFunction(()=>document.querySelector('#saved').textContent==='Saved · r24');
  await reopened.click('#export');
  reopened.once('dialog',d=>d.accept());
  await reopened.setInputFiles('#restore',backupPath);
  await reopened.waitForFunction(()=>document.querySelector('#saved').textContent==='Saved · r25');
  const restored=await (await reopened.request.get(url+'api/state')).json();
  assert.equal(restored.state.obs['0032|sailboat-0032'].status,'UNCERTAIN');
  console.log('PASS browser JSON download and restore');
  await camera(/sailboat/,reopened);
  await reopened.click('#cut');await reopened.selectOption('#axis','y');
  await reopened.fill('#fraction','45');await reopened.click('#applyCut');
  await reopened.waitForFunction(()=>document.querySelector('#saved').textContent==='Saved · r26');
  const cut=await (await reopened.request.get(url+'api/state')).json();
  assert.equal(cut.state.obs['0032|sailboat-0032'].status,'PENDING');
  assert.equal(await reopened.locator('#cList [role=option]').count(),4);
  console.log('PASS explicit split and pending review');
  assert.deepEqual(errors,[]);
  console.log('PASS draw/edit, group, split, unlink, two tabs, server restart, explicit conflict recovery');
})().catch(e=>{console.error(e);process.exitCode=1}).finally(async()=>{
  if(browser)await browser.close();await stop();
  fs.rmSync(sandbox,{recursive:true,force:true});
});
