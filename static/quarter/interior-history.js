import * as T from './three.module.min.js';
import {canvasTexture,mount,plaque,readJSON,textLine} from './exhibit.js';
import {clearPrints} from './interior-exhibits.js';
import {catalogue,columns,pageOf,sections} from './archive-index.mjs';

const $=id=>document.getElementById(id);

function chronicle(entry,kind){
 return canvasTexture(512,496,(g,w,h)=>{
  plaque(g,w,h);
  textLine(g,kind==='prefix'?'番 号   /   P R E F I X':'系 列   /   S E R I E S',w/2,70,w-64,27);
  g.fillStyle='#bf996c';g.fillRect(132,113,248,2);
  const parts=Array.from(entry.name);
  const lineSize=Math.max(11,Math.ceil(parts.length/3));
  const rows=[];
  for(let i=0;i<parts.length;i+=lineSize)rows.push(parts.slice(i,i+lineSize).join(''));
  const size=kind==='prefix'?83:rows.length===1?46:35;
  for(const [i,v] of rows.entries())textLine(g,v,w/2,(entry.ja?213:239)+48*(i-(rows.length-1)/2),440,size);
  if(entry.ja)textLine(g,entry.ja,w/2,322,440,26,undefined,'#e0c9dc');
  g.fillStyle='#bf996c';g.fillRect(132,361,248,2);
  textLine(g,entry.count+' 部作品',w/2,416,w-64,37);
 });
}
function guide(entry,kind,slot){
 return {slot,target:'works',filter:{[kind]:entry.value},
  label:entry.name+' · '+entry.count+' 部  /  前往作品厅'};
}
function timeline(scene,entries){
 const parts=[];
 const actions=entries.map(entry=>guide(entry,'year',{x:entry.x,y:.603,z:-6.159,w:.934,h:.59,a:0}));
 // Model one bevelled square column, then instance the bodies, caps and
 // bronze mounts. Picking uses the instance index to retrieve the real year.
 const bevel=new T.Shape(),c=.368;
 bevel.moveTo(-.5,-c);
 for(const [x,z] of [[-c,-.5],[c,-.5],[.5,-c],[.5,c],[c,.5],[-c,.5],[-.5,c]])bevel.lineTo(x,z);
 bevel.closePath();
 const column=new T.ExtrudeGeometry(bevel,{depth:1,bevelEnabled:false}).rotateX(-Math.PI/2).translate(0,-.5,0);
 function batch(geometry,props,make){
  const mesh=new T.InstancedMesh(geometry,new T.MeshStandardMaterial(props),entries.length);
  for(const [i,entry] of entries.entries()){
   const [width,height,depth,y,z,color]=make(entry);
   mesh.setMatrixAt(i,new T.Matrix4().makeScale(width,height,depth).setPosition(entry.x,y,z));
   mesh.setColorAt(i,new T.Color(color));
  }
  mesh.userData.actions=actions;
  parts.push(mesh);scene.add(mesh);
 }
 batch(column,{roughness:.23,metalness:.66},
  ({height,value})=>[.706,height,.73,1.13+height/2,-6.953,value?0xd09a65:0xb2a5cd]);
 batch(column.clone(),{roughness:.28,metalness:.61,emissive:0xeeaa58},
  ({height})=>[.744,.033,.777,1.14+height,-6.953,0xfff1cd]);
 batch(new T.BoxGeometry(),{roughness:.39,metalness:.76},()=>[.989,.656,.075,.603,-6.177,0xeab46f]);
 for(const [i,{count,name,value}] of entries.entries()){
  const action=actions[i];
  parts.push(mount(scene,action.slot,canvasTexture(384,224,(g,w,h)=>{
   plaque(g,w,h);
   textLine(g,name,w/2,81,w-50,value?77:46,value?'Georgia':undefined);
   textLine(g,count+' 部',w/2,165,w-42,43,undefined,'#e7c99a');
  }),action));
 }
 return parts;
}

