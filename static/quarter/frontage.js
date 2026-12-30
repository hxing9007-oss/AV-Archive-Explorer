import * as T from './three.module.min.js';

// Finish profiles use negative material codes in the existing sector mesh.
// No new material per tenant or per storey.
const shell=new T.Color(0xd5c6ad),bronze=new T.Color(0xb89263),
 slate=new T.Color(0x38465a),glass=new T.Color(0x43586f),
 garden=new T.Color(0x355d45),light=new T.Color(0xffcd8d);
export function frontage(l,band){
 const {slot,w,d,style,zone}=l;
 const hand=slot%2?1:-1;
 const solid=(a,b,y,h,m,code=-1)=>band(a,b,y,h,code,code,m);
 const lamp=(a,y,h)=>solid(a,a,y,y+h,light,-2);
 function blade(x,z,angle,r,depth,base,top,m,fluted){
  const c=Math.cos(angle),s=Math.sin(angle);
  const pos=(u,v)=>[x+c*u-s*v,z+s*u+c*v];
  const section=[pos(r,0),pos(r*.73,depth),pos(-r*.73,depth),pos(-r,0)];
  solid(section,section,base,top,m);
  solid(section,section.map(()=>pos(0,depth*.4)),top,top,m);
  if(fluted){
   const bevel=[pos(.042,depth+.013),pos(-.042,depth+.013),pos(0,depth)];
   solid(bevel,bevel,base+.24,top-.12,light,-2);
  }
 }
 function podium(){
  if(zone>2)return;
  // Deep shop reveals on both the main street and the rear pedestrian walk.
  for(const dir of [-1,1]){
   const a=dir>0?0:Math.PI;
   const span=w*.5-[1.88,1.27,6.4,3.23][style];
   const count=Math.max(1,Math.round(span/2.88));
   for(let j=-count;j<=count;j++){
    if(j===0)continue;
    const u=j*span/count;
    blade(u,dir*(d*.5-.6),a,.23,.7,.17,4.52,style===0?shell:bronze,j%2!==0);
   }
  }
 }
 function tier(wall,lip,y,top,step,shift,level,count){
  if(zone>3)return;
  const mid=style===2?bronze:slate;
  solid(wall,lip,top-.32,top-.26,mid);
  solid(lip,lip,top-.26,top-.116,mid);
  if(level===0||style===2)lamp(lip,top-.116,.116);
  else solid(lip,lip,top-.116,top,mid);
  if(style===2){
   // Rounded galleries with a solid sill and recessed spandrel.
   for(let i=1;i<count;i+=zone===1?1:2){
    const h=y+i*3.36;
    solid(wall,lip,h-.24,h-.17,slate);
    solid(lip,lip,h-.17,h+.15,shell);
    solid(lip,wall,h+.15,h+.18,bronze);
   }
   return;
  }
  if(style===3){
   if(level===0||zone>2)return;
   const hedge=lip.map(([u,v])=>[shift+(u-shift)*1.058,v*1.058]);
   solid(hedge,hedge,y+.015,y+.52,garden,-3);
   solid(hedge,wall,y+.52,y+.53,garden,-3);
   return;
  }
  const extent=w*.5-step,back=d*.5-step;
  for(let j=0;j<4;j++){
   const a=j*Math.PI/2;
   const span=(j%2?back:extent)-(style===0?1.58:.94);
   const b=(j%2?extent:back)-.09;
   const n=style===0?Math.max(2,Math.round(span/1.78)):2;
   for(let k=-n;k<=n;k++){
    if(style===1&&k===0)continue;
    const u=span*k/n;
    blade(shift+Math.cos(a)*u-Math.sin(a)*b,Math.sin(a)*u+Math.cos(a)*b,
     a,style===0?.36:.19,style===0?.48:.38,y,top+.41,style===0?shell:bronze,
     Math.abs(k)===n&&zone<3);
   }
  }
 }
 function roof(last,y,ring){
  // The outer edge of each roof is a continuous folded profile. Flat caps
  // and the radiused gallery have separate maintenance and daylight decks.
  const edge=last.map(([x,z])=>[x*.966,z*.966]);
  solid(last,edge,y,y+.068,bronze);
  solid(edge,edge,y+.068,y-.03,slate);
  if(style!==1&&style!==2)return false;
  const base=ring(style===1?3.76:3.17,style===1?.86:0);
  solid(edge,base,y-.03,y-.03,slate);
  if(style===1){
   const lo=base.map(([x,z])=>[x-.54,z]);
   const cut=base.map(([x,z])=>y+1.45+(x*hand/w+.45)*(zone===1?4.2:7.6));
   // band() accepts per-vertex heights for sloping glass and coping.
   band(base,lo,y-.03,cut,2,3.73,glass);
   solid(lo,lo,cut,cut.map(h=>h+.26),shell);
   solid(lo,lo,cut.map(h=>h+.26),cut.map(h=>h+.36),light,-2);
   const rise=zone===1?4.2:7.6;
   const plane=u=>y+1.81+((u+.54)*hand/w+.45)*rise;
   solid(lo,lo.map(()=>[.32,0]),cut.map(h=>h+.36),plane(.32),slate);
   if(zone===1){
    // Folded standing seams follow the slope; avoid coplanar trim.
    for(let i=-3;i<=3;i++){
     const u=.32+i*(w-9.6)/7,v=d*.5-4.62;
     const strip=[[u+.06,v],[u-.06,v],[u-.06,-v],[u+.06,-v]];
     solid(strip,strip.map(()=>[u,0]),strip.map(([x])=>plane(x)+.052),plane(u)+.052,bronze);
    }
   }
  }else{
   const cap=ring(3.64,0),hub=ring(5.32,0);
   solid(base,base,y-.03,y+.44,shell);
   band(base,cap,y+.44,y+2.21,1,1.77,glass);
   lamp(cap,y+2.21,.1);
   solid(cap,hub,y+2.31,y+2.73,bronze);
   solid(hub,hub.map(()=>[0,0]),y+2.73,y+2.73,slate);
  }
  return true;
 }
 return {podium,tier,roof};
}
