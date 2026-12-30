import * as T from './three.module.min.js';

// Silk-screen artwork shared by the facade hangings and street displays.
export function prints(f){
 const stock=new Map();
 function ink(series){
  if(stock.has(series))return stock.get(series);
  const canvas=document.createElement('canvas');
  canvas.width=512;canvas.height=1024;
  const g=canvas.getContext('2d');
  const warm=series===1;
  g.fillStyle=warm?'#8c4129':'#103447';g.fillRect(0,0,512,1024);
  const grad=g.createLinearGradient(0,171,0,710);
  grad.addColorStop(0,'#ffedbb');grad.addColorStop(1,warm?'#dd865a':'#468895');
  g.fillStyle=grad;g.beginPath();g.arc(256,411,188,0,Math.PI*2);g.fill();
  for(let i=0;i<64;i++){
   const y=i*7;
   g.beginPath();g.moveTo(0,432+y);g.bezierCurveTo(210,760-y*.24,297,243+y*1.76,512,455+y*.94);
   g.strokeStyle=warm?'#572a23':'#0c2135';g.lineWidth=6;g.stroke();
   g.strokeStyle=warm?'#e7aa74':'#d4b077';g.lineWidth=1.4;g.stroke();
  }
  g.fillStyle='#ffedcd';g.textAlign='center';g.font='26px Georgia';
  g.fillText('M U S E U M    /    0 1',256,90);
  g.font='71px Georgia';g.fillText('Afterglow',256,856);
  g.font='21px Georgia';g.fillText('L I G H T      +      F O R M',256,935);
  const map=new T.CanvasTexture(canvas);map.colorSpace=T.SRGBColorSpace;map.anisotropy=4;
  const mat=new T.MeshBasicMaterial({map,color:new T.Color(1.72,1.41,1.16)});
  stock.set(series,mat);return mat;
 }
 return (series,x,y,z,width,angle=0)=>{
  f.geo(new T.PlaneGeometry(width,width*2).rotateY(angle).translate(x,y,z),ink(series));
 };
}
