import * as T from '../three.module.min.js';

function board(width,height,paint,own){
 const c=document.createElement('canvas');
 c.width=width;c.height=height;
 const g=c.getContext('2d');
 g.fillStyle='#122d2b';g.fillRect(0,0,width,height);
 g.textBaseline='middle';g.textAlign='center';
 const line=(text,y,size,ink='#f3d69e',font='Georgia')=>{
  g.fillStyle=ink;g.font=size+'px '+font;
  g.fillText(text,width/2,y,width*.91);
 };
 const rule=(y,w=width*.74)=>{
  g.fillStyle='#af8b55';g.fillRect((width-w)/2,y,w,2);
 };
 paint(g,line,rule);
 const t=new T.CanvasTexture(c);
 t.colorSpace=T.SRGBColorSpace;t.anisotropy=8;
 own.add(t);
 return t;
}

export function foil(own){
 const names=['STILL','NORTH','FORM','TIDE','VOLUME','SAND','LUMEN','FOLIO',
   'GARDENS','MODERN','ARCHES','HORIZON','GALLERY','STUDIES','DUSK','LIGHT'];
 return board(1024,1024,(g)=>{
  g.fillStyle='black';g.fillRect(0,0,1024,1024);
  names.forEach((name,i)=>{
   g.save();g.translate((i%8)*128+64,Math.floor(i/8)*512+256);
   g.fillStyle='white';g.lineWidth=5;g.strokeStyle='white';
   for(const y of [-215,193])g.fillRect(-44,y,88,5);
   if(i%3!==0)g.fillRect(-44,-203,88,3);
   if(i%2){
    g.font='29px Georgia';g.fillText('0'+(i%8+1),0,150);
    g.rotate(Math.PI/2);g.font='bold 52px Georgia';g.fillText(name,-41,0,273);
   }else{
    g.font='37px Georgia';
    [...name].forEach((c,j)=>g.fillText(c,0,-148+40*j));
    g.beginPath();g.arc(0,153,16,0,Math.PI*2);g.stroke();
   }
   g.restore();
  });
 },own);
}

// A coordinated set of prints and matching book jackets, one atlas and one
// draw per tier. The edges and thickness of the books are in the library mesh.
function editions(root,own){
 const atlas=board(1536,512,g=>{
  const paper=['#f2d6aa','#20403c','#bd5135','#d2cbc0'];
  const ink=['#6c352d','#f4cc98','#ffedce','#202f4c'];
  for(let i=0;i<4;i++){
   g.save();g.translate(384*i,0);
   g.beginPath();g.rect(0,0,384,512);g.clip();
   g.fillStyle=paper[i];g.fillRect(0,0,384,512);
   g.strokeStyle=ink[i];g.lineWidth=2;g.strokeRect(13,13,358,486);
   g.fillStyle=ink[i];g.font='42px Georgia';
   g.fillText(['S T I L L','N O R T H','F O R M','T I D E'][i],192,76);
   g.font='16px Georgia';g.fillText('FOLIO    /    ÉDITIONS     0'+(i+1),192,465);
   if(i===0||i===3){
    g.fillStyle=i===0?'#b5442c':'#dc8137';g.beginPath();g.arc(i?251:128,209,53,0,Math.PI*2);g.fill();
    for(let k=0;k<6;k++){
     g.fillStyle=ink[i];g.globalAlpha=.33+k*.108;g.beginPath();g.moveTo(28,427);
     for(let x=28;x<357;x+=3)g.lineTo(x,239+26*k+
      (i?19:41)*Math.sin(k*3+x*(i?.029:.015))+9*Math.cos(.046*x+3*k));
     g.lineTo(356,427);g.fill();
    }
   }else if(i===1){
    for(let k=0;k<19;k++){
     g.beginPath();g.ellipse(192,271,35+k*1.3,146,k*.165,0,2*Math.PI);g.stroke();
    }
   }else{
    for(let k=0;k<5;k++){
     g.fillStyle=k%2?'#323941':ink[i];g.beginPath();
     g.arc(192,221+32*k,126-19*k,Math.PI,Math.PI*2);g.lineTo(318-19*k,426);
     g.lineTo(66+19*k,426);g.closePath();g.fill();
    }
   }
   g.restore();
  }
 },own);
 printBatch(root,own,atlas,'middle',[{xs:[-5.5965,-4.5175,-3.4385],w:.278,h:.391,y:1.677,z:-1.037}]);
 printBatch(root,own,atlas,'base',[{xs:[-12.58,-8.69,8.69,12.58],w:1.467,h:1.962,y:2.463,z:-1.648}]);
}

function printBatch(root,own,map,tier,rows){
 const positions=[],uv=[],indices=[];
 for(const {xs,w,h,y,z,low=0,high=1} of rows){
  xs.forEach((x,j)=>{
   const start=positions.length/3;
   for(const [u,v] of [[0,0],[1,0],[1,1],[0,1]]){
    positions.push(x+(u-.5)*w,y+(v-.5)*h,z);
    uv.push((j+.005+u*.99)/4,low+(.005+v*.99)*(high-low));
   }
   indices.push(start,start+1,start+2,start+2,start+3,start);
  });
 }
 const g=new T.BufferGeometry();
 g.setAttribute('position',new T.Float32BufferAttribute(positions,3));
 g.setAttribute('uv',new T.Float32BufferAttribute(uv,2));
 g.setIndex(indices);
 const m=new T.MeshBasicMaterial({map,color:new T.Color(1.47,1.25,1.04)});
 const obj=new T.Mesh(g,m);obj.name='promenade_'+tier+'_prints';
 root.add(obj);own.add(m);own.add(g);
}

