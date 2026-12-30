import * as T from './three.module.min.js';

export const tide=-1.53;

// The virtual camera sees architecture and illuminated quay fittings only. No second traversal of leaves, street props or water.
export function canalReflection(renderer,scene,camera){
 const target=new T.WebGLRenderTarget(512,288,{type:renderer.extensions.has('EXT_color_buffer_float')?T.HalfFloatType:T.UnsignedByteType});
 const mirror=new T.PerspectiveCamera(),frustum=new T.Frustum();
 const water=new T.Box3(new T.Vector3(-45,tide-.02,54),new T.Vector3(25,tide+.02,66));
 const matrix=new T.Matrix4(),point=new T.Vector3();
 const clipPlane=new T.Plane();
 const plane=new T.Plane(new T.Vector3(0,1,0),-tide),clip=new T.Vector4(),corner=new T.Vector4();
 const basin=scene.children.find(m=>m.material?.defines?.CANAL);
 const map={value:target.texture},projection={value:matrix};
 basin.material.userData.reflected={canalMap:map,canalVP:projection};
 mirror.layers.set(2);
 let previous=-Infinity;
 function prepare(){
  // Without parallel compilation, leave the offscreen pass on demand.
  if(!renderer.extensions.has('KHR_parallel_shader_compile'))return;
  // The offscreen pass uses linear colour and different programs from the canvas.
  // Borrow only layer 2 drawables. Adding them to a second graph would reparent them.
  const subset=new T.Group();
  scene.traverseVisible(object=>{
   if(object.material&&object.layers.test(mirror.layers))subset.children.push(object);
  });
  const old=renderer.getRenderTarget();
  const face=renderer.getActiveCubeFace(),level=renderer.getActiveMipmapLevel();
  try{
   renderer.setRenderTarget(target);
   // Queue the links without waiting for each shared material here.
   renderer.compile(subset,mirror,scene);
  }finally{
   renderer.setRenderTarget(old,face,level);
  }
 }
 function draw(t,moving,width=512){
  if(target.width!==width){
   target.setSize(width,width*9/16);
   previous=-Infinity;
  }
  camera.updateMatrixWorld();
  frustum.setFromProjectionMatrix(matrixScratch.multiplyMatrices(camera.projectionMatrix,camera.matrixWorldInverse));
  if(!frustum.intersectsBox(water)||(moving&&t-previous<90))return;
  previous=t;
  mirror.position.copy(camera.position);
  mirror.position.y=2*tide-mirror.position.y;
  mirror.up.set(0,1,0).applyQuaternion(camera.quaternion);
  mirror.up.y*=-1;
  camera.getWorldDirection(point);point.y*=-1;
  mirror.lookAt(point.add(mirror.position));
  mirror.updateMatrixWorld();
  const m=mirror.projectionMatrix.copy(camera.projectionMatrix);
  const local=clipPlane.copy(plane).applyMatrix4(mirror.matrixWorldInverse);
  clip.set(...local.normal.toArray(),local.constant);
  corner.set(Math.sign(clip.x),Math.sign(clip.y),1,1).applyMatrix4(camera.projectionMatrixInverse);
  clip.multiplyScalar(2/clip.dot(corner));
  const a=m.elements;
  a[2]=clip.x;a[6]=clip.y;a[10]=clip.z+1;a[14]=clip.w;
  mirror.projectionMatrixInverse.copy(m).invert();
  matrix.multiplyMatrices(m,mirror.matrixWorldInverse);
  const old=renderer.getRenderTarget(),shadows=renderer.shadowMap.needsUpdate;
  const face=renderer.getActiveCubeFace(),level=renderer.getActiveMipmapLevel();
  renderer.shadowMap.needsUpdate=false;
  try{
   renderer.setRenderTarget(target);
   renderer.render(scene,mirror);
  }finally{
   renderer.setRenderTarget(old,face,level);renderer.shadowMap.needsUpdate=shadows;
  }
 }
 return {prepare,draw,dispose:()=>target.dispose()};
}
const matrixScratch=new T.Matrix4();
