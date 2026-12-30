import * as T from './three.module.min.js';

// All three upper structures sit on the original six-metre retail podium.
// Their primary glazed shells use the same reflection probe and bay UVs as the street.
export function flagships(f,{glass,opal,steel,bronze,alloy,ceramic,shop}){
 const {shell,rim,trim,geo,V,rod}=f;
 const shale=f.finish(0x3c3945,.54,.33);
 const travertine=f.finish(0xe5d6bd,.82,.08,.18);
 const rose=f.std(0xab716a,.43,.54,{emissive:0xff997f,emissiveIntensity:1.32});
 const joints=f.finish(0x414856,.58,.59);
 const circle=(radius,count)=>Array.from({length:count},(_,i)=>{
  const a=i*2*Math.PI/count;return [radius*Math.cos(a),radius*Math.sin(a),a];
 });
 function top(m,x,z,profile,y,thick,lip){
  shell(m,x,z,profile,y,thick,lip,true);
  shell(joints,x,z,profile,y+thick,.08,lip-.04);
 }
 // Low glazed ridge with standing seams, kick flashing and a ventilation slot.
 // The two existing terraces have different spans and roof access arrangements.
 const skylight=f.std(0x566883,.27,.48,{roughnessMap:f.stone.roughnessMap,emissive:0x2b3042,emissiveIntensity:.39});
 function roofLight(x,y,z,b,d,n){
  const deck=rim(2*b+.34,d+.46,.32);
  shell(joints,x,z,deck,y,.33,0,true);
  shell(bronze,x,z,deck,y+.33,.12,.041,true);
  const ridge=b*.238;
  for(const side of [-1,1]){
   const start=V(x,y+.52+ridge,z),end=V(x+b*side,y+.52,z);
   const slope=-side*Math.atan(ridge/b);
   const tilt=new T.Quaternion().setFromAxisAngle(V(0,0,1),slope);
   const middle=start.clone().lerp(end,.5);
   trim(skylight,...middle.toArray(),start.distanceTo(end),.086,d,tilt);
   trim(steel,x+side*b,y+.49,z,.14,.23,d+.06);
   trim(bronze,middle.x,middle.y+.06,z,.068,.064,d);
   for(let i=0;i<=n;i++){
    const dz=d*(i/n-.5);
    trim(i%4?joints:alloy,middle.x,middle.y+.08,z+dz,start.distanceTo(end),.094,.089,tilt);
    if(i%4===2)trim(opal,x+side*(b+.22),y+.38,z+dz,.061,.073,.94);
   }
   for(const dir of [-1,1]){
    for(let i=0;i<6;i++){
     const u=(.5+i)/6;
     const h=.072+ridge*(1-u);
     trim(steel,x+side*b*u,y+.45+.5*h,z+dir*(d*.5-.055),b/6,h,.15);
    }
   }
  }
  trim(bronze,x,y+.58+ridge,z,.18,.17,d+.19);
 }
 function lantern(x,z){
  // The quay elevation previously looked through a dark service screen.
  // A recessed window, transom and handles stay inside the original arcade line.
  if(f.core?.rotunda){
   const cut=new T.PlaneGeometry(5.44,4.932);
   const uv=cut.attributes.uv;
   for(let i=0;i<uv.count;i++)uv.setX(i,.334+uv.getX(i)*.342);
   geo(cut.translate(x,2.787,z+21.34),new T.MeshBasicMaterial({
    map:f.foyer,color:new T.Color(5.9,4.65,3.12)
   }));
   for(let i=-2;i<=2;i++){
    trim(bronze,x+1.097*i,2.12,z+22.24,.078,3.67,.149);
    if(i===0)continue;
    trim(steel,x+1.097*i,4.37,z+22.17,.046,1.43,.21);
    if(Math.abs(i)===2)continue;
    trim(bronze,x+i*.14,1.43,z+22.46,.045,1.13,.05);
    for(const k of [-.45,.45])trim(bronze,x+i*.14,1.43+k,z+22.33,.043,.056,.22);
   }
   for(const h of [.42,3.58,3.79]){
    trim(bronze,x,h,z+22.28,5.64,.094,.143);
   }
   trim(opal,x,3.73,z+22.37,5.38,.042,.067);
   for(let i=-3;i<=3;i++){
    trim(alloy,x+.82*i,.166,z+23.22,.81,.038,1.41);
    for(let j=-6;j<=6;j++)trim(joints,x+.82*i,.192,z+23.22+j*.095,.803,.016,.044);
   }
  }
  // A recessed service wing gives the projecting harbour rotunda a clear silhouette.
  const rear=rim(19.4,26,3.1,1.68);
  const back=z-8.7,centre=z+10.65;
  const drum=circle(11.28,44);
  top(steel,x,z,rim(24,45,10),5.99,.16,.11);
  for(let n=0;n<3;n++){
   const y=6.12+3.55*n;
   shell(glass[1],x,back,rear,y,3.55);
   top(ceramic,x,back,rear,y,.26,.72);
   shell(bronze,x,back,rear,y+.36,.09,.56);
   shell(glass[1],x,centre,drum,y,3.55);
   shell(steel,x,centre,drum,y,.58,.038);
   top(bronze,x,centre,drum,y,.18,.39);
   shell(opal,x,centre,drum,y+.19,.074,.41);
  }
  top(steel,x,back,rear,16.77,.42,.38);
  shell(travertine,x,back,rear,17.2,.39,-.02);
  shell(bronze,x,back,rear,17.59,.082,-.015);
  for(const dir of [-1,1]){
   roofLight(x+dir*3,17.18,back-3.7,2.06,11.1,11);
   const plant=rim(4.45,3.28,.51);
   shell(joints,x+dir*3.42,back+4.69,plant,17.18,1.41,0,true);
   for(let i=0;i<5;i++)shell(alloy,x+dir*3.42,back+4.69,plant,17.36+.24*i,.078,.11);
  }
  for(const side of [-1,1]){
   for(let j=-5;j<=5;j++){
    const v=back+j*1.93;
    trim(travertine,x+side*10.04,11.77,v,.98,11.26,.42);
    if(j%3===0)trim(opal,x+side*10.55,12.07,v,.041,10.61,.073);
   }
  }
  shell(glass[1],x,centre,drum,16.77,3.55);
  top(bronze,x,centre,drum,16.77,.24,.31);
  for(const [j,[u,v,a]] of drum.entries()){
   const rib=(m,r,w,h,b)=>trim(m,x+u+r*Math.cos(a),b+h/2,centre+v+r*Math.sin(a),w,h,.14,-a);
   rib(j%4?bronze:ceramic,.13,j%4?.25:.58,14.53,6.12);
   if(j%4===0)rib(opal,.435,.066,13.71,6.64);
  }
  top(ceramic,x,centre,drum,20.32,.58,.51);
  shell(opal,x,centre,drum,20.84,.079,.53);
  shell(steel,x,centre,drum,20.91,.72,-.12);
  // Radial skylight: a glazed shallow dome with a pair of standing seams at each rib.
  const spring=21.16;
  for(const [r,h,m] of [[9.92,.28,bronze],[9.47,.37,shale],[8.56,.26,alloy]]){
   shell(m,x,centre,circle(r,64),spring-.26,h,0,true);
  }
  const roofGlass=f.std(0x494b59,.26,.63,{defines:{COPPER_LENS:1},
   emissive:0x141723,emissiveIntensity:.24,roughnessMap:f.stone.roughnessMap
  });
  // Layered perimeter lanterns follow the original shallow dome.
  const clerestory=new T.CylinderGeometry(9.76,9.76,.38,96,1,true);
  const uv=clerestory.attributes.uv;
  for(let i=0;i<uv.count;i++)uv.setXY(i,uv.getX(i)*3,.04+.068*uv.getY(i));
  geo(clerestory.translate(x,spring+.05,centre),
   new T.MeshBasicMaterial({map:f.atelier,color:new T.Color(3.4,2.05,1.24)}));
  for(let j=0;j<48;j++){
   const a=j*Math.PI/24,r=9.87;
   const dx=Math.cos(a),dz=Math.sin(a);
   trim(bronze,x+dx*r,spring+.04,centre+dz*r,.34,.57,.13,-a);
   if(j%3===0)trim(opal,x+dx*10.16,spring+.13,centre+dz*10.16,.19,.082,.22,-a);
  }
  geo(new T.SphereGeometry(8.45,64,12,0,Math.PI*2,0,Math.PI/2).scale(1,.236,1).translate(x,spring,centre),roofGlass);
  for(let j=0;j<32;j++){
   const a=j*Math.PI/16;
   let prev;
   for(let k=0;k<=8;k++){
    const t=k*Math.PI/16,r=Math.cos(t)*8.5;
    const pt=V(x+r*Math.sin(a),spring+2.04*Math.sin(t),centre+r*Math.cos(a));
    if(prev)rod(j%8||f.core?.rotunda?bronze:opal,prev,pt,.058);
    prev=pt;
   }
  }
  for(const r of [8.56,6.32,3.48]){
   const y=spring+2.05*Math.sqrt(Math.max(0,1-(r/8.56)**2));
   geo(new T.TorusGeometry(r,.095,7,80).rotateX(Math.PI/2).translate(x,y,centre),r>8?opal:bronze);
  }
  shell(steel,x,centre,circle(1.65,24),spring+1.95,.28,0,true);
  shell(opal,x,centre,circle(1.41,32),spring+2.25,.065,0,true);
  shell(bronze,x,centre,circle(1.24,32),spring+2.32,.23,0,true);
 }

 function arcade(x,z){
  const base=rim(21.66,40.65,4.7,1.72);
  for(let n=0;n<4;n++){
   const y=6.12+3.55*n;
   shell(glass[0],x,z,base,y,3.55);
   shell(shale,x,z,base,y,.51,.025);
   top(steel,x,z,base,y,.12,.125);
  }
  // Deep rose-bronze portals, turned around the end facade at the waterfront.
  function portal(cx,cz,a,span,h){
   const dx=Math.cos(a),dz=Math.sin(a);
   const anchor=(u,v,b)=>V(cx+u*dx+v*dz,b,cz-u*dz+v*dx);
   const band=(m,u,v,b,w,d,t)=>trim(m,...anchor(u,v,b).toArray(),w,t,d,a);
   for(const s of [-1,1]){
    const u=span*s;
    band(shale,u,.06,h*.5+.15,.6,1.08,h);
    band(bronze,u,.613,h*.5+.15,.43,.062,h);
    band(rose,u-.18*s,.65,h*.5+.32,.057,.04,h-.38);
    band(joints,u,.18,.65,.79,1.27,.97);
   }
   const controls=[];
   for(let j=0;j<=16;j++){
    const t=j*Math.PI/16;
    controls.push(anchor(span*Math.cos(t),.52,h+span*Math.sin(t)));
   }
   for(const [m,r] of [[shale,.31],[rose,.072]]){
    geo(new T.TubeGeometry(new T.CatmullRomCurve3(controls),24,r,7,false),m);
    controls.forEach(v=>v.addScaledVector(V(dz,0,dx),.297));
   }
  }
  for(let j=-2;j<=2;j++){
   // Keep the original central entry and marquee visible between the reveals.
   portal(x+10.87,z+j*5.94,Math.PI/2,2.76,16.36+1.14*(2-Math.abs(j)));
  }
  for(const s of [-1,1])portal(x+s*5.54,z+20.46,0,1.43,17.61);
  for(let j=-4;j<=4;j++)trim(bronze,x-11,10.31,z+3.41*j,.51,20.12,.18);
  top(shale,x,z,base,20.32,.49,.87);
  shell(rose,x,z,base,20.73,.085,.91);
  shell(steel,x,z,base,20.82,.65,.13);
  for(const end of [-1,1]){
   const bay=rim(15.3,5.74,1.33);
   const pos=z+end*15.1;
   shell(glass[0],x,pos,bay,20.81,3.3);
   top(shale,x,pos,bay,24.11,.28,.42);
   shell(rose,x,pos,bay,24.36,.081,.44);
   for(let i=-5;i<=5;i++)trim(bronze,x+1.22*i,22.47,pos+3*end,.14,3.36,.33);
  }
 }
 function folio(x,z){
  // Three offset limestone leaves overlooking the fountain. Slim horizontal
  // joints are set back from projecting stone to read at street height.
  const levels=[[21.9,39.7,4.2,0,0],[20.8,38.3,3.8,.43,-.18],
   [18.5,36,3.4,.96,-.9],[17,34.8,3.3,1.27,-1.44]];
  for(const [i,[w,d,r,dx,dz]] of levels.entries()){
   const y=6.12+i*3.55,profile=rim(w,d,r);
   shell(glass[3],x+dx,z+dz,profile,y,3.55);
   top(travertine,x+dx,z+dz,profile,y,.48,.83);
   shell(opal,x+dx,z+dz,profile,y+.37,.056,.85);
   shell(shop,x+dx,z+dz,profile,y+.58,.79,.68);
   for(const [u,v,t] of profile)
    trim(steel,x+dx+u,y+1.78,z+v+dz,.21,3.54,.089,-t);
   if(i===3)top(travertine,x+dx,z+dz,profile,20.32,.57,1.03);
  }
  for(const s of [-1,1]){
   for(let j=0;j<3;j++){
    const pos=z+s*(12.84-j*2.94);
    const height=24.42-1.61*j;
    const slice=rim(6.54,1.67,.26);
    const lift=f.promenade?.hasFront(3)?5.19:0;
    shell(travertine,x-8.25,pos,slice,.18+lift,height-lift,0,true);
    trim(bronze,x-11.59,(height+lift)*.5+.17,pos,.21,height-lift,.67);
    trim(opal,x-11.71,(height+lift)*.5+.17,pos,.048,height-.36-lift,.057);
    for(let k=lift?2:1;k*3.55<height;k++)
     shell(joints,x-8.25,pos,slice,k*3.55,.032,.016);
   }
  }
  const lantern=rim(9.5,22,3.6);
  shell(glass[3],x+1,z-1,lantern,20.87,3.48);
  top(bronze,x+1,z-1,lantern,24.35,.42,.51);
  shell(opal,x+1,z-1,lantern,24.62,.092,.54);
  roofLight(x+1,24.76,z-1,2.82,15.6,14);
  for(const [u,v,t] of lantern){
   trim(steel,x+1+u,22.63,z-1+v,.29,3.49,.11,-t);
  }
  const parapet=rim(17,34.8,3.3);
  shell(steel,x+1.27,z-1.44,parapet,20.89,.56,.38);
  shell(bronze,x+1.27,z-1.44,parapet,21.45,.11,.43);
  for(let i=-4;i<=4;i++)trim(travertine,x+1,20.94,z+12.37+i*.38,8.3,.12,.09);
 }
 // The return folds round the actual 7 m corner of the western gallery. Both ends
 // run into the soffit, with brackets under each stepped slab, not through the glass.
 function sweep(x,z){
  const anchors=[
   [-5,6.18,20.76,90],[-2,6.48,22.3,90],[5.94,6.56,22.68,90],
   [9.28,6.63,22.04,68],[12.21,6.71,20.06,46],[14.02,6.94,17.33,22],
   [14.73,7.42,13.7,0],[14.74,9.92,6.7,0],[14.43,12.7,2.48,0],
   [13.58,15.64,-1.65,0],[12.73,17.1,-3.7,0],[11.1,20.37,-7.84,0],
   [10.12,22.3,-11.4,0],[9.51,23.65,-14.12,0],[8.84,24.17,-16.12,-23],
   [6.16,24.28,-18.1,-65],[3,24.26,-18.48,-90],[.32,24.21,-17.53,-90]
  ];
  const path=new T.CatmullRomCurve3(anchors.map(([a,h,b])=>V(x+a,h,z+b)));
  const up=V(0,1,0);
  const bands=[
   [-1.32,-.42,steel],[-.16,-.58,bronze],[.13,-.49,ceramic],[.19,-.38,ceramic],
   [.19,-.12,bronze],[.21,-.07,opal],[.21,.05,bronze],[.195,.105,ceramic],
   [.18,.4,alloy],[.11,.48,steel],[-.16,.53,bronze],[-1.36,.32,steel]
  ];
  const count=(anchors.length-1)*6;
  const rows=Array.from({length:count+1},(_,i)=>{
   const t=i/count,p=path.getPoint(t),n=path.getTangent(t).cross(up).normalize();
   const tilt=n.clone().cross(path.getTangent(t)).normalize();
   const swell=.62+.67*Math.sin(Math.PI*t);
   if(i%6===0&&i>12&&i<84){
    const anchor=p.clone().addScaledVector(n,-1.21).addScaledVector(tilt,-.32);
    rod(joints,anchor,anchor.clone().addScaledVector(n,-1.86),.091);
   }
   return bands.map(([a,h])=>p.clone().addScaledVector(n,a).addScaledVector(tilt,h*swell));
  });
  for(let j=0;j<bands.length;j++){
   const next=(j+1)%bands.length,points=[],uv=[],indices=[];
   rows.forEach((r,i)=>{
    points.push(...r[j].toArray(),...r[next].toArray());
    uv.push(i*.63,0,i*.63,r[j].distanceTo(r[next]));
    if(i){
     const u=i*2;
     indices.push(u-2,u,u-1,u-1,u,u+1);
    }
   });
   const strip=new T.BufferGeometry();
   strip.setAttribute('position',new T.Float32BufferAttribute(points,3));
   strip.setAttribute('uv',new T.Float32BufferAttribute(uv,2));
   strip.setIndex(indices);strip.computeVertexNormals();geo(strip,bands[j][2]);
  }
  // Rebated parapet hides the back of the sign from the side.
  const lintel=rim(13.4,2.22,.78);
  shell(joints,x-2,z+15.95,lintel,24.31,4.78,0,true);
  shell(bronze,x-2,z+15.95,lintel,29.09,.16,.08,true);
  for(let j=-11;j<=11;j++)trim(steel,x-2+j*.52,26.76,z+14.85,.15,4.54,.25);
 }
 return {lantern,arcade,folio,sweep};
}
