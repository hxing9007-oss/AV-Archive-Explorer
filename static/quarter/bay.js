import {tide} from './reflection.js';
import {esplanade} from './esplanade.js';
import * as T from './three.module.min.js';

// Coordinates are in metres. Only the circular centre is raised above the old promenade.
export function parterre(f,green,world){
 const {geo,trim,V,rod,instance,bulb}=f;
 const granite=f.finish(0xb3ada2,.81,.07),gold=f.finish(0xe0b277,.44,.68);
 const hedge=f.std(0x344f38,.95),paint=f.std(0xe5d5b9,.92,0,{
  roughnessMap:f.road.roughnessMap,defines:{ROAD_PAINT:1}
 });
 const pink=green.leaf.clone();pink.map=f.petals;pink.alphaTest=.24;pink.defines={PETALS:1};
 const glints=[...f.promenade?.lights||[]];
 const globe=new T.SphereGeometry(.15,8,6);
 function ring(r,s,y,m,a=0,t=Math.PI*2){
  const g=new T.RingGeometry(r,s,Math.ceil(160*t/6.28),1,a,t).rotateX(-Math.PI/2).translate(0,y,-23);
  const {position:p,uv}=g.attributes;
  for(let i=0;i<p.count;i++)uv.setXY(i,p.getX(i),p.getZ(i));
  geo(g,m);
 }
 // Sakura spreads in several low, staggered fans. Upright zelkovas carry their
 // smaller side branches along a tapered leader. Keep the same root positions.
 const branch=new T.CylinderGeometry(.43,1,1,7,1,true);
 const sprayCard=new T.PlaneGeometry(1,1).translate(0,.37,0);
 function twig(a,b,r){
  const delta=b.clone().sub(a),p=a.clone().lerp(b,.5);
  instance(branch,green.bark,...p.toArray(),r,delta.length(),r,
   new T.Quaternion().setFromUnitVectors(V(0,1,0),delta.normalize()));
 }
 function tree(x,z,h,flower){
  const phase=x*1.81+z*.72;
  const base=V(x,.14,z),fork=V(x+.17*Math.cos(phase),h*(flower?.29:.335),z+.09*Math.sin(phase));
  const leader=V(x+.36*Math.cos(phase*1.6),h*.754,z+.28*Math.sin(phase*2));
  if(green.trunk)green.trunk(base,fork,.039+h*.0187);
  else rod(green.bark,base,fork,.134);
  twig(fork,leader,.094);
  world.solids.push({x,z,width:.34,depth:.34});
  const forks=flower?13:12;
  for(let j=0;j<forks;j++){
   const a=j*2.4+phase+.25*Math.sin(phase+j*3.1),t=j/forks;
   const r=h*(flower?.404:.28)*(1-(flower?.68:.54)*t)*(.91+.25*Math.cos(phase+4*j));
   const start=fork.clone().lerp(leader,t*.94);
   const end=V(x+r*Math.cos(a),h*((flower?.47:.54)+.344*t+.061*Math.sin(j*3.9+phase)),z+r*Math.sin(a));
   const elbow=end.clone().lerp(start,.56);
   elbow.z+=.23*Math.cos(a);
   elbow.y+=.27*Math.sin(j*7.4);
   twig(start,elbow,.078-.041*t);
   twig(elbow,end,.046-.025*t);
   for(let k=0;k<8;k++){
    const b=a+k*2.4,reach=.38+.087*(k%4);
    const origin=elbow.clone().lerp(end,.17+.116*k);
    const tip=origin.clone().add(V(Math.sin(b)*reach,.17+.22*Math.cos(k+phase),Math.cos(b)*reach));
    twig(origin,tip,.018);
    const size=(flower?1.45:1.68)*(.91+.33*Math.sin(k+phase+j));
    const tilt=(flower?.57:.23)+.18*(k%6);
    const face=new T.Quaternion().setFromEuler(new T.Euler(tilt,b,.37*Math.sin(j+k),'YXZ'));
    const s=.51+.46*t+.19*Math.cos(phase*3+k*2);
    const c=flower?new T.Color(s,.55*s+.13,.68*s+.14):
     new T.Color(.46*s,.575*s,.64*s);
    instance(sprayCard,flower?pink:green.stem,tip.x,tip.y,tip.z,size*(flower?1.13:1),size,1,face,c);
   }
  }
 }
 function post(x,z,h){
  glints.push(x,h,z);
  rod(gold,V(x,.18,z),V(x,h,z),.046);
  instance(globe,granite,x,.312,z,1.09,1.52,1.09);
  instance(globe,gold,x,h-.109,z,1.19,.34,1.19);
  instance(globe,gold,x,h+.12,z,1.1,.28,1.1);
  instance(globe,bulb,x,h,z,1,1,1);
 }
 ring(.01,24,.184,f.road);ring(.01,16.84,.201,f.paving);
 ring(16.51,16.91,.225,granite);ring(3.54,9.09,.21,granite);
 for(const r of [4.18,6.6,8.81,10,14.82,15.4])ring(r,r+.088,.23,r===8.81?bulb:gold);
 for(let i=0;i<8;i++){
  const a=i*Math.PI/4;
  ring(10.36,13.62,.235,hedge,a+.107,.573);
  ring(10.24,10.36,.24,gold,a+.107,.573);
  for(let j=0;j<4;j++){
   const t=a+.17+j*.146;
   ring(19.88,20.02,.194,paint,t,.076);
   if(j===1||j===2)post(9.16*Math.cos(t),-23-9.16*Math.sin(t),.78);
   if(j%2)post(15.17*Math.cos(t),-23-15.17*Math.sin(t),3.46);
   if((j===1||j===3)&&Math.sin(t)>-.71)tree(12*Math.cos(t),-23-12*Math.sin(t),j===1?5.7:4.5,(i+j)%3===1);
  }
  for(let j=0;j<120;j++){
   const b=a+.13+(j%60)*.009,r=12+1.17*Math.sin(j*2.4);
   instance(green.spray,j%5?green.leaf:pink,r*Math.cos(b),.61+.16*Math.sin(j),-23-r*Math.sin(b),1.18,1.16,1,b+j*1.87);
  }
 }
 const rimLight=new T.MeshBasicMaterial({color:new T.Color(1.44,1.28,.94)});
 for(const [r,h,m] of [[8.85,.27,granite],[8.74,.35,rimLight],[3.67,.32,granite]]){
  geo(new T.TorusGeometry(r,m===granite?.113:.028,7,120).rotateX(Math.PI/2).translate(0,h,-23),m);
 }
 // The supported kerb, gutter and painted breaks put the broad roundabout in scale.
 ring(16.92,17.24,.192,granite);
 ring(17.37,17.45,.197,paint);
 for(let i=0;i<4;i++){
  const a=i*Math.PI*.5;
  // Plate joints on a solid riser, flush pedestrian crossings at the axes.
  ring(22.91,23.01,.191,paint,a+.313,.954);
  ring(23.68,24.06,.205,granite,a+.313,.954);
  for(const side of [-1,1]){
   const b=a+side*Math.PI*.236;
   for(let j=0;j<8;j++)ring(17.66,22.59,.203,paint,b+(j-3.5)*.031-.009,.018);
   ring(17.61,22.65,.202,paint,b+side*.158,.011);
  }
 }
 // Stone risers and flush bronze path lights around the basin.
 for(const [r,h,m] of [[8.96,.38,granite],[8.8,.43,gold],[16.72,.228,granite]]){
  geo(new T.CylinderGeometry(r,r,h-.13,144,1,true).translate(0,(h+.13)*.5,-23),m);
 }
 ring(8.78,9.02,.38,granite);
 for(let i=0;i<64;i++){
  const a=i*Math.PI/32;
  ring(16.06,16.48,.218,gold,a,.004);
  if(i%4!==0)continue;
  const x=Math.sin(a),z=Math.cos(a);
  trim(gold,16.38*x,.231,-23+16.38*z,.48,.019,.136,a);
  trim(bulb,16.38*x,.244,-23+16.38*z,.41,.012,.057,a);
 }
 for(let i=0;i<16;i++){
  const a=i*Math.PI/8;
  const dx=Math.sin(a),dz=Math.cos(a);
  // A slim chord approximates the inner lip without enclosing the pedestrian path.
  world.solids.push({x:dx*8.14,z:-23+dz*8.14,width:3.51,depth:1.54,angle:-a});
 }
 if(!f.core?.equinox){
 for(const r of [2.38,2.46,2.54]){
  geo(new T.TorusGeometry(r,.063,8,80).scale(.69,2.18,1).rotateY(.42).translate(0,7,-23),r===2.46?bulb:gold);
 }
 rod(gold,V(0,.7,-23),V(0,2.5,-23),.33);
 }
 for(const s of [-1,1]){
  for(const j of [0,2,3,4]){
   const x=s*(25+Math.sin(j)),z=-40+6.5*j;
   if(s>0&&j>0&&f.promenade?.libraryTrees)world.solids.push({x,z,width:.34,depth:.34,grated:f.promenade.libraryWalk});
   else tree(x,z,6+j%3,j%3!==0);
  }
  for(let j=0;j<6;j++)if(s>0?j!==1:j===0)tree(s*(12+j*6),52.3,6+j%3,j%2===0);
 }
 // Eastern promenade rejoins the cross street, with crossings on both approaches.
 f.floor(f.road,18,.179,18,7.6,62);
 for(const x of [14.5,21.5])f.floor(paint,x,.189,23.5,.102,47);
 for(let k=0;k<8;k++){
  f.floor(paint,18,.19,4+k*5,.093,2);
  for(const z of [2,45])f.floor(paint,15.2+.8*k,.196,z,.42,2.12);
  if(!f.promenade?.lamps||k===0||k===7)post(23,3+6*k,4);
  tree(12,4+k*5.61,5.5+k%3,k%3===0);
 }
 for(let j=0;j<6;j++)tree(-26,6+j*7,6+(j%2),j%2===0);
 for(const s of [-1,1]){
  for(let j=-5;j<=5;j++){
   const replaced=s>0&&(j>0?f.promenade?.lamps:j<0&&f.promenade?.libraryLights);
   if(!replaced)post(s*26.3,j*8,3.23);
   post(s*55,j*8,4.15);
  }
 }
 // Stencilled turn arrows, stop marks and slotted gutter stones.
 // Match the two elevations of the recessed avenue and the east access road.
 const grill=f.finish(0x433e3b,.74,.26);
 for(const [x,y,h] of [[0,.022,2.43],[18,.199,1.69]]){
  for(const s of [-1,1]){
   const u=x-h*s,tip=s===1?9:33.4;
   const mark=new T.Shape();
   const path=[[-.11,1.85],[-.11,-.41],[-.55,-.12],[0,-1.84],[.55,-.12],[.11,-.41],[.11,1.85]];
   for(const [i,[a,b]] of path.entries())mark[i?'lineTo':'moveTo'](a,-b*s);
   const g=new T.ShapeGeometry(mark).rotateX(-Math.PI/2).translate(u,y,tip);
   for(let i=0;i<g.attributes.position.count;i++)g.attributes.uv.setXY(i,g.attributes.position.getX(i),g.attributes.position.getZ(i));
   geo(g,paint);
   f.floor(paint,u,y,s===1?4.69:x===0?37.43:42.76,2*h-.46,.22);
   for(let i=0;i<5;i++){
    const a=x+s*(x===0?5.12:3.68),b=5.8+i*8.71;
     if(f.promenade?.walk&&x>0&&s>0&&i>0&&i<4)continue;
    f.floor(grill,a,y,b,.24,.64);
    for(let k=-3;k<=3;k++)f.floor(granite,a,y+.006,b+.083*k,.21,.029);
   }
   if(x>0)for(let j=0;j<36;j++){
    if(f.promenade?.walk&&s>0&&j>=6&&j<30)continue;
    trim(granite,x+s*3.89,.216,1.48+1.29*j,.204,.102,1.276);
   }
   for(let i=0;i<10;i++)trim(bulb,x+s*(x>0?3.84:5.39),x>0?.265:.164,3.86+i*4.4,.099,.017,.116);
  }
 }
 esplanade(f,green,world,tree,post,pink);
 // Pairs of recessed garden uplights, visible from above as warm pinpoints.
 for(const {x,z,width,grated} of world.solids){
  if(width!==.34||Math.abs(z)>54||Math.abs(x)>48)continue;
  for(const sign of [-1,1]){
    if(grated){glints.push(x+.536*sign,.233,z);continue;}
   const dx=x+.44*sign;
   instance(globe,gold,dx,.285,z,.93,.51,.93);
   instance(globe,bulb,dx,.344,z,.49,.22,.49);
   glints.push(dx,.45,z);
  }
 }
 for(let i=-45;i<25;i+=5)for(const z of [54,66]){
  if(Math.abs(i+28-(z-54)*.88)>=6.4)glints.push(i,1.8,z);
 }
 for(const x of [-5.665,5.665])world.solids.push({x,z:-54,width:.65,depth:.54});
 for(const x of [-5.48,-3.24,0,3.24,5.48])glints.push(x,4.94,-53.48);
 for(let i=0;i<16;i++){
  const a=i*Math.PI/8;
  glints.push(-17+5.97*Math.sin(a),2.98,19+5.97*Math.cos(a));
 }
 world.solids.push({x:-17,z:19,width:12,depth:12},{x:0,z:-23,width:11,depth:11});
 f.flush();
 world.lightPoints=glints;
 return glints;
}

