(() => {
 'use strict';
 const previewSize=6,pageSize=18,duration=650;
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');
 let mounted;

 function markup(actor){
  const hidden=LibraryView.hidden(),count=Number(actor.work_count)||0;
  if(!count&&!hidden)return '<p class="actor-deck-empty">暂无本地作品</p>';
  const id='actor-covers-'+Number(actor.id);
  const placeholders='<span class="actor-deck-slot" aria-hidden="true"><span class="actor-deck-art"></span></span>'.repeat(Math.min(previewSize,count));
  return `${hidden?`<div class="actor-deck-summary"><span aria-hidden="true" class="actor-deck-icon"></span><span>${count} 部作品</span>
   <button type="button" class="btn-secondary actor-deck-toggle" aria-expanded="false" aria-controls="${id}" ${count?'':'disabled'}>展开封面</button></div>`:''}
   <div class="actor-deck-panel" id="${id}" ${hidden?'inert':''}><div class="actor-deck-inner">
   <div class="actor-deck-pile" role="group" aria-label="本地作品封面">${hidden?'':placeholders}</div>
   <div class="actor-deck-controls"><span class="actor-deck-status" role="status"></span>
   <button class="actor-deck-more btn-secondary" type="button" hidden>加载更多</button></div></div></div>`;
 }
 function workCard(work){
  const card=document.createElement('article'),link=document.createElement('a');
  const art=document.createElement('span'),image=new Image(),fallback=document.createElement('span');
  const code=work.display_code||work.code,label=LibraryView.titles(work).display===code?code:`${code} · ${LibraryView.titles(work).display}`;
  card.className='actor-deck-slot';card.dataset.work=work.code;
  link.className='actor-deck-link';link.href='/works/'+encodeURIComponent(work.code);
  link.title=label;link.setAttribute('aria-label',label);
  art.className='actor-deck-art studio-work-image';art.setAttribute('aria-hidden','true');
  image.alt='';image.loading='lazy';image.decoding='async';
  image.addEventListener('error',()=>{image.hidden=true;fallback.hidden=false;},{once:true});
  image.src='/api/works/'+encodeURIComponent(work.code)+'/image?local_only=true';
  fallback.className='actor-deck-fallback';fallback.dataset.motionTitle='';fallback.hidden=true;fallback.textContent=label;
  art.append(image,fallback);link.append(art);card.append(link);return card;
 }
 function animate(state,opening){
  const current=new Map();
  for(const animation of state.animations){
   if(animation.playState!=='running')continue;
   const art=animation.effect.target,style=getComputedStyle(art);
   current.set(art,{transform:style.transform,opacity:style.opacity});
  }
  state.animations.forEach(animation=>animation.cancel());state.animations=[];
  if(reduced.matches)return;
  const {pile}=state;
  const first=pile.firstElementChild;
  if(!first)return;
  const step=first.offsetWidth*(1-Number(getComputedStyle(pile).getPropertyValue('--overlap')));
  if(!step)return;
  const start=Math.max(0,Math.floor((pile.scrollLeft-first.offsetWidth)/step));
  const end=Math.min(pile.childElementCount,Math.ceil((pile.scrollLeft+pile.clientWidth)/step)+1);
  const cards=Array.prototype.slice.call(pile.children,start,end);
  for(const [index,card] of cards.entries()){
   const visibleX=card.offsetLeft-pile.scrollLeft;
   const x=Math.max(22,Math.min(pile.clientWidth,pile.clientWidth-visibleX-card.offsetWidth*.6));
   const stored={transform:`perspective(720px) translate3d(${x}px,12px,0) rotateY(-13deg) rotate(6deg) scale(.62)`,opacity:0};
   const laid={transform:'perspective(720px) translate3d(0,var(--rise),0) rotateY(0deg) rotate(var(--tilt)) scale(1)',opacity:1};
   const delay=Math.min(170,(opening?index:cards.length-index-1)*27);
   const art=card.querySelector('.actor-deck-art');
   state.animations.push(art.animate([current.get(art)||(opening?stored:laid),opening?laid:stored],{
    duration:duration-170,delay,fill:opening?'backwards':'both',
    easing:opening?'cubic-bezier(.22,.85,.26,1.06)':'cubic-bezier(.48,.02,.37,1)'
   }));
  }
 }
 function mount(list,restore){
  mounted?.abort();
  const controller=new AbortController(),{signal}=controller;
  mounted=controller;
  if(!list)return;
  const hidden=LibraryView.hidden(),size=hidden?pageSize:previewSize;
  list.classList.toggle('actor-decks-hidden',hidden);
  const states=new Map(),queue=new Set();
  let running=0,origin=null;
  const observer=new IntersectionObserver(entries=>{
   for(const {target,isIntersecting} of entries){
    const state=states.get(target.dataset.actorCard);
    if(isIntersecting&&!state.page&&!state.pending)queue.add(state);else queue.delete(state);
   }
   drain();
  },{rootMargin:'150px 0px'});
  function load(state){
   queue.delete(state);
   if(state.pending)return state.pending;
   observer.unobserve(state.row);
   state.more.hidden=true;state.status.textContent='正在读取…';running++;
   state.pending=(async()=>{
    try{
     const response=await fetch('/api/studio/actors/'+state.id+'/works?page='+(state.page+1)+'&page_size='+size,{signal});
     if(!response.ok)throw Error('本地作品读取失败');
     const {items,total}=await response.json();
     if(signal.aborted)return false;
     if(!state.page)state.pile.replaceChildren();
     state.pile.append(...items.map(workCard));
     state.page++;
     state.status.textContent=state.pile.childElementCount?'':'暂无本地作品';
     state.more.hidden=!hidden||!items.length||state.pile.childElementCount>=total;
     state.more.textContent='加载更多';
     return true;
    }catch{
     if(!signal.aborted){state.status.textContent='本地作品读取失败';state.more.textContent='重试';state.more.hidden=false;}
     return false;
    }finally{state.pending=null;running--;drain();}
   })();
   return state.pending;
  }
  function drain(){
   while(!signal.aborted&&queue.size&&running<3)load(queue.values().next().value);
  }
  function setOpen(state,open){
   state.open=open;
   state.button.setAttribute('aria-expanded',String(open));
   state.button.textContent=open?'收起封面':'展开封面';
   state.panel.inert=!open;
   state.row.classList.toggle('is-deck-open',open);
  }
  async function toggle(state){
   const revision=++state.revision;
   setOpen(state,!state.open);
   if(!state.open){animate(state,false);return;}
   if(!state.page)await load(state);
   if(state.open&&revision===state.revision&&!signal.aborted)animate(state,true);
  }
  for(const row of list.querySelectorAll('[data-actor-card]')){
   const pile=row.querySelector('.actor-deck-pile');
   if(!pile)continue;
   const state={id:row.dataset.actorCard,row,pile,panel:row.querySelector('.actor-deck-panel'),button:row.querySelector('.actor-deck-toggle'),
    more:row.querySelector('.actor-deck-more'),status:row.querySelector('.actor-deck-status'),page:0,open:false,revision:0,animations:[]};
   states.set(state.id,state);
   state.more.onclick=()=>load(state);
   if(!hidden){observer.observe(row);continue;}
   state.button.onclick=()=>toggle(state);
   pile.addEventListener('scroll',()=>{
    if(state.open&&!state.more.hidden&&state.more.textContent==='加载更多'&&pile.scrollLeft>0&&pile.scrollWidth-pile.scrollLeft-pile.clientWidth<90)load(state);
   },{passive:true});
  }
  window.addEventListener('click',event=>{
   const link=event.target.closest('.actor-deck-link'),state=link&&states.get(link.closest('[data-actor-card]')?.dataset.actorCard);
   origin=state?{id:state.id,page:state.page,left:state.pile.scrollLeft}:null;
  },{capture:true,signal});
  signal.addEventListener('abort',()=>{observer.disconnect();queue.clear();},{once:true});
  window.LibraryNavigation?.register('actor-deck',()=>origin);
  const saved=restore&&states.get(restore.id);
  if(saved)return (async()=>{
   if(hidden){saved.row.classList.add('is-deck-restoring');setOpen(saved,true);}
   await load(saved);
   while(hidden&&saved.open&&saved.page&&saved.page<restore.page&&!saved.more.hidden&&saved.more.textContent==='加载更多'){
    if(!await load(saved))break;
   }
   saved.pile.scrollLeft=restore.left||0;
   requestAnimationFrame(()=>saved.row.classList.remove('is-deck-restoring'));
  })();
 }
 window.ActorDeck={markup,mount};
})();
