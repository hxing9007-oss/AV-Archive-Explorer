import {flagships} from './flagships.js';
import {site} from './plan.mjs';
import {landmarks} from './harbor.js';
import {prints} from './prints.js';
import * as T from './three.module.min.js';

export function architecture(f,city){
 const {std,rand,V,trim,rod,geo,rim,shell}=f;
 const alloy=f.finish(0x9aaab7,.69,.74),bronze=f.finish(0xad9073,.68,.73),steel=f.finish(0x415362,.86,.33);
 const ceramic=f.finish(0xc3cad0,.98,.025,.25),soffit=f.finish(0x926342,.93,.015);
 const luminous=f.bulb,print=prints(f);
 const canvas=f.finish(0x274947,.95,.03);
 const opal=std(0xffdeb0,.69,0,{emissive:0xffae60,emissiveIntensity:1.54});
 const glass=[0x406074,0x344d60,0x5d7880,0x27485d,0x536d79].map((c,i)=>{
  const panel=std(c,.16+.027*i,0,{side:T.DoubleSide});
  panel.userData.windowBays=true;
  return panel;
 });
 const shop=std(0x496475,.145,0,{transparent:true,opacity:.62,depthWrite:false,side:T.DoubleSide});
 const blind=std(0x7996a5,.53,.23,{transparent:true,opacity:.27,depthWrite:false}),dark=std(0x142532,.54);
 const panel=document.createElement('canvas');
 panel.width=panel.height=256;
 const paint=panel.getContext('2d');
 const gradient=paint.createLinearGradient(0,0,0,256);
 for(const [at,color] of [[0,'#ffedcf'],[.12,'#df9d5e'],[.54,'#88644c'],[1,'#30252a']])gradient.addColorStop(at,color);
 paint.fillStyle=gradient;paint.fillRect(0,0,256,256);
 for(let i=0;i<256;i+=8){
  paint.fillStyle='rgba(30,23,16,.12)';paint.fillRect(i,0,2,256);
 }
 const diffuser=new T.CanvasTexture(panel);diffuser.colorSpace=T.SRGBColorSpace;
 const lit=std(0x977a68,.85,0,{emissive:0xffdfb9,emissiveIntensity:1.75,emissiveMap:diffuser});
 function sign(text,x,y,z,angle,width){
  const c=document.createElement('canvas');c.width=1536;c.height=256;
  const ctx=c.getContext('2d');
  ctx.fillStyle='#17242b';ctx.fillRect(0,0,c.width,c.height);
  ctx.textAlign='center';ctx.fillStyle='#fff2da';ctx.font='500 118px Georgia';
  ctx.fillText(text,768,154,1430);ctx.fillStyle='#c19a64';ctx.fillRect(675,205,186,4);
  const map=new T.CanvasTexture(c);map.colorSpace=T.SRGBColorSpace;map.anisotropy=8;
  geo(new T.PlaneGeometry(width,width/6).rotateY(angle).translate(x,y,z),new T.MeshBasicMaterial({map,color:new T.Color(1.92,1.43,.94)}));
 }
 const {lantern,arcade,folio,sweep}=flagships(f,{glass,opal,steel,bronze,alloy,ceramic,shop});
 const cafe=new T.MeshBasicMaterial({map:f.roastery,color:new T.Color(2.39,2.22,1.9)});
 const corner=new T.MeshBasicMaterial({map:f.foyer,color:new T.Color(3.24,2.42,1.73)});
 function hall(x,z,w,d,r,floors,style,name){
  const side=-Math.sign(x),front=x+side*w/2;
  const base=rim(w,d,r,2.1),metal=[bronze,ceramic,alloy,bronze,ceramic][style];
  const storey=3.55;
  const custom=f.promenade?.hasFront(style);
  if(style===3&&f.promenade?.folio){
   // The GLB supplies all four elevations. Keep the shared landscape RNG
   // at the same position as the six former displays (3 shelves of 15).
   for(let n=0;n<6*3*15;n++)rand();
   return;
  }
  // Recessed two-skin street facade with a lit display plenum behind the glass.
  shell(shop,x,z,base,.16,5.28,-.36,false,custom?
   (a,b)=>a[2]===Math.PI&&b[2]===Math.PI:null);
  shell(dark,x,z,base,.16,5.25,-2.2);
  shell(steel,x,z,base,.13,custom?.038:.26,-.28,true);
  shell(soffit,x,z,base,5.37,.23,1.25,true);
  shell(metal,x,z,base,5.6,.3,1.28,true);
  shell(steel,x,z,base,5.9,.22,.73,true);
  // Glazed corners need a curved reveal behind the outer skin. Use the
  // existing foyer panorama across each return, with real bronze divisions.
  if(style!==4){
   for(const sx of [-1,1])for(const sz of [-1,1]){
    const cx=x+sx*(w/2-r),cz=z+sz*(d/2-r);
    const start=(sx>0?sz>0?0:3:sz>0?1:2)*Math.PI/2;
    const radius=r-1.43;
    const sweep=Math.PI/2;
    const tube=new T.CylinderGeometry(radius,radius,4.74,32,1,true,Math.PI/2-start-sweep,sweep);
    const uv=tube.attributes.uv;
    for(let i=0;i<uv.count;i++){
     const scale=radius*sweep/(4.74*3);
     uv.setX(i,uv.getX(i)*scale+(.5+.37*sx*sz)*(1-scale));
    }
    geo(tube.translate(cx,2.79,cz),corner);
    const n=Math.ceil(sweep*r/2.58);
    for(let j=0;j<=n;j++){
     const a=start+sweep*j/n;
     const at=(m,rad,y,b,h,t)=>trim(m,cx+Math.cos(a)*rad,y,cz+Math.sin(a)*rad,b,h,t,-a);
     at(bronze,r-.24,2.79,.25,5.12,.109);
     if(j%3===0){
      at(ceramic,r+.03,2.78,.52,5.19,.38);
      at(opal,r+.301,2.84,.034,4.43,.046);
     }
     if(j===n)continue;
     const u=a+sweep/(2*n),span=2*Math.tan(sweep/(2*n));
     for(const [m,rad,y,h] of [[bronze,r-.28,3.87,.105],[opal,r+.63,5.28,.056],[steel,r-.19,.48,.23]]){
      trim(m,cx+Math.cos(u)*rad,y,cz+Math.sin(u)*rad,.12,h,span*rad,-u);
     }
    }
   }
  }
  // Daylit bays on the garden elevation. The long blank service wall
  // previously seen from the outer ring is recessed behind this screen.
  if(style!==4){
   const extent=d-2*r,sets=Math.max(1,Math.round(extent/12));
   const pitch=extent/sets;
   for(let j=0;j<sets;j++){
    const u=x-side*(w/2-1.63),v=z-extent/2+(j+.5)*pitch;
    geo(new T.PlaneGeometry(pitch,4.41).rotateY(-side*Math.PI/2).translate(u,2.73,v),corner);
    for(let k=0;k<6;k++){
     const vz=v+pitch*(k/6-.5);
     trim(k%3?bronze:metal,u-side*1.22,2.74,vz,k%3?.19:.51,5.13,k%3?.078:.31);
     if(k%3===0)trim(opal,u-side*1.49,2.76,vz,.035,4.67,.051);
    }
    trim(steel,u-side*1.27,3.85,v,.16,.1,pitch);
    trim(opal,u-side*2.5,5.26,v,.081,.062,pitch);
   }
  }
  // Returns facing the cross streets have recessed shop windows of their own.
  for(const face of [-1,1]){
   const span=w/2-r;
   const n=Math.max(0,Math.round(span/3.3-.5)),pitch=span/(n+.5);
   for(let k=-n;k<=n;k++){
    if(style===4&&face>0&&Math.abs(k)<4)continue;
    const u=x+k*pitch,v=z+face*(d/2-1.99);
    trim(lit,u,2.72,v,pitch-.14,4.32,.09);
    trim(steel,u,2.74,v+face*.12,.08,4.58,.11);
    trim(soffit,u,.63,v+face*.68,pitch-.06,.51,1.16);
    for(let j=-2;j<=2;j++)trim(bronze,u+j*pitch*.185,3.1,v+face*.23,.11,3.95,.13);
    trim(opal,u,4.78,v+face*.61,pitch-.21,.073,.11);
   }
  }
  base.forEach(([a,b,t])=>{
   if(custom&&t===Math.PI)return;
   trim(steel,x+a-.31*Math.cos(t),2.87,z+b-.31*Math.sin(t),.145,5.15,.072,-t);
  });
  if(custom){
   // Other lots and planting share this seeded stream. Consume exactly the draws
   // used by the superseded shelf displays, even when just one asset loaded.
   const bays=Math.floor((d/2-r)/4);
   for(let j=-bays;j<=bays;j++){
    if(!j||style===1&&(j===1||j===-2))continue;
    for(let i=0;i<3*15;i++)rand();
   }
   return style===1?lantern(x,z):folio(x,z);
  }
  for(let j=-Math.floor((d/2-r)/4);j<=Math.floor((d/2-r)/4);j++){
   const pos=z+j*4;
   const jamb=pos+Math.sign(j)*1.94;
   if(j)trim(metal,front+side*.42,2.77,jamb,.43,5.2,.245);
   if(j)for(let k=0;k<5;k++)trim(bronze,front+side*(.24+k*.087),2.77,jamb+.15,.027,5.18,.044);
   if(j){
    if(style===1&&(j===1||j===-2)){
     // Back wall at full depth. Keep the display case, lamps, menu and
     // outer shop glass as separate objects for oblique street views.
     geo(new T.PlaneGeometry(3.88,3.88).rotateY(side*Math.PI/2)
      .translate(front-side*2.04,2.41,pos),cafe);
     for(const edge of [-1,1])trim(bronze,front-side*1.98,2.43,pos+1.88*edge,.14,3.96,.11);
     trim(soffit,front-side*1.94,1.2,pos,.21,.087,3.76);
     trim(bronze,front-side*1.94,2.81,pos,.22,.062,3.76);
    }else{
     trim(lit,front-side*2.14,2.46,pos,.055,3.96,3.85);
     for(let k=0;k<12;k++)trim(soffit,front-side*2.04,2.46,pos-1.7+k*.13,.14,4,.045);
    }
    trim(soffit,front-side*1.24,.67,pos,.85,.62,2.2);
    // Individual window treatments, set back behind the same glazing.
    if(style===1){
     const cx=front-side*1.11;
     trim(steel,cx,1.01,pos,.99,.08,2.51);
     trim(opal,cx+side*.49,.94,pos,.024,.035,2.39);
     for(let n=-5;n<=5;n++)trim(bronze,cx+side*.35,.651,pos+.183*n,.06,.51,.029);
     if(j===1||j===-2){
      // Patisserie trays and footed glass cloches.
      for(let n=-1;n<=1;n++){
       const pz=pos+n*.75;
       geo(new T.CylinderGeometry(.305,.26,.052,28).translate(cx,1.1,pz),ceramic);
       for(let i=0;i<5;i++){
        geo(new T.CylinderGeometry(.193,.193,.04,24).translate(cx,1.15+.04*i,pz),i%2?ceramic:(n===0?soffit:bronze));
       }
       for(let i=0;i<7;i++)geo(new T.SphereGeometry(.03,8,5).translate(cx+.128*Math.cos(i*.898),1.365,pz+.128*Math.sin(i*.898)),soffit);
       geo(new T.SphereGeometry(.293,20,10,0,Math.PI*2,0,Math.PI/2).scale(1,1.17,1).translate(cx,1.13,pz),blind);
       geo(new T.SphereGeometry(.038,10,6).translate(cx,1.5,pz),bronze);
      }
     }
    }
    if(style===1&&(j===1||j===-2)){
     for(const [k,line] of ['L U M E N','E S P R E S S O     /     04','F L A T   W H I T E     /     06','F I L T E R     /     05'].entries()){
      sign(line,front-side*.55,2.81-k*.249,pos-.17,side*Math.PI/2,1.5);
     }
    }else if(style===1||style===3){
     for(let l=0;l<3;l++){
      trim(soffit,front-side*1.38,1.46+l*.46,pos,.73,.055,2.46);
      for(let i=0;i<15;i++) {
       const h=.16+rand()*.18;
       if(style===3)trim([metal,ceramic,steel,soffit][i%4],front-side*1.38,1.49+l*.46+h/2,pos-1.07+i*.153,.26,h,.13);
       else if(i%3===0)geo(new T.CylinderGeometry(.104,.08,h,16).translate(front-side*1.36,1.49+l*.46+h/2,pos-1.07+i*.153),i%2?ceramic:bronze);
      }
     }
    }else{
     if(style===2||j%2===0){
      print(j>0?0:1,front-side*1.49,2.23,pos,1.17,side*Math.PI/2);
     }else geo(new T.TorusKnotGeometry(.46+.035*Math.abs(j),.073,76,8,2,j%2?3:5).rotateX(j*.64).rotateY(1.4).translate(front-side*1.23,1.81,pos),j%2?bronze:ceramic);
    }
    rod(steel,V(front-side,5.36,pos),V(front-side,3.4,pos),.018);
    geo(new T.SphereGeometry(.141,16,10).translate(front-side,3.38,pos),luminous);
    if(style===1||style===3){
     geo(new T.CylinderGeometry(.081,.342,.259,28,1,true).translate(front-side,3.47,pos),style===1?bronze:steel);
     trim(opal,front-side*.88,3.18,pos,.051,.034,2.53);
    }
   }
  }
  for(let j=-8;j<=8;j++)trim(soffit,front+side*(j*.132),5.31,z,.048,.14,d-r*1.8);
  trim(luminous,front+side*1.14,5.27,z,.045,.042,d-r*1.8);
  trim(steel,front+side*.2,4.25,z,.26,1.14,6.2);
  const tenant=city?.lots.find(l=>l.x===x&&l.z===z)?.tenant;
  sign(tenant?tenant.name+'   /   '+name:name,front+side*.336,4.25,z,side*Math.PI/2,6);
  for(const k of [-1,1]){
   trim(bronze,front-side*.17,2,z+k*1.69,.32,3.66,.14);
   trim(alloy,front-side*.22,1.48,z+k*.16,.11,1.35,.045);
   trim(steel,front-side*.27,2,z+k*.043,.14,3.6,.045);
  }
  if(style===1||style===3){
   // A projecting blade remains legible when the awning hides the fascia.
   const post=front+side*1.06;
   trim(bronze,post,3.58,z+3.96,.045,1.79,.045);
   trim(steel,post,3.03,z+3.96,1.68,.44,.081);
   sign(style===1?'L U M E N':'F O L I O',post,3.03,z+4.008,0,1.62);
   trim(bronze,front+side*.48,4.46,z+3.96,1.39,.054,.061);
   // Folded fabric canopy, valance and stitched brass piping.
   const tilt=new T.Quaternion().setFromAxisAngle(V(0,0,1),-side*.27);
   const span=style===1?7.64:5.86;
   sign(style===1?'L U M E N':'F O L I O',front+side*1.703,3.125,z,side*Math.PI/2,1.16);
   for(let i=-4;i<=4;i++){
    trim(soffit,front+side*.78,3.406,z+i*span/10,1.85,.044,.031,tilt);
   }
   trim(opal,front+side*1.53,3.111,z,.032,.026,span-.18);
   trim(canvas,front+side*.78,3.46,z,1.86,.075,span,tilt);
   trim(canvas,front+side*1.66,3.101,z,.066,.258,span);
   trim(bronze,front+side*1.697,3.014,z,.018,.024,span);
   for(const j of [-1,1]){
    const pz=z+j*(span/2-.13);
    rod(steel,V(front,2.6,pz),V(front+side*1.6,3.14,pz),.028);
    trim(bronze,front+side*.78,3.51,pz,1.86,.022,.036,tilt);
   }
  }
  trim(lit,front-side*2.16,2.15,z,.04,3.99,3.59);
  trim(steel,front-side*1.43,.6,z,.95,.88,2.38);
  trim(opal,front-side*.941,.97,z,.024,.031,2.34);
  trim(dark,front-side*.29,3.65,z,.15,.13,3.38);
  if(style===1)return lantern(x,z);
  if(style===0)return arcade(x,z);
  if(style===3)return folio(x,z);
  let last;
  for(let level=0;level<floors;level++){
   const y=6.12+level*storey;
   const recess=style===2?Math.max(0,level-1)*1.06:level>=floors-2?1.85:0;

   const sx=x+(style===2?-recess*.66:0);
   const ring=rim(w-recess*2,d-recess*2,Math.max(2,r-recess*.5));
   const lip=style===4?1.22:style===2?1.44:.46;
   shell(glass[style],sx,z,ring,y,storey);
   shell(steel,sx,z,ring,y,.78,.04);
   shell(metal,sx,z,ring,y,.32,lip,true);
   shell(steel,sx,z,ring,y+.32,.11,lip-.04);
   if(style===2||level===floors-1||level===0)shell(opal,sx,z,ring,y+.325,.085,lip+.015);
   if(style===2&&level>1)shell(shop,sx,z,ring,y+.36,.91,lip-.15);
   if(style===4)shell(metal,sx,z,ring,y+.55,.11,lip-.06);
   ring.forEach(([a,b,t],i)=>{
    const dx=Math.cos(t),dz=Math.sin(t);
    const fin=(style===0||style===3)&&i%2===0;
    if(fin&&i%6===0)trim(opal,sx+a+dx*.47,y+1.79,z+b+dz*.47,.092,3.36,.089,-t);
    trim(fin?metal:steel,sx+a+dx*.11,y+1.8,z+b+dz*.11,fin?.78:.19,3.55,fin?.116:.068,-t+(fin?.24:0));
    if(rand()<.28 && t%(Math.PI/2)===0){
     const height=.35+rand()*1.48;
     trim(blind,sx+a+dx*.018,y+3.54-height/2,z+b+dz*.018,.02,height,1.35,-t);
    }
   });
   last={sx,ring};
  }
  if(style===2)sweep(x,z);
  const roof=6.12+floors*storey;
  shell(metal,last.sx,z,last.ring,roof,.52,.63,true);
  shell(steel,last.sx,z,last.ring,roof+.52,.95,-.2);
  if(style===4)return;
  shell(f.stone,last.sx,z,last.ring,roof+.521,.03,-.35,true);
  shell(opal,last.sx,z,last.ring,roof+.68,.09,-.17);
  if(style===2){
   const terrace=rim(9,17,4.24);
   shell(bronze,last.sx,z,terrace,roof+.53,.61,0,true);
   shell(canvas,last.sx,z,terrace,roof+1.15,.17,-.24,true);
   for(let i=0;i<12;i++){
    const a=i*Math.PI/6;
    trim(opal,last.sx+Math.sin(a)*3,roof+1.46,z+Math.cos(a)*6.8,.13,.48,.13);
   }
   return;
  }

 }

 hall(...site(city,2),22,41,5,4,0,'A T E L I E R    0 1');
 hall(...site(city,4),24,45,10,3,1,'L U M E N    /    C A F É');
 hall(...site(city,1),26,42,7,5,2,'N O R T H    G A L L E R Y');
 hall(...site(city,3),22,40,5,4,3,'F O L I O    B O O K S');
 hall(...site(city,0),49,23,9,5,4,'M U S E U M    O F    L I G H T');
 if(city)landmarks(f,city,glass,opal,bronze,steel,lit);
 for(let i=-8;i<=8;i++){
  if(city&&Math.abs(i)<=5)continue;
  trim(bronze,i*2,2.77,-58.3,.14,5.14,.38);
  trim(lit,i*2,2.62,-59.45,1.74,4.8,.12);
  trim(steel,i*2,3.39,-58.9,1.98,.075,.16);
  if(i%2)trim(soffit,i*2,.54,-58.92,1.53,.85,.14);
 }
 trim(luminous,0,5.28,-57.42,30,.055,.06);
 // The raised name clears the sculpture from the centre of the avenue.
 if(!city)trim(steel,0,10.2,-56.95,12.1,2.18,.24);
 for(const s of [-1,1]){
  if(f.core?.loggia){
   // Narrow limestone quoins frame recessed vertical glazing above the terrace.
   for(let j=0;j<4;j++){
    const u=s*(9.27+1.76*j);
    const h=16.5-.64*j;
    trim(steel,u,10+h/2,-57.23,.53,h,.74);
    trim(bronze,u,10+h/2,-56.83,.39,h,.055);
    trim(opal,u+s*.17,10+h/2,-56.797,.045,h-.19,.032);
    trim(ceramic,u-s*.24,10+h/2,-56.75,.117,h,.48);
   }
  }else{
   trim(bronze,s*11.93,12.7,-57.01,5.86,12.03,.24);
   print(s>0?1:0,s*11.93,12.7,-56.88,5.72);
  }
  for(let n=0;n<6;n++){
   const px=s*(6.27-n*.3);
   trim(bronze,px,4.6,-56.9-n*.21,.15,8.95,.25);
   trim(opal,px,4.6,-56.76-n*.21,.046,8.91,.035);
   trim(bronze,0,9-n*.14,-56.9-n*.21,2*Math.abs(px),.14,.22);
  }
  for(let door=0;door<2;door++){
   const px=s*(1+door*2);
   if(city){
    for(const y of [.24,3.27])trim(steel,px,y,-58.14,1.96,.12,.086);
    for(const edge of [-1,1])trim(steel,px+.96*edge,1.73,-58.14,.052,3.14,.086);
   }else trim(steel,px,1.73,-58.14,1.96,3.14,.086);
   trim(shop,px,1.73,-58.08,1.86,3.03,.08);
   trim(bronze,px-s*.81,1.44,-58,.061,1.07,.11);
  }
 }
 
 if(!city)sign('M U S E U M    O F    L I G H T',0,10.2,-56.81,0,11.85);
 f.flush();
 return [...glass,shop];
}
