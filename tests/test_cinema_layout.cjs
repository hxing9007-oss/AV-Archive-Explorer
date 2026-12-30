const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
const {solve,verify,placement,FREE_REGION}=require('../static/cinema-layout.js');
const rows=[
 {id:1,prefix_weights:[['ABC',.8]]},{id:2,prefix_weights:[['ABC',.7]]},
 {id:3,prefix_weights:[['XYZ',.8]]},{id:4,prefix_weights:[['XYZ',.7]]},
 {id:5,prefix_weights:[['ABC',.38],['XYZ',.38]]},{id:6,prefix_weights:[['OTHER',.8]]}
];
const edges=[
 {a:1,b:2,similarity:.95},{a:3,b:4,similarity:.95},
 {a:1,b:5,similarity:.64},{a:3,b:5,similarity:.64}
];
const {nodes,centers}=solve(rows,edges);
const d=(a,b)=>Math.hypot(a.x-b.x,a.y-b.y,a.z-b.z);
for(const [a,b] of [[1,2],[3,4]]){
 assert.ok(d(nodes.get(a),nodes.get(b))<d(nodes.get(a),nodes.get(6)));
}
const mix=nodes.get(5),left=centers.find(c=>c.key==='ABC'),right=centers.find(c=>c.key==='XYZ');
assert.ok(d(mix,left)<d(left,right) && d(mix,right)<d(left,right));
assert.ok(new Set([...nodes.values()].map(row=>Math.round(row.z))).size>=4);
assert.deepEqual([...nodes], [...solve([...rows].reverse(),[...edges].reverse()).nodes]);
assert.ok(verify(nodes,edges).detail.filter(row=>row.id<5).every(row=>row.rank<=3));
const webRoot=path.resolve(__dirname,'..','static');
let workerResult;
const worker=vm.createContext({postMessage:result=>{workerResult=structuredClone(result);}});
worker.self=worker;
worker.importScripts=url=>{
 const script=path.join(webRoot,path.basename(url.split('?')[0]));
 vm.runInContext(fs.readFileSync(script,'utf8'),worker,{filename:script});
};
vm.runInContext(fs.readFileSync(path.join(webRoot,'cinema-layout-worker.js'),'utf8'),worker);
worker.onmessage({data:structuredClone({rows,edges})});
assert.deepEqual(workerResult,{solved:solve(rows,edges),check:verify(nodes,edges)});
const regional=[
 {id:11,layout_weights:[['m10/AA',1]]},{id:12,layout_weights:[['m10/BB',1]]},
 {id:13,layout_weights:[['m20/CC',1]]},{id:14,layout_weights:[['m10/AA',.5],['m20/CC',.5]]}
];
const grouped=solve(regional,[]);
const regionalCenters=new Map(grouped.centers.map(center=>[center.key,center]));
assert.ok(d(grouped.nodes.get(11),grouped.nodes.get(12))<d(grouped.nodes.get(11),grouped.nodes.get(13)));
assert.ok(d(grouped.nodes.get(14),regionalCenters.get('m10'))<d(regionalCenters.get('m10'),regionalCenters.get('m20')));
assert.ok(d(grouped.nodes.get(14),regionalCenters.get('m20'))<d(regionalCenters.get('m10'),regionalCenters.get('m20')));
assert.deepEqual(grouped.nodes,solve(regional.slice().reverse(),[]).nodes);
const bounded=solve([
 {id:51,layout_weights:[['m41/CAWB',.6],['m41/CAWD',.4]],affiliation:{primary:'m41',total:10,regions:[{id:'m41',count:10}]}},
 {id:52,layout_weights:[['m42/OTHER',1]],affiliation:{primary:'m42',total:8,regions:[{id:'m42',count:8}]}},
], [{a:51,b:52,shared:8}]);
const anchor=bounded.centers.find(region=>region.key==='m41');
assert.ok(d(anchor,bounded.nodes.get(51))<=anchor.radius*.72+.001);
const boundary=count=>({affiliation:{primary:'m41',total:100,
 regions:[{id:'m41',count},{id:'m42',count:100-count}]}});
assert.equal(placement(boundary(60),'free').kind,'core');
assert.equal(placement(boundary(59)).kind,'edge');
const regionalActor=(id,key,year)=>({id,active_year:year,layout_weights:[[key+'/X',1]],
 affiliation:{primary:key,total:10,regions:[{id:key,count:10}]}});
const multi={id:25,layout_weights:[['m10/AA',.5],['m20/BB',.5]],
 affiliation:{primary:null,total:10,regions:[{id:'m10',count:5,recent_count:1},{id:'m20',count:5,recent_count:3}]}};
const dispersed={id:26,affiliation:{primary:null,total:9,regions:['m10','m20','m30'].map(id=>({id,count:3}))}};
const dynamicRows=[regionalActor(21,'m10',2007),regionalActor(22,'m10',2025),regionalActor(23,'m20',2021),
 regionalActor(24,'m30',2022),multi,dispersed];
const options={regions:{m10:{local_actor_count:52,local_work_count:780},m20:{local_actor_count:12,local_work_count:122},
 m30:{local_actor_count:1,local_work_count:2}},regionEdges:[{a:'m10',b:'m20',shared:16}]};
