(() => {
 'use strict';
 const $=id=>document.getElementById('openlist-'+id);
 const picker=$('picker'),playerDialog=$('player-dialog'),video=$('player');
 if(!picker||!playerDialog)return;
 const stage=$('stage'),controls=$('controls'),seek=$('seek');
 let idleTimer=0,seekTimer=0,scrubbing=false,seekPreview=null;
 const code=decodeURIComponent(location.pathname.split('/').pop());
 const base='/api/library/works/'+encodeURIComponent(code)+'/openlist';
 let binding=null,manual=null,defaultDirectory=null,playing=null,lastSaved=0,searchRequest,playRevision=0,query=null;
 let videos=[];
 let playbackCheck=0,bufferRevision=0,lastPlaybackTime=0,playbackStarted=false,playRequest=null,receivedBytes=0;
 let desktopFull=false,changingFullscreen=false;
 const startupByteLimit=48*1024*1024,networkIdleMs=20000;
 async function api(path='',options={}){
  const response=await fetch(base+path,{cache:'no-store',...options});
  const result=await response.json();
  if(!response.ok)throw Error(typeof result.detail==='string'?result.detail:'云盘请求失败');
  return result;
 }
 const filename=path=>path.split('/').pop();
 function timestamp(seconds){
  const time=Math.floor(seconds),minutes=Math.floor(time/60),rest=String(time%60).padStart(2,'0');
  return minutes<60?minutes+':'+rest:Math.floor(minutes/60)+':'+String(minutes%60).padStart(2,'0')+':'+rest;
 }
 function renderSelection(){
  const item=videos.find(video=>video.binding===$('choice').value)||videos[0];
  $('panel').dataset.state=item?'linked':'empty';
  $('binding').textContent=item?'已关联':'尚未关联视频';
  $('filename').hidden=!item;
  $('filename').textContent=item?filename(item.path):'';
  const resume=item?.position>=1;
  $('resume').hidden=!resume;
  $('resume').textContent=resume?'上次播放至 '+timestamp(item.position):'';
  $('play').hidden=!item;
  $('play').disabled=!item;
  $('play-label').textContent=resume?'继续播放':'在线播放';
  $('bind').disabled=false;
  $('bind').textContent=item?'管理关联':'关联视频';
 }
 function render(data){
  binding=data.binding;
  if('default_directory' in data)defaultDirectory=data.default_directory;
  videos=data.videos||(binding?[binding]:[]);
  manual=videos.find(item=>item.source==='manual')||null;
  $('choices').hidden=videos.length<2;
  $('choice').replaceChildren(...videos.map(item=>
   new Option(filename(item.path)+' · '+({manual:'手动关联',automatic:'自动匹配',confirmed:'已确认'}[item.source]||''),item.binding)));
  $('unlink').hidden=!manual;
  renderSelection();
 }
 function status(text){$('picker-status').textContent=text;}
 function openPicker(message=''){
  $('path').value=binding?.path||'';
  $('directory').value=binding?(binding.path.slice(0,binding.path.lastIndexOf('/'))||'/'):(defaultDirectory||'/');
  $('query').value=code;
  $('files').replaceChildren();
  $('up').disabled=$('directory').value==='/';
  $('prev').hidden=$('next').hidden=true;
  query=null;
  if(!picker.open)picker.showModal();
  browse($('directory').value,'',1,false,false,message);
 }
 async function browse(path,keyword='',page=1,directoryOnly=false,refresh=false,message=''){
  searchRequest?.abort();
  const request=new AbortController();searchRequest=request;
  $('files').replaceChildren();$('prev').hidden=$('next').hidden=true;
  status(keyword&&!directoryOnly?'正在查询 OpenList 索引…':'正在读取目录…');
  try{
   const params=new URLSearchParams({path,q:keyword,page});
   if(directoryOnly)params.set('directory_only','true');
   if(refresh)params.set('refresh','true');
   const result=await api('/files?'+params,{signal:request.signal});
   if(searchRequest!==request||!picker.open)return;
   $('directory').value=result.path;
   $('up').disabled=result.parent===null;
   query={path:result.path,keyword,page,directoryOnly};
   $('prev').hidden=page<=1;$('next').hidden=!result.next;
   for(const entry of result.items){
    const item=document.createElement('li'),button=document.createElement('button');
    button.type='button';button.textContent=(entry.directory?'目录 · ':entry.match?'匹配 · ':'')+entry.name;
    if(entry.match)button.setAttribute('data-match','');
    button.title=entry.path;
    if(!entry.directory)button.setAttribute('aria-pressed',String($('path').value===entry.path));
    button.onclick=()=>{
     if(entry.directory){browse(entry.path,directoryOnly?keyword:'',1,directoryOnly);return;}
     $('path').value=entry.path;
     for(const file of $('files').querySelectorAll('[aria-pressed]'))file.setAttribute('aria-pressed',String(file===button));
     status('已选中文件，请核对路径后确认关联。');
    };
    item.append(button);$('files').append(item);
   }
   const hasVideo=result.items.some(entry=>!entry.directory);
   const hint=hasVideo?'请选择文件，或手动填写路径。':
    result.next?'本页没有匹配的视频，可继续翻页。':
    keyword&&!directoryOnly?'索引未找到此文件，可进入对应目录直接查找。':'本页没有可选视频，可打开子目录或手动填写路径。';
   status([message,directoryOnly?'仅筛选当前目录。':'',hint].filter(Boolean).join(' '));
  }catch(error){
   if(error.name==='AbortError'||searchRequest!==request)return;
   status(error.message);return false;
  }
 }
 $('bind').onclick=()=>openPicker();
 $('list').onclick=()=>browse($('directory').value);
 function find(control,local){
  const search=()=>browse($('directory').value,$('query').value.trim()||code,1,local);
  return window.UIFeedback?UIFeedback.track(control,search,{feedback:true}):search();
 }
 $('search').onclick=event=>find(event.currentTarget,false);
 $('find-here').onclick=event=>find(event.currentTarget,true);
 $('refresh-dir').onclick=()=>{
  const path=$('directory').value;
  const active=query?.directoryOnly&&query.path===path;
  browse(path,active?query.keyword:'',1,Boolean(active),true);
 };
 $('directory').oninput=()=>{$('up').disabled=$('directory').value==='/';};
 $('up').onclick=()=>browse($('directory').value.replace(/\/+$/,'').replace(/\/[^/]+$/,'')||'/');
 $('prev').onclick=()=>{if(query)browse(query.path,query.keyword,query.page-1,query.directoryOnly);};
 $('next').onclick=()=>{if(query)browse(query.path,query.keyword,query.page+1,query.directoryOnly);};
 $('form').onsubmit=async event=>{
  event.preventDefault();
  const button=event.submitter;
  if(button?.disabled)return;
  if(button)button.disabled=true;
  status('正在验证文件及本机代理…');
  try{
   const result=await api('',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({path:$('path').value.trim(),confirmed:true})});
   render(result);picker.close();
   queueStartup();
   window.PageFlow?.toast('云盘视频已关联','success');
  }catch(error){
   status(error.message);window.PageFlow?.toast(error.message,'error');
   if(button){button.disabled=false;window.UIFeedback?.report(button,false);}
  }
  finally{if(button)button.disabled=false;}
 };
 $('choice').onchange=renderSelection;
 $('unlink').onclick=async()=>{
  if(!confirm('解除此作品的云盘视频关联？'))return;
  try{
   render(await api('',{method:'DELETE'}));picker.close();
   window.PageFlow?.toast('已解除手动关联','success');
  }catch(error){status(error.message);window.PageFlow?.toast(error.message,'error');}
 };
 picker.addEventListener('close',()=>searchRequest?.abort());

 function save(completed=false){
  if(!playing||!Number.isFinite(video.duration)||!video.duration||!Number.isFinite(video.currentTime))return;
  const position=completed?0:video.currentTime;
  if(position===lastSaved)return;
  lastSaved=position;
  const identity=playing.binding;
  fetch(base+'/progress',{method:'POST',keepalive:true,headers:{'Content-Type':'application/json'},
   body:JSON.stringify({binding:identity,position,duration:video.duration})}).then(response=>{
    const item=videos.find(video=>video.binding===identity);
    if(response.ok&&item&&position===lastSaved){item.position=position;renderSelection();}
   }).catch(()=>{});
 }
 function playerStatus(text,state='loading'){
  const status=$('player-status');
  if(status.textContent!==text)status.textContent=text;
  $('message').dataset.state=state;
  $('message').hidden=!text;
 }
 function wakeControls(){
  clearTimeout(idleTimer);
  controls.classList.remove('is-idle');
  if(playing&&!video.paused&&!scrubbing)idleTimer=setTimeout(()=>controls.classList.add('is-idle'),2300);
 }
 function updateControls(){
  const duration=Number.isFinite(video.duration)&&video.duration>0?video.duration:0;
  $('toggle').disabled=!playing||!duration;
  $('toggle').textContent=video.paused?'播放':'暂停';
  seek.disabled=!playing||!duration;
  if(Number(seek.max)!==duration)seek.max=duration;
  const current=seekPreview??video.currentTime;
  if(seekPreview===null)seek.value=current;
  $('clock').textContent=timestamp(current)+' / '+timestamp(duration);
  seek.setAttribute('aria-valuetext',timestamp(current));
 }
 function commitSeek(){
  clearTimeout(seekTimer);
  if(seekPreview===null)return;
  const target=seekPreview;
  seekPreview=null;scrubbing=false;
  if(playing&&Math.abs(video.currentTime-target)>.15)video.currentTime=target;
  updateControls();wakeControls();
 }
 seek.addEventListener('pointerdown',()=>{clearTimeout(seekTimer);scrubbing=true;wakeControls();});
 seek.addEventListener('input',()=>{
  seekPreview=Number(seek.value);
  updateControls();
  if(!scrubbing){clearTimeout(seekTimer);seekTimer=setTimeout(commitSeek,180);}
 });
 window.addEventListener('pointerup',()=>{if(scrubbing){scrubbing=false;commitSeek();wakeControls();}},{passive:true});
 seek.addEventListener('pointercancel',()=>{scrubbing=false;seekPreview=null;updateControls();wakeControls();});
 $('toggle').onclick=()=>{if(video.paused)video.play().catch(error=>playerStatus(error.message,'error'));else video.pause();};
 $('volume').oninput=()=>{video.volume=Number($('volume').value);video.muted=false;};
 $('rate').onchange=()=>{video.playbackRate=Number($('rate').value);};
 stage.addEventListener('pointermove',wakeControls,{passive:true});
 stage.addEventListener('focusin',wakeControls);
 stage.addEventListener('pointerdown',wakeControls,{passive:true});
 video.addEventListener('click',()=>{if(!$('toggle').disabled)$('toggle').click();});
 function clearBufferCheck(){clearTimeout(playbackCheck);playbackCheck=0;bufferRevision++;}
 function playbackFailure(message,phase){
  if(phase&&playing){
   const {binding,session}=playing;
   api('/playback-report',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({binding,session,phase})}).catch(()=>{});
  }
  clearBufferCheck();save();playing=null;video.pause();video.removeAttribute('src');video.load();
  $('fullscreen').disabled=true;
  playerStatus(message,'error');updateControls();wakeControls();
  window.UIFeedback?.report($('player-status'),false);
 }
 function bufferCheck(reset=false){
  if(!playing)return;
  if(reset)clearBufferCheck();
  if(playbackCheck)return;
  let lastProgress=performance.now();
  const revision=bufferRevision;
  const attempt=playing;
  const current=()=>playing===attempt&&revision===bufferRevision;
  async function check(){
   if(!current())return;
   try{
    const params=new URLSearchParams({binding:attempt.binding,session:attempt.session});
    const result=await api('/playback-status?'+params,{signal:AbortSignal.timeout(3000)});
    if(!current())return;
    if(result.error){playbackFailure(result.error.message+'（HTTP '+result.error.status+'）');return;}
    const bytes=result.activity?.bytes||0;
    if(bytes>receivedBytes){
     receivedBytes=bytes;lastProgress=performance.now();
     if(video.readyState===0){
      if(bytes>=startupByteLimit){
       playbackFailure('已收到较多视频数据，但仍无法解析视频索引。请检查文件容器或浏览器解码支持。','metadata-parse');return;
      }
      playerStatus('正在读取视频索引 · 已接收 '+(bytes/1048576).toFixed(1)+' MiB');
     }
    }
   }catch{}
   if(!current())return;
   if(video.error){
    const detail=video.error.code===3?'浏览器无法解码 OpenList 返回的视频。':
     video.error.code===4?'浏览器无法打开此视频流，请检查文件格式或重新播放。':'视频连接已中断，请重新播放。';
    playbackFailure(detail,video.error.code===3?'decode':video.error.code===4?'unsupported':'player-interrupted');return;
   }
   if(performance.now()-lastProgress>networkIdleMs){
    const message=receivedBytes?'OpenList 视频传输已停顿，20 秒内未收到新数据。':'未收到视频首字节，请检查 OpenList 本机代理和挂载。';
    playbackFailure(message,'player-stall');return;
   }
   playbackCheck=setTimeout(check,1500);
  }
  playbackCheck=setTimeout(check,1000);
 }
 $('play').onclick=async()=>{
  if(!binding){openPicker('请先选择并确认一个云盘文件。');return;}
  if(playerDialog.open)return;
  const revision=++playRevision;
  playRequest?.abort();
  const request=new AbortController();playRequest=request;
  const choice=$('choice').value;
  const available=videos.find(item=>item.binding===choice)||binding;
   $('player-title').textContent=code;
   $('player-title').title=filename(available.path);
  playerDialog.showModal();video.hidden=true;$('fullscreen').disabled=true;playerStatus('正在打开云盘播放器…');
  try{
   const data=await api('/play'+(choice?'?'+new URLSearchParams({binding:choice}):''),{method:'POST',signal:request.signal});
   if(revision!==playRevision||!playerDialog.open)return;
   playing=data;lastSaved=data.position;lastPlaybackTime=0;playbackStarted=false;receivedBytes=0;video.hidden=false;
   playerStatus('正在加载视频…');video.src=data.url;updateControls();wakeControls();
   bufferCheck(true);
   video.play().catch(error=>{if(playing===data&&error.name==='NotAllowedError'){
    clearBufferCheck();playerStatus('浏览器已阻止自动播放，请点击播放器的播放按钮。','info');
   }});
  }catch(error){if(revision===playRevision&&error.name!=='AbortError'){playerStatus(error.message,'error');window.UIFeedback?.report($('player-status'),false);}}
  finally{if(playRequest===request)playRequest=null;}
 };
 video.addEventListener('loadedmetadata',()=>{
  $('fullscreen').disabled=!playing;
  video.playbackRate=Number($('rate').value);
  updateControls();
  if(playing?.position>0&&Number.isFinite(video.duration)&&playing.position<video.duration-1)video.currentTime=playing.position;
 });
 function updateFullscreen(){
  const full=document.fullscreenElement===stage||playerDialog.classList.contains('openlist-theater');
  $('fullscreen').textContent=full?'退出全屏':'全屏';
  $('fullscreen').setAttribute('aria-pressed',String(full));
 }
 async function exitFullscreen(){
  playerDialog.classList.remove('openlist-theater');
  if(desktopFull){
   desktopFull=false;
   await window.pywebview.api.set_cloud_video_fullscreen(false);
  }
  if(document.fullscreenElement===stage)await document.exitFullscreen();
  updateFullscreen();
 }
 $('fullscreen').onclick=async()=>{
  if(!playing||changingFullscreen)return;
  changingFullscreen=true;
  try{
   if($('fullscreen').getAttribute('aria-pressed')==='true'){await exitFullscreen();return;}
   if(window.pywebview?.api?.set_cloud_video_fullscreen){
    const result=await window.pywebview.api.set_cloud_video_fullscreen(true);
    desktopFull=result.fullscreen;
    if(!playerDialog.open){await exitFullscreen();return;}
   }else if(stage.requestFullscreen){
    try{await stage.requestFullscreen();return;}catch{}
   }
   playerDialog.classList.add('openlist-theater');
  }catch{
   playerStatus('当前播放窗口无法切换全屏。','error');
   window.UIFeedback?.report($('fullscreen'),false);
  }finally{changingFullscreen=false;updateFullscreen();}
 };
 document.addEventListener('fullscreenchange',updateFullscreen);
 playerDialog.addEventListener('cancel',event=>{
  if(!playerDialog.classList.contains('openlist-theater'))return;
  event.preventDefault();
  exitFullscreen().catch(()=>playerStatus('当前播放窗口无法退出全屏。','error'));
 });
 video.addEventListener('playing',()=>{
  if(!playing)return;
  clearBufferCheck();playerStatus('','ready');updateControls();wakeControls();
  if(!playbackStarted){
   playbackStarted=true;
   window.UIFeedback?.report($('player-status'),true);
  }
 });
 video.addEventListener('waiting',()=>{if(playing&&!video.paused){playerStatus('正在缓冲…');bufferCheck();}});
 video.addEventListener('stalled',()=>{if(playing&&!video.paused&&video.readyState<3)bufferCheck();});
 video.addEventListener('seeking',()=>{if(playing){playerStatus('正在读取目标位置…');bufferCheck(true);}});
 video.addEventListener('pause',()=>{if(!video.ended)save();if(!video.error&&!video.seeking&&video.readyState>=2){clearBufferCheck();playerStatus('','ready');}updateControls();wakeControls();});
 video.addEventListener('seeked',()=>{save();if(video.paused){clearBufferCheck();playerStatus('','ready');}updateControls();});
 video.addEventListener('ended',()=>{clearBufferCheck();save(true);playerStatus('播放结束','info');updateControls();wakeControls();});
 video.addEventListener('timeupdate',()=>{
  if(!video.seeking&&video.readyState>=3&&video.currentTime!==lastPlaybackTime){
   lastPlaybackTime=video.currentTime;clearBufferCheck();
   if(playing&&!video.paused)playerStatus('','ready');
  }
  updateControls();
  if(Math.abs(video.currentTime-lastSaved)>=4)save();
 });
 video.addEventListener('error',()=>{
  if(!playing)return;
  playerStatus('正在读取本次播放错误…');bufferCheck(true);
 });
 playerDialog.addEventListener('close',()=>{
  playRevision++;playRequest?.abort();clearBufferCheck();clearTimeout(seekTimer);clearTimeout(idleTimer);
  seekPreview=null;scrubbing=false;save(video.ended);playing=null;video.pause();video.removeAttribute('src');video.load();updateControls();
  exitFullscreen().catch(()=>{});
  $('play').focus({preventScroll:true});
 });
 window.addEventListener('pagehide',()=>save(video.ended));
 for(const button of document.querySelectorAll('[data-openlist-close]'))button.onclick=()=>button.closest('dialog').close();
 const launchURL=new URL(location.href);
 const autoPlay=launchURL.searchParams.get('play')==='1';
 if(autoPlay){
  launchURL.searchParams.delete('play');
  history.replaceState(history.state,'',launchURL);
 }
 api().then(data=>{
  render(data);
  if(autoPlay&&binding)$('play').click();
  else if(autoPlay)$('binding').textContent='这部作品的关联视频已不可用';
 }).catch(error=>{
  render({binding:null});
  $('panel').dataset.state='error';
  $('binding').textContent=error.message;
 });
 function queueStartup(){
  fetch(base+'/prefetch',{method:'POST',keepalive:true,priority:'low'}).catch(()=>{});
 }
})();
