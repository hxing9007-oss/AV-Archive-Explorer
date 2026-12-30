export function hash(value){
 let state=2166136261;
 for(const char of String(value))state=Math.imul(state^char.codePointAt(0),16777619);
 return state>>>0;
}
export const compare=(a,b)=>String(a).localeCompare(String(b),'en',{numeric:true});
export const extent=470;
export const clamp=(n,min,max)=>Math.min(max,Math.max(min,n));
export const palettes=[
 [.24,.43,.52],[.38,.48,.53],[.30,.47,.44],[.48,.43,.35],
 [.32,.36,.54],[.48,.38,.34],[.29,.46,.51]
];
export function activity(district,year){
 let annual=0,cumulative=0;
 for(const [stamp,count] of district.years){
  if(stamp===year)annual=count;
  if(stamp<=year)cumulative+=count;
 }
 return {annual,cumulative,unknown:district.unknown};
}
export function chronology(districts,year,other=year){
 return districts.map(district=>{
  const current=activity(district,year),previous=activity(district,other);
  return {district,...current,previous,delta:current.annual-previous.annual};
 });
}
export function siteLayout(districts){
 const primary=districts.filter(d=>d.id!=='unknown').slice(0,16);
 const featured=new Set(primary.map(d=>d.id));
 const small=districts.filter(d=>d.id!=='unknown'&&!featured.has(d.id));
 const entries=primary.slice().sort((a,b)=>compare(a.id,b.id));
 const slots=[];
 for(const [radius,count] of [[140,6],[260,10]]){
  for(let i=0;i<count;i++){
   const azimuth=(i+(radius===140?.25:0))*2*Math.PI/count;
   slots.push([radius*Math.cos(azimuth),radius*Math.sin(azimuth)]);
  }
 }
 const layout=[];
 for(const district of entries){
  const base=hash(district.id)%slots.length;
  let index=base;
  while(!slots[index])index=(index+1)%slots.length;
  const [x,z]=slots[index];slots[index]=null;
  layout.push({id:district.id,name:district.name,districts:[district],x,z,
   radius:Math.min(48,15+Math.log10(district.total+1)*6)});
 }
 if(small.length)layout.push({id:'~union',name:'联合城区',districts:small,x:-315,z:68,radius:51});
 const unknown=districts.find(d=>d.id==='unknown');
 if(unknown)layout.push({id:'unknown',name:'未归类城区',districts:[unknown],x:-70,z:325,radius:33});
 return layout;
}

export function makerBuildings(site,district){
 const count=clamp(Math.round(Math.log10(district.total+1)*2)+3,4,13);
 const seed=hash(district.id),archetype=seed%8;
 const members=site.districts.length;
 const isolated=members===1||site.id===district.id;
 const bases=isolated
  ?[
   [0,0],[.53,.18],[-.5,.24],[.09,.55],[-.18,-.55],[.49,-.32],[-.54,-.33],
   [.69,.54],[.62,-.58],[-.6,.65],[-.51,-.67],[.14,-.74],[.05,.86]
  ]:[[0,0],[.5,.29],[-.46,.22],[.02,-.54],[.62,-.4],[-.58,-.34]];
 return bases.slice(0,count).map(([dx,dz],i)=>{
  const ratio=((hash(i+'-'+district.id)%40)+66)/100;
  const height=(i===0?40+Math.log10(district.total+1)*19:18+((i*17+seed)%43))*ratio;
  const series=district.series[i-1]||null;
  return {id:district.id+'/'+i,district,series,type:(archetype+(i?i*3:0))%8,
   x:site.x+dx*site.radius,z:site.z+dz*site.radius,
   width:(i===0?site.radius*.29:site.radius*.18)*ratio,height};
 });
}
