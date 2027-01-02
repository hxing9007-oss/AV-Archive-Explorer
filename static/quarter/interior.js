import * as T from './three.module.min.js';
import {GLTFLoader} from './GLTFLoader.js';

const $=id=>document.getElementById(id);
const Y=new T.Vector3(0,1,0);
import {floors,walk,nearby} from './interior-layout.mjs';
import {illuminate,surfaces} from './interior-light.js';
import {reception} from './exhibit.js';
import {exhibits} from './interior-exhibits.js';
import {chronology} from './interior-history.js';
import {readJSON} from './exhibit.js';
function release(scene){
 const owned=new Set();
 scene.traverse(o=>{
  if(o.geometry)owned.add(o.geometry);
  if(o.material){
   for(const m of [o.material].flat()){
    owned.add(m);
    for(const v of Object.values(m))if(v?.isTexture&&!v.userData.finish)owned.add(v);
   }
  }
 });
 for(const item of owned)item.dispose();
 scene.clear();
}
async function loadLevel(id,context){
 const spec=floors[id],scene=new T.Scene(),camera=new T.PerspectiveCamera(64,1,.045,90);
 const slots=id==='atrium'?null:await readJSON('./assets/interiors/'+id+'.json');
 const asset=await new GLTFLoader().loadAsync('./assets/interiors/'+id+'.glb');
 scene.add(asset.scene);
 let lights;
 try{lights=await illuminate(scene,camera,id,context)}
 catch(error){release(scene);throw error}
 const p=camera.position;
 const controller=new AbortController();
 const ray=new T.Raycaster();
 const collection=id==='history'?chronology(scene,camera,slots,context):
  slots?exhibits(scene,camera,id,slots,context):null;
 const panels=collection?.panels??reception(scene,context,controller.signal);
 function aim(x,y){
  ray.setFromCamera(new T.Vector2(2*x/innerWidth-1,1-2*y/innerHeight),camera);
  const hit=ray.intersectObjects(panels,false)[0];
  if(!hit)return;
  const {action,actions}=hit.object.userData;
  return action||actions?.[hit.instanceId];
 }
 camera.rotation.order='YXZ';
 function reset(){
  p.fromArray(spec.start);camera.rotation.set(spec.start[3],0,0);
 }
 reset();
 return {
  scene,camera,reset,aim,collection,
  action(){
   const center=aim(innerWidth/2,innerHeight/2);
   if(center)return center;
   const local=nearby(id,p,camera.rotation.y);
   if(local)return local;
   if(!collection)return;
   let closest=2.7,result;
   for(const plane of panels){
    if(!plane.userData.action)continue;
    const slot=plane.userData.action.slot;
    const dx=slot.x-p.x,dz=slot.z-p.z;
    const distance=Math.hypot(dx,dz);
    if(distance<closest&&(-dx*Math.sin(camera.rotation.y)-dz*Math.cos(camera.rotation.y))>.25*distance){
     result=plane.userData.action;closest=distance;
    }
   }
   return result;
  },
  draw(renderer,dx,dz,wheel,dt){
   const step=new T.Vector3(dx,0,dz).normalize().multiplyScalar(2.7);
   step.z+=wheel;step.applyAxisAngle(Y,camera.rotation.y).multiplyScalar(dt);
   walk(id,p,step);
   camera.aspect=innerWidth/innerHeight;camera.updateProjectionMatrix();
   collection?.frameView();
   renderer.info.reset();lights.draw();renderer.render(scene,camera);
  },
  turn(dx,dy){
   camera.rotation.y-=dx*.0035;
   camera.rotation.x=T.MathUtils.clamp(camera.rotation.x-dy*.003,-1.35,1.35);
  },
  dispose(){controller.abort();collection?.dispose();lights.dispose();release(scene)}
 };
}

export async function openInterior(context){
 const {lot,leave,wake,clearMotion}=context;
 if(lot.tenant.interior!=='s1')throw Error('未开放的建筑');
 const ui=$('interior'),nav=$('floors'),hint=$('hint');
 const directory=$('directory'),canvas=document.querySelector('body>canvas');
 context.api=(part,params={})=>'/api/studio/chrono-city/interior/'+part+'?'+new URLSearchParams({maker:lot.tenant.id,...params});
 context.labels=Object.values(floors).map(f=>f.title);
 context.visit=visit;
 context.materials=surfaces();
 let active,id='atrium',busy=false,disposed=false;
 try{active=await loadLevel(id,context)}
 catch(error){context.materials.dispose();throw error}
 function sync(){
  canvas.style.cursor='';
  ui.hidden=false;
  $('floorName').textContent=floors[id].title;
  for(const b of nav.children)b.setAttribute('aria-pressed',String(b.dataset.floor===id));
  clearMotion();hint.textContent='';document.querySelector('body>canvas').focus();wake();
 }
 async function visit(target,filter={}){
  if(busy||target===id||disposed)return;
  busy=true;clearMotion();hint.textContent='正在前往 '+floors[target].title;
  try{
   const level=await loadLevel(target,{...context,filter});
   if(disposed){level.dispose();return}
   active.dispose();active=level;id=target;active.collection?.start();sync();
  }catch(error){
   console.error(error);hint.textContent='该楼层暂时无法载入，仍在原楼层';
  }finally{busy=false}
 }
 $('tenant').textContent=lot.tenant.name;
 $('outside').onclick=leave;
 $('origin').onclick=()=>{active.reset();clearMotion();wake()};
 nav.replaceChildren(...Object.entries(floors).map(([key,spec])=>{
  const b=document.createElement('button');b.dataset.floor=key;b.textContent=spec.title;
  b.onclick=()=>visit(key);return b;
 }));
 directory.querySelector('div').replaceChildren(...[...nav.children].map(b=>{
  const row=b.cloneNode(true);
  row.onclick=()=>{directory.close();visit(b.dataset.floor)};
  return row;
 }));
 directory.querySelector(':scope>button').onclick=()=>directory.close();
 function interact(action){
  if(!action||busy)return false;
  clearMotion();
  if(action.item)active.collection.open(action);
  else if(action.target==='outside')leave();
  else if(action.target==='directory'){
   document.body.classList.remove('hideUI');
   directory.showModal();
  }else visit(action.target,action.filter);
  return true;
 }
 sync();
 return {
  draw(...args){
   active.draw(...args);
   if(!busy&&!active.collection?.modal){
    const action=active.action();
    const label=action?'E　'+action.label:'';
    if(hint.textContent!==label)hint.textContent=label;
   }
  },
  turn(...args){if(!busy)active.turn(...args)},
  hover(...args){
   canvas.style.cursor=args.length&&active.aim(...args)?'pointer':'';
  },
  pick(...args){return !busy&&interact(active.aim(...args))},
  key(e){
   if(directory.open||active.collection?.modal)return true;
   if((e.code==='KeyE'||e.code==='Enter')&&!e.repeat){
    interact(active.action());
    return true;
   }
   if(e.code==='Escape'){
    e.preventDefault();
    if(!e.repeat){if(id==='atrium')leave();else visit('atrium')}
    return true;
   }
   if(e.code==='KeyH'&&!e.repeat){document.body.classList.toggle('hideUI');return true}
   return busy;
  },
  dispose(){
   disposed=true;active.dispose();context.materials.dispose();
   canvas.style.cursor='';directory.close();directory.querySelector('div').replaceChildren();
   directory.querySelector(':scope>button').onclick=null;
   document.body.classList.remove('hideUI');ui.hidden=true;
   $('origin').onclick=$('outside').onclick=null;
   nav.replaceChildren();
  }
 };
}
