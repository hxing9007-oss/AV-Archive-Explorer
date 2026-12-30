(() => {
 'use strict';
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');
 const modeKey='yingzang:timeline-mode';
 const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 let active=null,preferenceWrite=Promise.resolve();

 function workNode(work,actorId,cinema){
  const node=document.createElement('div');
  const date=work.release_date,url='/works/'+encodeURIComponent(work.code)+'?from_actor='+actorId;
  node.className='timeline-slot';
  node.innerHTML=(date?`<span class="timeline-point" tabindex="0" role="img" aria-label="发行日期 ${esc(date)}"><time class="timeline-point-date" datetime="${esc(date)}">${esc(date)}</time></span>
   <span class="timeline-slot-label"><strong>${esc(work.code)}</strong><small aria-hidden="true">${esc(date.slice(5))}</small></span>`:'')+
   `<div class="timeline-depth"><article class="timeline-card" data-work="${esc(work.code)}">
    ${window.StudioBridge.workCover({detail_url:url,image_url:'/api/works/'+encodeURIComponent(work.code)+'/image?local_only=true'})}
    <h3 class="timeline-card-title" hidden>${esc(window.LibraryView?.titles(work).display||work.title)}</h3>
   ${cinema?'<span class="cinema-work-badge" hidden></span>':''}
   </article></div>`;
  node.querySelector('a').setAttribute('aria-label',window.LibraryView?.titles(work).display||work.title);
  node.querySelector('img').decoding='async';
  if(cinema){
   const image=node.querySelector('img');
   const fallback=()=>{image.hidden=true;image.closest('a').dataset.coverMissing='true';};
   image.addEventListener('error',fallback,{once:true});
   if(image.complete&&!image.naturalWidth)fallback();
   playBadge(node.querySelector('article'),work.video);
  }
  return node;
 }
 function playBadge(card,video){
  const badge=card?.querySelector('.cinema-work-badge');if(!badge)return;
  badge.textContent=!video?'暂无视频':video.completed?'已看完':'';
  badge.hidden=!badge.textContent;
 }

 function rail(viewport,actorId,{overview=false,onFocus,cinema=false}={}){
  const track=viewport.firstElementChild,rendered=new Map(),seen=new Set();
  const fitButton=overview?viewport.parentElement.querySelector('[data-timeline-fit]'):null;
  const plot=document.createElement('canvas');plot.className='timeline-plot';plot.setAttribute('aria-hidden','true');plot.hidden=!overview;track.prepend(plot);
  let rows=[],step=0,zoom=1,frame=0,drag=null,suppressClickUntil=0;
  let showingAll=false,overviewFocus=0,viewportWidth=0,trackHeight=0,lastOffset=0;
  let trackWidth=0,motion=0,idle=0,elastic=0,expectedScroll=null;
  let mode='depth',spacing=[],layout=0,lastFocused=null,targetIndex=null,suspended=false;
  const wholeView=()=>overview&&showingAll;
  const adaptive=()=>overview&&!wholeView();
  const center=index=>adaptive()?viewportWidth/2+step*(index+spacing[index]*(mode==='compact' ? .55 : 1)):(index+.5)*step;
  const maxScroll=()=>Math.max(0,trackWidth-viewportWidth);
  const bound=value=>Math.max(0,Math.min(maxScroll(),value));
  const clamp=(value,min,max)=>Math.max(min,Math.min(max,value));
  function density(){
   const months=new Map(),years=new Map();
   for(const {release_date:date} of rows){
    const month=date.slice(0,7),year=date.slice(0,4);
    months.set(month,(months.get(month)||0)+1);years.set(year,(years.get(year)||0)+1);
   }
   const gaps=new Float64Array(rows.length);
   for(let index=1;index<rows.length;index++){
    const date=rows[index].release_date,month=date.slice(0,7),year=date.slice(0,4),before=rows[index-1].release_date;
    const crowd=Math.min(.26,Math.max(0,months.get(month)-3)*.025+Math.max(0,years.get(year)-16)*.004);
    gaps[index]=gaps[index-1]+crowd+(year!==before.slice(0,4) ? .18 : month!==before.slice(0,7) ? .07 : 0);
   }
   return gaps;
  }
  function sizeTrack(width=viewport.clientWidth){
   viewportWidth=width;
   const compact=mode==='compact',fit=wholeView();
   const spread=compact?clamp(width*.105,100,158):clamp(width*(rows.length<=4 ? .30 : .26),145,330);
   step=overview?(fit?width/Math.max(1,rows.length):Math.min(spread*zoom,width*.8,12_000_000/Math.max(1,rows.length))):178;
   trackWidth=adaptive()&&rows.length?center(rows.length-1)+width/2:step*rows.length;
   const tile=overview?Math.min(step*(compact ? .83 : rows.length<=4 ? 1.47 : 1.60),width*.76,compact?178:550):Math.min(step*.9,width*.74);
   viewport.classList.toggle('is-overview',fit);
   viewport.classList.toggle('is-compact',overview&&compact);
   layout++;
   if(fitButton){
    const label=wholeView()?'返回作品':'查看全局';
    if(fitButton.textContent!==label)fitButton.textContent=label;
   }
   for(const [property,value] of Object.entries({'--timeline-step':step,'--track-width':trackWidth,'--tile-width':tile,'--tile-height':tile*.64})){
    track.style.setProperty(property,value+'px');
   }
   trackHeight=track.clientHeight;
  }
  function curve(x,axis,offset,whole){
   if(!whole&&mode==='compact')return axis;
   const depth=reduced.matches||whole?0:1.5*Math.sin(offset/470);
   return axis+(whole?9:3.5)*Math.sin(x/(whole?90:150))+depth;
  }
  function paintPlot(width,height,offset,whole){
   const pixel=Math.min(devicePixelRatio||1,2),context=plot.getContext('2d');
   if(!context)return;
   const band=whole?height:76;
   if(plot.width!==Math.round(width*pixel))plot.width=Math.round(width*pixel);
   if(plot.height!==Math.round(band*pixel))plot.height=Math.round(band*pixel);
   if(plot.style.width!==width+'px')plot.style.width=width+'px';
   if(plot.style.height!==band+'px')plot.style.height=band+'px';
   const top=(height-band)+'px';
   if(plot.style.getPropertyValue('--plot-y')!==top)plot.style.setProperty('--plot-y',top);
   context.setTransform(pixel,0,0,pixel,0,0);context.clearRect(0,0,width,band);
   const axis=whole?height/2:24,left=Math.max(0,center(0)-offset),right=Math.min(width,center(rows.length-1)-offset);
   const at=x=>curve(x+offset,axis,offset,whole);
   if(right>left){
    context.beginPath();context.moveTo(left,at(left));
    for(let x=left+8;x<right;x+=8)context.lineTo(x,at(x));
    context.lineTo(right,at(right));context.lineCap='round';
    for(const [lineWidth,strokeStyle] of [[7,'#72dcc414'],[1.5,'#87dec99c']]){
     context.lineWidth=lineWidth;context.strokeStyle=strokeStyle;context.stroke();
    }
   }
   if(!whole)return;
   const start=Math.max(0,Math.floor(offset/step)),end=Math.min(rows.length,Math.ceil((offset+width)/step));
   const radius=Math.max(.75,Math.min(3,step*.36));
   for(const [halo,color] of [[2.2,'#72dcc438'],[0,'#a8f0dd']]){
    context.fillStyle=color;context.beginPath();
    for(let i=start;i<end;i++){
     const x=(i+.5)*step-offset,y=at(x),size=radius+halo;
     context.moveTo(x+size,y);context.arc(x,y,size,0,Math.PI*2);
    }
    context.fill();
   }
   context.fillStyle='#a8c3b9';context.font='12px system-ui';let labelEnd=-40;
   for(let i=start;i<end;i++){
    const year=rows[i].release_date.slice(0,4),x=(i+.5)*step-offset;
    if((i===start||year!==rows[i-1]?.release_date.slice(0,4))&&x>labelEnd+34){context.fillText(year,Math.max(2,x-13),at(x)-16);labelEnd=x;}
   }
   const selected=center(overviewFocus)-offset;
   context.beginPath();context.arc(selected,at(selected),Math.max(4,radius+2),0,Math.PI*2);
   context.strokeStyle='#e2fff5';context.lineWidth=1.5;context.stroke();
  }
  function paint(){
   frame=0;
   const width=viewport.clientWidth;
   if(suspended||!viewport.isConnected||!width)return;
   if(width!==viewportWidth){
    const selected=viewportWidth?closest(lastOffset):overviewFocus;
    sizeTrack(width);
    if(overview&&!wholeView())write(centered(selected),false);
   }
   if(!step||!rows.length)return;
   const whole=wholeView();
   const offset=lastOffset=viewport.scrollLeft;
   if(overview)paintPlot(width,trackHeight,offset,whole);
   const focused=whole?overviewFocus:closest(offset);
   if(lastFocused!==focused){
    lastFocused=focused;onFocus?.(rows[focused]);
   }
   if(whole){for(const node of rendered.values())node.remove();rendered.clear();return;}
   const first=Math.max(0,lowerBound(offset)-3);
   const last=Math.min(rows.length,lowerBound(offset+width)+3);
   for(const [index,node] of rendered)if((index<first||index>=last)&&!node.contains(document.activeElement)){node.remove();rendered.delete(index);}
   for(let index=first;index<last;index++){
    let node=rendered.get(index);
    if(!node){
     node=workNode(rows[index],actorId,cinema);
     const next=Array.from(track.children).find(child=>Number(child.dataset.index)>index);
     node.dataset.index=index;track.insertBefore(node,next||null);rendered.set(index,node);
    }
    const position=center(index),x=position-offset;
    if(node.layout!==layout){
     node.layout=layout;node.style.setProperty('--slot-start',(position-step/2)+'px');
    }
    if(overview){
     const isFocused=index===focused;
     if(node.classList.contains('is-centered')!==isFocused){
      node.classList.toggle('is-centered',isFocused);
      const link=node.querySelector('a'),image=link.querySelector('img');
      if(isFocused){
       link.setAttribute('aria-current','true');image.fetchPriority='high';image.loading='eager';
      }else{
       link.removeAttribute('aria-current');image.fetchPriority='auto';
      }
     }
     const distance=(x-width/2)/step,depth=Math.min(3,Math.abs(distance));
     const shift=curve(position,0,offset,false);
     if(mode==='depth'){
      node.style.setProperty('--depth-scale',(1-depth*.125).toFixed(3));
      node.style.setProperty('--depth-opacity',(1-depth*.18).toFixed(3));
      node.style.setProperty('--depth-turn',clamp(distance*-17,-39,39).toFixed(2)+'deg');
      node.style.setProperty('--depth-y',(depth*5).toFixed(2)+'px');
     }
     node.style.setProperty('--curve-shift',shift.toFixed(2)+'px');
     node.style.setProperty('--depth-order',String(100-Math.round(depth*20)));
    }
    if(x+step/2>0&&x-step/2<width&&!seen.has(index)){
     seen.add(index);
     if(mode==='depth'&&!reduced.matches)node.querySelector('article').animate([{opacity:.55,translate:'0 6px'},{opacity:1,translate:'0 0'}],{duration:250,easing:'ease-out'});
    }
   }
  }
  function schedule(){if(!frame)frame=requestAnimationFrame(paint);}
  function lowerBound(x){
   if(!adaptive())return clamp(Math.ceil(x/step-.5)||0,0,rows.length);
   let lo=0,hi=rows.length;
   while(lo<hi){const mid=(lo+hi)>>>1;if(center(mid)<x)lo=mid+1;else hi=mid;}
   return lo;
  }
  function nearest(x){
   if(!rows.length||!step)return 0;
   const right=clamp(lowerBound(x),0,rows.length-1),left=Math.max(0,right-1);
   return x-center(left)<=center(right)-x?left:right;
  }
  function closest(offset){return nearest(offset+viewportWidth/2);}
  function centered(index){return bound(center(index)-viewportWidth/2);}
  function stop(){cancelAnimationFrame(motion);motion=0;clearTimeout(idle);idle=0;targetIndex=null;}
  function interrupt(){
   stop();
   const pointer=drag?.id;drag=null;viewport.classList.remove('is-dragging');
   if(pointer!==undefined&&viewport.hasPointerCapture(pointer))viewport.releasePointerCapture(pointer);
  }
  function rubber(value){
   elastic=reduced.matches?0:value;
   track.style.setProperty('--elastic-x',elastic+'px');
  }
  function write(value,repaint=true){
   viewport.scrollLeft=bound(value);expectedScroll=lastOffset=viewport.scrollLeft;
   if(repaint)schedule();
  }
  function glide(to,duration=335,done=null,edge=0){
   stop();
   const from=viewport.scrollLeft,begin=performance.now(),pull=elastic;
   if(reduced.matches||Math.abs(to-from)<1&&!pull&&!edge){write(to);rubber(0);done?.();return;}
   function tick(now){
    const t=Math.min(1,(now-begin)/duration),ease=1-(1-t)**3;
    write(from+(to-from)*ease);
    rubber(pull*(1-t)**3+edge*Math.sin(Math.PI*t)*(1-t));
    if(t<1)motion=requestAnimationFrame(tick);
    else{motion=0;rubber(0);done?.();}
   }
   motion=requestAnimationFrame(tick);
  }
  function snap(){
   if(!overview||wholeView()||!rows.length)return;
   glide(centered(closest(viewport.scrollLeft)),270);
  }
  function settle(){clearTimeout(idle);idle=setTimeout(snap,130);}
  function focus(index){
   if(!rows.length)return;
   const selected=clamp(index,0,rows.length-1);
   if(wholeView()){
    showingAll=false;sizeTrack();write(centered(overviewFocus));
   }
   glide(centered(selected),335,()=>{targetIndex=null;});
   if(motion)targetIndex=selected;
  }
  function move(direction){
   if(overview)focus((targetIndex??(wholeView()?overviewFocus:closest(viewport.scrollLeft)))+direction);
   else glide(bound(viewport.scrollLeft+direction*step));
  }
  plot.addEventListener('pointermove',event=>{
   if(!wholeView())return;
   const box=plot.getBoundingClientRect(),x=event.clientX-box.left,y=event.clientY-box.top;
   const position=viewport.scrollLeft+x,index=Math.floor(position/step);
   const center=(index+.5)*step;
   const nearPoint=Math.abs(y-curve(center,box.height/2,viewport.scrollLeft,true))<=9&&Math.abs(position-center)<=Math.max(2,Math.min(5,step/2));
   plot.title=nearPoint?rows[index]?.release_date||'':'';
  });
  plot.addEventListener('pointerleave',()=>{plot.title='';});
  plot.addEventListener('click',event=>{
   if(wholeView()&&rows.length)focus(Math.floor((event.clientX-plot.getBoundingClientRect().left)/step));
  });
  viewport.addEventListener('scroll',()=>{
   if(suspended)return;
   lastOffset=viewport.scrollLeft;
   schedule();
   if(!motion&&!drag&&viewport.scrollLeft!==expectedScroll)settle();
  },{passive:true});
  reduced.addEventListener('change',schedule);
  viewport.addEventListener('wheel',event=>{
   if(!rows.length||event.ctrlKey)return;
   const units=event.deltaMode===1?18:event.deltaMode===2?viewportWidth:1;
   if(event.shiftKey||Math.abs(event.deltaX)>=Math.abs(event.deltaY)){
    if(drag||wholeView())return;
    event.preventDefault();
    const delta=(event.deltaX||event.deltaY)*units,offset=viewport.scrollLeft,end=maxScroll();
    stop();
    if(end&&((delta<0&&offset<1)||(delta>0&&offset>=end-1))){
     rubber(Math.max(-24,Math.min(24,elastic-delta*.12)));
     idle=setTimeout(()=>glide(offset,240,snap),95);
    }else{rubber(0);write(offset+delta);settle();}
    return;
   }
   if(!overview)return;
   const rect=viewport.getBoundingClientRect(),anchor=event.clientX-rect.left;
   const delta=event.deltaY*units;
   event.preventDefault();magnify(Math.exp(-Math.max(-220,Math.min(220,delta))*.0035),anchor);
  },{passive:false});
  function magnify(factor,anchor=viewportWidth/2){
   if(!step||!rows.length)return;
   interrupt();rubber(0);
   const offset=viewport.scrollLeft+anchor,index=nearest(offset);
   if(wholeView()){
    if(factor<=1)return;
    focus(index);return;
   }
   const next=clamp(zoom*factor,.68,3.25);
   if(next===zoom)return;
   const bias=(offset-center(index))/step;
   zoom=next;sizeTrack();
   write(center(index)+bias*step-anchor);settle();
  }
  viewport.addEventListener('pointerdown',event=>{
   if(wholeView()||event.pointerType!=='mouse'||event.button!==0||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
   if(cinema&&event.target.closest('.timeline-card a'))event.preventDefault();
   stop();rubber(0);
   suppressClickUntil=0;drag={id:event.pointerId,x:event.clientX,left:viewport.scrollLeft,active:false,lastX:event.clientX,lastTime:performance.now(),velocity:0};
  });
  viewport.addEventListener('pointermove',event=>{
   if(!drag||drag.id!==event.pointerId)return;
   if(!event.buttons){endDrag(event);return;}
   const dx=event.clientX-drag.x;
   if(!drag.active&&Math.abs(dx)<6)return;
   if(!drag.active){drag.active=true;viewport.setPointerCapture(event.pointerId);viewport.classList.add('is-dragging');}
   const now=performance.now(),elapsed=Math.max(8,now-drag.lastTime);
   drag.velocity=drag.velocity*.35+(drag.lastX-event.clientX)/elapsed*.65;
   drag.lastX=event.clientX;drag.lastTime=now;
   const target=drag.left-dx;
   write(target);
   const excess=bound(target)-target;
   rubber(Math.sign(excess)*Math.min(34,Math.abs(excess)*.24));
  });
  function endDrag(event){
   const released=drag;drag=null;viewport.classList.remove('is-dragging');
   if(!released?.active)return;
   const now=performance.now();suppressClickUntil=now+250;
   const velocity=event.type==='pointercancel'||reduced.matches||now-released.lastTime>90?0:Math.max(-2.4,Math.min(2.4,released.velocity));
   const projected=viewport.scrollLeft+(elastic?0:velocity*155);
   const target=bound(projected),overshoot=target-projected;
   const destination=overview?centered(closest(target)):target;
   glide(destination,Math.abs(velocity)>.25||elastic?360:235,null,Math.sign(overshoot)*Math.min(29,Math.abs(overshoot)*.21));
  }
  for(const type of ['pointerup','pointercancel','lostpointercapture'])viewport.addEventListener(type,endDrag);
  viewport.addEventListener('pointerleave',()=>{if(drag&&!drag.active)drag=null;});
  function suppressClick(event){if(viewport.contains(event.target)&&performance.now()<suppressClickUntil){event.preventDefault();event.stopImmediatePropagation();}}
  window.addEventListener('click',suppressClick,true);
  viewport.addEventListener('dragstart',event=>event.preventDefault());
  viewport.addEventListener('keydown',event=>{
   if(viewport!==event.target||!['ArrowLeft','ArrowRight','Home','End','+','-','='].includes(event.key))return;
   event.preventDefault();
   if(overview&&['+','-','='].includes(event.key)){magnify(event.key==='-'?.65:1.55);return;}
   if(event.key==='Home'||event.key==='End'){
    if(overview)focus(event.key==='Home'?0:rows.length-1);
    else glide(event.key==='Home'?0:maxScroll());
   }else move(event.key==='ArrowRight'?1:-1);
  });
  const resize=new ResizeObserver(()=>{trackHeight=track.clientHeight;schedule();});resize.observe(viewport);
  return {
   load(items,position){
    interrupt();rubber(0);rows=items;seen.clear();
    spacing=overview?density():[];lastFocused=null;
    for(const node of rendered.values())node.remove();
    rendered.clear();
    zoom=position?.index===undefined?1:position.zoom||1;
    showingAll=position?.whole===true;overviewFocus=clamp(position?.index||0,0,Math.max(0,rows.length-1));
    sizeTrack();
    write(overview?(wholeView()?0:centered(overviewFocus)):position?.left||0);
   },
   setMode(value){
    if(mode===value)return;
    const index=wholeView()?overviewFocus:closest(lastOffset);
    interrupt();rubber(0);mode=value;sizeTrack();
    write(wholeView()?0:centered(index));
   },
   position:()=>({left:lastOffset,zoom,whole:wholeView(),index:wholeView()?overviewFocus:closest(lastOffset)}),
   focusedCode:()=>rows[wholeView()?overviewFocus:closest(lastOffset)]?.code,
   suspend(){
    const snapshot={left:viewport.scrollLeft,width:viewportWidth,index:closest(viewport.scrollLeft)};
    suspended=true;interrupt();rubber(0);return snapshot;
   },
   resume(snapshot){
    suspended=false;sizeTrack();
    write(overview&&viewportWidth!==snapshot.width?centered(snapshot.index):snapshot.left);
   },
   stop(){interrupt();rubber(0);},
   fit(){
    interrupt();rubber(0);
    if(wholeView()){focus(overviewFocus);return;}
    overviewFocus=closest(viewport.scrollLeft);showingAll=true;sizeTrack();write(0);
   },
   jump(index){if(index>=0){interrupt();rubber(0);focus(index);}},
   focusCode(code,instant=false){
    const index=rows.findIndex(row=>row.code===code);
    if(index<0)return false;
    if(!instant){focus(index);return true;}
    interrupt();rubber(0);
    if(wholeView()){showingAll=false;sizeTrack();}
    write(centered(index));paint();return true;
   },
   adjacent:move,
   destroy(){stop();resize.disconnect();reduced.removeEventListener('change',schedule);cancelAnimationFrame(frame);window.removeEventListener('click',suppressClick,true);}
  };
 }

 function mount(actorId,toggle,library,cinema=null){
  const saved=cinema?cinema.restore||null:active?.actorId===actorId?active.capture():window.LibraryNavigation?.state('actor-timeline');
  active?.destroy();
  const restore=saved?.actorId===actorId?saved:null;
  const inline=!!cinema?.inline;
  const panel=document.createElement(inline?'section':'dialog');
  const visible=()=>inline?panel.isConnected:panel.open;
  panel.className='actor-timeline';panel.setAttribute('aria-labelledby','timeline-heading');
  panel.innerHTML=`<header class="timeline-heading"><h2 id="timeline-heading">${cinema?esc(cinema.actor.name)+' · 作品时间轴':'作品时间轴'}</h2><div class="timeline-header-actions">
   ${cinema?'':'<div class="timeline-modes" role="group" aria-label="时间轴显示模式"><button type="button" data-view-mode="depth">立体模式</button><button type="button" data-view-mode="compact">简洁模式</button></div>'}
   <button type="button" class="btn-secondary" data-timeline-close aria-label="关闭时间轴" autofocus>关闭</button></div></header>
   <p class="studio-note timeline-mode-error" role="alert" hidden>模式未能保存，重启后可能恢复先前设置。</p><div class="timeline-toolbar">
   <form aria-label="时间轴筛选"><label>年份<select class="field" name="year"><option value="">全部年份</option></select></label>
   <label>制作商<select class="field" name="studio"><option value="">全部制作商</option></select></label>
   <label>系列<select class="field" name="series"><option value="">全部系列</option></select></label>
   ${cinema?'<label>播放范围<select class="field" name="video"><option value="playable">可播放作品</option><option value="all">全部作品</option></select></label>':''}
   <button class="btn-secondary" type="reset">清除筛选</button></form>
   <div class="timeline-jump"><label>跳转年份<select class="field" name="jump"><option value="">选择年份</option></select></label>
    <div class="timeline-navigation"><button class="btn-secondary" type="button" data-timeline-fit>查看全局</button><button class="btn-secondary" type="button" data-timeline-prev aria-label="向左浏览">←</button><button class="btn-secondary" type="button" data-timeline-next aria-label="向右浏览">→</button></div></div>
  </div>${cinema?'<div class="timeline-coactors" data-coactors role="group" aria-label="当前作品共演演员" hidden></div>':''}<p class="studio-note timeline-status" role="status"></p><p class="studio-note timeline-hint">拖动或横向滚动浏览 · 滚轮缩放</p><button class="btn-secondary" type="button" data-timeline-retry hidden>重新读取</button>
  <div class="timeline-viewport timeline-dated" tabindex="0" role="region" aria-label="已知发行日期的作品"><div class="timeline-track"></div></div>
  ${cinema?'<label class="timeline-year-scrub" hidden><span>年份滑轨</span><input type="range" min="0" max="0" value="0" step="1" aria-label="定位发行年份"><output></output></label>':''}
  <nav class="timeline-year-nav" aria-label="按年份跳转" hidden></nav>
  <section class="timeline-undated" hidden><header><h3>日期未知 <small></small></h3><div class="timeline-navigation"><button class="btn-secondary" type="button" data-undated-prev aria-label="向左浏览日期未知的作品">←</button><button class="btn-secondary" type="button" data-undated-next aria-label="向右浏览日期未知的作品">→</button></div></header>
   <div class="timeline-viewport" tabindex="0" role="region" aria-label="日期未知的作品"><div class="timeline-track"></div></div></section>`;
  library.append(panel);
  const caption=document.createElement('span');caption.className='timeline-hover-caption';caption.dataset.timelineCaption='';caption.hidden=true;caption.setAttribute('aria-hidden','true');panel.append(caption);
  let captionCard=null;
  function hideCaption(){captionCard=null;caption.hidden=true;delete caption.dataset.workCode;}
  function placeCaption(){
   if(!captionCard?.isConnected||!visible()){hideCaption();return;}
   const box=captionCard.getBoundingClientRect(),rail=captionCard.closest('.timeline-viewport').getBoundingClientRect();
   if(box.right<=rail.left||box.left>=rail.right||box.bottom<=0||box.top>=innerHeight){hideCaption();return;}
   caption.hidden=false;
   const {width,height}=caption.getBoundingClientRect();
   const left=Math.min(innerWidth-width-8,Math.max(8,(box.left+box.right-width)/2));
   const top=box.top>height+14?box.top-height-10:box.bottom+10;
   caption.style.left=left+'px';caption.style.top=Math.min(top,innerHeight-height-8)+'px';
  }
  function showCaption(event){
   const card=event.target.closest('.timeline-card');
   if(!card||card===captionCard||card.closest('.is-dragging'))return;
   captionCard=card;caption.textContent=card.querySelector('h3').textContent;caption.dataset.workCode=card.dataset.work;placeCaption();
  }
  function dismissCaption(event){if(captionCard?.contains(event.target)&&!captionCard.contains(event.relatedTarget))hideCaption();}
  for(const event of ['pointerover','pointermove','focusin'])panel.addEventListener(event,showCaption);
  for(const event of ['pointerout','focusout'])panel.addEventListener(event,dismissCaption);
  panel.addEventListener('scroll',hideCaption,true);panel.addEventListener('close',hideCaption);
  const form=panel.querySelector('form'),{year,studio,series}=form.elements,jump=panel.querySelector('[name="jump"]');
  const viewport=panel.querySelector('.timeline-viewport'),unknown=panel.querySelector('.timeline-undated'),status=panel.querySelector('[role="status"]');
  const yearNav=panel.querySelector('.timeline-year-nav'),modeButtons=panel.querySelectorAll('[data-view-mode]');
  const yearScrub=panel.querySelector('.timeline-year-scrub'),yearSlider=yearScrub?.querySelector('input'),yearOutput=yearScrub?.querySelector('output');
  const coactors=panel.querySelector('[data-coactors]');
  const retry=panel.querySelector('[data-timeline-retry]'),dated=rail(viewport,actorId,{overview:true,onFocus:markYear,cinema:!!cinema}),
   undated=rail(unknown.querySelector('.timeline-viewport'),actorId,{cinema:!!cinema,onFocus:work=>{
    if(viewport.hidden||unknown.contains(document.activeElement))renderCoactors(work);
   }});
  const controller=new AbortController();
  let data=null,loading=null,years=new Map(),yearButtons=new Map(),highlightedYear=null,modeChanged=false;
  let yearValues=[],requestedYear=null,yearTimer=0;
  const skyLink=inline&&document.getElementById('cinema-panorama-toggle');
  function openSky(actor=cinema.actor,code=dated.focusedCode()||undated.focusedCode()){
   const params=new URLSearchParams({actor:actor.id});
   if(code)params.set('work',code);
   if(actor.id===actorId)for(const [key,value] of Object.entries(filters()))if(value)params.set(key,value);
   window.ModeNavigation.go('/center/epoch/sky?'+params);
  }
  if(skyLink)skyLink.onclick=()=>openSky();
  function renderCoactors(work){
   if(!coactors||coactors.dataset.work===work?.code)return;
   coactors.dataset.work=work?.code||'';
   coactors.replaceChildren();coactors.hidden=!work?.coactors?.length;
   if(coactors.hidden)return;
   const label=document.createElement('span');label.textContent=work.code+' · 共演';
   coactors.append(label);
   for(const peer of work.coactors){
    const item=document.createElement('details');item.className='timeline-coactor';
    const summary=document.createElement('summary');summary.textContent=peer.name;
    const actions=document.createElement('div');actions.className='timeline-coactor-actions';
    const open=document.createElement('button');open.type='button';open.textContent='查看作品展厅';
    open.setAttribute('aria-label','查看 '+peer.name+' 的作品展厅');
    open.onclick=()=>cinema.onCoactor?.(peer,work);
    const stars=document.createElement('button');stars.type='button';stars.textContent='在星穹定位';
    stars.setAttribute('aria-label','在星穹定位 '+peer.name);
    stars.onclick=()=>{item.open=false;openSky(peer,work.code);};
    actions.append(open,stars);item.append(summary,actions);coactors.append(item);
    item.addEventListener('toggle',()=>{
     if(item.open)for(const other of coactors.querySelectorAll('details[open]'))if(other!==item)other.open=false;
    });
   }
  }
  function labelYear(value){
   if(!yearSlider||!years.has(value))return;
   const label=`${value} 年 · ${years.get(value).count} 部`;
   yearSlider.setAttribute('aria-valuetext',label);yearOutput.textContent=label;
  }
  if(yearSlider){
   yearSlider.oninput=()=>labelYear(yearValues[Number(yearSlider.value)]);
   yearSlider.onchange=()=>{
    const value=yearValues[Number(yearSlider.value)];
    if(!years.has(value))return;
    requestedYear=value;clearTimeout(yearTimer);
    yearTimer=setTimeout(()=>{requestedYear=null;},375);
    dated.jump(years.get(value).index);
   };
  }
  function markYear(work){
   cinema?.onFocus?.(work);
   renderCoactors(work);
   const value=work?.release_date.slice(0,4),button=yearButtons.get(value);
   if(yearSlider&&button&&(!requestedYear||requestedYear===value)){
    requestedYear=null;yearSlider.value=yearValues.indexOf(value);labelYear(value);
   }
   if(!button||button===highlightedYear)return;
   highlightedYear?.removeAttribute('aria-current');
   highlightedYear=button;button.setAttribute('aria-current','date');
   const box=button.getBoundingClientRect(),nav=yearNav.getBoundingClientRect();
   if(box.left<nav.left)yearNav.scrollLeft+=box.left-nav.left-8;
   else if(box.right>nav.right)yearNav.scrollLeft+=box.right-nav.right+8;
  }
  function showYears(){
   yearButtons=new Map();highlightedYear=null;
   yearValues=[...years.keys()];requestedYear=null;clearTimeout(yearTimer);
   if(yearSlider){
    yearScrub.hidden=years.size<2;yearSlider.max=Math.max(0,years.size-1);
    yearSlider.value=0;labelYear(yearValues[0]);
   }
   const largest=Math.max(1,...[...years.values()].map(value=>value.count));
   const buttons=document.createDocumentFragment();
   for(const [value,{count,index}] of years){
    const button=document.createElement('button');button.type='button';button.dataset.year=value;
    button.innerHTML=`<strong>${esc(value)}</strong><small>${count} 部</small>`;
    if(yearSlider)button.style.setProperty('--year-strength',String(.25+.75*count/largest));
    button.setAttribute('aria-label',`${value} 年，${count} 部作品`);
    button.onclick=()=>dated.jump(index);
    buttons.append(button);yearButtons.set(value,button);
   }
   yearNav.replaceChildren(buttons);yearNav.hidden=!years.size;
  }
  function setMode(value,save=false){
   const mode=value==='compact'?'compact':'depth';
   if(save&&panel.dataset.timelineMode===mode)return;
   panel.dataset.timelineMode=mode;
   for(const button of modeButtons)button.setAttribute('aria-pressed',String(button.dataset.viewMode===mode));
   window.CinemaMotion?.clear();dated.setMode(mode);
   if(!save||cinema)return;
   modeChanged=true;
   try{localStorage.setItem(modeKey,mode);}catch{}
   const renderError=panel.querySelector('.timeline-mode-error');
   renderError.hidden=true;
   preferenceWrite=preferenceWrite.then(async()=>{
    try{
     const response=await fetch('/api/studio/timeline-view',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({mode})});
     if(!response.ok)throw Error('保存模式失败');
    }catch{
     if(panel.dataset.timelineMode===mode)renderError.hidden=false;
    }
   });
  }
  let storedMode;try{storedMode=localStorage.getItem(modeKey);}catch{}
  setMode(cinema?'depth':storedMode||restore?.mode);
  for(const button of modeButtons)button.onclick=()=>setMode(button.dataset.viewMode,true);
  function setOptions(select,values){
   while(select.options.length>1)select.remove(1);
   for(const {value,label} of values)select.add(new Option(label,value));
  }
  const filters=()=>({year:year.value,studio:studio.value,series:series.value,video:form.elements.video?.value});
  function display(offsets){
   const match=filters(),known=[],missing=[];years=new Map();
   for(const work of data.items){
    const workYear=work.release_date.slice(0,4);
    if((match.video==='playable'&&!work.video)||(match.year&&workYear!==match.year)||(match.studio&&!work.studios.includes(match.studio))||(match.series&&!work.series.includes(match.series)))continue;
    if(!workYear){missing.push(work);continue;}
    if(!years.has(workYear))years.set(workYear,{index:known.length,count:0});
    years.get(workYear).count++;
    known.push(work);
   }
   if(!known.length&&!missing.length)renderCoactors(null);
   setOptions(jump,[...years.keys()].map(value=>({value,label:value+' 年'})));
   showYears();
   jump.disabled=!years.size;viewport.hidden=!known.length;unknown.hidden=!missing.length;
   for(const button of panel.querySelectorAll('[data-timeline-prev],[data-timeline-next],[data-timeline-fit]'))button.disabled=!known.length;
   unknown.querySelector('small').textContent=missing.length+' 部';
   status.textContent=known.length||missing.length?`已知日期 ${known.length} 部 · 日期未知 ${missing.length} 部`:'没有符合条件的作品';
   const start=inline&&known.length>=3?Math.min(2,Math.floor(known.length/2)):0;
   dated.load(known,offsets?.dated||(inline?{index:start}:null));undated.load(missing,offsets?.undated);
   if(!initialFocus&&inline)initialFocus=known[start]?.code||missing[0]?.code;
  }
  async function load(){
   retry.hidden=true;status.textContent='正在读取本地作品…';viewport.hidden=true;
   try{
    if(cinema?.data)data=cinema.data;
    else{
     const response=await fetch(cinema?`/api/studio/cinema/actors/${actorId}/timeline`:`/api/studio/actors/${actorId}/timeline`,{signal:controller.signal});
     if(!response.ok)throw Error('时间轴暂时无法读取');
     data=await response.json();
    }
    if(!cinema&&!modeChanged&&data.mode)setMode(data.mode);
    if(cinema&&(!data.items.some(work=>work.video)||cinema.code))form.elements.video.value='all';
    if(cinema&&restore?.filters?.video)form.elements.video.value=restore.filters.video;
    const values=[...new Set(data.items.map(work=>work.release_date.slice(0,4)).filter(Boolean))];
    setOptions(year,values.map(value=>({value,label:value+' 年'})));
    for(const [input,options] of [[studio,data.studios],[series,data.series]])setOptions(input,options.sort((a,b)=>a.label.localeCompare(b.label,'zh-CN')));
    for(const input of [year,studio,series])if(restore?.filters?.[input.name])input.value=restore.filters[input.name];
    if(visible()){
     display(restore?.offsets);
     if(cinema?.code){dated.focusCode(cinema.code);undated.focusCode(cinema.code);}
    }
   }catch(error){if(error.name!=='AbortError'){status.textContent=error.message;retry.hidden=false;}}
   finally{loading=null;}
  }
  async function switchView(open){
   if(!open||!panel.isConnected)return;
   if(!inline&&!panel.open)panel.showModal();
   toggle.setAttribute('aria-expanded','true');
   if(data){display(offsets);return;}
   if(!loading)loading=load();await loading;
  }
  let offsets=restore?.offsets,departingIndex=null,held=null,initialFocus=restore?.initialFocus||cinema?.code;
  function rememberClickedWork(event){
   if(!visible()||event.button||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
   const slot=event.target.closest('.timeline-card a')?.closest('.timeline-slot');
   if(!slot||!viewport.contains(slot))return;
   departingIndex=Number(slot.dataset.index);
   setTimeout(()=>{departingIndex=null;},0);
  }
  window.addEventListener('click',rememberClickedWork,true);
  function positions(){
   const position=dated.position();
   if(departingIndex!==null)position.index=departingIndex;
   return {dated:position,undated:undated.position()};
  }
  function capture(){return {actorId,visible:visible(),mode:panel.dataset.timelineMode,filters:filters(),offsets:visible()?positions():offsets,initialFocus};}
  toggle.removeAttribute('aria-pressed');toggle.setAttribute('aria-haspopup','dialog');toggle.setAttribute('aria-expanded','false');
  toggle.onclick=()=>switchView(true);
  if(inline)panel.querySelector('[data-timeline-close]').hidden=true;
  else panel.querySelector('[data-timeline-close]').onclick=()=>panel.close();
  panel.querySelector('[data-timeline-fit]').onclick=()=>dated.fit();
  panel.addEventListener('close',()=>{offsets=positions();dated.stop();undated.stop();toggle.setAttribute('aria-expanded','false');cinema?.onClose?.();});
  if(cinema)panel.addEventListener('click',event=>{
   const anchor=event.target.closest('.timeline-card a');
   if(!anchor)return;
   event.preventDefault();
   const work=data?.items.find(item=>item.code===anchor.closest('[data-work]').dataset.work);
   if(work)cinema.onPlay(work,data.items,anchor.closest('.timeline-card'));
  });
  retry.onclick=()=>switchView(true);
  form.addEventListener('change',()=>{if(data)display();});
  form.addEventListener('reset',event=>{
   event.preventDefault();year.value=studio.value=series.value='';
   if(cinema)form.elements.video.value=data?.items.some(work=>work.video)?'playable':'all';
   if(data)display();
  });
  form.addEventListener('submit',event=>event.preventDefault());
  jump.onchange=()=>dated.jump(years.get(jump.value)?.index);
  for(const [key,scroller,dir] of [['timeline-prev',dated,-1],['timeline-next',dated,1],['undated-prev',undated,-1],['undated-next',undated,1]])panel.querySelector(`[data-${key}]`).onclick=()=>scroller.adjacent(dir);
  active={actorId,capture,resetFocus(){
   if(!dated.focusCode(initialFocus)&&!undated.focusCode(initialFocus))dated.jump(0);
  },hold(){
   if(!held)held={dated:dated.suspend(),undated:undated.suspend()};
  },resume(){
   if(!held)return;
   dated.resume(held.dated);undated.resume(held.undated);held=null;
  },reveal(code){
   if(!dated.focusCode(code,true)&&!undated.focusCode(code,true))return null;
   const card=[...panel.querySelectorAll('.timeline-card')].find(node=>node.dataset.work===code);
   card?.scrollIntoView({block:'nearest',inline:'nearest',behavior:'instant'});
   return card;
  },preference(code,value){
   const item=data?.items.find(work=>work.code===code);if(item)item.preference={...item.preference,...value};
  },update(code,video){
   const item=data?.items.find(work=>work.code===code);if(item)item.video=video;
   for(const card of panel.querySelectorAll('[data-work]'))if(card.dataset.work===code)playBadge(card,video);
  },destroy(){
   controller.abort();window.CinemaMotion?.clear();dated.destroy();undated.destroy();
   clearTimeout(yearTimer);
   if(skyLink)skyLink.onclick=null;   window.removeEventListener('click',rememberClickedWork,true);panel.remove();
  }};
  window.LibraryNavigation?.register('actor-timeline',capture);
  return switchView(!!cinema||!!restore?.visible);
 }
 window.ActorTimelineUI={mount,hold:()=>active?.hold(),resume:()=>active?.resume(),reveal:code=>active?.reveal(code),update:(code,video)=>active?.update(code,video),preference:(code,value)=>active?.preference(code,value),snapshot:()=>active?.capture(),resetFocus:()=>active?.resetFocus(),destroy(){active?.destroy();active=null;}};
})();
