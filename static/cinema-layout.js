/* Deterministic three-dimensional actor universe, independent of the canvas. */
(() => {
 'use strict';
 const hash=value=>{
  let h=2166136261;
  for(const c of String(value))h=Math.imul(h^c.charCodeAt(0),16777619);
  return h>>>0;
 };
 const distance=(a,b)=>Math.hypot(a.x-b.x,a.y-b.y,a.z-b.z);
 const affinity=edge=>Math.max(edge.similarity||0,edge.prefix_affinity||0,edge.label_affinity||0);
 function unit(key){
  const theta=hash('angle:'+key)/4294967296*Math.PI*2;
  const z=hash('depth:'+key)/2147483648-1,r=Math.sqrt(1-z*z);
  return {x:r*Math.cos(theta),y:r*Math.sin(theta),z};
 }
 const axes=['x','y','z'];
 const FREE_REGION='free-agency';
 const REGION_GAP=200;
 const bound=(n,lo,hi)=>Math.max(lo,Math.min(hi,n));
 const scale=(p,s)=>Object.fromEntries(axes.map(k=>[k,p[k]*s]));
 const regionOf=key=>key.includes('/')?key.split('/')[0]:null;
 const magnitude=p=>Math.hypot(p.x,p.y,p.z);
 function relax(a,b,target,factor,limit=460){
  const d=distance(a,b);
  if(!d)return;
  const f=Math.max(-limit,Math.min(limit,(d-target)*factor))/d;
  for(const k of axes){const delta=(b[k]-a[k])*f;a[k]+=delta;b[k]-=delta;}
 }
 function placement(actor,parking='edge'){
  const profile=actor.affiliation;
  const ranking=(profile?.regions||[]).filter(row=>row.count>0).sort((a,b)=>
   b.count-a.count||(b.recent_count||0)-(a.recent_count||0)||a.id.localeCompare(b.id));
  if(!profile?.total||!ranking.length)return null;
  const lead=ranking[0],share=lead.count/profile.total;
  if(lead.id===profile.primary&&lead.count>=2&&share>=.60)return {key:lead.id,kind:'core'};
  if(ranking.length>=2&&(parking==='free'||ranking.length>=3&&share<.36))return {key:FREE_REGION,kind:'free'};
  return share>=.32?{key:lead.id,kind:'edge',others:ranking.slice(1).map(row=>row.id)}:null;
 }
 function clearTravel(point,x,y,travel,regions){
  // Intersect the ray with neighboring safety circles so a hub cannot cross them.
  for(const other of regions){
   if(other===point)continue;
   const ox=other.x-point.x,oy=other.y-point.y,along=ox*x+oy*y;
   const lateral=ox*y-oy*x,gap=point.radius+other.radius+REGION_GAP;
   if(along<=0||Math.abs(lateral)>=gap)continue;
   travel=Math.min(travel,Math.max(0,along-Math.sqrt(gap*gap-lateral*lateral)-.01));
  }
  return travel;
 }
 function compactRegions(regions){
  // A shallow sidestep lets a hub slip into an inward gap when a radial path is blocked.
  const bearings=[0,Math.PI/12,-Math.PI/12,Math.PI/6,-Math.PI/6,Math.PI/4,-Math.PI/4];
  for(let pass=0;pass<3;pass++){
   const order=regions.slice().sort((a,b)=>Math.hypot(a.x,a.y)-Math.hypot(b.x,b.y)||a.key.localeCompare(b.key));
   for(const point of order){
    const radius=Math.hypot(point.x,point.y);
    if(radius<.01)continue;
    const inward=Math.atan2(-point.y,-point.x);
    let best={x:point.x,y:point.y,radius};
    for(const bearing of bearings){
     const x=Math.cos(inward+bearing),y=Math.sin(inward+bearing);
     const travel=clearTravel(point,x,y,radius*Math.cos(bearing),regions);
     const px=point.x+x*travel,py=point.y+y*travel,candidate=Math.hypot(px,py);
     if(candidate<best.radius)best={x:px,y:py,radius:candidate};
    }
    point.x=best.x;point.y=best.y;point.z*=.70+.30*best.radius/radius;
   }
  }
 }
 function approachRegion(point,peer,regions,stopAt){
  const dx=peer.x-point.x,dy=peer.y-point.y,length=Math.hypot(dx,dy);
  if(length<=stopAt+.01)return;
  const x=dx/length,y=dy/length;
  const travel=clearTravel(point,x,y,length-stopAt,regions);
  point.x+=x*travel;point.y+=y*travel;
  point.z+=(peer.z-point.z)*.30*travel/length;
 }
 function regionCenters(regions,metadata,relationships,freeCount){
  const result=[...regions].sort(([a],[b])=>a.localeCompare(b)).map(([key,count])=>{
   const stats=metadata[key]||{},localActors=stats.local_actor_count??count,works=stats.local_work_count??count;
   const radius=bound(780+555*Math.log(Math.max(1,localActors))+225*Math.log(Math.max(1,works)),900,8500);
   return {key,count:localActors,radius};
  });
  const orbitSpan=Math.sqrt(result.reduce((total,center)=>total+center.radius**2,0))*1.06;
  for(const center of result){
   const seed=unit('region/'+center.key+'/anchor'),angle=Math.atan2(seed.y,seed.x);
   const length=orbitSpan*(.42+Math.abs(seed.z)*.47);
   Object.assign(center,{x:Math.cos(angle)*length,y:Math.sin(angle)*length,z:seed.z*orbitSpan*.26});
  }
  const hubs=new Map(result.map(point=>[point.key,point]));
  const neighbors=new Map(result.map(point=>[point,[]]));
  const springs=relationships.filter(link=>link.shared>0&&link.a!==link.b&&hubs.has(link.a)&&hubs.has(link.b))
   .sort((a,b)=>b.shared-a.shared||a.a.localeCompare(b.a)||a.b.localeCompare(b.b))
   .map(({a,b,shared})=>({left:hubs.get(a),right:hubs.get(b),weight:Math.min(1,Math.log1p(shared)/3)}))
   .filter(({left,right})=>{
    const a=neighbors.get(left),b=neighbors.get(right);
    if(a.length>=5||b.length>=5)return false;
    a.push(right);b.push(left);return true;
   });
  for(let pass=0;pass<24;pass++){
   for(const {left,right,weight} of springs){
    const target=left.radius+right.radius+270;
    if(distance(left,right)>target)relax(left,right,target,.045+weight*.050,orbitSpan*.055);
   }
  }
  if(freeCount)result.push({key:FREE_REGION,count:freeCount,x:0,y:0,z:0,radius:bound(820+600*Math.log(freeCount),960,5900)});
  const pitch=Math.max(2000,...result.map(p=>p.radius*2+REGION_GAP)),cells=new Map();
  const coordinates=(x,y)=>[Math.floor(x/pitch),Math.floor(y/pitch)];
  const cellKey=(x,y)=>x+','+y;
  function clear(point,x,y){
   const [cx,cy]=coordinates(x,y);
   for(let i=cx-1;i<=cx+1;i++)for(let j=cy-1;j<=cy+1;j++)
    for(const other of cells.get(cellKey(i,j))||[])
     if(Math.hypot(other.x-x,other.y-y)<other.radius+point.radius+REGION_GAP)return false;
   return true;
  }
  const order=result.slice().sort((a,b)=>Number(b.key===FREE_REGION)-Number(a.key===FREE_REGION)||b.radius-a.radius||a.key.localeCompare(b.key));
  const placed=new Set();
  for(const point of order){
   const {x,y}=point,angle=hash(point.key)/4294967296*2*Math.PI,stride=Math.max(300,point.radius*.25);
   for(let i=1;!clear(point,point.x,point.y);i++){
    const offset=stride*Math.sqrt(i),direction=angle+i*2.399963;
    point.x=x+Math.cos(direction)*offset;point.y=y+Math.sin(direction)*offset;
   }
   const peer=neighbors.get(point)?.find(candidate=>placed.has(candidate));
   if(peer){
    const ring=point.radius+peer.radius+270;
    if(Math.hypot(point.x-peer.x,point.y-peer.y)>ring){
     const start=Math.atan2(point.y-peer.y,point.x-peer.x);
     let best=null;
     for(let slot=0;slot<16;slot++){
      const direction=start+slot*Math.PI/8;
      const px=peer.x+ring*Math.cos(direction),py=peer.y+ring*Math.sin(direction);
      const cost=Math.hypot(px-point.x,py-point.y)+.55*Math.hypot(px,py);
      if((!best||cost<best.cost)&&clear(point,px,py))best={x:px,y:py,cost};
     }
     if(best){point.x=best.x;point.y=best.y;}
    }
   }
   const key=cellKey(...coordinates(point.x,point.y));
   if(!cells.has(key))cells.set(key,[]);
   cells.get(key).push(point);
   placed.add(point);
  }
  compactRegions(result);
  // Compaction can pin a pair on opposite sides of a third hub. Recover any
  // available space along their connecting ray without reopening collisions.
  for(const {left,right,weight} of springs){
   const target=left.radius+right.radius+270+(1-weight)*180;
   approachRegion(left,right,result,target);
   approachRegion(right,left,result,target);
  }
  return result;
 }
 function prefixCenters(rows,options,parking){
  const centers=new Map(),overlaps=new Map(),regions=new Map();
  for(const actor of rows){
   const links=(actor.layout_weights||actor.prefix_weights||[]).slice(0,12).sort((a,b)=>a[0].localeCompare(b[0]));
   for(const [key] of links){
    if(!centers.has(key))centers.set(key,{key,count:0});
    centers.get(key).count++;
   }
   const keys=new Set([...links.map(([key])=>regionOf(key)),...(actor.affiliation?.regions||[]).map(row=>row.id)]);
   for(const key of keys)if(key)regions.set(key,(regions.get(key)||0)+1);
   for(let a=0;a<links.length;a++)for(let b=a+1;b<links.length;b++){
    const pair=links[a][0]+':'+links[b][0],value=Math.sqrt(links[a][1]*links[b][1]);
    overlaps.set(pair,(overlaps.get(pair)||0)+value);
   }
  }
  const freeCount=[...parking.values()].filter(home=>home?.kind==='free').length;
  const regional=regionCenters(regions,options.regions||{},options.regionEdges||[],freeCount);
  const radius=regional.length?Math.max(2600,...regional.map(hub=>Math.hypot(hub.x,hub.y)+hub.radius*.6)):
   5000+Math.sqrt(rows.length)*620;
  const regionOrigin=new Map(regional.map(center=>[center.key,center]));
  for(const c of centers.values()){
   const origin=regionOrigin.get(regionOf(c.key));
   const point=scale(unit(c.key),origin?origin.radius*.32:radius*(.72+(hash('radius:'+c.key)%1000)/4500));
   if(origin)for(const axis of axes)point[axis]+=origin[axis];
   const span=1050+Math.min(2600,Math.sqrt(c.count)*470);
   Object.assign(c,point,{origin:point,radius:origin?Math.min(span,origin.radius*.56):span});
  }
  const springs=[...overlaps].sort(([a],[b])=>a.localeCompare(b)).map(([pair,weight])=>{
   const [a,b]=pair.split(':').map(key=>centers.get(key));
   return {a,b,weight:Math.min(1,weight)};
  });
  for(let i=0;i<18;i++){
   for(const {a,b,weight} of springs){
    const region=regionOf(a.key),same=region&&region===regionOf(b.key);
    relax(a,b,same?regionOrigin.get(region).radius*.37:(a.radius+b.radius)*(.87-.35*weight),
     (.045+weight*.074)*(same||!region&&!regionOf(b.key)?1:.4));
   }
   for(const c of centers.values()){
    const parent=regionOrigin.get(regionOf(c.key));
    const pull=parent ? .18 : .07;
    for(const axis of axes)c[axis]+=(c.origin[axis]-c[axis])*pull;
    if(!parent)continue;
    const d=distance(c,parent),limit=parent.radius*.42;
    if(d>limit)for(const axis of axes)c[axis]=parent[axis]+(c[axis]-parent[axis])*limit/d;
   }
  }
  return {centers,radius,regional};
 }
 function repel(nodes,size,companions){
  const grid=new Map();
  for(const node of nodes){
   const x=Math.floor(node.x/size),y=Math.floor(node.y/size),z=Math.floor(node.z/size);
   for(let i=x-1;i<=x+1;i++)for(let j=y-1;j<=y+1;j++)for(let k=z-1;k<=z+1;k++)
    for(const other of grid.get(i+','+j+','+k)||[]){
     const limit=companions&&(companions.get(node.id)===other.id||companions.get(other.id)===node.id)?size*.78:size;
     if(distance(node,other)<limit)relax(node,other,limit,.4,240);
    }
   const key=x+','+y+','+z;
   if(!grid.has(key))grid.set(key,[]);
   grid.get(key).push(node);
  }
 }
 function solve(rows,relationships,options={}){
  rows=[...rows].sort((a,b)=>a.id-b.id);
  const parking=new Map(rows.map(actor=>[actor.id,placement(actor,options.parking)]));
  const {centers,radius,regional}=prefixCenters(rows,options,parking),nodes=new Map();
  const anchors=new Map(regional.map(center=>[center.key,center]));
  const eras=new Map();
  for(const actor of rows){
   const home=parking.get(actor.id),year=actor.active_year;
   if(home?.kind!=='core'||!Number.isInteger(year))continue;
   const [first,last]=eras.get(home.key)||[year,year];
   eras.set(home.key,[Math.min(first,year),Math.max(last,year)]);
  }
  for(const actor of rows){
   const links=(actor.layout_weights||actor.prefix_weights||[]).filter(([key,weight])=>centers.has(key)&&weight>0);
   const total=links.reduce((sum,[,weight])=>sum+weight,0);
   const initial=scale(unit(actor.id),total?510:radius*1.23);
   if(total)for(const [key,weight] of links)for(const axis of axes)initial[axis]+=centers.get(key)[axis]*weight/total;
   const home=parking.get(actor.id),anchor=anchors.get(home?.key);
   const direction=unit('actor-placement/'+actor.id);
   let era=null;
   if(anchor&&home.kind==='edge'){
    const neighbor=home.others.map(key=>anchors.get(key)).find(Boolean);
    if(neighbor){
     const vector=Object.fromEntries(axes.map(k=>[k,neighbor[k]-anchor[k]])),length=magnitude(vector)||1;
     for(const k of axes)direction[k]=direction[k]*.68+vector[k]/length;
    }
    const length=magnitude(direction)||1;
    for(const k of axes)initial[k]=anchor[k]+direction[k]/length*anchor.radius*.85;
   }else if(anchor&&home.kind==='free'){
    for(const k of axes)initial[k]=anchor[k]+direction[k]*anchor.radius*(k==='z'?.30:.72);
   }else if(anchor&&eras.has(home.key)&&Number.isInteger(actor.active_year)){
    const [first,last]=eras.get(home.key);
    if(last-first>=3){
     const phase=(actor.active_year-first)/(last-first);
     era=anchor.radius*(.24+phase*.37);
     const angle=Math.atan2(direction.y,direction.x)+phase*1.65;
     initial.x=initial.x*.48+(anchor.x+Math.cos(angle)*era)*.52;
     initial.y=initial.y*.48+(anchor.y+Math.sin(angle)*era)*.52;
    }
   }
   nodes.set(actor.id,{id:actor.id,...initial,initial,anchor,kind:home?.kind,era});
  }
  function contain(node){
   if(!node.anchor)return;
   const d=distance(node,node.anchor),r=node.anchor.radius;
   if(!d)return;
   const target=node.kind==='edge'?bound(d,r*.76,r*.97):
    Math.min(r*.72,node.era?d+(node.era-d)*.085:d);
   if(target!==d)for(const axis of axes)node[axis]=node.anchor[axis]+(node[axis]-node.anchor[axis])*target/d;
  }
  const rank=e=>e.shared?1.25+Math.min(e.shared,8)*.05:affinity(e);
  const links=relationships.filter(e=>nodes.has(e.a)&&nodes.has(e.b)&&e.a!==e.b)
   .sort((a,b)=>rank(b)-rank(a)||a.a-b.a||a.b-b.b);
  const strongest=new Map();
  for(const e of links)for(const [id,peer] of [[e.a,e.b],[e.b,e.a]])if(!strongest.has(id))strongest.set(id,peer);
  const list=[...nodes.values()];
  for(let step=0;step<42;step++){
   // Weak links run first so each pass ends with the nearest-neighbor constraints.
   for(let i=links.length-1;i>=0;i--){
    const e=links[i],primary=strongest.get(e.a)===e.b||strongest.get(e.b)===e.a;
    const strength=e.shared?1:Math.min(1,affinity(e));
    relax(nodes.get(e.a),nodes.get(e.b),primary?920+1300*(1-strength):1380+4300*(1-strength),
     primary?.34:e.shared?.14:.022+strength*.052);
   }
   for(const n of list)for(const k of axes)n[k]+=(n.initial[k]-n[k])*.035;
   repel(list,920,strongest);
   for(const node of list)contain(node);
  }
  const closePairs=links.filter(e=>e.shared||affinity(e)>=.63);
  for(let pass=0;pass<9;pass++){
   for(const edge of closePairs){
    const a=nodes.get(edge.a),b=nodes.get(edge.b);
    const primary=strongest.get(edge.a)===edge.b||strongest.get(edge.b)===edge.a;
    const strength=edge.shared?1:affinity(edge);
    const target=primary?770+400*(1-strength):1120+760*(1-strength);
    if(distance(a,b)>target)relax(a,b,target,primary?.42:.27);
   }
   repel(list,905,strongest);
   for(const node of list)contain(node);
  }
  for(const n of list){delete n.initial;delete n.anchor;delete n.kind;delete n.era;}
  return {nodes,centers:regional.concat([...centers.values()].map(({origin,...value})=>value))};
 }
 function verify(nodes,relationships){
  const strongest=new Map();
  for(const edge of relationships){
   if(!edge.shared&&affinity(edge)<.55)continue;
   const weight=edge.shared?2+edge.shared/100:affinity(edge);
   for(const [id,other] of [[edge.a,edge.b],[edge.b,edge.a]])
    if(!strongest.has(id)||strongest.get(id).weight<weight)strongest.set(id,{other,weight});
  }
  const entries=[...strongest].sort((a,b)=>a[0]-b[0]),detail=[];
  const step=Math.max(1,Math.ceil(entries.length/160));
  for(let i=0;i<entries.length;i+=step){
   const [id,{other}]=entries[i],a=nodes.get(id),b=nodes.get(other);
   if(!a||!b)continue;
   const d=distance(a,b);
   let rank=1;
   for(const row of nodes.values()){
    if(row.id!==id&&row.id!==other&&distance(a,row)<d&&++rank>5)break;
   }
   detail.push({id,other,rank,distance:Math.round(d)});
  }
  return {checked:detail.length,nearby:detail.filter(item=>item.rank<=5).length,detail};
 }
 const api={solve,verify,affinity,placement,FREE_REGION};
 if(typeof module!=='undefined')module.exports=api;
 else globalThis.CinemaUniverseLayout=api;
})();
