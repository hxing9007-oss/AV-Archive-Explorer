(() => {
 'use strict';
 const byId=id=>document.getElementById('cinema-'+id);
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');
 const nextFrame=()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));

 function create({read,shelf,portrait,onPlay,onFocus,toast,beforeEnter,revealShelfActor}){
  const home=byId('home'),gallery=byId('gallery'),body=byId('gallery-body'),back=byId('gallery-back');
  const root=byId('gallery-root'),face=byId('gallery-face'),ring=byId('gallery-switch'),status=byId('gallery-status');
  const recommend=document.createElement('button');
  recommend.type='button';recommend.className='btn-secondary gallery-recommend';recommend.textContent='关联演员';
  recommend.setAttribute('aria-pressed','false');
  byId('panorama-toggle').before(recommend);
  let recommendationRows=null,recommendationVersion=0;
  recommend.onclick=async()=>{
   const revision=++recommendationVersion,actor=current;
   if(!actor)return;
   if(recommendationRows){
    recommendationRows=null;ringIndex=0;ring.classList.remove('is-open');
    recommend.setAttribute('aria-pressed','false');paintRing();return;
   }
   recommend.disabled=true;
   try{
    const data=await read('/actors/'+actor.id+'/recommendations');
    if(revision!==recommendationVersion||current!==actor)return;
    if(!data.items.length){toast('当前档案暂无有证据的关联演员');return;}
    recommendationRows=data.items;ringIndex=0;paintRing();ring.classList.add('is-open');
    recommend.setAttribute('aria-pressed','true');
   }catch(error){if(revision===recommendationVersion&&current===actor)toast(error.message);}
   finally{if(revision===recommendationVersion)recommend.disabled=false;}
  };
  let current=null,request=null,homeScroll=0,sourceFocus=null,ringIndex=0,returning=false,returnFlight=null,returnFade=null;
  let sourceActorId=null;
  let sourceRegion=null,returnPortrait=null;
  const animations=new Set(),views=new Map();
  let flight=null;

  function animate(node,frames,options){
   if(reduced.matches)return Promise.resolve();
   const animation=node.animate(frames,options);
   animations.add(animation);
   return animation.finished.catch(()=>{}).finally(()=>animations.delete(animation));
  }
  function cancelAnimations(){
   for(const animation of animations)animation.cancel();
   animations.clear();flight?.remove();flight=null;
  }
  function message(value){
   status.textContent=value;status.hidden=!value;
  }
  function pickPortrait(source,actor){
   const original=source?.querySelector('.cinema-portrait');
   const bounds=(original||source)?.getBoundingClientRect();
   if(!bounds?.width||!bounds.height)return null;
   const copy=original?.cloneNode(true)||portrait(actor);
   const image=copy.querySelector('img');
   if(image){image.loading='eager';image.onerror=()=>image.remove();}
   copy.classList.add('gallery-flight');
   Object.assign(copy.style,{left:bounds.left+'px',top:bounds.top+'px',width:bounds.width+'px',height:bounds.height+'px'});
   document.body.append(copy);
   return {copy,bounds};
  }
  async function land({copy,bounds},duration){
   const target=face.getBoundingClientRect();
   face.classList.add('is-landing');
   await animate(copy,[
    {transform:'scale(1)',borderRadius:'10px'},
    {transform:`translate3d(${target.left-bounds.left}px,${target.top-bounds.top}px,0) scale(${target.width/bounds.width},${target.height/bounds.height})`,borderRadius:'50%'}
   ],{duration,easing:'cubic-bezier(.22,.72,.3,1)',fill:'forwards'});
   copy.remove();face.classList.remove('is-landing');
  }
  function spread(out=false){
   const viewport=body.querySelector('.timeline-dated:not([hidden])')||body.querySelector('.timeline-undated:not([hidden]) .timeline-viewport');
   const bounds=viewport?.getBoundingClientRect();
   const center=innerWidth/2;
   const cards=[...(viewport?.querySelectorAll('.timeline-depth')||[])].map(node=>({node,rect:node.getBoundingClientRect()}))
    .filter(({rect})=>rect.width&&rect.right>bounds.left&&rect.left<bounds.right)
    .sort((a,b)=>Math.abs(a.rect.left+a.rect.width/2-center)-Math.abs(b.rect.left+b.rect.width/2-center));
   const runs=cards.map(({node,rect},index)=>{
    const normal=getComputedStyle(node).transform;
    const dx=center-rect.left-rect.width/2;
    const dy=Math.max(26,bounds.bottom-rect.top-rect.height*.62);
    const from={transform:`translate3d(${dx}px,${dy}px,0) ${normal==='none'?'':normal} scale(.24)`,opacity:0};
    const to={transform:normal,opacity:getComputedStyle(node).opacity};
    return animate(node,out?[to,from]:[from,to],{
     delay:Math.min(out?cards.length-1-index:index,8)*(out?12:27),
     duration:out?225:460,easing:'cubic-bezier(.2,.72,.24,1)',fill:out?'forwards':'backwards'
    });
   });
   const line=viewport?.querySelector('.timeline-plot');
   if(line){
    const frames=[{opacity:0,transform:'scaleX(.05)'},{opacity:1,transform:'scaleX(1)'}];
    runs.push(animate(line,out?frames.reverse():frames,{duration:out?230:570,fill:out?'forwards':'backwards'}));
   }
   const connector=root.querySelector('.gallery-connector');
   for(const animation of connector.getAnimations())animation.cancel();
   const glow=[{opacity:0,scale:'1 .15'},{opacity:1,scale:'1 1'}];
   runs.push(animate(connector,out?glow.reverse():glow,{duration:out?215:435,fill:out?'forwards':'backwards'}));
   return Promise.all(runs);
  }
  function paintRing(){
   ring.replaceChildren();
   if(!current)return;
   const list=recommendationRows||shelf(),index=list.findIndex(actor=>actor.id===current.id);
   const choices=list.filter(actor=>actor.id!==current.id);
   if(!choices.length)return;
   ringIndex=Math.min(Math.max(0,ringIndex),Math.max(0,choices.length-4));
   const addNav=(direction,label)=>{
    const control=document.createElement('button');
    control.type='button';control.className='gallery-ring-nav';
    control.textContent=direction<0?'‹':'›';control.setAttribute('aria-label',label);
    control.disabled=direction<0?ringIndex===0:ringIndex+4>=choices.length;
    control.onclick=()=>{
     ringIndex+=direction;paintRing();
     (ring.querySelector('.gallery-ring-nav:not(:disabled)')||face).focus();
    };
    ring.append(control);
   };
   addNav(-1,'前一位候选演员');
   const group=choices.slice(ringIndex,ringIndex+4);
   const left=Math.min(2,Math.max(0,index-ringIndex));
   const split=index<0?Math.min(2,Math.ceil(group.length/2)):Math.max(left,group.length-2);
   for(const [i,actor] of group.entries()){
    const candidate=document.createElement('button');
    candidate.type='button';candidate.className='gallery-candidate';
    candidate.style.gridColumn=i<split?4-split+i:5+i-split;
    candidate.style.setProperty('--arc',Math.abs(i-(split-.5))>1?'8px':'-3px');
    candidate.setAttribute('aria-label','切换到 '+actor.name);
    if(actor.reason)candidate.title=actor.reason;
    candidate.append(portrait(actor));
    const label=document.createElement('span');label.textContent=actor.name;candidate.append(label);
    candidate.onclick=()=>open(actor,candidate);
    ring.append(candidate);
   }
   addNav(1,'后一位候选演员');
   if(recommendationRows)ring.setAttribute('aria-label','按实际作品关联推荐的演员');
   else if(index<0)ring.setAttribute('aria-label','当前演员未加入展厅，可切换到已指定演员');
   else ring.setAttribute('aria-label','切换展厅演员');
  }
  function showHome(){
   onFocus?.(null);
   returnFlight?.stop();returnFlight=null;returning=false;gallery.classList.remove('gallery-returning');
   returnFade?.cancel();returnFade=null;
   returnPortrait?.classList.remove('cinema-portrait-in-flight');returnPortrait=null;
   face.classList.remove('is-landing');
   request?.abort();request=null;cancelAnimations();
   gallery.removeAttribute('aria-busy');home.inert=false;
   if(gallery.hidden)return;
   if(current)views.set(current.id,ActorTimelineUI.snapshot());
   ActorTimelineUI.destroy();current=null;gallery.hidden=true;home.hidden=false;
   document.body.classList.remove('gallery-open');message('');
   window.scrollTo({top:homeScroll,behavior:'instant'});
   sourceFocus?.focus({preventScroll:true});
  }
  function originalCard(){
   if(sourceActorId!==current?.id)return null;
   const selector=sourceRegion==='shelf'?'[data-gallery-actor]':'[data-library-actor]';
   const container=sourceRegion==='shelf'?byId('shelf'):byId('actors');
   if(!sourceRegion)return null;
   return [...container.querySelectorAll(selector)].find(card=>
    (card.dataset.galleryActor||card.dataset.libraryActor)===String(sourceActorId));
  }
  function holdReturnPortrait(card){
   const target=card?.querySelector('.cinema-portrait');
   if(target===returnPortrait)return;
   returnPortrait?.classList.remove('cinema-portrait-in-flight');
   returnPortrait=target;
   returnPortrait?.classList.add('cinema-portrait-in-flight');
  }
  async function goBack(){
   if(returning)return;
   const navigate=()=>{
    if(history.state?.cinemaGallery&&history.state.actor)history.back();else showHome();
   };
   if(request||gallery.hidden){navigate();return;}
   returning=true;gallery.setAttribute('aria-busy','true');
   if(!reduced.matches)await spread(true);
   if(!returning)return;
   const portrait=face.querySelector('.cinema-portrait');
   const switched=current?.id!==sourceActorId;
   let target=originalCard();
   holdReturnPortrait(target);
   gallery.classList.add('gallery-returning');
   home.hidden=false;home.inert=true;
   document.body.classList.remove('gallery-open');
   window.scrollTo({top:homeScroll,behavior:'instant'});
   if(switched&&current){
    target=revealShelfActor(current.id);
    holdReturnPortrait(target);
    if(target){
     sourceFocus=target.querySelector('.cinema-shelf-open');
     if(!CinemaTransitions.visible(target.getBoundingClientRect())){
      byId('shelf').scrollIntoView({block:'center',behavior:'instant'});
      homeScroll=scrollY;
     }
    }
   }
   if(reduced.matches){navigate();return;}
   returnFade=gallery.animate([{opacity:1},{opacity:0}],{duration:570,easing:'ease-out',fill:'forwards'});
   await nextFrame();
   if(!returning)return;
   holdReturnPortrait(switched?target:originalCard());
   const from=portrait?.getBoundingClientRect(),to=returnPortrait?.getBoundingClientRect();
   const rail=returnPortrait?.closest('.cinema-shelf')?.getBoundingClientRect();
   if(CinemaTransitions.visible(from)&&CinemaTransitions.visible(to)&&(!rail||to.left>=rail.left&&to.right<=rail.right)){
    face.classList.add('is-landing');
    returnFlight=CinemaTransitions.flight(document.body,portrait.cloneNode(true),from,to,{duration:520,exit:true});
    await returnFlight.done;
    if(returning){
     returnPortrait?.classList.remove('cinema-portrait-in-flight');
     returnPortrait=null;
    }
   }else await returnFade.finished.catch(()=>{});
   if(returning)navigate();
  }
  function showShelf(after){
   if(gallery.hidden){after();return;}
   if(history.state?.cinemaGallery&&history.state.actor){
    window.addEventListener('popstate',after,{once:true});history.back();
   }else{showHome();after();}
  }
  async function open(actor,source=null,code=null,{historyAction=true,restore=false}={}){
   if(request||returning||current?.id===actor.id)return;
   const controller=new AbortController();
   request=controller;
   const entering=gallery.hidden;
   gallery.setAttribute('aria-busy','true');
   let portraitFlight;
   try{
    const data=await read('/actors/'+actor.id+'/timeline',{signal:controller.signal});
    if(controller.signal.aborted)return;
    window.CinemaMotion?.clear();
    if(!restore&&!reduced.matches){
     portraitFlight=pickPortrait(source,actor);
     flight=portraitFlight?.copy;
     if(entering){
      home.inert=true;
      await animate(home,[{opacity:1},{opacity:.06}],{duration:180});
     }else{
      views.set(current.id,ActorTimelineUI.snapshot());
      await spread(true);
     }
     if(controller.signal.aborted)return;
    }
    if(entering){
     homeScroll=scrollY;
     sourceFocus=source?.closest('#cinema-home')?(source.querySelector('.cinema-library-preview')||source):byId('search-open');
     sourceRegion=source?.closest('#cinema-shelf')?'shelf':source?.closest('#cinema-actors')?'library':null;
     sourceActorId=actor.id;beforeEnter();
     home.hidden=true;home.inert=false;gallery.hidden=false;document.body.classList.add('gallery-open');
     if(historyAction)history.pushState({cinemaGallery:true,actor,code},'', '?actor='+actor.id);
    }else if(historyAction)history.replaceState({cinemaGallery:true,actor,code},'', '?actor='+actor.id);
    current=actor;recommendationRows=null;recommendationVersion++;
    recommend.disabled=false;recommend.setAttribute('aria-pressed','false');
    ringIndex=Math.max(0,shelf().findIndex(row=>row.id===actor.id)-2);
    ring.classList.remove('is-open');
    face.replaceChildren(portrait(actor));
    byId('gallery-name').textContent=actor.name;
    byId('gallery-count').textContent=data.items.length+' 部作品';
    message('');paintRing();
    back.focus({preventScroll:true});
    body.classList.toggle('is-preparing',!restore&&!reduced.matches);
    if(portraitFlight)await land(portraitFlight,440);
    if(controller.signal.aborted)return;
    flight=null;
    const view=views.get(actor.id);
    await ActorTimelineUI.mount(actor.id,face,body,{
     actor,code,inline:true,data,restore:restore?view:null,onPlay,onFocus,
     onCoactor:(peer,work)=>open(peer,null,work.code)
    });
    // The avatar keeps its own action even though the shared timeline binds its usual opener.
    face.onclick=()=>{
     ActorTimelineUI.resetFocus();
     if(!matchMedia('(hover: hover)').matches)ring.classList.toggle('is-open');
    };
    face.removeAttribute('aria-haspopup');face.removeAttribute('aria-expanded');
    if(!restore){
     await nextFrame();
     if(controller.signal.aborted)return;
     const controls=body.querySelectorAll('.timeline-heading,.timeline-toolbar,.timeline-status,.timeline-hint,.timeline-year-nav');
     body.classList.remove('is-preparing');
     await Promise.all([spread(),...Array.from(controls,node=>animate(node,[{opacity:0},{opacity:1}],{delay:235,duration:330,fill:'backwards'}))]);
    }
   }catch(error){
    if(!controller.signal.aborted){
     if(entering&&gallery.hidden)toast(error.message);
     else message('无法打开作品展厅：'+error.message);
    }
   }finally{
    if(request===controller){
     request=null;cancelAnimations();home.inert=false;face.classList.remove('is-landing');
     body.classList.remove('is-preparing');
     gallery.removeAttribute('aria-busy');
    }
   }
  }
  back.onclick=goBack;
  for(const event of ['resize','wheel','touchstart']){
   window.addEventListener(event,()=>returnFlight?.stop(),{passive:true});
  }
  window.addEventListener('popstate',event=>{
   if(!event.state?.cinemaGallery){showHome();return;}
   if(event.state.view)views.set(event.state.actor.id,event.state.view);
   showHome();open(event.state.actor,null,event.state.code,{historyAction:false,restore:true});
  });
  window.addEventListener('pagehide',()=>{
   if(current&&history.state?.cinemaGallery){
    history.replaceState({...history.state,view:ActorTimelineUI.snapshot()},'');
   }
  });
  document.addEventListener('keydown',event=>{
   if(event.key==='Escape'&&!gallery.hidden&&!document.querySelector('dialog[open]'))goBack();
  });
  if(history.state?.cinemaGallery&&history.state.actor){
   if(history.state.view)views.set(history.state.actor.id,history.state.view);
   open(history.state.actor,null,history.state.code,{historyAction:false,restore:true});
  }
  return {open,paintRing,showShelf,refreshRecommendations(){
   if(recommendationRows){recommendationRows=null;void recommend.onclick();}
  },active:()=>!gallery.hidden,homeScroll:()=>gallery.hidden?scrollY:homeScroll};
 }
 window.CinemaGallery={create};
})();
