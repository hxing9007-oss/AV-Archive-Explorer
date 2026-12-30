import {levels} from './district.js';
import * as T from './three.module.min.js';

// Linear RGB light field. Evaluate only occupied texels, avoiding per-lot
// canvas shadow filters and a synchronous GPU canvas readback at upload.
export function groundLight(city,world,f){
 const extent=Math.min(420,city.limit),size=2048,k=size/(2*extent);
 const pixels=new Uint8ClampedArray(size*size*4);
 function splat(x,z,r,c,amount){
  const u=size*.5+x*k-.5,v=size*.5+z*k-.5,s=r*k;
  const x0=Math.max(0,Math.ceil(u-s)),x1=Math.min(size-1,u+s);
  for(let j=Math.max(0,Math.ceil(v-s));j<=Math.min(size-1,v+s);j++){
   const y=(j-v)/s;
   for(let i=x0;i<=x1;i++){
    const t=(i-u)/s,b=1-t*t-y*y;
    if(b>0)pixels[(j*size+i)*4+c]+=amount*b*b*b;
   }
  }
 }
 for(const l of city.lots){
  if(!l.tenant||Math.hypot(l.x,l.z)>extent+30)continue;
  const {w,d,yaw,x,z}=l,s=Math.sin(yaw),c=Math.cos(yaw);
  const height=l.zone?5+3.36*levels(l):[50,24,19,22,18][l.slot];
  const r=Math.hypot(w,d)*.5+10;
  const start=Math.max(0,Math.floor((x-r+extent)*k)),end=Math.min(size,(x+r+extent)*k);
  for(let j=Math.max(0,Math.floor((z-r+extent)*k));j<Math.min(size,(z+r+extent)*k);j++){
   const dz=(j+.5)/k-extent-z;
   for(let i=start;i<end;i++){
    const dx=(i+.5)/k-extent-x;
    const a=Math.abs(dx*c-dz*s)-w*.5+2,b=Math.abs(dx*s+dz*c)-d*.5+2;
    const u=Math.max(0,a),v=Math.max(0,b);
    const dist=Math.max(0,Math.sqrt(u*u+v*v)-2);
    const idx=4*(j*size+i);
    pixels[idx]+=165/(1+dist*2.8)+48*Math.max(0,1-dist*.16);
    // Sky visibility falls towards the base of taller buildings.
    pixels[idx+2]+=Math.min(135,height*4)/(1+dist*.33);
   }
  }
  for(let side=0;side<4;side++){
   const span=side%2?d:w,front=side%2?w:d;
   const ang=side*Math.PI/2-yaw,cs=Math.cos(ang),sn=Math.sin(ang);
   for(let j=3;j<span-1;j+=5.2){
    const u=j-span/2,v=front/2+.94;
    splat(x+u*cs-v*sn,z+u*sn+v*cs,5.5,1,127+64*Math.sin(j*7+l.slot));
   }
  }
 }
 for(const {x,z,width,depth} of world.solids){
  // Sky occlusion from the tree crown lands slightly down-sun from the
  // trunk. Alpha remains separate from the direct light and joint masks.
  if(width===.34||width===.36||width===2.18||width===.24){
   const size=width===.36?2.46:4.62;
   splat(x+1.13,z-1.68,size,3,142);
   splat(x+.38,z-.58,size*.62,3,91);
  }
  if(width>2&&width<17&&depth>2&&depth<13&&width!==2.18){
   const radius=Math.min(width,depth)*.84;
   for(let j=0;j<4;j++){
    const offset=(j/3-.5)*Math.abs(width-depth);
    splat(x+(width>depth?offset:0),z+(width<depth?offset:0),radius,0,81);
   }
  }
  if(width>=2.5||!Number.isFinite(width))continue;
  splat(x,z,width<.5?2.9:1.9,0,137);
  if(width===.34||width===2.18)splat(x,z,3.6,1,124);
 }
 // The path lights use the actual lamp positions, not a repeating pattern.
 const lights=world.lightPoints||[];
 for(let j=0;j<lights.length;j+=3){
  const x=lights[j],h=lights[j+1],z=lights[j+2];
  if(h<.65)continue;
  splat(x,z,2.4+h*.65,1,77);
  splat(x,z,.68+h*.23,1,81);
 }
 const map=new T.DataTexture(new Uint8Array(pixels.buffer),size,size);
 map.generateMipmaps=true;map.minFilter=T.LinearMipmapLinearFilter;map.magFilter=T.LinearFilter;
 map.needsUpdate=true;
 for(const m of [f.road,f.paving,f.stone]){
  m.defines={...m.defines,PRECINCT_LIGHT:1};
  m.userData.precinct={map,extent};
  m.needsUpdate=true;
 }
}
