import {test} from 'node:test';
import assert from 'node:assert/strict';
import {plan,sector,site} from '../static/quarter/plan.mjs';
import {blocked,indexCollision} from '../static/chrono-walk.mjs';
const make=n=>Array.from({length:n},(_,slot)=>({slot,count:800,id:String(slot)}));
test('persistent lots are invariant under additions, vacancies, changing counts and sorting',()=>{
 const rows=make(185),a=plan({items:rows});
 const b=plan({items:make(350).filter(r=>r.slot!==8).reverse().map(r=>({...r,count:1}))});
 for(const l of a.lots.filter(r=>r.slot!==8)){
  const p=b.lots.find(r=>r.slot===l.slot);
  assert.deepEqual([p.x,p.z,p.yaw],[l.x,l.z,l.yaw]);
 }
});
test('no overlapping buildings, no blocked arrivals or roads at maximum footprint',()=>{
 const {lots,rings,roads}=plan({items:make(600)});
 const world={bounds:{minX:-2000,maxX:2000,minZ:-2000,maxZ:2000},
  solids:lots.map(l=>({x:l.x,z:l.z,angle:-l.yaw,width:l.w,depth:l.d}))};
 indexCollision(world);
 for(const l of lots){
  assert(!blocked(l.px,l.pz,world),'arrival '+l.slot);
  for(const b of lots){
   if(b.slot>=l.slot||Math.hypot(l.x-b.x,l.z-b.z)>60)continue;
   const span=(r,a)=>Math.abs(Math.cos(r.yaw-a))*r.d/2+Math.abs(Math.sin(r.yaw-a))*r.w/2;
   assert([l.yaw,l.yaw+2*sector,b.yaw,b.yaw+2*sector].some(a=>
    Math.abs((l.x-b.x)*Math.sin(a)+(l.z-b.z)*Math.cos(a))>=span(l,a)+span(b,a)),l.slot+' vs '+b.slot);
  }
 }
 for(const r of rings)for(let a=0;a<Math.PI*2;a+=.002)
  assert(!blocked(r*Math.sin(a),r*Math.cos(a),world));
 for(const [x,z,u,v] of roads)for(let i=0;i<=500;i++)
  assert(!blocked(x+(u-x)*i/500,z+(v-z)*i/500,world));
});

test('promenade link centrelines clear the plinths, planters and bollards',()=>{
 const {links}=plan({items:make(185)});
 const world={bounds:{minX:-100,maxX:100,minZ:-100,maxZ:100},solids:[]};
 for(const z of [-49,51])world.solids.push({x:0,z,width:7.9,depth:7.9});
 for(const s of [-1,1]){
  for(const z of [-39,43])world.solids.push({x:s*7.71,z,width:2.84,depth:6.1});
  for(let i=0;i<4;i++)world.solids.push({x:s*(6.3+i*1.28),z:-44.8,width:.18,depth:.18});
  world.solids.push({x:s*19,z:-52,width:19,depth:3.5});
 }
 for(const path of links)for(const [x,z] of path)assert(!blocked(x,z,world));
});

