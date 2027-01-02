import * as T from './three.module.min.js';

const path='./assets/promenade/surfaces/';
const finishes={Ivory:'marble_01',Vein:'marble_01',Onyx:'marble_01',Oak:'walnut_veneer'};
const colorMaps={Ivory:0xfff0d9,Vein:0xb4a499,Onyx:0x393440,Oak:0xd0aa92};

// Use one copy of each map per building visit. Geometry and light probes belong
// to an individual floor. Texture loads stay out of the street's startup path.
export function surfaces(){
 const maps=new Map(),loader=new T.TextureLoader();
 let closed=false;
 function map(name,channel){
  const key=name+'_'+channel+'_1k.jpg';
  if(!maps.has(key)){
   const job=loader.loadAsync(path+key).then(tex=>{
    if(closed){tex.dispose();return null}
    tex.wrapS=tex.wrapT=T.RepeatWrapping;
    tex.anisotropy=4;tex.userData.finish=true;
    if(channel==='diff')tex.colorSpace=T.SRGBColorSpace;
    return tex;
   }).catch(()=>null);
   maps.set(key,job);
  }
  return maps.get(key);
 }
 async function bind(m){
  const name=finishes[m.name];
  if(name){
   const [color,normal,rough]=await Promise.all(['diff','nor_gl','rough'].map(ch=>map(name,ch)));
   m.color.setHex(colorMaps[m.name]);
   m.map=color;m.normalMap=normal;m.roughnessMap=rough;
   m.normalScale.setScalar(m.name==='Oak'?.3:.12);
   m.roughness=m.name==='Vein'?.43:m.name==='Oak'?.85:.61;
  }
  if(m.name==='Glass'){
   m.transparent=true;m.opacity=.23;m.depthWrite=false;
   m.color.setHex(0x75859c);m.metalness=.32;m.roughness=.47;
  }
  if(m.name==='Window'){m.metalness=.64;m.roughness=.26;m.color.setHex(0x71789d)}
  if(m.name==='Onyx')m.roughness=.92;
  if(m.name==='Bronze')m.roughness=.45;
  if(m.name==='Gold'){m.color.setHex(0xf1c58c);m.roughness=.29}
  if(['Moss','Sage','Petal','Blush','Pearl'].includes(m.name))m.side=T.DoubleSide;
  m.needsUpdate=true;
 }
 return {bind,dispose(){
  closed=true;
  for(const job of maps.values())job.then(tex=>tex?.dispose());
  maps.clear();
 }};
}

