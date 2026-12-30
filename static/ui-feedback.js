(() => {
 'use strict';
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');
 const forced=matchMedia('(forced-colors: active)');
 const mouseHover=matchMedia('(any-hover: hover) and (any-pointer: fine) and (forced-colors: none)');
 const buttonSelector=[
  'button','summary','input:is([type="button"],[type="submit"],[type="reset"],[type="image"])',
  'a:is(.btn-primary,.btn-secondary,.btn-danger,.btn-follow,.quiet-button,.detail-button,.ui-icon-button,.studio-nav-link,.mode-switch)',
  ':is(#sidebar,#studio-sidebar) a[href]','nav a[href]','label:is(.btn-primary,.btn-secondary,.btn-danger)',
  '[role="button"]','[role="tab"]','[data-ui-control]'
 ].join(',');
 const pending=new WeakSet(),rebounds=new Map(),markers=new Map(),shakes=new Map();
 let pressed=null,hovered=null;
 const eligible=control=>control?.isConnected&&!control.closest(':disabled,[aria-disabled="true"],[inert]');
 const available=control=>eligible(control)&&!pending.has(control)&&control.getAttribute('aria-busy')!=='true';
 const controlFor=target=>target instanceof Element?target.closest(buttonSelector):null;

 function clearMarker(control){
  const marker=markers.get(control);
  if(!marker)return;
  clearTimeout(marker.timer);marker.node.remove();markers.delete(control);
 }
 function decorate(control,kind,point){
  if(!eligible(control)||forced.matches)return;
  const rect=control.getBoundingClientRect();
  if(!rect.width||!rect.height||!control.getClientRects().length)return;
  clearMarker(control);
  const host=control.closest('dialog[open]')||document.fullscreenElement||document.body;
  const hostStyle=getComputedStyle(host);
  const containing=hostStyle.transform!=='none'||hostStyle.filter!=='none'||hostStyle.perspective!=='none';
  const relative=containing?host.getBoundingClientRect():{left:0,top:0};
  const node=document.createElement('span'),mark=document.createElement('span');
  node.className='ui-button-marker ui-button-'+kind;node.setAttribute('aria-hidden','true');
  const style=getComputedStyle(control);
  Object.assign(node.style,{left:rect.left-relative.left+'px',top:rect.top-relative.top+'px',
   width:rect.width+'px',height:rect.height+'px',color:style.color,borderRadius:style.borderRadius});
  if(kind==='ripple'){
   const x=Math.max(0,Math.min(rect.width,point?point.x-rect.left:rect.width/2));
   const y=Math.max(0,Math.min(rect.height,point?point.y-rect.top:rect.height/2));
   const radius=Math.hypot(Math.max(x,rect.width-x),Math.max(y,rect.height-y));
   Object.assign(mark.style,{width:2*radius+'px',height:2*radius+'px',left:x-radius+'px',top:y-radius+'px'});
  }else mark.textContent='✓';
  node.append(mark);host.append(node);
  const marker={node,timer:setTimeout(()=>clearMarker(control),kind==='ripple'?330:680)};
  markers.set(control,marker);
  if(reduced.matches)return;
  const frames=kind==='ripple'
   ?[{transform:'scale(.08)',opacity:.18},{transform:'scale(1)',opacity:0}]
   :[{transform:'scale(.78)',opacity:0},{transform:'scale(1)',opacity:1,offset:.24},{opacity:1,offset:.72},{opacity:0}];
  mark.animate(frames,{duration:kind==='ripple'?310:660,easing:'ease-out',fill:'both'});
 }
 function report(control,success){
  if(!eligible(control)||!control.getClientRects().length)return;
  if(success){decorate(control,'success');return;}
  if(reduced.matches||forced.matches)return;
  shakes.get(control)?.cancel();
  const shake=control.animate(['0px','-2px','2px','-1px','0px'].map(translate=>({translate})),
   {duration:240,easing:'ease-out',composite:'add'});
  shakes.set(control,shake);
  shake.finished.then(()=>{if(shakes.get(control)===shake)shakes.delete(control);},()=>{});
 }
 async function track(control,operation,{feedback=false}={}){
  if(!control)return operation();
  if(!available(control))return;
  pending.add(control);
  const previous=control.getAttribute('aria-busy');
  control.setAttribute('aria-busy','true');
  let outcome;
  try{
   const result=await operation();
   outcome=result!==false;
   return result;
  }catch(error){
   if(error.name!=='AbortError')outcome=false;
   throw error;
  }finally{
   pending.delete(control);
   if(previous===null)control.removeAttribute('aria-busy');else control.setAttribute('aria-busy',previous);
   if(feedback&&outcome!==undefined)report(control,outcome);
  }
 }
 window.UIFeedback={track,report};

 function restoreOrigin(effect){
  effect.control.style.transformOrigin=effect.origin;
 }
 function cancelRebound(control){
  const effect=rebounds.get(control);
  if(!effect)return;
  effect.animation.cancel();restoreOrigin(effect);rebounds.delete(control);
 }
 function clearPress(rebound=false){
  if(!pressed)return;
  const effect=pressed,{control}=effect;
  pressed=null;
  const progress=effect.animation.effect.getComputedTiming().progress??0;
  effect.animation.cancel();
  if(!rebound||!eligible(control)||reduced.matches){restoreOrigin(effect);return;}
  const frames=[{scale:String(1-.04*progress)},{scale:'.96',offset:.13},{scale:'1.012',offset:.69},{scale:'1'}];
  effect.animation=control.animate(frames,{duration:220,easing:'cubic-bezier(.24,.72,.33,1)',composite:'add'});
  rebounds.set(control,effect);
  effect.animation.finished.then(()=>{if(rebounds.get(control)===effect)cancelRebound(control);},()=>{});
 }
 function press(control,id,point){
  if(!available(control)||reduced.matches||forced.matches)return;
  clearPress();cancelRebound(control);
  const origin=control.style.transformOrigin;
  if(point){
   const box=control.getBoundingClientRect();
   if(!box.width||!box.height)return;
   // Keep the original hit point inside the control even when pressed at an edge.
   control.style.transformOrigin=`${(point.x-box.left)/box.width*100}% ${(point.y-box.top)/box.height*100}%`;
  }
  const animation=control.animate([{scale:'1'},{scale:'.96'}],{
   duration:80,easing:'ease-out',fill:'forwards',composite:'add'
  });
  pressed={control,animation,id,origin};
 }
 document.addEventListener('pointerdown',event=>{
  if(event.button===0&&event.isPrimary)press(controlFor(event.target),event.pointerId,{x:event.clientX,y:event.clientY});
 },{capture:true,passive:true});
 for(const type of ['pointerup','pointercancel'])document.addEventListener(type,event=>{
  if(event.pointerId===pressed?.id)clearPress(type==='pointerup');
 },{capture:true,passive:true});
 document.addEventListener('keydown',event=>{
  if(!event.repeat&&['Enter',' '].includes(event.key))press(controlFor(event.target),event.key);
 },{capture:true,passive:true});
 document.addEventListener('keyup',event=>{if(event.key===pressed?.id)clearPress(true);},{capture:true,passive:true});
 document.addEventListener('click',event=>{
  const control=controlFor(event.target);
  if(!control)return;
  if(!available(control)){
   event.preventDefault();event.stopImmediatePropagation();return;
  }
  if(event.isTrusted&&!reduced.matches&&!forced.matches){
   decorate(control,'ripple',event.detail?{x:event.clientX,y:event.clientY}:null);
  }
 },true);
 document.addEventListener('submit',event=>{
  if(event.submitter&&!available(event.submitter)){
   event.preventDefault();event.stopImmediatePropagation();
  }
 },true);
 function leaveHover(animate=true){
  if(!hovered)return;
  const {control,animation}=hovered;
  const factor=1+.075*(animation.effect.getComputedTiming().progress??0);
  animation.cancel();hovered=null;
  if(animate&&available(control))control.animate([{filter:`brightness(${factor})`},{filter:'brightness(1)'}],
   {duration:150,easing:'ease-out',composite:'add'});
 }
 document.addEventListener('pointerover',event=>{
  if(event.pointerType!=='mouse'||!mouseHover.matches||reduced.matches)return;
  const control=controlFor(event.target);
  if(!available(control)||hovered?.control===control)return;
  leaveHover();
  const animation=control.animate([{filter:'brightness(1)'},{filter:'brightness(1.075)'}],
   {duration:160,easing:'ease-out',fill:'forwards',composite:'add'});
  hovered={control,animation};
 },{passive:true});
 document.addEventListener('pointerout',event=>{
  if(hovered&&!hovered.control.contains(event.relatedTarget))leaveHover();
 },{passive:true});
 document.addEventListener('dragstart',()=>clearPress(),{capture:true,passive:true});

 const cardSelector='.work-card,.studio-work-card,.release-card,[data-work-motion],.actor-deck-link,[data-actor-avatar]';
 const cardEffects=new Map(),settle=260;
 let activeCard=null,point=null,frame=0;
 function disposeCard(effect){
  effect.fade?.cancel();
  effect.mask.remove();
  effect.card.classList.remove('ui-card-motion');
  effect.card.style.removeProperty('--ui-card-transform');
  cardEffects.delete(effect.card);
 }
 function leaveCard(){
  if(!activeCard)return;
  const effect=activeCard;
  activeCard=null;point=null;
  cancelAnimationFrame(frame);frame=0;
  effect.card.style.removeProperty('--ui-card-transform');
  const opacity=getComputedStyle(effect.mask).opacity;
  effect.fade?.cancel();
  const fade=effect.mask.animate([{opacity},{opacity:0}],{duration:settle,easing:'ease-out',fill:'forwards'});
  effect.fade=fade;
  fade.finished.then(()=>{if(activeCard!==effect&&effect.fade===fade)disposeCard(effect);},()=>{});
 }
 function paintCard(){
  frame=0;
  if(!activeCard||!activeCard.card.isConnected){leaveCard();return;}
  const {card,light,bounds,width,height}=activeCard;
  const clamp=(value,min,max)=>Math.max(min,Math.min(max,value));
  const x=clamp((point.x-bounds.left)/bounds.width,0,1);
  const y=clamp((point.y-bounds.top)/bounds.height,0,1);
  const tiltX=1-2*y,tiltY=2*x-1;
  const angle=4*Math.min(1,Math.hypot(tiltX,tiltY));
  if(angle)card.style.setProperty('--ui-card-transform',`perspective(1000px) rotate3d(${tiltX},${tiltY},0,${angle.toFixed(2)}deg)`);
  else card.style.removeProperty('--ui-card-transform');
  light.style.transform=`translate3d(${(x*width).toFixed(2)}px,${(y*height).toFixed(2)}px,0)`;
 }
 document.addEventListener('pointermove',event=>{
  if(event.pointerType!=='mouse'||reduced.matches||!mouseHover.matches||document.body.classList.contains('cinema-page'))return;
  const target=event.target.closest(cardSelector);
  const card=target?.matches('.actor-deck-link')?target.querySelector('.actor-deck-art'):target;
  if(event.buttons||!card||card.matches(':disabled')||card.closest('.is-dragging')){leaveCard();return;}
  if(activeCard?.card!==card){
   leaveCard();
   const bounds=card.getBoundingClientRect(),width=card.clientWidth,height=card.clientHeight;
   if(!bounds.width||!bounds.height)return;
   let effect=cardEffects.get(card);
   if(!effect){
    const mask=document.createElement('span'),light=document.createElement('span');
    mask.className='ui-card-light-mask';mask.setAttribute('aria-hidden','true');
    mask.append(light);card.append(mask);card.classList.add('ui-card-motion');
    effect={card,mask,light};cardEffects.set(card,effect);
   }
   const opacity=effect.fade?getComputedStyle(effect.mask).opacity:0;
   effect.fade?.cancel();
   Object.assign(effect,{bounds,width,height,target});
   effect.fade=effect.mask.animate([{opacity},{opacity:1}],{duration:240,easing:'ease-out'});
   activeCard=effect;
  }
  point={x:event.clientX,y:event.clientY};
  if(!frame)frame=requestAnimationFrame(paintCard);
 },{passive:true});
 document.addEventListener('pointerout',event=>{
  if(event.pointerType==='mouse'&&activeCard&&(!event.relatedTarget||!activeCard.target.contains(event.relatedTarget)))leaveCard();
 },{passive:true});
 window.addEventListener('scroll',leaveCard,{capture:true,passive:true});
 function clearFeedback(){
  clearPress();leaveHover(false);
  for(const control of markers.keys())clearMarker(control);
  for(const effect of cardEffects.values())disposeCard(effect);
  for(const control of rebounds.keys())cancelRebound(control);
  for(const shake of shakes.values())shake.cancel();
  shakes.clear();
  activeCard=null;point=null;cancelAnimationFrame(frame);frame=0;
 }
 window.addEventListener('blur',clearFeedback);
 window.addEventListener('pagehide',clearFeedback);
 window.addEventListener('resize',leaveCard);
 window.addEventListener('scroll',()=>{for(const control of markers.keys())clearMarker(control);},{capture:true,passive:true});
 reduced.addEventListener('change',clearFeedback);
 mouseHover.addEventListener('change',clearFeedback);
 forced.addEventListener('change',clearFeedback);
})();