test('central ring and both quays have a connected walk through the real bridge deck', async()=>{
 const {gardens}=await import('../static/quarter/gardens.js');
 const {waterfront,parterre}=await import('../static/quarter/bay.js');
 const T=await import('../static/quarter/three.module.min.js');
 const city=plan({items:make(185)});
 const world={bounds:{minX:-400,maxX:400,minZ:-400,maxZ:400},solids:city.lots.map(l=>({
  x:l.x,z:l.z,angle:-l.yaw,width:l.w,depth:l.d
 }))};
 const noop=()=>{};
 const f={finish:noop,std:()=>({}),rod:noop,trim:noop,geo:noop,instance:noop,flush:noop,
  rim:noop,shell:noop,stone:{},floor:noop,V:(...v)=>new T.Vector3(...v),road:{}};
 parterre(f,{leaf:{clone:()=>({})}},world);
 const {arcades}=await import('../static/quarter/arcades.js');
 arcades(f,world);
 gardens(f,world);
 waterfront(f,city,world);
 indexCollision(world);
 for(const [x,z] of [[-2.6,34],[-7.92,-9.4],[24.62,29]])assert(!blocked(x,z,world),'preset '+x);
 for(let z=-55;z<=-50;z+=.1)assert(!blocked(0,z,world),'portico '+z);
 for(let a=0;a<Math.PI*2;a+=.02)
  assert(!blocked(20*Math.cos(a),-23+20*Math.sin(a),world),'roundabout '+a);
 for(let z=49;z<=70;z+=.1)
  assert(!blocked(-28+(z-54)*.88,z,world),'bridge '+z);
 for(let z=71;z<105;z+=.2)assert(!blocked(0,z,world));
 for(const x of [-42,-31,-10,0,17])assert(blocked(x,60,world));
 for(const l of city.lots)assert(!blocked(l.px,l.pz,world),'arrival '+l.slot);
});

test('core architecture origins match map lots even without a roster',()=>{
 const city=plan({items:make(185)});
 for(let i=0;i<5;i++){
  const {x,z}=city.lots[i];
  assert.deepEqual(site(city,i),[x,z]);
  assert.deepEqual(site(null,i),[x,z]);
 }
});

test('tower stonework and crown stay finite, within the plot and above the walk',async()=>{
 const {portico}=await import('../static/quarter/relief.js');
 const T=await import('../static/quarter/three.module.min.js');
 const box=new T.Box3();
 const include=(x,y,z)=>box.expandByPoint(new T.Vector3(x,y,z));
 portico({
  std:()=>({}),finish:()=>({}),V:(...args)=>new T.Vector3(...args),
  trim(m,x,y,z,w,h,d){
   include(x-w/2,y-h/2,z-d/2);
   include(x+w/2,y+h/2,z+d/2);
  },
  rod(m,a,b){box.expandByPoint(a);box.expandByPoint(b)},
  geo(g){
   g.computeBoundingBox();
   box.union(g.boundingBox);
   g.dispose();
  }
 });
 const {x,z,w,d}=plan({items:make(185)}).lots[0];
 assert(box.min.x>=x-w/2 && box.max.x<=x+w/2);
 assert(box.min.z>=z-d/2 && box.max.z<=z+d/2+2.5);
 assert(box.min.y>=.16 && box.max.y>60 && box.max.y<70);
});

test('outer profiles remain finite, bounded and deterministic at both footprint extremes',async()=>{
 const {tower}=await import('../static/quarter/district.js');
 const noop=()=>{}, f={instance:noop,trim:noop};
 const markers=new Set();
 for(const style of [0,1,2,3])for(const zone of [1,2,4])for(const w of [17,23]){
  const l={slot:style+zone*8,style,zone,x:0,z:0,w,d:w===17?16:20,yaw:0,floors:w===17?3:15};
  const a=tower(f,l,{}),b=tower(f,l,{});
  a.computeBoundingBox();
  const {min,max}=a.boundingBox;
  assert(min.x>=-w/2-.75 && max.x<=w/2+.75);
  assert(min.z>=-l.d/2-.75 && max.z<=l.d/2+.75);
  assert(min.y>0 && max.y<100);
  for(const attr of ['uv','position','color','normal']){
   const data=a.attributes[attr].array;
   assert(data.every(Number.isFinite));
   assert.deepEqual(data,b.attributes[attr].array);
  }
  const uv=a.attributes.uv;
  for(let i=0;i<uv.count;i++)if(uv.getY(i)<0)markers.add(uv.getY(i));
  a.dispose();b.dispose();
 }
 assert.deepEqual([...markers].sort(),[-1,-2,-3]);
});

