import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import * as T from '../static/quarter/three.module.min.js';
import {GLTFLoader} from '../static/quarter/GLTFLoader.js';
import {inspectPart} from '../static/quarter/promenade/index.js';
import {checkHouse} from '../static/quarter/promenade/house.js';

const dir=new URL('../static/quarter/assets/',import.meta.url);
async function model(path){
 const bytes=await readFile(new URL(path+'.glb',dir));
 const {scene}=await new GLTFLoader().parseAsync(Uint8Array.from(bytes).buffer,dir.href);
 scene.updateMatrixWorld(true);
 return {scene,size:bytes.length};
}
const {scene:house,size}=await model('folio/house');

test('folio shell stays indexed and within its geometry and memory budget at all three levels',()=>{
 assert.equal(checkHouse(inspectPart(house,'folio-house')),house);
 const totals={base:0,middle:0,near:0};
 let meshes=0;
 const a=new T.Vector3(),b=new T.Vector3(),c=new T.Vector3(),n=new T.Vector3();
 house.traverse(o=>{
  if(!o.isMesh)return;
  meshes++;
  const g=o.geometry,lod=o.name.split('_')[1];
  const {position:p,uv,normal,color}=g.attributes,indices=g.index.array;
  assert.equal(indices.length%3,0);
  assert(indices.every(i=>i<p.count));
  for(const attr of [p,uv,normal,color]){
   assert.equal(attr.count,p.count);
   assert(attr.array.every(Number.isFinite));
  }
  for(let i=0;i<normal.count;i++)assert(Math.abs(n.fromBufferAttribute(normal,i).length()-1)<.001);
  let volume=0;
  for(let i=0;i<indices.length;i+=3){
   const j=indices[i],k=indices[i+1],r=indices[i+2];
   a.fromBufferAttribute(p,j);
   b.fromBufferAttribute(p,k).sub(a);
   c.fromBufferAttribute(p,r).sub(a);
   b.cross(c);
   assert(b.lengthSq()>1e-15,'degenerate triangle in '+o.name);
   volume+=b.dot(a)/6;
   n.fromBufferAttribute(normal,j).add(c.fromBufferAttribute(normal,k)).add(c.fromBufferAttribute(normal,r));
   assert(b.dot(n)>0,'winding/normal mismatch in '+o.name);
   const s=uv.getX(k)-uv.getX(j),t=uv.getY(k)-uv.getY(j);
   assert(Math.abs(s*(uv.getY(r)-uv.getY(j))-t*(uv.getX(r)-uv.getX(j)))>1e-13,'collapsed UV in '+o.name);
  }
  assert(volume>0,'inside-out mesh '+o.name);
  totals[lod]+=indices.length/3;
 });
 assert(size<9*1024*1024);
 assert(meshes<=20);
 assert(totals.base>0&&totals.base<38000);
 assert(totals.middle>0&&totals.near>0);
 assert(totals.base+totals.middle+totals.near<135000);
});

// Shoot both directions through the exported solid. Do not infer physical
// thickness from a material name, bounding box, or a double-sided material.
function span(object,x,y,slot){
 const hits=[];
 for(const side of [-1,1]){
  const origin=new T.Vector3(x,y,side*5);
  const beam=new T.Raycaster(origin,new T.Vector3(0,0,-side),0,10);
  for(const hit of beam.intersectObject(object,true)){
   if(hit.object.material.name===slot)hits.push(hit.point.z);
  }
 }
 assert(hits.length>=2,slot+' missing at '+x+','+y);
 const near=Math.max(...hits),far=Math.min(...hits);
 return {near,far,thickness:near-far};
}

test('a true opening separates the rebated jamb, sealed glass, deep liner and sloping sill',()=>{
 const glass=span(house,5.624,7.85,'Glazing');
 const frame=span(house,3.717,7.85,'Brass');
 const back=span(house,5.624,7.85,'Lining');
 const lip=span(house,4.829,6.928,'Brass');
 assert(Math.abs(glass.thickness-.032)<.0001);
 assert(frame.near-glass.near>.21&&frame.far<glass.far);
 assert(glass.far-back.near>.8);
 assert(lip.near-frame.near>.25);
 const pier=span(house,6.967,7.84,'Limestone');
 assert(pier.near>frame.near+.7);
});

test('the original door, inner screen and vestibule closure occupy separate depths',async()=>{
 const {scene}=await model('promenade/threshold');
 const outer=span(scene,.46,1.56,'Pane');
 const inner=span(house,.46,1.56,'Glazing');
 const back=span(house,.46,1.56,'Lining');
 assert(Math.abs(outer.thickness-.014)<.0001);
 assert(Math.abs(inner.thickness-.024)<.0001);
 assert(outer.far-inner.near>2.67);
 assert(inner.far-back.near>1.36);
 const base=house.getObjectByName('folio-house_base_Cove');
 assert(base.geometry.boundingBox.max.y>24.6);
 const plant=house.getObjectByName('folio-house_near_Brass');
 assert(plant.geometry.boundingBox.max.y>22.32);
});

test('an incomplete or substituted house is rejected before the lot is replaced',()=>{
 const copy=house.clone(true);
 const panes=copy.getObjectByName('folio-house_base_Glazing');
 panes.removeFromParent();
 assert.throws(()=>checkHouse(copy),/缺少/);
 panes.name='folio-house_base_Cove';
 copy.add(panes);
 assert.throws(()=>checkHouse(copy),/材质/);
});
