import {clamp} from './chrono-model.mjs';

export const eyeHeight=1.72;
const body=.42;
const bucketSize=16;
export const distance=(a,b)=>Math.hypot(a.x-b.x,a.z-b.z);
export const facing=(from,to)=>Math.atan2(to.x-from.x,to.z-from.z);

export function blocked(x,z,scene,padding=body){
 const {bounds,solids}=scene;
 if(x<bounds.minX+padding||x>bounds.maxX-padding||z<bounds.minZ+padding||z>bounds.maxZ-padding)return true;
 const list=scene.collisionBuckets&&padding<=.75
  ?scene.collisionBuckets.get(Math.floor(x/bucketSize)+','+Math.floor(z/bucketSize))||[]
  :solids;
 return list.some(item=>{
  const c=Math.cos(item.angle||0),s=Math.sin(item.angle||0),dx=x-item.x,dz=z-item.z;
  return Math.abs(dx*c+dz*s)<item.width/2+padding&&Math.abs(dz*c-dx*s)<item.depth/2+padding;
 });
}

export function indexCollision(scene){
 const buckets=new Map();
 for(const item of scene.solids){
  const radius=Math.hypot(item.width/2+.75,item.depth/2+.75);
  const left=Math.floor((item.x-radius)/bucketSize),right=Math.floor((item.x+radius)/bucketSize);
  const front=Math.floor((item.z-radius)/bucketSize),back=Math.floor((item.z+radius)/bucketSize);
  for(let x=left;x<=right;x++)for(let z=front;z<=back;z++){
   const key=x+','+z;
   if(!buckets.has(key))buckets.set(key,[]);
   buckets.get(key).push(item);
  }
 }
 scene.collisionBuckets=buckets;
}

export function safePoint(point,scene){
 if(!blocked(point.x,point.z,scene))return {...point};
 for(let radius=1;radius<=30;radius++)for(let i=0;i<16;i++){
  const angle=i*Math.PI/8,x=point.x+Math.cos(angle)*radius,z=point.z+Math.sin(angle)*radius;
  if(!blocked(x,z,scene))return {x,z};
 }
 return null;
}

export function stepWalk(player,dx,dz,scene){
 const steps=Math.max(1,Math.ceil(Math.hypot(dx,dz)/.32));
 const elevation=(x,z)=>scene.floorHeight?.(x,z)??0;
 const acceptable=(x,z)=>!blocked(x,z,scene)&&Math.abs(elevation(x,z)-elevation(player.x,player.z))<.37;
 for(let i=0;i<steps;i++){
  const x=player.x+dx/steps,z=player.z+dz/steps;
  if(acceptable(x,player.z))player.x=x;
  if(acceptable(player.x,z))player.z=z;
 }
 player.y=eyeHeight+elevation(player.x,player.z);
}

function clearSegment(a,b,scene){
 const steps=Math.ceil(distance(a,b)/.68);
 let height=scene.floorHeight?.(a.x,a.z)??0;
 for(let i=1;i<=steps;i++){
  const t=i/steps;
  const x=a.x+(b.x-a.x)*t,z=a.z+(b.z-a.z)*t;
  const next=scene.floorHeight?.(x,z)??0;
  if(blocked(x,z,scene,.70)||Math.abs(next-height)>.37)return false;
  height=next;
 }
 return true;
}