const dynamic=solve(dynamicRows,[],options),hubs=new Map(dynamic.centers.map(hub=>[hub.key,hub]));
const initialHubs=new Map(solve(dynamicRows,[],{...options,regionEdges:[]}).centers.map(hub=>[hub.key,hub]));
assert.ok(hubs.get('m10').radius>hubs.get('m20').radius&&hubs.get('m20').radius>hubs.get('m30').radius);
assert.ok(hubs.get('m30').radius>=900&&hubs.get('m30').radius<=1000);
assert.equal(hubs.get(FREE_REGION).radius,960);
assert.ok(d(hubs.get('m10'),hubs.get('m20'))<.9*d(initialHubs.get('m10'),initialHubs.get('m20')));
const sortedHubs=[...hubs.values()].filter(hub=>!hub.key.includes('/'));
for(const [index,a] of sortedHubs.entries())for(const b of sortedHubs.slice(index+1)){
 assert.ok(Math.hypot(a.x-b.x,a.y-b.y)>=a.radius+b.radius+199.99);
}
assert.equal(placement(multi).key,'m20');
const port=hubs.get('m20'),dock=d(dynamic.nodes.get(25),port);
assert.ok(dock>=port.radius*.76-.001&&dock<=port.radius*.97+.001);
assert.ok(d(dynamic.nodes.get(26),hubs.get(FREE_REGION))<hubs.get(FREE_REGION).radius);
assert.ok(d(dynamic.nodes.get(21),hubs.get('m10'))<d(dynamic.nodes.get(22),hubs.get('m10')));
const freeOptions={...options,parking:'free'};
const free=solve(dynamicRows,[],freeOptions);
assert.equal(placement(multi,'free').key,FREE_REGION);
assert.ok(d(free.nodes.get(25),free.centers.find(hub=>hub.key===FREE_REGION))<hubs.get(FREE_REGION).radius*1.25);
worker.onmessage({data:structuredClone({rows:dynamicRows,edges:[],options:freeOptions})});
assert.deepEqual(workerResult,{solved:free,check:verify(free.nodes,[])});
assert.deepEqual(free,solve(dynamicRows.slice().reverse(),[],freeOptions));
const byLabel=solve([
 {id:1,prefix_weights:[['STARS',.8],['STAR',.2]]},
 {id:2,prefix_weights:[['START',.9]]},
 {id:3,prefix_weights:[['OTHER',.9]]}
],[{a:1,b:2,shared:0,similarity:0,label_affinity:.76}]).nodes;
assert.ok(d(byLabel.get(1),byLabel.get(2))<1400);
assert.ok(d(byLabel.get(1),byLabel.get(2))<d(byLabel.get(1),byLabel.get(3)));
const sample=Array.from({length:650},(_,i)=>({id:i+1,prefix_weights:[['p'+(i%32),.5],['p'+((i+3)%32),.18]]}));
const links=sample.slice(0,-32).map(row=>({a:row.id,b:row.id+32,similarity:.91}));
const start=performance.now(),large=solve(sample,links).nodes;
const report=verify(large,links);
assert.equal(large.size,650);
assert.ok(report.nearby/report.checked>=.65,JSON.stringify(report.detail.filter(row=>row.rank>5)));
console.log({actors:650,nearby:report.nearby,checked:report.checked,milliseconds:Math.round(performance.now()-start)});
const manyRegions=Object.fromEntries(Array.from({length:65},(_,i)=>['m'+i,{local_actor_count:10,local_work_count:15+i*i}]));
const keys=Object.keys(manyRegions);
const populated=sample.map((actor,i)=>regionalActor(actor.id,keys[i%keys.length],2005+i%20));
const matrix=keys.slice(1).map((key,i)=>({a:keys[i],b:key,shared:10}));
const packedStart=performance.now();
const packed=solve(populated,[],{regions:manyRegions,regionEdges:matrix});
const packedHubs=new Map(packed.centers.filter(center=>manyRegions[center.key]).map(center=>[center.key,center]));
assert.equal(packedHubs.size,65);
const envelope=Math.max(...Array.from(packedHubs.values(),center=>Math.hypot(center.x,center.y)+center.radius));
const occupiedArea=Array.from(packedHubs.values(),center=>center.radius**2).reduce((sum,area)=>sum+area,0);
assert.ok(occupiedArea/envelope**2>.37,'outer envelope should contain a compact distribution');
for(const actor of populated){
 const home=packedHubs.get(actor.affiliation.primary);
 assert.ok(d(packed.nodes.get(actor.id),home)<=home.radius*.72+.001);
}
for(const center of packed.centers.filter(center=>center.key.includes('/'))){
 const home=packedHubs.get(center.key.split('/')[0]);
 assert.ok(d(center,home)+center.radius<=home.radius+.001);
}
for(const [index,actor] of populated.entries())for(const other of populated.slice(index+1)){
 if(actor.affiliation.primary===other.affiliation.primary)
  assert.ok(d(packed.nodes.get(actor.id),packed.nodes.get(other.id))>=800,'actors retain separation inside a hub');
}
for(const [i,a] of [...packedHubs.values()].entries())for(const b of [...packedHubs.values()].slice(i+1))
 assert.ok(Math.hypot(a.x-b.x,a.y-b.y)>=a.radius+b.radius+199.99);
console.log({regionalActors:packed.nodes.size,regions:packedHubs.size,envelope:Math.round(envelope),
 occupiedFraction:Math.round(100*occupiedArea/envelope**2),milliseconds:Math.round(performance.now()-packedStart)});
const packedOptions={regions:manyRegions,regionEdges:matrix.slice().reverse()};
worker.onmessage({data:structuredClone({rows:populated.slice().reverse(),edges:[],options:packedOptions})});
assert.deepEqual(workerResult,{solved:packed,check:verify(packed.nodes,[])});
