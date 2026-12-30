import {portico} from './relief.js';
import * as T from './three.module.min.js';

// Architectural lettering uses the same tenant as the map and entrance.
export function landmarks(f,city,glass,opal,bronze,steel,lit){
 const {rim,shell,trim,geo,rod,V}=f;
 portico(f);
 const pearl=f.finish(0xe2d6c8,.71,.12);
 function marquee(i,x,y,z,w,h,angle=0){
  const tenant=city.lots[i]?.tenant;
  if(!tenant)return;
  // Letter battens use a backing of the physical sign's aspect, avoiding squeezed names.
  const c=document.createElement('canvas');
  c.width=1408;c.height=Math.round(c.width*h/w);
  const g=c.getContext('2d'),W=c.width,H=c.height;
  const bg=g.createLinearGradient(0,0,W,H);
  bg.addColorStop(0,'#262531');bg.addColorStop(.25,'#151621');bg.addColorStop(.72,'#191925');bg.addColorStop(1,'#31282b');
  g.fillStyle=bg;g.fillRect(0,0,W,H);
  const mark=i===0&&/^S1\s/i.test(tenant.name);
  const title=mark?'S1':tenant.name;
  const subtitle=mark?tenant.name.slice(2).trim():Object.keys(tenant.prefixes).slice(0,4).join('    /    ');
  const font=i===1?'600':i===2?'500':'400';
  g.textAlign='center';g.textBaseline='alphabetic';
  function type(text,px,family,y,max){
   g.font=family.replace('$',px+'px');
   const fit=Math.min(max/g.measureText(text).width,1);
   g.font=family.replace('$',Math.floor(px*fit)+'px');
   g.fillText(text,W*.5,y,max);
  }
  g.fillStyle='#fff2d8';
  g.shadowColor='rgba(255,155,71,.76)';g.shadowBlur=12;
  if(i===4){
   // A curved, three-leaf diadem belongs to the pavilion, independent of its tenant.
   g.strokeStyle='#ffebd3';g.lineWidth=H*.011;g.lineCap='round';
   for(let k=0;k<3;k++){
    const w=(.083+k*.042)*H,y=(.125+.052*k)*H;
    g.beginPath();g.moveTo(W*.5-w,y);
    g.bezierCurveTo(W*.5-.55*w,y+w*.64,W*.5+.55*w,y+w*.64,W*.5+w,y);g.stroke();
   }
   type(title,H*.224,'$ Cambria',H*.637,W*.86);
  }else type(title,H*(mark?.78:.53),mark?'$ Cambria':font+' $ "Segoe UI"',H*(mark?.687:subtitle?.62:.686),W*.90);
  g.fillStyle='#edc799';g.shadowBlur=4;
  type(subtitle,H*(mark?.126:i===4?.063:.103),'600 $ Georgia',H*(i===4?.811:.874),W*.88);
  const map=new T.CanvasTexture(c);map.colorSpace=T.SRGBColorSpace;map.anisotropy=8;
  const ink=new T.MeshBasicMaterial({map,color:new T.Color(3.04,2.83,2.72)});
  if(i===4){
   // Centre the sign on the waterfront sightline. Follow the drum, clear the fins.
   const cz=city.lots[i].z+10.65,r=11.94,span=w/r;
   const arc=(m,radius,ht,y,extra=0)=>{
    geo(new T.CylinderGeometry(radius,radius,ht,40,1,true,
      angle-span/2-extra,span+2*extra).translate(x,y,cz),m);
   };
   arc(steel,r-.04,h+.18,y,.014);
   arc(ink,r,h,y);
   for(const sign of [-1,1]){
    arc(bronze,r+.03,.105,y+sign*h*.5,.014);
    const a=angle+sign*span/2;
    trim(bronze,x+11.61*Math.sin(a),y,cz+11.61*Math.cos(a),.12,h+.16,.78,a);
   }
   return;
  }
  if(i===3&&f.promenade?.folio){
   // The end-wall fascia, rails and recess are part of the lot 3 mesh.
   geo(new T.PlaneGeometry(w,h).translate(x,y,z),ink);
   return;
  }
  trim(steel,x,y,z-.36,w+.14,h+.14,.68);
  for(const side of [-1,1]){
   trim(bronze,x+side*(w*.5+.05),y,z,.103,h+.12,.14);
   trim(bronze,x,y+side*(h*.5+.05),z,w+.17,.078,.145);
  }
  trim(opal,x,y-h*.5-.095,z-.09,w,.035,.06);
  geo(new T.PlaneGeometry(w,h).rotateY(angle).translate(x,y,z),ink);
 }
 // Three tapering fluted lanterns grow out of the existing roof.
 function lantern(x,z,w,d,base,n,step){
  const outline=rim(w,d,Math.min(w*.45,3.3),1.95);
  for(let i=0;i<n;i++){
   const y=base+3.48*i;
   shell(glass[4],x,z,outline,y,3.48);
   shell(steel,x,z,outline,y,.24,.045);
   shell(bronze,x,z,outline,y+.24,.065,.081);
  }
  const top=base+n*3.48;
  // Stepped reveals in front of the glass, warm grazers in recessed bronze channels.
  for(const side of [-1,1]){
   const center=x+side*(w/2-1.78),face=z+d/2;
   const h=top-base+1.45;
   for(const sign of [-1,1]){
    trim(pearl,center+sign*.41,base+h/2,face-.04,.38,h,1.15);
    trim(bronze,center+sign*.24,base+h/2,face+.54,.09,h,.18);
   }
   trim(steel,center,base+h/2,face+.12,.56,h,.29);
   trim(opal,center,base+h/2,face+.28,.104,h,.07);
   trim(bronze,center,base+h,face+.05,1.23,.22,1.23);
  }
  shell(pearl,x,z,outline,top,.46,.14,true);
  shell(opal,x,z,outline,top+.45,.17,.17);
  for(const [j,[u,v,a]] of outline.entries()){
   const dx=Math.cos(a),dz=Math.sin(a),height=top-base+.53+.6*(1+Math.sin(a*2+step));
   trim(j%4?steel:bronze,x+u+dx*.18,base+height/2,z+v+dz*.18,.39,height,.19,-a);
   if(j%4===0)trim(opal,x+u+dx*.501,base+height/2,z+v+dz*.501,.092,height,.14,-a);
   if(j%5===0)trim(lit,x+u+dx*.536,top-1.81,z+v+dz*.536,.11,4.21,.25,-a);
  }
 }
 lantern(0,-71,15,14,24,8,0);
 for(const s of [-1,1]){
  lantern(12*s,-70,8.35,11,24,6,1);
  lantern(18*s,-69,4.4,8,24,3,2);
 }
 lantern(0,-71,11,10,51.8,2,2);
 // A recessed glazed arch with radial bronze glazing bars and vertical tracery.
 const span=6.04;
 const arch=new T.Shape();
 arch.moveTo(-span,5.52);arch.lineTo(span,5.52);
 arch.absarc(0,9,span,0,Math.PI,false);arch.closePath();
 const foyer=new T.ShapeGeometry(arch,40);
 const {position,uv}=foyer.attributes;
 for(let k=0;k<position.count;k++)
  uv.setXY(k,(position.getX(k)+span)/(2*span)*.24+.504,(position.getY(k)-5.52)*.024+.003);
 geo(foyer.translate(0,0,-56.68),new T.MeshBasicMaterial({map:f.rooms,color:new T.Color(5.8,4.69,2.81)}));
 for(let j=-5;j<=5;j++){
  const x=j*1.04,top=9+Math.sqrt(span*span-x*x);
  trim(bronze,x,(top+5.5)/2,-56.57,.112,top-5.5,.12);
 }
 for(const h of [6.2,8.9,11.6,13.9]){
  trim(bronze,0,h,-56.54,2*Math.sqrt(span*span-Math.max(0,h-9)**2),.126,.13);
 }
 for(let j=1;j<16;j++){
  const a=j*Math.PI/16;
  rod(pearl,V(Math.cos(a)*6.13,9+Math.sin(a)*6.13,-56.39),
      V(Math.cos(a)*7.22,9+Math.sin(a)*7.22,-56.39),.066);
 }
 // Vaulted portal and paired pilasters.
 for(let i=0;i<3;i++){
  const r=6.18+i*.48;
  geo(new T.TorusGeometry(r,.141,8,56,Math.PI).translate(0,9,-56.48-i*.14),i===1?opal:bronze);
 }
 for(const side of [-1,1]){
  for(let i=0;i<3;i++){
   const x=side*(6.55+i*.57);
   trim(pearl,x,12.08,-56.87,.34,23.86,.92);
   trim(opal,x,12.08,-56.39,.08,23.86,.075);
  }
 }
 // Projecting bronze porte-cochere, illuminated soffit and paired blade columns.
 if(!f.core?.portico){
  const canopy=rim(14.7,4.32,1.59);
  shell(bronze,0,-55.42,canopy,5.14,.39,.02,true);
  shell(opal,0,-55.42,canopy,5.21,.081,.068);
  shell(pearl,0,-55.42,canopy,5.51,.116,.14,true);
  for(let j=-11;j<=11;j++){
   trim(j%3?bronze:opal,j*.54,5.09,-55.46,.082,.13,3.74);
  }
  for(const side of [-1,1]){
   for(const v of [5.48,5.85]){
    trim(bronze,side*v,2.66,-54,.24,4.97,.48);
    trim(opal,side*v,2.66,-53.75,.072,4.81,.05);
   }
  }
 }
 // Warm photographic interior behind the existing transparent door skin.
 const lobby=new T.PlaneGeometry(14.82,4.94);
 geo(lobby.translate(0,2.74,-59.35),new T.MeshBasicMaterial({map:f.foyer,color:new T.Color(3.65,2.69,1.84)}));
 for(const side of [-1,1]){
  trim(steel,side*9.28,2.74,-59.44,3.76,4.94,.13);
  for(let i=0;i<17;i++){
   trim(i%5===0?opal:bronze,side*(7.5+.216*i),2.74,-59.23,.074,4.92,.29);
  }
 }
 for(let i=-8;i<=8;i++){
  if(Math.abs(i)<4)continue;
  trim(bronze,i*1.31,2.66,-58.69,.088,4.91,.128);
  if(i%2===0)trim(steel,i*1.31,1.79,-58.59,.069,3.12,.058);
 }
 for(const y of [.37,3.35,4.93])trim(bronze,0,y,-58.62,21.17,.106,.11);
 // Three original exhibition panels. Their UV inset also protects against
 // colours bleeding between portraits in the smaller mip levels.
 if(f.silks){
  const display=new T.MeshBasicMaterial({map:f.silks,color:new T.Color(3.72,3.26,3.52)});
  function exhibit(i,x,y,z,width,yaw){
   const panel=new T.PlaneGeometry(width,2*width);
   const uv=panel.attributes.uv;
   for(let k=0;k<uv.count;k++)uv.setX(k,(i+.018+.964*uv.getX(k))/3);
   geo(panel.rotateY(yaw).translate(x,y,z),display);
   if(i===1&&f.promenade?.folio)return;
   function frame(m,u,h,d,w,b,t){
    const a=Math.cos(yaw),c=Math.sin(yaw);
    trim(m,x+a*u+c*d,y+h,z-c*u+a*d,w,b,t,yaw);
   }
   frame(steel,0,0,-.52,width+.44,2*width+.74,.98);
   for(const side of [-1,1]){
    frame(bronze,side*(width/2+.072),0,.02,.127,2*width+.39,.22);
    frame(pearl,side*(width/2+.294),.08,-.39,.27,2*width+1.33,.84);
    frame(opal,side*(width/2+.167),0,.033,.031,2*width-.17,.035);
    frame(bronze,0,side*(width+.06),0,width+.28,.135,.19);
   }
   frame(pearl,0,width+.53,-.34,width+.97,.24,1.32);
   frame(bronze,0,width+.68,-.32,width+1.01,.085,1.38);
  }
  exhibit(0,-18.95,17.42,-56.98,5.08,-.058);
  exhibit(2,18.95,17.42,-56.98,5.08,.058);
  // Inset between the pairs of stone fins above the entrance on the east block.
  exhibit(1,f.promenade?.folio?27.012:27.12,13.28,-23,5.39,-Math.PI/2);
 }
 marquee(0,0,21.06,-56.39,13.48,8.59);
 marquee(1,-43,26.75,-5.86,12.26,4.44);
 marquee(3,40,18.1,f.promenade?.folio?-5.662:-6.31,11.86,4.16);
 marquee(2,-40,13.8,47.25,8.32,4.12);
 marquee(4,city.lots[4].x,15.96,0,10.14,7.72,-.045);
}

