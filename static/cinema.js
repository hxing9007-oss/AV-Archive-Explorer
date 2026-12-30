(() => {
 'use strict';
 const $=id=>document.getElementById('cinema-'+id);
 const apiBase='/api/studio/cinema';
 const json={'Content-Type':'application/json'};
 async function read(path,options={}){
  const response=await fetch(apiBase+path,{cache:'no-store',...options});
  const data=await response.json();
  if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'无法读取电影馆资料');
  return data;
 }
 const notice=$('notice'),search=$('search'),editor=$('editor'),grid=$('actors'),form=$('actors-form'),field=$('search-field');
 const program=$('program'),feedback=$('feedback'),favorite=$('feedback-favorite'),ratingBox=$('feedback-stars');
 const shelfView=$('shelf'),stageShell=shelfView.closest('.cinema-stage-shell'),directory=$('directory');
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');
 const isStage=()=>shelfView.classList.contains('is-stage');
 const drawerOpen=()=>directory.classList.contains('is-expanded');
 const saved=window.CinemaModeStorage?.read();
 if(saved?.filters)for(const [name,value] of Object.entries(saved.filters))if(form.elements[name]){
  if(name==='region'&&value)form.elements.region.add(new Option('已选星域',value));
  form.elements[name].value=value;
 }
 let shelf=[],page=1,total=0,saving=false,dragging=null,actorRequest=null,searchRequest=null,actorTimer=0,searchTimer=0,noticeTimer=0;
 let restorePosition=!!saved;
 let shelfReady=false,actorsReady=false,shelfAvailable=false;
 function restoreIfReady(){
  if(!restorePosition||!shelfReady||!actorsReady)return;
  restorePosition=false;
  requestAnimationFrame(()=>requestAnimationFrame(()=>scrollTo({top:Math.max(0,Number(saved.scrollY)||0),behavior:'instant'})));
 }
 const timelines=new Map();
 const preferences=new Map();
 let feedbackWork=null,feedbackTimer=0,feedbackRevision=0;
 window.StudioBridge={workCover(work){
  const escape=value=>String(value).replace(/[<>"&]/g,c=>({'<':'&lt;','>':'&gt;','"':'&quot;','&':'&amp;'}[c]));
  return `<a class="studio-work-image" href="${escape(work.detail_url)}"><img loading="lazy" src="${escape(work.image_url)}" alt="作品封面"></a>`;
 }};
 function toast(text){
  notice.textContent=text;notice.hidden=false;
  notice.getAnimations().forEach(effect=>effect.cancel());
  const dialog=[...document.querySelectorAll('dialog[open]')].at(-1);
  (document.fullscreenElement||dialog||document.body).append(notice);clearTimeout(noticeTimer);
  if(!matchMedia('(prefers-reduced-motion: reduce)').matches){
   notice.animate([{opacity:0,translate:'0 6px'},{opacity:1,translate:'0 0'}],{duration:175,easing:'ease-out'});
  }
  noticeTimer=setTimeout(()=>{notice.hidden=true;document.body.append(notice);},2200);
 }
 function make(tag,text='',className=''){
  const element=document.createElement(tag);if(text)element.textContent=text;if(className)element.className=className;return element;
 }
 function button(text,fn,label=''){
  const element=make('button',text,'btn-secondary');element.type='button';element.onclick=fn;
  if(label)element.setAttribute('aria-label',label);
  return element;
 }
 const stars=Array.from({length:5},(_,i)=>{
  const value=i+1,control=button('★',()=>void saveFeedback({rating:value*2}),'评分 '+value+' 星，共 5 星');
  control.setAttribute('aria-pressed','false');ratingBox.append(control);return control;
 });
 function closeFeedback(){
  clearTimeout(feedbackTimer);feedbackRevision++;feedbackWork=null;
  feedback.hidden=true;document.body.append(feedback);
 }
 function renewFeedback(){
  clearTimeout(feedbackTimer);feedbackTimer=setTimeout(()=>{
   if(feedback.matches(':hover,:focus-within,[aria-busy=true]'))renewFeedback();
   else if(reduced.matches)closeFeedback();
   else{
    const revision=feedbackRevision;
    feedback.animate([{opacity:1},{opacity:0}],{duration:160,easing:'ease-in'}).finished
     .then(()=>{if(revision===feedbackRevision)closeFeedback();},()=>{});
   }
  },6500);
 }
 function feedbackState(value){
  favorite.textContent=value?.favorite?'已收藏':'收藏';
  favorite.setAttribute('aria-pressed',String(!!value?.favorite));
  favorite.disabled=!value;
  stars.forEach((control,index)=>{
   control.disabled=!value;control.setAttribute('aria-pressed',String((value?.rating??-1)===(index+1)*2));
   control.classList.toggle('is-lit',(value?.rating??0)>=(index+1)*2);
  });
 }
 async function workPreference(code,options={}){
  const response=await fetch('/api/studio/works/'+encodeURIComponent(code)+'/preference',{cache:'no-store',...options});
  const data=await response.json();
  if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'反馈暂时无法保存');
  return data;
 }
 function syncPreference(code,value){
  preferences.set(code,value);
  for(const collection of timelines.values()){
   const item=collection.find(work=>work.code===code);if(item)item.preference={...item.preference,...value};
  }
  ActorTimelineUI.preference(code,value);
 }
 async function showFeedback(work,host=document.body){
  if(!work?.code)return;
  const revision=++feedbackRevision;feedbackWork=work;
  host.append(feedback);feedback.hidden=false;feedback.removeAttribute('aria-busy');
  $('feedback-code').textContent=work.code+' · 观后反馈';
  $('feedback-status').textContent='';
  let value=preferences.get(work.code)||work.preference;
  feedbackState(typeof value?.favorite==='boolean'||typeof value?.favorite==='number'?value:null);
  if(!reduced.matches)feedback.animate([{opacity:0,translate:'0 7px'},{opacity:1,translate:'0 0'}],{duration:180,easing:'ease-out'});
  renewFeedback();
  if(typeof value?.favorite==='boolean'||typeof value?.favorite==='number')return;
  try{
   value=await workPreference(work.code);
   if(revision!==feedbackRevision)return;
   preferences.set(work.code,value);feedbackState(value);
  }catch(error){if(revision===feedbackRevision)$('feedback-status').textContent=error.message;}
 }
 async function saveFeedback(change){
  const work=feedbackWork,revision=feedbackRevision;
  if(!work||feedback.getAttribute('aria-busy')==='true')return;
  feedback.setAttribute('aria-busy','true');
  $('feedback-status').textContent='正在保存…';
  try{
   const value=await workPreference(work.code,{method:'PATCH',headers:json,body:JSON.stringify(change)});
   work.preference=value;syncPreference(work.code,value);gallery.refreshRecommendations();
   if(editor.open&&$('preset').open)void previewPreset();
   if(revision!==feedbackRevision)return;
   feedbackState(value);
   $('feedback-status').textContent='已保存'+(value.rating==null?'':' · '+value.rating+' / 10');
  }catch(error){if(revision===feedbackRevision)$('feedback-status').textContent=error.message;}
  finally{if(revision===feedbackRevision){feedback.removeAttribute('aria-busy');renewFeedback();}}
 }
 favorite.onclick=()=>void saveFeedback({favorite:favorite.getAttribute('aria-pressed')!=='true'});
 $('feedback-close').onclick=closeFeedback;
 function portrait(actor){
  const tile=make('div','','cinema-portrait');
  const initial=make('span',Array.from(actor.name||'?')[0]||'?');tile.append(initial);
  if(actor.has_avatar){
   const image=new Image();image.alt='';image.loading='lazy';image.decoding='async';
   image.onload=()=>{
    if(image.closest('.cinema-shelf-card[aria-current=true]'))CinemaLight.shelf(stageShell,image);
   };
   image.onerror=()=>image.remove();image.src='/api/studio/actors/'+actor.id+'/avatar?v='+encodeURIComponent(actor.avatar_revision||'');tile.append(image);
  }
  return tile;
 }
 const workCount=actor=>actor.playable_count?actor.playable_count+' 部可播放':'暂无可播放作品';
 const rail=CinemaRail.create($('shelf'),actor=>{
  const tile=make('div','','cinema-shelf-card');
  tile.dataset.galleryActor=actor.id;
  const open=make('button','','cinema-shelf-open');open.type='button';
  open.append(portrait(actor),make('strong',actor.name),make('small',workCount(actor)));
  if(actor.featured?.studio_display){
   const label=make('span',actor.featured.studio_display,'cinema-shelf-label');
   label.title=actor.featured.studio_original||actor.featured.studio_display;open.append(label);
  }
  if(actor.featured?.code){
   const projection=make('div','','cinema-shelf-projection');projection.setAttribute('aria-hidden','true');
   let requested=false;
   tile.addEventListener('pointerenter',()=>{
    if(isStage()||requested)return;
    requested=true;
    const image=new Image();image.alt='';image.decoding='async';
    image.onload=()=>projection.append(image);
    image.src='/api/works/'+encodeURIComponent(actor.featured.code)+'/image?local_only=true';
   });
   tile.append(projection);
  }
  const remove=button('×',event=>{
   event.stopPropagation();
   removeActor(actor);
  },'移出展厅：'+actor.name);
  remove.className='cinema-shelf-remove';remove.title='移出展厅';
  tile.append(open,remove);
  markLanding(tile,actor);
  return tile;
 },(actor,index,focused)=>{
  if(saving||!actor)return;
  if(isStage()&&index!==focused){rail.go(index);return;}
  gallery.open(actor,$('shelf').querySelector('[data-rail-index="'+index+'"] .cinema-shelf-open'));
 },
  (card,actor)=>{
   CinemaLight.shelf(stageShell,card?.querySelector('.cinema-portrait img'));
   paintStage(actor);
  },{verticalWheel:()=>!drawerOpen()});
 let openingCode=null,shelfFlight=null,heldPortrait=null,landingId=null;
 let prefetchTimer=0;
 function queueWork(work){
  clearTimeout(prefetchTimer);
  if(!work?.video||!work.code||document.hidden)return;
  prefetchTimer=setTimeout(()=>{
   if(document.hidden||document.querySelector('.cinema-player[open]'))return;
   const query=work.video.binding?'?'+new URLSearchParams({binding:work.video.binding}):'';
   fetch('/api/library/works/'+encodeURIComponent(work.code)+'/openlist/prefetch'+query,
    {method:'POST',keepalive:true,priority:'low'}).catch(()=>{});
  },750);
 }
 for(const event of ['resize','wheel','touchstart']){
  window.addEventListener(event,()=>{shelfFlight?.stop();heldPortrait?.remove();},{passive:true});
 }
 const player=CinemaPlayer.create({
  notify:toast,
  prepareReturn(work){
   ActorTimelineUI.resume();
   const panel=$('gallery-body');
   const card=[...panel.querySelectorAll('.timeline-card')].find(node=>node.dataset.work===work.code);
   if(work.code===openingCode&&CinemaTransitions.hasVisibleCover(card))return card;
   return ActorTimelineUI.reveal(work.code);
  },
  onProgress(item){
   for(const collection of timelines.values()){
    const previous=collection.find(work=>work.code===item.code);if(previous)previous.video=item.video;
   }
   ActorTimelineUI.update(item.code,item.video);
  },
  onExit({completed,work,from}){
   if(from==='search')field.focus({preventScroll:true});
   if(from==='stage')$('stage-gallery').focus({preventScroll:true});
   if(from==='timeline')ActorTimelineUI.resume();
   if(from==='program')$('program-open').focus({preventScroll:true});
   if(completed){
    ActorTimelineUI.update(work.code,{...work.video,completed:true});
    toast(work.code+' 已看完');
    void showFeedback(work);
   }else if(feedback.closest('dialog')){
    document.body.append(feedback);renewFeedback();
   }
  },
  onSequenceComplete(work,host){toast(work.code+' 已看完');void showFeedback(work,host);}
 });
 const gallery=CinemaGallery.create({
  read,shelf:()=>shelf,portrait,toast,onFocus:queueWork,
  revealShelfActor(id){return rail.reveal(shelf.findIndex(actor=>actor.id===id));},
  beforeEnter(){shelfFlight?.stop();if(search.open)search.close();},
  onPlay(work,items,card){
   if(!work.video){toast(work.code+' 暂无可播放视频');return;}
   openingCode=work.code;
   window.CinemaMotion?.clear();
   ActorTimelineUI.hold();
   player.open(work,items,'timeline',card);
  }
 });
 window.CinemaMode={save(){
  window.CinemaModeStorage?.write({filters:Object.fromEntries(new FormData(form)),page,scrollY:gallery.homeScroll(),
   shelfIndex:rail.current(),stage:$('shelf').classList.contains('is-stage')});
 }};
 async function fromSearch(work){
  if(!work.playable)return;
  const actor=work.actors[0];
  let items=[];
  if(actor){
   try{
    items=timelines.get(actor.id)||await read('/actors/'+actor.id+'/timeline').then(result=>result.items);
    timelines.set(actor.id,items);
   }catch{}
  }
  if(!search.open)return;
  player.open(items.find(item=>item.code===work.code)||{...work,video:{}},items,'search');
 }
 function refreshShelf(from=null,reload=true){
  const index=from??rail.current();
  $('shelf').hidden=!shelf.length;$('shelf-empty').hidden=!!shelf.length;
  $('shelf-empty').textContent='展厅还没有演员。可从下方演员库加入。';
  if(reload)rail.update(shelf,index,actor=>actor.id);
  $('prev').disabled=$('next').disabled=shelf.length<2;
  $('edit').disabled=saving;
  if(editor.open)editList();
  gallery.paintRing();
 }
 const shelfCard=id=>$('shelf').querySelector('[data-gallery-actor="'+id+'"]');
 const libraryCard=id=>grid.querySelector('[data-shelf-actor="'+id+'"]');
 function markLanding(node,actor){
  if(landingId===actor.id)node.classList.add('cinema-awaiting-portrait');
 }
 function capturePortrait(control){
  const art=control?.querySelector('.cinema-portrait');
  if(!art)return null;
  const bounds=art.getBoundingClientRect();
  const image=art.cloneNode(true);
  const photo=image.querySelector('img');if(photo)photo.loading='eager';
  return {bounds,image};
 }
 function capturePositions(){
  const positions=new Map();
  for(const card of grid.querySelectorAll('[data-library-actor]')){
   const bounds=card.getBoundingClientRect();
   if(CinemaTransitions.visible(bounds))positions.set(card.dataset.galleryActor||card.dataset.libraryActor,bounds);
  }
  return positions;
 }
 function settlePositions(positions){
  for(const card of grid.querySelectorAll('[data-library-actor]')){
   const id=card.dataset.galleryActor||card.dataset.libraryActor;
   if(Number(id)===landingId)continue;
   const previous=positions.get(id),bounds=card.getBoundingClientRect();
   if(!previous||!CinemaTransitions.visible(bounds))continue;
   const x=previous.left-bounds.left,y=previous.top-bounds.top;
   if(Math.hypot(x,y)<2)continue;
   card.animate([{translate:`${x}px ${y}px`},{translate:'0 0'}],{duration:340,easing:'cubic-bezier(.22,.72,.28,1)'});
  }
 }
 async function finishTransfer(transfer,origin,positions){
  if(!origin||landingId===null)return;
  await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
  settlePositions(positions);
  const {id,adding}=transfer;
  const card=adding?shelfCard(id):libraryCard(id);
  const actual=card?.querySelector('.cinema-portrait')?.getBoundingClientRect();
  const from=origin.bounds;
  const fromVisible=CinemaTransitions.visible(from),toVisible=CinemaTransitions.visible(actual);
  heldPortrait?.remove();
  if(!fromVisible&&!toVisible)return;
  const offset=(box,direction)=>({...box.toJSON(),top:Math.max(0,Math.min(innerHeight-box.height,box.top+direction*112))});
  const start=fromVisible?from:offset(actual,adding?1:-1);
  const target=toVisible?actual:offset(from,adding?-1:1);
  shelfFlight=CinemaTransitions.flight(document.body,origin.image,start,target,{
   duration:540,curve:true,exit:toVisible
  });
  await shelfFlight.done;
  shelfFlight=null;
  if(toVisible&&card.isConnected)card.classList.add('cinema-transfer-landed');
  setTimeout(()=>card?.classList.remove('cinema-transfer-landed'),520);
 }
 function removeActor(actor){
  return updateShelf(shelf.filter(item=>item.id!==actor.id),'已移出展厅',{id:actor.id,actor,adding:false});
 }
 async function updateShelf(next,feedback,transfer){
  if(saving||!shelfAvailable)return;
  const source=transfer&&(transfer.adding?libraryCard(transfer.id):shelfCard(transfer.id));
  const still=transfer&&capturePortrait(source);
  const origin=still||transfer?.actor&&{image:portrait(transfer.actor),bounds:null};
  const prevIndex=rail.current(),current=shelf[prevIndex]?.id;
  const positions=transfer?capturePositions():null;
  if(source)source.classList.add('cinema-transfer-source');
  saving=true;
  refreshShelf(null,false);
  $('editor-status').textContent='正在保存…';
  try{
   shelf=await read('/shelf',{method:'PUT',headers:json,body:JSON.stringify({actor_ids:next.map(actor=>actor.id)})});
   const scroll=window.scrollY;
   if(origin&&source?.isConnected)origin.bounds=source.querySelector('.cinema-portrait').getBoundingClientRect();
   const transferred=!transfer||shelf.some(actor=>actor.id===transfer.id)===transfer.adding;
   if(origin&&transferred&&!matchMedia('(prefers-reduced-motion: reduce)').matches){
    landingId=transfer.id;
    if(!transfer.adding&&editor.open)editor.close();
    if(CinemaTransitions.visible(origin.bounds)){
     const {left,top,width,height}=origin.bounds;
     heldPortrait=make('div','','cinema-flight');
     heldPortrait.setAttribute('aria-hidden','true');
     Object.assign(heldPortrait.style,{left:left+'px',top:top+'px',width:width+'px',height:height+'px'});
     heldPortrait.append(origin.image.cloneNode(true));document.body.append(heldPortrait);
    }
   }
   if(transferred&&transfer?.adding)libraryCard(transfer.id)?.closest('.cinema-actor-card')?.remove();
   const selected=transfer?.adding?transfer.id:current;
   refreshShelf(CinemaRail.retainedIndex(shelf,selected,prevIndex));
   if(transfer){
    await actors(page);
    window.scrollTo({top:scroll,behavior:'instant'});
    await finishTransfer(transfer,origin,positions);
   }
   if(!transferred)throw Error('演员名单已变化，请重试。');
   $('editor-status').textContent='已保存';
   if(feedback)toast(feedback);
   return true;
  }catch(error){
   $('editor-status').textContent=error.message;toast(error.message);
  }finally{
   heldPortrait?.remove();heldPortrait=null;
   landingId=null;
   source?.classList.remove('cinema-transfer-source');
   for(const node of document.querySelectorAll('.cinema-awaiting-portrait'))node.classList.remove('cinema-awaiting-portrait');
   saving=false;refreshShelf(null,false);
  }
 }
 function moveActor(id,destination){
  const next=shelf.slice(),source=next.findIndex(actor=>actor.id===id);
  if(source<0||destination<0||destination===source||destination>=next.length)return;
  const [actor]=next.splice(source,1);next.splice(destination,0,actor);updateShelf(next);
 }
 function editList(){
  const list=$('editor-list');list.replaceChildren();
  shelf.forEach((actor,index)=>{
   const row=make('li');row.draggable=!saving;
   const up=button('↑',()=>moveActor(actor.id,index-1),'上移 '+actor.name);
   const down=button('↓',()=>moveActor(actor.id,index+1),'下移 '+actor.name);
   const remove=button('移除',()=>removeActor(actor),'移除 '+actor.name);
   up.disabled=saving||index===0;down.disabled=saving||index===shelf.length-1;remove.disabled=saving;
   row.append(make('span',actor.name),up,down,remove);
   row.ondragstart=event=>{dragging=actor.id;event.dataTransfer.setData('text/plain',String(actor.id));event.dataTransfer.effectAllowed='move';};
   row.ondragover=event=>{if(dragging!==null){event.preventDefault();row.classList.add('drop-target');}};
   row.ondragleave=()=>row.classList.remove('drop-target');
   row.ondragend=()=>{dragging=null;for(const item of list.children)item.classList.remove('drop-target');};
   row.ondrop=event=>{event.preventDefault();const from=dragging;dragging=null;row.classList.remove('drop-target');if(from!==null)moveActor(from,index);};
   list.append(row);
  });
  if(!shelf.length)list.append(make('li','暂未添加演员','studio-note'));
 }
 function tile(actor){
  const card=make('article','','cinema-actor-card');
  card.dataset.libraryActor=actor.id;
  const add=make('button','','cinema-actor-open');add.type='button';add.dataset.shelfActor=actor.id;
  add.onclick=()=>{
   if(saving||shelf.some(item=>item.id===actor.id))return;
   const next=[...shelf];
   next.splice(Math.ceil(shelf.length/2),0,actor);
   updateShelf(next,'已加入展厅',{id:actor.id,actor,adding:true});
  };
  add.setAttribute('aria-label','加入展厅：'+actor.name);
  add.title='点击头像加入展厅';
  add.append(portrait(actor));
  const preview=button('查看作品',()=>{if(!saving)gallery.open(actor,card);},'查看 '+actor.name+' 的作品');
  preview.className='cinema-library-preview';
  markLanding(card,actor);
  card.append(add,preview);return card;
 }
 let actorRows=[],actorWindow='',actorRaf=0,virtualPitch=0,virtualColumns=1;
 const actorIndex=$('actor-index');
 function paintActors(force=false){
  actorRaf=0;
  if(!grid.clientWidth||!actorRows.length)return;
  const box=grid.getBoundingClientRect();
  const viewport=drawerOpen()?directory.getBoundingClientRect():{top:0,bottom:innerHeight};
  const columnCount=Math.max(1,getComputedStyle(grid).gridTemplateColumns.split(/\s+/).length);
  const gap=13,width=(box.width-gap*(columnCount-1))/columnCount;
  const pitch=width*1.05+gap+2;
  const rows=Math.ceil(actorRows.length/columnCount);
  const start=Math.max(0,Math.min(rows-1,Math.floor((viewport.top-box.top)/pitch)-2));
  const stop=Math.max(start+1,Math.min(rows,Math.ceil((viewport.bottom-box.top)/pitch)+2));
  const key=[start,stop,columnCount].join(':');
  virtualPitch=pitch;virtualColumns=columnCount;
  if(key===actorWindow&&!force)return;
  actorWindow=key;
  grid.style.paddingBlockStart=(start*pitch)+'px';
  grid.style.paddingBlockEnd=((rows-stop)*pitch)+'px';
  const visible=new Map([...grid.children].map(node=>[Number(node.dataset.libraryActor),node]));
  const next=actorRows.slice(start*columnCount,stop*columnCount).map(actor=>{
   if(visible.has(actor.id))return visible.get(actor.id);
   const card=tile(actor);if(!force)card.dataset.scrollCard='';
   return card;
  });
  const focused=document.activeElement;
  if(focused&&grid.contains(focused)&&next.some(node=>node.contains(focused))){
   for(const node of visible.values())if(!next.includes(node))node.remove();
   for(const [index,node] of next.entries())if(grid.children[index]!==node)grid.insertBefore(node,grid.children[index]||null);
  }else grid.replaceChildren(...next);
 }
 function scheduleActors(){if(!actorRaf)actorRaf=requestAnimationFrame(()=>paintActors());}
 window.addEventListener('scroll',scheduleActors,{passive:true});
 directory.addEventListener('scroll',scheduleActors,{passive:true});
 new ResizeObserver(scheduleActors).observe(grid);
 function indexActors(){
  const kana='あかさたなはまやらわ',groups=new Map();
  for(const [index,actor] of actorRows.entries()){
   const initial=(actor.name.normalize('NFKC').trim()[0]||'#').toUpperCase();
   const value=initial.codePointAt(0),hira=value>=0x30a1&&value<=0x30f6?String.fromCodePoint(value-0x60):initial;
   const label=/^[A-Z]$/.test(initial)?initial:/^[ぁ-ゖ]$/.test(hira)?[...kana].findLast(char=>char<=hira)||'あ':'其他';
   if(!groups.has(label))groups.set(label,index);
  }
  actorIndex.replaceChildren(...[...groups].sort(([a],[b])=>a.localeCompare(b)).map(([label,index])=>button(label,()=>{
   paintActors();const box=grid.getBoundingClientRect();
   const scroller=drawerOpen()?directory:window;
   const anchor=drawerOpen()?directory.getBoundingClientRect().top+14:90;
   scroller.scrollTo({top:(drawerOpen()?directory.scrollTop:scrollY)+box.top+Math.floor(index/virtualColumns)*virtualPitch-anchor,behavior:'instant'});
   paintActors();
  },'定位 '+label)));
  actorIndex.hidden=groups.size<2||actorRows.length<12;
 }
 async function actors(target=1){
  actorRequest?.abort();
  const request=new AbortController();actorRequest=request;
  $('actors-status').textContent='正在读取演员…';
  const params=new URLSearchParams(new FormData(form));params.set('page',target);
  params.set('outside_shelf','true');params.set('page_size','5000');
  try{
   const data=await read('/actors?'+params,{signal:request.signal});
   if(request!==actorRequest)return;
   page=data.page;total=Math.max(1,Math.ceil(data.total/data.page_size));
   const excluded=new Set(shelf.map(actor=>actor.id));
   actorRows=data.items.filter(actor=>!excluded.has(actor.id));actorWindow='';
   if(!actorRows.length){grid.replaceChildren();grid.style.paddingBlock='';}
   else paintActors(true);
   indexActors();
   $('actors-status').textContent=actorRows.length?'':'演员库暂无符合条件的演员';
   $('pages').hidden=total<=1;$('pages').querySelector('span').textContent=page+' / '+total;
   $('page-prev').disabled=page<=1;$('page-next').disabled=page>=total;
   if(target===(saved?.page||1)){actorsReady=true;restoreIfReady();}
  }catch(error){if(error.name!=='AbortError')$('actors-status').textContent=error.message;}
 }
 function results(data){
  const content=$('search-results');content.replaceChildren();
  if(!data.actors.length&&!data.works.length&&!data.regions?.length&&!data.series?.length){
   content.append(make('p','未找到匹配的演员、作品、星域或系列','studio-note'));return;
  }
  if(data.regions?.length){
   content.append(make('h3','厂商星域'));
   for(const region of data.regions)content.append(button(region.name+' · 定位星域',()=>{
    search.close();window.ModeNavigation.go('/center/epoch/sky?'+new URLSearchParams({region:region.id}));
   }));
  }
  if(data.series?.length){
   content.append(make('h3','作品系列'));
   for(const series of data.series){
    const item=button(series.label,()=>void openSeries(series));
    item.append(make('small',series.count+' 部'));content.append(item);
   }
  }
  if(data.actors.length){
   content.append(make('h3','演员'));
   for(const actor of data.actors){
    const entry=button(actor.name,()=>gallery.open(actor,entry));entry.append(make('small',workCount(actor)));content.append(entry);
   }
  }
  if(data.works.length){
   content.append(make('h3','作品'));
   for(const work of data.works){
    const entry=button(work.code+' · '+work.title,()=>work.playable?fromSearch(work):toast(work.code+' 暂无可播放视频'));
    entry.append(make('small',work.playable?'播放':'暂无视频'));
    const row=make('div','','cinema-result-work');row.append(entry);
    if(!work.playable&&work.actors.length){
     for(const actor of work.actors){
      const entry=button('查看 '+actor.name+' 的时间轴',()=>gallery.open(actor,entry,work.code));
      row.append(entry);
     }
    }
    content.append(row);
   }
  }
 }
 function presentQueue(items,origin,title,start=null){
  const playable=items.filter(item=>item.video);
  const work=start||playable[0];
  if(!work)return false;
  player.open(work,playable,origin,null,{sequence:true,title});
  return true;
 }
 async function openSeries(series){
  searchRequest?.abort();clearTimeout(searchTimer);
  const request=new AbortController();searchRequest=request;
  const content=$('search-results');
  content.replaceChildren(make('p','正在读取本地系列…','studio-note'));
  try{
   const data=await read('/series?'+new URLSearchParams({series:series.value}),{signal:request.signal});
   if(request!==searchRequest||!search.open)return;
   const list=data.items,playable=list.filter(item=>item.video);
   content.replaceChildren(button('← 返回搜索结果',()=>void searchLocal()),make('h3',series.label));
   if(series.count>list.length)content.append(make('p','按发行日期显示前 '+list.length+' 部','studio-note'));
   if(playable.length)content.append(button('播放系列 · '+playable.length+' 部可播',()=>presentQueue(list,'search',series.label)));
   else content.append(make('p','该系列暂无可播作品','studio-note'));
   for(const work of list){
    if(work.video)content.append(button(work.code+' · '+work.title,()=>presentQueue(list,'search',series.label,work)));
    else{
     const entry=make('a',work.code+' · '+work.title,'cinema-series-work');
     entry.href='/works/'+encodeURIComponent(work.code);content.append(entry);
    }
   }
  }catch(error){if(error.name!=='AbortError'&&request===searchRequest)content.textContent=error.message;}
 }
 async function searchLocal(){
  searchRequest?.abort();
  const request=new AbortController();searchRequest=request;
  const q=field.value.trim();
  if(!q){$('search-results').replaceChildren(make('p','搜索本地演员、作品、星域或系列','studio-note'));return;}
  try{
   const data=await read('/search?'+new URLSearchParams({q}),{signal:request.signal});
   if(request===searchRequest)results(data);
  }catch(error){if(error.name!=='AbortError')$('search-results').textContent=error.message;}
 }
 function openSearch(){if(search.open)return;search.showModal();field.focus();}
 $('search-open').onclick=openSearch;
 let programRequest=null;
 $('program-open').onclick=()=>{program.showModal();$('program-status').textContent='';};
 for(const control of program.querySelectorAll('[data-program]'))control.onclick=async()=>{
  if(programRequest)return;
  const request=new AbortController();programRequest=request;
  $('program-status').textContent='正在整理本地可播队列…';
  control.setAttribute('aria-busy','true');
  try{
   const data=await read('/screenings?'+new URLSearchParams({theme:control.dataset.program}),{signal:request.signal});
   if(request!==programRequest||!program.open)return;
   if(!data.items.length){$('program-status').textContent='这个主题暂无可播作品';return;}
   program.close();presentQueue(data.items,'program',control.textContent);
  }catch(error){if(error.name!=='AbortError'&&program.open)$('program-status').textContent=error.message;}
  finally{if(request===programRequest)programRequest=null;control.removeAttribute('aria-busy');}
 };
 program.addEventListener('close',()=>{if(!program.open){programRequest?.abort();programRequest=null;}});
 const caption=$('stage-caption'),stageCopy=$('stage-copy'),stagePlay=$('stage-play'),backdrop=$('stage-backdrop');
 let stageActor=null,artCode='',activeArt=null,artRequest=0,stagePlayRequest=0,chromeTimer=0,tourTimer=0;
 function stageArt(code){
  if(code===artCode)return;
  artCode=code;
  const request=++artRequest;
  const commit=image=>{
   if(request!==artRequest)return;
   const previous=activeArt;activeArt=image;
   for(const layer of backdrop.children)if(layer!==previous)layer.remove();
   if(image)backdrop.append(image);
   if(reduced.matches){
    if(image)image.style.opacity='.58';
    previous?.remove();return;
   }
   if(image)image.animate([{opacity:0},{opacity:.58}],{duration:660,easing:'ease',fill:'forwards'});
   if(previous){
    const opacity=getComputedStyle(previous).opacity;
    previous.getAnimations().forEach(effect=>effect.cancel());
    previous.animate([{opacity},{opacity:0}],{duration:660,easing:'ease',fill:'forwards'}).finished
     .catch(()=>{}).finally(()=>previous.remove());
   }
  };
  if(!code){commit(null);return;}
  const image=new Image();image.alt='';image.decoding='async';
  image.onload=()=>commit(image);image.onerror=()=>commit(null);
  image.src='/api/works/'+encodeURIComponent(code)+'/image?local_only=true';
 }
 function paintStage(actor){
  const visible=isStage()&&!!actor;
  caption.hidden=!visible;
  if(!visible){stageActor=null;stagePlayRequest++;stageArt('');return;}
  const code=actor.featured?.code||'';
  stageArt(code);
  if(stageActor===actor)return;
  stagePlayRequest++;
  stageActor=actor;
  stagePlay.disabled=!actor.playable_count;
  stagePlay.textContent='播放代表作';
  const details=make('div','','cinema-stage-meta');
  if(actor.featured?.studio_display)details.append(make('span',actor.featured.studio_display,'cinema-stage-label'));
  details.append(make('span',workCount(actor)));
  if(code)details.append(make('span','代表作 '+code));
  const content=make('div','','cinema-stage-caption-content');
  content.append(make('h3',actor.name),details);
  if(reduced.matches){stageCopy.replaceChildren(content);return;}
  const previous=stageCopy.lastElementChild;
  for(const node of [...stageCopy.children])if(node!==previous)node.remove();
  if(previous){
   previous.setAttribute('aria-hidden','true');
   const opacity=getComputedStyle(previous).opacity;
   previous.getAnimations().forEach(effect=>effect.cancel());
   previous.animate([{opacity},{opacity:0}],{duration:150,fill:'forwards'}).finished
    .catch(()=>{}).finally(()=>previous.remove());
  }
  stageCopy.append(content);
  content.animate([{opacity:0,translate:'0 5px'},{opacity:1,translate:'0 0'}],{duration:310,easing:'ease-out'});
 }
 function wakeStage(){
  clearTimeout(chromeTimer);
  $('home').classList.remove('cinema-stage-idle');
  if(isStage()&&!reduced.matches)chromeTimer=setTimeout(()=>$('home').classList.add('cinema-stage-idle'),3400);
 }
 function setTour(active){
  const toggle=$('stage-tour');
  clearInterval(tourTimer);tourTimer=0;
  toggle.setAttribute('aria-pressed',String(active));
  if(active)tourTimer=setInterval(()=>{
   if(document.hidden||$('home').hidden||$('home').inert||saving||drawerOpen()||document.querySelector('dialog[open]')||shelf.length<2)return;
   rail.go((rail.current()+1)%shelf.length);
  },7200);
 }
 function setDrawer(open){
  const toggle=$('library-toggle');
  if(!open&&directory.contains(document.activeElement)&&!toggle.hidden)toggle.focus({preventScroll:true});
  directory.classList.toggle('is-expanded',open);
  directory.inert=isStage()&&!open;
  toggle.setAttribute('aria-expanded',String(open));
  toggle.textContent=open?'⌄ 收起演员库':'⌃ 演员库';
  scheduleActors();
  wakeStage();
 }
 function stageMode(active){
  $('stage-toggle').setAttribute('aria-pressed',String(active));
  $('stage-toggle').textContent=active?'退出舞台':'舞台模式';
  shelfView.classList.toggle('is-stage',active);
  $('home').classList.toggle('cinema-stage-mode',active);
  $('library-toggle').hidden=!active;
  $('stage-theme').hidden=$('stage-tour').hidden=!active;
  setDrawer(false);
  if(!active)setTour(false);
  if(shelf.length)rail.reveal(rail.current());
  paintStage(shelf[rail.current()]);
 }
 $('library-toggle').onclick=()=>setDrawer(!drawerOpen());
 let lastWake=0;
 $('home').addEventListener('pointermove',()=>{
  if(!isStage()||performance.now()-lastWake<200)return;
  lastWake=performance.now();wakeStage();
 },{passive:true});
 $('home').addEventListener('focusin',wakeStage);
 $('stage-tour').onclick=()=>setTour(!tourTimer);
 $('stage-gallery').onclick=()=>{
  if(stageActor&&!saving)gallery.open(stageActor,shelfCard(stageActor.id)?.querySelector('.cinema-shelf-open'));
 };
 stagePlay.onclick=async()=>{
  const actor=stageActor;
  if(!actor?.playable_count||saving||stagePlay.disabled)return;
  const request=++stagePlayRequest;
  stagePlay.disabled=true;stagePlay.textContent='正在读取…';
  try{
   const items=timelines.get(actor.id)||await read('/actors/'+actor.id+'/timeline').then(data=>data.items);
   timelines.set(actor.id,items);
   if(request!==stagePlayRequest||!isStage()||stageActor!==actor||gallery.active()||document.querySelector('dialog[open]'))return;
   const playable=items.filter(work=>work.video);
   const work=playable.find(item=>item.video.position>0)||
    playable.find(item=>item.code===actor.featured?.code)||playable[Math.floor(Math.random()*playable.length)];
   if(work)player.open(work,items,'stage');
   else toast('这位演员暂无可播放作品');
  }catch(error){if(stageActor===actor)toast(error.message);}
  finally{
   if(request===stagePlayRequest&&stageActor===actor){
    stagePlay.disabled=false;stagePlay.textContent='播放代表作';
   }
  }
 };
 const incoming=new URLSearchParams(location.search);
 const curated=incoming.get('curated')==='1';
 stageMode(curated||!!saved?.stage);
 if(curated){
  history.replaceState(history.state,'','/center/cinema');
  toast('已应用星穹策展阵容');
 }
 $('stage-toggle').onclick=()=>stageMode(!$('shelf').classList.contains('is-stage'));
 $('edit').onclick=()=>{editor.showModal();editList();};
 const theme=$('preset-theme'),region=$('preset-region'),presetPreview=$('preset-preview'),presetApply=$('preset-apply');
 const presetStatus=$('preset-status');
 $('stage-theme').onclick=()=>{
  editor.showModal();editList();$('preset').open=true;theme.focus({preventScroll:true});
  void previewPreset();
 };
 let presetDraft=[],presetRequest=0;
 async function previewPreset(){
  const request=++presetRequest;
  presetDraft=[];presetApply.hidden=true;presetPreview.disabled=true;
  presetStatus.textContent='正在整理本地档案…';
  try{
   const result=await read('/shelf/preset?'+new URLSearchParams({theme:theme.value,region:theme.value==='region'?region.value:''}));
   if(request!==presetRequest||!editor.open)return;
   region.replaceChildren(...result.regions.map(row=>new Option(row.name,row.id)));
   region.value=result.region;
   presetDraft=result.actors;presetApply.hidden=!presetDraft.length;
   presetStatus.textContent=presetDraft.length?'将替换当前展厅名单：'+presetDraft.map(actor=>actor.name).join('、'):
    theme.value==='region'?'暂无已匹配作品的厂商星域。可在纪元的星穹查看星域。':'现有记录不足以生成这个主题。';
  }catch(error){if(editor.open&&request===presetRequest)presetStatus.textContent=error.message;}
  finally{if(request===presetRequest)presetPreview.disabled=false;}
 }
 presetPreview.onclick=previewPreset;
 theme.onchange=()=>{$('preset-region-input').hidden=theme.value!=='region';region.replaceChildren();void previewPreset();};
 region.onchange=previewPreset;
 presetApply.onclick=async()=>{
  if(!presetDraft.length||saving)return;
  presetApply.disabled=true;
  try{if(await updateShelf(presetDraft,'已应用展厅主题')){presetDraft=[];presetApply.hidden=true;presetStatus.textContent='已应用';await actors(page);}}
  finally{presetApply.disabled=false;}
 };
 editor.addEventListener('close',()=>{presetRequest++;presetDraft=[];presetApply.hidden=true;presetPreview.disabled=false;presetStatus.textContent='';});
 $('prev').onclick=()=>rail.go(rail.current()-1);$('next').onclick=()=>rail.go(rail.current()+1);
 $('page-prev').onclick=()=>{if(page>1)actors(page-1);};$('page-next').onclick=()=>{if(page<total)actors(page+1);};
 form.onsubmit=event=>{event.preventDefault();clearTimeout(actorTimer);actors();};
 form.oninput=()=>{clearTimeout(actorTimer);if(form.checkValidity())actorTimer=setTimeout(()=>actors(),230);};
 const actorFilters=form.querySelector('.cinema-actor-filter');
 actorFilters.ontoggle=async()=>{
  if(!actorFilters.open)return;
  const select=form.elements.region,value=select.value;
  try{
   const data=await read('/shelf/preset?theme=region');
   select.replaceChildren(new Option('全部星域',''),...data.regions.map(row=>new Option(row.name,row.id)));
   if(value&&data.regions.some(row=>row.id===value))select.value=value;
  }catch(error){$('actors-status').textContent=error.message;}
 };
 field.oninput=()=>{clearTimeout(searchTimer);searchTimer=setTimeout(searchLocal,210);};
 for(const dialog of [search,editor,program]){
  dialog.querySelector('[data-close]').onclick=()=>dialog.close();
  dialog.addEventListener('click',event=>{
   if(event.target!==dialog)return;
   const rect=dialog.getBoundingClientRect();
   if(event.clientX<rect.left||event.clientX>rect.right||event.clientY<rect.top||event.clientY>rect.bottom)dialog.close();
  });
 }
 document.addEventListener('keydown',event=>{
  if(event.key==='Escape'&&isStage()&&drawerOpen()&&!gallery.active()&&!document.querySelector('dialog[open]')){
   event.preventDefault();setDrawer(false);$('library-toggle').focus({preventScroll:true});return;
  }
  if(!gallery.active()&&(event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='k'&&!document.querySelector('dialog[open]:not(#cinema-search)')){
   event.preventDefault();openSearch();
  }
 });
 read('/shelf').then(rows=>{shelf=rows;shelfAvailable=true;refreshShelf(saved?.shelfIndex||0);})
  .catch(error=>{$('shelf-empty').textContent=error.message;})
  .finally(()=>{shelfReady=true;actors(Math.max(1,Number(saved?.page)||1));});
 const target=Number(incoming.get('view_actor'));
 if(Number.isSafeInteger(target)&&target>0&&!history.state?.cinemaGallery){
  history.replaceState(history.state,'','/center/cinema');
  fetch('/api/studio/actors/'+target,{cache:'no-store'}).then(async response=>{
   if(!response.ok)throw Error('无法找到星穹所选演员');
   const actor=await response.json();
   await gallery.open({...actor,name:actor.display_name||actor.name},null,incoming.get('work'),{restore:true});
  }).catch(error=>toast(error.message));
 }
})();
