import {decode,verify,fetchAsset} from './data-reader.mjs';
const el = id => document.getElementById(id);
const canvas = document.querySelector('canvas'), ctx = canvas.getContext('2d');
const colors = ['#fee08b','#5ec99f','#21918c','#314b81'];
const format = n => n.toLocaleString('en-GB');
function fail(e) {
  el('status').textContent = e.message;
  el('status').style.color = '#a33427';
  ctx.clearRect(0,0,1800,980);
  for (const k of ['population','count','share']) el(k).textContent='–';
}
async function start() {
  const response=await fetch('./data/manifest.json',{cache:'no-store'});
  if(!response.ok) throw Error('Export the grid first. Missing manifest.json');
  const c=await response.json(), layers={};
  await Promise.all(Object.entries(c.layers).map(async ([name,asset])=>{
    layers[name]=JSON.parse(new TextDecoder().decode(await fetchAsset(asset)));
  }));
  const select=el('scenario');
  c.scenarios.forEach((s,i)=>select.add(new Option([String(i+1).padStart(2,'0'),s.date,s.start,s.name || '#'+s.origin_idx].join(' · '),i)));
  c.thresholds_min.forEach((m,i)=>{
    el('budget').add(new Option(m+' min',m));
    const chip=document.createElement('i'); chip.style.background=colors[i];
    el('legend').append(chip, (i?c.thresholds_min[i-1]:0)+'–'+m+' min');
  });
  el('budget').value='60';
  const params=new URLSearchParams(location.search);
  const pos=c.scenarios.findIndex(s=>s.id===params.get('id'));
  if(pos>=0)select.value=String(pos);
  if(c.thresholds_min.includes(Number(params.get('minutes'))))el('budget').value=params.get('minutes');
  el('credit').textContent='ZTP Kraków · '+c.attribution;
  const rings=g=>g.type==='Polygon'?g.coordinates:g.coordinates.flat();
  let xmin=Infinity,xmax=-Infinity,ymin=Infinity,ymax=-Infinity;
  for(const f of [...layers.cells.features,...layers.city.features,...layers.poi.features]) {
    const all=f.geometry.type==='Point'?[[f.geometry.coordinates]]:rings(f.geometry);
    for(const ring of all) for(const [x,y] of ring) {
      xmin=Math.min(xmin,x);xmax=Math.max(xmax,x);ymin=Math.min(ymin,y);ymax=Math.max(ymax,y);
    }
  }
  const ratio=Math.cos((ymin+ymax)*Math.PI/360);
  const scale=Math.min(1720/((xmax-xmin)*ratio),900/(ymax-ymin));
  const xy=([x,y])=>[900+(x-(xmin+xmax)/2)*scale*ratio,490-(y-(ymin+ymax)/2)*scale];
  function path(f) {
    const p=new Path2D();
    for(const ring of rings(f.geometry)){
      ring.forEach((v,i)=>i?p.lineTo(...xy(v)):p.moveTo(...xy(v))); p.closePath();
    }
    return p;
  }
  const cells=layers.cells.features.map(path), boundary=layers.city.features.map(path);
  let times,s,version=0;
  function draw(){
    if(!times)return;
    const mode=el('mode').value,m=Number(el('budget').value);
    const row=s.metrics.find(r=>r.mode===mode && r.minutes===m);
    el('population').textContent=format(row.residents);
    el('count').textContent=format(row.poi);
    el('share').textContent=(100*row.residents/c.residents).toFixed(2)+'%';
    ctx.clearRect(0,0,1800,980);
    cells.forEach((p,i)=>{
      const sec=times[mode][i];
      ctx.fillStyle=sec>m*60?'#edf0f3':colors[c.thresholds_min.findIndex(b=>sec<=b*60)];
      ctx.fill(p,'evenodd');
    });
    ctx.strokeStyle='#1b3544';ctx.lineWidth=2;boundary.forEach(p=>ctx.stroke(p));
    if(el('show').checked){
      ctx.fillStyle='#192137a0';
      for(const f of layers.poi.features) if(times[mode][f.id]<=m*60)
        ctx.fillRect(...xy(f.geometry.coordinates),3,3);
    }
    ctx.beginPath();ctx.arc(...xy(s.coordinates),10,0,2*Math.PI);
    ctx.fillStyle='#db4022';ctx.fill();ctx.strokeStyle='white';ctx.lineWidth=4;ctx.stroke();
  }
  async function change(){
    const token=++version;
    times=null;
    el('status').textContent='Checking data…';
    try{
      const next=c.scenarios[Number(select.value)];
      const buffer=await fetchAsset(next.times);
      if(token!==version)return;
      const decoded=decode(c,buffer);
      verify(c,layers,next,decoded);
      s=next;times=decoded;draw();
      el('status').style.color='#09675b';
      el('status').textContent='✓ 12/12 coverage checks passed';
    }catch(e){if(token===version)fail(e);}
  }
  select.onchange=change;
  for(const key of ['budget','mode','show'])el(key).onchange=draw;
  await change();
}
start().catch(fail);
