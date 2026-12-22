// Read-only rendering checks for already running local workspaces.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM});
  try {
    const cases=[[8798,'0031']];
    if(!process.argv.includes('--demo-only'))cases.push([8799,'0377']);
    for(const [port,g] of cases){
      const page=await browser.newPage({viewport:{width:1440,height:890}});
      const errors=[];
      page.on('pageerror',e=>{errors.push(e.message);console.error(e)});
      page.on('console',e=>{if(e.type()==='error')console.log(e.text())});
      page.setDefaultTimeout(7500);
      await page.goto('http://localhost:'+port+'/?frame='+g);
      await page.waitForFunction(()=>document.querySelector('#jump').value&&document.querySelector('#message').textContent);
      assert.equal(await page.inputValue('#jump'),g);
      assert.equal(await page.locator('.loading:not(:empty)').count(),0);
      const n=await page.locator('#rList [role=option]').count();
      assert.equal(n,port===8798?2:6);
      if(port===8799){
        assert.match(await page.innerText('#delta'),/389/);
        await page.locator('#cList [role=option]').nth(1).click();
      }else await page.locator('#cList [role=option]').first().click();
      await page.locator('#rList [role=option]').nth(port===8799?1:0).click();
      const labels=async()=>page.evaluate(()=>{
        const data=document.querySelector('#rad').getContext('2d');
        return [data.font,document.querySelector('#radInfo').textContent,document.querySelector('#radar .zoom').textContent];
      });
      const before=await labels();
      await page.click('#focus');
      const after=await labels();
      console.log(port, before,after);
      assert.equal(before[0],after[0]);
      assert.notEqual(before[2],after[2]);
      if(port===8799){
        assert.match(after[1],/12.5/);
        const metrics=await page.evaluate(()=>{
          const canvas=document.querySelector('#rad'),ctx=canvas.getContext('2d');
          const pixels=ctx.getImageData(canvas.width/2-60,canvas.height/2-60,120,120).data;
          let bright=0;
          for(let i=0;i<pixels.length;i+=4) if(pixels[i]>150&&pixels[i]>pixels[i+1]*1.3)bright++;
          return {bright};
        });
        console.log('Central red pixels after focus',metrics.bright);
      }
      assert.deepEqual(errors,[]);
      await page.close();
    }
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
