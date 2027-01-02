import {canvasTexture,localImage,mount,placeImage,plaque,readJSON,textLine} from './exhibit.js';
import {recordViewer} from './interior-record.js';

const $=id=>document.getElementById(id);
const label=(zh,ja)=>zh&&ja&&zh!==ja?zh+' / '+ja:(zh||ja);
function placeholder(g,w,h,item){
 plaque(g,w,h);
 textLine(g,'映 藏    /    A R C H I V E',w/2,h*.14,w*.84,31);
 textLine(g,item.catalog_code||item.code,w/2,h*.37,w*.9,82,'Georgia');
 g.fillStyle='#957954';g.fillRect(w*.27,h*.485,w*.46,2);
 const title=item.title_zh||item.title||item.title_ja;
 textLine(g,title,w/2,h*.595,w*.87,38);
 const ja=item.title_ja||item.title;
 if(ja&&ja!==title)textLine(g,ja,w/2,h*.704,w*.84,26);
 textLine(g,item.release_date||'发行日期未标注',w/2,h*.87,w*.88,33);
}
function workPrint(item,image){
 return canvasTexture(896,640,(g,w,h)=>{
  if(!image)return placeholder(g,w,h,item);
  g.fillStyle='#121018';g.fillRect(0,0,w,h);placeImage(g,image,0,0,w,h);
 });
}
function workCaption(item){
 return canvasTexture(896,116,(g,w,h)=>{
  g.fillStyle='#1d1821';g.fillRect(0,0,w,h);
  g.textBaseline='middle';g.textAlign='center';
  textLine(g,(item.catalog_code||item.code)+'    /    '+(item.release_date||'未标注'),w/2,34,w-20,43);
  textLine(g,item.title_zh||item.title||item.title_ja,w/2,85,w-26,29,undefined,'#dbc5a5');
 });
}
function display(scene,slot,item,image){
 const action={label:'查看 '+(item.catalog_code||item.code),slot,item};
 const front=mount(scene,slot,workPrint(item,image),action);
 const [x,z,y]=slot.caption;
 const nameplate=mount(scene,{x,y,z,w:2,h:.27,a:slot.a},workCaption(item),action);
 return [front,nameplate];
}
function portrait(scene,slot,item,image,credits){
 const action={label:'查看 '+item.name+' · '+item.count+' 部',slot,item,credits};
 const w=slot.hero?768:512,h=Math.round(w*slot.h/slot.w);
 const map=canvasTexture(w,h,(g,w,h)=>{
  plaque(g,w,h);
  if(image)placeImage(g,image,w*.048,h*.033,w*.904,h*.695);
  else{
   textLine(g,'S1',w/2,h*.345,w*.78,w*.29,'Georgia');
   textLine(g,'本地肖像暂缺',w/2,h*.523,w*.88,w*.055);
  }
  textLine(g,item.name,w/2,h*.792,w*.85,w*.082);
  if(item.original!==item.name)textLine(g,item.original,w/2,h*.865,w*.854,w*.049,undefined,'#e2cdea');
  textLine(g,item.count+' 部关联作品',w/2,h*.93,w*.82,w*.045,undefined,'#dbc39d');
 });
 return [mount(scene,slot,map,action)];
}
export function clearPrints(panels){
 for(const plane of panels){
  if(plane.isInstancedMesh)plane.dispose();
  plane.removeFromParent();plane.material.map?.dispose();
  plane.material.dispose();plane.geometry.dispose();
 }
 panels.length=0;
}
function options(select,title,values,selected){
 select.replaceChildren(new Option(title,''));
 for(const [value,label] of values)select.add(new Option(label,String(value)));
 select.value=String(selected??'');
}

