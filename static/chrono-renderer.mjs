import {clamp} from './chrono-model.mjs';
import {architectureMeshes} from './chrono-architecture.mjs?v=8.59.28';
import {civicMeshes} from './chrono-civic.mjs?v=8.59.29';

const vertex=`#version 300 es
layout(location=0) in vec3 p;
layout(location=1) in vec3 n;
layout(location=2) in vec4 instance;
layout(location=3) in vec4 axes;
layout(location=4) in vec4 appearance;
layout(location=5) in float modelMaterial;
layout(location=6) in vec2 modelUV;
uniform vec3 eye,right,up,forward;
uniform vec2 lens,clip;
out vec3 world,normal,local,localNormal;
flat out vec3 base;
flat out float glass;
out float depth;
flat out float material;
out vec2 tileUV,footprint;
void main(){
 vec2 axis=vec2(cos(axes.z),sin(axes.z));
 vec3 q=p*vec3(axes.x,axes.y,axes.w);
 local=q;
 localNormal=n;
 world=instance.xyz+vec3(dot(q.xz,vec2(axis.x,-axis.y)),q.y,dot(q.xz,axis.yx));
 world.y*=appearance.a < -6.5 ? 1.0 : instance.w;
 vec3 corrected=n/max(vec3(axes.x,axes.y*instance.w,axes.w),vec3(.001));
 normal=normalize(vec3(dot(corrected.xz,vec2(axis.x,-axis.y)),corrected.y,dot(corrected.xz,axis.yx)));
 vec3 delta=world-eye;
 depth=dot(delta,forward);
 gl_Position=vec4(dot(delta,right)*lens.x,dot(delta,up)*lens.y,depth*clip.x-clip.y,depth);
 base=appearance.rgb;glass=appearance.a;
 material=modelMaterial;tileUV=modelUV;footprint=p.xz;
}`;

