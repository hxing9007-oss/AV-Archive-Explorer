import {hash} from './chrono-model.mjs';
import {blocked,distance,facing,safePoint} from './chrono-walk.mjs';

const ink=[.16,.23,.27],steel=[.43,.54,.57],cream=[.79,.74,.59];
const jade=[.23,.49,.47],hedge=[.15,.28,.24],asphalt=[.16,.20,.225],stone=[.28,.34,.35];
const profiles=[
 {name:'叠影前庭',maker:/\bS1\b/i,type:'terraces',accent:[.53,.74,.69]},
 {name:'折光步廊',maker:/idea\s*pocket/i,type:'arcade',accent:[.52,.68,.85]},
 {name:'风帆广场',maker:/moodyz/i,type:'sails',accent:[.87,.68,.44]}
];

// Each streetscape uses the shared instanced shapes. Local props can be culled independently.
export function streetscape({parts,walk,sites,doors,quality,part}){
 const views=[],roads=[],elevations=[];
 const add=(kind,x,y,z,width,height,depth,color,material=0,angle=0,lod=0)=>{
  parts.push({...part(kind,x,y,z,width,height,depth,color,material,angle),lod});
 };
 const line=(a,b,y,width,height,color,material=0,lod=0)=>{
  add('box',(a.x+b.x)/2,y,(a.z+b.z)/2,distance(a,b),height,width,color,
   material,Math.atan2(b.z-a.z,b.x-a.x),lod);
 };
 const transform=(at,yaw,side,along)=>({
  x:at.x+Math.cos(yaw)*side+Math.sin(yaw)*along,
  z:at.z-Math.sin(yaw)*side+Math.cos(yaw)*along
 });
 const boxAt=(origin,yaw,side,along,y,w,h,d,color,material=0,lod=100)=>{
  const {x,z}=transform(origin,yaw,side,along);
  add('box',x,y,z,w,h,d,color,material,-yaw,lod);
 };
 const reserve=(x,z,width,depth,angle=0)=>{
  walk.solids.push({x,z,width,depth,angle});
 };
 function lamp(at,yaw,accent){
  add('hex',at.x,0,at.z,.60,.27,.60,ink,0,0,100);
  boxAt(at,yaw,0,0,0,.18,4.8,.23,steel);
  boxAt(at,yaw,.51,0,4.79,1.25,.13,.38,steel);
  boxAt(at,yaw,.63,0,4.73,.80,.058,.23,accent,-.62);
  reserve(at.x,at.z,.60,.60);
 }
 function planter(at,yaw,length=5){
  boxAt(at,yaw,0,0,0,length,.45,1.72,ink);
  boxAt(at,yaw,0,0,.44,length*1.02,.09,1.78,stone);
  boxAt(at,yaw,0,0,.54,length*.85,.22,1.29,hedge,-5);
  if(quality!=='low')for(let i=0;i<3;i++){
   const point=transform(at,yaw,(i-1)*length*.27,0);
   add('hex',point.x,.72,point.z,.17,1.8,.17,[.31,.27,.21],0,0,64);
   add('canopy',point.x,2.05,point.z,1.65+(i%2)*.23,2.25+(i%2)*.23,1.62,
    i%2?hedge:[.20,.36,.29],-5,i*.84,75);
  }
  reserve(at.x,at.z,length*1.02,1.78,-yaw);
 }
 function landmark(at,forward,profile){
  const {type,accent}=profile;
  add('hex',at.x,.02,at.z,7,.26,7,ink,0,0,155);
  add('inlay',at.x,.304,at.z,5.8,.035,5.8,accent,-.32,0,155);
  if(type==='sails'){
   for(let i=-1;i<2;i++){
    const point=transform(at,forward,i*1.32,0);
    add('taper',point.x,.32,point.z,1.75,7.8-Math.abs(i)*1.7,2.6,steel,-6,i*.63,155);
   }
  }else if(type==='arcade'){
   for(const side of [-1,1])boxAt(at,forward,side*1.7,0,.29,.34,6.5,.58,steel,-6,155);
   boxAt(at,forward,0,0,6.72,4,.22,1.2,accent,-.32,155);
   boxAt(at,forward,0,0,4.97,2.8,.95,.25,ink,0,155);
  }else{
   for(let i=0;i<3;i++)add('arch',at.x,.34+i*1.26,at.z,4.8-i*.62,.44,4.8-i*.62,
    i===1?accent:steel,i===1?-.40:-6,i*.38,155);
   add('hex',at.x,.29,at.z,1.38,4.1,1.38,steel,-6,0,155);
  }
  reserve(at.x,at.z,6.25,6.25);
 }
 const roomClear=(at,radius)=>!blocked(at.x,at.z,walk,radius)&&
  !doors.some(door=>distance(door,at)<radius+7||door.arrival&&distance(door.arrival,at)<radius+5);
 function view(id,name,at,look,site=null){
  const safe=safePoint(at,walk);
  if(safe)views.push({...safe,id,name,heading:facing(safe,look),site:site?.id});
 }
 // Central pedestrian axis. The core remains the focus at its original coordinates.
 const axis={x:0,z:0};
 for(const side of [-1,1]){
  const verge={x:side*9,z:55};
  for(const z of [76]){
   const p={...verge,z};
   if(roomClear(p,4.0)){
    lamp({x:side*12,z},side===1?Math.PI:0,cream);
   }
  }
  boxAt(axis,0,side*6.82,67,.144,.07,.023,14,cream,-.32,120);
 }
 view('core-promenade','纪元之心 · 中轴步道',{x:0,z:66},axis);

 // The existing outer ring becomes a tree-lined boulevard with a paved pedestrian verge.
 const count=36,radius=305;
 const at=(i,r)=>({x:Math.cos(i*Math.PI*2/count)*r,z:Math.sin(i*Math.PI*2/count)*r});
 for(let i=0;i<count;i++){
  const a=at(i,radius),b=at(i+1,radius),outerA=at(i,radius+9),outerB=at(i+1,radius+9);
  line(a,b,.015,8.3,.035,asphalt,-3);roads.push([a,b]);
  line(outerA,outerB,.090,4.9,.16,stone,-4);
  line(at(i,radius+5),at(i+1,radius+5),.054,.14,.035,cream,0,130);
  line(at(i,radius-4),at(i+1,radius-4),.045,.16,.035,cream,0,130);
  if(quality!=='low'||i%2===0){
   for(let j=1;j<8;j+=2){
    const mix=t=>({x:a.x+(b.x-a.x)*t,z:a.z+(b.z-a.z)*t});
    line(mix(j/8),mix((j+.52)/8),.052,.15,.016,cream,0,110);
   }
  }
  const point=at(i+.50,radius+12);
  if(roomClear(point,3.4)&&(quality!=='low'||i%2===0)){
   lamp(point,-i*Math.PI*2/count+.3,jade);
   if(i%3===0)planter(at(i+.7,radius+12),-i*Math.PI*2/count,4.1);
  }
 }
 // Two shallow accessible overlooks break up the perimeter with clear skyline views.
 for(const [index,direction] of [0,Math.PI].entries()){
  const origin={x:Math.sin(direction)*328,z:Math.cos(direction)*328};
  const yaw=direction;
  const {x,z}=transform(origin,yaw,0,-5);
  add('ramp',x,0,z,7,.81,7,stone,-4,Math.PI-yaw,154);
  boxAt(origin,yaw,0,1.8,0,14,.81,7.9,stone,-4,154);
  for(const side of [-1,1])boxAt(origin,yaw,side*6.83,2,.81,.18,1.01,7.7,steel,-6,154);
  boxAt(origin,yaw,0,5.57,.81,14,.94,.18,steel,-6,154);
  elevations.push({origin,yaw});
  const eye=transform(origin,yaw,0,1.7);
  view(index?'west-lookout':'east-lookout',index?'外环北侧 · 天际线观景台':'外环南侧 · 天际线观景台',eye,axis);
 }
 for(const [i,site] of sites.entries()){
  const profile=profiles.find(p=>p.maker.test(site.name));
  const door=doors.find(d=>d.building.site===site&&d.building.id.endsWith('/0'));
  if(!door)continue;
  const {arrival=door}=door,yaw=door.angle;
  const forecourtLength=Math.max(10,distance(door,arrival)+3.4);
  const forecourt={x:door.x+door.nx*forecourtLength*.38,z:door.z+door.nz*forecourtLength*.38};
  boxAt(forecourt,yaw,0,0,.06,5.7,.071,forecourtLength,stone,-4,175);
  for(const side of [-1,1]){
   boxAt(forecourt,yaw,side*2.73,0,.125,.11,.019,forecourtLength,jade,-.39,105);
   for(let n=-1;n<=1;n++){
    const along=n*forecourtLength*.31;
    const post=transform(forecourt,yaw,side*2.42,along);
    if(blocked(post.x,post.z,walk,.32))continue;
    boxAt(forecourt,yaw,side*2.42,along,.12,.15,.63,.18,steel,-6,85);
    boxAt(forecourt,yaw,side*2.42,along,.69,.12,.076,.15,cream,-.58,85);
    reserve(post.x,post.z,.18,.19);
   }
  }
  for(const side of [-1,1]){
   const p=transform(door,yaw,side*4.4,4.7);
   if(!blocked(p.x,p.z,walk,1.6)&&!doors.some(other=>other!==door&&distance(other,p)<4)){
    planter(p,yaw+Math.PI/2,3.4);
   }
  }
  // Sweep along the sidewalk to find a plaza without stealing the approach to the door.
  const corners=[14,-14,20,-20,27,-27].map(side=>transform(arrival,yaw,side,7));
  if(profile)for(const radius of [.88,1.09,1.28]){
   for(let step=0;step<12;step++){
    const angle=yaw+step*Math.PI/6;
    const x=site.x+Math.sin(angle)*site.radius*radius,z=site.z+Math.cos(angle)*site.radius*radius;
    corners.push({x,z});
   }
  }
  const anchor=corners.find(point=>roomClear(point,profile?9:5));
  if(!anchor)continue;
  const accent=profile?.accent||cream;
  if(!profile){
   if(quality!=='low'&&i%2)planter(anchor,yaw,3.3);
   continue;
  }
  const approach=transform(anchor,yaw,0,12);
  add(profile.type==='sails'?'hex':'round',anchor.x,-.018,anchor.z,23,.074,22,stone,-4);
  add('inlay',anchor.x,.062,anchor.z,20,.012,20,accent,-.27,0,148);
  landmark(anchor,yaw,profile);
  for(const side of [-1,1]){
   const p=transform(anchor,yaw,side*8,1.8);
   if(roomClear(p,3.7)){planter(p,yaw,3.8);lamp(transform(anchor,yaw,side*8,5),yaw,accent);}
  }
  if(profile.type==='arcade'){
   for(let n=0;n<3;n++){
    const along=4+n*2.8;
    for(const side of [-1,1]){
     const post=transform(anchor,yaw,side*3.6,along);
     if(roomClear(post,1)) {
      boxAt(anchor,yaw,side*3.6,along,.08,.21,4.5,.25,steel,-6,115);
      reserve(post.x,post.z,.33,.33);
     }
    }
    boxAt(anchor,yaw,0,along,4.56,7.5,.20,.36,steel,-6,115);
    boxAt(anchor,yaw,0,along,4.51,6.6,.042,.19,accent,-.52,115);
   }
  }else if(profile.type==='terraces'){
   for(const side of [-1,1])for(let n=0;n<3;n++){
    const p=transform(anchor,yaw,side*(6+n*1.3),-3);
    if(roomClear(p,1.1)){
     boxAt(anchor,yaw,side*(6+n*1.3),-3,.04,1.15,.44+n*.28,3.65,ink,0,120);
     reserve(p.x,p.z,1.15,3.65,-yaw);
    }
   }
  }else{
   boxAt(anchor,yaw,0,-6,.17,5.8,2.75,.22,ink,-6,120);
   boxAt(anchor,yaw,0,-5.85,.42,5.3,2.20,.05,accent,-.32,120);
   const p=transform(anchor,yaw,0,-6);reserve(p.x,p.z,5.8,.22,-yaw);
  }
  if(i!==0&&hash(site.id)%2){
   const point=transform(anchor,yaw,-5,10);
   if(roomClear(point,1.2))lamp(point,yaw,accent);
  }
  view(profile.type,site.name+' · '+profile.name,approach,anchor,site);
 }
 walk.floorHeight=(x,z)=>{
  for(const {origin,yaw} of elevations){
   const dx=x-origin.x,dz=z-origin.z,side=dx*Math.cos(yaw)-dz*Math.sin(yaw),
    along=dx*Math.sin(yaw)+dz*Math.cos(yaw);
   if(Math.abs(side)<=3.5&&along>=-8.5&&along< -1.5)return .81*(along+8.5)/7;
   if(Math.abs(side)<=7&&along>=-2.15&&along<=5.75)return .81;
  }
  return 0;
 };
 return {views,roads};
}