// Search the same walkable ground used by movement. Prevent diagonal corner cutting.
export function routeWalk(from,to,scene){
 if(clearSegment(from,to,scene))return [from,to];
 const cell=scene.cell||4;
 const key=(x,z)=>x+','+z;
 const grid=point=>[Math.round(point.x/cell),Math.round(point.z/cell)];
 const [tx,tz]=grid(to),[sx,sz]=grid(from);
 const queue=[],best=new Map();
 function insert(node){
  let lo=0,hi=queue.length;
  while(lo<hi){const mid=(lo+hi)>>1;if(queue[mid].score>node.score)lo=mid+1;else hi=mid;}
  queue.splice(lo,0,node);best.set(key(node.x,node.z),node);
 }
 insert({x:sx,z:sz,cost:0,score:0,parent:null,point:from});
 for(let count=0;queue.length&&count<24000;count++){
  const node=queue.pop();
  if(best.get(key(node.x,node.z))!==node)continue;
  if(Math.abs(node.x-tx)<=1&&Math.abs(node.z-tz)<=1&&clearSegment(node.point,to,scene)){
   const raw=[to];let cursor=node;
   while(cursor){raw.push(cursor.point);cursor=cursor.parent;}
   raw.reverse();
   const simplified=[raw[0]];
   for(let i=1;i<raw.length;){
    let j=raw.length-1;
    while(j>i&&!clearSegment(simplified.at(-1),raw[j],scene))j--;
    simplified.push(raw[j]);i=j+1;
   }
   return simplified;
  }
  for(const [dx,dz] of [[0,1],[1,0],[0,-1],[-1,0],[1,1],[1,-1],[-1,1],[-1,-1]]){
   const x=node.x+dx,z=node.z+dz;
   const cost=node.cost+Math.hypot(dx,dz);
   if((best.get(key(x,z))?.cost??Infinity)<=cost)continue;
   const point={x:x*cell,z:z*cell};
   if(blocked(point.x,point.z,scene,.70)||!clearSegment(node.point,point,scene))continue;
   insert({x,z,cost,score:cost+Math.hypot(x-tx,z-tz),parent:node,point});
  }
 }
 return [];
}

export function walkController(){
 const player={x:0,z:0,y:eyeHeight,yaw:0,pitch:0,fov:69};
 const keys=new Set();
 let targetYaw=0,targetPitch=0,forwardSpeed=0,sideSpeed=0;
 const stop=()=>{keys.clear();forwardSpeed=sideSpeed=0;targetYaw=player.yaw;targetPitch=player.pitch;};
 const active=()=>keys.size>0||Math.hypot(forwardSpeed,sideSpeed)>.025||
  Math.abs(targetYaw-player.yaw)+Math.abs(targetPitch-player.pitch)>.0002;
 function view(dt,immediate){
  const blend=immediate?1:1-Math.exp(-dt/.034);
  player.yaw+=(targetYaw-player.yaw)*blend;
  player.pitch+=(targetPitch-player.pitch)*blend;
  if(Math.abs(targetYaw-player.yaw)<.00012)player.yaw=targetYaw;
  if(Math.abs(targetPitch-player.pitch)<.00012)player.pitch=targetPitch;
 }
 return {player,keys,stop,active,spawn(point,yaw,scene=null,pitch=0){
  const {x,z}=point;
  Object.assign(player,{x,z,y:eyeHeight+(scene?.floorHeight?.(x,z)??0),yaw,pitch});
  stop();
 },look(x,y,sensitivity){
  targetYaw+=x*sensitivity;
  targetPitch=clamp(targetPitch-y*sensitivity,-1.38,1.38);
 },advance(dt,scene,speed,immediate=false){
  view(dt,immediate);
  const forward=Number(keys.has('KeyW'))-Number(keys.has('KeyS'));
  const right=Number(keys.has('KeyD'))-Number(keys.has('KeyA'));
  const sprint=keys.has('ShiftLeft')||keys.has('ShiftRight');
  const goal=speed*(sprint?1.65:1)/Math.max(1,Math.hypot(forward,right));
  const mix=immediate?1:1-Math.exp(-dt/(forward||right ? .096 : .075));
  forwardSpeed+=(forward*goal-forwardSpeed)*mix;
  sideSpeed+=(right*goal-sideSpeed)*mix;
  if(!forward&&Math.abs(forwardSpeed)<.025)forwardSpeed=0;
  if(!right&&Math.abs(sideSpeed)<.025)sideSpeed=0;
  if(!forwardSpeed&&!sideSpeed)return active();
  const s=Math.sin(player.yaw),c=Math.cos(player.yaw);
  stepWalk(player,(s*forwardSpeed-c*sideSpeed)*dt,(c*forwardSpeed+s*sideSpeed)*dt,scene);
  return true;
 }};
}
