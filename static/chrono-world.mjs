import {activity,clamp,hash,makerBuildings,palettes,siteLayout} from './chrono-model.mjs';
import {blocked,indexCollision,safePoint} from './chrono-walk.mjs';
import {streetscape} from './chrono-streets.mjs?v=8.59.29';
import {civicCourt} from './chrono-civic.mjs?v=8.59.29';

const chrome=[.43,.55,.58],shadow=[.105,.15,.19],warm=[.84,.71,.48],mint=[.41,.74,.77];
const part=(kind,x,y,z,width,height,depth,color,light=0,angle=0,temporal=null)=>(
 {kind,x,y,z,width,height,depth,color,light,angle,temporal}
);
const shade=(c,n)=>c.map(v=>Math.min(v*n,1));

const portfolio=['needle','terrace','exchange','ensemble','beacon','gallery','exchange','needle'];

function architecture(building,state,theme){
 const {x,z,width,height,type,id,district}=building;
 const primary=id.endsWith('/0');
 const index=Number(id.slice(id.lastIndexOf('/')+1));
 const maker=district.name.toLowerCase().replace(/\s+/g,'');
 const design=primary&&maker.startsWith('s1')?'needle':
  primary&&maker.includes('ideapocket')?'exchange':
  primary&&maker.includes('moodyz')?'ensemble':
  index>5&&index%2===0?'gallery':portfolio[type];
 const color=theme.map((value,channel)=>value*.48+[.16,.25,.30][channel]);
 const shell=part('building-'+design,x,0,z,width,height,width,color,0,0,state);
 shell.near='building-'+design+'-near';
 const footing=part('box',x,-.047,z,width*1.48,.087,width*1.34,[.25,.30,.32],-4,0,state);
 const shade=part('contact',x+width*.20,.095,z-width*.14,width*2.62,.01,width*2.06,[.025,.04,.055],-7,.32,state);
 return [shell,footing,shade];
}

function bridge(a,b,width,y,color){
 const dx=b.x-a.x,dz=b.z-a.z;
 return part('box',(a.x+b.x)/2,y,(a.z+b.z)/2,Math.hypot(dx,dz),.8,width,color,0,Math.atan2(dz,dx));
}

