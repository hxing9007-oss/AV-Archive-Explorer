import * as T from './three.module.min.js';

// Each variation is built into the district vertex buffers. Roof and floor
// contours share vertices in plan, so no independent panels can drift apart.
const chalk=new T.Color(0xe6d6bf),alloy=new T.Color(0x7c8ba0),
 copper=new T.Color(0xcd996d),shale=new T.Color(0x37475c),
 pane=new T.Color(0x586987),lumen=new T.Color(0xffdb96);
const tau=2*Math.PI;
export function silhouette(l){
 // Stagger along adjacent parcels, independent of occupancy or collection size.
 const k=(l.slot*13+Math.floor(l.slot/3)*3+l.zone)%9;
 return l.zone<=3&&k<5?k:-1;
}
export function skyline(l,band,plinth,floors){
 if(l.zone>=2&&floors>=9&&floors<=15){finial(l,band,plinth,floors);return true;}
 const kind=silhouette(l);
 if(kind<0)return false;
 const {w,d,zone,slot}=l;
 const solid=(a,b,y,h,m)=>band(a,b,y,h,-1,-1,m);
 const light=(a,y,h)=>band(a,a,y,h,-2,-2,lumen);
 const sided=kind===2||kind===4;
 const samples=zone===1?32:zone===2?24:16;
 const sides=kind===2?8:kind===4?6:samples;
 const sign=slot%2?1:-1;
 const metal=kind%2?copper:alloy;
 // Polar rounded rectangles, fluted lenticular glass, octagonal cutbacks
 // and narrow split spires use the same metre-scale bay coordinates.
 function loop(t,lip=0){
  const ledge=kind===0?Math.floor(t*3)*.71:kind===4?t*2.1:.27*t;
  const a=w*.5-.79-ledge+lip,b=d*.5-.79-ledge+lip;
  const drift=kind===0?ledge*sign*.76:0;
  const power=kind===0?.36:kind===1?1.0:kind===2?.42:kind===3?.58:.64;
  const pow=x=>Math.sign(x)*Math.abs(x)**power;
  return Array.from({length:sides},(_,i)=>{
   const angle=tau*(i+(sided?.5:0))/sides;
   const u=pow(Math.cos(angle)),v=pow(Math.sin(angle));
   // Concave notch along two elevations of the ribbon tower.
   const notch=kind===3?1-.16*Math.exp(-14*u*u):1;
   return [drift+a*u,b*v*notch];
  });
 }
 const cap=(a,y,m)=>solid(a,a.map(()=>[0,0]),y,y,m);
 const edge=(a,b,y,h,m)=>{
  solid(a,b,y,y+.018,m);solid(b,b,y+.018,y+h,m);
  solid(b,a,y+h,y+h+.018,shale);
 };
 cap(plinth,5,alloy);
 let last=null,base=5;
 const stride=kind===0?Math.ceil(floors/3):kind===4?Math.ceil(floors/2):floors;
 for(let n=0;n<floors;n+=stride){
  const top=Math.min(floors,n+stride),t=n/floors;
  const body=loop(t),lip=loop(t,.53),high=base+(top-n)*3.36;
  if(last)solid(last,body,base,base+.015,alloy);
  band(body,body,base+.015,high,n+1,top+1,pane);
  if(kind===1||kind===3||kind===0){
   for(let j=n+1;j<top;j+=zone===1?1:2){
    const y=base+3.36*(j-n);
    if(kind===3){
     const wave=body.map(([x])=>y+.76*Math.sin(x*.24+slot+j*.58));
     solid(body,lip,wave,wave.map(h=>h+.05),copper);
     solid(lip,lip,wave.map(h=>h+.05),wave.map(h=>h+.47),chalk);
     solid(lip,body,wave.map(h=>h+.47),wave.map(h=>h+.49),shale);
    }else edge(body,lip,y-.13,kind===1?.19:.34,kind===0?chalk:metal);
   }
  }
  if(sided||kind===1){
   // Folded pilasters. Their two return faces pick up different sky values.
   for(let j=0;j<sides;j+=sided?1:3){
    const [x,z]=body[j],len=Math.hypot(x,z);
    const at=(r,c)=>[x+(x*r-z*c)/len,z+(z*r+x*c)/len];
    const a=sided?.52:.124;
    const rib=[at(-.26,-a),at(.27,-a),at(.48,0),at(.27,a),at(-.26,a)];
    solid(rib,rib,base,high+.48,kind===4?copper:chalk);
    solid(rib,rib.map(()=>[x,z]),high+.48,high+.48,metal);
    if(sided&&zone<=2){
     const strip=[at(.47,-.053),at(.52,0),at(.47,.053)];
     light(strip,base+.25,high+.33);
    }
   }
  }
  edge(body,lip,high,.34,metal);
  if(kind!==3)light(lip,high+.34,high+.408);
  last=lip;base=high+.42;
 }
 // Recessed plant room beneath a standing-seam or clerestory roof.
 const rim=last.map(([x,z])=>[x*.79,z*.79]);
 const glass=rim.map(([x,z])=>[x*.81,z*.81]);
 const crown=base+[1.48,1.87,3.4,.87,4.16][kind];
 solid(last,rim,base,base+.01,alloy);
 solid(rim,rim,base+.01,base+.19,metal);
 band(rim,glass,base+.19,crown,1,2,pane);
 solid(glass,glass,crown,crown+.17,metal);
 cap(glass,crown+.17,shale);
 if(zone<=2){
  const inner=glass.map(([x,z])=>[x*.44,z*.44]);
  solid(inner,inner,crown+.18,crown+.48,metal);
  cap(inner,crown+.48,alloy);
  for(let j=0;j<sides;j+=2){
   const pt=glass[j],a=pt[0],b=pt[1],m=.078/Math.hypot(a,b);
   const strip=[[a-b*m,b+a*m],[a*.45-b*m,b*.45+a*m],[a*.45+b*m,b*.45-a*m],[a+b*m,b-a*m]];
   solid(strip,strip,crown+.17,crown+.27,copper);
  }
 }
 return true;
}