function counterLabels(root,own){
 const labels=board(1024,384,g=>{
  for(let i=0;i<4;i++){
   g.save();g.translate(256*i,0);
   g.fillStyle='#e6c998';g.fillRect(0,0,256,128);
   g.fillStyle='#472922';g.font='bold 28px Georgia';
   g.fillText(['Cacao','Citron','Fraise','Praliné'][i],128,43);
   g.fillRect(101,69,54,2);g.font='23px Georgia';
   g.fillText('LUMEN     /     0'+(i+4),128,97);
   g.fillStyle=i%2?'#144038':'#59222c';g.fillRect(0,128,256,256);
   g.strokeStyle='#e8c795';g.lineWidth=3;g.strokeRect(10,138,236,236);
   g.fillStyle='#ffe0ad';g.font='bold 29px Georgia';g.fillText('L U M E N',128,186);
   g.beginPath();g.ellipse(128,250,34,24,-.68,0,2*Math.PI);g.stroke();
   g.beginPath();g.moveTo(105,272);g.bezierCurveTo(143,263,113,237,151,228);g.stroke();
   g.font='26px Georgia';g.fillText(['Alba','Crema','Moka','Notte'][i],128,324);
   g.restore();
  }
 },own);
 printBatch(root,own,labels,'near',[
  {xs:[0,1,2,3].map(i=>4.647+(i-1.5)*.773),w:.156,h:.078,y:1.099,z:-.836,low:2/3},
  {xs:[0,1,2,3].map(i=>-4.148+.307*i),w:.126,h:.143,y:1.232,z:-.896,high:2/3}
 ]);
}

// All coordinates are local. The name is resolved from the existing lot at launch.
export function decorate(root,style,tenant,textures,f,own,folio=false){
 function panel(map,x,y,z,w,h,gain=1,angle=0){
  const m=new T.MeshBasicMaterial({map,color:new T.Color(gain,gain*.95,gain*.87)});
  const mesh=new T.Mesh(new T.PlaneGeometry(w,h),m);
  mesh.position.set(x,y,z);mesh.rotation.y=angle;
  mesh.name='promenade_base_graphic';
  root.add(mesh);own.add(m);own.add(mesh.geometry);
  return mesh;
 }
 // Enamel lettering on the outside of the moving leaves. Use a masked film,
 // so the rear glass cannot sort in front of the small printed strokes.
 const seal=board(512,512,(g,line)=>{
  g.clearRect(0,0,512,512);
  g.strokeStyle='#efd4a5';g.lineWidth=4;
  for(const r of [79,88]){
   g.beginPath();g.arc(256,156,r,0,Math.PI*2);g.stroke();
  }
  line(style===1?'L':'F',158,97);
  line(style===1?'L U M E N':'F O L I O',308,58);
  line(style===1?'08:00   —   22:00':'10:00   —   21:00',390,37);
 },own);
 const decal=panel(seal,.678,1.783,-.497,.439,.439,1.29);
 decal.name='promenade_near_graphic';
 decal.material.alphaTest=.41;decal.material.alphaToCoverage=true;
 if(style===3){
  if(folio){
   // Only the tenant line is enamel artwork. The letters above are cast in Blender.
   const tenantPlate=board(1024,96,(g,line)=>{
    g.fillStyle='#501d25';g.fillRect(0,0,1024,96);
    line((tenant?tenant+'   /   ':'')+'ART   ·   BOOKS',49,62,'#ffe8ba','"Segoe UI", sans-serif');
   },own);
   panel(tenantPlate,0,4.091,.341,2.94,.251,1.96);
   editions(root,own);
   return;
  }
  const title=board(1024,288,(g,line,rule)=>{
   g.fillStyle='#501d25';g.fillRect(0,0,1024,288);
   line('F O L I O',105,144,'#ffe2ab');
   rule(190,183);
   line((tenant?tenant+'    /    ':'')+'ART    ·    BOOKS',234,41,'#ecd5b0','"Segoe UI", sans-serif');
  },own);
  panel(title,0,4.456,.34,4.046,1.113,2.07);
  panel(textures.library||f.foyer,0,2.458,-2.117,13.98,4.552,1.92);
  editions(root,own);
  return;
 }
 counterLabels(root,own);
 const sign=board(1536,256,(g,line,rule)=>{
  line('L U M E N',89,129,'#ffe8bb');
  rule(167,151);
  line((tenant?tenant+'    /    ':'')+'CAFÉ    ·    PÂTISSERIE',212,39,'#d4bb8f','"Segoe UI", sans-serif');
 },own);
 panel(sign,0,4.422,.207,5.633,.933,1.9);
 const menu=board(768,1024,(g,line,rule)=>{
  g.strokeStyle='#977548';g.lineWidth=3;g.strokeRect(24,24,720,976);
  line('L U M E N',154,73);rule(227);
  line('COFFEE   &   PASTRY',291,28);
  const items=['Espresso','Flat white','Hand drip','Café au lait','Lemon tart','Madeleine'];
  items.forEach((name,i)=>{
   g.font='40px Georgia';g.fillStyle='#ebd9bc';g.textAlign='left';
   g.fillText(name,109,405+75*i);
   g.textAlign='right';g.fillText(['04','06','05','06','07','03'][i],659,405+75*i);
  });
  g.textAlign='center';rule(865);line('08   —   22',928,31);
 },own);
 panel(menu,-9.68,2.414,-1.838,2.155,2.775,1.26);
 panel(textures.cafe||f.roastery,0,2.478,-2.108,14.29,4.59,1.89);
 panel(f.roastery,9.641,2.464,-2.064,5.11,4.522,1.43);
}
