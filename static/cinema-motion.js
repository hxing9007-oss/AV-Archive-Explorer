(() => {
 'use strict';
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');
 const fine=matchMedia('(hover: hover) and (pointer: fine)');
 const selector='.timeline-dated:not(.is-compact) .timeline-card,.timeline-undated .timeline-card,.cinema-shelf-card,.cinema-actor-open,.cinema-film-card';
 const light=document.createElement('span');
 light.className='cinema-surface-light';light.setAttribute('aria-hidden','true');
 let card=null,bounds=null,frame=0,fade=0,x=0,y=0;

 function clear(){
  if(!card)return;
  cancelAnimationFrame(frame);frame=0;
  card.classList.remove('cinema-lit');
  card.style.removeProperty('--hover-x');card.style.removeProperty('--hover-y');
  light.classList.remove('is-lit');
  fade=setTimeout(()=>light.remove(),230);
  card=null;
 }

 function paint(){
  frame=0;
  if(!card?.isConnected){clear();return;}
  const dx=Math.max(-.5,Math.min(.5,(x-bounds.left)/bounds.width-.5));
  const dy=Math.max(-.5,Math.min(.5,(y-bounds.top)/bounds.height-.5));
  card.style.setProperty('--hover-x',(-dy*8).toFixed(2)+'deg');
  card.style.setProperty('--hover-y',(dx*8).toFixed(2)+'deg');
  light.style.setProperty('--gloss-x',(dx*55).toFixed(2)+'%');
  light.style.setProperty('--gloss-y',(dy*55).toFixed(2)+'%');
  card.classList.add('cinema-lit');light.classList.add('is-lit');
 }

 document.addEventListener('pointermove',event=>{
  if(!fine.matches||reduced.matches||event.pointerType!=='mouse'||event.buttons){clear();return;}
  const next=event.target.closest(selector);
  if(!next||next.closest('.is-dragging')||next.disabled){clear();return;}
  if(next!==card){
   clear();clearTimeout(fade);light.remove();
   const surface=next.querySelector('.studio-work-image,.cinema-portrait,.cinema-film-art');
   if(!surface)return;
   bounds=next.getBoundingClientRect();
   if(!bounds.width||!bounds.height)return;
   card=next;surface.append(light);
  }
  x=event.clientX;y=event.clientY;
  if(!frame)frame=requestAnimationFrame(paint);
 },{passive:true});
 document.addEventListener('pointerout',event=>{if(card&&!card.contains(event.relatedTarget))clear();},{passive:true});
 for(const type of ['pointerdown','pointercancel','scroll','close'])document.addEventListener(type,clear,true);
 window.addEventListener('resize',clear,{passive:true});
 reduced.addEventListener('change',clear);
 fine.addEventListener('change',clear);
 window.CinemaMotion={clear};
})();
