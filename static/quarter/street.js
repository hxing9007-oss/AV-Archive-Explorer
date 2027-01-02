import {halation} from './halation.js';
import {parcels} from './parcels.js';
import {installCore,quality} from './core.js';
import {loadPromenade} from './promenade/index.js';
import {arcades} from './arcades.js';
import {capture} from './probe.js';
import {groundLight} from './contact.js';
import {gardens} from './gardens.js';
import * as T from './three.module.min.js';
import {suites} from './suites.js';
import {canalReflection} from './reflection.js';
import {parterre,waterfront,farShore} from './bay.js';
import {square,terraces} from './harbor.js';
import {fountain} from './fountain.js';
import {plan,atS1Door} from './plan.mjs';
import {districts} from './district.js';
import {atlas} from './atlas.js';
import {fabric} from './fabric.js';
import {architecture} from './architecture.js';
import {avenue} from './avenue.js';
import {eyeHeight,blocked,indexCollision} from '../chrono-walk.mjs';

const canvas=document.querySelector('canvas'),status=document.querySelector('#load');
const world={bounds:{minX:-11.48,maxX:11.48,minZ:-57,maxZ:48},solids:[]};
const home={px:-2.6,pz:34,tenant:{name:'汐光大道'}};
const streetTarget=new T.Vector3(1,6,-27);
const walkSpeed=2.62;
async function init(){
 const renderer=new T.WebGLRenderer({canvas,antialias:true,powerPreference:'high-performance'});
 renderer.outputColorSpace=T.SRGBColorSpace;
 const scene=new T.Scene(),camera=new T.PerspectiveCamera(65,1,.07,380);
 let film=false;
 const detail=new T.Group();
 const f=await fabric(scene);
 const core=installCore(detail,f);
 status.textContent='正在核对本地厂商地块…';
 const city=await parcels.then(data=>{if(data.error)throw data.error;return plan(data)}).catch(error=>{
  console.warn(error);document.querySelector('header small').textContent='城市索引不可用 · 仅展示大道';return null;
 });
 if(city?.rings.length){
  for(const m of [f.paving,f.stone])m.defines={...m.defines,CUT_QUAY:1};
 }
 const {V}=f;
 status.textContent='正在装配沿街立面…';
 const sun=new T.DirectionalLight(0xa0caff,.5);
 sun.target.position.set(0,12,-22);
 sun.position.copy(sun.target.position).addScaledVector(new T.Vector3(-29,36,35),1.85);
 scene.add(sun.target);
 scene.add(sun);
 renderer.shadowMap.enabled=true;renderer.shadowMap.type=T.PCFSoftShadowMap;
 renderer.shadowMap.autoUpdate=false;
 sun.castShadow=true;
 Object.assign(sun.shadow.camera,{near:.4,far:210,left:-62,right:62,top:65,bottom:-65});
 sun.shadow.mapSize.set(2048,2048);sun.shadow.bias=-.000065;sun.shadow.normalBias=.031;
 renderer.toneMapping=T.ACESFilmicToneMapping;renderer.toneMappingExposure=1.11;
 const promenade=city?.rings.length?loadPromenade(city,f):null;
 f.core=city?await core:{};
 f.promenade=await promenade;
 const windows=architecture(f,city);
 if(city)arcades(f,world);
 
 // Keep the bright lamp cores in linear space until the final ACES pass.
 const type=renderer.extensions.has('EXT_color_buffer_float')?T.HalfFloatType:T.UnsignedByteType;
 const cube=new T.WebGLCubeRenderTarget(256,{type,colorSpace:T.LinearSRGBColorSpace,
  generateMipmaps:true,minFilter:T.LinearMipmapLinearFilter});
 const probe=new T.CubeCamera(.5,230,cube);
 probe.position.set(0,8,0);
 // Capture lit panes without feeding the render target back into itself.
 const streetProbe={value:null};
 for(const [index,m] of windows.entries()){
  const upper=!m.transparent;
  m.customProgramCacheKey=()=>upper?'tower-glass':'shop-glass';
  m.onBeforeCompile=shader=>{
   shader.vertexShader='varying vec2 pane;\n'+shader.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\npane=uv;');
   suites(shader,f);
   shader.uniforms.atelier={value:f.atelier};
   shader.uniforms.bays={value:f.bays};
   shader.uniforms.streetProbe=streetProbe;
   shader.uniforms.facadeId={value:index+1};
   shader.fragmentShader='varying vec2 pane;uniform sampler2D bays,atelier;uniform samplerCube streetProbe;uniform float facadeId;\n'+shader.fragmentShader.replace('#include <opaque_fragment>',`
    vec3 eye=normalize(vViewPosition);
    vec3 direction=inverseTransformDirection(reflect(-eye,normal),viewMatrix);
    // Project onto the opposite frontage before sampling the fixed probe.
    vec3 hit=cameraPosition-inverseTransformDirection(normalize(vViewPosition),viewMatrix)*length(vViewPosition);
    vec3 walls=mix(vec3(-28.,0.,-58.),vec3(27.,59.,54.),step(vec3(0.),direction));
    vec3 travel=abs(walls-hit)/max(abs(direction),vec3(.0001));
    float reach=min(travel.x,min(travel.y,travel.z));
    vec3 projected=hit+direction*reach-vec3(0.,8.,0.);
    vec3 refDir=mix(direction,normalize(projected),.86);
    vec3 lightField=textureLod(streetProbe,refDir,roughnessFactor*6.).rgb;
    float graze=pow(1.-clamp(dot(eye,normal),0.,1.),3.);
    // The local reflection replaces the global environment specular term.
    vec3 substrate=totalDiffuse+reflectedLight.directSpecular;
    vec3 reflection=lightField*vec3(.7,.87,1.);
    float reflectance=.38+.42*graze;
    outgoingLight=mix(substrate,reflection,reflectance);
    outgoingLight+=vec3(.019,.038,.069)*(.46+.54*max(direction.y,0.));
    #ifndef OPAQUE
     diffuseColor.a=.163+.47*graze;
     if(hit.z< -58. && abs(hit.x)<11. && hit.y<5.3)diffuseColor.a=.15+.27*graze;
    #else
     vec2 bay=vec2(pane.x,(pane.y-6.12)/3.55);
     vec2 unit=fract(bay);
     // Tie each room to physical jambs. Adjacent bays share a tenancy but not every blind.
     float row=floor(bay.y)+facadeId*43.;
     float suite=fract(sin(row*1.37)*1649.45);
     float group=floor((floor(bay.x)+suite*6.)/(1.4+suite*2.7))+row*29.;
     float activeRoom=fract(sin(group*12.71)*4375.64);
     float variation=fract(sin(floor(bay.x)*5.28+row*1.65)*731.9);
     float edge=min(unit.x,1.-unit.x);
     float bars=.34+.66*smoothstep(.018,.13,edge);
     // A fitted-out room is a light source behind the glass. Earlier, three
     // different interior photos were laid over one another for every window.
     float litSuite=smoothstep(.42,.64,activeRoom);
     float ceiling=smoothstep(.68,.97,unit.y);
     float shutterTop=mix(.38,.93,variation);
     float shade=step(.71,variation)*smoothstep(shutterTop-.018,shutterTop+.017,unit.y);
     float reveal=.44+.56*smoothstep(.01,.19,min(unit.y,1.-unit.y));
     float drape=1.-.32*step(.57,suite)*smoothstep(.18,.39,abs(unit.x-.5))*(.64+.36*cos(unit.x*54.));
     float shopFloor=1.-smoothstep(7.8,11.,hit.y);
     float distant=smoothstep(32.,85.,length(vViewPosition));
     float north=step(57.,-hit.z)*(1.-step(25.,abs(hit.x)));
     float drum=step(26.,hit.x)*step(21.,hit.z);
     float arcade=step(hit.x,-25.)*step(0.,hit.z);
     float lamp=mix(.047,2.26+.71*variation,litSuite);
     // Anchor the lower galleries in the same warm band, keep the cornice cool.
     lamp=mix(lamp,2.02+1.86*litSuite,shopFloor);
     lamp*=mix(1.,.58,drum*step(9.9,hit.y));
     lamp*=mix(1.,.53,north*smoothstep(9.,14.,hit.y));
     vec3 tint=mix(vec3(1.,.83,.60),vec3(.74,.86,1.),step(.92,activeRoom));
     tint=mix(tint,vec3(1.,.92,.72),shopFloor);
     tint=mix(tint,vec3(1.,.54,.68),arcade*.72);
     vec3 image=suiteView(vec2(bay.x*.5,bay.y),facadeId*12.1,inverseTransformDirection(eye,viewMatrix),inverseTransformDirection(normal,viewMatrix));
     vec3 showroom=texture2D(bays,bay/vec2(18.,6.)+vec2(facadeId*.37,0.)).rgb;
     vec3 office=texture2D(atelier,(bay+vec2(facadeId*3.,facadeId))/vec2(16.,8.)).rgb;
     // Cross-fade to the wide-angle atlases only as the bay becomes small.
     vec3 room=mix(image,mix(office,showroom,step(.45,suite)*.87),distant*.68);
     room=mix(room,vec3(.071,.052,.038)*(.93+.07*sin(unit.x*51.)),shade);
     vec3 roomLight=tint*lamp*(room*drape+ceiling*.092*(1.-shade));
      // A few lower reading rooms and café galleries retain half-drawn
      // blinds. Keep the existing distant illumination and tower silhouettes.
      if(hit.x>26.&&hit.x<52.&&hit.z> -43.&&hit.z<44.5&&hit.y<22.){
       float pattern=fract(sin(floor(bay.x*.5)*7.31+row*4.21)*9361.571);
       float nearEast=1.-smoothstep(31.,64.,length(vViewPosition));
       float roll=smoothstep(.58,.69,pattern)*smoothstep(.34+.37*variation,.37+.37*variation,unit.y);
       float valance=.51+.085*cos(unit.y*174.);
       vec3 linen=vec3(.531,.367,.219)*valance*(.66+.34*litSuite);
       vec3 varied=roomLight*mix(vec3(.78,.83,.98),vec3(1.13,1.02,.91),pattern);
       roomLight=mix(roomLight,mix(varied,linen,roll*.8),nearEast);
      }
     vec3 glassLight=(outgoingLight*.44+reflection*.13)*(.79+.21*variation);
     glassLight+=vec3(.012,.023,.054)*(1.-litSuite)*(.67+ceiling*.67);
     outgoingLight=glassLight+roomLight*reveal*bars*(1.-.74*graze);
     float archGlow=exp(-abs(hit.y-6.84)*.94);
     outgoingLight+=mix(vec3(1.,.51,.19),vec3(1.,.26,.38),arcade)*archGlow*.34*bars;
     if(hit.z < -52. && hit.z> -61. && abs(hit.x)>7.6 && abs(hit.x)<24.3 && hit.y<9.5){
      // Exhibition level: illuminated transoms, a cream scrim and recessed galleries.
      float depth=sin(3.14159*unit.y);
      vec3 lining=mix(image,showroom,.32*distant);
      vec3 backlight=vec3(1.,.482,.176)*(.097+ceiling*.41+.067*depth);
      outgoingLight=glassLight*.76+bars*(lining*vec3(6.5,4.05,2.18)*(.76+.41*variation)+backlight);
     }
     if(hit.z< -61. && abs(hit.x)<22. && hit.y>24.){
      float uplight=exp(-abs(hit.x)*1.4)*smoothstep(26.,49.,hit.y);
      float paneGlow=smoothstep(.68,.95,variation);
      outgoingLight*=vec3(.83,.82,.78);
      outgoingLight+=vec3(1.,.52,.17)*(.093+.42*ceiling)*litSuite*paneGlow*bars;
      outgoingLight+=vec3(1.,.59,.24)*uplight*(.316+.27*ceiling)*bars;
      outgoingLight+=vec3(.073,.099,.154)*smoothstep(48.,55.,hit.y)*(.54+graze);
     }
     if(hit.z< -1. && hit.x< -26. && hit.x> -56. && hit.y>6. && hit.y<21.){
      float ribbon=1.-smoothstep(14.,20.,hit.y);
      float crossing=exp(-.65*abs(hit.z+14.));
      // A line of warm windows follows the south gallery and turns the inner corner.
      float corner=1.-smoothstep(0.,16.,-hit.z-5.7);
      float plume=(.66*corner+.28*crossing)*ribbon;
      outgoingLight+=vec3(1.,.47,.134)*plume*bars*reveal*(.33+litSuite*.44+ceiling*.47);
     }
    #endif
    #include <opaque_fragment>`);
  };
  m.needsUpdate=true;
 }
 // Reflections need the facing buildings, not the thousands of small landscape instances.
 renderer.shadowMap.needsUpdate=false;
 capture(renderer,scene,probe,f);
 for(const child of scene.children)child.layers.enable(2);
 if(city){
  if(f.core?.rotunda){
   for(const side of [-1,1]){
    world.solids.push({x:39+side*3.36,z:44.58,width:1.02,depth:.76});
   }
  }
  // Blender's curtain wall carries the same metre / bay UVs as the north atrium.
  detail.traverse(mesh=>{
   if(mesh.material?.name==='LoggiaGlass'){
    mesh.material.dispose();
    mesh.material=windows[4];
   }
  });
  scene.add(detail);
 }
 const green=avenue(f,world,city?.rings.length);
 renderer.shadowMap.needsUpdate=true;
 if(city){
  fountain(scene,f,cube.texture);
  square(f,green);terraces(f,green);
  const lights=parterre(f,green,world);
  gardens(f,world);
  const points=new T.BufferGeometry();
  points.setAttribute('position',new T.Float32BufferAttribute(lights,3));
  const haze=new T.ShaderMaterial({
   depthWrite:false,transparent:true,blending:T.AdditiveBlending,
   uniforms:{screenHeight:{value:innerHeight},softness:{value:0}},
   vertexShader:`uniform float screenHeight;
   void main(){
    vec4 v=modelViewMatrix*vec4(position,1.);
    gl_Position=projectionMatrix*v;
    gl_PointSize=clamp(screenHeight*6.1/max(1.,-v.z),2.,110.);
   }`,
   fragmentShader:`uniform float softness;void main(){
    float r=length(gl_PointCoord-.5);
    gl_FragColor=vec4(1.,.55,.21,((.42+softness*.07)*exp(-11.*r)+.34*exp(-36.*r))*(1.-smoothstep(.32,.48,r)));
   }`
  });
  const lamps=new T.Points(points,haze);
  lamps.onBeforeRender=()=>{
   haze.uniforms.screenHeight.value=canvas.height;
   haze.uniforms.softness.value=film?1:0;
  };
  scene.add(lamps);
 }

 streetProbe.value=cube.texture;
 f.promenade?.mount(scene,cube.texture,world);
 let reflect=null;
 let update=()=>{},toggle=()=>{},trip=null;
 const air=document.querySelector('#air');
 const extent=city?.limit||55;
 camera.position.set(home.px,eyeHeight,home.pz);
 if(city?.rings.length){
  world.bounds={minX:-extent,maxX:extent,minZ:-extent,maxZ:extent};
  update=districts(f,scene,city,world,green);
  waterfront(f,city,world);farShore(f,city);
  groundLight(city,world,f);
  reflect=canalReflection(renderer,scene,camera);
  camera.far=Math.max(1300,extent*6);
  // Include the same nearby details the street camera will see on its first draw.
  update(camera.position,film);
 }
 status.textContent='正在准备光照与街景…';
 f.promenade?.uploadTextures(renderer);
 // Start mirror variants first. The canvas uses different output and lighting
 // defines. Finish with the canvas programs active on their shared materials.
 reflect?.prepare();
 await renderer.compileAsync(scene,camera);
 const glow=halation(renderer);
 renderer.info.autoReset=false;
 window.addEventListener('pagehide',event=>{
  if(!event.persisted){glow.dispose();reflect?.dispose();f.promenade?.dispose();}
 });
 const keys=new Set(),velocity=V(),aim=new T.Euler(0,0,0,'YXZ');
 let moving=false,last=0,flight=false,wheel=0,drag,dirty=true,sprinting=false;
 let room=null,entering=false,press=null;
 const door=document.querySelector('#door');
 const s1=city?.lots.find(lot=>lot.tenant?.interior==='s1');
 const canEnter=()=>!flight&&!trip&&atS1Door(s1,camera.position);
 const streetLabel=canvas.ariaLabel;
 function clearMotion(){
  keys.clear();sprinting=false;wheel=0;velocity.set(0,0,0);drag=press=null;
 }
 function leaveRoom(){
  room?.dispose();room=null;
  document.body.classList.remove('indoors');
  canvas.ariaLabel=streetLabel;
  clearMotion();canvas.focus();wake();
 }
 async function enterRoom(){
  if(room||entering||!canEnter())return;
  entering=true;clearMotion();door.textContent='正在开启大堂…';
  try{
   const {openInterior}=await import('./interior.js');
   if(document.querySelector('dialog').open||!canEnter())return;
   clearMotion();
   const inside=await openInterior({lot:s1,wake,leave:leaveRoom,renderer,street:scene,clearMotion});
   if(document.querySelector('dialog').open||!canEnter()){inside.dispose();return}
   room=inside;
   document.body.classList.add('indoors');
   document.body.classList.remove('clean');
   canvas.ariaLabel='S1 大楼，拖动环视，WASD 行走，E 互动';
   canvas.focus();wake();
  }catch(error){
   console.error(error);status.textContent='大堂加载失败，请重新进入';status.hidden=false;
   setTimeout(()=>status.hidden=true,3500);
  }finally{entering=false;door.textContent='进入 S1 大楼　E'}
 }
 door.onclick=enterRoom;
 for(const x of [-19,19])world.solids.push({x,z:-52,width:19,depth:3.5});
 indexCollision(world);
 const reduce=matchMedia('(prefers-reduced-motion: reduce)');
 const pivot=V(-1.55,-.92,-23);
 let orbit=null;
 function aerial(a,p,r){
  return V(Math.sin(a)*Math.cos(p),Math.sin(p),Math.cos(a)*Math.cos(p)).multiplyScalar(r).add(pivot);
 }
 function go(l){
  clearMotion();
  orbit=l?null:{a:.318,p:.346,r:146,az:.318,pitch:.346,radius:146};
  const from=camera.position.clone(),to=l?V(l.px,eyeHeight,l.pz):aerial(orbit.a,orbit.p,orbit.r);
  const view=camera.clone();view.position.copy(to);
  view.lookAt(l===home?streetTarget:l?V(l.x,Math.min(6,2+.2*to.distanceTo(V(l.x,2,l.z))),l.z):pivot);
  flight=!l;
  trip={from,to,start:performance.now(),q:new T.Quaternion().setFromEuler(aim),end:view.quaternion,
   height:Math.max(86,to.distanceTo(from)*.39,from.y,to.y)};
  
  air.textContent=l?'全城俯瞰':'返回街道';
  document.querySelector('h1').textContent=l?l.tenant.name:'时城全景';
  wake();
 }
 air.onclick=()=>go(orbit?home:null);
 function advance(t){
  const {from,to,start,q,end,height}=trip;
  const u=reduce.matches?1:Math.min(1,Math.max(0,(t-start)/1650));
  const k=T.MathUtils.smoothstep(u,from.y<65?.26:0,to.y<65?.74:1);
  camera.position.lerpVectors(from,to,k);
  camera.position.y=from.y+(height-from.y)*T.MathUtils.smoothstep(u,0,.26)
   -(height-to.y)*T.MathUtils.smoothstep(u,.74,1);
  const down=new T.Quaternion().setFromEuler(new T.Euler(-1.36,0,0,'YXZ'));
  if(u<.5)camera.quaternion.slerpQuaternions(q,down,T.MathUtils.smoothstep(u,0,.46));
  else camera.quaternion.slerpQuaternions(down,end,T.MathUtils.smoothstep(u,.54,1));
  aim.setFromQuaternion(camera.quaternion);
  if(u===1)trip=null;
  dirty=true;
 }
 function wake(){dirty=true;if(!moving){moving=true;last=performance.now();requestAnimationFrame(draw);}}
 let walking=false,slow=0;

 const mode=document.querySelector('#quality');
 const profile=()=>quality(film,walking,flight,innerWidth,innerHeight,devicePixelRatio,renderer.capabilities.maxTextureSize);
 mode.onclick=()=>{
  film=!film;
  mode.textContent=film?'电影画质':'精致画质';
  mode.setAttribute('aria-pressed',String(film));
  const {shadow}=profile();
  if(sun.shadow.mapSize.width!==shadow){
   sun.shadow.map?.dispose();
   sun.shadow.map=null;
   sun.shadow.mapSize.set(shadow,shadow);
   renderer.shadowMap.needsUpdate=true;
  }
  scale();wake();
 };
 function scale(){
  renderer.setPixelRatio(profile().ratio);
 }
 function resize(){
  scale();
  renderer.setSize(innerWidth,innerHeight,false);
  camera.aspect=innerWidth/innerHeight;camera.updateProjectionMatrix();wake();
 }
 function draw(t){
  if(document.querySelector('dialog').open){clearMotion();moving=false;return}
  const dt=Math.min(.05,Math.max(.001,(t-last)/1000));last=t;
  const held=(a,b)=>Number(keys.has(a)||keys.has(b));
  const dx=held('KeyD','ArrowRight')-held('KeyA','ArrowLeft');
  const dz=held('KeyS','ArrowDown')-held('KeyW','ArrowUp');
  if(room){
   room.draw(renderer,dx,dz,wheel,dt);
   wheel*=Math.exp(-dt*10);
   if(keys.size||Math.abs(wheel)>.01)requestAnimationFrame(draw);
   else moving=false;
   return;
  }
  const speed=flight?Math.max(6,camera.position.y*.39):walkSpeed*(sprinting&&!trip?2:1);
  const v=V(dx,0,dz).normalize().multiplyScalar(speed);
  v.z+=wheel;wheel*=Math.exp(-dt*10);
  v.applyAxisAngle(V(0,1,0),aim.y);
  velocity.lerp(v,reduce.matches?1:1-Math.exp(-dt*14));
  const pos=camera.position;
  for(const axis of ['x','z']){
   const prev=pos[axis];
   pos[axis]+=velocity[axis]*dt;
   if(city?.rings.length?(Math.hypot(pos.x,pos.z)>extent-1||(!flight&&blocked(pos.x,pos.z,world))):
     (flight?Math.abs(pos.x)>8.7||Math.abs(pos.z)>55:blocked(pos.x,pos.z,world)))pos[axis]=prev;
  }
  let easing=false;
  if(orbit&&!trip){
   const o=orbit,factor=reduce.matches?1:1-Math.exp(-dt*9);
   o.az-=dx*dt*.65;
   o.radius=T.MathUtils.clamp(o.radius+dz*dt*115,89,extent*2.05);
   o.a+=(o.az-o.a)*factor;o.p+=(o.pitch-o.p)*factor;o.r+=(o.radius-o.r)*factor;
   easing=Math.abs(o.az-o.a)+Math.abs(o.pitch-o.p)+Math.abs(o.radius-o.r)*.01>.00024;
   pos.copy(aerial(o.a,o.p,o.r));camera.lookAt(pivot);aim.setFromQuaternion(camera.quaternion);
   dirty=true;
  }
  if(trip)advance(t);
  else camera.quaternion.setFromEuler(aim);
  // Settle on the actual pavement in the arrival frame, before a door can open.
  if(!flight&&!trip)pos.y=eyeHeight+.14*Math.max(T.MathUtils.smoothstep(Math.abs(pos.x),5.2,5.72),
   T.MathUtils.smoothstep(-pos.z,44.3,44.85),T.MathUtils.smoothstep(pos.z,46,46.6))+
   (f.promenade?.stepAt(pos.x,pos.z)??0);
  door.hidden=!canEnter();
  const near=pos.y>95?8:pos.y>38?2:.07;
  if(camera.near!==near){camera.near=near;camera.updateProjectionMatrix()}
  const blend=T.MathUtils.smoothstep(pos.y,12,46);
  const fov=65-blend*11;
  // Rise the lens for oblique views to relieve the foreground perspective.
  // Always derive the optical axis from the unshifted aim, even during a flight.
  const correction=.109*blend*T.MathUtils.smoothstep(-aim.x,.08,.32)
    *(1-T.MathUtils.smoothstep(-aim.x,.52,1.18));
  if(fov!==camera.fov||correction||camera.projectionMatrix.elements[9]){
   camera.fov=fov;camera.updateProjectionMatrix();
   if(correction){
    camera.rotateX(correction);
    const p=camera.projectionMatrix.elements;
    p[9]=-Math.tan(correction)*p[5];
    camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();
   }
  }
  renderer.toneMappingExposure=1.11+blend*.26;
  scene.fog.density=T.MathUtils.lerp(.0066,Math.min(.00203,.49/Math.max(1,pos.y)),blend)*(film?.91:1);
  // One resolution change per slow move. Restore full detail on settling.
  if(easing||trip||velocity.lengthSq()>.0001){
   if(dt>(film?.047:.03))slow++;else if(!walking)slow=Math.max(0,slow-1);
  }else slow=0;
  if(walking!==(slow>=5)){
   walking=slow>=5;scale();dirty=true;
  }
  if(dirty||velocity.lengthSq()>.00001){
   f.promenade?.update(pos,camera,renderer.shadowMap.needsUpdate);
   update(pos,film);
   reflect?.draw(t,!!trip||easing||velocity.lengthSq()>.00001,profile().reflection);
   renderer.info.reset();
   renderer.render(scene,camera);
   glow.draw(film);
  }
  dirty=false;
  if(walking||easing||trip||keys.size||velocity.lengthSq()>.00001||Math.abs(wheel)>.01)requestAnimationFrame(draw);
  else moving=false;
 }
 canvas.onpointerdown=e=>{canvas.setPointerCapture(e.pointerId);press=drag=[e.clientX,e.clientY];};
 canvas.onpointerup=e=>{
  if(room&&press&&room.pick(e.clientX,e.clientY))clearMotion();
  press=drag=null;
 };
 canvas.onlostpointercapture=()=>press=drag=null;
 canvas.onpointerleave=()=>room?.hover();
 canvas.onpointermove=e=>{
  if(room&&!drag){room.hover(e.clientX,e.clientY);return}
  if(!drag)return;
  if(press&&Math.hypot(e.clientX-press[0],e.clientY-press[1])>5)press=null;
  if(room){
   room.turn(e.clientX-drag[0],e.clientY-drag[1]);
   drag=[e.clientX,e.clientY];wake();return;
  }
  if(orbit){
   orbit.az-=(e.clientX-drag[0])*.004;
   orbit.pitch=T.MathUtils.clamp(orbit.pitch+(e.clientY-drag[1])*.003,.295,1.42);
   drag=[e.clientX,e.clientY];wake();return;
  }
  aim.y-=(e.clientX-drag[0])*.003;
  aim.x=T.MathUtils.clamp(aim.x-(e.clientY-drag[1])*.003,-1.45,1.45);
  drag=[e.clientX,e.clientY];wake();
 };
 canvas.onwheel=e=>{
  if(room&&document.querySelector('#interior dialog[open]'))return;
  if(!room&&orbit){
   orbit.radius=T.MathUtils.clamp(orbit.radius*Math.exp(e.deltaY*.0011),89,extent*2.05);
   wake();return;
  }
  wheel=T.MathUtils.clamp(wheel+e.deltaY*.045,-9,9);wake();};
 window.onkeydown=e=>{
  if(room){
   if(room.key(e)){clearMotion();return}
   if(!/^(Key[WASD]|Arrow(Left|Right|Up|Down))$/.test(e.code))return;
   e.preventDefault();keys.add(e.code);wake();return;
  }
  if(document.querySelector('dialog').open){
   if(e.code==='Escape'){e.preventDefault();toggle()}
   return;
  }
  // Track Shift separately so the modifier alone never starts the render loop.
  sprinting=e.shiftKey;
  // WebView2 can supply the letter without a physical code for virtual keyboards.
  const mapKey=e.code==='KeyM'||(!e.code&&(e.key==='m'||e.key==='M'));
  if(mapKey&&!e.repeat&&!e.isComposing&&!e.ctrlKey&&!e.altKey&&!e.metaKey){
   // The map focuses its search field synchronously. Keep this keystroke out of it.
   e.preventDefault();clearMotion();toggle();return;
  }
  if(e.code==='KeyE'&&!door.hidden&&!e.repeat){enterRoom();return}
  if(e.code==='Escape'&&!e.repeat)location.href='/center/epoch';
  if(e.code==='KeyH'&&!e.repeat){document.body.classList.toggle('clean');canvas.focus();}
  if(/^(Key[WASD]|Arrow(Left|Right|Up|Down))$/.test(e.code)){e.preventDefault();keys.add(e.code);wake();}
 };
 window.onkeyup=e=>{keys.delete(e.code);sprinting=e.shiftKey;};
 window.onblur=clearMotion;
 document.querySelector('dialog').onclose=wake;
 window.onresize=resize;
 camera.lookAt(streetTarget);
 aim.setFromQuaternion(camera.quaternion);
 resize();
 if(city?.rings.length){
  toggle=atlas(city,camera,go);
  air.hidden=false;
 }
 // Keep a truthful indicator while the browser compiles the first scene.
 // A separate frame lets the first render reach the compositor.
 requestAnimationFrame(()=>requestAnimationFrame(()=>{status.hidden=true;}));
}
init().catch(error=>{console.error(error);status.textContent='街区加载失败，请检查 WebGL 2 与本地材质文件后重试。';});
