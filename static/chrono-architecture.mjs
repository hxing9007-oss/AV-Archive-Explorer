// Original modular meshes authored for Chrono City. Coordinates are normalized
// to the existing building plots so history, picking and entrances stay stable.
const glass=1,metal=2,stone=3,screen=4,compactGlass=5;
const mixes=(a,b,t)=>a.map((n,i)=>n+(b[i]-n)*t);
const inset=(p,center,ratio)=>[center[0]+(p[0]-center[0])*ratio,p[1],center[1]+(p[2]-center[1])*ratio];
const point=(x,z,y)=>[x,y,z];
export function mesh(){
 const data=[];
 function quad(a,b,c,d,surface,uv=[[0,0],[0,1],[1,1],[1,0]]){
  const u=b.map((n,i)=>n-a[i]),v=c.map((n,i)=>n-a[i]);
  const axis=[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]];
  const length=Math.hypot(...axis);
  if(length<1e-9)return;
  const normal=axis.map(n=>n/length),points=[a,b,c,d];
  for(const i of [0,1,2,0,2,3])data.push(...points[i],...normal,surface,...uv[i]);
 }
 return {data,quad};
}
const bevel=(x,z,cut)=>[
 [-x+cut,-z],[x-cut,-z],[x,-z+cut],[x,z-cut],
 [x-cut,z],[-x+cut,z],[-x,z-cut],[-x,-z+cut]
];
const ellipse=(x,z,count=14,skew=0)=>Array.from({length:count},(_,i)=>{
 const a=(i+.5)*2*Math.PI/count;
 return [x*Math.cos(a)+Math.sin(a)*skew,z*Math.sin(a)];
});
const bar=(x,z)=>bevel(x,z,Math.min(x,z)*.22);
const slice=(y,size,shiftX=0,shiftZ=0)=>({y,size,shiftX,shiftZ});

function floors(model,outline,profile,detailed){
 for(let k=1;k<profile.length;k++){
  const a=profile[k-1],b=profile[k];
  const floorCount=Math.max(1,Math.round((b.y-a.y)*model.stories));
  const detailedBays=detailed&&b.skin===glass;
  for(let edge=0;edge<outline.length;edge++){
   const [ex,ez]=outline[edge],[fx,fz]=outline[(edge+1)%outline.length];
   const width=Math.hypot(ex-fx,ez-fz);
   const p=(t,h)=>point(
    (ex+(fx-ex)*t)*(a.size+(b.size-a.size)*h)+a.shiftX+(b.shiftX-a.shiftX)*h,
    (ez+(fz-ez)*t)*(a.size+(b.size-a.size)*h)+a.shiftZ+(b.shiftZ-a.shiftZ)*h,
    a.y+(b.y-a.y)*h
   );
   const bays=Math.max(1,Math.round(width*model.bays));
   if(!detailedBays){
    model.quad(p(0,0),p(0,1),p(1,1),p(1,0),b.skin===glass?compactGlass:b.skin,
     [[0,0],[0,floorCount],[bays,floorCount],[bays,0]]);
    continue;
   }
   // Physical recesses and chamfered frame edges surround every independent pane.
   function patch(t0,t1,h0,h1,surface){
    model.quad(p(t0,h0),p(t0,h1),p(t1,h1),p(t1,h0),surface);
   }
   for(let floor=0;floor<floorCount;floor++){
    const bottom=floor/floorCount,top=(floor+1)/floorCount;
    const sill=bottom+.12/floorCount,head=top-.07/floorCount;
    patch(0,1,bottom,sill,floor%5===4?screen:metal);
    patch(0,1,head,top,metal);
    for(let bay=0;bay<bays;bay++){
     const l=bay/bays,r=(bay+1)/bays;
     const left=l+.044/bays,right=r-.044/bays;
     patch(l,left,sill,head,metal);
     patch(right,r,sill,head,metal);
     const a0=p(left,sill),b0=p(left,head),c0=p(right,head),d0=p(right,sill);
     const center=[(a.shiftX+b.shiftX)/2,(a.shiftZ+b.shiftZ)/2];
     const [a1,b1,c1,d1]=[a0,b0,c0,d0].map(v=>inset(v,center,.984));
     model.quad(a0,b0,b1,a1,metal);model.quad(d1,c1,c0,d0,metal);
     model.quad(a0,a1,d1,d0,metal);model.quad(b1,b0,c0,c1,metal);
     model.quad(a1,b1,c1,d1,glass,[[bay,floor],[bay,floor+1],[bay+1,floor+1],[bay+1,floor]]);
    }
   }
  }
 }
 const end=profile.at(-1);
 const middle=point(end.shiftX,end.shiftZ,end.y);
 for(let i=0;i<outline.length;i++){
  const at=([x,z])=>point(x*end.size+end.shiftX,z*end.size+end.shiftZ,end.y);
  model.quad(middle,at(outline[(i+1)%outline.length]),at(outline[i]),middle,screen);
 }
}
const shell=(model,shape,detailed,sections)=>floors(model,shape,
 sections.map(([y,w,x=0,z=0,skin=glass])=>({...slice(y,w,x,z),skin})),detailed);
