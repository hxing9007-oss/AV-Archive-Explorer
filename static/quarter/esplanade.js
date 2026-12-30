import * as T from './three.module.min.js';

// Pedestrian forecourts in the existing setbacks. The planting schedule is
// fixed in metres, independent of tenant count, map order and camera angle.
export const beds=[
 // West winter garden, breaks for the lobby and the cross street.
 [-17,7.3,8.2,2.6],[-17,33.1,9.4,3.2],[-17.6,40.2,7.3,2.2],
 // East end of the footway beyond the crossings.
 [23.85,11.4,2.42,4.1],[23.85,36,2.42,4.1],
 // Recessed flanks of the main exhibition hall.
 [-34,-58,8.6,3.5],[34,-58,8.6,3.5],
 // Twin walks to the bridge and flanking wings of the north hall.
 [-10.57,11.67,2.17,3.41],[-11.46,26.42,2.24,3.53],
 [-13.39,46.15,7.22,1.71],[10.86,46.12,4.94,1.59],
 [26.54,6.09,1.91,6.18],[25.49,40.3,1.85,5.14],
 ...[-1,1].flatMap(s=>[[s*14.67,-43.61,5.57,2.58],[s*24.26,-53.86,7.8,2.55],
  [s*30.8,-64.72,3.44,8.69],[s*41.14,-52.74,8.61,2.28],
  [s*56.47,44.42,7.76,2.34],[s*55.28,11.51,5.16,1.86]]),
 // North side of the outer promenades.
 ...[-1,1].flatMap(s=>[[60*s,-18,6.2,9.4],[60*s,-33,6.2,10.5],
  [60*s,39,6.2,7.2],[40*s,s<0?52.36:55,8.74,2.57]])
];

export function esplanade(f,green,world,tree,post,pink){
 const {trim,instance,rim,shell}=f;
 const curb=f.finish(0xc1b69d,.83,.03),iron=f.finish(0x454852,.61,.54);
 const loam=f.std(0x35452f,.97),teak=f.finish(0xb07849,.85,.09);
 const led=new T.MeshBasicMaterial({color:new T.Color(2.6,1.23,.41)});
 const shade=new T.Color(.29,.47,.29);
 for(const [id,[x,z,w,d]] of beds.entries()){
  world.solids.push({x,z,width:w+.18,depth:d+.18});
  if(f.promenade?.seats&&(id===3||id===4))continue;
  const edge=rim(w,d,Math.min(w,d)*.435,.97);
  for(const [mat,y,h,o] of [[iron,.13,.24,0],[led,.37,.038,.014],[curb,.41,.19,.09],[loam,.59,.055,-.16]]){
   shell(mat,x,z,edge,y,h,o,mat===loam||mat===curb);
  }
  const long=w>d,extent=long?w:d;
  const pos=(u,v)=>long?[x+u,z+v]:[x+v,z+u];
  const n=Math.ceil(extent*9);
  for(let j=0;j<n;j++){
   const a=2.4*j+id,l=(j/n-.5)*(extent-1.4);
   const [u,v]=pos(l,.46*Math.cos(a));
   instance(green.spray,j%7===0?pink:green.leaf,u,.84+.17*Math.cos(j*.71),v,
    1.45,1.07,1,new T.Quaternion().setFromEuler(new T.Euler(.62+j%4*.46,a,.47,'YXZ')),shade);
  }
  for(const side of [-1,1]){
   const [u,v]=pos(side*(extent*.5-.62),0);
   post(u,v,1.32);
  }
  if(extent>6){
   const [u,v]=pos(-extent*.264,0);
   tree(u,v,5.1+id%3*.61,id%3!==2);
   const [i,k]=pos(extent*.238,0);
   tree(i,k,4.73+id%2*.69,id%3===2);
  }
  if(extent>5.28&&extent<=6)tree(x,z,4.68,id%2===1);
  // Flush timber perch incorporated into the coping, without blocking paths.
  const seat=Math.min(w,d)/2;
  for(let j=0;j<6;j++){
   const [u,v]=pos(0,seat-.54+.097*j);
   trim(teak,u,.652,v,Math.min(3,extent-2),.087,.083,long?0:Math.PI/2);
  }
 }

 // The plaza paths point towards the fountain. Shallow stone aprons break
 // up the broad paving; the bridge and all crossing approaches remain clear.
 for(const s of [-1,1]){
  for(const z of [-42,-4]){
   for(const i of [-1,1]){
    trim(iron,19*s,.169,z+1.59*i,9.8,.026,.14);
    for(let k=0;k<8;k++)trim(curb,s*(14.86+1.17*k),.17,z+i*1.37,.92,.027,.19);
   }
  }
  for(let j=0;j<7;j++){
   const v=-41+5.8*j;
   trim(iron,s*53,.152,v,.18,.034,5.78);
   trim(curb,s*53.21,.151,v,.19,.033,5.78);
  }
 }
}