export function waterfront(f,city,world){
 const {V,geo,trim,rod,bulb}=f;
 const metal=f.finish(0x957550,.48,.63),stone=f.finish(0xd5caba,.76,.12);
 const basin=f.std(0x214067,.36,.35,{fog:false,normalMap:f.road.normalMap,normalScale:new T.Vector2(.18,.07)});
 basin.defines={CANAL:1};
 f.floor(basin,-10,tide,60,70,12);
 // Low span. The deck runs from the south quay to the existing diagonal avenue.
 const bridge=(x,z)=>x+28-(z-54)*.88;
 for(const s of [-1,1]){
  const z=60+s*6;
  for(let i=-45;i<25;i++){
   if(Math.abs(bridge(i+.5,z))<6.4)continue;
   trim(stone,i+.5,.245,z,1,.17,.44);
   trim(metal,i+.5,1.16,z,1,.065,.075);
   trim(metal,i+.5,.68,z,.05,1,.05);
   trim(stone,i+.5,-.033,z,.998,.37,.47);
   if(i%2===0)trim(metal,i,-.71,z-s*.154,.043,1.47,.07);
   if(i%5===0){
    trim(metal,i,-.386,z-s*.26,.49,.24,.088);
    trim(bulb,i,-.364,z-s*.31,.29,.107,.058);
    trim(metal,i,.99,z,.14,1.75,.14);trim(bulb,i,1.8,z,.22,.38,.22);
   }
  }
 }
 for(let i=-45;i<25;i+=.5){
  const z=Math.max(54,Math.min(66,54+(i+28)/.88));
  if(bridge(i,z)<-5.5||bridge(i,z)>5.5){
   world.solids.push({x:i,z:60,width:.5,depth:12});
  }else{
   const a=54+(i+28-5.5)/.88,b=54+(i+28+5.5)/.88;
   if(a>54)world.solids.push({x:i,z:(54+a)/2,width:.5,depth:a-54});
   if(b<66)world.solids.push({x:i,z:(66+b)/2,width:.5,depth:66-b});
  }
 }
 for(const x of [-45,25]){
  trim(stone,x,.27,60,.48,.21,12);
  trim(metal,x,1.14,60,.074,.079,12);
  for(let z=54;z<=66;z++)trim(metal,x,.72,z,.061,.91,.06);
 }
 // A visible retaining wall below the pedestrian coping. The original
 // road deck heights and the navigable limits of the water do not move.
 for(const x of [-45,25]){
  trim(stone,x,-.713,60,.24,1.87,12.12);
  for(let i=0;i<6;i++)trim(metal,x,-.76,55+2*i,.29,1.5,.074);
 }
 for(const s of [-1,1]){
  const z=60+6*s;
  trim(stone,-10,-.68,z,70,1.84,.29);
  trim(metal,-10,-1.43,z,70,.29,.43);
  for(let i=-45;i<25;i+=2){
   trim(stone,i+.997,-.93,z-s*.16,1.974,.886,.069);
   trim(metal,i+.997,-.453,z-s*.15,1.993,.042,.096);
  }
 }
 const cladding=f.finish(0xc39262,.59,.58);
 if(cladding)cladding.side=T.DoubleSide;
 const yaw=Math.atan(.88);
 const deck=(x,z,w,len,y,m)=>{
  const g=new T.PlaneGeometry(w,len).rotateX(-Math.PI/2).rotateY(yaw).translate(x,y,z);
  const {position:p,uv}=g.attributes;
  for(let i=0;i<p.count;i++)uv.setXY(i,p.getX(i),p.getZ(i));
  geo(g,m);
 };
 deck(-22.72,60,9,26,.216,f.road);
 trim(stone,-22.72,-.14,60,8.52,.67,23.82,yaw);
 const paint=f.std(0xd4c8b5,.93);
 for(let i=-2;i<=2;i++)deck(-22.72+i*3.13,60+i*3.55,.081,1.82,.229,paint);
 for(const side of [-1,1]){
  const path=[];
  for(let i=0;i<=32;i++){
   const t=i/32,z=50+t*20,x=-28+(z-54)*.88+side*5.5;
   path.push(V(x,.32+3.23*Math.sin(t*Math.PI),z));
   if(i%2===0)rod(metal,V(x,.2,z),path.at(-1),.052);
  }
  for(const m of [stone,bulb]){
   const a=new T.CatmullRomCurve3(path);
   geo(new T.TubeGeometry(a,48,m===stone?.24:.077,8),m);
   path.forEach(p=>p.y+=.23);
  }
  // A tapered steel plate under the light strip connects the abutments.
  const faces=[],indices=[];
  for(let i=0;i<path.length;i++){
   const p=path[i],t=i/(path.length-1);
   const y=p.y-.24;
   const drop=Math.min(y-.21,.43+.38*Math.cos(Math.PI*t)**4);
   faces.push(p.x,y+.07,p.z,p.x,y-drop,p.z);
   const n=2*i;
   if(i)indices.push(n-2,n-1,n,n-1,n+1,n);
  }
  const sideWall=new T.BufferGeometry();
  sideWall.setAttribute('position',new T.Float32BufferAttribute(faces,3));
  sideWall.setIndex(indices);sideWall.computeVertexNormals();
  sideWall.setAttribute('uv',new T.Float32BufferAttribute(path.flatMap((_,i)=>[i*.7,1,i*.7,0]),2));
  geo(sideWall,cladding);
  // Low deck fascia and closely spaced bronze balusters beneath the arch.
  for(const [y,m,r] of [[.21,stone,.17],[.355,metal,.076],[.405,bulb,.031]]){
   const x=-22.72+side*5.5;
   rod(m,V(x-5.28,y,54),V(x+5.28,y,66),r);
  }
  rod(stone,V(-28+side*5.5,-.29,54),V(-17.44+side*5.5,-.29,66),.28);
  rod(bulb,V(-28+side*5.91,-.41,54),V(-17.44+side*5.91,-.41,66),.041);
  for(let j=0;j<=36;j++){
   const z=54+j/3,x=-28+(z-54)*.88+side*5.5;
   rod(metal,V(x,.27,z),V(x,1.16,z),.018);
  }
  const x=-22.72+side*5.5;
  rod(metal,V(x-8.8,1.16,50),V(x+8.8,1.16,70),.06);
  deck(-22.72+side*2.66,60-side*2.34,1.14,22,.224,f.paving);
  deck(-22.72+side*2.12,60-side*1.86,.078,23,.227,bulb);
 }
 f.floor(f.road,-7.6,.21,70.6,18,5.8);
 f.floor(f.road,0,.209,89,8,37);
 f.flush(true);
}

export function farShore(f,city){
 const radius=city.limit+205;
 const shell=f.std(0x435777,.84,.04,{fog:false});
 const lamp=new T.MeshBasicMaterial({color:0xffcc86,fog:false});
 // The skyline is captured by the shared sky/water shader. Keep only the physical bridge landing.
 const x=-(city.limit*.63),z=-Math.sqrt(city.limit**2-x*x),end=-Math.sqrt(radius**2-x*x);
 f.geo(new T.CylinderGeometry(24,27,2,36).translate(x,0,end),shell);
 f.trim(shell,x,5,(z+end)/2,10,1.4,z-end+3);
 for(let j=0;j<=48;j++){
  const t=j/48,d=z+(end-z)*t;
  if(j%6===0)f.trim(shell,x,2,d,6,6,1.3);
  f.trim(lamp,x+5,6,d,.61,.6,1.25);
  if(j===12||j===36){
   f.trim(shell,x,17,d,2,35,2);
   for(let k=-10;k<=10;k+=2)if(k)f.rod(lamp,f.V(x,33,d),f.V(x,6,d+k*5),.11);
  }
 }
 f.flush();
}
