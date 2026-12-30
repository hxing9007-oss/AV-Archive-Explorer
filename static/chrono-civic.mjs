import {mesh} from './chrono-architecture.mjs?v=8.59.29';
import {facing} from './chrono-walk.mjs';

// Metre-scale studio geometry. The shared renderer expects a normalized instance.
// Facing east, the gallery opens onto the promenade and the reflecting court.
const span=44,bronze=6,limestone=7,glazing=8,water=9;
function studio(){
 const model=mesh();
 const face=(a,b,c,d,m,uv)=>model.quad(...[a,b,c,d].map(p=>p.map(v=>v/span)),m,uv);
 function beam(a,b,width,height,m){
  const v=b.map((n,i)=>n-a[i]),len=Math.hypot(...v);
  const horizontal=Math.hypot(v[0],v[2]);
  const side=horizontal?[v[2]/horizontal,0,-v[0]/horizontal]:[1,0,0];
  const up=[side[1]*v[2]-side[2]*v[1],side[2]*v[0]-side[0]*v[2],side[0]*v[1]-side[1]*v[0]].map(n=>n/len);
  const ring=p=>[[-1,-1],[-1,1],[1,1],[1,-1]].map(([s,t])=>
   p.map((n,i)=>n+s*side[i]*width/2+t*up[i]*height/2));
  const l=ring(a),r=ring(b);
  for(let i=0;i<4;i++){const j=(i+1)%4;face(l[i],r[i],r[j],l[j],m);}
  face(...l,m);face(...r.reverse(),m);
 }
 return {face,beam,asset:()=>({data:model.data,stride:9})};
}
function gallery(){
 const {face,beam,asset}=studio();
 // Lofted ceramic roof: a high north lantern falls towards a deep, bowed portico.
 const profile=(z,u)=>{
  const t=(z+18)/36,arch=Math.sin(Math.PI*t);
  return [-10+u*(17+4*arch),8.6+5.8*(1-t)**2+2.9*Math.sin(u*2.8+t*2.2)+2.4*u*u,z];
 };
 const below=(p,h)=>[p[0],p[1]-h,p[2]];
 for(let i=0;i<36;i++){
  const z=i-18;
  for(let j=0;j<8;j++){
   const a=profile(z,j/8),b=profile(z+1,j/8),c=profile(z+1,(j+1)/8),d=profile(z,(j+1)/8);
   face(a,b,c,d,limestone);
   face(below(d,.58),below(c,.58),below(b,.58),below(a,.58),bronze);
   if(i===0||i===35){const [p,q]=i===0?[a,d]:[c,b];face(p,q,below(q,.58),below(p,.58),limestone);}
   if(j===7||j===0){const [p,q]=j===7?[d,c]:[b,a];face(p,q,below(q,.58),below(p,.58),limestone);}
   if(i%2===0)beam(below(a,.68),below(d,.68),.095,.22,bronze);
  }
 }
 // Individual curved bays, framing at two levels, and a recessed entrance pocket.
 const path=[];
 for(let z=-16;z<=16;z+=2){
  const x=3.65+1.05*Math.cos(z/16*Math.PI)-((z>=-2&&z<=2)?2.5:0);
  path.push([x,z]);
 }
 path.push([-8.4,16],[-8.4,-16],path[0]);
 for(let i=1;i<path.length;i++){
  const [x,z]=path[i-1],[xx,zz]=path[i];
  const top=(s)=>Math.min(profile(s,.61)[1],profile(s,.80)[1])-1.1;
  const a=[x,.18,z],b=[xx,.18,zz],c=[xx,top(zz),zz],d=[x,top(z),z];
  face(a,d,c,b,glazing,[[i,0],[i,2],[i+1,2],[i+1,0]]);
  beam(a,d,.13,.17,bronze);beam([x,3.12,z],[xx,3.12,zz],.12,.15,bronze);
  beam(d,c,.22,.29,bronze);
 }
 for(const z of [-13,-6,6,13]){
  const foot=[6.45,.18,z];
  for(const s of [-1,1]){
   const roof=profile(z+1.65*s,.89);
   beam(foot,below(roof,.69),.32,.42,bronze);
  }
 }
 // Portal reveal, transom, paired doors and handles all sit ahead of the glazing.
 const entrance=2.36;
 for(const z of [-1.65,0,1.65])beam([entrance,.20,z],[entrance,3.12,z],.10,.13,bronze);
 beam([entrance,3.12,-1.76],[entrance,3.12,1.76],.21,.16,bronze);
 for(const z of [-.18,.18])beam([entrance+.10,.94,z],[entrance+.10,1.65,z],.07,.08,bronze);
 return asset();
}
function orbit(){
 const {face,asset}=studio();
 // A folded, half-twisted bronze band, with its cut edge visible from the court.
 const at=(a,s,d)=>{
  const r=3.35+s*.80*Math.cos(a/2)+d*.105*Math.sin(a/2);
  return [Math.cos(a)*r,4.17+Math.sin(a)*r,1.25*Math.cos(a)+s*.80*Math.sin(a/2)-d*.105*Math.cos(a/2)];
 };
 for(let i=0;i<80;i++){
  const a=i*Math.PI/40,b=(i+1)*Math.PI/40;
  for(const sign of [-1,1]){
   face(at(a,-1,sign),at(a,1,sign),at(b,1,sign),at(b,-1,sign),bronze);
   face(at(a,sign,-1),at(a,sign,1),at(b,sign,1),at(b,sign,-1),limestone);
  }
 }
 return asset();
}
function courtyardTree(){
 const {face,beam,asset}=studio();
 let seed=3491;
 const next=()=>((seed=Math.imul(1664525,seed)+1013904223>>>0)/4294967296);
 const stem=[.11,2.45,.07];
 beam([0,0,0],stem,.24,.20,10);
 for(let arm=0;arm<9;arm++){
  const angle=arm*2.39996,r=1.1+next()*1.2;
  const tip=[r*Math.cos(angle),3.3+next()*1.8,r*Math.sin(angle)];
  beam(stem,tip,.095,.11,10);
  for(let twig=0;twig<4;twig++){
   const sub=angle+(next()-.5)*2.8;
   const end=[tip[0]+Math.cos(sub)*.88,tip[1]+.7+next()*.8,tip[2]+Math.sin(sub)*.88];
   beam(tip,end,.043,.05,10);
   for(let leaf=0;leaf<26;leaf++){
    const a=next()*Math.PI*2,rad=Math.sqrt(next())*.97;
    const x=end[0]+rad*Math.cos(a),z=end[2]+rad*Math.sin(a),y=end[1]+(1-rad)*.72+next()*.40;
    const dx=Math.cos(a)*.36,dz=Math.sin(a)*.36;
    face([x-dx,y,z-dz],[x-dz*.55,y+.13,z+dx*.55],[x+dx,y+.06,z+dz],[x+dz*.55,y-.11,z-dx*.55],11+next()*.86);
   }
  }
 }
 return asset();
}
export function civicMeshes(){
 const basin=studio();
 basin.face([-4,0,-9],[-4,0,9],[4,0,9],[4,0,-9],water);
 return {'civic-gallery':gallery(),'civic-orbit':orbit(),'civic-water':basin.asset(),'civic-tree':courtyardTree()};
}
export function civicCourt({parts,walk,part}){
 const stone=[.46,.46,.425],bronzed=[.49,.38,.26],basalt=[.19,.24,.25];
 const add=(...args)=>parts.push(part(...args));
 const solid=(x,z,width,depth)=>walk.solids.push({x,z,width,depth});
 const slab=(x,y,z,w,h,d,color,material=-4)=>add('box',x,y,z,w,h,d,color,material);
 slab(-2,.039,53,64,.09,48,stone);
 slab(-22,.13,53,20,.12,37,basalt);
 add('civic-gallery',-22,.24,53,span,span,span,[.29,.38,.38]);
 solid(-26.8,53,7.2,32.2);
 for(let z=-15;z<=15;z+=2){
  const x=3.65+1.05*Math.cos(z/16*Math.PI)-(Math.abs(z)<2?2.5:0);
  solid(-22+(x-1.2)/2,53+z,x+1.2,2);
 }
 add('contact',-19,.273,52,26,.01,42,[.034,.043,.046],-7);
 for(const z of [40,47,59,66])solid(-15.55,z,.56,.56);
 // A real curb and separate service carriageway along the east edge of the square.
 slab(24,.14,53,7,.045,47,basalt,-3);
 for(const x of [20.3,27.7])slab(x,.14,53,.32,.14,47,stone);
 for(let z=34;z<75;z+=6)slab(24,.188,z,.10,.015,2.2,stone,0);
 slab(9,.14,48,8.65,.27,18.65,basalt);
 add('civic-water',9,.415,48,span,span,span,[.18,.32,.32]);
 add('civic-orbit',9,.46,48,span,span,span,bronzed,0,-.48);
 solid(9,48,8.65,18.65);
 for(const z of [36.8,60.3,69.3]){
  for(const x of [10.2,13.8])slab(x,.14,z,.24,.38,.92,basalt);
  for(let slat=0;slat<7;slat++)slab(12,.52,z+(slat-3)*.18,5.9,.10,.15,bronzed,-6);
  solid(12,z,5.9,1.36);
 }
 for(const [x,z,turn] of [[-7,70,.4],[-7,35,1.2],[17,36,2.4],[17,70,3.2]]){
  slab(x,.13,z,3.7,.12,3.7,basalt);
  add('contact',x+1.3,.26,z-.9,7.2,.01,5.8,[.075,.09,.07],-7,.46);
  add('civic-tree',x,.25,z,span,span,span,[.23,.32,.23],0,turn);
  solid(x,z,.38,.38);
 }
 const view=(id,name,x,z,lx,lz,pitch)=>({id,name,x,z,heading:facing({x,z},{x:lx,z:lz}),pitch});
 return [view('civic-street','折庭 · 林荫主街',1,74,-13,48,.14),
  view('civic-square','折庭 · 镜池广场',18,60,-16,44,.14),
  view('civic-portal','折庭 · 艺术馆檐廊',-11,62,-18,49,.18)];
}
