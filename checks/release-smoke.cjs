// Optional release test. Node 20+, Playwright, Chrome and an authorized local Gateway.
// A disposable loopback installation; two harmless turns in the chosen primary session.
const {chromium}=require('playwright');
const {randomUUID}=require('node:crypto');
const {mkdtemp,rm}=require('node:fs/promises');
const {tmpdir}=require('node:os');
const {join,resolve}=require('node:path');
const {spawn,spawnSync}=require('node:child_process');
const net=require('node:net');
const assert=require('node:assert/strict');
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function main(){
  const target=process.argv[2]; assert(target,'Pass the primary session key explicitly');
  const python=resolve('.venv/bin/python'), state=await mkdtemp(join(tmpdir(),'gam-smoke-'));
  let proc,browser,exited;
  try {
    const probe=net.createServer(); await new Promise(r=>probe.listen(0,'127.0.0.1',r));
    const port=probe.address().port; await new Promise(r=>probe.close(r));
    const base='http://localhost:'+port, password=randomUUID();
    const init=spawnSync(python,['service.py','--state',state,'init'],{
      input:password+'\n'+password+'\n',detached:true,timeout:15000});
    assert.equal(init.status,0,'init failed');
    proc=spawn(python,['service.py','--state',state,'serve','--port',String(port),'--session-key',target],
      {stdio:['ignore','ignore','inherit']});
    exited=new Promise(r=>proc.once('exit',r));
    for(let i=0;i<80;i++){
      if(await fetch(base+'/healthz').then(r=>r.ok).catch(()=>false))break;
      assert(proc.exitCode===null && i<79,'health failed'); await sleep(100);
    }
    browser=await chromium.launch({executablePath:process.env.CHROME_BIN||undefined,headless:true});
    const page=await browser.newPage();
    await page.goto(base+'/login'); await page.locator('#language').selectOption('en'); await page.locator('[name=password]').fill(password);
    await page.getByText('Sign in',{exact:true}).click();
    const a='GAM_API_'+randomUUID(), b='GAM_WEB_'+randomUUID();
    const cmd=x=>'Reply with exactly this marker and do not call any tools: '+x;
    await page.locator('[name=name]').fill('acceptance');
    await page.locator('[name=policy]').fill('allow: '+cmd(a));
    await page.getByText('Create key',{exact:true}).click();
    const token=await page.locator('code').innerText();
    const post=async(text,idem)=>{
      const r=await fetch(base+'/api/messages',{method:'POST',headers:{Authorization:'Bearer '+token,
        'Content-Type':'application/json','Idempotency-Key':idem},body:JSON.stringify({text})});
      assert.equal(r.status,202);return (await r.json()).id;
    };
    async function waitFor(id,status){
      for(let i=0;i<100;i++){
        await page.goto(base+'/messages/'+id);
        const now=await page.locator('[data-status]').getAttribute('data-status');
        if(now===status)return;
        assert(['running','queued'].includes(now),'unexpected status: '+now);
        await sleep(1200);
      } throw Error('deadline waiting for '+id);
    }
    await waitFor(await post('Not an allowed command','negative'),'rejected');
    const id=await post(cmd(a),'api'); assert.equal(await post(cmd(a),'api'),id);
    await waitFor(id,'answered');
    const first=await page.locator('[data-result]').evaluate(el=>({text:el.textContent,...el.dataset}));
    assert.equal(first.text.trim(),a); assert.equal(first.session,target); assert(first.run);
    console.log('API answered; negative rejected; duplicate same ID. Run:',first.run);
    await page.goto(base+'/compose');await page.locator('[name=text]').fill(cmd(b));
    await page.getByRole('button',{name:'Send'}).click();
    await page.waitForURL('**/messages/*');const mid=new URL(page.url()).pathname.split('/').pop();
    await waitFor(mid,'answered');
    const second=await page.locator('[data-result]').evaluate(el=>({text:el.textContent,...el.dataset}));
    assert.equal(second.text.trim(),b); assert.equal(second.session,target); assert.notEqual(first.run,second.run);
    await page.goto(base+'/?status=answered');assert.equal(await page.locator('a[href^="/messages/"]').count(),2);
    console.log('Web form answered; journal has exactly two answered messages. Run:',second.run);
  } finally {
    if(browser) await browser.close();
    if(proc && proc.exitCode===null){proc.kill('SIGTERM');await exited;}
    await rm(state,{recursive:true,force:true});
  }
}
main().catch(e=>{console.error(e.message);process.exitCode=1;});
