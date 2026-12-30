(() => {
 'use strict';
 let started=false,leaving=false,timer=0,result=null,assetsNotified=false;
 const endpoint=code=>'/api/library/works/'+encodeURIComponent(code)+'/detail-cache';

 async function request(code,start){
  const response=await fetch(endpoint(code),start?
   {method:'POST',keepalive:true,priority:'low'}:{cache:'no-store',priority:'low'});
  if(!response.ok)throw Error('后台缓存暂不可用');
  return response.json();
 }
 function progress(value){
  result=value;
  if(leaving)return;
  const output=document.getElementById('detail-cache-status');
  output.textContent=value.running?'后台正在准备作品资料与本地缓存':
   value.failed.length?'部分后台请求未能启动，可重新打开作品重试。':'';
  if(!value.running||value.assets_queued&&!assetsNotified){
   assetsNotified=value.assets_queued;
   window.dispatchEvent(new Event('detail-cache-update'));
  }
  if(value.running){
   timer=setTimeout(async()=>{
    try{progress(await request(value.code,false));}
    catch{output.textContent='后台状态暂不可读取，已有资料可以继续浏览。';}
   },1200);
  }else if(value.metadata_changed){
   window.dispatchEvent(new Event('detail-cache-metadata'));
  }
 }
 async function start(work){
  if(started||!work?.code)return;
  started=true;
  try{progress(await request(work.code,true));}
  catch{started=false;if(!leaving)document.getElementById('detail-cache-status').textContent='后台缓存暂不可启动，已有资料可以继续浏览。';}
 }
 window.addEventListener('detail-work-loaded',event=>start(event.detail));
 if(window.DetailWork)start(window.DetailWork);
 window.addEventListener('pagehide',()=>{leaving=true;clearTimeout(timer);timer=0;});
 window.addEventListener('pageshow',()=>{
  const wasLeaving=leaving;leaving=false;
  if(wasLeaving&&result?.running)request(result.code,false).then(progress).catch(()=>{});
  else if(wasLeaving&&!started)start(window.DetailWork);
 });
})();
