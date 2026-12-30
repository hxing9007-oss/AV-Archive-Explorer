import {prints} from './prints.js';
import {lampStations} from './dusk.js';
import {planting,leaders} from './planting.js';
import * as T from './three.module.min.js';

export function avenue(f,world,city){
 const {trim,rod,V,std,geo,instance,floor,road,paving,stone,rand,shell,rim}=f;
 const metal=f.finish(0x526275,.82,.47), light=std(0xf6f0de,.69), brass=f.finish(0xf4cb89,.71,.58,.075);
 const kerb=std(0xe2ded9,.78,.03,{map:stone.map,normalMap:stone.normalMap,normalScale:new T.Vector2(.17,.17)}), wood=f.finish(0xb08661,.84,.28,.16),bark=f.trunk||std(0x594434,.93,0,{defines:{BARK:1},normalMap:stone.normalMap,normalScale:new T.Vector2(.56,.21)});
 
 bark.defines={...bark.defines,BARK:1};
 const trunk=leaders(f,bark);
 const mulch=std(0x4e3928,.99,0,{map:stone.map,normalMap:stone.normalMap});
 const paint=std(0xbab9ae,.99,0,{roughnessMap:road.roughnessMap,normalMap:road.normalMap,normalScale:new T.Vector2(.46,.46)});
 paint.defines={...paint.defines,ROAD_PAINT:1};
 const obstacle=(x,z,width,depth)=>world.solids.push({x,z,width,depth});
 const print=prints(f);
 const {stem,leaf,spray,shadow,crowns}=planting(f);
 
 // Individual leaders, branch forks and sunlit leaf tips share one instanced canopy.
 const tapered=new T.CylinderGeometry(.62,1,1,7,1,true);
 function limb(a,b,r){
  const dir=b.clone().sub(a),center=a.clone().lerp(b,.5);
  instance(tapered,bark,...center.toArray(),r,dir.length(),r,
   new T.Quaternion().setFromUnitVectors(V(0,1,0),dir.normalize()));
 }
 // Wide vase, golden fan and narrow upright crowns. Sprays start at twig tips.
 const shoot=new T.PlaneGeometry(1,1).translate(0,.5,0);
 function tree(x,z,h,type=0){
  const far=Math.abs(z)>50||Math.abs(x)>20;
  const phase=rand()*6.28,spread=[2.37,1.94,1.31][type]*(.91+rand()*.2);
  const dir=a=>V(Math.cos(a),0,Math.sin(a));
  const base=V(x,.58,z),fork=V(x,2.1+rand()*.42,z).addScaledVector(dir(phase),.15);
  const leader=fork.clone().addScaledVector(dir(phase+.7),.52);leader.y=h-.65;
  trunk(base,fork,.185);limb(fork,leader,.104);
  const count=far?8:14;
  for(let i=0;i<count;i++){
   const t=(i+.25)/count,a=phase+i*2.4+rand()*.49;
   const r=spread*(.7+rand()*.47)*Math.pow(1-t,[.37,.65,.31][type]);
   const start=fork.clone().lerp(leader,t*.84);
   const end=start.clone().addScaledVector(dir(a),r);
   end.y=h*(.48+t*.4)+rand()*.47+(type===0?.46:0);
   const elbow=start.clone().lerp(end,.52).addScaledVector(dir(a+1.6),.18);
   elbow.y+=type===0?.19:-.14;
   limb(start,elbow,.068-t*.039);limb(elbow,end,.038-t*.021);
   for(let j=0;j<(far?3:5);j++){
    const theta=a+(j-2)*.91+rand()*.36;
    const root=elbow.clone().lerp(end,.22+j*.19);
    const tip=root.clone().addScaledVector(dir(theta),.28+rand()*.52);
    tip.y+=rand()*.65+.09;
    limb(root,tip,.014);
    const tint=new T.Color().setHSL([.2,.115,.32][type]+rand()*.065-.033,.21+rand()*.19,.49+.19*t);
    for(let k=0;k<(far?6:9);k++){
     const az=theta+k*2.4;
     const size=(far?1.22:.64)+rand()*.54;
     const q=new T.Quaternion().setFromEuler(new T.Euler(.39+rand()*1.55,az,rand()-.5,'YXZ'));
     const pivot=root.clone().lerp(tip,.45+rand()*.6);
     if(type===1||k%3!==2)
      instance(shoot,crowns[type],...pivot.toArray(),size*1.22,size,1,q,type===1?tint:new T.Color(.9+t*.3,.96+t*.32,.9));
    }
   }
  }
 }
 // Keep the road under the raised promenade, but stop before the water.
 if(city)floor(road,0,0,-2,11,98);
 else floor(road,0,0,3,11,108);
 floor(paving,0,.14,-47.8,11,6.4);
 floor(paving,0,.14,51.65,11,10.7);
 trim(kerb,0,.07,-44.6,10.72,.14,.14);
 trim(kerb,0,.07,46.3,10.72,.14,.14);
 const inlay=std(0xb59769,.58,.33);
 for(const s of [-1,1]){
  for(let z=-46;z<=46;z+=4)shadow(s*12,z,8,11);
  floor(paving,s*29,.14,3,47,108);
  for(let z=-44;z<46;z+=1.25)trim(kerb,s*5.47,.081,z,.28,.162,1.242);
  for(let z=-36;z<=45;z+=12){
   trim(metal,s*5.22,.012,z,.29,.024,.8);
   for(let j=0;j<10;j++)trim(kerb,s*5.22,.027,z-.36+j*.08,.25,.012,.026);
  }
  for(const z of lampStations.filter(v=>v>0)){
   const x=s*6.24;
   shadow(x,z,1.15,1.15);obstacle(x,z,.26,.26);
   rod(metal,V(x,.14,z),V(x,6.4,z),.079);
   rod(metal,V(x,.14,z),V(x,1,z),.145);
   rod(metal,V(x,6.35,z),V(x-s*1.56,6.66,z),.081);
   trim(metal,x-s*2.06,6.66,z,1.23,.12,.34);
   trim(f.bulb,x-s*2.06,6.55,z,1.13,.094,.31);
   trim(metal,x+s*.56,4.48,z,1.29,.05,.05);
   trim(s===1?brass:metal,x+s*.64,3.53,z,.95,1.85,.035);
   for(let j=0;j<5;j++)trim(light,x+s*.64,3.2+j*.16,z,.47-j*.064,.032,.043);
  }
  for(const z of [2,24,43]){
   const x=s*7.43;
   obstacle(x+.28*s,z,2.84,6.1);
   shell(kerb,x,z,rim(2.23,6,.64),.14,.46,0,true);
   shell(metal,x,z,rim(2.13,5.9,.6),.6,.03,0,true);
   shell(mulch,x,z,rim(1.98,5.75,.56),.63,.018,0,true);
   // Shielded uplighters shine back at the trunk, below eye level.
   for(const k of [-1,1]){
    const spot=V(x-.65*s,1.075,z+k*1.54);
    rod(metal,V(spot.x,.64,spot.z),spot,.036);
    const head=V(x-.55*s,1.186,z+k*1.41);
    rod(brass,spot,head,.105);
    rod(f.bulb,head,head.clone().add(V(.012*s,.013,-.016*k)),.089);
   }
   // Bronze-framed wayfinding cases set into the existing planter footprint.
   const hasCase=(s<0&&z===24)||(s>0&&z===2)||z===-39;
   if(hasCase){
    const px=x+s*.36,pz=z+2.52;
    trim(metal,px,1.58,pz,.91,2.05,.16);
    trim(brass,px,1.69,pz+.082,.85,1.69,.02);
    print(s>0?1:0,px,1.69,pz+.095,.81);
    trim(f.bulb,px,2.56,pz+.09,.78,.017,.03);
   }
   for(let j=0;j<190;j++){
    const u=rand()*1.8-.9,v=rand()*5.48-2.74;
    if(hasCase&&v>2.25&&Math.abs(u-s*.36)<.6)continue;
    const height=.32+.145*Math.sin(v*3)+rand()*.32;
    const shade=new T.Color().setHSL(.26+rand()*.08,.32,.29+rand()*.23);
    instance(shoot,leaf,x+u,.56,z+v,.58,height,1,
     new T.Quaternion().setFromEuler(new T.Euler(rand()*1.3-.65,rand()*6,rand()-.5,'YXZ')),shade);
   }
   shadow(x,z,4.85,10);shadow(x,z,3.5,9);shadow(x+s*1.28,z,1.65,4.6);
   const species=(s<0?[2,0,2,1,0]:[0,1,2,0,2])[[-39,-20,2,24,43].indexOf(z)];
   tree(x,z,[6.1,7.15,7.78][species]+rand()*.89,species);
   for(const edge of [-1,1]){
    trim(brass,x+edge*1.115,.51,z,.023,.055,4.68);
    trim(f.bulb,x+edge*1.116,.46,z,.019,.014,4.51);
    trim(brass,x,.5,z+edge*3,.93,.045,.022);
   }
   for(let n=0;n<6;n++)trim(wood,x+s*(1.15+n*.09),.62,z,.082,.09,3.15);
   for(const dz of [-1.18,1.18])trim(metal,x+s*1.32,.36,z+dz,.54,.43,.14);
  }
  floor(paint,s*4.85,.012,1,.09,90);
  for(const z of [-43,-2,40]){
   for(let j=0;j<5;j++)floor(inlay,s*7.7,.153,z-.3+j*.15,4.1,.056);
  }
  for(let j=-44;j<45;j+=.6){
   floor(inlay,s*9.7,.148,j,.13,.556);
   floor(inlay,s*9.88,.148,j,.032,.556);
  }
  for(const z of [-43,-2,40])for(let i=0;i<9;i++)floor(paint,s*(.32+i*.53),.016,z,.33,2.84);
  // Set the stop bars back from the crossing; keep the centre line clear.
  floor(paint,s*2.53,.015,-2+s*2.68,4.42,.23);
  for(const z of [38])for(let i=0;i<4;i++){
   const x=s*(6.3+i*1.28);
   rod(metal,V(x,.14,z),V(x,.98,z),.082);rod(brass,V(x,.85,z),V(x,.91,z),.086);
   obstacle(x,z,.18,.18);
  }
 }
 for(let z=-38;z<45;z+=6)if(Math.abs(z)>4&&Math.abs(z-40)>3)floor(paint,0,.01,z,.105,2.65);
 // A parked commuter bike against the cafe planter, outside the walk lane.
 {
  const tyre=std(0x1c2027,.93),frame=f.finish(0x88a5ad,.65,.43);
  const x=7.43,z=27.08;
  const point=(u,y,d=0)=>V(x+u,.14+y,z+d-.105*y);
  const bar=(a,b,r=.022,m=frame)=>rod(m,point(...a),point(...b),r);
  for(const u of [-.55,.55]){
   for(const [r,t,m] of [[.322,.022,tyre],[.294,.009,metal]]){
    geo(new T.TorusGeometry(r,t,6,40).rotateX(-.105).translate(...point(u,.344).toArray()),m);
   }
   for(let j=0;j<8;j++){
    const a=j*Math.PI/8,dx=.293*Math.cos(a),dy=.293*Math.sin(a);
    bar([u-dx,.344-dy],[u+dx,.344+dy],.003,metal);
   }
  }
  const rear=[-.55,.344],seat=[-.25,.76],crank=[-.08,.31],head=[.38,.77];
  for(const [a,b] of [[rear,seat],[rear,crank],[crank,seat],[seat,head],[crank,[.42,.68]],[head,[.55,.344]]])bar(a,b);
  bar(seat,[-.3,.91],.018,metal);bar(head,[.32,1.015],.019,metal);
  bar([.32,1.015,-.24],[.32,1.015,.24],.017);
  for(const d of [-.24,.24])bar([.32,1.015,d],[.17,1.04,d],.022,wood);
  geo(new T.SphereGeometry(1,12,7).scale(.133,.041,.075).translate(...point(-.29,.93).toArray()),wood);
  geo(new T.TorusGeometry(.1,.013,6,24).translate(...point(-.08,.31,.053).toArray()),metal);
  bar([-.55,.39,.05],[-.08,.41,.05],.009,tyre);bar([-.55,.3,.05],[-.08,.21,.05],.009,tyre);
  shadow(x,z,2.2,.59);
 }
 floor(paving,0,.14,-69,120,36);
 floor(paving,0,.14,72,120,30);
 floor(stone,0,-.14,0,city?120:450,city?180:440);
 for(const z of [-23,51]){
  if(z>0){
   if(city)continue;
   for(let k=0;k<19;k++){
    const a=k*2.4, dist=2.25*Math.sqrt(k/19);
    const x=Math.sin(a)*dist, u=z+Math.cos(a)*dist;
    rod(k%2?brass:metal,V(x,.57,u),V(x,7-dist*1.85,u),.14);
   }
  }else if(!f.core?.equinox)for(let i=0;i<2;i++){
   const ring=new T.TorusGeometry(3.34-i*.6,.21-i*.067,12,112);
   ring.scale(.87,1.14,1).rotateY(i?-.74:.42).rotateZ(i?.56:-.43).translate(0,4.1,z);
   geo(ring,i?metal:brass);
  }
  for(let i=0;i<3;i++)geo(new T.CylinderGeometry(4-i*.32,4-i*.32,.16,64).translate(0,.22+i*.16,z),i===2?metal:kerb);
  shadow(0,z,12,12,.154);obstacle(0,z,7.9,7.9);
  for(const radius of [4.4,4.51,5.11])geo(new T.RingGeometry(radius,radius+.045,100).rotateX(-Math.PI/2).translate(0,.16,z),inlay);
 }
 // Distant planted perimeter; no additional city blocks.
 for(const s of [-1,1])for(let k=-3;k<=3;k++){
  
  
  tree(s*(29+k*3),-55-rand()*5,7+rand()*6);
 }
 // Landscaped embankments close the sightlines beyond the pedestrian zone.
 if(!city)for(let i=0;i<3;i++){
  const g=new T.PlaneGeometry(1,1,240,24);
  const p=g.attributes.position,colors=[];
  for(let a=0;a<p.count;a++){
   const t=(p.getX(a)+.5)*Math.PI*2,u=p.getY(a)+.5;
   const radius=78+i*49+u*48;
   const ridge=13+9*i+6*Math.sin(7*t+i)+3*Math.sin(12*t+2*i)+Math.sin(32*t);
   const y=-2+u*ridge+rand()*1.45;
   p.setXYZ(a,radius*Math.sin(t),y,radius*Math.cos(t));
   const color=new T.Color(0x365647).lerp(new T.Color(0x638199),i*.37).multiplyScalar(.56+rand()*.65);
   colors.push(color.r,color.g,color.b);
  }
  g.setAttribute('color',new T.Float32BufferAttribute(colors,3));g.computeVertexNormals();
  geo(g,std(0xffffff,1,0,{vertexColors:true,side:T.DoubleSide}));
 }
 for(const s of [-1,1]){
  const x=s*19;
  shell(kerb,x,-52,rim(19,3.5,1.6),.14,.71,0,true);
  
  for(let n=0;n<800;n++)instance(spray,leaf,x+rand()*17-8.5,1.1+rand()*.63,-52+rand()*2.8-1.4,1.2,1.2,1,rand()*6);
 }
 f.flush();
 return {stem,leaf,spray,bark,trunk};
}