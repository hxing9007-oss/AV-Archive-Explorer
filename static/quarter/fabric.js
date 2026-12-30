import * as T from './three.module.min.js';
import {mergeGeometries} from './BufferGeometryUtils.js';

import {duskSky,streetLight,lamps} from './dusk.js';

export async function fabric(scene){
 const loader=new T.TextureLoader();
 const std=(color,roughness=.6,metalness=0,extra={})=>new T.MeshStandardMaterial({color,roughness,metalness,...extra});
 async function surface(id,scale,color,strength){
  const [map,normalMap,roughnessMap]=await Promise.all(['diff','nor_gl','rough'].map(async kind=>{
   const texture=await loader.loadAsync('./'+id+'_'+kind+'_1k.jpg');
   texture.wrapS=texture.wrapT=T.RepeatWrapping;texture.repeat.setScalar(1/scale);texture.anisotropy=8;
   return texture;
  }));
  map.colorSpace=T.SRGBColorSpace;
  normalMap.colorSpace=roughnessMap.colorSpace=T.NoColorSpace;
  return std(color,.96,0,{map,normalMap,roughnessMap,normalScale:new T.Vector2(strength,strength)});
 }
 const [trunk,silks,roastery,atelier,foyer,zelkova,coast,bays,cypress,petals,rooms,road,paving,stone,sky]=await Promise.all([
  surface('assets/bark_willow_02',1,0xbda894,.85).catch(()=>{
   console.warn('树皮材质缺失，沿用原枝干材质');return null;
  }),
  loader.loadAsync('./assets/silks.png').catch(()=>{console.warn('灯箱纹理未加载，保留建筑立面');return null;}),
  loader.loadAsync('./roastery.png'),loader.loadAsync('./atelier.png'),loader.loadAsync('./foyer.png'),loader.loadAsync('./zelkova.png'),loader.loadAsync('./coast.png'),loader.loadAsync('./bays.png'),
  loader.loadAsync('./cypress.png'),loader.loadAsync('./sakura.png'),loader.loadAsync('./rooms.png'),
  surface('asphalt_02',5,0xb8bfc8,.62),surface('pavement_03',4,0xe0e3e6,.36),
  surface('concrete_wall_004',5,0xfff6e7,.32),
  fetch('./kloppenheim_06.jpg').then(r=>r.blob()).then(blob=>createImageBitmap(blob,{resizeWidth:4096,resizeHeight:2048,imageOrientation:'flipY'}))
 ]);
 if(silks){silks.colorSpace=T.SRGBColorSpace;silks.anisotropy=4;}
 roastery.colorSpace=T.SRGBColorSpace;roastery.anisotropy=4;
 atelier.wrapS=atelier.wrapT=T.RepeatWrapping;
 atelier.colorSpace=T.SRGBColorSpace;atelier.anisotropy=4;
 bays.wrapS=bays.wrapT=T.MirroredRepeatWrapping; bays.anisotropy=4;
 foyer.colorSpace=zelkova.colorSpace=coast.colorSpace=bays.colorSpace=cypress.colorSpace=petals.colorSpace=rooms.colorSpace=T.SRGBColorSpace;
 rooms.anisotropy=4;
 const panorama=new T.Texture(sky);
 panorama.mapping=T.EquirectangularReflectionMapping;panorama.colorSpace=T.SRGBColorSpace;panorama.needsUpdate=true;
 duskSky(scene,panorama,coast);
 // Keep full sky detail on screen; the much smaller radiance image feeds the roughness mip chain.
 const radiance=new T.Texture(await createImageBitmap(sky,{resizeWidth:512,resizeHeight:256,resizeQuality:'high'}));
 radiance.mapping=panorama.mapping;radiance.colorSpace=T.SRGBColorSpace;
 radiance.needsUpdate=true;scene.environment=radiance;
 const bulb=lamps(scene);
 road.roughness=1;paving.roughness=.96;
 paving.defines={...paving.defines,STONE_APRON:1};
 road.defines={...road.defines,DRY_ASPHALT:1};
 const finish=(color,r,m,relief=.11)=>std(color,r,m,{
  map:m<.25?stone.map:null,defines:m<.25?{MINERAL:1}:{BRUSHED:1},
  roughnessMap:stone.roughnessMap,normalMap:stone.normalMap,
  normalScale:m<.25?new T.Vector2(relief,relief):new T.Vector2(relief*.46,relief*.13)
 });
 let seed=7963;
 const rand=()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/4294967296);
 const V=(...a)=>new T.Vector3(...a);
 const batches=new Map(),parts=new Map();
 const profile=new T.BoxGeometry(),round=new T.CylinderGeometry(1,1,1,12);
 // Slender joints end inside the adjoining member. Omit hidden cap fans.
 const wire=new T.CylinderGeometry(1,1,1,6,1,true);
 function instance(shape,m,x,y,z,w,h,d,rotation=0,tint=null){
  if(!batches.has(shape))batches.set(shape,new Map());
  const group=batches.get(shape);
  if(!group.has(m))group.set(m,[]);
  const q=typeof rotation==='number'?new T.Quaternion().setFromAxisAngle(V(0,1,0),rotation):rotation;
  const matrix=new T.Matrix4().compose(V(x,y,z),q,V(w,h,d));
  if(tint)matrix.tint=tint;
  group.get(m).push(matrix);
 }
 const trim=(...args)=>instance(profile,...args);
 function rod(m,a,b,r){
  const delta=b.clone().sub(a),mid=a.clone().lerp(b,.5);
  instance(r<=.074?wire:round,m,...mid.toArray(),r,delta.length(),r,new T.Quaternion().setFromUnitVectors(V(0,1,0),delta.normalize()));
 }
 function geo(g,m){
  if(!parts.has(m))parts.set(m,[]);
  parts.get(m).push(g.index?g.toNonIndexed():g);
 }
 function add(obj,mirror){
  if(mirror && !obj.material.defines?.CANAL)obj.layers.enable(2);
  if(obj.material.isMeshStandardMaterial)streetLight(obj.material);
  obj.castShadow=!obj.material.transparent && !obj.material.isMeshBasicMaterial;
  obj.receiveShadow=true;
  scene.add(obj);
 }
 function flush(mirror=false){
  for(const [shape,group] of batches)for(const [m,mats] of group){
   const mesh=new T.InstancedMesh(shape,m,mats.length);
   mats.forEach((mat,i)=>{
    mesh.setMatrixAt(i,mat);
    if(mat.tint)mesh.setColorAt(i,mat.tint);
   });add(mesh,mirror);
  }
  for(const [m,gs] of parts){
   const mesh=new T.Mesh(mergeGeometries(gs),m);add(mesh,mirror);
   gs.forEach(g=>g.dispose());
  }
  batches.clear();parts.clear();
 }
 function floor(m,x,y,z,w,d){
  const g=new T.PlaneGeometry(w,d).rotateX(-Math.PI/2).translate(x,y,z);
  const {uv,position:p}=g.attributes;
  for(let i=0;i<p.count;i++)uv.setXY(i,p.getX(i),p.getZ(i));
  geo(g,m);
 }
 // Tangent points around a rounded footprint, sampled at actual facade bay intervals.
 function rim(w,d,r,spacing=1.55){
  const points=[];
  for(let i=0;i<4;i++){
   const a=i*Math.PI/2,dx=Math.cos(a),dz=Math.sin(a);
   const half=(i%2?w:d)/2-r, radius=(i%2?d:w)/2;
   const n=Math.max(1,Math.round(2*half/spacing));
   for(let j=0;j<n;j++){
    const u=half*(2*j/n-1);
    points.push([radius*dx-u*dz,radius*dz+u*dx,a]);
   }
   const k=Math.max(5,Math.ceil(2.5*r));
   for(let j=0;j<k;j++){
    const t=a+j*Math.PI/(2*k);
    points.push([(radius-r)*dx-half*dz+r*Math.cos(t),(radius-r)*dz+half*dx+r*Math.sin(t),t]);
   }
  }
  return points;
 }
 function shell(m,x,z,ring,y,h,offset=0,cap=false,opening=null){
  const v=[],uv=[];
  let u=0;
  const expanded=ring.map(([a,b,t])=>[a+offset*Math.cos(t),b+offset*Math.sin(t)]);
  const put=(p,level,dist)=>{v.push(x+p[0],level,z+p[1]);uv.push(dist,level);};
  expanded.forEach((p,i)=>{
   const q=expanded[(i+1)%ring.length],end=u+(m.userData.windowBays?1:Math.hypot(q[0]-p[0],q[1]-p[1]));
    if(opening?.(ring[i],ring[(i+1)%ring.length])){u=end;return;}
   put(p,y,u);put(p,y+h,u);put(q,y,end);
   put(q,y,end);put(p,y+h,u);put(q,y+h,end);
   if(cap){
    // Use planar metre-scale UVs on stone roofs instead of side-wall strip coordinates.
    const horizontal=(pt,e)=>{v.push(x+pt[0],e,z+pt[1]);uv.push(pt[0],pt[1]);};
    horizontal([0,0],y+h);horizontal(q,y+h);horizontal(p,y+h);
    horizontal([0,0],y);horizontal(p,y);horizontal(q,y);
   }
   u=end;
  });
  const g=new T.BufferGeometry();
  g.setAttribute('position',new T.Float32BufferAttribute(v,3));
  g.setAttribute('uv',new T.Float32BufferAttribute(uv,2));g.computeVertexNormals();geo(g,m);
 }
 return {trunk,silks,roastery,atelier,foyer,zelkova,coast,bays,cypress,petals,rooms,std,finish,bulb,rand,V,trim,instance,rod,geo,floor,rim,shell,flush,road,paving,stone};
}
