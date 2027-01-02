import {readJSON} from './exhibit.js';

const $=id=>document.getElementById(id);
function el(tag,text,className){
 const node=document.createElement(tag);
 if(text!=null)node.textContent=text;
 if(className)node.className=className;
 return node;
}
function original(node,primary,ja){
 if(ja&&ja!==primary){
  const line=el('div',ja,'original');line.lang='ja';node.append(line);
 }
}
function link(text,url){
 const a=el('a',text);a.href=url;a.target='_blank';a.rel='noopener';return a;
}
function control(text,run){
 const b=el('button',text);b.onclick=run;return b;
}
function metadata(parent){
 const dl=el('dl');parent.append(dl);
 return (key,primary,ja)=>{
  if(!primary&&!ja)return;
  const dd=el('dd',primary||ja);original(dd,primary||ja,ja);
  dl.append(el('dt',key),dd);
 };
}

async function workInfo(item,text,links,signal){
 const code=encodeURIComponent(item.code);
 const data=await readJSON('/api/library/works/'+code,signal);
 if(signal.aborted)return;
 text.replaceChildren();
 $('recordKind').textContent=data.display_code||item.catalog_code||item.code;
 const name=data.title_zh||data.title||data.title_ja||item.code;
 $('recordName').textContent=name;
 original(text,name,data.title_ja||data.title);
 const line=metadata(text);
 line('发行日期',data.release_date||'未标注');
 line('时长',data.duration);
 for(const [key,label] of [['studio','厂商'],['publisher','发行商'],['series','系列'],['director','导演']]){
  const value=data[key+'_label'];
  line(label,value?.zh||data[key],value?.ja||data[key]);
 }
 const labels=(rows,lang)=>rows?.map(item=>item[lang]||item.original).filter(Boolean).join('、');
 line('演员',labels(data.performer_labels,'zh')||data.performers?.join('、'),labels(data.performer_labels,'ja'));
 line('类别',labels(data.genre_labels,'zh')||data.genres?.join('、'),labels(data.genre_labels,'ja'));
 line('收藏',data.favorite?'已收藏':'未收藏');
 const intro=data.summary_zh||data.description||data.summary_ja||data.summary_original;
 if(intro)text.append(el('p',intro));
 original(text,intro,data.summary_ja||data.summary_original);
 links.append(link('打开作品档案 ↗','/works/'+code));
}

export function recordViewer(camera,context,ordered){
 const dialog=$('record'),text=$('recordText'),links=$('recordLinks');
 const prev=$('prevRecord'),next=$('nextRecord');
 let request,back,frame,current;
 function restore(){
  request?.abort();
  if(back){
   camera.position.copy(back.position);camera.quaternion.copy(back.quaternion);
   camera.clearViewOffset();back=null;frame=null;current=null;
   context.clearMotion();context.wake();
  }
 }
 function close(){
  if(dialog.open)dialog.close();
  restore();
 }
 function frameView(){
  if(!frame)return;
  const rect=dialog.getBoundingClientRect();
  const narrow=innerWidth<=820;
  const width=narrow?innerWidth:Math.max(200,rect.left);
  const height=narrow?Math.max(100,rect.top):innerHeight;
  const pixels=Math.min(width/(frame.w+.61),height/(frame.h+(frame.caption?1.38:.62)));
  const distance=Math.min(5.1,innerHeight/(2*Math.tan(camera.fov*Math.PI/360)*pixels));
  const {x,y,z,a=0}=frame;
  camera.position.set(x+Math.sin(a)*distance,y-(frame.caption ? .36 : 0),z+Math.cos(a)*distance);
  camera.rotation.set(.005,a,0);
  camera.setViewOffset(innerWidth,innerHeight,(innerWidth-width)/2,(innerHeight-height)/2,innerWidth,innerHeight);
 }
 const watch=new ResizeObserver(()=>{if(frame&&dialog.open)context.wake()});
 function show(action){
  request?.abort();request=new AbortController();
  const {signal}=request;
  const {slot,item}=action;
  back??={position:camera.position.clone(),quaternion:camera.quaternion.clone()};
  frame=slot;current=action;
  prev.hidden=next.hidden=ordered.filter(Boolean).length<2;
  text.parentElement.scrollTop=0;
  $('recordName').textContent=item.title_zh||item.title||item.name||item.code;
  $('recordKind').textContent=item.code||'演员档案';
  text.replaceChildren(el('p','正在读取本地资料…'));
  links.replaceChildren();
  if(!dialog.open)dialog.showModal();
  context.clearMotion();context.wake();
  async function read(){
   if(item.code)await workInfo(item,text,links,signal);
   else{
    text.replaceChildren();original(text,item.name,item.original);
    const line=metadata(text);
    line('厂商',context.lot.tenant.name);line('关联作品',String(item.count)+' 部');
    const criteria={...action.credits,actor:item.id,actorName:item.name};
    if(criteria.year!==undefined)line('发行年份',criteria.year||'未标注');
    if(criteria.prefix)line('番号前缀',criteria.prefix);
    if(criteria.series!==undefined)line('系列',criteria.series||'未标注');
    links.append(control('查看关联作品',()=>{close();context.visit('works',criteria)}),
     link('打开演员档案 ↗','/center/actors/'+item.id));
    const data=await readJSON(context.api('works',{actor:item.id,...action.credits}),signal);
    if(signal.aborted||!data.items.length)return;
    const list=el('div',null,'credits');
    list.append(el('h3','关联作品 · 按发行日期'));
    for(const work of data.items.slice(0,5)){
     const row=control(null,()=>{close();context.visit('works',{...criteria,focus:work.code})});
     row.append(el('b',work.catalog_code||work.code),el('span',work.release_date||'日期未标注'));
     const title=work.title_zh||work.title||work.title_ja;
     row.append(el('div',title));
     original(row,title,work.title_ja||work.title);
     list.append(row);
    }
    text.append(list);
   }
  }
  read().catch(()=>{if(!signal.aborted)text.replaceChildren(el('p','未能读取本地档案，请返回展厅刷新。'))});
 }
 function advance(direction){
  const list=ordered.filter(Boolean);
  if(list.length>1)show(list[(list.indexOf(current)+list.length+direction)%list.length]);
 }
 function start(){
  watch.observe(dialog);
  prev.onclick=()=>advance(-1);next.onclick=()=>advance(1);
  dialog.onkeydown=e=>{
   if(e.code==='ArrowLeft'||e.code==='ArrowRight'){
    e.preventDefault();advance(e.code==='ArrowLeft'?-1:1);
   }
  };
  $('closeRecord').onclick=close;
  dialog.oncancel=e=>{e.preventDefault();close()};
  dialog.onclick=e=>{
   if(e.target!==dialog)return;
   const r=dialog.getBoundingClientRect();
   if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)close();
  };
 }
 function dispose(){
  watch.disconnect();close();
  prev.onclick=next.onclick=dialog.onkeydown=null;
  $('closeRecord').onclick=dialog.oncancel=dialog.onclick=null;
  links.replaceChildren();text.replaceChildren();
 }
 return {show,frameView,start,dispose,close,get active(){return !!frame}};
}
