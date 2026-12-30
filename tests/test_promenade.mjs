import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile,readdir} from 'node:fs/promises';
import * as T from '../static/quarter/three.module.min.js';
import {GLTFLoader} from '../static/quarter/GLTFLoader.js';
import {plan} from '../static/quarter/plan.mjs';
import {blocked,indexCollision} from '../static/chrono-walk.mjs';
import {detailBand,inspectPart,loadPromenade} from '../static/quarter/promenade/index.js';

const dir=new URL('../static/quarter/assets/promenade/',import.meta.url);
const houseFile='../folio/house.glb';
const rootFor=async id=>{
 const bytes=await readFile(new URL(id+'.glb',dir));
 return (await new GLTFLoader().parseAsync(Uint8Array.from(bytes).buffer,dir.href)).scene;
};
const city=plan({items:Array.from({length:185},(_,slot)=>({name:'Studio '+slot,count:185-slot,slot}))});

test('ten local Blender modules have metric bounds, tiers, indexed triangles, normals, tint and UV',async()=>{
 const files=(await readdir(dir)).filter(n=>n.endsWith('.glb'));
 assert.equal(files.length,10);
 let triangles=0,base=0;
 for(const file of files){
  const id=file.slice(0,-4),root=await rootFor(id);
  assert.equal(inspectPart(root,id),root);
  const layers=new Set();
  root.traverse(o=>{
   if(!o.isMesh)return;
   const part=o.name.split('_')[1];
   layers.add(part);
   const g=o.geometry,attributes=g.attributes;
   assert.equal(g.index.count%3,0);
   assert(g.index.array.every(i=>i<attributes.position.count));
   for(const name of ['position','normal','color','uv']){
    assert.equal(attributes[name].count,attributes.position.count);
    assert(attributes[name].array.every(Number.isFinite));
   }
   assert.equal(o.name.split('_')[2],o.material.name);
   triangles+=g.index.count/3;
   if(part==='base')base+=g.index.count/3;
  });
  assert(layers.has('near')&&layers.has('middle'),id);
  if(id!=='folio-walk')assert(layers.has('base'));
 }
 assert(triangles<215000);
 assert(base<70000&&base<triangles*.4);
});

test('mis-scaled or substituted assets cannot hide the existing front',async()=>{
 const root=await rootFor('threshold');
 root.scale.setScalar(.01);
 assert.throws(()=>inspectPart(root,'threshold'),/尺寸/);
 root.scale.setScalar(1);
 root.children[0].geometry.deleteAttribute('normal');
 assert.throws(()=>inspectPart(root,'threshold'),/属性/);
 assert.throws(()=>inspectPart(new T.Group(),'lumen-arc'));
});

test('two dead bands keep detail stable while walking back across a boundary',()=>{
 const distances=[100,68,67,68,78.95,35,26,25,26,31.95,32,31,78.91,79,78,67,0,200];
 let tier=0;
 assert.deepEqual(distances.map(d=>tier=detailBand(d,tier)),[0,0,1,1,1,1,1,2,2,2,1,1,1,0,0,1,2,0]);
});

