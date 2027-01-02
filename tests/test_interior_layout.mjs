import {test} from 'node:test';
import assert from 'node:assert/strict';
import {floors,blocked,nearby,walk} from '../static/quarter/interior-layout.mjs';
import {catalogue,columns,pageOf} from '../static/quarter/archive-index.mjs';

function reach(id){
 const {start}=floors[id],seen=new Set(),points=[];
 // Ten-centimetre centreline grid includes the player's clearance.
 const enqueue=(x,z)=>{
  const key=x*10000+z;
  if(seen.has(key)||blocked(id,x/10,z/10))return;
  seen.add(key);points.push([x,z]);
 };
 enqueue(Math.round(start[0]*10),Math.round(start[2]*10));
 for(let i=0;i<points.length;i++){
  const [x,z]=points[i];
  enqueue(x+1,z);enqueue(x-1,z);enqueue(x,z+1);enqueue(x,z-1);
 }
 return (x,z)=>seen.has(Math.round(x*10)*10000+Math.round(z*10));
}

test('entrance, desk, lounge, lifts, staircase and directory have continuous paths',()=>{
 const reachable=reach('atrium');
 for(const [x,z] of [[0,8.5],[0,.6],[8,4.8],[11,4],[-11,0],[-8.2,-7.7],[12.4,-7.6],[8.2,-7.7],[-12.4,-7.7],[4.4,-.6]]){
  assert.ok(reachable(x,z),'unreachable: '+[x,z]);
 }
 assert.equal(nearby('atrium',{x:0,z:8.5},0),null);
 assert.equal(nearby('atrium',{x:0,z:8.5},Math.PI).target,'outside');
 assert.equal(nearby('atrium',{x:8.2,z:-7.7},0).target,'directory');
});
test('a walk toward the reception counter slides along its rim without crossing',()=>{
 const p={x:0,z:8};
 for(let i=0;i<100;i++)walk('atrium',p,{x:0,z:-.12});
 assert(p.z>0&&p.z<.15);
 for(let i=0;i<100;i++)walk('atrium',p,{x:.12,z:-.12});
 assert(!blocked('atrium',p.x,p.z));
 for(const [x,z] of [[-13.9,3.1],[-11.85,-2.6],[6.98,6.4],[5.04,-2.2],[8.57,3.72],[-5.22,2.92],[0,-5.85]]){
  assert(blocked('atrium',x,z));
 }
});

test('every 2F cabinet is reachable and has a solid back',async()=>{
 const fs=await import('node:fs/promises');
 const cases=JSON.parse(await fs.readFile(new URL('../static/quarter/assets/interiors/works.json',import.meta.url)));
 const reachable=reach('works');
 assert.equal(cases.length,12);
 for(const {x,z,a} of cases){
  assert(blocked('works',x,z));
  assert(reachable(x+2*Math.sin(a),z+2*Math.cos(a)));
 }
});

test('portrait rotunda leaves the central pedestal solid and a continuous outer aisle',async()=>{
 const fs=await import('node:fs/promises');
 const cases=JSON.parse(await fs.readFile(new URL('../static/quarter/assets/interiors/gallery.json',import.meta.url)));
 const reachable=reach('gallery');
 assert.equal(cases.length,18);
 for(const {x,z,a,hero} of cases){
  assert(blocked('gallery',x,z));
  const radius=hero?3.2:2;
  assert(reachable(x+radius*Math.sin(a),z+radius*Math.cos(a)));
 }
 for(let k=0;k<96;k++)assert(reachable(5*Math.sin(k*Math.PI/48),5*Math.cos(k*Math.PI/48)));
 assert(reachable(0,8.3));
});

test('timeline stays ordered, scales across multiple pages and preserves missing labels',()=>{
 const data=catalogue({years:[[0,8],...Array.from({length:16},(_,i)=>[2018-i,16-i])],
  prefixes:[['AB',10]],series:[{original:'',zh:'',count:30},{original:'原名',zh:'译名',count:1}]});
 assert.equal(data.series[0].value,'原名');
 assert.equal(data.series[1].value,'');
 assert.equal(data.prefix[0].value,'AB');
 const first=pageOf(data.year,'year',1),last=pageOf(data.year,'year',999);
 assert.equal(first.items[0].value,2003);
 assert.equal(last.items.length,3);assert.equal(last.items.at(-1).value,0);
 const peak=16;
 const all=[...columns(first.items,peak),...columns(last.items,peak)];
 assert.equal(all.length,17);assert.equal(all[15].height,all[0].height*16);
 assert(all.every(v=>Math.abs(v.x)<7.3));
 assert.deepEqual(pageOf([],'prefix',1),{page:1,pages:1,items:[]});
});

test('both 4F wings and all year bars are reachable via the reading aisle',async()=>{
 const fs=await import('node:fs/promises');
 const cases=JSON.parse(await fs.readFile(new URL('../static/quarter/assets/interiors/history.json',import.meta.url)));
 const reachable=reach('history');
 assert.equal(cases.length,16);
 for(const {x,z,a} of cases){
  assert(blocked('history',x,z));
  assert(reachable(x+1.82*Math.sin(a),z+1.82*Math.cos(a)),[x,z].join());
 }
 for(let n=1;n<=14;n++){
  const items=columns(Array.from({length:n},()=>({count:1})),1);
  for(const col of items)assert(reachable(col.x,-6.159+2.42));
 }
});
