import * as T from './three.module.min.js';

export async function readJSON(url,signal){
 const response=await fetch(url,{signal,cache:'no-store'});
 if(!response.ok)throw Error('HTTP '+response.status);
 return response.json();
}

export async function localImage(url,signal){
 if(!url||!url.startsWith('/api/'))return null;
 try{
  const r=await fetch(url,{signal,cache:'no-store'});
  if(!r.ok||r.headers.get('content-type')?.includes('svg'))return null;
  const image=await createImageBitmap(await r.blob());
  if(signal.aborted){image.close();return null}
  return image;
 }catch{return null}
}

export function canvasTexture(w,h,paint){
 const canvas=document.createElement('canvas');
 canvas.width=w;canvas.height=h;
 paint(canvas.getContext('2d'),w,h);
 const map=new T.CanvasTexture(canvas);
 map.colorSpace=T.SRGBColorSpace;map.anisotropy=4;
 return map;
}

export function mount(scene,placement,map,action){
 const {x,y,z,w,h,a=0}=placement;
 const plane=new T.Mesh(new T.PlaneGeometry(w,h),new T.MeshBasicMaterial({map,toneMapped:false}));
 plane.position.set(x+.052*Math.sin(a),y,z+.052*Math.cos(a));
 plane.rotation.y=a;
 plane.userData.action=action;
 scene.add(plane);return plane;
}

export function plaque(g,w,h){
 const grad=g.createLinearGradient(0,0,w,h);
 grad.addColorStop(0,'#43383b');grad.addColorStop(.46,'#201d26');grad.addColorStop(1,'#36232a');
 g.fillStyle=grad;g.fillRect(0,0,w,h);
 g.strokeStyle='#bf996c';g.lineWidth=2;g.strokeRect(16,16,w-32,h-32);
 g.textAlign='center';g.textBaseline='middle';g.fillStyle='#ffe9c0';
}

export function textLine(g,label,x,y,width,size,font='"Microsoft YaHei",sans-serif',color='#ffeac8'){
 g.fillStyle=color;g.font=size+'px '+font;
 g.fillText(String(label||''),x,y,width);
}

export function placeImage(g,image,x,y,w,h){
 const k=Math.min(w/image.width,h/image.height);
 const dw=k*image.width,dh=k*image.height;
 g.drawImage(image,x+(w-dw)/2,y+(h-dh)/2,dw,dh);
}

export function reception(scene,context,signal){
 const {lot,api,wake}=context;
 const summary=readJSON(api('summary'),signal).catch(()=>null);
 const portraits=readJSON('/api/studio/chrono-city/s1/portraits',signal).catch(()=>null);
 const pickables=[];
 function panel(placement,map,action){
  const plane=mount(scene,placement,map,action);
  if(action)pickables.push(plane);
 }
 panel({x:8.57,y:1.54,z:3.72,w:.84,h:1.22,a:-1.14},
  canvasTexture(512,736,(g,w,h)=>{
   plaque(g,w,h);
   textLine(g,'S1',w/2,110,400,88,'Georgia');
   textLine(g,'楼 层 导 览',w/2,212,420,47);
   for(const [i,label] of context.labels.entries())textLine(g,label,w/2,310+i*70,450,32);
   textLine(g,'E   /   选择楼层',w/2,665,440,29);
  }),{label:'楼层导览',target:'directory'});
 summary.then(data=>{
  if(signal.aborted)return;
  const title='接 待 处　　 /　　 R E C E P T I O N';
  panel({x:0,y:1.51,z:-5.79,w:4.6,h:.54},canvasTexture(1152,136,(g,w,h)=>{
   plaque(g,w,h);textLine(g,title,w/2,72,w-68,55);
  }),{label:'楼层导览',target:'directory'});
  panel({x:-5.04,y:2.13,z:-2.02,w:1.94,h:3.17,a:.43},canvasTexture(640,1046,(g,w,h)=>{
   plaque(g,w,h);
   textLine(g,'映 藏　 /　 ARCHIVE',w/2,126,w-90,33);
   textLine(g,lot.tenant.name,w/2,253,w-76,58,'Georgia');
   g.fillStyle='#c3a275';g.fillRect(80,333,w-160,2);
   for(const [i,label] of ['本地作品','关联演员'].entries()){
    const value=i?data?.actors:data?.works;
    textLine(g,value==null?'—':String(value),w/2,467+232*i,w-90,116,'Georgia');
    textLine(g,label,w/2,566+232*i,w-90,39);
   }
   textLine(g,'1F    /    GRAND  LOBBY',w/2,948,w-60,29,'Georgia');
  }),{target:'directory',label:'楼层导览'});
  wake();
 });
 portraits.then(async data=>{
  if(signal.aborted)return;
  const person=data?.items?.slice().sort((a,b)=>b.count-a.count)[0];
  const image=await localImage(person?.avatar,signal);
  if(signal.aborted){image?.close();return}
  const map=canvasTexture(768,1254,(g,w,h)=>{
   plaque(g,w,h);
   textLine(g,'S1     /     P O R T R A I T S',w/2,103,w-78,36,'Georgia');
   if(image)placeImage(g,image,36,173,w-72,798);
   else textLine(g,'S1',w/2,546,w-70,290,'Georgia');
   textLine(g,person?.name||'演员档案',w/2,1049,w-82,57);
   if(person?.original!==person?.name)textLine(g,person?.original,w/2,1118,w-70,32);
   textLine(g,'3F    /    演 员 厅',w/2,1185,w-80,28);
  });
  image?.close();
  panel({x:5.04,y:2.13,z:-2.02,w:1.94,h:3.17,a:-.43},map,{label:'前往演员厅',target:'gallery'});
  wake();
 });
 return pickables;
}
