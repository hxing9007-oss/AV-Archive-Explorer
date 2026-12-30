(() => {
 'use strict';
 const endpoint='/api/studio/actor-avatar-settings';
 let state={hidden:true,version:-1},pending=false,stream=null;
 function render(){
  document.querySelectorAll('[data-actor-avatar]').forEach(slot=>{
   const url=slot.dataset.actorAvatar;
   let image=slot.querySelector('[data-actor-avatar-image]');
   const initial=slot.querySelector('[data-actor-avatar-initial]');
   if(state.hidden||!url){image?.remove();if(initial)initial.hidden=false;}
   else{
    if(initial)initial.hidden=true;
    if(!image){
     image=document.createElement('img');image.dataset.actorAvatarImage='';image.loading='lazy';image.alt=slot.dataset.avatarLabel||'演员头像';
     image.onerror=()=>{image.remove();if(initial)initial.hidden=false;};
     image.src=url;slot.prepend(image);
    }
   }
  });
  document.querySelectorAll('[data-actor-avatar-toggle]').forEach(button=>{
   button.disabled=pending;button.setAttribute('aria-pressed',String(state.hidden));
   button.textContent=pending?'正在保存…':state.hidden?'头像已隐藏 · 显示头像':'隐藏演员头像';
   button.title='演员中心与演员档案共用此设置，与作品封面、剧照独立';
  });
 }
 function apply(value){if(typeof value.hidden==='boolean'&&Number.isSafeInteger(value.version)&&value.version>=state.version){state=value;render();}}
 async function request(options){const r=await fetch(endpoint,{cache:'no-store',...options});if(!r.ok)throw Error('演员头像设置保存失败，请重试');return r.json();}
 async function refresh(){try{apply(await request());}catch{}}
 async function toggle(){
  if(pending)return;pending=true;render();
  try{apply(await request({method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({hidden:!state.hidden})}));}
  catch(e){window.StudioBridge?.toast(e.message);}
  finally{pending=false;render();}
 }
 function bind(){
  document.querySelectorAll('[data-actor-avatar-toggle]').forEach(button=>{button.onclick=toggle;});render();
 }
 function connect(){
  if(stream||!window.EventSource)return;
  stream=new EventSource('/api/studio/actor-avatar-events');
  stream.onmessage=e=>{try{apply(JSON.parse(e.data));}catch{}};
 }
 window.ActorAvatarView={bind,get hidden(){return state.hidden;}};
 window.addEventListener('pagehide',()=>{stream?.close();stream=null;});
 window.addEventListener('pageshow',()=>{connect();refresh();});
 document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh();});
 if(!window.EventSource)setInterval(()=>{if(!document.hidden)refresh();},5000);
 connect();refresh();
})();
