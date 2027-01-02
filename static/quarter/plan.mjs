// The lot number is permanent. Ring capacity never depends on population.
export const first=105,pitch=72,sector=Math.PI/4;
const core=[
 [0,-70,49,23,0,0,-55],[-41,-23,42,26,Math.PI/2,-25,-26],
 [-40,26,41,22,Math.PI/2,-14.5,29.5],[39,-23,40,22,-Math.PI/2,17,-22.4],
 [39,22,45,24,-Math.PI/2,23,20]
];
export function site(city,slot){
 const lot=city?.lots[slot];
 return lot?[lot.x,lot.z]:core[slot].slice(0,2);
}
// Measure in the building's own axes. The doorway follows the tenant,
// including an existing library with a different persistent lot assignment.
export function atS1Door(lot,pos){
 if(lot?.tenant?.interior!=='s1')return false;
 const x=pos.x-lot.x,z=pos.z-lot.z,c=Math.cos(lot.yaw),s=Math.sin(lot.yaw);
 const depth=x*s+z*c-lot.d*.5;
 return Math.abs(x*c-z*s)<3.65&&depth>=-1&&depth<=7;
}
export function plan(data){
 const lots=[],roads=[],rings=[];
 const tenants=new Map(data.items.map(t=>[t.slot,t]));
 for(const [slot,[x,z,w,d,yaw,px,pz]] of core.entries()){
  lots.push({slot,x,z,w,d,yaw,px,pz,zone:0,tenant:tenants.get(slot)});
 }
 const last=Math.max(4,...tenants.keys());
 for(let zone=1;lots.length<=last;zone++){
  const radius=first+(zone-1)*pitch;
  rings.push(radius);
  for(const dir of [-1,1]){
   const r=radius+dir*20;
   const n=Math.max(1,Math.floor((r*sector-16)/28))+(dir>0&&zone<=2?1:0);
   for(let i=0;i<8;i++)for(let j=0;j<n;j++){
    const a=i*sector+11/r+(sector-22/r)*(j+.5)/n;
    const x=r*Math.sin(a),z=r*Math.cos(a);
    if(r<first&&Math.abs(x)<38&&z<0)continue;
    const slot=lots.length,t=tenants.get(slot);
    const yaw=a+(dir===1?Math.PI:0);
    const weight=Math.min(1,Math.log1p(t?.count||0)/5);
    const w=17+6*weight,d=16+4*weight;
    const view=radius-dir*2;
    const px=view*Math.sin(a),pz=view*Math.cos(a);
    const floors=3+Math.round(10*weight)+(slot*17%3);
    lots.push({slot,tenant:t,x,z,px,pz,yaw,w,d,zone,floors,style:(zone+Math.floor(i/2)+j)%4});
   }
  }
 }
 const outer=rings.at(-1)||first;
 for(let i=0;i<8&&rings.length;i++){
  const end=i%2?Math.SQRT2*49:first;
  if(outer>end)roads.push([Math.sin(i*sector)*end,Math.cos(i*sector)*end,
    Math.sin(i*sector)*outer,Math.cos(i*sector)*outer]);
 }
 // Split before each sculpture. The same curved routes drive the map and asphalt.
 const links=[];
 for(const side of [-1,1])for(const sign of [-1,1]){
  const path=[];
  const z=sign<0?-48:49.7;
  for(let i=0;i<=14;i++){
   const a=i*Math.PI/28;
   path.push([side*(8.12-3.64*Math.cos(a)),z-sign*3.64*(1-Math.sin(a))]);
  }
  path.push([side*45,z],[side*49,sign*49]);links.push(path);
 }
 return {links,lots:lots.filter(l=>!l.zone||l.tenant),roads,rings,outer,limit:outer+39,unmatched:data.unmatched};
}
