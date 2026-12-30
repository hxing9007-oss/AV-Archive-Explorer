/* Shared title/avatar placement across normal navigation; no fullscreen intermediary. */
(() => {
 'use strict';
 if(window.parent!==window)return;
 const reduced=matchMedia('(prefers-reduced-motion: reduce)'),key='library-shared-entry';
 const root=document.documentElement;
 const arrivalTiming={duration:540,easing:'cubic-bezier(.25,.55,.25,1)',fill:'both'};
 let entering=null,shared=[],observer=null,expiry=null,frame=null,lift=[],bridges=[],flight=[],cascade=[],coverWait=0,watchCover=null;
 let pageTimer=0,settingsVersion=0,pageRendered=false;
 const pageKind=location.pathname.startsWith('/center/')?'studio':(/^\/(browse)?$/.test(location.pathname)?'catalog':'');
 const sections={
  actor:'.workspace-breadcrumb,.dossier-eyebrow,.actor-avatar-toggle,.dossier-label,.actor-original-name,.dossier-aliases,.dossier-actions,.dossier-details,#workspace-inline-status,.actor-library',
  work:'.detail-navigation,.detail-page-heading,#detail-date,.original-title,.detail-editor-tools,#detail-cover-column,#detail-overview,.detail-sidebar,.summary-reading-panel,#sample-gallery,#detail-maintenance'
 };
 function finishShared(){
  observer?.disconnect();observer=null;clearTimeout(expiry);expiry=null;
  clearTimeout(coverWait);coverWait=0;if(watchCover){window.removeEventListener('detail-cover-resolved',watchCover);watchCover=null;}
  cancelAnimationFrame(frame);frame=null;
  shared.forEach(animation=>animation.cancel());shared=[];
  bridges.forEach(node=>node?.remove());bridges=[];
  flight.forEach(node=>delete node.dataset.sharedFlight);flight=[];
  delete root.dataset.sharedEntry;delete root.dataset.sharedCompanion;delete root.dataset.pageReveal;
 }
 function clearPageGate(){clearTimeout(pageTimer);delete root.dataset.pagePending;}
 function cancelCascade(){cascade.forEach(animation=>animation.cancel());cascade=[];}
 function stop(){entering?.cancel();entering=null;lift.forEach(animation=>animation.cancel());lift=[];cancelCascade();clearPageGate();settingsVersion++;delete root.dataset.settingsPending;finishShared();}
 function animateSections(nodes,returning=false){
  if(reduced.matches)return;
  cancelCascade();
  const frameTop=document.getElementById('actor-works-browser')?.getBoundingClientRect().top??0;
  const blocks=nodes.map(node=>{
   const box=node.getBoundingClientRect(),offset=node.ownerDocument===document?0:frameTop;
   return {node,top:box.top+offset,bottom:box.bottom+offset,height:box.height};
  }).filter(({node,top,bottom,height})=>node.animate&&height&&bottom>0&&top<innerHeight+120&&
    (returning||!node.ownerDocument.defaultView.Presentation?.isCard?.(node)))
   .sort((a,b)=>a.top-b.top).slice(0,16);
  let row=-1,lastTop=-Infinity;
  cascade=blocks.map(({node,top})=>{
   if(top-lastTop>6){lastTop=top;row++;}
   return node.animate([{opacity:0,translate:`0 ${returning?-4:-6}px`},{opacity:1,translate:'0 0'}],
    {delay:Math.min(row,4)*26,duration:240,easing:'cubic-bezier(.22,.65,.34,1)',fill:'backwards'});
  });
 }
 function revealPage(kind,coverLanded=false){
  finishShared();const nodes=[...document.querySelectorAll(sections[kind])];
  animateSections(coverLanded?nodes.flatMap(node=>node.id==='detail-cover-column'?[...node.querySelectorAll('.cover-heading,.cover-state')]:[node]):nodes);
 }
 function pageBlocks(container){
  if(!container)return [];
  return Array.from(container.children).flatMap(node=>{
   if(node.matches('.studio-loading,#app-status'))return [];
   return node.matches('#settings-content,#collection,.studio-grid,.studio-actor-grid,#works-grid')?pageBlocks(node):[node];
  });
 }
 function ready(){
  pageRendered=true;
  if(!root.dataset.pagePending)return;
  clearPageGate();
  if(window.LibraryNavigation?.isReturning())return;
  animateSections(pageBlocks(document.querySelector(pageKind==='studio'?'#studio-content':'#catalog-view')));
 }
 function restored(){
  clearPageGate();
  if(pageKind==='studio'){
   const blocks=pageBlocks(document.querySelector('#studio-content'));
   const actorLibrary=document.querySelector('.actor-library'),frame=document.getElementById('actor-works-browser');
   let catalog;try{catalog=frame?.contentDocument?.querySelector('#catalog-view');}catch{}
   if(actorLibrary&&catalog&&frame.getClientRects().length){
    animateSections([...blocks.filter(node=>node!==actorLibrary),actorLibrary.querySelector('header'),...pageBlocks(catalog)].filter(Boolean),true);
   }else animateSections(blocks,true);
  }else if(pageKind==='catalog')animateSections(pageBlocks(document.querySelector('#catalog-view')),true);
  else if(document.querySelector('#detail-content'))revealPage('work');
 }
 async function switchSettings(render){
  if(reduced.matches)return render();
  const version=++settingsVersion;
  const surface=document.getElementById('settings-content');
  entering?.cancel();
  if(surface?.children.length){
   const fade=entering=surface.animate([{opacity:1},{opacity:.5}],{duration:110,easing:'ease-in'});
   try{await fade.finished;}catch{}
   if(version!==settingsVersion)return;
  }
  root.dataset.settingsPending='';
  try{await render();}finally{
   if(version===settingsVersion){delete root.dataset.settingsPending;entering=window.PageFlow?.enter(surface);}
  }
 }
 function readEntry(consume=false){
  let entry;try{entry=JSON.parse(sessionStorage.getItem(key));if(consume)sessionStorage.removeItem(key);}catch{return null;}
  if(!entry||entry.path!==location.pathname||Date.now()-entry.time>15000||!['actor','work'].includes(entry.kind)||reduced.matches)return null;
  if(!entry.rect||!['x','y','width','height'].every(k=>Number.isFinite(entry.rect[k]))||entry.rect.width<=0||entry.rect.height<=0)return null;
  return entry;
 }
 function showBridge(entry){
  const appearance=entry.appearance;if(!appearance?.text&&!appearance?.image)return;
  const node=document.createElement('div');node.className='shared-entry-bridge';node.setAttribute('aria-hidden','true');
  const {x,y,width,height}=entry.rect;
  Object.assign(node.style,{left:x+'px',top:y+'px',width:width+'px',height:height+'px',
   color:appearance.color,fontFamily:appearance.family,fontWeight:appearance.weight,fontSize:entry.fontSize+'px',lineHeight:appearance.lineHeight});
  if(entry.kind==='actor'||entry.kind==='cover'){
   node.classList.add('shared-entry-portrait');node.style.backgroundColor=appearance.background;node.style.borderRadius=appearance.radius;
   if(entry.kind==='cover')node.classList.add('shared-entry-artwork');
   if(appearance.image){
    const image=new Image();image.alt='';image.src=appearance.image;
    if(entry.kind==='cover'&&appearance.fit)image.style.objectFit=appearance.fit;
    node.append(image);
   }else node.textContent=appearance.text;
  }else node.textContent=appearance.text;
  document.body.append(node);return node;
 }
 function sharedEntry(){
  const entry=readEntry(true);if(!entry)return false;
  root.dataset.pageReveal=entry.kind;
  root.dataset.sharedEntry=entry.kind;
  const parts=[{data:entry,selector:entry.kind==='actor'?'#workspace-portrait':'#detail-title'}];
  if(entry.companion){
   parts.push({data:entry.companion,selector:entry.kind==='actor'?'.dossier-main > h2':'#detail-code'});
   root.dataset.sharedCompanion=entry.kind;
  }
  bridges=parts.map(part=>showBridge(part.data));
  const coverBridge=entry.cover?showBridge(entry.cover):null;
  if(coverBridge)bridges.push(coverBridge);
  let waitExpired=false;
  const begin=()=>{
   const candidates=parts.map(part=>document.querySelector(part.selector));
   if(candidates.some(candidate=>!candidate?.textContent.trim()||!candidate.getClientRects().length))return;
   const cover=entry.kind==='work'?document.getElementById('detail-cover'):null;
   const display=cover?.closest('.cover-display');
   const usableCover=display?.dataset.imageState==='ready'&&cover.getClientRects().length&&cover.naturalWidth;
   const waitingForCover=display&&!waitExpired&&(!window.DetailCoverView?.resolved||(!window.DetailCoverView.hidden&&!usableCover&&display.dataset.imageState!=='error'));
   if(waitingForCover){if(!coverWait)coverWait=setTimeout(()=>{coverWait=0;waitExpired=true;begin();},220);return;}
   observer?.disconnect();observer=null;
   clearTimeout(coverWait);coverWait=0;
   // Measure after the content and its initial layout have had a frame to settle.
   frame=requestAnimationFrame(()=>{
    if(candidates.some(candidate=>!candidate.isConnected||!candidate.animate)){finishShared();return;}
    flight=candidates;
    for(const [index,candidate] of candidates.entries()){
    const data=parts[index].data,bridge=bridges[index];
    const end=candidate.getBoundingClientRect(),from=data.rect;
    if(!end.width||!end.height){bridge?.remove();continue;}
    candidate.dataset.sharedFlight='';
    const targetFont=parseFloat(getComputedStyle(candidate).fontSize);
    const ratio=data.kind==='actor'?from.width/end.width:(data.fontSize||16)/targetFont;
    const scale=Math.max(.2,Math.min(1,ratio||1));
    const dx=from.x-end.x,dy=from.y-end.y;
    shared.push(candidate.animate([
     {transformOrigin:'0 0',transform:`translate3d(${dx}px, ${dy}px, 0) scale(${scale})`},
     {transformOrigin:'0 0',transform:'translate3d(0, 0, 0) scale(1)'}
    ],arrivalTiming));
    if(bridge){
     bridge.animate([{transform:'translate3d(0, 0, 0) scale(1)'},{transform:`translate3d(${-dx}px, ${-dy}px, 0) scale(${1/scale})`}],arrivalTiming);
     bridge.animate([{opacity:1},{opacity:0}],{duration:145,fill:'both'});
     shared.push(candidate.animate([{opacity:0},{opacity:1}],{duration:145,fill:'backwards'}));
    }
    }
    delete root.dataset.sharedEntry;delete root.dataset.sharedCompanion;
    let coverLanded=false;
    if(usableCover&&!window.DetailCoverView?.hidden){
     const end=imageBox(cover),from=entry.cover?.rect,bridge=coverBridge;
     if(bridge&&from?.width>0&&end.width>0){
      flight.push(display);display.dataset.sharedFlight='';coverLanded=true;
      const x=end.x-from.x,y=end.y-from.y;
      shared.push(bridge.animate([
       {transform:'translate3d(0,0,0) scale(1)',opacity:1},
       {transform:`translate3d(${x}px,${y}px,0) scale(${end.width/from.width},${end.height/from.height})`,opacity:1}
      ],arrivalTiming));
      shared.push(display.animate([{opacity:0},{opacity:0}],arrivalTiming));
     }else{
      flight.push(display);display.dataset.sharedFlight='';coverLanded=true;
      shared.push(display.animate([{opacity:0},{opacity:0,offset:.55},{opacity:1}],arrivalTiming));
     }
    }else if(coverBridge){
     shared.push(coverBridge.animate([{opacity:1},{opacity:0}],{duration:145,fill:'both'}));
    }
    clearTimeout(expiry);
    const animations=shared;
    Promise.all(animations.map(animation=>animation.finished)).then(()=>{if(shared===animations)revealPage(entry.kind,coverLanded);},()=>{});
   });
  };
  observer=new MutationObserver(begin);observer.observe(document.body,{childList:true,subtree:true,characterData:true,...(entry.kind==='work'?{attributeFilter:['hidden','data-image-state']}:{})});
  if(entry.kind==='work'){watchCover=()=>{if(observer)begin();};window.addEventListener('detail-cover-resolved',watchCover);}
  expiry=setTimeout(finishShared,2500);begin();return true;
 }
 function arrive(){
  stop();if(sharedEntry()||reduced.matches||window.LibraryNavigation?.isReturning())return;
  if(pageKind){if(!pageRendered){root.dataset.pagePending=pageKind;pageTimer=setTimeout(ready,4000);}return;}
  const surface=document.querySelector('.studio-main,.detail-shell,main');
  entering=window.PageFlow?.enter(surface);
 }
 function imageBox(image){
  const rect=image.getBoundingClientRect();
  const fit=image.ownerDocument.defaultView.getComputedStyle(image).objectFit;
  if(fit==='cover'||fit==='fill')return {x:rect.x,y:rect.y,width:rect.width,height:rect.height,fit};
  const scale=Math.min(rect.width/image.naturalWidth,rect.height/image.naturalHeight);
  const width=image.naturalWidth*scale,height=image.naturalHeight*scale;
  return {x:rect.x+(rect.width-width)/2,y:rect.y+(rect.height-height)/2,width,height,fit:'contain'};
 }
 function navigate(url,card,kind='work'){
  stop();
  if(reduced.matches||!card?.isConnected){location.assign(url);return;}
  const caption=card.closest('.actor-timeline')?.querySelector('[data-timeline-caption]:not([hidden])');
  const heading=(caption?.dataset.workCode===card.dataset.work?caption:null)||card.querySelector('h3:not([hidden]),.card-title,.work-title,h2')||card.querySelector('strong');
  const anchor=kind==='actor'?(card.querySelector('[data-actor-avatar]')||card):(heading||card);
  const companion=kind==='actor'?heading:(card.querySelector('[data-motion-code]')||card.querySelector('.card-code,.studio-work-meta strong'));
  const secondary=companion!==anchor&&companion?.animate?companion:null;
  const thumbnail=kind==='work'?card.querySelector('.studio-work-image img,.cover img'):null;
  const cover=thumbnail?.complete&&thumbnail.naturalWidth&&thumbnail.getClientRects().length?thumbnail:null;
  const coverStart=cover?imageBox(cover):null;
  let liftCover=!!cover;try{liftCover=!!cover&&sessionStorage.getItem('detail-cover-motion')!=='hidden';}catch{}
  function capture(element,kind,fontScale){
   const rect=element.getBoundingClientRect();let x=rect.x,y=rect.y;
   if(card.ownerDocument!==document){const frame=document.getElementById('actor-works-browser');if(frame){const f=frame.getBoundingClientRect();x+=f.x;y+=f.y;}}
   const fontElement=element.querySelector(kind==='actor'?'[data-actor-avatar-initial]':'button,a')||element;
   const view=element.ownerDocument.defaultView,style=view.getComputedStyle(fontElement),anchorStyle=view.getComputedStyle(element);
   const fontSize=parseFloat(style.fontSize)*fontScale;
   const avatar=kind==='actor'?element.querySelector('img'):null;
   const image=avatar?.complete&&avatar.naturalWidth&&avatar.getBoundingClientRect().width&&view.getComputedStyle(avatar).visibility==='visible'?avatar.currentSrc:'';
   const appearance={text:fontElement.textContent.trim(),image,color:style.color,family:style.fontFamily,weight:style.fontWeight,
    lineHeight:`${(parseFloat(style.lineHeight)||parseFloat(style.fontSize)*1.35)*fontScale}px`,background:anchorStyle.backgroundColor,radius:anchorStyle.borderRadius};
   return {kind,rect:{x,y,width:rect.width,height:rect.height},fontSize,appearance};
  }
  function leave(fontScale=1){
   const entry=capture(anchor,kind,fontScale);
   if(secondary){
    const related=capture(secondary,kind==='actor'?'name':'code',fontScale);
    if(related.rect.width&&related.rect.height&&related.appearance.text)entry.companion=related;
   }
   if(liftCover&&coverStart?.width>0){
    const rect=imageBox(cover);
    const frameElement=cover.ownerDocument!==document?document.getElementById('actor-works-browser'):null;
    if(frameElement){const frameBox=frameElement.getBoundingClientRect();rect.x+=frameBox.x;rect.y+=frameBox.y;}
    entry.cover={kind:'cover',rect,appearance:{image:cover.currentSrc,radius:'8px',fit:rect.fit}};
   }
   try{sessionStorage.setItem(key,JSON.stringify({...entry,path:new URL(url,location.origin).pathname,time:Date.now()}));}catch{}
   location.assign(url);
  }
  if(!anchor.animate||(kind==='work'&&!heading)){leave();return;}
  // Pass the final position into the next document, even if its data is still loading.
  const scale=1.035;
  const animations=[anchor,secondary,liftCover?cover:null].filter(Boolean).map(element=>element.animate([
   {transformOrigin:'0 0',transform:'translate3d(0, 0, 0) scale(1)'},
   {transformOrigin:'0 0',transform:`translate3d(0, -12px, 0) scale(${scale})`}
  ],{duration:170,easing:'cubic-bezier(.25,.4,.65,.9)',fill:'forwards'}));
  lift=animations;
  Promise.all(animations.map(animation=>animation.finished)).then(()=>{if(lift===animations)leave(scale);},()=>{});
 }
 window.PageMotion={navigate,ready,restored,switchSettings};
 if(document.readyState==='loading'){
  const pending=readEntry();if(pending)root.dataset.pageReveal=pending.kind;
  else if(pageKind&&!reduced.matches)root.dataset.pagePending=pageKind;
  document.addEventListener('DOMContentLoaded',arrive,{once:true});
 }else arrive();
 window.addEventListener('pageshow',event=>{
  if(event.persisted)requestAnimationFrame(()=>{if(!window.LibraryNavigation?.isReturning())restored();});
 });
 window.addEventListener('library:before-navigate',stop);window.addEventListener('pagehide',stop);
 reduced.addEventListener('change',()=>{if(reduced.matches){if(lift.length)lift.forEach(animation=>animation.finish());else stop();}});
})();