export function exhibits(scene,camera,id,slots,context){
 const people=id==='gallery',panels=[],ordered=[];
 const viewer=recordViewer(camera,context,ordered);
 const bar=$('exhibitBar'),filters=$('filters'),form=filters.querySelector('form');
 const back=$('pageBack'),next=$('pageNext'),selection=$('selection');
 const {actorName,focus,...initial}=context.filter||{};
 let pending=focus;
 const state={page:1,...initial};
 let task,facets,alive=true;
 const fields=['q','year','prefix','series','actor','favorites'];
 function title(){
  const values=[state.q,state.year===0?'未标年份':state.year,state.prefix,
   state.series===''?'未标系列':state.series,state.actor?(actorName||'演员作品'):'',state.favorites?'已收藏':''];
  return values.filter(Boolean).join(' · ');
 }
 async function refresh(){
  task?.abort();task=new AbortController();
  const {signal}=task;
  back.disabled=next.disabled=true;
  selection.textContent='正在布展…';
  const api=context.api;
  try{
   const data=await readJSON(api(people?'actors':'works',state),signal);
   if(!alive||signal.aborted)return;
   state.page=data.page;
   clearPrints(panels);ordered.length=0;context.wake();
   const items=data.items.slice(0,slots.length);
   const startAt=!people&&items.length<3?1:0;
   const credits={};
   for(const key of ['year','series','prefix'])if(state[key]!==undefined)credits[key]=state[key];
   for(let offset=0;offset<items.length;offset+=4){
    const batch=items.slice(offset,offset+4);
    await Promise.all(batch.map(async(item,n)=>{
     const image=await localImage(people?item.avatar:item.cover,signal);
     try{
      if(!alive||signal.aborted)return;
      const i=offset+n;
      // Fill the two sight lines from the central aisle before either return wall.
      const slot=people?slots[[0,6,12,5,13,7,11,4,14,3,15,8,10,9,2,16,1,17][i]]:slots[startAt+i];
      const pair=people?portrait(scene,slot,item,image,credits):display(scene,slot,item,image);
      ordered[i]=pair[0].userData.action;
      panels.push(...pair);
     }finally{image?.close()}
    }));
    if(!alive||signal.aborted)return;
    context.wake();
   }
   const prefix=title();
   const total=data.page+' / '+data.pages+'　共 '+data.total+(people?' 位演员':' 部');
   selection.textContent=(prefix?prefix+'　':'')+(data.total?total:people?'没有匹配的演员':'没有匹配的作品');
   selection.title=selection.textContent;
   back.disabled=data.page<=1;next.disabled=data.page>=data.pages;
   if(pending){
    const action=ordered.find(a=>a.item.code===pending);
    if(action&&!viewer.active&&!filters.open)viewer.show(action);
    pending=null;
   }
  }catch(error){
   if(!signal.aborted){clearPrints(panels);selection.textContent='读取失败，请刷新';context.wake()}
  }
 }
 async function filter(){
  const signal=task.signal;
  try{
   facets??=await readJSON(context.api('inventory'),signal);
   if(!alive||signal.aborted)return;
   const inputs=form.elements;
   inputs.q.parentElement.querySelector('span').textContent=people?'演员姓名或别名':'番号或标题';
   inputs.q.placeholder=people?'输入姓名、日文原名或别名':'输入番号、中文或日文标题';
   inputs.q.value=state.q||'';
   inputs.favorites.parentElement.hidden=people;
   inputs.favorites.checked=!!state.favorites;
   options(inputs.year,'全部年份',facets.years.map(([year,n])=>[year,(year||'未标注年份')+' · '+n]),state.year);
   options(inputs.prefix,'全部前缀',facets.prefixes.map(([name,n])=>[name,name+' · '+n]),state.prefix);
   // Use indices for series so an empty string (missing label) differs from all.
   options(inputs.series,'全部系列',facets.series.map((s,i)=>[i,(label(s.zh,s.original)||'未标注系列')+' · '+s.count]),
    state.series===undefined?'':facets.series.findIndex(s=>s.original===state.series));
   inputs.actor.parentElement.hidden=!state.actor;
   if(state.actor)options(inputs.actor,'全部演员',[[state.actor,actorName||'仅当前演员']],state.actor);
   else inputs.actor.replaceChildren();
   filters.showModal();inputs.q.focus();context.clearMotion();
  }catch{if(!signal.aborted)selection.textContent='筛选不可用，请刷新'}
 }
 function start(){
  viewer.start();bar.hidden=false;
  back.onclick=()=>{state.page--;refresh()};
  next.onclick=()=>{state.page++;refresh()};
  $('filter').onclick=filter;
  $('requery').onclick=async()=>{
   facets=null;
   try{await readJSON(context.api('inventory',{refresh:true}),task.signal)}catch{}
   if(alive)refresh();
  };
  form.querySelector('[data-clear]').onclick=()=>{
   for(const name of fields)delete state[name];
   state.page=1;filters.close();refresh();
  };
  form.onsubmit=e=>{
   e.preventDefault();
   const formData=new FormData(form);
   for(const name of fields){
    const value=formData.get(name);
    if(!value)delete state[name];
    else if(name==='series')state.series=facets.series[Number(value)].original;
    else if(name==='favorites')state.favorites=true;
    else if(name==='year'||name==='actor')state[name]=Number(value);
    else state[name]=value.trim();
   }
   state.page=1;filters.close();refresh();
  };
  refresh();
 }
 return {
  panels,start,frameView:viewer.frameView,
  open(action){viewer.show(action)},
  get modal(){return filters.open||viewer.active},
  dispose(){
   alive=false;task?.abort();viewer.dispose();
   filters.close();bar.hidden=true;
   back.onclick=next.onclick=$('filter').onclick=$('requery').onclick=null;
   form.querySelector('[data-clear]').onclick=form.onsubmit=null;
   clearPrints(panels);
  }
 };
}
