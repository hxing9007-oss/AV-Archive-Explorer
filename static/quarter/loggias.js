import * as T from './three.module.min.js';

// Selected lots overlooking the gardens have a second, inward-facing facade.
// Use one name atlas, sourced from the same lots as the map and entry plaques.
export function loggias(f,city,levels){
 const lots=city.lots.filter(l=>l.zone===1&&Math.abs(l.x)>70&&Math.abs(l.x)<90&&l.tenant&&(l.z<0||l.x<0));
 if(!lots.length||typeof document==='undefined')return;
 const {trim,geo,rod,V}=f;
 const canvas=document.createElement('canvas');
 canvas.width=1024;canvas.height=256*lots.length;
 const g=canvas.getContext('2d');
 const map=new T.CanvasTexture(canvas);
 map.colorSpace=T.SRGBColorSpace;map.anisotropy=4;
 const enamel=new T.MeshBasicMaterial({map,color:new T.Color(2.79,2.27,1.84)});
 const zinc=f.finish(0x334052,.54,.61),limestone=f.finish(0xe6d6bc,.81,.11);
 const bronze=f.finish(0xca9568,.44,.71);
 const edge=new T.MeshBasicMaterial({color:new T.Color(2.31,1.27,.5)});
 for(const [idx,l] of lots.entries()){
  const h=5+levels(l)*3.36;
  // Select the most front-facing wall for the south harbour approach.
  const a=l.yaw+Math.round(-l.yaw/(Math.PI/2))*Math.PI/2;
  const sin=Math.sin(a),cos=Math.cos(a),depth=l.w/2,width=l.d*.68;
  const anchor=(u,y,v)=>V(l.x+cos*u+sin*(depth+v),y,l.z-sin*u+cos*(depth+v));
  const at=(mat,u,y,v,w,ht,d)=>trim(mat,...anchor(u,y,v).toArray(),w,ht,d,a);
  const tall=width*.32;
  const color=l.x>0?'#23212c':'#1b2333';
  const y=256*idx;
  const gradient=g.createLinearGradient(0,y,0,y+256);
  gradient.addColorStop(0,color);gradient.addColorStop(.75,'#362c2a');gradient.addColorStop(1,'#171a21');
  g.fillStyle=gradient;g.fillRect(0,y,1024,256);
  g.font='600 128px Segoe UI';g.textAlign='center';g.fillStyle='#fff0cc';
  g.shadowColor='#ffbe78';g.shadowBlur=18;
  g.fillText(l.tenant.name,512,y+153,924);
  g.shadowBlur=0;g.fillStyle='#ae8864';g.fillRect(440,y+202,144,4);
  const sign=new T.PlaneGeometry(width,tall);
  const uv=sign.attributes.uv;
  for(let i=0;i<uv.count;i++)uv.setY(i,1-(idx+1-.99*uv.getY(i)-.005)/lots.length);
  const pos=anchor(0,h-tall*.5,.53);
  geo(sign.rotateY(a).translate(pos.x,pos.y,pos.z),enamel);
  at(zinc,0,h-tall*.5,-.12,width+.23,tall+.2,1.26);
  for(const s of [-1,1]){
   const u=s*(width/2+.46);
   at(limestone,u,h*.5+.41,-.25,.76,h+.35,1.49);
   at(bronze,u,h*.5+.41,.51,.4,h+.14,.16);
   at(edge,u,h*.5+.48,.608,.086,h-.56,.03);
   at(zinc,u,.76,.08,.98,1.12,1.27);
  }
  const n=14;
  const riseAt=u=>{
   if(l.x>0)return Math.sqrt(Math.max(0,1-u*u));
   if(l.z>0)return .5+.35*Math.cos(Math.PI*u*1.71);
   return .32+.64*(1-Math.abs(u));
  };
  for(let i=-n;i<=n;i++){
   const u=i*width/(2*n),rise=riseAt(i/n);
   const drop=h-tall-5.13;
   const top=5.12+drop*(.29+.71*rise);
   at(bronze,u,top+(h-tall-top)*.5,.18,.14,Math.max(.04,h-tall-top),.59);
   if(i<n){
    const y2=5.12+drop*(.29+.71*riseAt((i+1)/n));
    rod(edge,anchor(u,top,.49),anchor(u+width/(2*n),y2,.49),.068);
   }
  }
  at(bronze,0,4.83,.15,width,.29,1.06);
  at(edge,0,4.88,.701,width,.066,.046);
 }
}
