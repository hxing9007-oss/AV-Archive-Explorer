// Dimensions in metres. Match tools/interiors/build.py, with 0.30 m clearance.
export const floors={
 atrium:{title:'1F 品牌大厅',start:[0,1.68,8.54,.209],width:16,depth:9.6},
 works:{title:'2F 作品厅',start:[0,1.68,6.31,.088],width:10.8,depth:7.92},
 gallery:{title:'3F 演员厅',start:[0,1.68,7.32,.102],width:9.3,depth:9.3},
 history:{title:'4F 系列与年表',start:[0,1.68,5.14,.03],width:11.4,depth:8.7}
};
export function blocked(id,x,z){
 const spec=floors[id];
 if(Math.abs(x)>spec.width-.5||Math.abs(z)>spec.depth-.58)return true;
 const r=Math.abs(x);
 if(id==='history'){
  if(r>7.29||z< -5.67||z>7.87)return true;
  if(Math.abs(r-4.49)<1.803&&Math.abs(z-1.589)<.89)return true;
  if(Math.hypot(r-4.49,z+.047)<1.08)return true;
  if(Math.hypot(r-3.67,z-7.32)<.92||Math.hypot(r-7.46,z+5.48)<.8)return true;
 }
 if(id==='gallery'){
  const radius=Math.hypot(x,z);
  if(radius<2.6||radius>7.36&&!(r<2.14&&z>6.84))return true;
  if(Math.hypot(r-2.8,z-7.9)<.93)return true;
 }
 if(id==='works'){
  if(r>8.14||z< -5.64||z>7.02)return true;
  for(const cx of [1.54,4.52]){
   const a=-.079*cx,dx=r-cx,dz=z+5.97-.041*cx*cx;
   if(Math.abs(dx*Math.cos(a)-dz*Math.sin(a))<1.79&&dx*Math.sin(a)+dz*Math.cos(a)<.78)return true;
  }
  if(Math.abs(r-3.13)<1.65&&Math.abs(z-2.47)<.91)return true;
  if(Math.hypot(r-6.93,z+6.38)<.96)return true;
 }
 if(id==='atrium'){
  if(Math.hypot(x/3.42,(z+1.8)/1.82)<1)return true;
  if(r<5.46&&z<-6.14+.048*x*x)return true;
  if(r<3.7&&z<-5.35)return true;
  const dx=r-5.04,dz=z+2.2;
  if(Math.abs(dx*.909+dz*.417)<1.57&&Math.abs(-dx*.417+dz*.909)<.84)return true;
  if(Math.hypot(x-8.57,z-3.72)<.82||Math.hypot(x+14.23,z-.28)<.9)return true;
  for(const center of [-2.6,3.14]){
   if(Math.abs(x+13.92)<.84&&Math.abs(z-center)<2.02)return true;
   if(Math.hypot(x+11.85,z-center)<1.04)return true;
  }
  if(z<-8.45&&r>5.9&&r<14.65)return true;
  for(const [cx,cz,radius] of [[7.6,-5.5,.94],[6.98,.1,.94],[6.98,6.4,.94],[5.22,2.92,.98],[5.95,-5.35,.88]]){
   if(Math.hypot(r-cx,z-cz)<radius)return true;
  }
  if(Math.abs(x-10.98)<1.59&&z<3.55&&z>-5.1)return true;
 }
 return false;
}
export function walk(id,p,step){
 for(const axis of ['x','z']){
  const old=p[axis];p[axis]+=step[axis];
  if(blocked(id,p.x,p.z))p[axis]=old;
 }
}
export function nearby(id,{x,z},yaw){
 if(id==='atrium'){
  if(Math.abs(x)<2.28&&z>7.25&&Math.cos(yaw)<-.3)return {label:'返回街道',target:'outside'};
  if(Math.hypot(x-8.57,z-3.72)<2.3)return {label:'楼层导览',target:'directory'};
  if(Math.hypot(x-5.04,z+2.2)<2.46)return {label:'前往演员厅',target:'gallery'};
  if(Math.abs(x-10.98)<1.42&&Math.abs(z-3.9)<1.22)return {label:'上楼前往作品厅',target:'works'};
  if((z<-6.7&&[8.2,12.4].some(cx=>Math.abs(Math.abs(x)-cx)<1.45))||Math.hypot(x/4.5,(z+1.8)/3)<1)
   return {label:'楼层导览',target:'directory'};
 }
 if(id!=='atrium'&&Math.abs(x)<2.08&&z>floors[id].depth-2&&Math.cos(yaw)<-.3)
  return {label:'返回大厅',target:'atrium'};
 return null;
}
