// From terminal/simulator: PLAYWRIGHT_BROWSERS_PATH=$PWD/browsers node check_cards.mjs
import assert from 'node:assert/strict';
import {once} from 'node:events';
import {readFileSync,mkdirSync} from 'node:fs';
import {createServer} from 'node:http';
import {chromium} from 'playwright';
import {hostFor} from './fixture.mjs';

const path='../apps/cards/main.lua';
const types={html:'text/html; charset=utf-8',js:'text/javascript',wasm:'application/wasm',data:'application/octet-stream'};
const server=createServer((req,res)=>{
  const ext=/^\/esp_claw_sim\.(html|js|wasm|data)$/.exec(req.url)?.[1];
  if(!ext){res.writeHead(404).end();return;}
  res.writeHead(200,{'Content-Type':types[ext]}).end(readFileSync('build'+req.url));
});
server.listen(0,'127.0.0.1');await once(server,'listening');
let browser,page;
try {
  const host=hostFor(path,{cards:true});
  browser=await chromium.launch();
  page=await browser.newPage({viewport:{width:1300,height:960}});
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.goto(`http://127.0.0.1:${server.address().port}/esp_claw_sim.html`);
  await page.waitForFunction(()=>!!window.espClawSim);
  for(const id of ['widthInput','heightInput'])await page.fill('#'+id,'720');
  await page.click('#applyResolutionButton');
  await page.evaluate(({app,host})=>{
    Module.FS.mkdirTree('/system/fonts');
    Module.FS.symlink('/fonts/fusion-pixel-12px.ttf','/system/fonts/fusion-pixel-12px.ttf');
    espClawSim.mountText('/app/main.lua',app);espClawSim.mountText('/app/host.lua',host);
    espClawSim.runPath('/app/host.lua',true).then(n=>window.rc=n);
  },{app:readFileSync(path,'utf8'),host});
  const log=()=>page.inputValue('#log');
  const count=async tag=>(await log()).split(tag).length-1;
  const wait=async(tag,n)=>{
    await page.waitForFunction(([tag,n])=>document.querySelector('#log').value.split(tag).length>n,[tag,n],{timeout:5000});
    await page.waitForTimeout(180);
  };
  const demo='CARD_PAGE demo 3',status='CARD_PAGE status 1',prepare='CARD_PREPARE',confirm='CARD_CONFIRM';
  await wait(demo,1);
  const canvas=page.locator('#canvas'),box=await canvas.boundingBox();
  const pos=(x,y)=>[box.x+x*box.width/720,box.y+y*box.height/720];
  const click=async(x,y)=>{await page.mouse.click(...pos(x,y),{delay:90});await page.waitForTimeout(120);};
  const rgb=(x,y)=>canvas.evaluate((c,[x,y])=>Array.from(c.getContext('2d').getImageData(x,y,1,1).data.slice(0,3)),[x,y]);
  const capture=name=>canvas.screenshot({path:`results/cards-${name}.png`});
  mkdirSync('results',{recursive:true});
  const drag=async(x,y,dx,dy)=>{
    await page.mouse.move(...pos(x,y));await page.mouse.down();
    try {
      for(let i=1;i<=10;i++) {
        await page.mouse.move(...pos(x+dx*i/10,y+dy*i/10));
        await page.waitForTimeout(24);
      }
    } finally {await page.mouse.up();}
    await page.waitForTimeout(950);
  };
  const expectPage=async(tag,action)=>{
    const n=await count(tag);await action();await wait(tag,n+1);
  };
  const approve=async(x,y,event)=>{
    const p=await count(prepare),a=await count(confirm);
    await click(x,y);await wait(prepare,p+1);await expectPage(demo,()=>click(504,485));
    assert.equal(await count(confirm),a+1);
    assert.ok((await log()).includes(confirm+' '+event));
  };
  await capture('interactive');
  const accent=await rgb(120,245),track=await rgb(430,245);
  assert.notDeepEqual(accent,track);
  await page.mouse.move(...pos(275,245));await page.mouse.down();
  await page.mouse.move(...pos(495,245),{steps:8});await page.waitForTimeout(140);
  assert.equal(await count(prepare),0);assert.deepEqual(await rgb(430,245),accent);
  await page.mouse.up();await wait(prepare,1);await capture('confirm');
  await click(418,654);await click(600,365);await click(215,485);
  assert.equal(await count(confirm),0);assert.equal(await count(prepare),1);
  assert.deepEqual(await rgb(430,245),track);await capture('cancelled');
  assert.equal(await count(status),0,'slider drag changed cards');
  await approve(500,245,'volume ');assert.deepEqual(await rgb(430,245),accent);
  const power=await rgb(566,365);await approve(600,365,'power false');assert.notDeepEqual(await rgb(566,365),power);
  await approve(360,533,'mode 2');assert.deepEqual(await rgb(290,533),accent);
  await capture('updated');
  // A vertical drag starting on an interactive child must scroll without a commit.
  for(const [x,y] of [[360,245],[600,365]]) {
    await drag(x,y,18,180-y);
    assert.notDeepEqual(await rgb(430,245),accent,'did not scroll over control');
    await drag(190,180,0,355);await drag(190,180,0,355);
    assert.deepEqual(await rgb(430,245),accent,'did not restore slider');
    assert.equal(await count(prepare),4,'scroll produced a proposal');
  }
  for(let i=0;i<2;i++)await drag(220,530,0,-350);
  await capture('bottom');
  assert.deepEqual(await rgb(120,220),accent,'missing button in scrolled content');
  await approve(360,220,'apply true');
  assert.deepEqual(await rgb(120,220),accent,'confirmation lost scroll position');
  await expectPage(status,()=>drag(575,220,-420,0));
  await capture('status');
  assert.deepEqual(await rgb(120,505),accent,'second card not shown');
  await expectPage(demo,()=>drag(120,350,420,0));
  assert.deepEqual(await rgb(120,220),accent,'switching cards lost position');
  await expectPage(status,()=>click(590,101));
  await expectPage(demo,()=>click(590,101));
  await drag(200,185,0,350);await drag(200,185,0,350);
  await capture('restored');
  assert.deepEqual(await rgb(430,245),accent);assert.deepEqual(await rgb(290,533),accent);
  assert.equal(await count(confirm),4);assert.equal(await count(prepare),5);
  await click(76,654);await page.waitForFunction(()=>window.rc===0,null,{timeout:5000});
  assert.doesNotMatch(await log(),/callback error|assertion failed/);assert.deepEqual(errors,[]);
  console.log('Cards passed: drag, cancel, four confirmations, scroll over controls, two cards and position restoration');
} catch(err) {
  if(page)console.error((await page.inputValue('#log')).slice(-1400));
  throw err;
} finally {await browser?.close();server.close();}
