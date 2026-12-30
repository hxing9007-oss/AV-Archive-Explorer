import {clamp} from './chrono-model.mjs';

const home={x:0,z:0,yaw:.83,pitch:.51,distance:696,look:25};
export function cameraController(reduced){
 const current={...home},goal={...home};
 const views={
  overview:home,
  civic:{x:-7,z:52,yaw:.76,pitch:.49,distance:86,look:3},
  high:{...home,pitch:1.28,distance:810},
  street:{...home,x:27,z:71,pitch:.22,distance:153,look:21},
  core:{...home,pitch:.39,distance:237,look:39},
  room:{x:0,z:-19,yaw:0,pitch:.29,distance:124,look:19}
 };
 function normalize(){
  goal.x=clamp(goal.x,-490,490);goal.z=clamp(goal.z,-490,490);
  goal.pitch=clamp(goal.pitch,.18,1.41);goal.distance=clamp(goal.distance,47,1350);
  goal.look=clamp(goal.look,0,130);
  if(reduced.matches)Object.assign(current,goal);
 }
 return {current,goal,views,move(frame){
  for(const key of Object.keys(home))if(Number.isFinite(frame[key]))goal[key]=frame[key];
  normalize();
 },preset(name){Object.assign(goal,views[name]||home);normalize();},
 focus(point,building=false){
  Object.assign(goal,{x:point.x,z:point.z,distance:building?94:218,pitch:building?.48:.56,
   look:building?Math.min(point.height*.40,42):12});normalize();
 },advance(factor){
  let changed=false;
  for(const key of Object.keys(home)){
   const difference=goal[key]-current[key];
   if(Math.abs(difference)>.001){current[key]+=difference*factor;changed=true;}
   else current[key]=goal[key];
  }
  return changed;
 },rotate(x,y){goal.yaw-=x*.007;goal.pitch+=y*.006;normalize();},
 pan(x,y){
  const rate=goal.distance*.0017;
  goal.x-=x*Math.cos(goal.yaw)*rate+y*Math.sin(goal.yaw)*rate;
  goal.z+=x*Math.sin(goal.yaw)*rate-y*Math.cos(goal.yaw)*rate;normalize();
 },zoom(scale){goal.distance*=scale;normalize();}};
}
