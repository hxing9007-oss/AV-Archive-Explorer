(() => {
 'use strict';
 const prefix='library-return:',entryKey='libraryEntry',routeKey='library-route-entries',maxAge=24*60*60*1000;
 const adapters=new Map();
 const embedded=window.parent!==window;
 const localURL=value=>{try{const u=new URL(value,location.origin);return u.origin===location.origin&&(/^\/center\//.test(u.pathname)||u.pathname==='/browse'||u.pathname==='/')?u:null;}catch{return null;}};
 const pathOf=url=>url.pathname+url.search+url.hash;
 function read(id){
  if(!/^[a-zA-Z0-9-]{1,80}$/.test(id||''))return null;
  try{const value=JSON.parse(sessionStorage.getItem(prefix+id));return value&&localURL(value.url)&&Date.now()-value.time<maxAge?value:null;}catch{return null;}
 }
 function write(id,value){
  try{
   const keys=[];for(let i=0;i<sessionStorage.length;i++){const k=sessionStorage.key(i);if(k.startsWith(prefix))keys.push(k);}
   for(const k of keys)if(!read(k.slice(prefix.length)))sessionStorage.removeItem(k);
   if(keys.length>30)for(const k of keys.sort((a,b)=>(read(a.slice(prefix.length))?.time||0)-(read(b.slice(prefix.length))?.time||0)).slice(0,keys.length-30))sessionStorage.removeItem(k);
   sessionStorage.setItem(prefix+id,JSON.stringify(value));
  }catch{}
 }
 const currentURL=new URL(location.href),resume=currentURL.searchParams.get('resume');
 if(resume)currentURL.searchParams.delete('resume');
 let entry=(resume&&read(resume)?.url===pathOf(currentURL)?resume:null)||history.state?.[entryKey]||crypto.randomUUID();
 try{history.replaceState({...history.state,[entryKey]:entry},'',pathOf(currentURL));}catch{}
 let initial=read(entry),pending=!!initial,deadline=null,highlighted=null,rendered=false,anchoredDeparture=false;
 const root=document.documentElement;
 if(pending&&!embedded){root.classList.add('restoring-library-position');deadline=setTimeout(()=>restore(true),2200);}
 if(!embedded&&localURL(location.href))history.scrollRestoration='manual';
 function snapshots(){const result={};for(const [name,capture] of adapters){try{result[name]=capture();}catch{}}return result;}
 function frameState(url){const frame=initial?.frames?.find(f=>f.url===url);return frame?.state||{};}
 function state(name){
  let saved=initial?.state;
  if(embedded){try{saved=parent.LibraryNavigation?.frameState(pathOf(currentURL));}catch{}}
  try{return saved?.[name]?JSON.parse(JSON.stringify(saved[name])):null;}catch{return null;}
 }
 function findCard(code,ordinal=0){const cards=[...document.querySelectorAll('[data-work],[data-work-card]')].filter(el=>(el.dataset.work||el.dataset.workCard)===code);return cards[Math.min(Math.max(0,Number(ordinal)||0),cards.length-1)];}
 function anchor(code){
   if(initial?.kind==='actor'){
    const element=[...document.querySelectorAll('[data-actor-card]')].find(el=>el.dataset.actorCard===String(initial.actorId));
    return element?{element,y:element.getBoundingClientRect().top+scrollY}:null;
   }
  const deckId=Number(initial?.state?.['actor-deck']?.id);
  const pile=deckId&&document.querySelector(`[data-actor-card="${deckId}"] .actor-deck-pile`);
  const own=pile?[...pile.querySelectorAll('[data-work]')].find(el=>el.dataset.work===code):findCard(code,initial?.ordinal);
  if(own)return {element:own,y:own.getBoundingClientRect().top+scrollY};
  const frame=document.getElementById('actor-works-browser');
  try{const el=frame?.contentWindow.LibraryNavigation?.findCard(code,initial?.ordinal);if(el)return {element:el,y:frame.getBoundingClientRect().top+scrollY+el.getBoundingClientRect().top};}catch{}
  return null;
 }
 function finishRestore(reveal=true){
  pending=false;clearTimeout(deadline);root.classList.remove('restoring-library-position');
  if(reveal)window.PageMotion?.restored?.();
 }
 function restore(fallback=false){
  if(!pending||!initial||embedded)return;
  if(initial.kind==='page'){
   if(!rendered&&!fallback)return;
   window.scrollTo({top:Math.max(0,initial.scrollY||0),behavior:'instant'});
   finishRestore();return;
  }
  const target=anchor(initial.code),frame=document.getElementById('actor-works-browser');
  // An actor browser expands after its asynchronous list has been rendered.
  const available=target&&(!frame||target.element.ownerDocument===document||frame.clientHeight>=target.element.getBoundingClientRect().bottom-2);
  if(available){
   const top=target.element.closest('dialog')?Math.max(0,initial.scrollY||0):Math.max(0,target.y-(Number.isFinite(initial.offset)?initial.offset:24));
   window.scrollTo({top,behavior:'instant'});
   if(highlighted!==target.element){highlighted=target.element;highlighted.classList.add('work-returned');setTimeout(()=>highlighted?.classList.remove('work-returned'),2600);}
   finishRestore();
  }else if(fallback||rendered&&!frame){
   window.scrollTo({top:Math.max(0,initial.scrollY||0),behavior:'instant'});finishRestore();
  }
 }
 function ready(){
  rendered=true;
  if(embedded){try{parent.LibraryNavigation?.ready();}catch{}return;}
  restore();
 }
 function captureFrames(){
  const frames=[];
  const frame=document.getElementById('actor-works-browser');
  try{if(frame?.contentWindow.LibraryNavigation)frames.push({url:frame.contentWindow.location.pathname+frame.contentWindow.location.search,state:frame.contentWindow.LibraryNavigation.snapshots()});}catch{}
  return frames;
 }
 function lastRoutes(){
  try{
   const routes=JSON.parse(sessionStorage.getItem(routeKey));
   return Array.isArray(routes)?routes.filter(item=>item&&typeof item.url==='string'):[];
  }catch{return [];}
 }
 function recordRoute(value){
  try{
   const routes=lastRoutes().filter(item=>item.url!==value.url&&item.entry!==entry&&read(item.entry));
   sessionStorage.setItem(routeKey,JSON.stringify([{url:value.url,entry},...routes].slice(0,25)));
  }catch{}
 }
 function revisit(value){
  const url=localURL(value);
  if(!url)return value;
  const found=lastRoutes().find(item=>item.url===pathOf(url)&&read(item.entry)?.url===item.url);
  if(found)url.searchParams.set('resume',found.entry);
  return url.href;
 }
 function checkpoint(){
  if(embedded||pending||anchoredDeparture||!localURL(location.href))return;
  const value={url:pathOf(new URL(location.href)),time:Date.now(),kind:'page',scrollY,state:snapshots(),frames:captureFrames()};
  write(entry,value);recordRoute(value);
 }
 function remember(code,element,sourceWindow=window,actorId=null){
  if(!localURL(location.href))return null;
  const frames=captureFrames(),frame=document.getElementById('actor-works-browser');
  let offset=element?.getBoundingClientRect().top??24;
  if(sourceWindow!==window&&frame)offset+=frame.getBoundingClientRect().top;
  const matches=[...sourceWindow.document.querySelectorAll('[data-work],[data-work-card]')].filter(el=>(el.dataset.work||el.dataset.workCard)===code),ordinal=Math.max(0,matches.indexOf(element));
   const value={url:location.pathname+location.search+location.hash,time:Date.now(),kind:actorId?'actor':'work',actorId,code,ordinal,offset,scrollY,state:snapshots(),frames};
  initial=value;write(entry,value);recordRoute(value);return entry;
 }
  function open(url,code,element,event,actorId=null){
  let host=window;try{if(embedded&&parent.LibraryNavigation)host=parent;}catch{}
   const id=host.LibraryNavigation.remember(code,element,window,actorId);
  const destination=new URL(url,location.origin);if(id)destination.searchParams.set('return_to',id);
  if(event&&(event.metaKey||event.ctrlKey||event.shiftKey||event.altKey||event.button!==0||event.target.closest('a')?.target==='_blank')){
   const link=event.target.closest('a');if(link)link.href=pathOf(destination);return;
  }
  if(event){event.preventDefault();event.stopImmediatePropagation();}
  if(id)host.LibraryNavigation.departFromAnchor();
  host.dispatchEvent(new Event('library:before-navigate'));
  if(host.PageMotion)host.PageMotion.navigate(pathOf(destination),element,actorId?'actor':'work');
  else host.location.assign(pathOf(destination));
 }
 function back(fallback='/center/works'){
  window.dispatchEvent(new Event('library:before-navigate'));
  const id=new URLSearchParams(location.search).get('return_to'),record=read(id);
  if(!record){location.assign(fallback);return;}
  const saved=history.state?.libraryReturn;
  if(saved?.id===id&&saved.back){history.back();return;}
  const destination=localURL(record.url);destination.searchParams.set('resume',id);location.assign(pathOf(destination));
 }
 function bindBack(button){
  const id=new URLSearchParams(location.search).get('return_to'),record=read(id);
  if(!record)return;
  const from=localURL(document.referrer),saved=history.state?.libraryReturn;
  const returnState=saved?.id===id?saved:{id,back:!!from&&pathOf(from)===record.url&&history.length>1};
  try{history.replaceState({...history.state,libraryReturn:returnState},'');}catch{}
  const url=localURL(record.url);url.searchParams.set('resume',id);button.href=pathOf(url);
   button.textContent=record.kind==='actor'?'← 返回演员列表':record.url.startsWith('/center/actors/')?'← 返回演员作品位置':'← 返回作品位置';
  button.addEventListener('click',event=>{if(event.button||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;event.preventDefault();back();});
 }
 window.LibraryNavigation={state,register:(name,capture)=>adapters.set(name,capture),snapshots,frameState,findCard,remember,ready,back,bindBack,revisit,isReady:()=>rendered,isReturning:()=>!!initial,hasAnchor:()=>initial?.kind==='actor'||initial?.kind==='work',departFromAnchor:()=>{anchoredDeparture=true;}};
 document.addEventListener('click',event=>{
  const control=event.target.closest('[data-open-work],a[href]');if(!control)return;
  const code=control.dataset.openWork;
  let url;try{url=new URL(code?'/works/'+encodeURIComponent(code):control.href,location.origin);}catch{return;}
   const actorCard=control.closest('[data-actor-card]');
   if(actorCard&&url.origin===location.origin&&/^\/center\/actors\/\d+$/.test(url.pathname)){
    open(url,null,actorCard,event,Number(actorCard.dataset.actorCard));return;
   }
  if(url.origin!==location.origin||!url.pathname.startsWith('/works/'))return;
  if(code){const actor=new URLSearchParams(location.search).get('actor_id');if(actor)url.searchParams.set('from_actor',actor);}
  let workCode;try{workCode=decodeURIComponent(url.pathname.slice('/works/'.length));}catch{return;}
  open(url,workCode,control.closest('[data-work],[data-work-card]')||control,event);
 },true);
 function cancel(){if(pending)finishRestore(false);}
 window.addEventListener('wheel',cancel,{passive:true});window.addEventListener('touchstart',cancel,{passive:true});
 document.addEventListener('keydown',event=>{if(['ArrowUp','ArrowDown','PageUp','PageDown','Home','End',' '].includes(event.key))cancel();});
 window.addEventListener('message',event=>{
  const frame=document.getElementById('actor-works-browser');
  if(pending&&frame&&event.origin===location.origin&&event.source===frame.contentWindow&&event.data?.type==='actor-browser-size')requestAnimationFrame(()=>restore());
 });
 window.addEventListener('pagehide',checkpoint);
 window.addEventListener('pageshow',event=>{
  anchoredDeparture=false;
  if(event.persisted){initial=read(entry);pending=!!initial;if(pending)restore(true);}
 });
})();
