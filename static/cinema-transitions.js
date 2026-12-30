(() => {
 'use strict';
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');
 const easing='cubic-bezier(.22,.72,.28,1)';
 const visible=box=>box?.width>0&&box.height>0&&box.left>=-1&&box.top>=-1&&box.right<=innerWidth+1&&box.bottom<=innerHeight+1;
 const viewport=()=>({left:0,top:0,width:innerWidth,height:innerHeight});
 const finished=animation=>animation.finished.catch(()=>{});
 const inside=(box,clip)=>!clip||box.left>=clip.left-1&&box.top>=clip.top-1&&box.right<=clip.right+1&&box.bottom<=clip.bottom+1;
 function contain(box,width,height){
  const scale=Math.min(box.width/width,box.height/height);
  const w=width*scale,h=height*scale;
  const left=box.left+(box.width-w)/2,top=box.top+(box.height-h)/2;
  return {left,top,width:w,height:h,right:left+w,bottom:top+h};
 }
 function coverBounds(image){
  if(!image?.naturalWidth||!image.naturalHeight)return null;
  const bounds=contain(image.getBoundingClientRect(),image.naturalWidth,image.naturalHeight);
  if(!visible(bounds))return null;
  const clips=['.timeline-viewport','.gallery-body'];
  return clips.every(selector=>inside(bounds,image.closest(selector)?.getBoundingClientRect()))?bounds:null;
 }

 function flight(host,content,from,to,{duration=620,curve=false,exit=false,artwork=false}={}){
  const clone=document.createElement('div');
  clone.className=artwork?'cinema-flight cinema-flight-artwork':'cinema-flight';
  clone.setAttribute('aria-hidden','true');clone.append(content);
  Object.assign(clone.style,{left:from.left+'px',top:from.top+'px',width:from.width+'px',height:from.height+'px'});
  host.append(clone);
  const dx=to.left-from.left,dy=to.top-from.top,sx=to.width/from.width,sy=to.height/from.height;
  const transform=(x,y,w,h,z=0)=>`perspective(1050px) translate3d(${x}px,${y}px,${z}px) scale(${w},${h})`;
  const frames=[
   {transform:transform(0,0,1,1),opacity:exit?.65:1},
   {transform:transform(dx*.6+(curve?34:0),dy*.72+(curve?-15:0),1+(sx-1)*.7,1+(sy-1)*.7,exit?-14:16),opacity:.98,offset:.69},
   {transform:transform(dx,dy,sx,sy),opacity:exit?1:0}
  ];
  const run=clone.animate(frames,{duration,easing,fill:'both'});
  const stop=()=>{run.cancel();clone.remove();};
  return {stop,done:finished(run).finally(stop)};
 }
 function covers(card){
  const rail=card?.closest('.timeline-viewport');
  if(!rail)return [];
  const bounds=rail.getBoundingClientRect();
  return [...rail.querySelectorAll('.timeline-depth')].filter(node=>{
   const rect=node.getBoundingClientRect();
   return !node.contains(card)&&rect.right>bounds.left&&rect.left<bounds.right;
  }).slice(0,8);
 }
 function atmosphere(nodes,returning){
  return nodes.map(node=>{
   const normal=getComputedStyle(node).transform;
   const resting={transform:normal,opacity:getComputedStyle(node).opacity,filter:'none'};
   const distant={transform:normal+' perspective(800px) translateZ(-90px) scale(.92)',opacity:.3,filter:'blur(1.2px)'};
   return node.animate(returning?[distant,resting]:[resting,distant],
     {duration:returning?490:360,easing,fill:'none'});
  });
 }
 function prepareWork(card){
  const image=card?.querySelector('img:not([hidden])');
  const bounds=coverBounds(image);
  if(reduced.matches||!bounds)return null;
  return {image:image.cloneNode(false),width:image.naturalWidth,height:image.naturalHeight,bounds,nodes:covers(card)};
 }
 function enterWork(dialog,stage,cover,departure,onArrive){
  if(reduced.matches)return ()=>{};
  if(!departure){
   const fade=stage.animate([{opacity:0},{opacity:1}],{duration:240,easing});
   return ()=>fade.cancel();
  }
  const neighbors=atmosphere(departure.nodes,false);
  dialog.classList.add('cinema-entering');
  const stopTint=()=>{tint.cancel();dialog.classList.remove('cinema-entering');};
  const tint=stage.animate([{opacity:0},{opacity:1}],{duration:510,easing,fill:'both'});
  const image=departure.image;image.loading='eager';
  const area=stage.getBoundingClientRect();
  const destination=contain(area.width&&area.height?area:viewport(),departure.width,departure.height);
  const move=flight(dialog,image,departure.bounds,destination,{duration:510,artwork:true});
  let stopped=false;
  move.done.then(()=>{stopTint();if(!stopped)onArrive?.();});
  return ()=>{stopped=true;move.stop();stopTint();neighbors.forEach(run=>run.cancel());};
 }
 async function returnWork(dialog,stage,url,target){
  if(reduced.matches)return;
  const targetImage=target?.querySelector('img:not([hidden])');
  const bounds=coverBounds(targetImage);
  const canFly=bounds&&url;
  const area=stage.getBoundingClientRect();
  const fade=stage.animate([{opacity:1},{opacity:0}],{duration:canFly?490:170,easing,fill:'forwards'});
  const neighbors=canFly?atmosphere(covers(target),true):[];
  const image=targetImage?.cloneNode(false);
  if(image)image.loading='eager';
  const move=canFly?flight(dialog,image,contain(area.width&&area.height?area:viewport(),
   targetImage.naturalWidth,targetImage.naturalHeight),bounds,{duration:490,exit:true,artwork:true}):null;
  try{await Promise.all([finished(fade),move?.done]);}
  finally{fade.cancel();neighbors.forEach(run=>run.cancel());}
 }
 window.CinemaTransitions={flight,visible,hasVisibleCover:card=>!!coverBounds(card?.querySelector('img:not([hidden])')),prepareWork,enterWork,returnWork};
})();
