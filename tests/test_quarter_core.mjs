import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import * as T from '../static/quarter/three.module.min.js';
import {GLTFLoader} from '../static/quarter/GLTFLoader.js';
import {quality,prepare,installCore} from '../static/quarter/core.js';
import {fountain} from '../static/quarter/fountain.js';

test('pixel and shadow caps apply even on 4K displays',()=>{
 for(const [w,h,dpr] of [[1664,936,1],[3840,2160,2],[6000,3000,3]]){
  for(const film of [true,false]){
   const still=quality(film,false,true,w,h,dpr,4096);
   assert(w*h*still.ratio**2 <= (film?4150001:2600001));
   assert.equal(still.shadow,film?3072:2048);
   assert(still.ratio*w<=4096);
   assert(quality(film,true,true,w,h,dpr,4096).ratio<=still.ratio);
  }
 }
});

const f={stone:{normalMap:new T.Texture(),roughnessMap:new T.Texture(),map:new T.Texture()}};
const bytes=async name=>readFile(new URL('../static/quarter/assets/'+name+'.glb',import.meta.url));
test('real GLB meshes survive conversion, metric placement and material hookup',async()=>{
 for(const [id,h,z,min,max] of [['quay-rotunda',23.68,0,20,48],['north-loggia',5.739,0,-64,-52],['north-portico',14.882,0,-58,-51],['north-lantern',38.65,0,-77,-63],['plaza-equinox',11.75,-23,-26,-20]]){
  const data=await bytes(id);
  const {scene}=await new GLTFLoader().parseAsync(Uint8Array.from(data).buffer,'');
  scene.scale.setScalar(.01);
  prepare(scene,h,z,f,id==='north-loggia'?8.5:2);
  const bounds=new T.Box3().setFromObject(scene);
  assert(bounds.min.z>min && bounds.max.z<max);
  assert(Math.abs(bounds.max.y-bounds.min.y-h)<.001);
  scene.traverse(m=>{
   if(!m.isMesh)return;
   assert(m.material.isMeshStandardMaterial);
   assert(m.geometry.attributes.normal.array.every(Number.isFinite));
   assert(m.geometry.attributes.uv);
   assert(m.castShadow&&m.receiveShadow);
  });
 }
 assert.throws(()=>prepare(new T.Group(),1,0,f));
});

test('missing portico falls back independently without removing other models',async t=>{
 const data=await bytes('plaza-equinox');
 t.mock.method(globalThis,'fetch',async url=>url.href.includes('portico')?new Response('',{status:404}):new Response(url.href.includes('rotunda')?await bytes('quay-rotunda'):url.href.includes('lantern')?await bytes('north-lantern'):url.href.includes('loggia')?await bytes('north-loggia'):data));
 const warning=t.mock.method(console,'warn',()=>{});
 const group=new T.Group();
 assert.deepEqual(await installCore(group,f),{lantern:true,equinox:true,loggia:true,rotunda:true});
 assert.equal(warning.mock.callCount(),1);
 assert.equal(group.children.length,4);
});

function fountainFixture(t){
 const scene=new T.Scene(),normalMap=new T.Texture(),probe=new T.CubeTexture();
 const groups=new Map();
 fountain(scene,{
  road:{normalMap},
  geo(g,m){
   if(!groups.has(m))groups.set(m,[]);
   groups.get(m).push(g);
  },
  flush(){}
 },probe);
 const [drops]=scene.children;
 t.after(()=>{
  for(const [m,parts] of groups){
   for(const g of parts)g.dispose();
   m.dispose();
  }
  drops.geometry.dispose();drops.material.dispose();
  normalMap.dispose();probe.dispose();
 });
 return {groups,drops,normalMap,probe};
}

test('the two basins, spillways and every jet meet the water within the original kerb',t=>{
 const {groups,drops}=fountainFixture(t);
 const geometry=[...groups.values()].flat();
 const rings=geometry.filter(g=>g.type==='RingGeometry');
 assert.equal(rings.length,2);
 const floors=rings.map(g=>g.attributes.position.getY(0)).sort((a,b)=>a-b);
 const radius=p=>Math.hypot(p.x,p.z+23);
 const jets=geometry.filter(g=>g.type==='TubeGeometry');
 assert.equal(jets.length,36+48+88);
 for(const g of jets){
  const path=g.parameters.path;
  const start=path.getPoint(0),end=path.getPoint(1);
  const level=radius(start)<3.56?floors[1]:floors[0];
  assert(radius(start)>radius(end));
  assert(start.y<level&&end.y<level&&path.getPoint(.5).y>level+.1);
 }
 const sheets=geometry.filter(g=>g.type==='PlaneGeometry');
 assert.equal(sheets.length,24);
 for(const g of sheets){
  g.computeBoundingBox();
  assert(g.boundingBox.max.y>.69&&g.boundingBox.min.y<floors[0]);
 }
 for(const g of [...geometry,drops.geometry]){
  for(const attr of Object.values(g.attributes))assert(attr.array.every(Number.isFinite));
  const p=g.attributes.position;
  for(let i=0;i<p.count;i++){
   const r=Math.hypot(p.getX(i),p.getZ(i)+23);
   assert(r>.83&&r<8.75&&p.getY(i)>.13&&p.getY(i)<2.5);
  }
 }
});

test('fountain reuses the street capture, has a bounded draw budget and deterministic spray',t=>{
 const {groups,drops,normalMap,probe}=fountainFixture(t);
 assert.equal(groups.size,3);
 const triangles=[...groups.values()].flat().reduce((n,g)=>n+g.index.count/3,0);
 assert(triangles<33096); // The previous four tubes per nozzle alone cost this much.
 let captures=0;
 for(const m of groups.keys()){
  const shader={...T.ShaderLib.basic,uniforms:{}};
  m.onBeforeCompile(shader);
  assert.equal(shader.uniforms.grain.value,normalMap);
  if(shader.uniforms.reflections){
   captures++;
   assert.equal(shader.uniforms.reflections.value,probe);
  }
 }
 assert.equal(captures,1);
 assert(drops.isPoints&&!drops.material.depthWrite);
 assert(drops.geometry.attributes.position.count<12500);
 const repeat=fountainFixture(t).drops;
 for(const key of ['position','color','diameter']){
  assert.deepEqual(drops.geometry.attributes[key].array,repeat.geometry.attributes[key].array);
 }
 for(const height of [936,1329,936]){
  drops.onBeforeRender({domElement:{height}});
  assert.equal(drops.material.uniforms.screenHeight.value,height);
 }
});