// A stone arcade, glass setback and tapering crown share the original plinth.
// All surfaces stay in the district mesh. No independent towers or scene nodes.
function finial(l,band,plinth,floors){
 const {w,d,slot}=l,sign=slot%2?1:-1;
 const accent=new T.Color([0x88aafa,0xffb877,0xe3e3ff,0xfa9fba][slot%4]).multiplyScalar(2.33);
 const cut=[1.03,1.82,.78][slot%3];
 const stone=(a,b,y,h,m=alloy,v=-1)=>band(a,b,y,h,v,v,m);
 const cap=(a,y,m=shale,h=0)=>stone(a,a.map(()=>[h,0]),y,y,m);
 const outline=(wx,dp,inset,shift=0)=>{
  const r=Math.min(cut,wx*.45,dp*.45);
  return [[wx,dp-r],[wx-r,dp],[r-wx,dp],[-wx,dp-r],[-wx,r-dp],[r-wx,-dp],[wx-r,-dp],[wx,r-dp]]
   .map(([u,v])=>[u*inset+shift,v*inset]);
 };
 let y=5;
 let last=plinth;
 const podium=slot%2?2:3;
 for(const [lo,hi,ratio] of [[0,podium,.946],[podium,floors-2,slot%2?.59:.68],[floors-2,floors,.51]]){
  const off=lo===0?0:sign*.82;
  const p=outline(w*.5,d*.5,ratio,off),rim=outline(w*.5,d*.5,ratio+.028,off);
  const top=y+3.36*(hi-lo);
  if(!lo)cap(last,y);
  else stone(last,p,y,y+.036,alloy);
  band(p,p,y+.036,top,lo+1,hi+1,pane);
  if(lo===0){
   for(let j=1;j<podium;j++){
    const base=y+3.36*j;
    stone(p,rim,base-.16,base-.14,shale);
    stone(rim,rim,base-.14,base+.15,chalk);
    stone(rim,p,base+.15,base+.19,copper);
   }
  }else{
   for(let i=0;i<8;i++){
    const [x,z]=p[i],next=p[(i+1)%8];
    const angle=Math.atan2(next[1]-z,next[0]-x);
    const a=Math.cos(angle),b=Math.sin(angle);
    const n=i%2===0?1:4;
    for(let j=0;j<n;j++){
     const t=(j+.5)/n,at=(u,v)=>[x+(next[0]-x)*t+a*u+b*v,z+(next[1]-z)*t+b*u-a*v];
     const half=j%3===0?.225:.092;
     const section=[at(-half,-.066),at(-half,.21),at(half,.21),at(half,-.066)];
     stone(section,section,y+.03,top+.29,j%3===0?alloy:shale);
     stone(section,section.map(()=>at(0,0)),top+.29,top+.29,copper);
     if(n===1&&slot%3!==0){
      const line=[at(-.059,.2),at(0,.266),at(.059,.2)];
      stone(line,line,y+.2,top+.19,accent,-2);
     }
    }
   }
  }
  stone(p,rim,top,top+.01,shale);
  stone(rim,rim,top+.01,top+.31,alloy);
  stone(rim,rim,top+.31,top+.426,lo?accent:lumen,-2);
  last=rim;y=top+.426;
 }
 const capLine=outline(w*.5,d*.5,.35,sign*.82);
 stone(last,capLine,y,y+.016);
 const crest=capLine.map(([u,v])=>y+1.9+.27*(slot%2?u:v));
 band(capLine,capLine,y+.016,crest,3,3.83,pane);
 stone(capLine,capLine,crest,crest.map(h=>h+.21),accent,-2);
 stone(capLine,capLine.map(()=>[0,0]),crest.map(h=>h+.21),y+2.11,shale);
 if(slot%3===2){
  const pole=outline(.105,.105,1);
  stone(pole,pole,y+1.3,y+6.49,alloy);
  stone(pole,pole,y+6.49,y+6.99,new T.Color(4,.18,.07),-2);
 }
}

