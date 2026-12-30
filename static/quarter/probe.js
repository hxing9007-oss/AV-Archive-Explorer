import * as T from './three.module.min.js';

// Static reflection capture. Preserve the real building silhouettes, signs,
// sky and window occupancy without compiling the full street PBR shaders
// for six extra views of the same buildings before first paint.
export function capture(renderer,scene,probe,f){
 const replacements=new Map(),originals=[];
 const environment=scene.environment;
 const releaseFolio=f.promenade?.capture?.(scene);
 function proxy(source){
  if(replacements.has(source))return replacements.get(source);
  const window=source.userData.windowBays;
  const color=source.color.clone().multiplyScalar(.43);
  if(source.emissive)color.add(source.emissive.clone().multiplyScalar(source.emissiveIntensity));
  const m=new T.MeshBasicMaterial({
   color:window?new T.Color(1.28,1.09,.94):color,
   map:window?f.atelier:source.emissiveMap||null,
   side:source.side,transparent:source.transparent,
   depthWrite:source.depthWrite,opacity:source.transparent?.16:1
  });
  if(window){
   m.onBeforeCompile=shader=>{
    shader.vertexShader=shader.vertexShader.replace('#include <uv_vertex>',
     '#include <uv_vertex>\nvMapUv=vec2(uv.x*.0625,(uv.y-6.12)/28.4);');
   };
  }
  replacements.set(source,m);
  return m;
 }
 try{
  scene.environment=null;
  for(const obj of scene.children){
   if(!obj.material?.isMeshStandardMaterial)continue;
   originals.push([obj,obj.material]);obj.material=proxy(obj.material);
  }
  probe.update(renderer,scene);
 }finally{
  releaseFolio?.();
  scene.environment=environment;
  for(const [obj,m] of originals)obj.material=m;
  for(const proxy of replacements.values())proxy.dispose();
 }
}
