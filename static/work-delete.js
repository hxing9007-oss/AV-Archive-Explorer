(() => {
 'use strict';const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 async function request(url,data){const response=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});const result=await response.json();if(!response.ok)throw Error(typeof result.detail==='string'?result.detail:'删除未完成，请重新预览');return result;}
 async function single({code,actor_id=null,onDone=null}={}){
  if(!code)return;document.getElementById('single-work-delete')?.remove();const dialog=document.createElement('dialog');dialog.id='single-work-delete';dialog.className='single-work-delete';dialog.innerHTML='<header><h2>删除单个作品</h2><button type="button" data-close aria-label="关闭">×</button></header><div data-content>正在核对作品及关联…</div><p role="status" data-status></p>';document.body.append(dialog);dialog.querySelector('[data-close]').onclick=()=>dialog.close();dialog.addEventListener('close',()=>dialog.remove());dialog.showModal();const content=dialog.querySelector('[data-content]'),status=dialog.querySelector('[data-status]');
  try{const p=await request('/api/studio/works/delete-preview',{kind:'codes',codes:[code],...(actor_id?{actor_id}:{})});if(!dialog.open)return;
   if(!p.count){content.textContent='此作品已不存在或不属于当前演员，未执行删除。';return;}
   content.innerHTML=`${p.sample.map(w=>`<strong>${esc(w.code)}</strong><p>${esc(w.title)}</p>`).join('')}<p>永久删除该作品资料、评分、观看记录及演员关联。清理独占封面、剧照和该作品的网络缓存；演员档案和原始视频保留。</p>${p.actor_count>1?`<p class="delete-warning">此作品关联 ${p.actor_count} 位演员，确认后会从所有关联演员的作品列表中删除。</p>`:''}<label><input type="checkbox" data-ack>我已核对，确认删除这一部作品</label><footer><button type="button" data-cancel>取消</button><button type="button" class="delete-confirm" data-apply disabled>确认删除</button></footer>`;
   const apply=dialog.querySelector('[data-apply]');dialog.querySelector('[data-ack]').onchange=e=>apply.disabled=!e.target.checked;dialog.querySelector('[data-cancel]').onclick=()=>dialog.close();
   apply.onclick=async()=>{
    apply.disabled=true;status.textContent='正在删除…';
    let result;
    try{result=await request('/api/studio/works/delete-preview/'+encodeURIComponent(p.id)+'/apply',{confirmed:true});}
    catch(error){status.textContent=error.message;apply.disabled=!dialog.querySelector('[data-ack]')?.checked;return;}
    const leave=()=>{dialog.close();if(onDone)onDone();else location.reload();};
    if(!dialog.open){leave();return;}
    content.innerHTML='<p>已从资料库删除 '+result.deleted+' 部作品。</p><progress data-progress aria-label="作品缓存清理进度"></progress><footer><button type="button" data-stop-cleanup>停止清理</button><button type="button" data-done>返回列表</button></footer>';
    const stop=content.querySelector('[data-stop-cleanup]'),bar=content.querySelector('[data-progress]');
    stop.onclick=()=>stopCleanup(result,stop,message=>status.textContent=message);
    dialog.querySelector('[data-done]').onclick=leave;
    dialog.querySelector('[data-close]').onclick=leave;
    dialog.addEventListener('cancel',event=>{event.preventDefault();leave();});
    try{
     await waitCleanup(result,(message,task)=>{status.textContent=message;renderProgress(bar,task);},()=>dialog.open);
     if(dialog.open)status.textContent='已清理该作品的独占缓存。';
    }catch(error){if(dialog.open)status.textContent=error.message;}finally{stop.hidden=true;}
   };
  }catch(error){status.textContent=error.message;content.textContent='作品尚未删除，可关闭后重试。';}
 }
 document.addEventListener('click',event=>{const button=event.target.closest('[data-delete-work]');if(!button)return;event.preventDefault();event.stopPropagation();const code=button.dataset.deleteWork;if(!code)return;const params=new URLSearchParams(location.search),actor_id=Number(params.get('actor_id')||params.get('from_actor'))||null;
  if(window.parent!==window){try{if(parent.location.origin===location.origin&&parent.WorkDeletion){parent.WorkDeletion.single({code,actor_id,onDone:()=>parent.location.reload()});return;}}catch{}}
  const detail=location.pathname.startsWith('/works/');single({code,actor_id,onDone:detail?()=>{const fallback=actor_id?'/center/actors/'+actor_id:'/center/works';if(window.LibraryNavigation)LibraryNavigation.back(fallback);else location.href=fallback;}:null});
 });
 const cleanupUrl=result=>'/api/studio/tasks/'+encodeURIComponent(result.cleanup_task);
 async function stopCleanup(result,button,report){button.disabled=true;report('正在停止清理…');try{await request(cleanupUrl(result)+'/control',{action:'cancel'});}catch(error){button.disabled=false;report(error.message);}}
 function renderProgress(bar,task){if(task.total){bar.max=task.total;bar.value=task.done;}else{bar.removeAttribute('value');}}
 async function waitCleanup(result,progress,watch=()=>true){if(!result.cleanup_task)return;while(watch()){const response=await fetch(cleanupUrl(result),{cache:'no-store'}),task=await response.json();if(!response.ok)throw Error('清理状态暂不可读，可在我的任务中查看');if(!watch())return;progress(task.message||'正在清理作品的本地缓存…',task);if(['queued','running','paused','cancelling'].includes(task.state)){await new Promise(resolve=>setTimeout(resolve,450));continue;}if(task.state!=='completed')throw Error(task.result?.message||task.message||'部分缓存未清理完成，可重试');return task.result;}}
 window.WorkDeletion={single,waitCleanup,stopCleanup,renderProgress};
})();