const fragment=`#version 300 es
precision highp float;
in vec3 world,normal,local,localNormal;
flat in vec3 base;
flat in float glass;
in float depth;
flat in float material;
in vec2 tileUV,footprint;
uniform vec3 tint,fog,eye;
uniform float sunlight,lights,street,farClip,shaderDetail;
uniform sampler2D microSurface;
out vec4 color;

vec3 skyReflection(vec3 ray){
 vec3 horizon=mix(vec3(.11,.18,.23),vec3(.58,.67,.77),sunlight);
 vec3 zenith=mix(vec3(.029,.07,.13),vec3(.20,.43,.72),sunlight);
 vec3 air=mix(horizon,zenith,smoothstep(-.04,.70,ray.y));
 vec3 reflectedGround=mix(vec3(.014,.026,.037),vec3(.14,.16,.18),sunlight);
 air=mix(reflectedGround,air,smoothstep(-.28,.06,ray.y));
 float sun=max(0.0,dot(ray,normalize(vec3(-.64,.32,.60))));
 return air+vec3(.96,.50,.24)*pow(sun,14.0)*(.16+sunlight*.44);
}

vec3 modernMaterial(float code,float fade){
 bool window=code<1.5||code>4.5;
 bool farGlass=code>4.5;
 vec2 grid=fract(tileUV);
 float frame=(1.0-smoothstep(.023,.064,min(grid.x,1.0-grid.x)))+
             (1.0-smoothstep(.063,.15,min(grid.y,1.0-grid.y)));
 if(farGlass)frame*=1.0-smoothstep(.25,.9,max(fwidth(tileUV.x),fwidth(tileUV.y)));
 if(shaderDetail<.8||((farGlass||depth>60.0)&&fade<.84)){
  vec3 diffuse=window?mix(vec3(.18,.30,.38),base,.52):
   code<2.5?vec3(.43,.47,.49):code>3.5?vec3(.24,.28,.30):vec3(.44,.46,.45);
  float sun=max(.03,dot(normal,normalize(vec3(-.64,.60,.48))));
  vec3 color=diffuse*(.55+.29*sun+.38*sunlight);
  if(window){
   float occupied=fract(sin(dot(floor(tileUV)+floor(world.xz*.06),vec2(13.17,93.13)))*51761.0);
   float band=smoothstep(.12,.24,grid.y)*(1.0-smoothstep(.61,.81,grid.y));
   color+=vec3(.32,.22,.13)*band*smoothstep(.84,.99,occupied)*lights*(1.1-sunlight);
   if(farGlass)color=mix(color,color*.62+vec3(.10,.105,.11),min(.95,frame));
  }
  return color;
 }
 float tx=abs(localNormal.x)>.68?local.z:local.x;
 vec2 uv=abs(normal.y)>.62?world.xz*.19:vec2(tx,world.y)*.23;
 vec3 micro=fade>.02?texture(microSurface,uv).rgb:vec3(.5);
 vec3 V=normalize(eye-world),L=normalize(vec3(-.64,.60,.48));
 vec3 N=normal;
 if(code>1.5&&code<4.5&&fade>.03){
  // Derivatives of the shared height map provide small surface irregularities.
  vec3 q0=dFdx(world),q1=dFdy(world);
  vec3 r1=cross(q1,N),r2=cross(N,q0);
  float det=dot(q0,r1);
  vec3 grad=sign(det)*(dFdx(micro.r)*r1+dFdy(micro.r)*r2);
  N=normalize(abs(det)*N-grad*.011*fade+N*.000001);
 }
 float metalness=code>1.5&&code<2.5?.79:0.0;
 float rough=window?.18:metalness>.1?.32:code>3.5?.49:.74;
 rough=clamp(rough+(micro.g-.5)*.14*fade,.12,.90);
 vec3 palette=window?mix(vec3(.115,.24,.305),base,.47):
   metalness>.1?mix(vec3(.58,.63,.64),base,.32):
   code>3.5?vec3(.175,.217,.24):mix(vec3(.54,.56,.54),base,.27);
 vec3 diffuse=pow(max(palette,vec3(.015)),vec3(2.2))*(.94+.12*micro.b*fade);
 vec3 F0=window?vec3(.16,.215,.24):mix(vec3(.045),diffuse,metalness);
 float viewDot=max(.002,dot(N,V)),sunDot=max(0.0,dot(N,L));
 vec3 H=normalize(L+V),R=reflect(-V,N);
 float halfDot=max(0.0,dot(N,H)),a2=pow(rough,4.0);
 float denom=halfDot*halfDot*(a2-1.0)+1.0;
 float distribution=a2/max(.0001,3.14159*denom*denom);
 float k=pow(rough+1.0,2.0)*.125;
 float visibility=(viewDot/(viewDot*(1.0-k)+k))*(sunDot/(sunDot*(1.0-k)+k));
 vec3 F=F0+(vec3(1.0)-F0)*pow(1.0-viewDot,5.0);
 vec3 direct=F*distribution*visibility/max(.025,4.0*viewDot*sunDot);
 vec3 bounce=skyReflection(normalize(mix(R,N,rough*rough*.70)));
 vec3 color=diffuse*(.28+.38*max(N.y,.025)+sunDot*(.36+.66*sunlight))*(1.0-metalness*.74);
 color+=bounce*F*(window?1.22:.75)+direct*vec3(1,.76,.59)*sunDot*sunlight*.23;
 if(window){
  vec2 sequence=floor(tileUV)+floor(world.xz*.06)*vec2(17.61,37.77);
  float occupancy=fract(sin(dot(sequence,vec2(13.17,93.13)))*51761.0);
  float band=smoothstep(.09,.23,grid.y)*(1.0-smoothstep(.67,.90,grid.y));
  color+=vec3(.77,.48,.26)*band*smoothstep(.78,.95,occupancy)*lights*(1.12-sunlight)*.55;
  if(farGlass)color=mix(color,color*.45+vec3(.035,.04,.045),clamp(frame,0.0,.95));
 }
 // A soft highlight shoulder followed by conversion from linear light to sRGB.
 return pow(max(color/(1.0+color*.48),vec3(.0)),vec3(1.0/2.2));
}

void main(){
 if(glass < -6.5){
  float d=length(footprint*2.0);
  float alpha=(1.0-smoothstep(.15,.96,d))*.59;
  if(alpha<.004)discard;
  color=vec4(base,alpha);
  return;
 }
 vec3 light=normalize(vec3(-.55,.85,.28));
 float illumination=.39+.58*max(0.0,dot(normal,light))+.15*max(0.0,normal.y);
 vec3 rgb=base*(illumination+sunlight*.35)*tint;
 float detailFade=1.0-smoothstep(32.0,135.0,depth);
 if(material>5.5){
  vec3 n=faceforward(normal,normalize(world-eye),normal);
  vec3 ray=reflect(normalize(world-eye),n);
  float warm=max(0.0,dot(n,normalize(vec3(-.62,.52,.46))));
  float grain=texture(microSurface,world.xz*.26+vec2(0.,world.y*.19)).g-.5;
  vec3 sky=skyReflection(ray);
  // Analytic reflection of the existing central tower in the curtain wall and pool.
  // One cylinder intersection; no reflection camera, framebuffer or extra draw pass.
  if(material>7.5&&material<9.5){
   vec2 dir=ray.xz;
   float aa=max(dot(dir,dir),.0001),bb=dot(world.xz,dir);
   float disc=bb*bb-aa*(dot(world.xz,world.xz)-19.*19.);
   float travel=(-bb-sqrt(max(disc,0.)))/aa;
   float altitude=world.y+ray.y*travel;
   if(disc>0.&&travel>0.&&altitude>0.&&altitude<112.){
    float band=smoothstep(.05,.16,fract(altitude*.20));
    sky=mix(sky,mix(vec3(.15,.19,.20),vec3(.23,.34,.38),band),.76);
   }
  }
  if(material>10.5){
   float leaf=fract(material);
   rgb=mix(vec3(.14,.23,.17),vec3(.34,.43,.25),leaf)*(.53+.31*sunlight+.42*warm);
  }else if(material>9.5)rgb=vec3(.26,.23,.18)*(.68+.29*warm+grain*.15);
  else if(material<6.5)rgb=vec3(.51,.359,.223)*(.52+.39*warm+.23*sunlight)+sky*vec3(.40,.29,.18);
  else if(material<7.5)rgb=vec3(.72,.69,.61)*(.46+.32*warm+.17*max(n.y,0.)+.20*sunlight+grain*.085);
  else if(material<8.5){
   float fr=pow(1.-abs(dot(n,normalize(eye-world))),3.);
   float fins=smoothstep(.87,.98,cos(tileUV.x*18.85))*(1.-smoothstep(.1,.4,fwidth(tileUV.x)));
   vec2 inside=world.zy+ray.zy*(1.5+abs(ray.x));
   float ceiling=smoothstep(.81,1.,cos(inside.y*1.94))*smoothstep(.45,.9,cos(inside.x*.85));
   float groundShade=smoothstep(0.,2.5,world.y);
   rgb=mix(vec3(.085,.145,.15)+vec3(.20,.13,.065)*ceiling,sky,.44+.36*fr)
       +vec3(.11,.076,.045)*fins;
   rgb*=.81+.19*groundShade;
  }else{
   // Reflect the basin's own band, using the vertical skew plane of the sculpture.
   vec2 axis=vec2(cos(-.48),sin(-.48)),across=vec2(-axis.y,axis.x);
   vec2 p=world.xz-vec2(9.,48.);
   vec2 plane=across-axis*(1.25/3.35);
   float divisor=dot(ray.xz,plane);
   float t=abs(divisor)>.001?-dot(p,plane)/divisor:-1.;
   vec2 ring=vec2(dot(p+t*ray.xz,axis),world.y+t*ray.y-4.63);
   float ripple=.036*sin(world.x*8.+world.z*3.4);
   float radius=length(ring)+ripple;
   float band=t>0.?1.-smoothstep(.27,.64,abs(radius-3.35)):0.;
   rgb=mix(vec3(.055,.12,.125),mix(sky,vec3(.48,.33,.20),band*.94),.70)
       +grain*.025+ripple*.13;
  }
 }else if(material>.5)rgb=modernMaterial(material,detailFade);
 else if(glass>0.0 && abs(normal.y)<.65){
  float horizontal=abs(localNormal.x)>.67?local.z:local.x;
  vec2 cell=vec2(horizontal*.63,world.y*.36);
  vec2 tile=fract(cell);
  float pane=smoothstep(.11,.16,tile.x)*(1.0-smoothstep(.85,.91,tile.x))*smoothstep(.18,.24,tile.y)*(1.0-smoothstep(.72,.81,tile.y));
  float noise=fract(sin(dot(floor(cell),vec2(17.13,91.7)))*18471.17);
  float window=pane*smoothstep(.48,.89,noise)*(1.0-smoothstep(.22,1.1,max(fwidth(cell.x),fwidth(cell.y))));
  rgb+=mix(vec3(.55,.73,.80),vec3(.95,.74,.49),noise)*lights*glass*window*.55;
  float mullion=smoothstep(.11,.17,tile.x)*smoothstep(.09,.16,tile.y);
  vec3 reflected=reflect(normalize(world-eye),normal);
  float horizon=exp(-abs(reflected.y+.08)*3.7);
  vec3 glassReflection=mix(fog,vec3(.53,.66,.71),smoothstep(-.16,.55,reflected.y));
  rgb=mix(rgb*.87,rgb*.73+glassReflection*(.28+horizon*.20),pane*detailFade*.67);
  rgb+=mix(vec3(.012,.018,.020),vec3(.064,.082,.094),clamp(.22+.22*sin(world.y*.13),0.0,1.0))*mullion;
  rgb+=vec3(.037,.044,.044)*exp(-abs(tile.y-.81)*68.0)*detailFade;
 }
 if(glass<0.0 && glass>-2.0)rgb+=base*(-glass)*.45;
 if(glass<=-2.0&&glass>=-4.0){
  vec2 tile=(glass < -3.5 ? local.xz : world.xz)*(glass < -3.5 ? vec2(.87,1.17) : vec2(.38));
  vec2 seam=abs(fract(tile+.5)-.5);
  float paving=(1.0-smoothstep(.008,.045,min(seam.x,seam.y)))*detailFade;
  float tone=fract(sin(dot(floor(tile+.5),vec2(13.7,9.21)))*1281.7)*exp(-depth*.032);
  vec2 grainCell=world.xz*11.0;
  float grain=fract(sin(dot(floor(grainCell),vec2(37.7,4.13)))*761.32)*
    (1.0-smoothstep(.36,1.16,max(fwidth(grainCell.x),fwidth(grainCell.y))));
  rgb+=vec3(.018,.024,.026)*exp(-length(world.xz)*.004);
  if(glass>-2.5||glass<-3.5)rgb+=-.041*paving+.026*tone;
  rgb+=vec3(.022,.024,.022)*grain*detailFade;
  vec3 A=normalize(eye-world);
  float glancing=pow(1.0-abs(dot(A,normal)),4.0);
  if(glass<-2.5)rgb+=fog*glancing*(glass>-3.5?.23:.12);
  rgb=mix(rgb,fog,smoothstep(500.0,1500.0,depth)*.50);
 }
 if(glass < -4.5 && glass > -5.5){
  float lattice=.62+.10*sin(world.x*24.0)*sin(world.z*31.0)+.08*sin(world.y*29.0+world.z*21.0);
  rgb*=mix(1.0,lattice+.30,detailFade);
 }
 if(glass < -5.5 && glass >= -6.5){
  float glaze=pow(1.0-max(0.0,dot(normalize(eye-world),normal)),3.5);
  rgb+=mix(vec3(.013,.019,.021),fog*.52,glaze)*(.72+.28*sin(local.y*18.0));
 }
 float haze=street*exp(-max(0.0,world.y)*.017);
 float mist=1.0-exp(-max(0.0,depth-45.0)*(.00079+.0014*haze));
 float alpha=glass==-2.0?1.0-smoothstep(farClip*.56,farClip*.94,depth):1.0;
 color=vec4(mix(rgb,fog,clamp(mist,0.0,.95)),alpha);
}`;

const cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
const dot=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
const unit=a=>{const l=Math.hypot(...a)||1;return a.map(n=>n/l);};
const sub=(a,b)=>a.map((v,i)=>v-b[i]);

function geometry(){
 const data=[];
 function face(a,b,c,d){
  const normal=unit(cross(sub(b,a),sub(c,a)));
  for(const point of [a,b,c,a,c,d])data.push(...point,...normal);
 }
 return {data,face};
}
function prism(sides,taper=1){
 const {data,face}=geometry();
 const point=(i,y)=>{const angle=(i+.5)*Math.PI*2/sides,k=y?taper:1;return [Math.cos(angle)*k*.56,y,Math.sin(angle)*k*.56];};
 for(let i=0;i<sides;i++){
  const a=point(i,0),b=point(i+1,0),c=point(i+1,1),d=point(i,1);
  face(a,d,c,b);
  face([0,1,0],c,d,[0,1,0]);
  face([0,0,0],a,b,[0,0,0]);
 }
 return data;
}
function box(ramp=false){
 const {data,face}=geometry();
 const a=[-.5,0,-.5],b=[.5,0,-.5],c=[.5,0,.5],d=[-.5,0,.5];
 const [e,f,g,h]=[a,b,c,d].map(p=>[p[0],ramp&&p[2]>0?.025:1,p[2]]);
 face(a,e,f,b);face(b,f,g,c);face(c,g,h,d);face(d,h,e,a);face(e,h,g,f);face(a,b,c,d);
 return data;
}
function plane(){
 const {data,face}=geometry();
 face([-.5,0,-.5],[-.5,0,.5],[.5,0,.5],[.5,0,-.5]);
 return data;
}
function ring(sides,inner=.34){
 const {data,face}=geometry();
 const point=(i,width,y)=>[Math.cos(i*Math.PI*2/sides)*width,y,Math.sin(i*Math.PI*2/sides)*width];
 for(let i=0;i<sides;i++){
  const a=point(i,.5,0),b=point(i+1,.5,0),c=point(i+1,.5,1),d=point(i,.5,1);
  const e=point(i,inner,0),f=point(i+1,inner,0),g=point(i+1,inner,1),h=point(i,inner,1);
  face(a,d,c,b);face(e,f,g,h);face(d,h,g,c);face(a,b,f,e);
 }
 return data;
}
function canopy(){
 const {data,face}=geometry(),bands=6,sides=12;
 function point(b,i){
  const a=i/sides*Math.PI*2,t=b/bands*Math.PI;
  const edge=1+.12*Math.sin(a*3+t*2)+.08*Math.cos(a*5-t*3);
  return [Math.cos(a)*Math.sin(t)*.5*edge,(1-Math.cos(t))*.5,Math.sin(a)*Math.sin(t)*.5*edge];
 }
 for(let b=0;b<bands;b++)for(let i=0;i<sides;i++){
  const a=point(b,i),b2=point(b,i+1),c=point(b+1,i+1),d=point(b+1,i);
  face(a,d,b===bands-1?b2:c,b2);
 }
 return data;
}
function shader(gl,type,source){
 const handle=gl.createShader(type);gl.shaderSource(handle,source);gl.compileShader(handle);
 if(!gl.getShaderParameter(handle,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(handle));
 return handle;
}
function surfaceTexture(gl){
 const size=64,buffer=new Uint8Array(size*size*4);
 for(let y=0;y<size;y++)for(let x=0;x<size;x++){
  const a=x*Math.PI*2/size,b=y*Math.PI*2/size;
  const coarse=Math.sin(5*a+3*b)*Math.cos(7*b-2*a),brush=Math.sin(15*a+2*b),fine=Math.sin(23*a+19*b);
  const i=(y*size+x)*4;
  buffer[i]=128+38*coarse+19*fine;
  buffer[i+1]=128+33*brush+22*coarse;
  buffer[i+2]=126+42*coarse+10*fine;
  buffer[i+3]=255;
 }
 const texture=gl.createTexture();
 gl.bindTexture(gl.TEXTURE_2D,texture);
 gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA8,size,size,0,gl.RGBA,gl.UNSIGNED_BYTE,buffer);
 gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR);
 gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);gl.generateMipmap(gl.TEXTURE_2D);
 return texture;
}
const settings={
 day:{tint:[1.14,1.10,1.08],fog:[.39,.51,.62],sun:1,light:.22},
 dusk:{tint:[1.06,.99,.94],fog:[.23,.29,.39],sun:.56,light:.91},
 night:{tint:[.68,.83,1.04],fog:[.061,.10,.17],sun:.10,light:1.31}
};

