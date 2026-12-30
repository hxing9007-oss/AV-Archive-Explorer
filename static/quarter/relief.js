import * as T from './three.module.min.js';

// One profiled casting per pier. The recessed reveal casts a real shadow
// and the two stepped shoulders catch sky light at oblique angles.
export function portico(f){
 const {geo,trim,V,rod}=f;
 const limestone=f.finish(0xe2c9aa,.8,.05,.24);
 const zinc=f.finish(0x222638,.47,.56);
 const bronze=f.finish(0xc09052,.42,.76);
 const grazer=f.std(0xb7854e,.45,.53,{emissive:0xffb965,emissiveIntensity:1.17});
 const profile=new T.Shape();
 profile.moveTo(-.78,0);
 for(const [u,v] of [[-.78,.45],[-.64,.45],[-.64,.74],[-.34,.74],
  [-.34,.48],[-.21,.48],[-.21,.32],[.21,.32],[.21,.48],[.34,.48],
  [.34,.74],[.64,.74],[.64,.45],[.78,.45],[.78,0]])profile.lineTo(u,-v);
 profile.closePath();
 function pier(x,z,base,top,width){
  const h=top-base;
  const g=new T.ExtrudeGeometry(profile,{depth:h,steps:1,bevelEnabled:true,
   bevelThickness:.036,bevelSize:.033,bevelSegments:2});
  geo(g.rotateX(-Math.PI/2).scale(width,1,1).translate(x,base,z),base>=24?zinc:limestone);
  trim(zinc,x,base+h/2,z+.35,.4*width,h,.06);
  for(const s of [-1,1]){
   trim(bronze,x+s*.28*width,base+h/2,z+.57,.067,h,.23);
   trim(grazer,x+s*.195*width,base+h/2,z+.51,.036,h,.038);
  }
  for(let i=0;i<3;i++){
   const y=top+.07+i*.144;
   trim(i===1?zinc:bronze,x,y,z+.38,(1.75-.23*i)*width,.14,.97-i*.105);
  }
  for(let j=1;j<h/3.55;j++)
   trim(bronze,x,base+3.55*j,z+.404,.44*width,.078,.114);
 }
 for(const side of [-1,1]){
  // Vertical blades connect the retail podium to the set-back lanterns.
  for(const [u,z,b,t,w] of [[3.74,-63.76,24,53.54,1.02],[6.26,-63.96,24,51.82,.76],
    [10.16,-64.31,24,46.74,.86],[13.72,-64.3,24,44.54,.72],
    [17.7,-64.86,24,35.34,.74],[2.71,-65.82,52.5,60.12,.69]]){
   pier(side*u,z,b,t,w);
  }
  for(const u of [8.14,15.93,17.93]){
   pier(side*u,-57.49,.28,24.87-(u>16?1.9:0),u>16?.89:1.04);
  }
  for(let i=0;i<3;i++){
   const x=side*(.56+i*.77),h=60.66-i*.61;
   rod(bronze,V(x,52,-65.73),V(x,h,-65.73),.115);
   rod(grazer,V(x,h-3,-65.61),V(x,h,-65.61),.048);
  }
 }
 // A stepped copper diadem. The flutes continue the tower bays and the
 // open slots between them let the sky show through from the promenade.
 const crown=f.finish(0x82715d,.45,.69);
 const lantern=f.std(0xe1caa4,.36,.19,{emissive:0xffcf88,emissiveIntensity:2.6});
 const crest=(x,z,base,width,reach)=>{
  const shape=new T.Shape();
  shape.moveTo(-width,0);
  shape.lineTo(-width,reach*.59);
  shape.lineTo(-width*.51,reach*.82);
  shape.lineTo(-width*.51,reach);
  shape.lineTo(width*.51,reach);
  shape.lineTo(width*.51,reach*.82);
  shape.lineTo(width,reach*.59);
  shape.lineTo(width,0);shape.closePath();
  const plate=new T.ExtrudeGeometry(shape,{depth:.56,bevelSize:.046,bevelThickness:.05,bevelSegments:2});
  geo(plate.translate(x,base,z),crown);
  for(const edge of [-1,1]){
   const u=x+edge*width*.47;
   trim(limestone,u,base+reach*.49,z+.61,.13,reach*.98,.16);
   trim(lantern,u,base+reach*.64,z+.706,.065,reach*.66,.046);
  }
  trim(zinc,x,base+reach*.45,z+.61,width*.53,reach*.9,.12);
 };
 if(!f.core?.lantern)for(let i=-4;i<=4;i++){
  const u=i*.97;
  crest(u,-65.92,56.4,.41,8.56-.94*Math.abs(i));
  crest(u,-76.67,56.4,.41,8.56-.94*Math.abs(i));
 }
 for(const s of [-1,1]){
  for(let i=-2;i<=2;i++)crest(12*s+i*1.1,-64.56,41.8,.51,6.8-.99*Math.abs(i));
  // Recessed vertical screens on the side returns of the tower.
  for(let i=0;i<5;i++){
   const h=27.84+.59*Math.cos(i*1.5);
   trim(zinc,s*7.67,24+h/2,-74+i*1.57,.57,h,.72);
   trim(bronze,s*7.98,24+h/2,-74+i*1.57,.14,h,.45);
   trim(grazer,s*8.06,24+h/2,-74+i*1.57,.045,h,.084);
  }
 }
 // Concentric archivolts and separate stone voussoirs above the lobby.
 for(let i=0;i<31;i++){
  const a=i*Math.PI/31+.004,span=Math.PI/31-.008;
  const cap=new T.Shape();
  const outer=i===15?7.84:7.56;
  cap.absarc(0,0,outer,a,a+span,false);
  cap.absarc(0,0,7.09,a+span,a,true);
  cap.closePath();
  const block=new T.ExtrudeGeometry(cap,{depth:i===15?.33:.31,curveSegments:2,
   bevelEnabled:true,bevelThickness:.015,bevelSize:.014,bevelSegments:1});
  geo(block.translate(0,9,-56.81),i===15?bronze:limestone);
 }
}