export function chronology(scene,camera,slots,context){
 const panels=[],originals={series:[],prefix:[],year:[]};
 const group=$('archiveGroup'),find=$('archiveFind'),form=find.querySelector('form');
 const bar=$('exhibitBar'),back=$('pageBack'),next=$('pageNext');
 const locate=$('filter'),reload=$('requery'),summary=$('selection');
 let data,task,kind='series';
 const page={prefix:1,year:1,series:1};
 function show(key){
  const rows=pageOf(data[key],key,page[key]);
  page[key]=rows.page;
  const previous=originals[key];
  for(const mesh of previous){
   const i=panels.indexOf(mesh);
   if(i>=0)panels.splice(i,1);
  }
  clearPrints(previous);
  if(key==='year'){
   const max=Math.max(1,...data.year.map(entry=>entry.count));
   if(rows.items.length)previous.push(...timeline(scene,columns(rows.items,max)));
  }else{
   for(const [i,entry] of rows.items.entries()){
    const slot=slots.find(s=>s.kind===key&&s.number===i);
    previous.push(mount(scene,slot,chronicle(entry,key),guide(entry,key,slot)));
   }
  }
  panels.push(...previous);
  if(key===kind){
   summary.textContent=data[key].length?rows.page+' / '+rows.pages+'　共 '+data[key].length+' 项':'本地暂无记录';
   summary.title=sections[key].name;
   back.disabled=rows.page<=1;next.disabled=rows.page>=rows.pages;
   locate.disabled=!data[key].length;
  }
  context.wake();
 }
 async function refresh(force=false){
  task?.abort();task=new AbortController();
  const {signal}=task;
  summary.textContent='正在整理年表…';
  back.disabled=next.disabled=locate.disabled=group.disabled=true;
  try{
   const result=await readJSON(context.api('inventory',{refresh:force}),signal);
   if(signal.aborted)return;
   data=catalogue(result);
   for(const key of Object.keys(sections))show(key);
   group.disabled=false;
  }catch{
   if(!signal.aborted)summary.textContent='读取失败，请刷新';
  }
 }
 const query=form.elements.q,list=form.elements.index,submit=form.querySelector('[type=submit]');
 function choices(){
  list.replaceChildren();
  const search=query.value.trim().toLowerCase();
  for(const [i,entry] of data[kind].entries()){
   const title=entry.name+(entry.ja?' / '+entry.ja:'');
   if(title.toLowerCase().includes(search))list.add(new Option(title+' · '+entry.count+' 部',String(i)));
  }
  list.selectedIndex=list.length?0:-1;
  submit.disabled=!list.length;
 }
 function start(){
  bar.hidden=false;group.hidden=false;group.value=kind;group.onchange=()=>{kind=group.value;show(kind)};
  back.onclick=()=>{page[kind]--;show(kind)};
  next.onclick=()=>{page[kind]++;show(kind)};
  reload.onclick=()=>refresh(true);
  locate.textContent='查找';
  locate.onclick=()=>{
   form.querySelector('h2').textContent='查找'+sections[kind].name;
   query.value='';choices();find.showModal();query.focus();context.clearMotion();
  };
  query.oninput=choices;
  form.querySelector('button').onclick=()=>find.close();
  list.ondblclick=()=>form.requestSubmit();
  form.onsubmit=e=>{
   e.preventDefault();
   if(list.selectedIndex<0)return;
   const index=Number(list.value);
   page[kind]=1+Math.floor(index/sections[kind].size);
   show(kind);
   const target=data[kind][index];
   const {slot}=originals[kind].find(p=>p.userData.action?.filter[kind]===target.value).userData.action;
   const {x,z,a}=slot;
   const distance=kind==='year'?2.42:1.82;
   camera.position.set(x+distance*Math.sin(a),1.68,z+distance*Math.cos(a));
   camera.rotation.set(kind==='year'?-.146:0,a,0);
   find.close();context.clearMotion();context.wake();
  };
  refresh();
 }
 return {
  panels,start,frameView(){},get modal(){return find.open},
  dispose(){
   task?.abort();find.close();bar.hidden=true;group.hidden=true;
   group.onchange=back.onclick=next.onclick=locate.onclick=reload.onclick=null;
   locate.textContent='筛选';locate.disabled=false;
   query.oninput=list.ondblclick=form.onsubmit=form.querySelector('button').onclick=null;
   list.replaceChildren();clearPrints(panels);
  }
 };
}
