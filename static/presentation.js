(() => {
 'use strict';
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');
 const cardSelector='#works-grid .work-card,.studio-grid .studio-work-card,.studio-actor-grid .studio-actor-card,#release-results .release-card,#cinema-actors .cinema-actor-card:not([data-scroll-card]),.capsule-card[data-work-motion]';
 const artSelector='.cover,.studio-work-image,.release-cover,.studio-avatar,.collection-avatar,.portrait-overlay,.cover-display,.cinema-portrait,.cinema-film-art';
 const seen=new WeakSet(),cards=new Set(),images=new WeakMap(),animations=new Set();
 let frame=0;
 const isCard=node=>node.matches(cardSelector);
 function play(node,keyframes,options){
  if(reduced.matches)return;
  const motion=node.animate(keyframes,options);
  animations.add(motion);
  motion.finished.then(()=>animations.delete(motion),()=>animations.delete(motion));
 }
 function flush(){
  frame=0;
  const added=[...cards];cards.clear();
  if(reduced.matches||document.documentElement.matches('.restoring-library-position,[data-page-reveal]'))return;
  let index=0;
  for(const card of added){
   if(!card.isConnected||document.activeElement&&card.contains(document.activeElement))continue;
   const box=card.getBoundingClientRect();
   if(!box.width||!box.height||box.bottom<=0||box.top>=innerHeight||box.right<=0||box.left>=innerWidth)continue;
   play(card,[{opacity:.43,translate:'0 5px'},{opacity:1,translate:'0 0'}],
    {delay:index*15,duration:80,easing:'ease-out',fill:'backwards'});
   if(++index===12)break;
  }
 }
 function image(img,event=''){
  const surface=img.closest(artSelector);
  if(!surface)return;
  const source=img.getAttribute('src');
  const active=images.get(img);
  if(!source||source.endsWith('/placeholder.svg')||img.hidden){
   if(active){images.delete(img);img.classList.remove('presentation-image-pending');active.surface.classList.remove('presentation-image-loading');}
   return;
  }
  if(!active&&!event&&img.complete)return;
  if(active?.source===source&&!event)return;
  const state=active?.source===source?active:{source,surface};
  images.set(img,state);
  const finish=()=>{
   if(images.get(img)!==state||img.getAttribute('src')!==source)return;
   images.delete(img);img.classList.remove('presentation-image-pending');surface.classList.remove('presentation-image-loading');
   if(img.naturalWidth&&!document.documentElement.hasAttribute('data-page-reveal')&&!img.closest('[data-shared-flight]'))
    play(img,[{opacity:0},{opacity:1}],{duration:150,easing:'ease-out'});
  };
  if(event==='error'||img.complete&&!img.naturalWidth){finish();return;}
  if(!img.complete&&!reduced.matches){img.classList.add('presentation-image-pending');surface.classList.add('presentation-image-loading');}
  if(img.complete)Promise.resolve(img.decode?.()).catch(()=>{}).then(finish);
 }
 function added(node){
  if(node.nodeType!==Node.ELEMENT_NODE)return;
  if(node.tagName==='IMG')image(node);
  for(const img of node.querySelectorAll('img'))image(img);
  const items=isCard(node)?[node]:node.querySelectorAll(cardSelector);
  for(const card of items)if(!seen.has(card)){seen.add(card);cards.add(card);}
  if(cards.size&&!frame)frame=requestAnimationFrame(flush);
 }
 window.Presentation={isCard};
 for(const type of ['load','error'])document.addEventListener(type,event=>{
  if(event.target instanceof HTMLImageElement)image(event.target,type);
 },true);
 const observer=new MutationObserver(records=>{
  for(const record of records){
   if(record.type==='attributes'){image(record.target);continue;}
   for(const node of record.addedNodes)added(node);
  }
 });
 for(const node of document.querySelectorAll('#studio-content,#catalog-view,#reading-time-capsule,#cinema-home,#cinema-gallery,.detail-shell')){
  observer.observe(node,{subtree:true,childList:true,attributes:true,attributeFilter:['src','srcset']});added(node);
 }
 reduced.addEventListener('change',()=>{for(const motion of animations)motion.cancel();animations.clear();});
 window.addEventListener('pagehide',()=>{for(const motion of animations)motion.cancel();animations.clear();});
})();
