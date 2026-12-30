(() => {
 'use strict';
 const $=id=>document.getElementById(id),section=$('sample-gallery');if(!section)return;
 const code=decodeURIComponent(location.pathname.split('/').pop()),base='/api/library/works/'+encodeURIComponent(code)+'/samples';
 const grid=$('sample-grid'),dialog=$('sample-lightbox'),large=$('sample-large'),retry=$('sample-retry');
 let items=[],current=0,poll=null,refreshTimer=null,busy=false,loadedWork=false;
 let preference={hidden:true,version:-1},preferenceBusy=false,stream=null,stopped=false;
 const toggle=$('sample-visibility-toggle'),preferenceStatus=$('sample-visibility-status');
 const hidden=()=>preference.hidden;
 const failed=new Set(),nodes=new Map();
 let viewer=crypto.randomUUID();
 let leaving=false,activeImages=0,diagnosticRevision='',lastData=null,explicitUpgrade=false;
 let revealFrame=0,revealTimer=0,nextReveal=0,closing=null;
 const motions=new Set();
 const reducedMotion=matchMedia('(prefers-reduced-motion: reduce)');
 const requests=new Set(),imageJobs=new Map(),imageQueue=[],queued=new Set(),blobs=new Map();
 async function request(url,options={}){if(leaving)throw new DOMException('页面已离开','AbortError');const controller=new AbortController();requests.add(controller);try{return await fetch(url,{cache:'no-store',...options,signal:controller.signal});}finally{requests.delete(controller);}}
 async function api(url,body){const r=await request(url,{...(body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})});const d=await r.json();if(!r.ok)throw Error(d.detail||'剧照暂不可读');return d;}
 function enqueue(img){if(leaving||hidden()||!img.dataset.src||queued.has(img)||imageJobs.has(img))return;queued.add(img);imageQueue.push(img);pump();}
 function pump(){while(!leaving&&!hidden()&&activeImages<2&&imageQueue.length){const img=imageQueue.shift();queued.delete(img);if(!img.isConnected||!img.dataset.src)continue;const url=img.dataset.src;delete img.dataset.src;const controller=new AbortController();imageJobs.set(img,controller);activeImages++;img.parentElement.classList.add('is-loading');
   fetch(url+(explicitUpgrade?(url.includes('?')?'&':'?')+'upgrade=true':''),{signal:controller.signal,cache:'default',priority:'low',headers:{'X-Sample-Viewer':viewer}}).then(async r=>{if(!r.ok)throw Error('图片暂不可用');if(!/^image\/(?!svg)/i.test(r.headers.get('Content-Type')||''))throw Error('响应不是有效图片');const blob=await r.blob();if(leaving||controller.signal.aborted)return;const previous=blobs.get(img);if(previous)URL.revokeObjectURL(previous);const local=URL.createObjectURL(blob);blobs.set(img,local);img.src=local;}).catch(e=>{if(e.name!=='AbortError'&&!leaving)img.dispatchEvent(new Event('error'));}).finally(()=>{imageJobs.delete(img);activeImages--;if(!leaving){if(img.dataset.src&&img.isConnected)enqueue(img);pump();}});
  }}
 function queueThumbnails(){
  const thumbnails=[...grid.querySelectorAll('img[data-src]')];
  for(const img of thumbnails)if(img.dataset.cached==='true')enqueue(img);
  if(lastData?.state!=='running')for(const img of thumbnails)if(img.dataset.cached!=='true')enqueue(img);
 }
 function releaseReveal(){cancelAnimationFrame(revealFrame);revealFrame=0;clearTimeout(revealTimer);revealTimer=0;grid.classList.remove('is-revealing');for(const node of grid.querySelectorAll('.sample-revealed'))node.classList.remove('sample-revealed');}
 function stopReveal(){releaseReveal();for(const motion of motions)motion.cancel();motions.clear();}
 function beginReveal(){
  if(reducedMotion.matches||!grid.animate)return;
  stopReveal();grid.classList.add('is-revealing');nextReveal=performance.now();
  revealTimer=setTimeout(releaseReveal,1800);
 }
 function closeReveal(){
  const body=$('sample-body');
  if(body.hidden||reducedMotion.matches||!grid.animate)return false;
  const title=$('sample-title').getBoundingClientRect();
  if(title.bottom<=0||title.top>=innerHeight)return false;
  const cards=[...grid.querySelectorAll('.sample-thumb.loaded')].reverse().map(node=>({node,box:node.getBoundingClientRect()}))
   .filter(({box})=>box.bottom>0&&box.top<innerHeight);
  if(!cards.length)return false;
  stopReveal();grid.classList.add('is-closing');
  const animations=cards.map(({node,box},index)=>{
   const dx=title.left+title.width/2-box.left-box.width/2,dy=title.top+title.height/2-box.top-box.height/2;
   const motion=node.animate([{visibility:'visible',transform:'translate(0,0) scale(1)',opacity:1},{opacity:1,offset:.62},{transform:`translate(${dx}px,${dy}px) scale(.16)`,opacity:0}],
    {delay:index*95,duration:520,easing:'cubic-bezier(.35,.04,.75,.43)',fill:'both'});
   motions.add(motion);return motion;
  });
  closing=animations;
  Promise.allSettled(animations.map(motion=>motion.finished)).then(()=>{
   if(closing!==animations)return;
   closing=null;grid.classList.remove('is-closing');visibility();
  });
  return true;
 }
 function revealImages(){
  if(revealFrame||hidden()||!revealTimer)return;
  revealFrame=requestAnimationFrame(now=>{
   revealFrame=0;if(hidden()||leaving||!revealTimer)return;
   const title=$('sample-title').getBoundingClientRect();
   if(title.bottom<0||title.top>innerHeight)return;
   const fromX=title.left+title.width/2,fromY=title.top+title.height/2;
   const visible=[...grid.querySelectorAll('.sample-thumb.loaded:not(.sample-revealed)')].map(node=>[node,node.getBoundingClientRect()]);
   for(const [node,box] of visible){
    if(box.bottom<=0||box.top>=innerHeight+96)continue;
    const dx=fromX-box.left-box.width/2,dy=fromY-box.top-box.height/2;
    const delay=Math.max(0,nextReveal-now);nextReveal=now+delay+95;
    const motion=node.animate([{transform:`translate(${dx}px, ${dy}px) scale(.16)`,opacity:0},{opacity:1,offset:.35},{transform:'translate(0, 0) scale(1)',opacity:1}],
      {delay,duration:620,fill:'backwards',easing:'cubic-bezier(.24,.64,.33,1.04)'});
    node.classList.add('sample-revealed');
    motions.add(motion);motion.onfinish=motion.oncancel=()=>motions.delete(motion);
   }
  });
 }
 function scheduleRefresh(){if(leaving)return;clearTimeout(refreshTimer);refreshTimer=setTimeout(()=>read().catch(()=>{}),650);}
 function render(data){
  if(leaving)return;lastData=data;
  const live=data.items.filter(i=>!failed.has(i.index));items=live;
  const indexes=new Set(live.map(i=>i.index));for(const [index,node] of nodes)if(!indexes.has(index)){node.remove();nodes.delete(index);}
  for(const item of live){
   if(nodes.has(item.index)){const node=nodes.get(item.index),img=node.querySelector('img');img.dataset.cached=String(item.state==='complete');node.querySelector('small').textContent=String(item.index+1).padStart(2,'0')+(item.quality==='low'?' · 低清晰度':'');if(img.dataset.currentUrl!==item.image_url){img.dataset.currentUrl=item.image_url;if(img.dataset.src||node.classList.contains('loaded')&&item.width>img.naturalWidth)img.dataset.src=item.image_url;}continue;}
   const button=document.createElement('button');button.type='button';button.className='sample-thumb';button.setAttribute('aria-label','放大第 '+(item.index+1)+' 张剧照');
   const img=document.createElement('img');img.alt='第 '+(item.index+1)+' 张作品剧照';img.decoding='async';img.loading='eager';img.dataset.cached=String(item.state==='complete');img.dataset.src=item.image_url;img.dataset.currentUrl=item.image_url;
   img.onload=async()=>{
    const source=img.src;await Promise.resolve(img.decode?.()).catch(()=>{});
    if(leaving||source!==img.src||!img.naturalWidth)return;
    const density=Math.max(1,window.devicePixelRatio||1);
    img.style.maxWidth='min(100%, '+Math.floor(img.naturalWidth/density)+'px)';
    img.style.maxHeight='min(100%, '+Math.floor(img.naturalHeight/density)+'px)';
    button.classList.add('loaded');revealImages();scheduleRefresh();
   };
   img.onerror=()=>{if(leaving)return;failed.add(item.index);button.remove();nodes.delete(item.index);items=items.filter(i=>i.index!==item.index);scheduleRefresh();};
   const n=document.createElement('small');n.textContent=String(item.index+1).padStart(2,'0')+(item.quality==='low'?' · 低清晰度':'');button.append(img,n);button.onclick=()=>open(item.index);nodes.set(item.index,button);grid.append(button);
  }
  queueThumbnails();
  $('sample-count').textContent=data.cached_count?data.cached_count+' 张已缓存':'';
  const running=data.state==='running';busy=running;retry.disabled=running;retry.textContent=running?'正在获取…':'重新获取缺失剧照';
  const counts=Object.entries(data.failure_counts||{}).map(([kind,n])=>n+' 张'+(data.failure_labels?.[kind]||kind));
  if(data.duplicate_count)counts.push(data.duplicate_count+' 张重复图片');
   $('sample-status').textContent=(running?(data.prefetch?'后台缓存 '+data.prefetch.done+' / '+data.prefetch.total+' · ':'正在查询 · '):'')+'成功获取 '+data.cached_count+' 张剧照'+(data.low_resolution_count?'，其中 '+data.low_resolution_count+' 张为低清晰度图片':'')+'。'+(counts.length?counts.join('；')+'。':'')+(live.some(i=>i.state==='pending')?'其余剧照在后台缓存，隐藏不影响保存。':!live.length?'暂未取得可用剧照，可重新获取。':'点击剧照查看原图。');
  const errors=$('sample-errors');errors.hidden=!(data.items.length||data.errors?.length||data.failed_count);if(errors.open)loadDiagnostics().catch(()=>{});
  clearTimeout(poll);if(running&&!hidden())poll=setTimeout(()=>read().catch(showError),1200);
 }
 async function loadDiagnostics(){
  if(leaving||!$('sample-errors').open)return;
  const revision=JSON.stringify([lastData?.checked_at,lastData?.cached_count,lastData?.failed_count,lastData?.duplicate_count]);if(diagnosticRevision===revision)return;
  diagnosticRevision=revision;
  const data=await api(base);if(leaving)return;
  const list=$('sample-errors').querySelector('ul');const expanded=new Set([...list.querySelectorAll('details[open]')].map(e=>e.dataset.index));list.replaceChildren();
  for(const e of data.errors||[]){const li=document.createElement('li');li.textContent=e.source+'：'+e.message;list.append(li);}
  for(const d of data.diagnostics||[]){
   const li=document.createElement('li'),entry=document.createElement('details'),title=document.createElement('summary'),text=document.createElement('pre');
   entry.dataset.index=String(d.index);entry.open=expanded.has(String(d.index));
   title.textContent='第 '+(d.index+1)+' 张 · '+d.source+' · '+(d.reason||({complete:'已缓存',pending:'等待加载',failed:'获取失败',duplicate:'重复图片'})[d.state]||d.state);
   text.textContent=JSON.stringify(d,null,2);entry.append(title,text);li.append(entry);list.append(li);
  }
 }
 $('sample-errors').addEventListener('toggle',()=>{if($('sample-errors').open)loadDiagnostics().catch(e=>{diagnosticRevision='';showError(e);});});
 async function read(){if(!leaving)render(await api(base+'?diagnostics=false'));}
 function showError(error){if(leaving||error.name==='AbortError')return;$('sample-status').textContent=error.message;retry.disabled=false;retry.textContent='重新获取缺失剧照';busy=false;}
 async function start(force=false){if(busy)return;explicitUpgrade=force;busy=true;retry.disabled=true;if(force){failed.clear();nodes.clear();grid.replaceChildren();}try{render(await api(base+'/fetch',{force,cache_all:true}));}catch(e){showError(e);}}
 retry.onclick=()=>start(true);
 let lightboxAnimation=null,lightboxVersion=0,thumbnailBounds=null,slide=0;
 function open(index){
  if(hidden())return;current=items.findIndex(i=>i.index===index);if(current<0)return;
  const thumbnail=nodes.get(index)?.querySelector('img');
  if(!dialog.open)thumbnailBounds=thumbnail?.naturalWidth?thumbnail.getBoundingClientRect():null;
  show();if(!dialog.open)dialog.showModal();
 }
 function show(direction=0){
  if(!items.length){dialog.close();return;}
  lightboxVersion++;lightboxAnimation?.cancel();if(direction)thumbnailBounds=null;slide=direction;
  current=(current+items.length)%items.length;
  $('sample-lightbox-count').textContent=(current+1)+' / '+items.length+' · '+code;
  $('sample-lightbox-status').textContent='正在加载原图…';
  const url=items[current].image_url;
  if(large.getAttribute('src')===url&&large.complete&&large.naturalWidth)large.onload();
  else large.src=url;
 }
 large.onload=async()=>{
  const version=lightboxVersion;
  await Promise.resolve(large.decode?.()).catch(()=>{});
  if(version!==lightboxVersion||!dialog.open||!large.naturalWidth)return;
  const density=Math.max(1,window.devicePixelRatio||1);
  large.style.setProperty('--sample-natural-width',Math.floor(large.naturalWidth/density)+'px');
  large.style.setProperty('--sample-natural-height',Math.floor(large.naturalHeight/density)+'px');
  $('sample-lightbox-status').textContent=large.naturalWidth+' × '+large.naturalHeight+' · '+(large.naturalWidth<480||large.naturalHeight<300?'来源暂只有低清图片 · ':'')+'← → 切换 · Esc 关闭';
  const origin=thumbnailBounds;thumbnailBounds=null;
  if(reducedMotion.matches)return;
  const end=large.getBoundingClientRect();
  if(origin?.width&&origin.height&&end.width&&end.height){
   const scale=Math.min(origin.width/end.width,origin.height/end.height);
   const x=origin.left+(origin.width-end.width*scale)/2-end.left;
   const y=origin.top+(origin.height-end.height*scale)/2-end.top;
   lightboxAnimation=large.animate([
    {transformOrigin:'0 0',transform:`translate3d(${x}px,${y}px,0) scale(${scale})`,opacity:.78},
    {transformOrigin:'0 0',transform:'none',opacity:1}
   ],{duration:285,easing:'cubic-bezier(.22,.72,.28,1)'});
  }else if(slide)lightboxAnimation=large.animate([
   {translate:slide*18+'px 0',opacity:.4},{translate:'0 0',opacity:1}
  ],{duration:165,easing:'ease-out'});
 };
 large.onerror=()=>{$('sample-lightbox-status').textContent='此剧照加载失败，可关闭后重新获取缺失剧照。';};
 function step(direction){current+=direction;show(direction);}
 $('sample-prev').onclick=()=>step(-1);$('sample-next').onclick=()=>step(1);$('sample-close').onclick=()=>dialog.close();
 dialog.addEventListener('keydown',e=>{if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();step(e.key==='ArrowRight'?1:-1);}});
 dialog.addEventListener('click',e=>{if(e.target===dialog||e.target.classList.contains('sample-lightbox-stage'))dialog.close();});
 $('sample-fullscreen').onclick=async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else if(dialog.requestFullscreen)await dialog.requestFullscreen();else throw Error();}catch{$('sample-lightbox-status').textContent='当前窗口不支持系统全屏，已使用全窗口大图。';}};
 dialog.addEventListener('close',()=>{
  if(document.fullscreenElement===dialog)document.exitFullscreen().catch(()=>{});
  lightboxVersion++;lightboxAnimation?.cancel();thumbnailBounds=null;
  // Keep the current image visible through the native dialog's exit transition.
  const version=lightboxVersion;
  setTimeout(()=>{if(version===lightboxVersion&&!dialog.open)large.removeAttribute('src');},reducedMotion.matches?0:155);
 });
 reducedMotion.addEventListener('change',()=>lightboxAnimation?.cancel());
 window.addEventListener('resize',()=>{thumbnailBounds=null;lightboxAnimation?.cancel();},{passive:true});
 function visibility(){section.hidden=!loadedWork;const body=$('sample-body');body.hidden=hidden();
  retry.hidden=hidden();$('sample-count').hidden=hidden();toggle.setAttribute('aria-expanded',String(!hidden()));if(hidden()){stopReveal();clearTimeout(poll);if(dialog.open)dialog.close();}else if(loadedWork){read().catch(showError);queueThumbnails();revealImages();}}
 function loaded(){loadedWork=true;visibility();}
 function applyPreference(value){if(typeof value.hidden!=='boolean'||!Number.isSafeInteger(value.version)||value.version<preference.version)return;const changed=value.hidden!==preference.hidden;preference=value;preferenceStatus.textContent=hidden()?'剧照已隐藏 · 与封面设置独立':'剧照已显示 · 全部作品详情共用';
  if(changed&&!hidden()&&closing){closing=null;grid.classList.remove('is-closing');stopReveal();}
  if(changed&&preferenceBusy){if(!hidden())beginReveal();else if(closeReveal()){clearTimeout(poll);toggle.setAttribute('aria-expanded','false');return;}}
  if((changed||!loadedWork)&&!closing)visibility();}
 async function preferenceRequest(hiddenValue){const r=await request('/api/studio/sample-visibility-settings',{...(hiddenValue===undefined?{}:{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({hidden:hiddenValue})})});if(!r.ok)throw Error('剧照显示设置暂时无法保存，请重试');return r.json();}
 async function refreshPreference(){try{applyPreference(await preferenceRequest());}catch(e){preferenceStatus.textContent=e.message;}}
 toggle.onclick=async()=>{if(preferenceBusy)return;preferenceBusy=true;toggle.disabled=true;try{applyPreference(await preferenceRequest(!hidden()));}catch(e){preferenceStatus.textContent=e.message;}finally{preferenceBusy=false;toggle.disabled=false;}};
 function connect(){if(stopped||stream||!window.EventSource)return;stream=new EventSource('/api/studio/sample-visibility-events');stream.onmessage=e=>{try{applyPreference(JSON.parse(e.data));}catch{}};}
 window.addEventListener('detail-work-loaded',loaded);if(window.DetailWork)loaded();
 window.addEventListener('detail-cache-update',()=>{if(loadedWork&&!hidden()&&!busy)read().catch(showError);});
 function stop(){if(leaving)return;leaving=true;stopped=true;stream?.close();stream=null;clearTimeout(poll);clearTimeout(refreshTimer);imageQueue.length=0;queued.clear();for(const c of requests)c.abort();requests.clear();for(const c of imageJobs.values())c.abort();fetch(base+'/cancel',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({viewer}),keepalive:true}).catch(()=>{});}
 window.addEventListener('pagehide',()=>{
  stop();closing=null;grid.classList.remove('is-closing');stopReveal();for(const url of blobs.values())URL.revokeObjectURL(url);blobs.clear();
  for(const img of grid.querySelectorAll('img')){img.dataset.src=img.dataset.currentUrl;img.removeAttribute('src');img.parentElement.classList.remove('loaded','is-loading');}
  if(dialog.open)dialog.close();large.removeAttribute('src');
 });
 window.addEventListener('library:before-navigate',stop);
 document.addEventListener('click',e=>{if(e.button||e.ctrlKey||e.metaKey||e.shiftKey||e.altKey)return;const a=e.target.closest('a[href]');if(!a||a.target==='_blank'||a.hasAttribute('download'))return;try{const u=new URL(a.href);if(u.origin===location.origin&&(u.pathname!==location.pathname||u.search!==location.search)){window.dispatchEvent(new Event('library:before-navigate'));}}catch{}},true);
 window.addEventListener('pageshow',()=>{if(leaving)viewer=crypto.randomUUID();leaving=false;stopped=false;busy=false;connect();refreshPreference();if(loadedWork)visibility();});
 document.addEventListener('visibilitychange',()=>{if(!document.hidden)refreshPreference();});
 if(!window.EventSource)setInterval(()=>{if(!stopped&&!document.hidden)refreshPreference();},3000);
 visibility();connect();refreshPreference();
})();
