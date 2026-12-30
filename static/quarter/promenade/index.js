import * as T from '../three.module.min.js';
import {GLTFLoader} from '../GLTFLoader.js';
import {mergeGeometries} from '../BufferGeometryUtils.js';
import {finishes} from './surfaces.js';
import {decorate,foil} from './graphics.js';
import {checkHouse,fitHouse,captureFolio} from './house.js';
import {beds} from '../esplanade.js';

// Keep silhouettes and glazing. Drop only subordinate fittings, well outside the
// walk-up range. Different enter/leave thresholds prevent jitter at a boundary.
export function detailBand(metres,old=0){
 if(metres<(old===2?32:26))return 2;
 if(metres<(old>=1?79:68))return 1;
 return 0;
}
const tiers={base:0,middle:1,near:2};
const modules={
 'folio-house':[42.574,25.781,25.231],
 threshold:[4.36,3.362,3.307],
 'lumen-arc':[25.14,5.244,4.049],
 'folio-vault':[30.26,5.244,4.302],
 'folio-shelf':[3.86,2.43,1.039],
 'folio-walk':[4.485,.058,28.8],
 'folio-bed':[5.192,1.507,1.737],
 'quay-light':[.476,4.027,.476],
 'garden-seat':[4.228,1.127,2.538],
 'quay-walk':[5.527,.131,30.96],
 zelkova:[5.4,6.592,5.094]
};
const directory=new URL('../assets/promenade/',import.meta.url);
const fronts=[
 {slot:4,style:1,id:'lumen-arc',piers:[2.075,7.15,12.18]},
 {slot:3,style:3,id:'folio-vault',piers:[2.075,6.96,10.42,14.74]}
];

export function inspectPart(root,id){
 const box=new T.Box3().setFromObject(root);
 const [w,h,length]=modules[id];
 const span=box.getSize(new T.Vector3());
 if(!Number.isFinite(span.length())||Math.abs(span.x-w)>.12||Math.abs(span.y-h)>.13||
    span.z<.02||Math.abs(span.z-length)>.07||box.min.y<-.02||box.min.y>.5)throw Error('模型尺寸不符 '+id);
 let count=0;
 root.traverse(o=>{
  if(!o.isMesh)return;
  const a=o.geometry.attributes;
  if(!a.normal||!a.uv||!a.color||!o.material.isMeshStandardMaterial||!o.name.startsWith(id+'_')||
     !Object.hasOwn(tiers,o.name.split('_')[1]))throw Error('模型缺少属性 '+id);
  count++;
 });
 if(!count)throw Error('空模型 '+id);
 return root;
}

// Millwork in the same reveal shares a transform, a culling box and a detail
// level. Batch opaque pieces only. Glass retains its own sorting origin.
function batchFront(front,owned){
 const batches=new Map();
 front.updateMatrixWorld(true);
 const inverse=front.matrixWorld.clone().invert();
 front.traverse(o=>{
  if(!o.isMesh||o.material.transparent||!o.geometry.attributes.color)return;
  const key=o.name.split('_')[1]+'_'+o.material.name;
  if(!batches.has(key))batches.set(key,[]);
  batches.get(key).push(o);
 });
 for(const [key,parts] of batches){
  if(parts.length<2)continue;
  const copies=parts.map(o=>o.geometry.clone().applyMatrix4(new T.Matrix4().multiplyMatrices(inverse,o.matrixWorld)));
  const g=mergeGeometries(copies);
  for(const copy of copies)copy.dispose();
  if(!g)continue;
  const mesh=new T.Mesh(g,parts[0].material);
  mesh.name='shop_'+key;mesh.receiveShadow=true;mesh.castShadow=parts[0].castShadow;
  for(const o of parts)o.removeFromParent();
  owned.add(g);front.add(mesh);
 }
}

