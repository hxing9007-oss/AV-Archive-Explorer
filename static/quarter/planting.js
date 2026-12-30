import * as T from './three.module.min.js';

// Build a cutout spray once. Smaller branching twigs break the silhouette in close-up.
export function planting(f){
 const {geo,rand,std}=f;
// One cutout per species, grown from a stem at the lower edge of the card.
 function foliage(type){
  const c=document.createElement('canvas');c.width=c.height=384;
  const g=c.getContext('2d');
  function segment(x,y,u,v,weight){
   g.strokeStyle='#675536';g.lineWidth=weight;g.beginPath();g.moveTo(x,y);g.lineTo(u,v);g.stroke();
  }
  function leaf(x,y,a){
   g.save();g.translate(x,y);g.rotate(a);
   const size=.69+rand()*.57;
   g.scale(size,size*(.68+rand()*.44));
   const hue=[78,43,103][type]+rand()*17-9, l=37+rand()*24;
   const color=g.createLinearGradient(0,11,18,-12);
   color.addColorStop(0,'hsl('+hue+' 41% '+(l-15)+'%)');
   color.addColorStop(1,'hsl('+hue+' 63% '+(l+17)+'%)');
   g.fillStyle=color;g.beginPath();g.moveTo(0,0);
   if(type===1){
    g.quadraticCurveTo(14,-4,21,-16);g.quadraticCurveTo(29,-10,30,-2);
    g.lineTo(24,0);g.lineTo(30,2);g.quadraticCurveTo(29,11,21,16);
    g.quadraticCurveTo(13,5,0,0);
   }else{
    g.bezierCurveTo(7,-16,23,-10,35,-3);g.quadraticCurveTo(10,16,0,0);
   }
   g.fill();g.strokeStyle='#fff3bc70';g.lineWidth=1;g.beginPath();g.moveTo(0,0);g.lineTo(25,-2);g.stroke();g.restore();
  }
  for(let j=-1;j<=1;j++){
   let x=192,y=382;
   for(let i=0;i<10;i++){
    const a=-1.57+j*.68+.24*Math.sin(i*.6+j);
    const u=x+Math.cos(a)*28,v=y+Math.sin(a)*28;
    segment(x,y,u,v,4-i*.32);
    if(i>1){
     const b=a+(i%2?-1:1)*(.56+rand()*.65);
     const length=(4+rand()*3)*(1-i*.046);
     for(let k=0;k<length;k++){
      const dx=Math.cos(b)*15,dy=Math.sin(b)*15;
      segment(u+dx*k,v+dy*k,u+dx*(k+1),v+dy*(k+1),1.6);
      leaf(u+dx*k,v+dy*k,b+(k%2?1:-1)*(.55+rand()*.54));
     }
    }
    x=u;y=v;
   }
  }
  const map=new T.CanvasTexture(c);map.colorSpace=T.SRGBColorSpace;
  const material=std(0xf3efe3,.96,0,{map,side:T.DoubleSide,alphaTest:.32,alphaToCoverage:true});
  material.defines={...material.defines,LEAF_SPRAY:1};
  return material;
 }
 const crowns=[0,1,2].map(foliage),leaf=crowns[0];
 // Retain the low sprays for hedges; the taller trees share a photographic cutout.
 const stem=std(0xffffff,.91,0,{map:f.zelkova,side:T.DoubleSide,alphaTest:.27,alphaToCoverage:true});
 stem.defines={LEAF_SPRAY:1};
 crowns[0]=crowns[2]=stem;
 const spray=new T.PlaneGeometry(1,1);
 // Static contact occlusion under street furniture and continuous facade recesses.
 const patch=document.createElement('canvas');patch.width=patch.height=128;
 const g=patch.getContext('2d'),gradient=g.createRadialGradient(64,64,0,64,64,64);
 gradient.addColorStop(0,'#07131eff');gradient.addColorStop(.53,'#081827ae');gradient.addColorStop(1,'#0c172800');
 g.fillStyle=gradient;g.fillRect(0,0,128,128);
 const shade=new T.MeshBasicMaterial({map:new T.CanvasTexture(patch),transparent:true,depthWrite:false,opacity:.51});
 shade.map.colorSpace=T.SRGBColorSpace;
 function shadow(x,z,w,d,h=.153){
  geo(new T.PlaneGeometry(w,d).rotateX(-Math.PI/2).translate(x,h,z),shade);
 }
 return {stem,shadow,leaf,spray,crowns};
}
// Closed cross-sections flare at the roots and swell near the first branch.
// The two end points stay fixed so upper limbs and their colliders don't move.
export function trunkProfile(){
 const g=new T.CylinderGeometry(1,1,1,14,8,true);
 const {position:p,uv}=g.attributes;
 for(let i=0;i<p.count;i++){
  const t=uv.getY(i),a=uv.getX(i)*Math.PI*2;
  const foot=1.24*Math.exp(-t*19)*(.61+.35*Math.cos(5*a+.4));
  const radius=1-t*.29+foot+.19*t**9+.065*Math.sin(3*a+t*5)+.073*Math.sin(5*a-t);
  const lean=Math.sin(t*Math.PI);
  const theta=a+.21*Math.sin(t*4.);
  p.setXYZ(i,radius*Math.sin(theta)+lean*.31,p.getY(i),radius*Math.cos(theta)+lean*.51*Math.cos(t*6.1));
  uv.setY(i,t*2.55);
 }
 g.computeVertexNormals();
 const n=g.attributes.normal;
 for(let i=0;i<p.count;i+=15){
  const a=new T.Vector3().fromBufferAttribute(n,i),b=new T.Vector3().fromBufferAttribute(n,i+14);
  const normal=a.add(b).normalize();
  for(const j of [i,i+14])n.setXYZ(j,normal.x,normal.y,normal.z);
 }
 return g;
}

export function leaders(f,bark){
 const shape=trunkProfile(),axis=f.V(0,1,0);
 return (root,fork,r)=>{
  const dir=fork.clone().sub(root);
  const center=root.clone().lerp(fork,.5);
  const height=dir.length();
  const rotation=new T.Quaternion().setFromUnitVectors(axis,dir.normalize());
  rotation.multiply(new T.Quaternion().setFromAxisAngle(axis,root.x*5+root.z));
  f.instance(shape,bark,...center.toArray(),r,height,r,rotation);
 };
}
