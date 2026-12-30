(() => {
 'use strict';
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');
 const json={ 'Content-Type':'application/json' };
 const cover=code=>'/api/works/'+encodeURIComponent(code)+'/image?local_only=true';
 const clock=value=>{
  const seconds=Math.max(0,Math.floor(value||0)),minutes=Math.floor(seconds/60);
  return (minutes>=60?Math.floor(minutes/60)+':'+String(minutes%60).padStart(2,'0'):minutes)+':'+String(seconds%60).padStart(2,'0');
 };
 function completedByPosition(position,duration,advance,seeking){
  return !seeking&&Number.isFinite(duration)&&duration>0&&position/duration>=.95&&advance>=Math.min(30,duration*.15);
 }
 function nextInQueue(items,code){
  const index=items.findIndex(item=>item.code===code);
  return index<0?null:items[index+1]||null;
 }
 async function api(url,options={}){
  const response=await fetch(url,{cache:'no-store',...options});
  const data=await response.json();
  if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'播放服务未返回有效结果');
  return data;
 }
 function create({onProgress,onExit,onSequenceComplete,prepareReturn,notify}){
  const dialog=document.createElement('dialog');dialog.className='cinema-player';
  dialog.setAttribute('aria-label','独立影院播放器');
  dialog.innerHTML=`<div class="cinema-player-stage" tabindex="-1">
   <div class="cinema-poster"><img alt=""></div>
   <video preload="metadata" playsinline aria-label="视频画面"></video>
   <div class="cinema-ambient" aria-hidden="true"></div>
   <div class="cinema-projector" aria-hidden="true"></div>
   <header class="cinema-player-top"><button class="btn-secondary" data-return>← 返回</button><strong data-code></strong></header>
   <div class="cinema-player-status" role="status" data-status hidden><span class="cinema-spinner" aria-hidden="true"></span><b data-loading-code></b><strong></strong><small data-last-read hidden></small>
    <div data-error-actions hidden><button class="btn-secondary" data-retry>重新尝试</button><button class="btn-secondary" data-pick>切换视频源</button><button class="btn-secondary" data-error-return>返回</button></div>
   </div>
   <div class="cinema-player-controls" data-controls>
    <input type="range" data-seek min="0" max="0" value="0" step=".1" aria-label="播放进度">
    <div class="cinema-player-buttons"><button data-toggle>播放</button><output data-clock>0:00 / 0:00</output>
     <button data-mute>静音</button><input type="range" data-volume min="0" max="1" step=".05" value="1" aria-label="音量">
     <button data-settings aria-expanded="false">设置</button><button data-full aria-pressed="false">全屏</button></div>
   </div>
   <div class="cinema-player-settings" data-menu hidden>
    <label>画面比例<select data-ratio><option value="contain">完整显示</option><option value="cover">铺满屏幕</option></select></label>
    <label>倍速<select data-rate>${[.5,.75,1,1.25,1.5,1.75,2].map(rate=>`<option value="${rate}">${rate}×</option>`).join('')}</select></label>
    <label>视频源<select data-source></select></label><button class="btn-secondary" data-close-menu>关闭设置</button>
   </div>
   <button class="cinema-film-toggle btn-secondary" data-film-toggle aria-expanded="false">作品胶片 ▴</button>
   <section class="cinema-film" data-film inert aria-label="演员作品胶片">
    <header><strong data-film-title>作品胶片</strong><button class="btn-secondary" data-close-film>收起 ▾</button></header>
    <div class="cinema-rail cinema-film-rail" tabindex="0" aria-label="可播放作品"></div>
   </section>
  </div>`;
  document.body.append(dialog);
  const $=name=>dialog.querySelector('[data-'+name+']');
  const stage=dialog.firstElementChild,video=stage.querySelector('video'),poster=stage.querySelector('.cinema-poster img');
  const projector=stage.querySelector('.cinema-projector');
  const stopProjector=()=>projector.classList.remove('is-projecting');
  projector.addEventListener('animationend',stopProjector);
  const light=CinemaLight.player(stage,video,poster);
  const seek=$('seek'),source=$('source'),status=$('status'),menu=$('menu'),filmView=dialog.querySelector('.cinema-film-rail');
  let work=null,rows=[],sources=[],session=null,job=null,revision=0,monitor=0,idle=0,reveal=0,hideEntry=0,lastWrite=0,lastPayload='';
  let retryUsed=false,started=false,closing=false,desktopFull=false,fullBusy=false,dragging=false,seekTarget=null,transfer=null;
  let rate=1,progressWrites=Promise.resolve(),playAdvance=0,previousTime=null,lastRead='',priorRead='',entryMotion=null,statusFade=null;
  let sourceNotice='';
  let autoSequence=false,finishing=false;
  const library=code=>'/api/library/works/'+encodeURIComponent(code)+'/openlist';
  const cinema=code=>'/api/studio/cinema/works/'+encodeURIComponent(code);
  const film=CinemaRail.create(filmView,drawFilm,(item)=>{if(item&&item.code!==work?.code)change(item);});
  function drawFilm(item){
   const button=document.createElement('button');button.type='button';button.className='cinema-film-card';
   button.dataset.code=item.code;button.dataset.playing=String(work?.code===item.code);
   button.setAttribute('aria-label',item.code+' '+item.title);
   const image=new Image();image.alt='';image.loading='lazy';image.decoding='async';
   const art=document.createElement('span');art.className='cinema-film-art';
   image.addEventListener('load',()=>{
    if(image.naturalHeight)art.style.setProperty('--cover-ratio',image.naturalWidth/image.naturalHeight);
   });
   image.addEventListener('error',()=>{image.hidden=true;art.dataset.missing=item.code;});
   image.src=cover(item.code);
   const meter=document.createElement('i');meter.setAttribute('aria-hidden','true');
   art.append(image,meter);button.append(art);filmProgress(button,item.video);return button;
  }
  function filmProgress(button,state){
   const completed=state?.completed, fraction=completed?1:state?.duration>0?Math.min(1,state.position/state.duration):0;
   const label=button.getAttribute('aria-label');
   button.title=label+' · '+(completed?'已看完':fraction>0?clock(state.position):'待观看');
   button.querySelector('i').style.setProperty('--played',fraction);
  }
  function show(text='',type='loading'){
   if(!text&&!status.hidden&&!reduced.matches&&!closing){
    if(statusFade)return;
    const fade=status.animate([{opacity:1},{opacity:0}],{duration:180,fill:'forwards'});
    statusFade=fade;
    fade.finished.then(()=>{if(statusFade===fade){status.hidden=true;statusFade=null;fade.cancel();}},()=>{});
    return;
   }
   statusFade?.cancel();statusFade=null;
   status.hidden=!text;status.dataset.state=type;status.querySelector('strong').textContent=text;
   $('error-actions').hidden=type!=='error';
   $('loading-code').hidden=type==='buffer';
   const reading=lastRead||(priorRead?'重试前：'+priorRead:'');
   $('last-read').hidden=type!=='error'||!reading;
   $('last-read').textContent=type==='error'?reading:'';
  }
  function wake(){
   stage.classList.remove('controls-hidden');clearTimeout(idle);
   if(!video.paused&&!dragging&&menu.hidden)idle=setTimeout(()=>stage.classList.add('controls-hidden'),3000);
  }
  function setMenu(open){
   menu.hidden=!open;$('settings').setAttribute('aria-expanded',String(open));wake();
   if(open)source.focus({preventScroll:true});
  }
  function setFilm(open){
   stage.classList.toggle('film-open',open);$('film').inert=!open;
   $('film-toggle').setAttribute('aria-expanded',String(open));
   if(open)requestAnimationFrame(()=>film.load(rows,Math.max(0,rows.findIndex(item=>item.code===work?.code))));
   else $('film-toggle').focus({preventScroll:true});
   wake();
  }
  function controls(){
   const duration=Number.isFinite(video.duration)?video.duration:0;
   seek.disabled=!duration;seek.max=duration||0;
   if(!dragging)seek.value=video.currentTime||0;
   $('clock').textContent=clock(dragging?Number(seek.value):video.currentTime)+' / '+clock(duration);
   $('toggle').disabled=!session;$('toggle').textContent=video.paused?'播放':'暂停';
   $('mute').textContent=video.muted?'取消静音':'静音';
   $('mute').setAttribute('aria-pressed',String(video.muted));
  }
  function save(completed=false,force=false){
   if(!session||!started||!Number.isFinite(video.duration)||!video.duration)return progressWrites;
   if(!completed&&!force&&Date.now()-lastWrite<10000)return progressWrites;
   const current=work,active=session;
   const data={binding:active.binding,position:completed?0:video.currentTime,duration:video.duration,completed};
   const signature=active.binding+'|'+data.position.toFixed(2)+'|'+completed;
   if(signature===lastPayload)return progressWrites;
   lastPayload=signature;lastWrite=Date.now();
   progressWrites=progressWrites.then(async()=>{
    try{
     const result=await api(cinema(current.code)+'/progress',{method:'POST',keepalive:true,headers:json,body:JSON.stringify(data)});
     current.video={...current.video,...result};
     const item=rows.find(item=>item.code===current.code);if(item)item.video=current.video;
     for(const button of filmView.querySelectorAll('[data-code]'))if(button.dataset.code===current.code)filmProgress(button,current.video);
     onProgress(current);
    }catch{if(lastPayload===signature)lastPayload='';}
   });
   return progressWrites;
  }
  function clearMonitor(){clearTimeout(monitor);monitor=0;}
  function release(){
   light.stop();
   revision++;job?.abort();job=null;clearMonitor();session=null;started=false;
   playAdvance=0;previousTime=null;dragging=false;seekTarget=null;
   video.pause();video.removeAttribute('src');video.load();
  }
  function watch(message){
   if(!session||monitor)return;
   show(message,started?'buffer':'loading');
   const current=session,version=revision,code=work.code;
   let bytes=0,updated=performance.now();
   async function check(){
    if(session!==current||version!==revision)return;
    let result;
    try{result=await api(library(code)+'/playback-status?'+new URLSearchParams({binding:current.binding,session:current.session}),{signal:AbortSignal.timeout(2500)});}catch{}
    if(!monitor||session!==current||version!==revision)return;
    if((result?.activity?.bytes||0)>bytes){bytes=result.activity.bytes;updated=performance.now();}
    if(!started&&bytes){
     const phase=video.readyState===HTMLMediaElement.HAVE_NOTHING?'正在读取视频索引':'正在准备播放';
     lastRead=phase+' · 已接收 '+(bytes/1048576).toFixed(1)+' MiB';
     show(lastRead);
    }
    if(result?.error){fail(result.error.message+'（HTTP '+result.error.status+'）');return;}
    if(video.error){
     fail(video.error.code===3?'浏览器无法解码此视频。':video.error.code===4?'无法读取此视频格式或视频流。':'视频连接已中断。');return;
    }
    if(performance.now()-updated>20000){fail(bytes?'视频传输停顿，20 秒内没有收到新数据。':'等待视频首字节超时，请检查 OpenList 本机代理。');return;}
    if(!started&&bytes>=48*1024*1024&&video.readyState===0){fail('收到视频数据，但浏览器无法解析视频索引。');return;}
    monitor=setTimeout(check,started?1400:500);
   }
   monitor=setTimeout(check,started?900:200);
  }
  function fail(message){
   if(closing)return;
   save(false,true);
   const binding=session?.binding||source.value;
   if(started&&Number.isFinite(video.duration))transfer={position:video.currentTime,duration:video.duration};
   release();controls();
   if(!retryUsed&&binding){
    retryUsed=true;priorRead=lastRead;play(binding,true);return;
   }
   show(message,'error');wake();
  }
  async function play(binding,automatic=false){
   if(!automatic)priorRead='';
   release();lastRead='';stage.classList.remove('has-video');light.reset();show('正在连接视频源…');
   const version=revision,request=new AbortController();job=request;
   try{
    const data=await api(library(work.code)+'/play?'+new URLSearchParams({binding}),{method:'POST',signal:AbortSignal.any([request.signal,AbortSignal.timeout(15000)])});
    if(version!==revision||closing)return;
    session=data;source.value=data.binding;lastPayload='';lastWrite=Date.now();
    video.src=data.url;video.playbackRate=rate;controls();watch('正在等待视频数据…');
    try{await video.play();}catch(error){
     if(version!==revision)return;
     if(error.name==='NotAllowedError'){clearMonitor();show('点击播放开始观看。','info');}
    }
   }catch(error){if(version===revision&&!closing&&error.name!=='AbortError')fail(error.name==='TimeoutError'?'连接视频源超时。':error.message);}
  }
  async function change(item,{saveCurrent=true}={}){
   if(!item||closing)return;
   stopProjector();
   if(saveCurrent&&!finishing)save(false,true);
   release();finishing=false;work=item;transfer=null;retryUsed=false;lastRead=priorRead=sourceNotice='';
   stage.classList.remove('has-video');poster.src=cover(item.code);$('code').textContent=item.code;
   light.reset();
   $('loading-code').textContent=item.code;
   show('正在读取视频源…');controls();source.replaceChildren();sources=[];
   if(stage.classList.contains('film-open'))film.load(rows,Math.max(0,rows.findIndex(row=>row.code===item.code)));
   const version=revision,request=new AbortController();job=request;
   try{
    const data=await api(cinema(item.code)+'/sources',{signal:AbortSignal.any([request.signal,AbortSignal.timeout(10000)])});
    if(version!==revision||closing)return;
    sources=data.items;
    for(const row of sources)source.add(new Option(row.name+(row.size?(' · '+(row.size/1048576).toFixed(0)+' MB'):'')+(row.duration?' · '+clock(row.duration):''),row.binding));
    source.disabled=!sources.length;
    if(!sources.length){show('暂无可播放视频，请检查作品的云盘绑定。','error');return;}
    source.value=data.preferred||sources[0].binding;
    await play(source.value);
   }catch(error){if(version===revision&&!closing&&error.name!=='AbortError')show(error.name==='TimeoutError'?'读取本地视频关联超时。':error.message,'error');}
  }
  function updateFull(){
   const full=desktopFull||document.fullscreenElement===stage;
   $('full').textContent=full?'退出全屏':'全屏';$('full').setAttribute('aria-pressed',String(full));
  }
  async function fullscreen(enable){
   if(fullBusy)return;
   fullBusy=true;
   try{
    if(window.pywebview?.api?.set_cloud_video_fullscreen){
     const bridge=window.pywebview.api;
     const result=await bridge.set_cloud_video_fullscreen(enable);desktopFull=!!result.fullscreen;
     if(enable&&desktopFull&&(closing||!dialog.open)){
      await bridge.set_cloud_video_fullscreen(false);desktopFull=false;
     }
    }else if(enable)await stage.requestFullscreen();
    else if(document.fullscreenElement===stage)await document.exitFullscreen();
   }catch{if(!closing)show('当前窗口无法切换全屏。','info');}
   finally{fullBusy=false;updateFull();}
  }
  function escape(){
   if(!menu.hidden){setMenu(false);return;}
   if(desktopFull||document.fullscreenElement===stage){fullscreen(false);return;}
   if(stage.classList.contains('film-open'))setFilm(false);
  }
  async function exit(completed=false){
   if(closing||!dialog.open)return;
   closing=true;const item=work,from=dialog.dataset.origin;
   completed=completed||finishing||Boolean(session&&started&&completedByPosition(video.currentTime,video.duration,playAdvance,video.seeking));
   stopProjector();
   entryMotion?.();entryMotion=null;
   const pending=save(completed,true);
   if(completed)await Promise.race([pending,new Promise(resolve=>setTimeout(resolve,450))]);
   release();clearTimeout(idle);clearTimeout(reveal);clearTimeout(hideEntry);reveal=hideEntry=0;
   if(desktopFull||document.fullscreenElement===stage)await fullscreen(false);
   stage.classList.remove('has-video');show();dialog.classList.add('cinema-returning');
   try{
    let target=null;
    if(from==='timeline')try{target=await prepareReturn?.(item);}catch{}
    await CinemaTransitions.returnWork(dialog,stage,poster.src,target);
   }finally{
    dialog.close();dialog.classList.remove('cinema-returning');
   }
   work=null;closing=false;finishing=false;rows=[];poster.removeAttribute('src');film.load([],0);
   onExit({completed,work:item,from});
  }
  async function finish(){
   if(closing||finishing)return;
   const next=autoSequence?nextInQueue(rows,work?.code):null;
   if(!next){await exit(true);return;}
   const item=work,version=revision;
   finishing=true;
   await Promise.race([save(true,true),new Promise(resolve=>setTimeout(resolve,450))]);
   if(closing||version!==revision||item!==work||!dialog.open)return;
   onSequenceComplete?.(item,dialog);
   await change(next,{saveCurrent:false});
  }
  function toggle(){if(!session)return;if(video.paused)video.play().catch(()=>{if(session&&!video.error)show('无法开始播放，请重试或切换视频源。','info');});else video.pause();}
  $('toggle').onclick=toggle;video.onclick=toggle;
  $('volume').oninput=()=>{video.volume=Number($('volume').value);video.muted=false;};
  $('mute').onclick=()=>{video.muted=!video.muted;};
  $('ratio').onchange=()=>{video.style.objectFit=$('ratio').value;};
  $('rate').onchange=()=>{rate=Number($('rate').value);video.playbackRate=rate;};
  $('settings').onclick=()=>setMenu(menu.hidden);$('close-menu').onclick=()=>setMenu(false);$('pick').onclick=()=>setMenu(true);
  source.onchange=()=>{
   save(false,true);
   transfer=started&&Number.isFinite(video.duration)?{position:video.currentTime,duration:video.duration}:null;
   sourceNotice=source.value;
   retryUsed=false;play(source.value);setMenu(false);
  };
  $('full').onclick=()=>fullscreen(!desktopFull&&document.fullscreenElement!==stage);
  $('return').onclick=$('error-return').onclick=()=>exit();
  $('retry').onclick=()=>{retryUsed=false;if(source.value)play(source.value);else change(work);};
  $('film-toggle').onclick=()=>setFilm(!stage.classList.contains('film-open'));$('close-film').onclick=()=>setFilm(false);
  seek.addEventListener('pointerdown',()=>{dragging=true;wake();});
  seek.addEventListener('input',()=>{seekTarget=Number(seek.value);if(dragging)controls();else video.currentTime=seekTarget;});
  function commitSeek(){dragging=false;if(seekTarget!==null)video.currentTime=seekTarget;seekTarget=null;wake();}
  seek.addEventListener('change',commitSeek);
  window.addEventListener('pointerup',()=>{if(dragging)commitSeek();},{passive:true});
  seek.addEventListener('pointercancel',()=>{dragging=false;seekTarget=null;controls();wake();});
  video.addEventListener('volumechange',controls);
  video.addEventListener('loadedmetadata',()=>{
   if(!session)return;
   const own=sources.find(item=>item.binding===session.binding);
   const resume=own?.completed?null:session.position>0?session:transfer;
   if(resume&&Math.abs(resume.duration-video.duration)<=Math.max(4,video.duration*.025)&&resume.position<video.duration-1)video.currentTime=resume.position;
   video.playbackRate=rate;controls();
  });
  video.addEventListener('playing',()=>{
   if(!session)return;
   started=true;stage.classList.add('has-video');clearMonitor();show();wake();controls();
   stopProjector();
   if(sourceNotice&&sourceNotice===session.binding){sourceNotice='';notify?.('已切换视频源');}
  });
  video.addEventListener('pause',()=>{if(!video.ended&&!closing)save(false,true);if(video.readyState>=2&&!video.error){clearMonitor();show();}controls();wake();});
  video.addEventListener('waiting',()=>{if(!video.paused)watch('正在缓冲…');});
  video.addEventListener('stalled',()=>{if(!video.paused&&video.readyState<3)watch('正在等待视频数据…');});
  video.addEventListener('seeking',()=>{playAdvance=0;previousTime=null;watch(started?'正在读取目标位置…':'正在等待视频数据…');});
  video.addEventListener('seeked',()=>{save(false,true);if(video.readyState>=2){clearMonitor();show();}controls();});
  video.addEventListener('timeupdate',()=>{
   controls();
   if(!video.seeking&&!video.ended&&!closing){
    if(started&&!video.paused){
     const elapsed=video.currentTime-(previousTime??video.currentTime);
     if(elapsed>0&&elapsed<3)playAdvance+=elapsed;
     previousTime=video.currentTime;
    }
    save();
   }
  });
  video.addEventListener('error',()=>watch('正在检查播放错误…'));
  video.addEventListener('ended',()=>{
   if(!session||!started||video.error||!video.ended||video.currentTime<video.duration-.2)return;
   if(playAdvance>=Math.min(.35,video.duration*.1))void finish();
   else{save(false,true);show('已到视频末尾。', 'info');controls();wake();}
  });
  stage.addEventListener('pointermove',event=>{
   wake();
   const close=innerHeight-event.clientY<=60||event.target.closest('[data-film-toggle]');
   if(close){
    clearTimeout(hideEntry);hideEntry=0;
    if(!stage.classList.contains('film-open')&&!stage.classList.contains('film-entry')&&!reveal)
     reveal=setTimeout(()=>{reveal=0;stage.classList.add('film-entry');},180);
   }else{
    clearTimeout(reveal);reveal=0;
    if(stage.classList.contains('film-entry')&&!hideEntry)
     hideEntry=setTimeout(()=>{hideEntry=0;stage.classList.remove('film-entry');},500);
   }
  },{passive:true});
  stage.addEventListener('focusin',wake);
  stage.addEventListener('pointerleave',()=>{clearTimeout(reveal);clearTimeout(hideEntry);reveal=hideEntry=0;stage.classList.remove('film-entry');});
  dialog.addEventListener('keydown',event=>{
   if(event.key==='Escape'){event.preventDefault();escape();return;}
   if(event.target.closest('input,select,.cinema-film'))return;
   if(event.code==='Space'&&!event.target.closest('button')){event.preventDefault();toggle();}
   else if(event.key.toLowerCase()==='f'){event.preventDefault();$('full').click();}
   else if(['ArrowLeft','ArrowRight'].includes(event.key)&&Number.isFinite(video.duration)){
    event.preventDefault();video.currentTime=Math.min(video.duration,Math.max(0,video.currentTime+(event.key==='ArrowRight'?5:-5)));
   }
  });
  dialog.addEventListener('cancel',event=>{event.preventDefault();escape();});
  document.addEventListener('fullscreenchange',updateFull);
  window.addEventListener('pagehide',()=>{if(!finishing)save(false,true);release();});
  return {open(item,filmItems,origin,card,{sequence=false,title='作品胶片'}={}){
   if(dialog.open||closing)return;
   rows=filmItems.filter(row=>row.video);
   autoSequence=sequence;finishing=false;
   $('film-title').textContent=title;
   $('film').setAttribute('aria-label',sequence?title+'放映队列':'演员作品胶片');
   dialog.dataset.origin=origin;
   rate=1;video.playbackRate=1;$('rate').value='1';video.style.objectFit='contain';$('ratio').value='contain';
   stage.classList.remove('film-open','film-entry','controls-hidden');$('film').inert=true;$('film-toggle').setAttribute('aria-expanded','false');
   $('film-toggle').hidden=!rows.length;
   const departure=CinemaTransitions.prepareWork(card);
   dialog.showModal();stage.focus({preventScroll:true});setMenu(false);controls();
   entryMotion=CinemaTransitions.enterWork(dialog,stage,cover(item.code),departure,()=>{
    if(origin==='timeline'&&dialog.open&&!closing&&work===item&&!started)projector.classList.add('is-projecting');
   });
   change(item);
   if(sequence&&rows.length>1)setFilm(true);
  }};
 }
 window.CinemaPlayer={create,completedByPosition,nextInQueue};
})();