async function fixture(t,missing=[]){
 const pending=new Set(),calls=[];
 const bitmap=globalThis.createImageBitmap,dom=globalThis.document;
 t.after(()=>{
  if(bitmap)globalThis.createImageBitmap=bitmap;else delete globalThis.createImageBitmap;
  if(dom)globalThis.document=dom;else delete globalThis.document;
 });
 globalThis.createImageBitmap=async blob=>{
  assert(blob.size>0);
  const next={close(){assert(pending.delete(next));}};
  pending.add(next);return next;
 };
 const brush=new Proxy({},{get:(target,k)=>target[k]??(()=>{})});
 globalThis.document={createElement:()=>({getContext:()=>brush})};
 const warnings=t.mock.method(console,'warn',()=>{});
 t.mock.method(globalThis,'fetch',async url=>{
  const isHouse=url.href===new URL(houseFile,dir).href;
  assert(isHouse||url.href.startsWith(dir.href));
  const path=isHouse?houseFile:url.href.slice(dir.href.length);calls.push(path);
  return missing.includes(path)?new Response('',{status:404}):new Response(await readFile(url));
 });
 const stone={map:new T.Texture(),normalMap:new T.Texture(),roughnessMap:new T.Texture()};
 const f={stone,road:stone,trunk:stone,petals:new T.Texture(),zelkova:new T.Texture(),
  roastery:new T.Texture(),foyer:new T.Texture()};
 const scene=new T.Scene(),world={bounds:{minX:-80,maxX:80,minZ:-80,maxZ:80},solids:[]};
 const before=JSON.stringify(city.lots);
 const kit=await loadPromenade(city,f);
 kit.mount(scene,new T.CubeTexture(),world);
 assert.equal(JSON.stringify(city.lots),before);
 const fallback=missing.includes(houseFile)&&!missing.some(n=>['threshold.glb','folio-shelf.glb','folio-vault.glb'].includes(n));
 assert.equal(calls.includes('surfaces/folio-back.png'),fallback);
 assert.equal(calls.length,fallback?22:21);
 assert.equal(new Set(calls).size,calls.length);
 assert.equal(warnings.mock.callCount(),missing.length);
 t.after(()=>{kit.dispose();assert.equal(pending.size,0);assert.equal(scene.children.length,0)});
 return {scene,kit,world,calls,f};
}

test('the first-frame texture upload uses every unique owned texture without another fetch',async t=>{
 const {kit,calls}=await fixture(t);
 const requests=calls.slice(),uploaded=new Set();
 kit.uploadTextures({initTexture(texture){
  assert(texture.isTexture);
  assert(!uploaded.has(texture));
  uploaded.add(texture);
 }});
 assert(uploaded.size>=10);
 assert.deepEqual(calls,requests);
});

test('two storefronts share the threshold, materials and lamps while keeping both map arrivals open',async t=>{
 const {scene,kit,world,calls}=await fixture(t);
 for(const style of [1,3])assert(kit.hasFront(style));
 for(const style of [0,2,4])assert(!kit.hasFront(style));
 assert(kit.folio&&kit.seats&&kit.lamps&&kit.libraryTrees&&kit.walk&&kit.libraryWalk);
 assert.equal(kit.lights.length,8*3);
 const batches=[];
 scene.traverse(o=>{if(o.isInstancedMesh)batches.push(o)});
 assert.equal(batches.length,8);assert(batches.every(o=>o.count===4));
 indexCollision(world);
 for(const [slot,x,z] of [[3,28,-23],[4,27,22]]){
  const lot=city.lots[slot],root=scene.getObjectByName('front-'+slot);
  assert.deepEqual(root.position.toArray(),[x,0,z]);
  assert.equal(root.rotation.y,lot.yaw);
  assert(!blocked(lot.px,lot.pz,world));
  assert(!blocked(x-.51,z,world));assert(blocked(x-.51,z+2.075,world));
  assert(Math.abs(kit.stepAt(x-.51,z)-.167)<1e-5);
  assert(Math.abs(kit.stepAt(x-.91,z)-.086)<1e-5);
  assert.equal(kit.stepAt(x-1.36,z),0);
  assert.equal(kit.stepAt(x-.65,z+2.4),0);
 }
 assert(blocked(22.46,15.62,world));assert(blocked(23.94,-31.36,world));
 const front=scene.getObjectByName('front-4'),visible=new Set();
 const levels=distance=>{
  kit.update(new T.Vector3(23,distance,22));visible.clear();
  front.traverseVisible(o=>{if(o.isMesh)visible.add(o.name.split('_')[1])});
  return [...visible].sort();
 };
 assert.deepEqual(levels(104),['base']);
 assert.deepEqual(levels(47),['base','middle']);
 assert.deepEqual(levels(1.86),['base','middle','near']);
 assert.equal(calls.length,21);
 const camera=new T.PerspectiveCamera(62,1,.07,200);
 camera.position.set(23,1.86,22);camera.lookAt(-2,1.86,22);
 kit.update(camera.position,camera);assert.equal(front.visible,false);
 kit.update(camera.position,camera,true);assert.equal(front.visible,true);
});