export function makeWorld(districts,quality){
 const sites=siteLayout(districts),buildings=[],states=new Map(),traffic=[],rotor=[];
 const parts=[part('plane',0,-.2,0,4000,.01,4000,[.14,.195,.225],-2),
  part('round',0,-.35,0,182,.36,182,[.155,.22,.23]),
  part('ring',0,-.044,0,216,.07,216,shadow,-4),
  part('inlay',0,.028,0,205,.01,205,chrome,-.24),
  part('ring',0,.028,0,141,.01,141,[.19,.28,.29],-4)];
 const core={x:0,z:0,y:79,name:'纪元之心'};
 const walk={bounds:{minX:-348,maxX:348,minZ:-348,maxZ:348},solids:[{x:0,z:0,width:57,depth:57}],cell:4};
 const landmark=part('building-beacon',0,0,0,39,117,39,[.23,.46,.51],0,.21);
 landmark.near='building-beacon-near';
 parts.push(landmark,part('hex',0,-.04,0,56,.15,56,shadow,-4),
  part('inlay',0,.038,0,55,.018,55,chrome,-.32),
  part('contact',4,.11,-3,74,.01,67,[.02,.033,.043],-7,.32));
 for(let i=0;i<6;i++){
  const angle=i*Math.PI/3;
  const lamp=part('hex',Math.cos(angle)*19,88,Math.sin(angle)*19,.55,.83,.55,warm,-.66);
  rotor.push(lamp);parts.push(lamp);
 }
 for(const radius of [84,111,305]){
  const count=radius===305?36:28;
  for(let i=0;i<count;i++){
   const at=t=>({x:Math.cos(t*Math.PI*2/count)*radius,z:Math.sin(t*Math.PI*2/count)*radius});
   const a=at(i),b=at(i+1);
   parts.push(bridge(a,b,radius===305?7.5:6.4,-.81,[.235,.287,.304]),
    bridge(a,b,.28,-.72,[.44,.51,.48]));
  }
 }
 for(const site of sites){
  const inward=Math.atan2(site.z,site.x);
  parts.push(part('box',site.x,-.19,site.z,site.radius*2.2,.24,site.radius*1.8,[.14,.205,.226],0,inward));
  parts.push(part('hex',site.x,-.16,site.z,site.radius*2.03,.20,site.radius*1.88,[.18,.25,.27],-2));
  parts.push(part('arch',site.x,.065,site.z,site.radius*1.93,.035,site.radius*1.79,[.23,.31,.33]));
  const radial=Math.hypot(site.x,site.z);
  // Southern transit viaducts end outside the pedestrian square and its sightlines.
  const southApproach=site.z>0&&Math.abs(site.x/site.z)<1.28;
  const start=southApproach?Math.max(.28,88/radial):.28;
  const near={x:site.x*start,z:site.z*start};
  parts.push(bridge(near,site,10,-.75,shadow),bridge(near,site,.29,-.67,warm));
  for(const side of [-1,1]){
   const offset={x:-Math.sin(inward)*6*side,z:Math.cos(inward)*6*side};
   parts.push(bridge({x:near.x+offset.x,z:near.z+offset.z},
    {x:site.x+offset.x,z:site.z+offset.z},2.5,-.79,[.30,.36,.35]));
  }
  for(const t of [.22,.43,.64,.84]){
   const x=near.x+(site.x-near.x)*t-Math.sin(inward)*4.8;
   const z=near.z+(site.z-near.z)*t+Math.cos(inward)*4.8;
   parts.push(part('box',x,0,z,.23,5.2,.23,chrome),part('box',x,5.2,z,1.66,.23,.35,warm,-.62,inward));
  }
  if(quality!=='low'){
   const deck=bridge(near,site,3.5,7,[.22,.33,.36]);
   parts.push(deck);
   for(const t of [.25,.54,.80]){
    parts.push(part('box',near.x+(site.x-near.x)*t,1,near.z+(site.z-near.z)*t,1.15,6,1.15,shadow));
   }
   if(traffic.length<10){
    const shuttle=part('box',near.x,8.2,near.z,4.2,.29,.39,warm,-1,deck.angle);
    traffic.push({shuttle,near,site});parts.push(shuttle);
   }
  }
  const source=site.districts.slice(0,site.id==='~union'?9:1);
  for(const [i,district] of source.entries()){
   const angle=i*2.399963,offset=site.id==='~union'?10+Math.sqrt(i)*12:0;
   const plot={...site,x:site.x+Math.cos(angle)*offset,z:site.z+Math.sin(angle)*offset,
    radius:site.id==='~union'?12:site.radius};
   const theme=palettes[hash(district.id)%palettes.length];
   const group=makerBuildings({...plot,districts:[district]},district).slice(0,site.id==='~union'?2:quality==='low'?7:13);
   for(const building of group){
    const state={current:0,target:0};
    const index=Number(building.id.slice(building.id.lastIndexOf('/')+1));
    const peak=site.id!=='~union'&&site.id!=='unknown'&&Math.hypot(site.x,site.z)>220;
    const proportions=index===0?peak?1.23:1.13:index<4?1:index>8?.73:.84;
    const entry={...building,height:building.height*proportions,state,site};
    states.set(entry.id,state);buildings.push(entry);
    walk.solids.push({x:entry.x,z:entry.z,width:entry.width*1.56,depth:entry.width*1.38});
    parts.push(...architecture(entry,state,theme));
   }
  }
 }
 // Secondary roads link nearby plots without requiring them to share a radial highway.
 for(const [index,site] of sites.entries()){
  const near=sites.slice(index+1).map(other=>({other,length:Math.hypot(other.x-site.x,other.z-site.z)}))
   .filter(({other,length})=>length>site.radius+other.radius+12&&length<174)
   .sort((a,b)=>a.length-b.length)[0];
  if(!near)continue;
  const {other,length}=near,dx=(other.x-site.x)/length,dz=(other.z-site.z)/length;
  const a={x:site.x+dx*site.radius*.87,z:site.z+dz*site.radius*.87},
        b={x:other.x-dx*other.radius*.87,z:other.z-dz*other.radius*.87};
  parts.push(bridge(a,b,4.4,-.67,[.17,.23,.27]),bridge(a,b,.2,-.64,[.40,.54,.57]));
 }
 // Landscaped blocks occupy the negative space between the civic centre and
 // the office clusters. Their paths stay low and outside active door approaches.
 for(let sector=0;sector<12;sector++){
  const angle=(sector+.5)*Math.PI/6;
  const nx=Math.cos(angle),nz=Math.sin(angle);
  for(const radial of [109,184,224]){
   const x=nx*radial,z=nz*radial;
   if(sites.some(site=>Math.hypot(site.x-x,site.z-z)<site.radius+18))continue;
   const connects=sites.some(site=>{
    const length=Math.hypot(site.x,site.z);
    return x*site.x+z*site.z>0&&radial<length+10&&Math.abs(x*site.z-z*site.x)/length<23;
   });
   if(connects)continue;
   parts.push(part('hex',x,-.05,z,31,.07,26,[.155,.22,.23],-4,angle),
    part('box',x,.022,z,19,.009,2.25,[.30,.35,.353],-4,angle));
   for(const offset of [-7.6,7.6]){
    const tx=x-nz*offset,tz=z+nx*offset;
    parts.push(part('hex',tx,.031,tz,8.4,.16,7.7,[.13,.24,.207],-5,angle));
    for(const along of [-2.5,2.5]){
     const px=tx+nx*along,pz=tz+nz*along;
     if(blocked(px,pz,walk,.8))continue;
     const trunk=part('hex',px,.19,pz,.25,2.30,.25,[.29,.23,.16]);trunk.lod=170;
     const leaves=part('canopy',px,2.06,pz,3.6,3.9,3.5,[.19,.32,.24],-5,angle);leaves.lod=185;
     parts.push(trunk,leaves);
     walk.solids.push({x:px,z:pz,width:.34,depth:.34});
    }
   }
  }
 }
 // Keep each pedestrian entrance outside the permanent foundation. Year changes only alter the skyline.
 for(const building of buildings){
  if(!building.id.endsWith('/0')&&!building.series)continue;
  const {x,z,width}=building;
  const candidates=[0,Math.PI/2,Math.PI,Math.PI*1.5].map(angle=>{
   const nx=Math.sin(angle),nz=Math.cos(angle);
   return {angle,nx,nz,x:x+nx*(width*.80+3.5),z:z+nz*(width*.80+3.5)};
  });
  const clear=candidates.filter(point=>!blocked(point.x,point.z,walk)&&
   !blocked(point.x-point.nx*1.45,point.z-point.nz*1.45,walk));
  for(const candidate of clear){
   for(const offset of [12,9,6,3]){
    const approach={x:candidate.x+candidate.nx*offset,z:candidate.z+candidate.nz*offset};
    if(!blocked(approach.x,approach.z,walk)&&
      !blocked(candidate.x+candidate.nx*offset/2,candidate.z+candidate.nz*offset/2,walk)){
     candidate.arrival=approach;break;
    }
   }
  }
  const door=clear.sort((a,b)=>(b.arrival?Math.hypot(b.x-b.arrival.x,b.z-b.arrival.z):0)-
   (a.arrival?Math.hypot(a.x-a.arrival.x,a.z-a.arrival.z):0))[0];
  if(!door)continue;
  building.door=door;
  door.name=building.series?.name||building.district.name;
  door.building=building;
  door.position={x:door.x-door.nx*2.3,z:door.z-door.nz*2.3,y:3.8};
  const {position}=door;
  parts.push(part('box',door.x,.13,door.z,5.8,.10,7.3,[.30,.37,.38],-4,-door.angle),
   part('box',position.x,.25,position.z,4.8,4.1,1.1,shadow,0,-door.angle),
   part('box',position.x+door.nx*.62,.33,position.z+door.nz*.62,3.58,3.6,.11,[.285,.43,.47],.27,-door.angle),
   part('box',position.x+door.nx*.75,.32,position.z+door.nz*.75,.10,3.86,.12,chrome,0,-door.angle),
   part('box',position.x+door.nx*.79,2.01,position.z+door.nz*.79,1.32,.055,.12,mint,-.23,-door.angle),
   part('box',position.x,4.3,position.z,5.5,.34,2.3,chrome,-6,-door.angle),
   part('box',position.x+door.nx*.82,4.27,position.z+door.nz*.82,5.08,.09,.11,warm,-.66,-door.angle));
  for(const edge of [-1,1])parts.push(part('box',position.x+door.nz*edge*2.32,.32,
   position.z-door.nx*edge*2.32,.23,4.1,.26,mint,-.40));
  if(building.id.endsWith('/0')){
   for(const side of [-1,1]){
    const bx=door.x+door.nz*side*4.4,bz=door.z-door.nx*side*4.4;
    const tint=palettes[hash(building.district.id)%palettes.length];
    parts.push(part('hex',bx,0,bz,2.6,.48,2.6,shade(tint,.66)),
     part('round',bx,.48,bz,.28,3.1,.28,chrome),
     part('hex',bx,2.6,bz,2.0,1.8,2.0,shade(tint,1.27)));
   }
  }
 }
 // Satellite blocks face their own short streets. Two business clusters sit
 // across the main axis; the intervening blocks step down towards the city edge.
 for(let block=0;block<12;block++){
  const angle=(block+.32)*Math.PI/6,nx=Math.cos(angle),nz=Math.sin(angle);
  const at=(radial,tangent)=>({x:nx*radial-nz*tangent,z:nz*radial+nx*tangent});
  const districtCenter=at(421,0);
  parts.push(part('box',districtCenter.x,-.18,districtCenter.z,102,.12,98,[.172,.22,.235],-4,angle));
  for(const lane of [-42,0,42]){
   parts.push(bridge(at(368,lane),at(477,lane),5.6,-.73,[.24,.277,.295]));
  }
  const cluster=[1,2,7,8].includes(block);
  for(const [row,radial] of [389,420,450,475].entries()){
   if(quality==='low'&&row===3)continue;
   for(const [col,side] of [-34,-17,17,34].entries()){
    if((block+row+col)%5===0||(!cluster&&row===3&&col%2))continue;
    const seed=hash('district-block-'+block+'/'+row+'/'+col);
    const {x,z}=at(radial+seed%5,side);
    const tall=cluster&&row>=1&&col%3!==0;
    const height=tall?40+seed%41:row===0?7+seed%14:12+seed%21;
    const design=tall?['needle','ensemble','terrace'][seed%3]:seed%2?'gallery':'terrace';
    const width=11+seed%7;
    const color=[.195+(seed%5)*.017,.29+(seed%4)*.018,.34+(seed%5)*.017];
    parts.push(part('building-'+design,x,0,z,width,height,width*.83,color,0,angle));
    if(quality==='high'||row<2)parts.push(part('contact',x+2,.08,z-1,width*2.28,.01,width*1.8,[.03,.042,.05],-7,angle));
   }
  }
 }
 const doors=buildings.filter(building=>building.door).map(building=>building.door);
 const civicViews=civicCourt({parts,walk,part});
 const {views,roads}=streetscape({parts,walk,sites,doors,quality,part});
 views.unshift(...civicViews);
 indexCollision(walk);
 const lookout=safePoint({x:0,z:47},walk);
 return {sites,buildings,parts,core,states,traffic,walk,doors,lookout,views,roads,
  update(year,unknown,comparison){
   const totals=new Map(districts.map(d=>[d.id,activity(d,year)]));
   for(const b of buildings){
    const stats=totals.get(b.district.id);
    let portion=stats.cumulative/b.district.total;
    if(unknown||b.district.id==='unknown'&&!stats.cumulative)portion=stats.unknown/b.district.total;
    const index=Number(b.id.slice(b.id.lastIndexOf('/')+1));
    const present=portion>0&&(unknown||b.series?.first==null||b.series.first<=year)&&
      (index<2||portion>=((index-1)/14));
    const activityBoost=Math.min(.10,stats.annual/Math.max(1,stats.cumulative)*.24);
    const change=comparison===null?0:clamp((stats.annual-activity(b.district,comparison).annual)/Math.max(1,stats.annual)*.08,-.08,.08);
    b.state.target=present?clamp(.25+Math.sqrt(portion)*.60+activityBoost+change,0,1):0;
   }
  },
  animate(step,clock,playing){
   for(const state of states.values()){
    state.current+=(state.target-state.current)*step;
    if(Math.abs(state.target-state.current)<.002)state.current=state.target;
   }
   traffic.forEach(({shuttle,near,site},i)=>{
    const pct=(clock/(playing?4100:6600)+i*.37)%1;
    shuttle.x=(site.x-near.x)*pct+near.x;
    shuttle.z=(site.z-near.z)*pct+near.z;
   });
   rotor.forEach((lamp,i)=>{
    const angle=clock/(playing?1800:5100)+i*Math.PI/4;
    lamp.x=Math.cos(angle)*19;lamp.z=Math.sin(angle)*19;
    lamp.light=-.62-Math.sin(angle)*.12;
   });
  }};
}

