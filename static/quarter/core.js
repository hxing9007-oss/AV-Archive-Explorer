import * as T from './three.module.min.js';
import {GLTFLoader} from './GLTFLoader.js';
import {streetLight} from './dusk.js';

// Authored dimensions in metres. The portico and crown use the tower's site datum.
const models=[
 ['equinox','plaza-equinox',11.75,-23],
 ['portico','north-portico',14.882,0],
 ['lantern','north-lantern',38.65,0],
 ['loggia','north-loggia',5.739,0,8.5],
 ['rotunda','quay-rotunda',23.68,0]
];

export function prepare(root,height,z,f,maxAspect=2){
 const size=new T.Box3().setFromObject(root).getSize(new T.Vector3());
 if(!Number.isFinite(size.y)||size.y<=0||size.x/size.y>maxAspect)throw Error('模型尺度异常');
 root.scale.multiplyScalar(height/size.y);
 root.position.z+=z;
 const done=new Set();
 root.traverse(mesh=>{
  if(!mesh.isMesh)return;
  mesh.castShadow=mesh.receiveShadow=true;
  mesh.layers.enable(2);
  const g=mesh.geometry,m=mesh.material;
  if(!g.attributes.normal)g.computeVertexNormals();
  if(done.has(m))return;
  done.add(m);
  if(!m.isMeshStandardMaterial)throw Error('需要 PBR 材质');
  if(m.name==='Travertine'){
   m.map=f.stone.map;m.defines={...m.defines,MINERAL:1};
   m.normalMap=f.stone.normalMap;m.normalScale.set(.14,.14);
   m.roughnessMap=f.stone.roughnessMap;
  }
  if(m.metalness>.5){
   m.envMapIntensity=1.22;
   m.normalMap=f.stone.normalMap;m.normalScale.set(.023,.009);
   m.roughnessMap=f.stone.roughnessMap;
   m.defines={...m.defines,CAST_METAL:1};
  }
  streetLight(m);
 });
 return root;
}

export async function installCore(scene,f){
 const loader=new GLTFLoader();
 const ready={};
 await Promise.all(models.map(async ([key,id,h,z,maxAspect])=>{
  const abort=new AbortController(),timeout=setTimeout(()=>abort.abort(),12000);
  try{
   const url=new URL('./assets/'+id+'.glb',import.meta.url);
   const res=await fetch(url,{signal:abort.signal});
   if(!res.ok)throw Error('HTTP '+res.status);
   const gltf=await loader.parseAsync(await res.arrayBuffer(),new URL('.',url).href);
   scene.add(prepare(gltf.scene,h,z,f,maxAspect));
   ready[key]=true;
  }catch(error){
   console.warn('时城 · 使用原有结构',id,error);
  }finally{clearTimeout(timeout)}
 }));
 return ready;
}

export function quality(film,walking,flight,w,h,dpr,limit){
 const budget=film?(walking?1760000:4150000):(walking?(flight?1110000:820000):2600000);
 return {
  ratio: Math.min(film?Math.max(1.42,dpr):dpr,film?2:1.6,Math.sqrt(budget/(w*h)),limit/Math.max(w,h)),
  shadow:Math.min(film?3072:2048,limit),
  reflection:film?896:512
 };
}
