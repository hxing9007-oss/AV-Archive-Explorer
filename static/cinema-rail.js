(() => {
 'use strict';
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');
 const clamp=(n,min,max)=>Math.min(max,Math.max(min,n));
 function create(view,draw,activate,onFocus,{verticalWheel=()=>false}={}){
  const track=document.createElement('div');track.className='cinema-rail-track';
  view.append(track);
  let rows=[],shown=new Map(),step=0,width=0,focused=0,frame=0,motion=0,timer=0,drag=null,skipClick=0,selection=null;
  const limit=()=>Math.max(0,(rows.length-1)*step);
  const current=()=>clamp(Math.round(view.scrollLeft/(step||1)),0,Math.max(0,rows.length-1));
  function render(){
   frame=0;
   if(!width||!rows.length)return;
   const scroll=view.scrollLeft,offset=scroll/step,stage=view.classList.contains('is-stage');
   const active=document.activeElement;
   focused=clamp(Math.round(offset),0,rows.length-1);
   const first=clamp(Math.floor((scroll-width/2)/step)-1,0,rows.length);
   const last=clamp(Math.ceil((scroll+width/2)/step)+2,0,rows.length);
   for(const [i,node] of shown)if((i<first||i>=last)&&!node.contains(active)){node.remove();shown.delete(i);}
   for(let i=first;i<last;i++){
    let node=shown.get(i);
    if(!node){
     node=draw(rows[i]);node.dataset.railIndex=i;
     const next=[...track.children].find(child=>Number(child.dataset.railIndex)>i);
     track.insertBefore(node,next||null);shown.set(i,node);
    }
    const distance=i-offset,depth=Math.min(3,Math.abs(distance));
    const left=width/2+i*step+'px';
    if(node.style.left!==left)node.style.left=left;
    node.style.setProperty('--scale',String(stage?1.23-depth*.19:1-depth*.12));
    node.style.setProperty('--tilt',clamp(-distance*(stage?19:16),-34,34)+'deg');
    node.style.setProperty('--shade',String(1-depth*.17));
    if(stage)node.style.setProperty('--depth-blur',Math.max(0,depth-.65)*.9+'px');
    node.style.zIndex=String(40-Math.round(depth*8));
    if(i===focused){if(!node.hasAttribute('aria-current'))node.setAttribute('aria-current','true');}
    else if(node.hasAttribute('aria-current'))node.removeAttribute('aria-current');
   }
   if(lastFocus!==shown.get(focused)||lastRow!==rows[focused]){
    lastFocus=shown.get(focused);
    lastRow=rows[focused];
    onFocus?.(lastFocus,lastRow);
   }
  }
  let lastFocus=null,lastRow=null;
  function schedule(){if(!frame)frame=requestAnimationFrame(render);}
  function stop(){cancelAnimationFrame(motion);motion=0;clearTimeout(timer);}
  function go(index,instant=false){
   stop();
   const target=clamp(index*step,0,limit()),from=view.scrollLeft;
   if(instant||reduced.matches||Math.abs(target-from)<1){view.scrollLeft=target;schedule();return;}
   const start=performance.now();
   function tick(now){
    const t=Math.min(1,(now-start)/290);
    view.scrollLeft=from+(target-from)*(1-(1-t)**3);schedule();
    motion=t<1?requestAnimationFrame(tick):0;
   }
   motion=requestAnimationFrame(tick);
  }
  function settle(){clearTimeout(timer);timer=setTimeout(()=>go(current()),110);}
  function measure(index=current()){
   width=view.clientWidth;
   if(!width)return;
   step=clamp(width*(view.classList.contains('cinema-film-rail')?.19:view.classList.contains('is-stage')?.245:.215),114,view.classList.contains('is-stage')?294:250);
   track.style.width=width+limit()+'px';go(index,true);
  }
  const resize=new ResizeObserver(()=>{if(view.clientWidth&&view.clientWidth!==width)measure();});
  resize.observe(view);
  view.addEventListener('scroll',()=>{schedule();if(!motion&&!drag&&Math.abs(view.scrollLeft-current()*step)>1)settle();},{passive:true});
  view.addEventListener('wheel',event=>{
   if(!rows.length||event.ctrlKey)return;
   const delta=event.deltaX||event.deltaY;
   if(!event.deltaX&&!event.shiftKey&&!view.classList.contains('cinema-film-rail')&&
    !(view.classList.contains('is-stage')&&verticalWheel()))return;
   event.preventDefault();stop();view.scrollLeft=clamp(view.scrollLeft+delta*(event.deltaMode===1?16:1),0,limit());settle();
  },{passive:false});
  view.addEventListener('pointerdown',event=>{
   if(event.pointerType!=='mouse'||event.button)return;
   const button=event.target.closest('[data-rail-index]');
   selection=button?{index:Number(button.dataset.railIndex),current:current()}:null;
   if(button){event.preventDefault();view.focus({preventScroll:true});}
   stop();skipClick=0;drag={id:event.pointerId,x:event.clientX,left:view.scrollLeft,time:performance.now(),last:event.clientX,speed:0,moved:false};
  });
  view.addEventListener('pointermove',event=>{
   if(!drag||!event.buttons||drag.id!==event.pointerId)return;
   if(!drag.moved&&Math.abs(drag.x-event.clientX)<6)return;
   if(!drag.moved){drag.moved=true;view.setPointerCapture(event.pointerId);view.classList.add('is-dragging');}
   const now=performance.now();
   drag.speed=.35*drag.speed+.65*(drag.last-event.clientX)/Math.max(8,now-drag.time);drag.last=event.clientX;drag.time=now;
   view.scrollLeft=clamp(drag.left+drag.x-event.clientX,0,limit());
  });
  function release(event){
   const prior=drag;drag=null;view.classList.remove('is-dragging');
   if(!prior?.moved)return;
   skipClick=performance.now()+240;
   const speed=event.type==='pointercancel'||reduced.matches||performance.now()-prior.time>90?0:clamp(prior.speed,-1.8,1.8);
   go(Math.round((view.scrollLeft+speed*130)/step));
  }
  for(const event of ['pointerup','pointercancel','lostpointercapture'])view.addEventListener(event,release);
  view.addEventListener('pointerleave',()=>{if(drag&&!drag.moved)drag=null;});
  view.addEventListener('dragstart',event=>event.preventDefault());
  view.addEventListener('click',event=>{
   if(performance.now()<skipClick){event.preventDefault();event.stopPropagation();return;}
   const button=event.target.closest('[data-rail-index]');if(!button)return;
   const index=Number(button.dataset.railIndex);
   const at=event.detail&&selection?.index===index?selection.current:current();
   selection=null;activate(rows[index],index,at);
  });
  view.addEventListener('keydown',event=>{
   if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
   event.preventDefault();go(event.key==='Home'?0:event.key==='End'?rows.length-1:current()+(event.key==='ArrowLeft'?-1:1));
  });
  return {
   load(items,index=current()){
    rows=items;for(const node of shown.values())node.remove();shown.clear();
    if(!rows.length){lastFocus=lastRow=null;onFocus?.(null);}
    measure(clamp(index,0,Math.max(0,rows.length-1)));
   },
   update(items,index,key){
    const positions=new Map([...shown].map(([i,node])=>[key(rows[i]),node.getBoundingClientRect()]));
    const indexes=new Map(items.map((row,i)=>[key(row),i]));
    const retained=new Map();
    for(const [i,node] of shown){
     const next=indexes.get(key(rows[i]));
     if(next===undefined){
      if(node.contains(document.activeElement))view.focus({preventScroll:true});
      node.remove();continue;
     }
     node.dataset.railIndex=next;retained.set(next,node);
    }
    rows=items;shown=new Map([...retained].sort(([a],[b])=>a-b));
    [...shown.values()].forEach((node,i)=>{
     if(track.children[i]!==node)track.insertBefore(node,track.children[i]||null);
    });
    measure(index);
    cancelAnimationFrame(frame);render();
    if(!rows.length){lastFocus=lastRow=null;onFocus?.(null);}
    if(reduced.matches)return;
    const shifts=[];
    for(const [i,node] of shown){
     const before=positions.get(key(rows[i]));
     if(!before)continue;
     const offset=before.left-node.getBoundingClientRect().left;
     if(Math.abs(offset)>1)shifts.push([node,offset]);
    }
    for(const [node,offset] of shifts)node.animate([{translate:offset+'px 0'},{translate:'0 0'}],
     {duration:385,easing:'cubic-bezier(.22,.72,.28,1)'});
   },
   go,current,render:schedule,
   reveal(index){
    if(index<0||index>=rows.length||!view.clientWidth)return null;
    measure(index);
    cancelAnimationFrame(frame);
    render();
    return shown.get(index)||null;
   }
  };
 }
 function retainedIndex(items,previousId,previousIndex){
  const same=items.findIndex(row=>row.id===previousId);
  return same>=0?same:clamp(previousIndex,0,Math.max(0,items.length-1));
 }
 window.CinemaRail={create,retainedIndex};
})();
