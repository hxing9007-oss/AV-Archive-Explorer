import * as T from './three.module.min.js';

// Extract just the bright filaments from the resolved canvas. Keep the original
// MSAA surface (and all the dry stone, tree and sky detail) untouched. Two small
// separable passes spread the light; no extra scene traversal or HDR depth target.
export function halation(renderer){
 const pass=new T.Scene(),camera=new T.Camera(),geometry=new T.BufferGeometry();
 geometry.setAttribute('position',new T.Float32BufferAttribute([-1,-1,0,3,-1,0,-1,3,0],3));
 const target=()=>new T.WebGLRenderTarget(1,1,{depthBuffer:false,stencilBuffer:false});
 const a=target(),b=target();
 const vertexShader=`varying vec2 uv0;
  void main(){uv0=position.xy*.5+.5;gl_Position=vec4(position.xy,0.,1.);}`;
 const material=(uniforms,body)=>new T.ShaderMaterial({
  vertexShader,uniforms,depthTest:false,depthWrite:false,toneMapped:false,
  fragmentShader:'varying vec2 uv0;\nuniform sampler2D src;\nuniform vec2 shift;\n'+body
 });
 const pixels=new T.Vector2(),step=new T.Vector2();
 const bright=material({src:{value:null},shift:{value:pixels}},`
  vec3 chip(vec2 coord){
   vec3 c=texture2D(src,coord).rgb;
   float peak=max(c.r,max(c.g,c.b));
   float key=smoothstep(.69,1.,peak)*smoothstep(.32,.76,dot(c,vec3(.33,.55,.12)));
   // Twilight sky and blue reflections should not spread onto the skyline.
   float warm=smoothstep(-.035,.119,c.r-c.b);
   return pow(c,vec3(2.3))*key*(.46+.54*warm);
  }
  void main(){
   vec2 a=shift*vec2(1.,-1.);
   vec3 sum=chip(uv0-shift)+chip(uv0+shift)+chip(uv0-a)+chip(uv0+a);
   gl_FragColor=vec4(.25*sum,1.);
  }`);
 const blur=material({src:{value:null},shift:{value:step}},`
  void main(){
   vec2 u=shift*1.38,v=shift*3.22;
   vec3 p1=texture2D(src,uv0-u).rgb+texture2D(src,uv0+u).rgb;
   vec3 p2=texture2D(src,uv0-v).rgb+texture2D(src,uv0+v).rgb;
   gl_FragColor=vec4(.228*texture2D(src,uv0).rgb+.314*p1+.072*p2,1.);
  }`);
 const scatter=material({src:{value:a.texture},original:{value:null},shift:{value:step},width:{value:1}},`
  uniform sampler2D original;
  uniform float width;
  void main(){
   vec3 base=texture2D(original,uv0).rgb;
   vec3 glow=texture2D(src,uv0).rgb;
   vec2 d=shift*2.24,flip=d*vec2(1.,-1.);
   glow+=.21*(texture2D(src,uv0+d).rgb+texture2D(src,uv0-d).rgb+
              texture2D(src,uv0+flip).rgb+texture2D(src,uv0-flip).rgb);
   // Headroom is per channel, so warm lamps retain their hue near white.
   gl_FragColor=vec4(glow*(1.-base)*vec3(.353,.303,.279)*width,1.);
  }`);
 scatter.transparent=true;
 scatter.blending=T.AdditiveBlending;
 const triangle=new T.Mesh(geometry,bright);
 triangle.frustumCulled=false;
 pass.add(triangle);
 let sample;
 function dispose(){
  a.dispose();b.dispose();sample?.dispose();sample=null;
  for(const m of [bright,blur,scatter])m.dispose();
  geometry.dispose();
 }
 function draw(film){
  const {width:w,height:h}=renderer.domElement;
  if(w<8||h<8)return;
  const scale=film?3:4;
  const x=Math.ceil(w/scale),y=Math.ceil(h/scale);
  if(!sample||sample.image.width!==w||sample.image.height!==h){
   sample?.dispose();
   sample=new T.FramebufferTexture(w,h);
   sample.magFilter=sample.minFilter=T.LinearFilter;
   bright.uniforms.src.value=scatter.uniforms.original.value=sample;
  }
  a.setSize(x,y);b.setSize(x,y);
  renderer.copyFramebufferToTexture(sample);
  const previous=renderer.autoClear,oldTarget=renderer.getRenderTarget();
  const render=(shader,buffer)=>{
   triangle.material=shader;
   renderer.setRenderTarget(buffer);
   renderer.render(pass,camera);
  };
  try{
   renderer.autoClear=false;
   pixels.set(.25/x,.25/y);
   render(bright,a);
   blur.uniforms.src.value=a.texture;
   const radius=T.MathUtils.clamp(h/1000,.64,1.86)*3.24;
   step.set(radius/w,0);
   render(blur,b);
   blur.uniforms.src.value=b.texture;
   step.set(0,radius/h);
   render(blur,a);
   step.set(radius/w,radius/h);
   scatter.uniforms.width.value=film?1:.77;
   render(scatter,oldTarget);
  }finally{
   renderer.autoClear=previous;
   renderer.setRenderTarget(oldTarget);
  }
 }
 return {draw,dispose};
}