// Horizontal reflection limited to one low-resolution colour buffer. The
// reflected view shares the actual exhibit meshes, including the display cases.
function polishedFloor(renderer,scene,camera,stones,room){
 const type=renderer.extensions.has('EXT_color_buffer_float')?T.HalfFloatType:T.UnsignedByteType;
 const target=new T.WebGLRenderTarget(640,400,{type,generateMipmaps:true,minFilter:T.LinearMipmapLinearFilter});
 const mirror=new T.PerspectiveCamera(),vp=new T.Matrix4(),at=new T.Vector3();
 const material=stones[0].material;
 const base=material.onBeforeCompile;
 material.onBeforeCompile=(shader,renderer)=>{
  base.call(material,shader,renderer);
  Object.assign(shader.uniforms,{floorProjection:{value:vp},returnLight:{value:target.texture}});
  shader.vertexShader='varying vec3 slabPosition;\n'+shader.vertexShader.replace('#include <project_vertex>',
   '#include <project_vertex>\nslabPosition=(modelMatrix*vec4(transformed,1.)).xyz;');
  shader.fragmentShader='varying vec3 slabPosition;uniform mat4 floorProjection;uniform sampler2D returnLight;\n'+
   shader.fragmentShader.replace('#include <opaque_fragment>',`
    vec4 reflected=floorProjection*vec4(slabPosition,1.);
    vec2 st=reflected.xy/reflected.w*.5+.5;
    vec2 seams=abs(fract(slabPosition.xz/1.6+.5)-.5);
    vec2 edge=smoothstep(vec2(.0002),max(fwidth(slabPosition.xz)*.58,vec2(.001)),seams);
    outgoingLight*=.8+.2*min(edge.x,edge.y);
    float fres=pow(1.-clamp(dot(normal,normalize(vViewPosition)),0.,1.),3.);
    vec3 bounced=vec3(0.);
    for(int i=0;i<6;i++){
      float phi=float(i)*2.39996;
      vec2 d=vec2(cos(phi),sin(phi))*sqrt(float(i))*.0026;
      bounced+=textureLod(returnLight,st+d,.92+1.6*roughnessFactor).rgb/6.;
    }
    outgoingLight=mix(outgoingLight,bounced,.18+.36*fres);
    ${room==='atrium'?`
      vec2 q=vec2(abs(slabPosition.x),slabPosition.z);
      float d=min(length(q-vec2(7.6,-5.5)),min(length(q-vec2(6.98,.1)),length(q-vec2(6.98,6.4))))-.56;
      d=min(d,min(length(q-vec2(5.22,2.92))-.53,length(q-vec2(5.95,-5.35))-.51));
      d=min(d,length(slabPosition.xz-vec2(8.57,3.72))-.41);
      vec2 sofa=vec2(slabPosition.x+13.92,abs(slabPosition.z-.27)-2.87);
      d=min(d,length(max(abs(sofa)-vec2(.46,1.64),0.)));
      d=min(d,length(sofa-vec2(2.07,0.))-.44);
      d=min(d,(length((q+vec2(0.,1.8))*vec2(.49,1.))-1.39));
      d=min(d,length(max(abs(q-vec2(5.04,-2.2))-vec2(1.03,.31),0.)));
      float ao=1.-.62*exp(-4.5*max(0.,d))-.23*exp(-1.4*max(0.,d));
      outgoingLight*=ao;
    `:room==='works'?`
      vec2 q=vec2(abs(slabPosition.x),slabPosition.z);
      float d=length(max(abs(q-vec2(3.13,2.47))-vec2(1.26,.46),0.));
      d=min(d,length(q-vec2(6.93,-6.38))-.5);
      d=min(d,8.51-q.x);
      if(q.x<6.)d=min(d,q.y+5.62-.041*q.x*q.x);
      outgoingLight*=1.-.75*exp(-4.5*max(d,0.));
    `:room==='gallery'?`
      float r=length(slabPosition.xz);
      float d=r-2.25;
      if(abs(slabPosition.x)>3.35||slabPosition.z<0.)d=min(d,7.81-r);
      d=min(d,length(vec2(abs(slabPosition.x),slabPosition.z)-vec2(2.8,7.9))-.5);
      outgoingLight*=1.-.73*exp(-4.*max(d,0.));
    `:room==='history'?`
      vec2 q=vec2(abs(slabPosition.x),slabPosition.z);
      float d=min(7.64-q.x,6.09+q.y);
      d=min(d,length(max(abs(q-vec2(4.49,1.59))-vec2(1.36,.5),0.)));
      d=min(d,length(q-vec2(4.49,-.047))-.46);
      d=min(d,length(q-vec2(3.67,7.32))-.5);
      d=min(d,length(q-vec2(7.46,-5.48))-.43);
      outgoingLight*=1.-.77*exp(-4.*max(d,0.));
    `:''}
    #include <opaque_fragment>`);
 };
 material.customProgramCacheKey=()=> 's1-slab-'+room;
 material.needsUpdate=true;
 return {
  draw(){
   if(camera.rotation.x>camera.fov*Math.PI/360+.05)return;
   const width=renderer.getPixelRatio()>1.1?848:600;
   const height=Math.round(width/T.MathUtils.clamp(camera.aspect,.9,2.5));
   if(target.width!==width||target.height!==height)target.setSize(width,height);
   mirror.position.copy(camera.position);mirror.position.y*=-1;
   mirror.up.set(0,1,0).applyQuaternion(camera.quaternion);mirror.up.y*=-1;
   camera.getWorldDirection(at);at.y*=-1;
   mirror.lookAt(at.add(mirror.position));mirror.updateMatrixWorld();
   mirror.projectionMatrix.copy(camera.projectionMatrix);
   mirror.projectionMatrixInverse.copy(camera.projectionMatrixInverse);
   vp.multiplyMatrices(mirror.projectionMatrix,mirror.matrixWorldInverse);
   const prior=renderer.getRenderTarget();
   for(const mesh of stones)mesh.visible=false;
   try{
    renderer.setRenderTarget(target);renderer.render(scene,mirror);
   }finally{
    renderer.setRenderTarget(prior);
    for(const mesh of stones)mesh.visible=true;
   }
  },
  dispose(){target.dispose()}
 };
}

