import * as T from './three.module.min.js';

// Twin colonnades land on the existing north garden line. The deep reveal
// runs behind the arcade and does not occupy the signed central arrival.
export function arcades(f,world){
 const {geo,trim,V,rod}=f;
 const ashlar=f.finish(0xe0ceac,.87,.07,.24);
 const patina=f.finish(0x4d545d,.49,.7);
 const brass=f.finish(0xcc9557,.44,.69);
 const wash=new T.MeshBasicMaterial({color:new T.Color(3.45,1.66,.58)});
 const interior=new T.MeshBasicMaterial({map:f.foyer,color:new T.Color(3.91,2.98,2.09)});
 const step=1.86;
 for(const s of [-1,1]){
  const xx=s*15.35;
  // Continuous curved eaves with a recessed shadow joint and standing seams.
  const rail=u=>-54.35-.74*Math.cos(u*3.14)+Math.max(0,Math.abs(u)-.77)*1.3;
  const deck=(m,y,thickness,overhang)=>{
   const pts=new T.Shape();
   pts.moveTo(-7.76,59.75);
   for(let j=-24;j<=24;j++)pts.lineTo(7.76*j/24,-rail(j/24)-overhang);
   pts.lineTo(7.76,59.75);pts.closePath();
   const slab=new T.ExtrudeGeometry(pts,{depth:thickness,bevelSegments:2,
    bevelThickness:.017,bevelSize:.023,curveSegments:2});
   geo(slab.rotateX(-Math.PI/2).translate(xx,y,0),m);
  };
  deck(patina,5.09,.13,.24);deck(brass,5.22,.14,.31);
  deck(wash,5.36,.056,.34);deck(ashlar,5.42,.36,.32);
  deck(patina,5.78,.085,.14);
  const glazing=new T.PlaneGeometry(14.81,4.64).translate(xx,2.64,-57.36);
  geo(glazing,interior);
  for(let j=-4;j<=4;j++){
   const x=xx+j*step,z=rail(j/4)-.54;
   const stone=j%2===0;
   trim(patina,x,2.74,-57.23,.089,4.93,.19);
   trim(brass,x,2.72,z,.17,4.84,.31);
   if(stone){
    const flutes=new T.LatheGeometry([[.27,0],[.27,.26],[.19,.33],[.16,3.97],[.18,4.4],[.28,4.55],[.28,4.92]]
      .map(([r,h])=>new T.Vector2(r,h)),12);
    geo(flutes.translate(x,.18,z),ashlar);
    trim(brass,x,.52,z,.46,.083,.46);
    trim(wash,x,2.69,z+.18,.033,4.07,.026);
   }
   world.solids.push({x,z,width:stone?.57:.21,depth:stone?.57:.35});
   if(j<4){
    const next=rail((j+1)/4)-.54;
    rod(brass,V(x,3.99,z),V(x+step,3.99,next),.061);
    trim(brass,x+step/2,5.93,(z-57.85)/2,.065,.14,58.13+z);
    trim(brass,x+step/2,4.68,z-.64,.024,.84,.024);
    geo(new T.SphereGeometry(.143,10,7).translate(x+step/2,4.27,z-.64),wash);
   }
  }
  for(const h of [.33,3.99])trim(brass,xx,h,-57.17,14.86,.091,.21);
  world.solids.push({x:xx,z:-57.35,width:14.97,depth:2.34});
 }
 f.flush();
}
