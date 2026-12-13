import {readFileSync, existsSync} from 'node:fs';
import {dirname,basename,join} from 'node:path';

// Serialize data only. Never interpolate bare fixture keys into executable Lua.
function literal(value) {
  if(Array.isArray(value))return '{'+value.map(literal).join(',')+'}';
  if(value && typeof value==='object')return '{'+Object.entries(value).map(([key,v])=>`[${literal(key)}]=${literal(v)}`).join(',')+'}';
  if(typeof value==='string')return '"'+Array.from(Buffer.from(value),v=>'\\'+String(v).padStart(3,'0')).join('')+'"';
  if(typeof value==='boolean'||typeof value==='number')return String(value);
  throw Error('Unsupported fixture field');
}
export function hostFor(path) {
  const base=dirname(path), fixture=join(base,'fixture.json');
  const data=existsSync(fixture)?{['data.'+basename(base)]:JSON.parse(readFileSync(fixture,'utf8'))}:{};
  return 'local simulatedData='+literal(data)+'\n'+readFileSync('host.lua','utf8');
}
