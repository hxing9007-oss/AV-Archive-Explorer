(() => {
 'use strict';
 const $=id=>document.getElementById(id),dialog=$('cover-actions-dialog');if(!dialog)return;
 const code=decodeURIComponent(location.pathname.split('/').pop()),status=$('cover-actions-status');
 let work=null,busy=false,objectURL='';
 const buttons=['cover-update-online','cover-upgrade-online'];
 function message(value){status.textContent=value;$('detail-status').textContent=value;}
 function show(){if(!work)return;status.textContent=busy?'正在检查此作品的可用封面…':work.cover_url?'可以查看原图、上传替换，或检查其他来源封面。':'这部作品尚无封面，可以上传图片或从资料源更新。';if(!dialog.open)dialog.showModal();}
 const display=document.querySelector('.cover-display'),column=$('detail-cover-column'),image=$('detail-cover'),quick=$('cover-quick-original');
 display.addEventListener('click',show);display.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();show();}});
 function coverTone(){
  const ready=display.dataset.imageState==='ready'&&image.naturalWidth>0;
  quick.hidden=!ready;
  column.removeAttribute('data-cover-tone');
  column.style.removeProperty('--cover-tone');
  if(!ready)return;
  try{
   const canvas=document.createElement('canvas');
   canvas.width=canvas.height=16;
   const ctx=canvas.getContext('2d',{willReadFrequently:true});
   ctx.drawImage(image,0,0,16,16);
   const pixels=ctx.getImageData(0,0,16,16).data;
   const buckets=new Map();
   for(let i=0;i<pixels.length;i+=4){
    const r=pixels[i],g=pixels[i+1],b=pixels[i+2],peak=Math.max(r,g,b),chroma=peak-Math.min(r,g,b);
    if(pixels[i+3]<192||peak<36||chroma<12)continue;
    const hue=peak===r?(g-b)/chroma:peak===g?(b-r)/chroma+2:(r-g)/chroma+4;
    const bin=Math.floor((hue+6)%6*2);
    const result=buckets.get(bin)||[0,0,0,0],weight=1+chroma/255;
    result[0]+=weight;result[1]+=r*weight;result[2]+=g*weight;result[3]+=b*weight;
    buckets.set(bin,result);
   }
   const best=[...buckets.values()].sort((a,b)=>b[0]-a[0])[0];
   if(!best)return;
   column.style.setProperty('--cover-tone',best.slice(1).map(channel=>Math.round(channel/best[0]*.67+26)).join(' '));
   column.setAttribute('data-cover-tone','');
  }catch{}
 }
 new MutationObserver(coverTone).observe(display,{attributes:true,attributeFilter:['data-image-state']});
 coverTone();
 $('cover-actions-close').onclick=()=>dialog.close();
 dialog.addEventListener('click',event=>{if(event.target===dialog){const r=dialog.getBoundingClientRect();if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)dialog.close();}});
 $('cover-upload-local').onclick=()=>$('detail-cover-file').click();
 async function viewOriginal(){
  if(!work||quick.disabled)return;
  const button=$('cover-view-original');button.disabled=quick.disabled=true;status.textContent='正在读取高清原图…';
  try{
   const response=await fetch(work.image_url+(work.image_url.includes('?')?'&':'?')+'v='+Date.now(),{cache:'no-store'});
   if(!response.ok||response.headers.get('X-Cover-Status')==='missing'||!/^image\/(?!svg)/.test(response.headers.get('Content-Type')||''))throw Error('当前没有可用封面，请先更新封面或上传图片。');
   const blob=await response.blob();if(objectURL)URL.revokeObjectURL(objectURL);objectURL=URL.createObjectURL(blob);
   $('cover-original-image').src=objectURL;if(dialog.open)dialog.close();$('cover-original-dialog').showModal();
  }catch(error){if(!dialog.open)show();status.textContent=error.message;}finally{button.disabled=quick.disabled=false;}
 }
 $('cover-view-original').onclick=viewOriginal;
 quick.onclick=viewOriginal;
 $('cover-original-close').onclick=()=>$('cover-original-dialog').close();
 $('cover-original-dialog').addEventListener('close',()=>{$('cover-original-image').removeAttribute('src');if(objectURL)URL.revokeObjectURL(objectURL);objectURL='';});
 async function update(qualityOnly=false){
  if(busy||!work)return;busy=true;buttons.forEach(id=>$(id).disabled=true);$('detail-cover-file').disabled=true;$('cover-upload-local').disabled=true;message('正在检查其他资料源的封面，仅更新当前作品…');
  try{
   const response=await fetch('/api/studio/works/'+encodeURIComponent(code)+'/refresh-cover'+(qualityOnly?'?quality_only=true':''),{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}),task=await response.json();
   if(!response.ok)throw Error(typeof task.detail==='string'?task.detail:'封面更新未能启动，请重试');
   while(true){
    const r=await fetch('/api/studio/tasks/'+encodeURIComponent(task.id),{cache:'no-store'}),result=await r.json();if(!r.ok)throw Error('封面任务状态暂不可读，请稍后重试');
    message(result.message||'正在查询可用封面…');
    if(['queued','running','paused','cancelling'].includes(result.state)){await new Promise(resolve=>setTimeout(resolve,700));continue;}
    if(result.state!=='completed')throw Error(result.message||'未找到可用封面，原图片已保留');
    window.dispatchEvent(new Event('detail-cover-updated'));message(result.result?.message||'封面检查完成');break;
   }
  }catch(error){message(error.message);}finally{busy=false;buttons.forEach(id=>$(id).disabled=false);$('detail-cover-file').disabled=false;$('cover-upload-local').disabled=false;}
 }
 buttons.forEach(id=>$(id).onclick=()=>update(id==='cover-upgrade-online'));
 $('detail-title-edit').onclick=()=>{
  $('detail-edit').click();$('work-edit-dialog').querySelector('h2').textContent='校对中日文标题';
  const field=$('work-edit-form').elements.title_zh;field.closest('label').classList.add('title-edit-highlight');field.focus();
 };
 $('detail-edit').addEventListener('click',()=>$('work-edit-dialog').querySelector('h2').textContent='编辑作品资料');
 function loaded(event){
  const previous=work;work=event.detail;
  const q=work.cover_quality||{},text=q.width&&q.height?q.width+' × '+q.height+' · '+(q.label||'原图'):'暂无可用封面';
  $('detail-cover-quality').textContent=text;$('detail-cover-quality').dataset.quality=q.level||'missing';$('cover-quality-description').textContent='当前：'+text;
  if(previous&&previous.cover_url!==work.cover_url&&dialog.open)status.textContent='此作品封面已保存。';
  const sources=$('detail-all-sources');sources.replaceChildren();
  for(const source of work.sources||[]){
   const row=document.createElement('p'),link=document.createElement('a');
   let url;try{url=new URL(source.detail_url);}catch{continue;}
   if(!['https:','http:'].includes(url.protocol))continue;
   link.href=url.href;link.target='_blank';link.rel='noopener noreferrer';link.textContent=source.source+' 原站资料 ↗';row.append(link,document.createTextNode(' · '+(source.last_synced_at||'未同步')));sources.append(row);
  }
  if(!sources.childElementCount)sources.textContent='暂无其他来源记录。';
 }
 window.addEventListener('detail-work-loaded',loaded);
 if(window.DetailWork)loaded({detail:window.DetailWork});
 new MutationObserver(()=>{if(dialog.open&&$('detail-status').textContent)status.textContent=$('detail-status').textContent;}).observe($('detail-status'),{childList:true,subtree:true,characterData:true});
})();