export function renderer(canvas){
 const gl=canvas.getContext('webgl2',{antialias:false,alpha:true,preserveDrawingBuffer:true});
 if(!gl)throw Error('此设备无法启动 WebGL 2，仍可通过城区列表浏览历史资料');
 const debug=gl.getExtension('WEBGL_debug_renderer_info');
 const software=Boolean(debug&&/swiftshader|llvmpipe|software|microsoft basic|\bwarp\b/i.test(
  gl.getParameter(debug.UNMASKED_RENDERER_WEBGL)||''));
 const program=gl.createProgram(),vs=shader(gl,gl.VERTEX_SHADER,vertex),fs=shader(gl,gl.FRAGMENT_SHADER,fragment);
 gl.attachShader(program,vs);gl.attachShader(program,fs);gl.linkProgram(program);
 if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));
 gl.deleteShader(vs);gl.deleteShader(fs);gl.useProgram(program);gl.enable(gl.DEPTH_TEST);gl.disable(gl.DITHER);
 gl.enable(gl.BLEND);gl.blendFuncSeparate(gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA,gl.ONE,gl.ONE_MINUS_SRC_ALPHA);
 const uniforms=Object.fromEntries(['eye','right','up','forward','lens','clip','tint','fog','sunlight','lights','street','farClip','shaderDetail','microSurface'].map(k=>[k,gl.getUniformLocation(program,k)]));
 const microSurface=surfaceTexture(gl);
 gl.uniform1i(uniforms.microSurface,0);
 const groups={};
 const shapeGroups={plane:plane(),box:box(),ramp:box(true),hex:prism(6),taper:prism(8,.53),
  round:prism(24),ring:ring(36),arch:ring(8),inlay:ring(36,.494),canopy:canopy()};
 const sources={...Object.fromEntries(Object.entries(shapeGroups).map(([key,data])=>[key,{data,stride:6}])),
  ...architectureMeshes(),...civicMeshes(),contact:{data:plane(),stride:6}};
 for(const [kind,{data,stride}] of Object.entries(sources)){
  const vao=gl.createVertexArray(),vertices=gl.createBuffer(),instances=gl.createBuffer();
  gl.bindVertexArray(vao);gl.bindBuffer(gl.ARRAY_BUFFER,vertices);
  gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(data),gl.STATIC_DRAW);
  for(let i=0;i<2;i++){gl.enableVertexAttribArray(i);gl.vertexAttribPointer(i,3,gl.FLOAT,false,stride*4,i*12);}
  if(stride===9){
   gl.enableVertexAttribArray(5);gl.vertexAttribPointer(5,1,gl.FLOAT,false,36,24);
   gl.enableVertexAttribArray(6);gl.vertexAttribPointer(6,2,gl.FLOAT,false,36,28);
  }
  gl.bindBuffer(gl.ARRAY_BUFFER,instances);
  for(let i=0;i<3;i++){gl.enableVertexAttribArray(i+2);gl.vertexAttribPointer(i+2,4,gl.FLOAT,false,48,i*16);gl.vertexAttribDivisor(i+2,1);}
  groups[kind]={vao,vertices,instances,count:data.length/stride,buffer:new Float32Array(0),items:[]};
 }
 let frame={eye:[0,0,0],right:[1,0,0],up:[0,1,0],forward:[0,0,1],lens:[1,1]};
 let environment=settings.dusk,ratio=1,sky={...environment},detail=1;
 function setScene(parts){
  for(const group of Object.values(groups))group.items=[];
  for(const part of parts){
   groups[part.kind]?.items.push(part);
   if(part.near)groups[part.near]?.items.push(part);
  }
  for(const group of Object.values(groups)){
   group.buffer=new Float32Array(group.items.length*12);
  }
 }
 function size(quality){
  const scale=software?{high:.92,balanced:.69,low:.52}:{high:1.65,balanced:1.13,low:.76};
  ratio=Math.min(devicePixelRatio||1,scale[quality]||scale.balanced);
  detail=software?({high:1.13,balanced:.84,low:.55}[quality]||.84):
   ({high:1.35,balanced:1,low:.65}[quality]||1);
  const w=Math.max(1,Math.round(canvas.clientWidth*ratio)),h=Math.max(1,Math.round(canvas.clientHeight*ratio));
  if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h;}
  gl.viewport(0,0,w,h);
 }
 function draw(camera,factor=.16,walk=null){
  const {x,z,yaw,pitch,distance,look}=camera;
  let eye=[x+Math.sin(yaw)*Math.cos(pitch)*distance,look+Math.sin(pitch)*distance,z+Math.cos(yaw)*Math.cos(pitch)*distance];
  let forward=unit(sub([x,look,z],eye)),zoom=1.86;
  if(walk){
   const t=walk.blend??1;
   const approach=[Math.sin(walk.yaw)*Math.cos(walk.pitch),Math.sin(walk.pitch),Math.cos(walk.yaw)*Math.cos(walk.pitch)];
   eye=eye.map((value,i)=>value+([walk.x,walk.y,walk.z][i]-value)*t);
   const turn=Math.atan2(forward[0],forward[2]),heading=Math.atan2(Math.sin(walk.yaw-turn),Math.cos(walk.yaw-turn));
   const tilt=Math.asin(forward[1])+(walk.pitch-Math.asin(forward[1]))*t;
   forward=t===1?approach:[Math.sin(turn+heading*t)*Math.cos(tilt),Math.sin(tilt),Math.cos(turn+heading*t)*Math.cos(tilt)];
   const vertical=1/Math.tan(walk.fov*Math.PI/360);
   const horizontal=canvas.width/canvas.height/Math.tan(56*Math.PI/180);
   zoom+=(Math.max(vertical,horizontal)-zoom)*t;
  }
  const right=unit(cross(forward,[0,1,0])),up=cross(right,forward);
  const lens=[zoom*canvas.height/canvas.width,zoom];
  frame={eye,right,up,forward,lens};
  for(const key of ['tint','fog'])sky[key]=sky[key].map((v,i)=>v+(environment[key][i]-v)*factor);
  for(const key of ['sun','light'])sky[key]+=(environment[key]-sky[key])*factor;
  gl.clearColor(0,0,0,0);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
  for(const key of ['eye','right','up','forward'])gl.uniform3fv(uniforms[key],frame[key]);
  gl.uniform2fv(uniforms.lens,lens);
  const far=walk?700:2050,near=walk?.blend===1?.15:2.8;
  gl.uniform2f(uniforms.clip,(far+near)/(far-near),2*far*near/(far-near));
  gl.uniform1f(uniforms.farClip,far);
  gl.uniform1f(uniforms.shaderDetail,software&&detail<1?.67:detail);
  for(const key of ['tint','fog'])gl.uniform3fv(uniforms[key],sky[key]);
  gl.uniform1f(uniforms.sunlight,sky.sun);gl.uniform1f(uniforms.lights,sky.light);
  gl.uniform1f(uniforms.street,walk?.outdoors?walk.blend??1:0);
  for(const [kind,group] of Object.entries(groups)){
   let cursor=0;
   for(const part of group.items){
    const grow=part.temporal?.current??1;
    if(grow<.007)continue;
    if(part.lod&&Math.hypot(part.x-eye[0],part.z-eye[2])+Math.abs(part.y-eye[1])*.75>part.lod*detail)continue;
    if(part.near){
     const distance=Math.hypot(part.x-eye[0],part.z-eye[2])+Math.abs(part.y-eye[1])*.50;
     const detailed=Boolean(walk&&walk.blend>.80&&detail>.67&&distance<(part.width>30?48:33)*detail);
     if(detailed!==(kind===part.near))continue;
    }
    const delta=sub([part.x,part.y*grow,part.z],eye),depth=dot(delta,forward);
    const limit=Math.max(part.width,part.height,part.depth)*1.4;
    if(depth+limit<0||walk&&depth-limit>far||Math.abs(dot(delta,right))*lens[0]>depth+limit*2||
       Math.abs(dot(delta,up))*lens[1]>depth+limit*2)continue;
    const {color}=part;
    group.buffer.set([part.x,part.y,part.z,grow,part.width,part.height,part.angle||0,part.depth,
      color[0],color[1],color[2],part.light||0],cursor);
    cursor+=12;
   }
   if(!cursor)continue;
   if(kind==='contact')gl.depthMask(false);
   gl.bindVertexArray(group.vao);gl.bindBuffer(gl.ARRAY_BUFFER,group.instances);
   gl.bufferData(gl.ARRAY_BUFFER,group.buffer.subarray(0,cursor),gl.DYNAMIC_DRAW);
   gl.drawArraysInstanced(gl.TRIANGLES,0,group.count,cursor/12);
   if(kind==='contact')gl.depthMask(true);
  }
 }
 function project(x,y,z){
  const delta=sub([x,y,z],frame.eye),depth=dot(delta,frame.forward);
  if(depth<=.18)return null;
  return {x:(.5+.5*dot(delta,frame.right)*frame.lens[0]/depth)*canvas.clientWidth,
          y:(.5-.5*dot(delta,frame.up)*frame.lens[1]/depth)*canvas.clientHeight,depth};
 }
 return {setScene,size,draw,project,environment:name=>{environment=settings[name]||settings.dusk;},
  capture:()=>canvas.toDataURL('image/png'),dispose(){
   for(const group of Object.values(groups)){
    gl.deleteBuffer(group.vertices);gl.deleteBuffer(group.instances);gl.deleteVertexArray(group.vao);
   }
   gl.deleteTexture(microSurface);gl.deleteProgram(program);
   gl.getExtension('WEBGL_lose_context')?.loseContext();
  }};
}
