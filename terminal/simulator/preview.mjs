import {hostFor} from './fixture.mjs';
// Bind only to loopback. The upstream simulator supports script injection via postMessage.
import {createServer} from 'node:http';
import {readFileSync} from 'node:fs';
const types={html:'text/html; charset=utf-8',js:'text/javascript',wasm:'application/wasm',data:'application/octet-stream'};
const boot=`<script>
(async()=>{
 while(!window.espClawSim) await new Promise(r=>setTimeout(r,50));
 window.addEventListener('message',ev=>{if(ev.origin!==location.origin)ev.stopImmediatePropagation()},true);
 document.getElementById('widthInput').value='720';document.getElementById('heightInput').value='720';
 document.getElementById('applyResolutionButton').click();
 Module.FS.mkdirTree('/system/fonts');
 Module.FS.symlink('/fonts/fusion-pixel-12px.ttf','/system/fonts/fusion-pixel-12px.ttf');
 for (const k of ['main','host']) {
  const response=await fetch('/'+k+'.lua');if(!response.ok)throw Error('Missing '+k);
  espClawSim.mountBytes('/app/'+k+'.lua',new Uint8Array(await response.arrayBuffer()));
 }
 await espClawSim.runPath('/app/host.lua',true);
})();</script>`;
const port=Number(process.env.PORT||8791);
const server=createServer((req,res)=>{
 res.setHeader('Cache-Control','no-store');res.setHeader('X-Frame-Options','DENY');
 res.setHeader('Content-Security-Policy',"frame-ancestors 'none'");
 if(![`127.0.0.1:${port}`,`localhost:${port}`].includes(req.headers.host)){res.writeHead(403).end();return;}
 try{
  const url=req.url==='/'?'/esp_claw_sim.html':req.url;
  const script={'/main.lua':process.argv[2] || '../examples/nas/main.lua','/host.lua':'host.lua'}[url];
  if(script){res.writeHead(200,{'Content-Type':'text/plain; charset=utf-8'}).end(url==='/host.lua'?hostFor(process.argv[2]||'../examples/nas/main.lua'):readFileSync(script));return;}
  const ext=/^\/esp_claw_sim\.(html|js|wasm|data)$/.exec(url)?.[1];
  if(!ext){res.writeHead(404).end();return;}
  const file=readFileSync('build'+url);res.writeHead(200,{'Content-Type':types[ext]});
  res.end(ext==='html'?file.toString()+boot:file);
 } catch {res.end('Missing build or sample file');}
});
server.listen(port,'127.0.0.1',()=>console.log(`http://127.0.0.1:${port}/`));
