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
  const query='QUERY_SIMULATED ',prepare='CARD_PREPARE',confirm='CARD_CONFIRM';
  await wait(query+'3',1);
  const canvas=page.locator('#canvas'),box=await canvas.boundingBox();
  const pos=(x,y)=>[box.x+x*box.width/720,box.y+y*box.height/720];
  const click=async(x,y)=>{await page.mouse.click(...pos(x,y),{delay:90});await page.waitForTimeout(120);};
  const rgb=(x,y)=>canvas.evaluate((c,[x,y])=>Array.from(c.getContext('2d').getImageData(x,y,1,1).data.slice(0,3)),[x,y]);
  const capture=name=>canvas.screenshot({path:`results/cards-${name}.png`});
  mkdirSync('results',{recursive:true});
  const refresh=async(x,y)=>{const n=await count(query);await click(x,y);await wait(query,n+1);};
  const approve=async(x,y)=>{
    const p=await count(prepare),a=await count(confirm);
    await click(x,y);await wait(prepare,p+1);await refresh(504,485);
    assert.equal(await count(confirm),a+1);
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
  await approve(500,245);assert.deepEqual(await rgb(430,245),accent);
  const power=await rgb(566,365);await approve(600,365);assert.notDeepEqual(await rgb(566,365),power);
  await approve(360,533);assert.deepEqual(await rgb(290,533),accent);
  await capture('updated');await refresh(418,654);await capture('second');
  await approve(360,365);await refresh(418,654);await capture('third');
  assert.notDeepEqual(await rgb(290,533),accent);
  await refresh(225,654);await refresh(225,654);await refresh(612,654);
  assert.deepEqual(await rgb(430,245),accent);assert.deepEqual(await rgb(290,533),accent);
  assert.equal(await count(confirm),4);assert.equal(await count(prepare),5);
  await click(76,654);await page.waitForFunction(()=>window.rc===0,null,{timeout:5000});
  assert.doesNotMatch(await log(),/callback error|assertion failed/);assert.deepEqual(errors,[]);
  console.log('Cards passed: drag, cancel, modal isolation, four confirmations, three pages and refresh');
} catch(err) {
  if(page)console.error((await page.inputValue('#log')).slice(-1400));
  throw err;
} finally {await browser?.close();server.close();}
