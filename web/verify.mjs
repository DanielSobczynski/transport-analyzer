import {gunzipSync} from 'node:zlib';
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {createHash} from 'node:crypto';
import {decode,verify} from './data-reader.mjs';
const dir=process.argv[2] || 'web/data';
const c=JSON.parse(readFileSync(join(dir,'manifest.json'),'utf8'));
function asset(a){
  const raw=readFileSync(join(dir,a.file));
  if (a.encoding==='gzip' && raw.length!==a.packed_bytes) throw Error('Compressed size mismatch');
  const b=a.encoding==='gzip'?gunzipSync(raw):raw;
  if(b.length!==a.bytes || createHash('sha256').update(b).digest('hex')!==a.sha256)
    throw Error('Invalid asset '+a.file);
  return b;
}
const layers=Object.fromEntries(Object.entries(c.layers).map(([k,a])=>[k,JSON.parse(asset(a).toString())]));
for(const scenario of c.scenarios){
  const data=asset(scenario.times);
  const buffer=data.buffer.slice(data.byteOffset,data.byteOffset+data.byteLength);
  verify(c,layers,scenario,decode(c,buffer));
  console.log(scenario.id,'12/12 coverage checks passed');
}
if (c.equity || process.argv.includes("--equity")) {
  if (!c.equity) throw Error("Missing Equity asset");
  const {checkEquity}=await import("./verify-equity.mjs");
  checkEquity(JSON.parse(asset(c.equity).toString()),c,layers.cells.features);
}