export function square(f,green){
 const {V,geo,instance,rod,trim}=f;
 const gold=f.finish(0xeec690,.43,.77);
 const ivory=new T.MeshBasicMaterial({color:new T.Color(2.7,1.61,.74)});
 // Inlaid bronze lips and recessed lights on the upper bowl.
 for(const r of [.88,2.24,3.58]){
  geo(new T.TorusGeometry(r,.073,8,96).rotateX(Math.PI/2).translate(0,.76,-23),gold);
  geo(new T.TorusGeometry(r-.079,.034,6,96).rotateX(Math.PI/2).translate(0,.782,-23),ivory);
 }
 for(let i=0;i<36;i++){
  const a=i*Math.PI/18;
  geo(new T.SphereGeometry(.083,7,5).scale(1,.52,1).translate(3.36*Math.sin(a),.755,-23+3.36*Math.cos(a)),ivory);
 }
 const bloom=green.leaf.clone();
 bloom.map=f.petals;bloom.alphaTest=.24;bloom.defines={PETALS:1};
 const bark=green.bark;
 // Grouped flowering trees over the two existing raised beds.
 for(const side of [-1,1]){
  for(const dx of [-7,-2,4,7]){
   const x=side*(19+dx),z=-51.68,root=V(x,.8,z),fork=V(x+.13,2.35,z);
   green.trunk(root,fork,.159);
   for(let i=0;i<9;i++){
    const a=i*2.4+dx,r=1.2+.72*Math.sin(i*3.6);
    const p=V(x+r*Math.cos(a),3.31+.19*i,z+r*Math.sin(a));
    rod(bark,fork,p,.046);
    for(let j=0;j<17;j++){
     const t=j*2.4,h=.91*Math.sqrt(j/17);
     instance(green.spray,bloom,p.x+h*Math.sin(t),p.y+.36*Math.sin(j),p.z+h*Math.cos(t),
      1.35,1.47,1,new T.Quaternion().setFromEuler(new T.Euler(j*.43,t,a)),new T.Color(1,.32+j*.023,.55));
    }
   }
  }
  for(let j=0;j<9;j++){
   const x=side*(11+j*2);
   trim(ivory,x,.63,-50.224,1.84,.058,.032);
   if(j%2===0){
    rod(gold,V(x,.76,-50.56),V(x,2.17,-50.56),.044);
    geo(new T.SphereGeometry(.137,12,8).translate(x,2.19,-50.56),ivory);
   }
  }
 }
 f.flush();
}