export function exhibitRoom(){
 const parts=[part('box',0,-.4,0,160,1,180,[.20,.26,.29]),
  part('hex',0,.1,-15,60,1.4,40,[.31,.38,.42]),
  part('box',0,0,-50,140,48,3,[.24,.31,.35]),
  part('box',-70,0,5,3,43,108,[.18,.25,.29]),
  part('box',70,0,5,3,43,108,[.18,.25,.29])];
 for(const x of [-54,-28,0,28,54]){
  parts.push(part('box',x,0,-44,2.4,44,2.4,chrome),
   part('box',x,4,-47,16,26,1.4,[.29,.47,.51],-.42),
   part('box',x,32,-34,15,1.3,11,warm,-.32));
 }
 for(const z of [-22,9,40]){
  parts.push(part('box',0,1,z,9,2.9,14,[.29,.39,.42]),
   part('box',0,3.9,z,9.4,.24,14.5,mint,-.5));
 }
 return parts;
}

export function walkExhibit(kind){
 const themes={
  central:{name:'中央大厅',width:52,length:58,color:[.35,.49,.50]},
  circular:{name:'环形作品馆',width:48,length:48,color:[.31,.47,.55]},
  annual:{name:'年代长廊',width:26,length:70,color:[.55,.45,.34]},
  series:{name:'专题展馆',width:40,length:52,color:[.40,.43,.58]},
  actor:{name:'演员展示厅',width:44,length:43,color:[.50,.41,.43]}
 };
 const theme=themes[kind]||themes.central,{width,length,color}=theme;
 const bounds={minX:-width/2,maxX:width/2,minZ:-length/2,maxZ:length/2};
 const parts=[],solids=[],displays=[];
 let floorHeight=()=>0;
 const add=(...args)=>parts.push(part(...args));
 function fixture(x,z,w,h,d,tint,light=0){
  add('box',x,0,z,w,h,d,tint,light);
  solids.push({x,z,width:w,depth:d});
 }
 add('plane',0,0,0,width,.01,length,[.19,.25,.27],-2);
 add('box',0,10,0,width,.48,length,shadow);
 const exit={x:0,z:length/2-2.4,y:2.3};
 if(kind==='circular'){
  for(let i=0;i<12;i++){
   const angle=i*Math.PI/6,rad=length*.456;
   add('box',Math.sin(angle)*rad,0,Math.cos(angle)*rad,rad*.54,10,.9,shadow,0,-angle);
   if(i!==0)solids.push({x:Math.sin(angle)*rad,z:Math.cos(angle)*rad,width:rad*.54,depth:.9,angle:-angle});
  }
  add('ring',0,7.7,0,35,.25,35,color,-.48);
 }else{
  for(const sign of [-1,1]){
   fixture(sign*(width/2-.5),0,1,10,length,shadow);
   fixture(sign*(width/4+1),length/2-.5,width/2-2,10,1,shadow);
  }
  fixture(0,-length/2+.5,width,10,1,shadow);
 }
 add('box',0,3.9,length/2-1.2,4.8,.27,.64,warm,-.67);
 const placement=kind==='circular'?Array.from({length:5},(_,i)=>{
  const angle=(i+1)*Math.PI/3;
  return {x:Math.sin(angle)*14,z:Math.cos(angle)*14,yaw:angle-Math.PI};
 }):Array.from({length:5},(_,i)=>{
  if(i===4)return {x:0,z:-length/2+4,yaw:0};
  const side=i%2?-1:1;
  return {x:side*(width/2-4),z:length/4-Math.floor(i/2)*length/3,yaw:-side*Math.PI/2};
 });
 for(const position of placement){
  const {x,z,yaw}=position,nx=Math.sin(yaw),nz=Math.cos(yaw),angle=-yaw;
  add('box',x,0,z,6.7,4.3,1,shadow,0,angle);
  add('box',x,4.1,z,6.95,.13,1.1,color,-.71,angle);
  add('box',x+nx*.57,.57,z+nz*.57,5.14,3.39,.09,color,.18,angle);
  add('box',x+nx*1.8,.013,z+nz*1.8,7,.016,3.4,[.29,.37,.39],0,angle);
  solids.push({x,z,width:6.7,depth:1,angle});
  displays.push({x:x+nx*.63,z:z+nz*.63,y:2.3,height:3.2,nx,nz});
 }
 if(kind==='series'){
  add('ramp',0,0,9,8,3.1,17,color);
  add('box',0,0,-5.75,8,3.1,12.5,color);
  add('box',0,3.1,-11.72,8,1,.12,mint,-.40);
  floorHeight=(x,z)=>Math.abs(x)<4&&z> -12&&z<17.5?3.1*clamp((17.5-z)/17,0,1):0;
  for(const side of [-1,1]){
   for(const range of [[-12,.5],[.5,17.5]]){
    const [end,start]=range;
    for(let z=end;z<start;z+=1.9){
     add('box',side*3.95,floorHeight(side*3.95,z),z,.10,.95,.11,mint,-.34);
    }
   }
  }
 }else if(kind==='actor'){
  fixture(0,-4,5,1.18,5,color,-.20);
  add('ring',0,6,-4,13,.18,13,color,-.49);
 }else if(kind==='central'){
  fixture(0,-6,4,1.35,4,color,-.20);
  add('ring',0,8,-6,21,.38,21,warm,-.40);
 }
 for(let z=-length/2+6;z<length/2;z+=8){
  add('box',0,9.7,z,width*.65,.12,.21,color,-.56);
  add('box',0,.012,z,2,.015,5,[.30,.36,.36]);
  for(const side of [-1,1]){
   add('box',side*(width/2-1.3),.1,z,.16,8.7,.21,color,-.18);
   add('box',side*(width/2-1.47),.3,z,.072,4.55,.12,mint,-.28);
  }
 }
 return {name:theme.name,parts,bounds,solids,cell:1,displays,exit,floorHeight,spawn:{x:0,z:length/2-5}};
}