export async function loadPromenade(city,f){
 const loader=new GLTFLoader(),owned=new Set(),images=new Set();
 const probe={value:null},instances=[],models={},textures={},block=new T.Group();
 const frustum=new T.Frustum(),projection=new T.Matrix4();
 block.name='eastern-promenade';
 async function fetchPart(path){
  const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),12000);
  try{
   const res=await fetch(new URL(path,directory),{signal:controller.signal});
   if(!res.ok)throw Error('HTTP '+res.status);
   return await res.arrayBuffer();
  }finally{clearTimeout(timer);}
 }
 async function model(id){
   const path=id==='folio-house'?'../folio/house.glb':id+'.glb';
  let root;
  try{
   root=(await loader.parseAsync(await fetchPart(path),directory.href)).scene;
   root.traverse(o=>{if(o.isMesh){owned.add(o.geometry);owned.add(o.material);}});
   inspectPart(root,id);
   models[id]=id==='folio-house'?checkHouse(root):root;
  }catch(error){console.warn('时城沿街构件缺失，保留原有结构',id,error);}
 }
 async function image(path,linear=false,period=0){
  const bytes=await fetchPart('surfaces/'+path);
  const bitmap=await createImageBitmap(new Blob([bytes]),{imageOrientation:'flipY'});
  const t=new T.Texture(bitmap);
  images.add(bitmap);owned.add(t);
  if(period){
   t.wrapS=t.wrapT=T.RepeatWrapping;
   t.repeat.setScalar(1/period);
  }
  if(!linear)t.colorSpace=T.SRGBColorSpace;
  t.anisotropy=4;t.needsUpdate=true;
  return t;
 }
 async function surface(key,name,period){
  try{
   const layers=await Promise.allSettled(['diff','nor_gl','rough'].map((suffix,i)=>
    image(name+'_'+suffix+'_1k.jpg',i>0,period)));
   const failure=layers.find(l=>l.status==='rejected');
   if(failure)throw failure.reason;
   const [map,normalMap,roughnessMap]=layers.map(l=>l.value);
   textures[key]={map,normalMap,roughnessMap};
  }catch(err){console.warn('时城沿街贴图缺失，沿用石材',name,err);}
 }
 await Promise.all([
  ...Object.keys(modules).map(model),
  surface('walnut','walnut_veneer',1.8),surface('marble','marble_01',3.67),
  surface('granite','rock_01',2.5),
  image('lumen-back.png').then(t=>textures.cafe=t).catch(e=>console.warn('咖啡馆背柜沿用旧图',e)),
 ]);
 // A missing shell falls back to the previous west shop and procedural upper floors.
 const folio=!!(models['folio-house']&&models['folio-shelf']&&models['folio-vault']&&
  models.threshold&&city.lots.some(l=>l.slot===3));
 if(!folio&&models['folio-vault']&&models['folio-shelf']&&models.threshold){
  await image('folio-back.png').then(t=>textures.library=t).catch(e=>console.warn('书店背柜沿用旧图',e));
 }
 let house;
 if(models['folio-shelf']&&models['folio-vault']&&models.threshold)textures.foil=foil(owned);
 const materials=finishes(f,textures,probe);
 const active=new Set(),solids=[],lights=[],doors=[];
 function part(id,flower=false){
  const root=models[id].clone(true);
  root.traverse(o=>{
   if(!o.isMesh)return;
   const name=o.material.name;
   o.material=materials.get(flower&&name==='Twig'?'PetalTwig':name);
   o.castShadow=o.name.includes('_base_')&&!o.material.transparent&&!o.material.isMeshBasicMaterial;
   o.receiveShadow=true;
  });
  return root;
 }
 function register(root){
  const groups=[[],[],[]];
  root.traverse(o=>{
   if(o.isMesh)groups[tiers[o.name.split('_')[1]]??0].push(o);
  });
  root.updateMatrixWorld(true);
  block.add(root);
  instances.push({root,groups,box:new T.Box3().setFromObject(root),level:-1});
 }
 function street(id,x,y,z,angle=0,scale=1){
  const item=part(id);
  item.rotation.y=angle;item.scale.setScalar(scale);
  item.position.set(x,y,z);register(item);
 }
 for(const {slot,style,id,piers} of fronts){
  const lot=city.lots.find(l=>l.slot===slot);
  if(!lot||!models[id]||!models.threshold)continue;
  if(style===3&&!models['folio-shelf'])continue;
  const root=new T.Group();
  root.name='front-'+slot;
  root.rotation.y=lot.yaw;
  root.position.set(lot.x+Math.sin(lot.yaw)*lot.d/2,0,lot.z+Math.cos(lot.yaw)*lot.d/2);
  root.add(part(id),part('threshold'));
  if(style===3){
   const shelf=part('folio-shelf');
   shelf.position.x=-4.5175;root.add(shelf);
  }
  batchFront(root,owned);
  decorate(root,style,lot.tenant?.name,textures,f,owned,folio);
  if(style===3&&folio){
   house=models['folio-house'];
   house.name='folio-house';
   house.position.copy(root.position);
   house.quaternion.copy(root.quaternion);
   fitHouse(house,f,textures,probe,owned);
   register(house);
  }
  doors.push(root.position);
  for(const offset of piers)for(const side of [-1,1]){
   const point=root.localToWorld(new T.Vector3(offset*side,0,.29));
   solids.push({x:point.x,z:point.z,width:.58,depth:.69});
  }
  register(root);active.add(style);
 }
 const seats=!!(active.has(1)&&models['garden-seat']&&models.zelkova);
 const lamps=!!(active.has(1)&&models['quay-light']);
 const walk=!!(active.has(1)&&models['quay-walk']);
 if(walk)street('quay-walk',21.89,0,24.055);
 if(seats){
  for(const i of [3,4]){
   const [x,z]=beds[i],size=i===3?1:.92;
   street('garden-seat',x,0,z,Math.PI/2);
   street('zelkova',x-.21,(1-size)*.49,z,i===3?.37:2.31,size);
  }
 }
 // One static instance buffer for each material/tier per side of the crossing.
 // Separate bounds keep the other end of the block eligible for culling.
 function lampRow(points){
  const row=new T.Group(),model=part('quay-light'),shift=new T.Matrix4();
  model.updateMatrixWorld(true);
  model.traverse(o=>{
   if(!o.isMesh)return;
   const batch=new T.InstancedMesh(o.geometry,o.material,points.length);
   batch.name=o.name;batch.receiveShadow=true;batch.castShadow=o.castShadow;
   points.forEach(([x,z],i)=>batch.setMatrixAt(i,shift.makeTranslation(x,0,z).multiply(o.matrixWorld)));
   batch.computeBoundingSphere();row.add(batch);owned.add(batch);
  });
  for(const [x,z] of points){
   solids.push({x,z,width:.41,depth:.41});
   lights.push(x,3.816,z);
  }
  register(row);
 }
 if(lamps)lampRow([6.66,15.62,29.83,40.29].map(z=>[22.46,z]));
 const libraryLights=!!(active.has(3)&&models['quay-light']);
 if(libraryLights)lampRow([[22.67,-37.44],[23.94,-31.36],[23.94,-15.91],[22.67,-8.67]]);
 const libraryBed=!!(active.has(3)&&models['folio-bed']);
 if(libraryBed)for(const z of [-36,-10])street('folio-bed',24.83,0,z,z===-36?-Math.PI/2:Math.PI/2);
 const libraryWalk=!!(active.has(3)&&models['folio-walk']);
 if(libraryWalk)street('folio-walk',24,0,-23);
 const libraryTrees=!!(active.has(3)&&models.zelkova);
 if(libraryTrees){
  for(const j of [2,3,4]){
   const root=part('zelkova',j!==3);
   const height=[.83,.965,.795][j-2];
   root.position.set(25+Math.sin(j),.151-height*.495,-40+6.5*j);
   root.rotation.y=j*2.31;root.scale.set(j===3?.88:1.008,height,j===3?.88:1.049);
   register(root);
  }
 }
 return {
  seats,lamps,lights,walk,libraryLights,libraryTrees,libraryBed,libraryWalk,
  folio,capture:scene=>captureFolio(house,scene),
  hasFront:style=>active.has(style),
  stepAt(x,z){
   for(const p of doors){
    const offset=Math.abs(z-p.z),depth=p.x-x;
    if(offset>2.24||depth>1.3||depth<0)continue;
    const up=(edge,span)=>T.MathUtils.smoothstep(edge-depth,-.14,.14)*
      (1-T.MathUtils.smoothstep(offset,span-.12,span+.06));
    return .086*up(1.125,2.18)+.081*up(.68,2.105);
   }
   return 0;
  },
  mount(scene,cube,world){
   probe.value=cube;
   world.solids.push(...solids);
   scene.add(block);
  },
  uploadTextures(renderer){
   for(const object of owned)if(object.isTexture)renderer.initTexture(object);
  },
  update(position,camera,shadowPass=false){
   if(camera&&!shadowPass){
    camera.updateMatrixWorld();
    frustum.setFromProjectionMatrix(projection.multiplyMatrices(camera.projectionMatrix,camera.matrixWorldInverse));
   }
   for(const item of instances){
    // A bounding sphere for a 30 m frontage can contain the camera even when
    // the entire front is behind it. Keep all casters during shadow rebuilds.
    item.root.visible=!camera||shadowPass||frustum.intersectsBox(item.box);
    if(!item.root.visible)continue;
    const next=detailBand(item.box.distanceToPoint(position),item.level);
    if(next===item.level)continue;
    for(const k of [1,2])for(const mesh of item.groups[k])mesh.visible=next>=k;
    item.level=next;
   }
  },
  dispose(){
   block.removeFromParent();block.clear();
   instances.length=0;
   for(const object of owned)object.dispose();
   for(const bitmap of images)bitmap.close();
   owned.clear();images.clear();materials.dispose();probe.value=null;
  }
 };
}