export async function illuminate(scene,camera,room,context){
 const {renderer,materials}=context;
 const stones=[],mats=new Set();
 scene.traverse(o=>{
  if(!o.isMesh)return;
  mats.add(o.material);
  if(o.material.name==='Vein')stones.push(o);
 });
 await Promise.all([...mats].map(m=>materials.bind(m)));
 const hall=room==='atrium';
 const hemi=new T.HemisphereLight(0xe9ebff,0x81748c,hall?.65:.64);
 scene.add(hemi);
 const rim=new T.DirectionalLight(0x9db6ff,.67);rim.position.set(-3,6,7);scene.add(rim);
 function fill(color,power,x,y,z,d){
  const bulb=new T.PointLight(color,power,d,2);
  bulb.position.set(x,y,z);scene.add(bulb);
 }
 if(hall){
  fill(0xffe4c2,44,0,5,-1.2,15);
  fill(0xb6adff,58,0,9,-1.2,15);
  fill(0xffdba8,4,0,3.91,-4,6);
  fill(0xffbda9,24,-5,3.7,3.8,8);
  fill(0xc6c8ff,28,5,3.7,3.6,9);
  for(const x of [-10,10])fill(0xffcb95,33,x,3.3,-6.7,12);
 }else if(room==='gallery'){
  for(const m of mats)if(m.name==='Vein')m.color.setHex(0x655e7b);
  fill(0xffe0b8,28,0,4,2.25,8);
  for(let i=0;i<6;i++){
   const a=i*Math.PI/3;
   fill(i%2?0xd9b2ff:0xffd6be,38,5.72*Math.sin(a),3.77,5.72*Math.cos(a),10);
  }
 }else if(room==='history'){
  for(const m of mats)if(m.name==='Vein')m.color.setHex(0x94827d);
  for(const x of [-5.7,0,5.7])for(const z of [-4.54,3.26])
   fill(0xffdfb3,28,x,3.89,z,12);
  fill(0x9faaff,24,0,4,0,8);
 }else{
  for(const x of [-6,0,6])for(const z of [-4,4])fill(0xffd5a5,27,x,3.9,z,11);
  fill(0xb6bbff,23,0,3.8,0,9);
 }
 // A single static, prefiltered capture gives brass and glass local reflections.
 const cube=new T.WebGLCubeRenderTarget(128,{type:renderer.extensions.has('EXT_color_buffer_float')?T.HalfFloatType:T.UnsignedByteType});
 const probe=new T.CubeCamera(.08,65,cube);
 probe.position.set(0,hall?3.2:2.35,hall?2:room==='gallery'?4:0);
 const pmrem=new T.PMREMGenerator(renderer);
 let env;
 try{
  probe.update(renderer,scene);
  env=pmrem.fromCubemap(cube.texture);
  scene.environment=env.texture;scene.environmentIntensity=.9;
 }finally{pmrem.dispose();cube.dispose()}
 const reflection=stones.length?polishedFloor(renderer,scene,camera,stones,room):null;
 return {draw(){reflection?.draw()},dispose(){reflection?.dispose();env.dispose()}};
}
