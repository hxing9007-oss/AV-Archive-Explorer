(() => {
 'use strict';
 const toggle=document.getElementById('detail-cover-toggle');
 if(!toggle)return;
 const grid=document.getElementById('detail-content'),column=document.getElementById('detail-cover-column'),image=document.getElementById('detail-cover'),status=document.getElementById('detail-cover-status');
 const endpoint='/api/studio/detail-cover-settings';
 let confirmed={hidden:true,version:-1},imageUrl='',stream=null,pending=false,stopped=false;
 let resolved=false;
 let transition=null,animations=[];
 const reduced=window.matchMedia('(prefers-reduced-motion: reduce)');
  const display=image.closest('.cover-display'),message=display.querySelector('.cover-message');
  function nativeSize(){
   const density=Math.max(1,window.devicePixelRatio||1);
   column.style.maxWidth=image.naturalWidth>=600?'min(100%, '+Math.floor(image.naturalWidth/density+26)+'px)':'';
  }
  function imageState(value){
   display.dataset.imageState=value;
   if(message)message.textContent=value==='error'?'封面暂时无法加载，可尝试重新补全或更换封面。':'正在加载高清封面…';
   if(value==='ready')nativeSize();
  }
  image.addEventListener('load',()=>imageState('ready'));
  image.addEventListener('error',()=>imageState('error'));
  window.addEventListener('resize',nativeSize,{passive:true});
  function stopMotion(){transition?.skipTransition();transition=null;document.documentElement.classList.remove('detail-cover-transition');animations.forEach(a=>a.cancel());animations=[];}
  function render(animate=false){
  toggle.checked=confirmed.hidden;
  toggle.setAttribute('aria-checked',String(confirmed.hidden));
  const commit=()=>{
   column.hidden=confirmed.hidden;
   grid.classList.toggle('without-cover',confirmed.hidden);
   if(confirmed.hidden){image.removeAttribute('src');display.removeAttribute('data-image-state');}
   else if(imageUrl&&image.getAttribute('src')!==imageUrl){imageState('loading');image.src=imageUrl;if(image.complete&&image.naturalWidth)imageState('ready');}
  };
  if(!animate||grid.hidden||stopped||reduced.matches){commit();return;}
  stopMotion();
  if(document.startViewTransition){
   try{
    document.documentElement.classList.add('detail-cover-transition');
    const current=document.startViewTransition(commit);transition=current;
    current.ready.catch(()=>{});current.updateCallbackDone.catch(()=>{});
    current.finished.catch(()=>{}).finally(()=>{if(transition===current){transition=null;document.documentElement.classList.remove('detail-cover-transition');}});
    return;
   }catch{document.documentElement.classList.remove('detail-cover-transition');commit();return;}
  }
  // Older WebView2: animate existing content without clones, overlays or timers.
  const info=grid.querySelector('.detail-info'),before=info.getBoundingClientRect();
  commit();
  if(!info.animate)return;
  const after=info.getBoundingClientRect(),dx=before.left-after.left,scale=after.width?before.width/after.width:1;
  animations.push(info.animate([{transformOrigin:'0 0',transform:`translateX(${dx}px) scaleX(${scale})`},{transformOrigin:'0 0',transform:'translateX(0) scaleX(1)'}],{duration:440,easing:'cubic-bezier(.22,1,.36,1)'}));
  if(!confirmed.hidden)animations.push(column.animate([{opacity:0,clipPath:'inset(0 100% 0 0)'},{opacity:1,clipPath:'inset(0 0 0 0)'}],{duration:440,easing:'cubic-bezier(.22,1,.36,1)'}));
 }
 function apply(value){
  if(typeof value.hidden!=='boolean'||!Number.isSafeInteger(value.version)||value.version<confirmed.version)return;
  const animate=confirmed.version>=0&&value.hidden!==confirmed.hidden;
  confirmed=value;render(animate);
  try{sessionStorage.setItem('detail-cover-motion',confirmed.hidden?'hidden':'visible');}catch{}
  if(!resolved){resolved=true;window.dispatchEvent(new Event('detail-cover-resolved'));}
 }
 async function request(options){
  const response=await fetch(endpoint,{cache:'no-store',...options});
  if(!response.ok)throw Error('详情封面设置暂时无法保存，请重试');
  return response.json();
 }
 async function refresh(){try{apply(await request());if(!pending)status.textContent='所有作品详情共用 · 与作品管理独立';}catch{status.textContent='设置连接中断，当前保持已确认的状态';if(!resolved){resolved=true;window.dispatchEvent(new Event('detail-cover-resolved'));}}}
 function connect(){
  if(stopped||stream||!window.EventSource)return;
  stream=new EventSource('/api/studio/detail-cover-events');
  stream.onmessage=event=>{try{apply(JSON.parse(event.data));if(!pending)status.textContent='所有作品详情共用 · 与作品管理独立';}catch{}};
  stream.onerror=()=>{if(!pending)status.textContent='正在重新连接全局封面设置…';};
 }
 toggle.addEventListener('change',async()=>{
  if(pending)return;
  const hidden=toggle.checked;pending=true;toggle.disabled=true;status.textContent='正在保存并同步所有详情页…';
  try{apply(await request({method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({hidden})}));status.textContent=confirmed.hidden?'全部详情封面已隐藏':'全部详情封面已显示';}
  catch(error){render();status.textContent=error.message;}
  finally{pending=false;toggle.disabled=false;}
 });
 window.DetailCoverView={get hidden(){return confirmed.hidden;},get resolved(){return resolved;},setImageUrl(url){imageUrl=url||'';render();}};
 window.addEventListener('pagehide',()=>{stopped=true;stopMotion();stream?.close();stream=null;});
 window.addEventListener('library:before-navigate',()=>{stopped=true;stopMotion();stream?.close();stream=null;image.removeAttribute('src');});
 window.addEventListener('pageshow',()=>{stopped=false;connect();refresh();});
 document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh();});
 if(!window.EventSource)setInterval(()=>{if(!stopped&&!document.hidden)refresh();},3000);
 render();connect();refresh();
})();
