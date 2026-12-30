import * as T from './three.module.min.js';

// Paired cypress crowns on crossed, shallowly bowed planes. No per-frame billboarding.
export function gardens(f,world){
 const {trim,geo,V,rod,instance}=f;
 const needles=f.std(0xd6eddc,.94,0,{map:f.cypress,side:T.DoubleSide,
  alphaTest:.42,alphaToCoverage:true,emissive:0x63754a,emissiveMap:f.cypress,emissiveIntensity:.39});
 const basalt=f.finish(0x47525a,.8,.14);
 const edge=f.finish(0xceba98,.49,.58);
 const bark=f.std(0x615143,.97);
 const turf=f.std(0x29472d,.96,0,{normalMap:f.stone.normalMap,normalScale:new T.Vector2(.32,.32)});
 const shapes=[0,1].map(id=>{
  const g=new T.PlaneGeometry(1,1,6,5);
  const {position,uv}=g.attributes;
  for(let i=0;i<uv.count;i++){
   const a=uv.getX(i),b=uv.getY(i);
   uv.setX(i,(a+id)*.5);
   position.setX(i,a-(id?.465:.535));
   position.setZ(i,Math.sin(a*Math.PI)*Math.sin(b*Math.PI)*.16);
  }
  g.computeVertexNormals();
  return g;
 });
 function cypress(x,z,h){
  rod(bark,V(x,.16,z),V(x,.52*h,z),.103);
  for(let k=0;k<4;k++){
   const a=x+z+k*Math.PI*.5;
   instance(shapes[k%2],needles,x,h*.5+.23,z,h*.46,h*(1-.03*k),h*.39,a);
  }
  world.solids.push({x,z,width:.36,depth:.36});
 }
 function bed(x,z,w,d){
  for(const [m,y,h,inset] of [[basalt,.14,.27,0],[edge,.41,.043,.02],[turf,.452,.057,-.13]])
   f.shell(m,x,z,f.rim(w,d,.74),y,h,inset,true);
  for(const s of [-1,1]){
   trim(f.bulb,x+s*(w/2+.005),.34,z,.025,.036,d-1.46);
  }
  world.solids.push({x,z,width:w,depth:d});
 }
 for(const s of [-1,1]){
  for(const z of [-36,-10]){
   if(s>0&&f.promenade?.libraryBed){
    world.solids.push({x:24.83,z,width:1.72,depth:5.2});
    continue;
   }
   bed(24.83*s,z,1.72,5.2);
   cypress(24.83*s,z-.98,6.8);
   cypress(24.83*s,z+1.06,5.34);
  }
  for(const z of [7,35]){
   bed(10.59*s,z,1.82,4.8);
   cypress(10.59*s,z,6.21+Math.sin(z+s));
  }
  for(let j=0;j<3;j++)cypress(s*(14.9+j*4.72),-51.19,6.1+1.22*Math.sin(j*3.8+s));
 }
 // Companion spires grow out of the existing raised beds, in unequal groups.
 // Preserve the axial promenade at the rotunda, the west conservatory and the map arrivals.
 for(const [x,z,h] of [
  [-19.8,7.35,6.5],[-18.5,7.23,4.29],[-14.32,7.32,5.03],
  [-13.3,32.86,6.4],[-14.62,33.34,4.65],[-20.72,33.42,4.56],
  [-15.1,40.36,5.12],[-16.41,40.39,3.82],
  [23.9,12.54,5.67],[23.6,10.7,6.67],[23.5,36.82,5.41],
  [23.85,35.36,4.12],[-36.72,-57.73,6.6],[36.72,-57.68,6.26],
  [42.42,55.07,5.77],[40.33,55.18,4.27],
  [-42.29,52.11,5.8],[-40.52,52.36,4.63]
 ]){
  if(f.promenade?.seats&&x>23&&x<24&&z>10&&z<37)continue;
  cypress(x,z,h);
 }
 // Sculpted spires punctuate the lower flowering masses, with a long break at each front door.
 for(const side of [-1,1]){
  for(const [x,z,h] of [[26,-19,5.7],[25.1,-17.85,4.61],[25.9,-42.72,4.93],
   [25.5,-4.78,6.17],[26.43,-3.28,4.79],[21.64,-51.89,5.18],
   [54.03,38.63,6.42],[55.4,40.18,4.87],[54.71,-24.89,7.49],
   [63.3,18.7,8.36],[64.97,19.5,6.34],[61.49,3.18,7.3]]){
   if(f.promenade?.libraryTrees&&side>0&&(z===-19||z===-17.85))continue;
   cypress(x*side,z,h+.6*side*Math.sin(z));
  }
 }
 // Follow the existing annular flower beds; keep axial sightlines and pedestrian cuts open.
 for(let j=0;j<8;j++){
  const a=(j+.31)*Math.PI/4;
  if(Math.sin(a)>-.7)cypress(11.9*Math.cos(a),-23-11.9*Math.sin(a),4.23+.75*Math.cos(3*a));
 }
 for(const x of [-41,-18,9,19]){
  bed(x,51.7,2.22,2.24);
  cypress(x,51.7,5.76+.92*Math.cos(x));
 }
 // Curved stone coping with open radial paths. Keep the inside edge flush for walkers.
 for(let i=0;i<8;i++){
  const angle=i*Math.PI/4+.107,span=.573;
  for(const r of [10.42,13.55]){
   const points=Array.from({length:17},(_,k)=>{
    const a=angle+span*k/16;
    return V(r*Math.cos(a),.278,-23-r*Math.sin(a));
   });
   geo(new T.TubeGeometry(new T.CatmullRomCurve3(points),24,.107,6,false),basalt);
   for(const point of points)point.y+=.104;
   geo(new T.TubeGeometry(new T.CatmullRomCurve3(points),24,.02,5,false),edge);
  }
 }
 // Stone apron with fan-cut radial joints and small bronze index marks.
 for(let i=0;i<96;i++){
  const a=i*Math.PI/48;
  const segment=(r,s,m,w)=>trim(m,r*Math.sin(a),.214,-23+r*Math.cos(a),w,.009,s,a);
  segment(9.66,1.14,basalt,.022);
  segment(14.73,2.1,basalt,.024);
  if(i%3===0)segment(14.24,.65,edge,.119);
 }
 const ledge=new T.TorusGeometry(16.81,.08,6,128);
 geo(ledge.rotateX(Math.PI/2).translate(0,.223,-23),basalt);
 f.flush();
}
