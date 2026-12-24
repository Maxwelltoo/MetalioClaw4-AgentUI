import {hostFor} from './fixture.mjs';
import {chromium} from 'playwright';
import {readFileSync, writeFileSync, mkdirSync} from 'node:fs';
import {createServer} from 'node:http';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
import {once} from 'node:events';
const app=readFileSync('../examples/nas/main.lua'), host=hostFor('../examples/nas/main.lua');
const sha=bytes=>createHash('sha256').update(bytes).digest('hex');
const types={html:'text/html; charset=utf-8',js:'text/javascript',wasm:'application/wasm',data:'application/octet-stream'};
const server=createServer((req,res)=>{
  const ext=/^\/esp_claw_sim\.(html|js|wasm|data)$/.exec(req.url)?.[1];
  if(!ext){res.writeHead(404).end();return;}
  res.writeHead(200,{'Content-Type':types[ext]});res.end(readFileSync('build'+req.url));
});
server.listen(0,'127.0.0.1');await once(server,'listening');
mkdirSync('results',{recursive:true});
let browser,page;
try {
 browser=await chromium.launch(); page=await browser.newPage({viewport:{width:1300,height:960}});
 const errors=[];page.on('pageerror',e=>errors.push(e.message.slice(0,200)));
 await page.goto(`http://127.0.0.1:${server.address().port}/esp_claw_sim.html`);
 await page.waitForFunction(()=>!!window.espClawSim);
 for(const id of ['widthInput','heightInput'])await page.fill('#'+id,'720');
 await page.click('#applyResolutionButton');
 const canvas=page.locator('#canvas');
 const mounted=await page.evaluate(({bytes,host})=>{
   Module.FS.mkdirTree('/system/fonts');
   Module.FS.symlink('/fonts/fusion-pixel-12px.ttf','/system/fonts/fusion-pixel-12px.ttf');
   espClawSim.mountBytes('/app/main.lua',bytes);espClawSim.mountText('/app/host.lua',host);
   return Array.from(Module.FS.readFile('/app/main.lua'));
 },{bytes:Array.from(app),host});assert.equal(sha(Buffer.from(mounted)),sha(app));
 const wait=async text=>page.waitForFunction(t=>document.querySelector('#log').value.includes(t),text,{timeout:8000});
 async function click(x,y){const b=await canvas.boundingBox();await page.mouse.click(b.x+x*b.width/720,b.y+y*b.height/720,{delay:100});}
 const frames={};
 async function capture(name){
   await page.waitForTimeout(160);
   const data=await canvas.evaluate(c=>{if(c.width!==720||c.height!==720)throw Error('resolution');return c.toDataURL().split(',')[1]});
   const png=Buffer.from(data,'base64');writeFileSync(`results/${name}.png`,png);frames[name]=sha(png);
   return canvas.evaluate(c=>Array.from(c.getContext('2d').getImageData(60,268,600,56).data).join(','));
 }
 const runs=[];
 if (process.argv.includes('--controls')) {
   const path='../examples/controls-demo/main.lua';
   await page.evaluate(({bytes,host})=>{
     espClawSim.mountBytes('/app/main.lua',bytes);espClawSim.mountText('/app/host.lua',host);
     window.rc=undefined;espClawSim.runPath('/app/host.lua',true).then(n=>window.rc=n);
   },{bytes:Array.from(readFileSync(path)),host:hostFor(path)});
   await wait('QUERY_SIMULATED 2');
   const region=(x,y,w,h)=>canvas.evaluate((c,rect)=>Array.from(c.getContext('2d').getImageData(...rect).data).join(','),[x,y,w,h]);
   const level=()=>region(154,151,228,76);
   const toggle=()=>region(418,153,254,74);
   await capture('controls-first'); const initial=await level(), on=await toggle();
   await click(603,183);await capture('controls-off');assert.notEqual(await toggle(),on);
   await click(531,262);await capture('controls-tap');assert.notEqual(await level(),initial);
   const selected=await region(34,331,652,74);
   await click(363,368);await capture('controls-voice');assert.notEqual(await region(34,331,652,74),selected);
   await click(230,546);await capture('controls-preset'); const preset=await level();
   assert.notEqual(preset,initial);assert.equal(await toggle(),on);
   await click(595,650);await capture('controls-confirm');
   await click(604,183);await click(215,488);await capture('controls-cancel');
   assert.equal(await level(),preset);assert.equal(await toggle(),on);
   await click(595,650);await click(490,485);await capture('controls-reset');
   assert.equal(await level(),initial);assert.equal(await region(34,331,652,74),selected);
   await click(82,650);await page.waitForFunction(()=>window.rc===0,null,{timeout:5000});
   assert.deepEqual(errors,[]);console.log('Controls demo passed');
 } else if (process.argv.includes('--smart-home')) {
   const path='../apps/smart-home/main.lua';
   await page.evaluate(({bytes,host})=>{
     espClawSim.mountBytes('/app/main.lua',bytes);espClawSim.mountText('/app/host.lua',host);
     window.rc=undefined;espClawSim.runPath('/app/host.lua',true).then(n=>window.rc=n);
   },{bytes:Array.from(readFileSync(path)),host:hostFor(path)});
   let n=0;
   const sample=async (name,expected,x,y)=>{
     if(x)await click(x,y);
     await page.waitForFunction(i=>document.querySelector('#log').value.split('QUERY_SIMULATED ').length>i,++n,{timeout:5000});
     assert.equal((await page.inputValue('#log')).split('QUERY_SIMULATED ')[n].split('\n')[0].trim(),String(expected));
     return capture('smart-'+name);
   };
   const first=await sample('first',4);
   const second=await sample('next',4,567,644);
   assert.notEqual(second,first);
   assert.notEqual(await sample('detail',1,240,198),second);
   await click(90,645);assert.equal(await capture('smart-back'),second);
   assert.equal(await sample('previous',4,295,651),first);
   await sample('rooms',3,473,95);
   await sample('filtered',4,225,194);
   await sample('last',1,553,651);
   assert.equal(await sample('all',4,86,644),first);
   assert.equal(await sample('refresh',4,621,98),first);
   await click(90,648);await page.waitForFunction(()=>window.rc===0,null,{timeout:5000});
   assert.deepEqual(errors,[]);console.log('Smart home passed');
 } else if (process.argv.includes('--query')) {
   const path='../examples/query-demo/main.lua';
   await page.evaluate(({bytes,host})=>{
     espClawSim.mountBytes('/app/main.lua',bytes);espClawSim.mountText('/app/host.lua',host);
     window.rc=undefined;espClawSim.runPath('/app/host.lua',true).then(n=>window.rc=n);
   },{bytes:Array.from(readFileSync(path)),host:hostFor(path)});
   await wait('QUERY_SIMULATED 4');await capture('query-first');
   await click(560,648);await wait('QUERY_SIMULATED 2');await capture('query-next');
   await click(308,208);await wait('QUERY_SIMULATED 1');await capture('query-detail');
   await click(90,648);await capture('query-back');
   await click(588,105);
   await page.waitForFunction(()=>document.querySelector('#log').value.split('QUERY_SIMULATED 4').length===3,null,{timeout:5000});
   await capture('query-room');
   assert.equal(new Set(['first','next','detail','room'].map(k=>frames['query-'+k])).size,4);
   assert.notEqual(frames['query-back'],frames['query-detail']);
   await click(90,648);await page.waitForFunction(()=>window.rc===0,null,{timeout:5000});
   assert.deepEqual(errors,[]);console.log('Query demo passed');
 } else {
 if (!process.argv.includes('--inbox')) {
 for(let i=0;i<2;i++){
   await page.evaluate(()=>{window.rc=undefined;espClawSim.runPath('/app/host.lua',true).then(n=>window.rc=n)});
   await wait('M1_READY');
   const first=await capture(`initial${i}`);
   if(i===0){
     await click(240,518);await wait('37%');const second=await capture('reply37');assert.ok(first!==second,'metric unchanged');
     await click(240,518);await wait('54%');const third=await capture('reply54');assert.ok(second!==third,'metric unchanged');
   }
   await click(552,518);await wait('M1_EXIT');await page.waitForFunction(()=>window.rc===0,null,{timeout:5000});
   const log=(await page.inputValue('#log')).split('\n').filter(l=>/M1_READY|M1_REPLY|M1_EXIT|exit code/.test(l));
   assert.equal(log.filter(l=>l.includes('M1_REPLY')).length,i===0?2:0);runs.push(log);
 }
 assert.equal(frames.initial0,frames.initial1,'second launch differs from first');
 for(const name of ['battery','storage']) {
   const marker=name.toUpperCase()+'_SIMULATED';
   await page.evaluate(bytes=>{
     espClawSim.mountBytes('/app/main.lua',bytes);
     window.rc=undefined;espClawSim.runPath('/app/host.lua',true).then(n=>window.rc=n);
   },Array.from(readFileSync(`../examples/${name}/main.lua`)));
   await wait(marker);
   await capture(name);
   await click(240,518);
   await page.waitForFunction(m=>document.querySelector('#log').value.split(m).length===3,marker,{timeout:5000});
   await click(552,518);await page.waitForFunction(()=>window.rc===0,null,{timeout:5000});
 }
 assert.notEqual(frames.battery,frames.storage);
 const nasPath='../apps/nas-monitor/main.lua';
 await page.evaluate(({bytes,host})=>{
   espClawSim.mountBytes('/app/main.lua',bytes);espClawSim.mountText('/app/host.lua',host);
   window.rc=undefined;espClawSim.runPath('/app/host.lua',true).then(n=>window.rc=n);
 },{bytes:Array.from(readFileSync(nasPath)),host:hostFor(nasPath)});
 await wait('DATA_SIMULATED data.nas-monitor');
 await capture('resources');
 await click(550,654);
 await capture('tasks');
 assert.notEqual(frames.resources,frames.tasks);
 await click(76,654);await page.waitForFunction(()=>window.rc===0,null,{timeout:5000});
 for(const slug of ['today','health','magpie','cards']) {
   const path=`../apps/${slug}/main.lua`;
   await page.evaluate(({bytes,host})=>{
     espClawSim.mountBytes('/app/main.lua',bytes);espClawSim.mountText('/app/host.lua',host);
     window.rc=undefined;espClawSim.runPath('/app/host.lua',true).then(n=>window.rc=n);
   },{bytes:Array.from(readFileSync(path)),host:hostFor(path)});
   await wait('DATA_SIMULATED data.'+slug);await capture(slug);
   if(slug==='magpie') {
     // Trend is part of the summary. Compare content without the focused tab.
     const body=async()=>sha(await canvas.evaluate(c=>Array.from(c.getContext('2d').getImageData(34,205,652,368).data).join(',')));
     const summary=await body();
     await click(410,654);await capture('models');const models=await body();
     await click(590,654);await capture('quota');const quota=await body();
     await click(255,244);await capture('quotaDetail');const detail=await body();
     assert.equal(new Set([summary,models,quota,detail]).size,4,'distinct usage views');
     await click(76,654);await capture('quotaBack');assert.equal(await body(),quota);
     await click(228,654);await capture('trend');assert.equal(await body(),summary);
   } else {
     if(slug==='today') {
       // Compare content only. LVGL keeps the last focused tab highlighted.
       const forecast=()=>canvas.evaluate(c=>Array.from(c.getContext('2d').getImageData(34,130,652,304).data).join(','));
       const first=sha(await forecast());
       const week=new Set([first]);
       for(let i=1;i<7;i++) {
         await click(78+i*94,523);
         const name=`forecast${i+1}`;
         await capture(name);week.add(sha(await forecast()));
       }
       assert.equal(week.size,7,'forecast tabs must select seven different days');
       await click(78,523);await capture('forecast1');
       assert.equal(sha(await forecast()),first,'return to first forecast');
       assert.equal(frames.forecast1,frames.today,'return restores the entire weather panel');
     }
     if(slug==='today')await click(656,96);
     else await click(350,slug==='cards'?420:654);
     await page.waitForFunction(name=>document.querySelector('#log').value.split('DATA_SIMULATED data.'+name).length>=3,slug,{timeout:5000});
   }
   await click(76,654);await page.waitForFunction(()=>window.rc===0,null,{timeout:5000});
 }
 }
 const path='../apps/inbox/main.lua', inboxScript=readFileSync(path);
 await page.evaluate(({bytes,host})=>{
   espClawSim.mountBytes('/app/main.lua',bytes);espClawSim.mountText('/app/host.lua',host);
   window.rc=undefined;espClawSim.runPath('/app/host.lua',true).then(n=>window.rc=n);
 },{bytes:Array.from(inboxScript),host:hostFor(path)});
 await wait('INBOX_SIMULATED list');await capture('sessions');
 await click(300,200);await wait('INBOX_SIMULATED window');await capture('chat');
 // Synchronize history checks with completed polling cycles.
 async function nextReply(command) {
   const marker='INBOX_SIMULATED '+command;
   const length=(await page.inputValue('#log')).split(marker).length;
   await page.waitForFunction(({marker,length})=>document.querySelector('#log').value.split(marker).length>length,{marker,length},{timeout:4000});
 }
 await nextReply('window');
 // Drag the LVGL viewport across overlapping windows. Polls alone cannot
 // satisfy these checks because each step must change the first index.
 const windowPattern=/INBOX_SIMULATED window (\d+) (\d+) (\d+)/g;
 async function currentWindow() {
   const row=Array.from((await page.inputValue('#log')).matchAll(windowPattern)).at(-1);
   assert.ok(row,'missing history window');
   return row.slice(1).map(Number);
 }
 const [tail,size,total]=await currentWindow();
 assert.ok(size===8 && tail>0 && tail+size===total,'expected a full tail window');
 const floating=()=>canvas.evaluate(c=>{
   const p=c.getContext('2d').getImageData(620,525,1,1).data;
   return p[0]>230 && p[1]>70 && p[1]<155 && p[2]<30;
 });
 const chatPixels=()=>canvas.evaluate(c=>Array.from(c.getContext('2d').getImageData(36,150,620,430).data).join(','));
 const initialChat=sha(await chatPixels());
 assert.equal(await floating(),false,'already at latest');
 async function drag(direction) {
   const b=await canvas.boundingBox();
   const y=direction<0?180:550;
   const move=h=>page.mouse.move(b.x+310*b.width/720,b.y+h*b.height/720);
   await move(y);await page.mouse.down();
   try {
     for(let i=1;i<=12;i++){await move(y-direction*i*30);await page.waitForTimeout(21);}
   } finally {await page.mouse.up();}
   // Let LVGL finish momentum and the 150 ms host detect the edge.
   await page.waitForTimeout(1150);
 }
 async function crossWindow(direction) {
   const [before]=await currentWindow();
   for(let i=0;i<4;i++) {
     await drag(direction);
     const [first]=await currentWindow();
     if((first-before)*direction>0) {
       // Inertial scrolling may reach another boundary after the first
       // response. Read the settled position before reversing the drag.
       let origin=first;
       for(let j=0;j<5;j++) {
         await nextReply('window');
         const [next]=await currentWindow();
         if(next===origin)return origin;
         origin=next;
       }
       assert.fail('history did not settle');
     }
   }
   assert.fail(`history did not move from ${before} in direction ${direction}`);
 }
 const earlier=await crossWindow(-1);await capture('historyEarlier');
 assert.equal(await floating(),true,'missing latest button');
 assert.notEqual(sha(await chatPixels()),initialChat);
 const later=await crossWindow(1);await capture('historyLater');
 assert.ok(later>earlier && later<=tail);
 await crossWindow(-1);await nextReply('window');
 assert.equal(await floating(),true);
 const positions=Array.from((await page.inputValue('#log')).matchAll(windowPattern),r=>Number(r[1]));
 const first=positions.filter((p,i)=>i===0 || positions[i-1]!==p);
 assert.ok(first.length>=4,'expected older, newer and older window requests');
 for(let i=1;i<first.length;i++)assert.equal(Math.abs(first[i]-first[i-1]),1,'history must move one block at a time');
 // Release during an in-flight poll. The app must retain the action until
 // that response arrives, then request the tail without a second tap.
 const pending='INBOX_PENDING window';
 const pendingCount=(await page.inputValue('#log')).split(pending).length;
 await page.waitForFunction(({pending,pendingCount})=>document.querySelector('#log').value.split(pending).length>pendingCount,{pending,pendingCount},{timeout:4000});
 await click(620,535);await nextReply('window');await nextReply('window');await capture('historyLatest');
 assert.deepEqual(await currentWindow(),[tail,size,total]);
 assert.equal(await floating(),false,'latest button must disappear at bottom');
 assert.equal(sha(await chatPixels()),initialChat,'latest must restore the tail');
 await nextReply('window');
 // Each action must produce a fresh event, including repeated state changes.
 const log=()=>page.inputValue('#log');
 const events=async()=>Array.from((await log()).matchAll(/VOICE_SIMULATED (\w+)/g),m=>m[1]);
 async function tapUntil(x,y,marker) {
   const before=(await log()).split(marker).length;
   await click(x,y);
   await page.waitForFunction(({marker,before})=>document.querySelector('#log').value.split(marker).length>before,{marker,before},{timeout:6000});
   // The voice callback logs before LVGL has laid out the new controls.
   await page.waitForTimeout(180);
 }
 const voiceTap=(x,y,mode)=>tapUntil(x,y,'VOICE_SIMULATED '+mode);
 const inboxTap=(x,y,cmd)=>tapUntil(x,y,'INBOX_SIMULATED '+cmd);
 const keyboardPixels=()=>canvas.evaluate(c=>Array.from(c.getContext('2d').getImageData(0,410,720,186).data).join(','));
 await inboxTap(320,104,'options');await capture('settings');
 const stable=await log();await page.waitForTimeout(2200);await capture('settingsStill');
 assert.equal(frames.settings,frames.settingsStill);
 assert.equal((await log()).split('INBOX_PENDING window').length,stable.split('INBOX_PENDING window').length);
 await click(312,196);await capture('choices');assert.notEqual(frames.settings,frames.choices);
 await click(605,655);await capture('choicesMore');assert.notEqual(frames.choices,frames.choicesMore);
 await click(210,655);await inboxTap(308,421,'config');await nextReply('options');
 await click(76,654);await nextReply('window');
 await click(398,105);await capture('deleteConfirm');await click(251,654);await nextReply('window');
 assert.ok(!(await log()).includes('INBOX_SIMULATED delete'));
 assert.equal(sha(await chatPixels()),initialChat);
 await voiceTap(644,105,'playing');await capture('playback');
 await voiceTap(644,105,'idle');
 await voiceTap(544,105,'armed');await capture('armed');
 assert.equal(sha(await chatPixels()),initialChat,'wake switch must keep the conversation visible');
 await wait('WAKE_WORD_SIMULATED');await wait('VOICE_SIMULATED recording');await capture('wakeRecording');
 await voiceTap(74,654,'armed');await capture('rearmed');
 assert.equal(sha(await chatPixels()),initialChat,'cancelling must restore the chat');
 await voiceTap(544,105,'idle');await capture('disarmed');
 assert.deepEqual((await events()).slice(-5),['armed','recording','idle','armed','idle']);
 await voiceTap(544,105,'armed');await inboxTap(74,654,'list');
 assert.equal((await events()).at(-1),'idle','leaving chat must stop listening');
 await inboxTap(300,200,'window');await capture('reopened');
 assert.equal((await events()).at(-1),'armed','wake preference should survive list navigation');
 await voiceTap(544,105,'idle');await capture('wakeDisabled');
 const beforeKeyboard=sha(await keyboardPixels());
 await click(644,654);await capture('keyboard');
 assert.notEqual(sha(await keyboardPixels()),beforeKeyboard,'keyboard entry');
 await click(74,334);await capture('folded');
 assert.equal(sha(await keyboardPixels()),beforeKeyboard,'closing keyboard restores the conversation');
 async function dictate(suffix) {
   const count=(await log()).split('VOICE_SIMULATED result').length;
   await voiceTap(360,654,'recording');await capture('recording'+suffix);
   await voiceTap(450,654,'waiting');await capture('transcribing'+suffix);
   await page.waitForFunction(count=>document.querySelector('#log').value.split('VOICE_SIMULATED result').length>count,count,{timeout:6000});
   await nextReply('window'); // Preview is laid out after the tail refresh.
   await capture('transcript'+suffix);
 }
 await dictate('');
 assert.ok(!(await log()).includes('INBOX_SIMULATED part'),'transcription must not auto-send');
 await inboxTap(544,654,'part');await capture('sending');
 await inboxTap(392,654,'cancel');await capture('cancelled');
 await nextReply('window');
 await dictate('Edit');
 await click(644,654);await capture('editDraft');
 await inboxTap(644,334,'part');await capture('sendingEdited');
 await inboxTap(392,654,'cancel');
 assert.equal((await log()).split('WAKE_WORD_SIMULATED').length-1,1);
 await inboxTap(74,650,'list');
 await nextReply('list');
 await click(300,300);await wait('RING_SIMULATED waiting');await capture('permission');
 await nextReply('window');
 await click(210,654);await wait('INBOX_SIMULATED cancel_permission');await capture('denied');
 await nextReply('window');
 await click(74,650);await nextReply('list');
 await nextReply('list');
 await click(74,650);await page.waitForFunction(()=>window.rc===0,null,{timeout:5000});
 assert.deepEqual(errors,[]);const evidence={browser:browser.version(),sourceSha256:sha(app),inboxSha256:sha(inboxScript),history:{total,size,first,restored:tail},voice:await events(),frames,runs};
 writeFileSync('results/test.json',JSON.stringify(evidence,null,2)+'\n');console.log(evidence);
 }
} catch(e){if(page){console.log((await page.inputValue('#log').catch(()=>'' )).slice(-900));}throw e;}
finally{await browser?.close();server.close();}