test('outer planting and sectors initialize before first map visit',async()=>{
 const {districts}=await import('../static/quarter/district.js');
 const T=await import('../static/quarter/three.module.min.js');
 const noop=()=>{},f={finish:noop,std:()=>({}),trim:noop,rod:noop,instance:noop,flush:noop,
  geo:noop,rim:noop,shell:noop,V:(...args)=>new T.Vector3(...args),road:{},stone:{},floor:noop};
 const city=plan({items:make(24)}),world={solids:[]};
 const scene=new T.Scene();
 const update=districts(f,scene,city,world,{leaf:{clone:()=>({})}});
 update(new T.Vector3(0,165,0));
 assert(scene.children.length>0);
 scene.children.forEach(mesh=>{mesh.geometry.dispose();mesh.material.dispose?.()});
});

test('precinct bake shares one linear map and separates storefront spill from contact shadows',async()=>{
 const {groundLight}=await import('../static/quarter/contact.js');
 const surface=()=>({userData:{}});
 const f={road:surface(),stone:surface(),paving:surface()};
 const lot={slot:0,tenant:{},zone:0,x:20,z:-13,w:16,d:10,yaw:0};
 groundLight({limit:128,lots:[lot]},{solids:[{x:-60,z:4,width:.34}]},f);
 const {map,extent}=f.road.userData.precinct;
 assert.equal(f.stone.userData.precinct.map,map);
 assert.equal(f.paving.userData.precinct.map,map);
 const {width,data}=map.image;
 const coord=v=>Math.floor((v/extent+1)*width*.5);
 const rgb=(x,z)=>Array.from(data.slice((coord(z)*width+coord(x))*4,(coord(z)*width+coord(x))*4+3));
 assert(rgb(20,-13)[0]>rgb(20,-6)[0]);
 assert(rgb(15,-7)[1]>0);
 assert(rgb(20,-13)[2]>0);
 assert(rgb(-60,4)[0]>0);
 assert.deepEqual(rgb(-90,92),[0,0,0]);
 map.dispose();
});

test('skyline variants stay in their plots across all three detail bands',async()=>{
 const {silhouette}=await import('../static/quarter/skyline.js');
 const {tower}=await import('../static/quarter/district.js');
 const tags=new Set(),f={instance(){},trim(){}};
 for(const count of [1,800]){
  for(const l of plan({items:make(190).map(row=>({...row,count}))}).lots){
   if(!l.zone||silhouette(l)<0)continue;
   tags.add(silhouette(l));
   const mesh=tower(f,l,{});
   const p=mesh.attributes.position,c=Math.cos(l.yaw),s=Math.sin(l.yaw);
   for(let i=0;i<p.count;i++){
    const x=p.getX(i)-l.x,z=p.getZ(i)-l.z;
    assert(Math.abs(c*x-s*z)<l.w/2+.75 && Math.abs(c*z+s*x)<l.d/2+.75,'slot '+l.slot);
    assert(p.getY(i)>0&&p.getY(i)<100);
   }
   mesh.dispose();
  }
 }
 assert.deepEqual([...tags].sort(),[0,1,2,3,4]);
});

test('reflection capture always restores materials, including interrupted probes',async()=>{
 const {capture}=await import('../static/quarter/probe.js');
 const T=await import('../static/quarter/three.module.min.js');
 const scene=new T.Scene(),m=new T.MeshStandardMaterial(),sky=new T.Texture();
 scene.environment=sky;
 const a=new T.Mesh(new T.PlaneGeometry(),m),b=new T.Mesh(a.geometry,m);
 scene.add(a,b);
 let releases=0;
 const probe={update(){
  assert.equal(a.material,b.material);
  assert.notEqual(m,a.material);
  a.material.addEventListener('dispose',()=>releases++);
  throw Error('aborted');
 }};
 assert.throws(()=>capture({},scene,probe,{}),/aborted/);
 assert.equal(scene.environment,sky);
 assert.equal(a.material,m);assert.equal(b.material,m);assert.equal(releases,1);
 a.geometry.dispose();m.dispose();sky.dispose();
});