function podium(model,shape,depth,detailed){
 shell(model,shape,detailed,[[0,1.025],[.016,1.025,0,0,stone],[depth*.79,1],
  [depth*.89,1.04,0,0,metal],[depth,1.04,0,0,metal],[depth+.006,.94,0,0,stone]]);
}
function crown(model,shape,y,size,x=0,z=0){
 shell(model,shape,false,[[y,size,x,z],[y+.024,size,x,z,screen],
  [y+.032,size*.86,x,z,metal],[y+.041,size*.86,x,z,screen]]);
}
function bridge(model,y,a,b){
 const shape=bar(Math.abs(b-a)/2,.128),center=(a+b)/2;
 shell(model,shape,false,[[y,1,center],[y+.012,1,center,0,metal],
  [y+.062,1,center,0,compactGlass],[y+.072,1,center,0,metal]]);
}

const designs={
 needle(model,detailed){
  const outline=bevel(.54,.43,.14);
  podium(model,bevel(.69,.56,.18),.125,detailed);
  shell(model,outline,detailed,[[.12,1],[.39,1],[.413,.91,0,0,metal],
   [.73,.91],[.78,.76,.055],[.92,.69,.08],[.967,.56,.109,0,metal]]);
  crown(model,outline,.966,.58,.109);
  shell(model,bar(.026,.028),false,[[1,.85,.12],[1.16,.24,.12,0,metal]]);
 },
 exchange(model,detailed){
  const oval=ellipse(.68,.54,16,.115);
  podium(model,oval,.15,detailed);
  shell(model,oval,detailed,[[.15,.82],[.22,.97,.025],[.48,1,.045],[.66,.86,.08],
   [.72,.76,.10,0,metal],[.757,.40,.14,0,metal]]);
  const atrium=ellipse(.28,.24,12);
  shell(model,atrium,detailed,[[.55,1,.076],[.80,1,.11],[.88,.82,.13],[.925,.67,.12,0,metal]]);
  crown(model,atrium,.925,.67,.12);
 },
 ensemble(model,detailed){
  podium(model,bevel(.71,.53,.105),.133,detailed);
  const A=bevel(.29,.36,.074),B=bevel(.27,.32,.053);
  shell(model,A,detailed,[[.128,1,-.35,-.07],[.69,1,-.35,-.07],
   [.73,.88,-.35,-.07,metal],[.91,.78,-.35,-.07]]);
  shell(model,B,detailed,[[.128,1,.34,.06],[.47,1,.34,.06],[.63,.83,.34,.06]]);
  bridge(model,.42,-.35,.34);bridge(model,.22,-.34,.34);
  crown(model,A,.909,.8,-.35,-.07);crown(model,B,.629,.85,.34,.06);
 },
 beacon(model,detailed){
  const shape=ellipse(.58,.54,12);
  podium(model,bevel(.66,.58,.18),.134,detailed);
  shell(model,shape,detailed,[[.13,1],[.28,.83],[.55,.68],[.72,.81],
   [.755,.98,0,0,metal],[.885,.91],[.92,1.04,0,0,metal],[.99,.59,0,0,screen]]);
  for(const offset of [-.32,.32])shell(model,bar(.035,.15),false,[
   [.13,1,offset],[.69,1,offset*1.08,0,metal],[1.01,.7,offset*.72,0,metal],[1.075,.36,offset*.70,0,metal]
  ]);
 },
 gallery(model,detailed){
  const shape=bevel(.71,.535,.21);
  podium(model,shape,.24,detailed);
  shell(model,shape,detailed,[[.24,1],[.30,1],[.37,.92,.018],[.41,.95,.018,0,metal],
   [.47,.81,.045,0,metal],[.56,.74,.045]]);
  const monitor=bevel(.40,.28,.11);
  shell(model,monitor,detailed,[[.53,1,-.10],[.66,1,-.10],[.701,.85,-.12,0,metal]]);
  crown(model,monitor,.70,.85,-.12);
 },
 terrace(model,detailed){
  const shape=bevel(.69,.51,.12);
  podium(model,shape,.14,detailed);
  shell(model,shape,detailed,[[.14,.91],[.32,.91],[.337,.94,0,0,metal],[.355,.76,-.09,0,stone],
   [.52,.76,-.09],[.537,.78,-.09,0,metal],[.558,.58,-.20,0,stone],
   [.718,.58,-.20],[.75,.61,-.20,0,metal],[.773,.39,-.27,0,stone],[.91,.39,-.27]]);
  crown(model,shape,.91,.41,-.27);
 }
};
export const buildingDesigns=Object.freeze(Object.keys(designs));
export function architectureMeshes(){
 const groups={};
 for(const [id,design] of Object.entries(designs)){
  for(const detail of [false,true]){
   const model={...mesh(),stories:id==='gallery'?14:24,bays:5.8};
   design(model,detail);
   groups['building-'+id+(detail?'-near':'')]={data:model.data,stride:9};
  }
 }
 return groups;
}