// A glazed winter garden above the west atelier. Rib curves and glazing share a section.
export function terraces(f,green){
 const {shell,rim,geo,V,rod,trim,instance}=f;
 const aluminium=f.finish(0x9d927c,.49,.72);
 const copper=f.finish(0xb88652,.45,.62);
 const led=new T.MeshBasicMaterial({color:new T.Color(2.35,1.2,.43)});
 const planter=f.finish(0x7e8883,.91,.13);
 // The vault is clear on top: the rib cage is visible through actual glazing.
 // Light hangs in rings below the compression ring, with the gallery on its far side.
 const panes=f.std(0x6688a7,.17,.24,{
  transparent:true,opacity:.26,depthWrite:false,defines:{GARDEN_VAULT:1}
 });
 const x=-17,z=19,y=.17;
 const drum=rim(12,12,6);
 shell(planter,x,z,drum,y,.53,0,true);
 shell(copper,x,z,drum,y+.5,.2,.09,true);
 shell(led,x,z,drum,y+.68,.067,.111);
 shell(led,x,z,drum,y+3.02,.097,.08);
 shell(copper,x,z,drum,y+3.115,.16,.14);
 shell(panes,x,z,drum,y+.72,2.44);
 const lamp=new T.MeshBasicMaterial({map:f.foyer,color:new T.Color(4.96,3.75,2.5)});
 const gallery=new T.CylinderGeometry(4.09,4.09,2.48,72,1,true);
 const glazing=gallery.attributes.uv;
 for(let j=0;j<glazing.count;j++)glazing.setX(j,1-Math.abs((glazing.getX(j)*4)%2-1));
 geo(gallery.rotateY(-Math.PI*.58).translate(x,y+1.89,z),lamp);
 const sphere=new T.SphereGeometry(1,10,6);
 for(let i=0;i<24;i++){
  const a=i*Math.PI/12,c=Math.cos(a),s=Math.sin(a);
  const at=(r,h)=>V(x+c*r,h,z+s*r);
  rod(copper,at(4.16,y+.72),at(4.16,y+3.24),.069);
  rod(aluminium,at(5.54,.7),at(5.54,3.39),.061);
  if(i%2===0){
   rod(led,at(5.56,1.01),at(5.56,2.89),.037);
   instance(sphere,led,...at(5,2.82).toArray(),.14,.21,.14);
  }
  const dy=.45+.5*Math.sin(a*3.);
  rod(copper,at(3.67,3.21),at(2.31,6.49),.04);
  rod(copper,at(2.05,4.2+dy),at(2.05,6.66),.018);
  instance(sphere,led,...at(2.05,4.18+dy).toArray(),.11,.33,.11);
 }
 shell(copper,x,z,rim(8.29,8.29,4.145),y+3.07,.14,0,true);
 shell(led,x,z,rim(7.94,7.94,3.97),y+3.22,.08,0,true);
 const spring=y+3.15;
 function collar(r,h,m,size){
  geo(new T.TorusGeometry(r,size,6,72).rotateX(Math.PI/2).translate(x,h,z),m);
 }
 for(const [r,h] of [[4.91,3.26],[3.82,3.67],[3.1,4.2],[2.26,5.95],[2.26,6.41],[.96,7.14]]){
  collar(r,h,copper,.082);collar(r-.06,h-.069,led,.036);
 }
 geo(new T.SphereGeometry(6,48,17,0,2*Math.PI,0,Math.PI/2).scale(1,.79,1).translate(x,spring,z),panes);
 for(let i=0;i<24;i++){
  const a=i*Math.PI/12,dx=Math.cos(a),dz=Math.sin(a);
  const p=V(x+6*dx,spring,z+6*dz);
  rod(aluminium,V(p.x,y+.7,p.z),p,.078);
  const rib=Array.from({length:10},(_,j)=>{
   const theta=j*Math.PI/18;
   return V(x+6*Math.cos(theta)*dx,spring+4.74*Math.sin(theta),z+6*Math.cos(theta)*dz);
  });
  geo(new T.TubeGeometry(new T.CatmullRomCurve3(rib),18,.053,6,false),i%6?copper:aluminium);
 }
 for(const theta of [0,.34,.69,1.03,1.32]){
  geo(new T.TorusGeometry(6*Math.cos(theta),.081,6,48).rotateX(Math.PI/2)
   .translate(x,spring+4.74*Math.sin(theta),z),theta?aluminium:led);
 }
 collar(1.55,spring+4.57,led,.041);
 collar(.56,spring+4.74,copper,.145);
 for(let i=0;i<8;i++){
  const a=i*Math.PI/4;
  const anchor=V(x+6*Math.cos(a),y+3.18,z+6*Math.sin(a));
  const base=V(x+5.55*Math.cos(a),y+.84,z+5.55*Math.sin(a));
  rod(copper,base,anchor,.098);
 }
 function hedge(x,y,z,length){
  const edge=rim(1.57,length,.74);
  shell(planter,x,z,edge,y,.61,0,true);
  shell(copper,x,z,edge,y+.61,.11,.032);
  for(let i=0;i<length*6;i++){
   const s=i*2.4,dy=Math.sin(s*.39);
   instance(green.spray,green.leaf,x+.42*Math.cos(s),y+.99+dy*.18,z-length/2+.37+i/6*(1-.74/length),
     1.32,1.46,1,new T.Quaternion().setFromEuler(new T.Euler(s,.75*s,s*.26)),new T.Color(.33,.51,.4));
  }
  for(let k=-1;k<=1;k++){
   const pos=z+k*(length/2-1);
   rod(copper,V(x,y+.69,pos),V(x,y+1.94,pos),.035);
   geo(new T.SphereGeometry(.16,8,6).translate(x,y+2,pos),led);
  }
 }
 // Small, raised gardens on the original loggia terraces. Their coping
 // follows the bow exactly, so no bushes float over the doorway at street level.
 if(f.core?.loggia)for(const side of [-1,1]){
  const leaves=green.leaf;
  for(let j=0;j<32;j++){
   const t=(j+.5)/32,u=side*(7.94+t*10.92),v=-54.13-.99*Math.cos(Math.PI*t)-.36*t;
   const y=10.41,h=1.38+.47*Math.sin(j*.87)+.28*Math.sin(j*2.73+side);
   const a=-side*Math.atan((3.11*Math.sin(Math.PI*t)-.36)/11.44);
   trim(planter,u,y,v-1.19,.382,1.66,.76,a);
   trim(copper,u,11.24,v-.823,.392,.062,.058,a);
   for(let k=0;k<5;k++){
    const r=side*j+k*1.27,shrub=.76+.2*Math.cos(k*1.71+j);
    const shade=new T.Color(.32+shrub*.5,.71+shrub*.22,.34+shrub*.22);
    instance(green.spray,leaves,u+.18*Math.cos(r),11.38+h*.18,
     v-1.12+.25*Math.sin(r),1.08,h*shrub,1,
     new T.Quaternion().setFromEuler(new T.Euler(.41+k*.38,r,j*.31,'YXZ')),shade);
   }
   if(j%5===2){
    rod(copper,V(u,11.24,v-.86),V(u,12.02,v-.86),.039);
    instance(sphere,led,u,12.08,v-.86,.139,.159,.139);
   }
  }
 }
 for(const [x,z,h,dist,size] of [[-40,26,4,7.54,24],[39,12,3,7.54,14],[-43,-23,5,7.8,19],[40,-24,4,6.92,25]]){
  const elevation=6.69+h*3.55;
  if(h===4&&x<0){
   const frame=rim(9.8,21,2.6);
   shell(planter,x,z,frame,elevation,1.13,0,true);
   shell(led,x,z,frame,elevation+.98,.056,.031);
   const skylight=new T.MeshBasicMaterial({map:f.atelier,color:new T.Color(1.7,1.21,.81)});
   const roof=new T.PlaneGeometry(7.6,17.8).rotateX(-Math.PI/2);
   geo(roof.translate(x,elevation+1.16,z),skylight);
   for(let k=-8;k<=8;k++)trim(aluminium,x,elevation+1.22,z+k,8,.26,.18);
   for(const dx of [-3.84,0,3.84])trim(copper,x+dx,elevation+1.31,z,.176,.17,17.8);
  }
  if(h===5){
   for(let j=-8;j<=8;j++){
    const offset=j*.93;
    const wing=3.8*Math.sqrt(1-offset*offset/86);
    trim(copper,x,elevation+1.96,z+offset,2*wing,.081,.082);
    for(let k=-3;k<=3;k++)instance(green.spray,green.leaf,x+k*wing*.287,elevation+1.41+.16*Math.cos(k*j),z+offset,1.52,1.5,1,
      new T.Quaternion().setFromEuler(new T.Euler(j*.91,k,j*1.41)),new T.Color(.41,.65,.46));
   }
  }
  for(const side of [-1,1]){
   hedge(x+side*dist,elevation,z,size);
   for(let k=0;k<6;k++)trim(aluminium,x+side*(dist-1.5),elevation+.014,z+(k-2.5)*3,.074,.034,2.93);
  }
 }
 f.flush();
}
