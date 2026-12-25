import {readFileSync, existsSync} from 'node:fs';
import {dirname,basename,join} from 'node:path';
import {execFileSync} from 'node:child_process';

// Use the installer encoder so previews enforce the same palette, byte and path limits.
function assetsFor(base) {
  if(!existsSync(join(base,'assets'))) return Buffer.alloc(0);
  return execFileSync(process.env.PYTHON || 'python3',['-B','-c',`
import sys
from pathlib import Path
sys.path.insert(0,'../tools')
from pack_assets import body
root=Path(sys.argv[1])
sys.stdout.buffer.write(body(root,(root/'main.lua').read_bytes()).partition(bytes(1))[2])`,base]);
}

// Serialize data only. Never interpolate bare fixture keys into executable Lua.
function literal(value) {
  if(Array.isArray(value))return '{'+value.map(literal).join(',')+'}';
  if(typeof value==='string'||Buffer.isBuffer(value))return '"'+Array.from(Buffer.from(value),v=>'\\'+String(v).padStart(3,'0')).join('')+'"';
  if(value && typeof value==='object')return '{'+Object.entries(value).map(([key,v])=>`[${literal(key)}]=${literal(v)}`).join(',')+'}';
  if(typeof value==='boolean'||typeof value==='number')return String(value);
  throw Error('Unsupported fixture field');
}
export function hostFor(path,{cards=false}={}) {
  const base=dirname(path), fixture=join(base,'fixture.json');
  const data=existsSync(fixture)?{['data.'+basename(base)]:JSON.parse(readFileSync(fixture,'utf8'))}:{};
  const queryPath=join(base,'query.fixture.json');
  const queryFixtures={};
  if(existsSync(queryPath)) {
    const views=JSON.parse(readFileSync(join(base,'manifest.json'),'utf8')).collector.query;
    queryFixtures[basename(base)]={views,data:JSON.parse(readFileSync(queryPath,'utf8'))};
  }
  const widgets=readFileSync('widgets.lua','utf8');
  const host=readFileSync('host.lua','utf8');
  const inbox=basename(base)==='inbox' ? readFileSync('inbox.lua','utf8') : 'return nil';
  const docs=cards && basename(base)==='cards' ? literal(JSON.parse(execFileSync(process.env.PYTHON || 'python3',['-B','-c',`
import json,sys
from pathlib import Path
sys.path.insert(0,'../../daemon')
from card_catalog import project
print(json.dumps([dict(card=name, **project(json.loads(Path('../examples/a2ui',name+'.json').read_bytes())))
                  for name in ('demo','status')]))`]))) : '{}';
  const panel=basename(base)==='cards' ? `(function(docs)\n${readFileSync('cards.lua','utf8')}\nend)(${docs})` : 'nil';
  return `local cards=${panel}\nlocal simulatedData=${literal(data)}\nlocal assetBytes=${literal(assetsFor(base))}\n`+
    `local queryFixtures=${literal(queryFixtures)}\nlocal prepareQuery=(function()\n${readFileSync('query.lua','utf8')}\nend)()\n`+
    `local function loadControls()\n${readFileSync('../runtime/controls.lua','utf8')}\nend\n`+
    `local adapter=(function()\n${widgets}\nend)()\nlocal inbox=(function()\n${inbox}\nend)()\n${host}`;
}
