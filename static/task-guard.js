(() => {
 'use strict';
 const wire=window.fetch.bind(window),active=t=>['queued','running','paused','cancelling'].includes(t?.state),esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const stateNames={queued:'等待中',running:'正在执行',paused:'已暂停',cancelling:'正在取消'};
 const parent=document.getElementById('studio-dialog');let tracked=null,revision=0,prompting=false,closing=false;const pending=new Map(),dialogTasks=new WeakMap();
 const prompt=document.createElement('dialog');prompt.id='task-conflict-dialog';prompt.className='workflow-dialog task-conflict-dialog';document.body.append(prompt);
 if(parent){const body=document.getElementById('studio-dialog-body');if(body)new MutationObserver(()=>{revision++;tracked=null;}).observe(body,{childList:true});parent.addEventListener('close',()=>{tracked=null;revision++;});}
 async function json(path,options={}){const r=await wire(path,{cache:'no-store',...options}),d=await r.json();if(!r.ok)throw Error(typeof d.detail==='string'?d.detail:d.detail?.message||'任务操作失败');return d;}
 const list=async()=> (await json('/api/studio/task-conflicts')).items;
 const key=t=>t.engine+':'+t.id;
 function cards(tasks){return tasks.map(t=>`<article class="task-conflict-card"><header><strong>${esc(t.name||t.kind||'资料任务')}</strong><span>${esc(stateNames[t.state]||t.state)}</span></header><p>${esc((t.actors||[]).map(a=>a.name).join('、')||'全局资料任务')}</p><p class="studio-note">${esc(t.message||'等待处理')}${t.total?' · '+esc(t.done||0)+' / '+esc(t.total):''}</p></article>`).join('');}
 function choose(tasks,closeOnly=false){
  if(prompting)return Promise.resolve('back');prompting=true;
  return new Promise(resolve=>{
   prompt.innerHTML=`<header class="task-conflict-heading"><h2>${closeOnly?'任务仍在执行':'已有任务正在执行'}</h2><button type="button" class="icon-btn" data-task-prompt-back aria-label="返回">×</button></header><p class="studio-note">${closeOnly?'关闭进度窗口不会自动停止后台任务。请选择取消任务，或仅收起窗口。':'以下任务尚未结束。是否取消这些任务，等待停止后再执行刚才的操作？'}</p><div class="task-conflict-list">${cards(tasks)}</div><p class="studio-note">已完成保存的资料和缓存会保留；在途请求及当前写入需安全结束。</p><div class="studio-modal-actions"><button type="button" class="btn-secondary" data-task-prompt-back>${closeOnly?'返回任务':'保留任务，返回'}</button>${closeOnly?'<button type="button" class="btn-secondary" data-task-hide>仅收起，后台继续</button>':''}<button type="button" class="btn-primary" data-task-stop>${closeOnly?'取消任务并关闭':'取消旧任务并继续'}</button></div>`;
   let settled=false;
   const finish=value=>{if(settled)return;settled=true;prompting=false;prompt.oncancel=null;prompt.onclose=null;if(prompt.open)prompt.close();resolve(value);};
   prompt.querySelectorAll('[data-task-prompt-back]').forEach(b=>b.onclick=()=>finish('back'));
   prompt.querySelector('[data-task-hide]')?.addEventListener('click',()=>finish('hide'));
   prompt.querySelector('[data-task-stop]').onclick=()=>finish('cancel');
   prompt.oncancel=e=>{e.preventDefault();finish('back');};prompt.onclose=()=>finish('back');prompt.showModal();
  });
 }
 async function cancelTasks(tasks){
  for(const t of tasks){
   try{await json('/api/studio/tasks/'+encodeURIComponent(t.id)+'/control?engine='+encodeURIComponent(t.engine||'managed'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'cancel'})});}
   catch(error){const remaining=await list();if(remaining.some(v=>key(v)===key(t)))throw error;}
  }
 }
 async function waitStopped(tasks,signal){
  const ids=new Set(tasks.map(key));prompting=true;
  prompt.innerHTML='<header class="task-conflict-heading"><h2>正在安全取消旧任务</h2></header><p class="studio-note">旧任务完全停止后才会启动新任务。等待期间可以返回；已发出的取消请求会继续生效。</p><div class="task-conflict-list"></div><p role="status" class="studio-note" data-task-wait-status></p><div class="studio-modal-actions"><button type="button" class="btn-secondary" data-task-wait-back>返回，暂不启动新任务</button></div>';
  let leave=false;prompt.querySelector('[data-task-wait-back]').onclick=()=>{leave=true;};prompt.oncancel=e=>{e.preventDefault();leave=true;};prompt.showModal();
  try{
   const started=Date.now();
   while(!leave){if(signal?.aborted)throw new DOMException('已取消请求','AbortError');const remaining=(await list()).filter(t=>ids.has(key(t)));if(!remaining.length)return true;prompt.querySelector('.task-conflict-list').innerHTML=cards(remaining);prompt.querySelector('[data-task-wait-status]').textContent='仍有 '+remaining.length+' 个任务正在停止，已等待 '+Math.floor((Date.now()-started)/1000)+' 秒。';await new Promise(r=>setTimeout(r,600));}
   return false;
  }finally{prompting=false;prompt.oncancel=null;if(prompt.open)prompt.close();}
 }
 async function resolve(tasks,signal){if(await choose(tasks)!=='cancel')return false;await cancelTasks(tasks);return await waitStopped(tasks,signal);}
 function isStart(path,method,body){
  if(method!=='POST')return false;
  if(/^\/api\/studio\/tasks\/[^/]+\/control$/.test(path)){try{return JSON.parse(body||'{}').action==='retry';}catch{return false;}}
  return /^\/api\/studio\/(?:actors\/\d+\/(?:sync-works|repair-covers|catalog-scan|catalog-import|catalog-lookup|catalog-tags|portrait-candidates|online-works|online)|work-lookup|actor-collect|actor-search|actor-preview|actor-avatars|enrich|backups|private-source\/update|local-storage\/fill|works\/[^/]+\/(?:refresh|refresh-metadata|cover\/refresh|refresh-cover|enrich)|(?:sources|metadata-sources)\/[^/]+\/test|source-check|health\/(?:scan|links)|bilingual\/sync|quality\/(?:enrich|scan)|link-check|metadata-sources\/check|public-sources\/check-add|followed\/check|work-lookup\/[^/]+\/actors\/[^/]+\/works)$/.test(path)||/^\/api\/metadata\/tasks$/.test(path);
 }
 const declined=()=>new Response(JSON.stringify({detail:'已保留原任务，未执行新操作。'}),{status:409,headers:{'Content-Type':'application/json'}});
 async function observe(response,request,version){
  if(!/\/tasks\/[^/]+$/.test(new URL(request.url).pathname)||!parent?.open)return response;
  try{const d=await response.clone().json();if(d.id&&d.state&&/\/tasks\/[^/]+$/.test(new URL(request.url).pathname)&&parent?.open&&version===revision){if(active(d))tracked={id:d.id,engine:new URL(request.url).searchParams.get('engine')||'managed'};else if(tracked?.id===d.id)tracked=null;}}catch{}
  return response;
 }
 window.fetch=async function(input,init){
  const url=new URL(input instanceof Request?input.url:String(input),location.href),method=(init?.method||(input instanceof Request?input.method:'GET')).toUpperCase();
  if(url.origin!==location.origin||!url.pathname.startsWith('/api/'))return wire(input,init);
  const req=input instanceof Request?new Request(input,init):new Request(url.href,init);
  const body=method==='POST'&&url.pathname.endsWith('/control')?await req.clone().text():'';
  const start=isStart(url.pathname,method,body);
  async function execute(){
   if(start){const tasks=await list();if(tasks.length&&!await resolve(tasks,req.signal))return declined();}
   if(req.signal.aborted)throw new DOMException('已取消请求','AbortError');
   await Promise.resolve();const version=revision;
   let response=await wire(req.clone());
   if(response.status===409){let detail;try{detail=(await response.clone().json()).detail;}catch{}if(detail?.code==='task_conflict'&&detail.tasks?.length){if(!await resolve(detail.tasks,req.signal))return declined();if(req.signal.aborted)throw new DOMException('已取消请求','AbortError');response=await wire(req.clone());}}
   return observe(response,req,version);
  }
  if(!start)return execute();
  const signature=url.href+'\n'+await req.clone().text();
  if(pending.has(signature))return (await pending.get(signature)).clone();
  const result=execute();pending.set(signature,result);
  try{return (await result).clone();}finally{pending.delete(signature);}
 };
 async function closeTask(event,owner=parent){
  const current=owner===parent?tracked:dialogTasks.get(owner);
  if(closing||!current||!owner?.open)return;
  event.preventDefault();event.stopImmediatePropagation();closing=true;
  try{const tasks=(await list()).filter(t=>t.id===current.id&&t.engine===current.engine);if(!tasks.length){owner.close();return;}const choice=await choose(tasks,true);if(choice==='hide')owner.close();else if(choice==='cancel'){await cancelTasks(tasks);owner.close();}}
  catch(error){const status=document.getElementById('studio-dialog-status');if(status)status.textContent=error.message;}finally{closing=false;}
 }
 function track(owner,task){if(!owner)return;dialogTasks.set(owner,{id:task.id,engine:task.engine||'managed'});if(!owner.dataset.taskGuardBound){owner.dataset.taskGuardBound='true';owner.addEventListener('cancel',e=>closeTask(e,owner),true);owner.addEventListener('close',()=>dialogTasks.delete(owner));}}
 document.addEventListener('click',e=>{if(e.target.closest('#studio-dialog-close'))closeTask(e);else if(e.target.closest('.quality-close'))closeTask(e,e.target.closest('dialog'));},true);
 parent?.addEventListener('cancel',closeTask,true);
 window.TaskGuard={list,resolve,track};
})();