test('a missing display or a partial texture set falls back without disabling the other address',async t=>{
 const {scene,kit}=await fixture(t,['folio-shelf.glb','surfaces/rock_01_diff_1k.jpg']);
 assert(!kit.folio&&!kit.hasFront(3)&&!kit.libraryTrees&&!kit.libraryLights&&!kit.libraryWalk);
 assert(kit.hasFront(1)&&kit.walk&&kit.seats);
 assert.equal(scene.getObjectByName('front-3'),undefined);
 assert(scene.getObjectByName('front-4'));
});

test('an incomplete planter keeps old planting and a missing shared threshold leaves both originals',async t=>{
 await t.test('tree',async t=>{
  const {kit}=await fixture(t,['zelkova.glb']);
  assert(kit.hasFront(1)&&kit.hasFront(3));assert(!kit.seats&&!kit.libraryTrees);
 });
 await t.test('door',async t=>{
  const {kit,world}=await fixture(t,['threshold.glb']);
  assert(!kit.hasFront(1)&&!kit.hasFront(3));
  assert.equal(world.solids.length,0);assert.equal(kit.stepAt(26.4,22),0);
 });
});

test('only lot three carries the house, with matching arrival, probe, hysteresis and disposal',async t=>{
 const {scene,kit}=await fixture(t);
 const house=scene.getObjectByName('folio-house'),front=scene.getObjectByName('front-3');
 assert(house&&front);
 assert.deepEqual(house.position.toArray(),front.position.toArray());
 assert.deepEqual(house.quaternion.toArray(),front.quaternion.toArray());
 assert(!scene.getObjectByName('front-4').getObjectByName('folio-house'));
 const group=new T.Scene();
 const cleanup=kit.capture(group);
 assert.equal(group.children.length,1);
 const snapshot=group.children[0],proxies=new Set(),released=new Set();
 assert.deepEqual(snapshot.position.toArray(),front.position.toArray());
 assert.deepEqual(snapshot.quaternion.toArray(),front.quaternion.toArray());
 snapshot.traverseVisible(o=>{
  if(!o.isMesh)return;
  assert(o.name.includes('_base_')&&!o.name.endsWith('Glazing'));
  assert(o.material.isMeshBasicMaterial);
  assert.equal(o.geometry,house.getObjectByName(o.name).geometry);
  proxies.add(o.material);
 });
 assert.equal(proxies.size,2);
 for(const material of proxies)material.addEventListener('dispose',()=>released.add(material));
 cleanup();
 assert.equal(group.children.length,0);
 assert.deepEqual(proxies,released);
 const bounds=new T.Box3().setFromObject(house);
 function visible(d){
  kit.update(new T.Vector3(33,bounds.max.y+d,-23));
  const tiers=new Set();
  house.traverseVisible(o=>{if(o.isMesh)tiers.add(o.name.split('_')[1]);});
  assert(tiers.has('base'));
  return tiers.size;
 }
 assert.deepEqual([95,67,68,31,25,26,31,33,78,80,78,66,24].map(visible),[1,2,2,2,3,3,3,2,2,1,1,2,3]);
});

test('losing only the envelope retains the original millwork and the fallback bookshop',async t=>{
 const {scene,kit}=await fixture(t,[houseFile]);
 assert(!kit.folio&&kit.hasFront(1)&&kit.hasFront(3));
 assert(kit.libraryLights&&kit.libraryTrees&&kit.libraryWalk);
 assert.equal(scene.getObjectByName('folio-house'),undefined);
 assert.equal(kit.capture(scene),undefined);
});

test('unmount frees owned resources once and keeps the shared city bark and cutout maps',async t=>{
 const {kit,scene,f}=await fixture(t);
 const released=new Set(),items=new Set();
 scene.traverse(o=>{
  if(!o.isMesh)return;
  items.add(o.material);items.add(o.geometry);
  if(o.isInstancedMesh)items.add(o);
 });
 for(const object of items)object.addEventListener('dispose',()=>{
  assert(!released.has(object));released.add(object);
 });
 const borrowed=[f.stone.map,f.stone.normalMap,f.stone.roughnessMap,f.zelkova,f.petals,f.roastery,f.foyer];
 for(const m of borrowed)m.addEventListener('dispose',()=>assert.fail('released a shared city texture'));
 kit.dispose();kit.dispose();
 assert.equal(released.size,items.size);
});
