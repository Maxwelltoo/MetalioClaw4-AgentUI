// Run from terminal/simulator with PLAYWRIGHT_BROWSERS_PATH=$PWD/browsers node check_controls.mjs.
import assert from 'node:assert/strict';
import {once} from 'node:events';
import {readFileSync} from 'node:fs';
import {createServer} from 'node:http';
import {chromium} from 'playwright';
import {hostFor} from './fixture.mjs';

const app=`
local lv,t=require('lvgl'),require('terminal')
lv.init()
local s=lv.create_screen()
assert(t.percent('5h 99.9%')==99 and t.percent('100%')==100 and not t.percent('7d 101%'))
assert(not t.percent('no data') and not t.percent('7d 100.1%') and not t.percent('1.0.0%'))
local lo,hi=t.temperatures('-18 ~ 1 C')
assert(lo==-18 and hi==1 and not t.temperatures('bad') and not t.temperatures('20 ~ 10 C'))
s:on('left',function() print('CT left') end)
s:on('right',function() print('CT right') end)
local a=lv.slider(s,{x=100,y=180,w=500,h=20,value=15})
local b=lv.switch(s,{x=105,y=300,w=106,h=56,value=true})
local n=lv.label(s,{x=280,y=300,w=175,h=94,text='50'})
n:set_style({font='number'})
for _,o in ipairs({a,b}) do o:set_style({bg_color=0x25416c,bg_opa=255,text_color=0x32cc85}) end
assert(a:get_value()==15 and b:get_value()==true)
assert(not pcall(a.set_value,a,101) and not pcall(a.set_value,a,2.5))
assert(not pcall(b.set_value,b,1) and not pcall(b.on,b,'preview',function() end))
a:on('preview',function(v)
    assert(a:get_value()==v and not a:set_value(0))
    n:set_text(tostring(v))
    print('CT preview '..v)
end)
a:on('commit',function(v) assert(a:get_value()==v) print('CT slider '..v) end)
b:on('commit',function(v) assert(b:get_value()==v) print('CT switch '..tostring(v)) end)
assert(not pcall(a.on,a,'preview',function() end))
assert(a:set_value(20) and b:set_value(false))
assert(a:get_value()==20 and b:get_value()==false)
local shown=true
lv.button(s,{x=90,y=490,w=160,h=65,text='Show'}):on('clicked',function()
    shown=not shown
    a:show(shown) b:show(shown)
    print('CT show '..tostring(shown))
end)
lv.button(s,{x=400,y=490,w=160,h=65,text='Exit'}):on('clicked',function() t.exit() end)
s:load()
print('CT ready')`;
const types={html:'text/html; charset=utf-8',js:'text/javascript',wasm:'application/wasm',data:'application/octet-stream'};
const server=createServer((req,res)=>{
  const ext=/^\/esp_claw_sim\.(html|js|wasm|data)$/.exec(req.url)?.[1];
  if(!ext){res.writeHead(404).end();return;}
  res.writeHead(200,{'Content-Type':types[ext]}).end(readFileSync('build'+req.url));
});
server.listen(0,'127.0.0.1');await once(server,'listening');
let browser,page;
try {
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
  },{app,host:hostFor('check_controls.mjs')});
  const wait=t=>page.waitForFunction(t=>document.querySelector('#log').value.includes(t),`CT ${t}`,{timeout:4500});
  const events=async()=>((await page.inputValue('#log')).match(/CT [^\r\n]+/g)||[]).map(x=>x.slice(3));
  await wait('ready');await page.waitForTimeout(250);
  const box=await page.locator('#canvas').boundingBox();
  const pos=(x,y)=>[box.x+x*box.width/720,box.y+y*box.height/720];
  const click=async(x,y)=>{await page.mouse.click(...pos(x,y),{delay:100});await page.waitForTimeout(145);};
  const drag=async(xs,y)=>{
    await page.mouse.move(...pos(xs[0],y));await page.mouse.down();await page.waitForTimeout(80);
    for(const x of xs.slice(1)){await page.mouse.move(...pos(x,y));await page.waitForTimeout(65);}
    if(y===190)assert.equal((await events()).filter(x=>x.startsWith('slider')).length,0);
    await page.mouse.up();await page.waitForTimeout(160);
  };
  const rgb=(x,y)=>page.locator('#canvas').evaluate((c,[x,y])=>
    Array.from(c.getContext('2d').getImageData(x,y,1,1).data.slice(0,3)),[x,y]);
  const track=[0x25,0x41,0x6c],active=[0x32,0xcc,0x85];
  assert.deepEqual(await rgb(460,190),track);
  assert.deepEqual(await rgb(150,190),active);
  assert.deepEqual(await rgb(185,330),track);
  assert.deepEqual(await events(),['ready']);
  await drag([200,380,200],190); // Return to the original value, no commit.
  await drag([200,260,340,420,500],190);
  await wait('slider 80');
  await click(500,190); // Unchanged tap.
  await click(300,190);await wait('slider 40');
  await click(150,330);await wait('switch true');
  await page.waitForTimeout(150);assert.deepEqual(await rgb(130,330),active);
  await click(150,330);await wait('switch false');
  await click(160,525);await wait('show false');
  await click(150,330);await click(440,190);
  await click(160,525);await wait('show true');
  const log=await events();
  assert.ok(log.includes('preview 80') && log.indexOf('preview 80')<log.indexOf('slider 80'));
  assert.ok(log.includes('preview 40') && log.indexOf('preview 40')<log.indexOf('slider 40'));
  assert.deepEqual(log.filter(x=>!x.startsWith('preview')),['ready','slider 80','slider 40','switch true','switch false','show false','show true']);
  await drag([480,350,150],425);await wait('left');
  await drag([140,300,480],425);await wait('right');
  await click(480,525);await page.waitForFunction(()=>window.rc===0,null,{timeout:3500});
  assert.doesNotMatch(await page.inputValue('#log'),/callback error|assertion failed/);
  assert.deepEqual(errors,[]);
  console.log('Controls passed:',(await events()).join(', '));
} catch(err) {
  if(page)console.error((await page.inputValue('#log')).slice(-1200));
  throw err;
} finally {await browser?.close();server.close();}
