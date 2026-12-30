(() => {
 'use strict';
 const $=id=>document.getElementById(id),esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 let generation=0,actorTimer,tagTimer;
 async function api(url,data){const r=await fetch(url,{cache:'no-store',...(data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})});const d=await r.json();if(!r.ok)throw Error(typeof d.detail==='string'?d.detail:'请求未完成');return d;}
 function modal(title,html){$('studio-dialog-title').textContent=title;$('studio-dialog-body').innerHTML=html;$('studio-dialog-status').textContent='';if(!$('studio-dialog').open)$('studio-dialog').showModal();}
 function status(text){$('studio-dialog-status').textContent=text;}
 async function guard(fn){try{await fn();}catch(e){status(e.message);}}
 async function open({actor_id=null,code='',returnToTheater=false}={}){
  const token=++generation;let preview=null,lookupSequence=0;
  modal('添加作品',`<form id="add-work-lookup" class="studio-toolbar"><label class="video-label studio-grow">作品番号<input class="field" name="code" value="${esc(code)}" placeholder="例如 SSIS-001" required autocomplete="off"></label><label class="video-label">查询策略<select name="query_mode" class="field"><option value="">默认策略</option><option value="smart">智能补全</option><option value="quick">快速查询</option></select></label><button class="btn-primary">查询作品</button></form><div id="add-work-trace"></div><div id="add-work-result"></div><form id="add-work-save"><div class="studio-form-grid"><label>查找归属演员<input class="field" id="work-owner-search" placeholder="输入姓名或别名筛选已有演员"></label><label>归属演员<select class="field" id="work-owner"><option value="">选择已有演员</option></select></label></div><details class="studio-details" id="work-new-actor" hidden><summary>演员不存在？在此新建</summary><label class="video-label">新演员公开艺名<input id="work-new-actor-name" class="field" maxlength="100"></label><label class="video-confirm"><input id="work-new-independent" type="checkbox">若与现有演员同名，确认是另一位独立演员</label><p class="studio-note">填写新演员姓名后将创建该演员；请先核对已有演员，避免重复。</p></details><p class="studio-note">只添加这一部作品；演员不存在时请先在演员中心按姓名或作品识别演员。</p><button class="btn-primary" id="add-work-confirm" disabled>确认添加到演员作品列表</button></form>`);
  const select=$('work-owner');const choose=document.createElement('button');choose.className='btn-secondary';choose.type='button';choose.id='work-choose-catalog';choose.textContent='按标签 / 番号选择作品添加';choose.onclick=()=>guard(async()=>{const id=actor_id||Number(select.value);if(!id)throw Error('请先选择归属演员，再浏览该演员的作品目录');await window.ActorWorkspaceUI.chooseWorks(id);});$('add-work-lookup').before(choose);
  $('add-work-lookup').elements.code.oninput=()=>{lookupSequence++;preview=null;$('add-work-confirm').disabled=true;$('add-work-result').innerHTML='';status('番号已变化，请重新查询作品');};
  async function owners(query=''){
   const selected=select.value;const d=await api('/api/studio/actors?page_size=100&q='+encodeURIComponent(query));if(token!==generation)return;
   if(actor_id&&!d.items.some(a=>a.id===actor_id)){const a=await api('/api/studio/actors/'+actor_id);if(!a.deleted_at)d.items.unshift(a);}
   if(token!==generation)return;select.innerHTML='<option value="">选择已有演员</option>'+d.items.map(a=>`<option value="${a.id}">${esc(a.display_name||a.name_zh||a.name)} · ${a.work_count} 部</option>`).join('');select.value=selected||String(actor_id||'');
  }
  $('work-owner-search').oninput=e=>{clearTimeout(actorTimer);actorTimer=setTimeout(()=>guard(()=>owners(e.target.value)),250);};
  select.onchange=()=>{if(select.value)$('work-new-actor-name').value='';};
  $('work-new-actor-name').oninput=e=>{if(e.target.value.trim())select.value='';};
  $('add-work-lookup').onsubmit=e=>{e.preventDefault();guard(async()=>{
   const button=e.currentTarget.querySelector('button'),lookupToken=++lookupSequence;button.disabled=true;preview=null;$('add-work-confirm').disabled=true;status('正在通过三级路由查询作品…');
   try{
    const task=await api('/api/studio/work-lookup',{code:e.currentTarget.elements.code.value,mode:'code',allow_local:true,query_mode:e.currentTarget.elements.query_mode.value||null});
    while(token===generation&&lookupToken===lookupSequence&&$('studio-dialog').open){
     const t=await api('/api/studio/tasks/'+encodeURIComponent(task.id));if(token!==generation||lookupToken!==lookupSequence)return;status(t.message||'正在查询作品…');$('add-work-trace').innerHTML=window.QualityWorkflow?.activity(t)||'';
     if(['failed','cancelled','interrupted'].includes(t.state))throw Error(t.message||'作品查询失败');
     if(t.state==='completed'){
      const p=t.result;if(!p?.found)throw Error(p?.message||'没有取得可靠作品资料，请检查数据源连接或授权');preview=p;
      $('add-work-result').innerHTML=`<section class="studio-panel work-add-preview" data-work-motion>${p.cover_url?`<span data-work-art><img src="/api/studio/work-lookup/${encodeURIComponent(p.id)}/image" alt="作品封面" onerror="this.parentElement.hidden=true"></span>`:''}<div><strong data-motion-code>${esc(p.code)}</strong><h2 data-motion-title>${esc(p.title||p.code)}</h2><p>${esc(p.release_date||'发行日期未提供')} · ${esc(p.studio||'制作商未提供')}</p><p>来源演员：${esc((p.actors||[]).map(a=>a.name).join(' / ')||'未提供，请自行核对归属')}</p><p class="studio-note">${p.local_fallback?'使用本地已存资料；在线来源未验证成功':'来源：'+esc((p.sources||[]).map(s=>s.id).join(' → '))}</p></div></section>`;
      if(!actor_id&&!select.value&&!$('work-new-actor-name').value.trim()&&p.actors?.length===1){
       const credit=p.actors[0];
       if(credit.actor_id&&!credit.needs_choice){if(![...select.options].some(o=>o.value===String(credit.actor_id)))select.add(new Option(credit.name,String(credit.actor_id)));select.value=String(credit.actor_id);}
       
      }
      $('add-work-confirm').disabled=false;status('请核对作品及归属演员，再确认添加。');break;
     }
     await new Promise(r=>setTimeout(r,500));
    }
   }finally{button.disabled=false;}
  });};
  $('add-work-save').onsubmit=e=>{e.preventDefault();guard(async()=>{
    if(!preview)throw Error('请先查询作品');const button=$('add-work-confirm');button.disabled=true;status('正在保存作品元数据与封面，请稍候…');
   try{const r=await api('/api/studio/works/add',{preview_id:preview.id,actor_id:Number(select.value)||null,actor_name:$('work-new-actor-name').value.trim(),create_new:false,confirmed:true});
    $('studio-dialog').close();
    if(returnToTheater){location.href='/center/epoch/theater';return;}
    location.href=location.pathname.startsWith('/center/actors')?'/center/actors/'+r.actor_id:'/center/works?code='+encodeURIComponent(r.code);
   }finally{button.disabled=false;}
  });};
   if(actor_id){select.disabled=true;$('work-owner-search').closest('label').hidden=true;}
   await guard(()=>owners());
 }
 function deleteWorks({actor_id=null,actor_name=''}={}){
  const token=++generation;let selected=new Set();const returnUrl=actor_id?'/center/actors/'+actor_id:'/center/works',returnLabel=actor_id?'返回演员档案':'返回作品管理';const readCriteria=()=>({kind:form.elements.kind.value,mode:form.elements.mode.value,tags:[...selected],prefixes:[...form.elements.prefixes.selectedOptions].map(o=>o.value),...(actor_id?{actor_id}:{})});
  modal(actor_id?'删除演员作品 · '+actor_name:'批量删除作品',`<p class="studio-alert">${actor_id?'仅从「'+esc(actor_name)+'」已添加的作品中筛选。若命中作品也关联其他演员，该作品及其他演员的关联也会一起删除。':'作用于全部演员的作品库。'}删除作品资料、收藏评分、观看记录及演员关联；清理独占封面、剧照和应用缓存；保留演员档案和原始视频。</p><form id="work-delete-filter" class="refine-panel delete-filter"><details class="refine-section" open><summary class="refine-section-heading"><strong>删除方式</strong></summary><div class="refine-section-fields"><label>删除方式<select class="field" name="kind"><option value="tags">按标签删除</option><option value="prefix">按番号前缀选择删除</option></select></label><label id="delete-mode-label">标签规则<select class="field" name="mode"><option value="include">包含删除：删除带任一选中标签的作品</option><option value="exclude">排除删除：保留带任一选中标签的作品，删除其余作品</option></select></label></div></details><details class="refine-section" id="work-delete-tags"><summary class="refine-section-heading"><strong>作品标签</strong></summary><div class="refine-section-fields"><label>选择标签<select class="field" id="delete-tag-select" multiple disabled></select></label><p class="studio-note" id="delete-selected-tags">展开后读取标签</p></div></details><details class="refine-section" id="work-delete-prefix" hidden><summary class="refine-section-heading"><strong>番号前缀</strong></summary><div class="refine-section-fields"><label class="video-label">番号前缀（自动汇总，可多选）<select class="field" name="prefixes" multiple size="8"><option disabled>正在统计当前范围的番号…</option></select></label></div></details><div class="refine-footer"><button class="btn-secondary">预览删除范围</button></div></form><div id="work-delete-preview"></div>`);
  const form=$('work-delete-filter');
  function invalidate(){$('work-delete-preview').innerHTML='';}
  form.elements.kind.onchange=()=>{$('work-delete-tags').hidden=form.elements.kind.value!=='tags';$('delete-mode-label').hidden=form.elements.kind.value!=='tags';$('work-delete-prefix').hidden=form.elements.kind.value!=='prefix';invalidate();};
  form.elements.mode.onchange=invalidate;form.elements.prefixes.onchange=invalidate;
  let loadedTags=false,loadingTags=false;
  async function tags(){
   if(loadedTags||loadingTags)return;
   loadingTags=true;$('delete-selected-tags').textContent='正在读取本地标签…';
   try{
    const rows=new Map();
    for(let page=1;;page++){
     const d=await api('/api/studio/tags?page_size=100&page='+page);if(token!==generation)return;
     for(const item of d.items)rows.set(item.name,item);
     if(!d.items.length||page*100>=d.total)break;
    }
    const select=$('delete-tag-select');select.disabled=false;
    select.innerHTML=[...rows.values()].map(t=>`<option value="${esc(t.name)}">${esc(t.label||t.name)}${t.label&&t.label!==t.name?' / '+esc(t.name):''} (${t.count})</option>`).join('');
    window.FilterPanels?.choices(select,'作品标签');$('delete-selected-tags').textContent=rows.size?'尚未选择标签':'暂无标签';loadedTags=true;
   }finally{loadingTags=false;}
  }
  $('work-delete-tags').addEventListener('toggle',()=>{if($('work-delete-tags')?.open)guard(()=>tags());});
   $('delete-tag-select').onchange=e=>{selected=new Set([...e.target.selectedOptions].map(o=>o.value));$('delete-selected-tags').textContent=selected.size?'已选：'+[...selected].join('、'):'尚未选择标签';invalidate();};
  form.onsubmit=e=>{e.preventDefault();guard(async()=>{
   const values=readCriteria(),criteria=JSON.stringify(values);
   const p=await api('/api/studio/works/delete-preview',values);
    if(token!==generation||!$('studio-dialog').open)return;
   if(criteria!==JSON.stringify(readCriteria()))throw Error('条件已变化，请重新预览');
   $('work-delete-preview').innerHTML=`<section class="studio-panel"><h2>将删除 ${p.count} 部作品</h2><p class="studio-note">${esc(p.scope)} · 涉及 ${p.actor_count} 位演员</p>${p.shared_count?'<p class="studio-alert">其中 '+p.shared_count+' 部为多位演员共享作品，确认后会从所有关联演员的列表中删除。</p>':''}<div class="studio-code-list">${p.sample.map(w=>esc(w.code)+' · '+esc(w.title)).join('<br>')||'没有命中作品'}${p.sample_truncated?'<br>以上仅展示前 50 部，实际删除数量以总数为准。':''}</div>${p.count?'<label class="video-confirm"><input id="work-delete-ack" type="checkbox">我已核对删除规则和总数，确认永久删除上述范围的作品资料</label><button class="btn-danger" id="work-delete-apply" disabled>确认删除 '+p.count+' 部作品</button>':''}</section>`;status('预览有效期为 10 分钟；作品或关联变化后需要重新预览。');
   if(!p.count)return;$('work-delete-ack').onchange=e=>$('work-delete-apply').disabled=!e.target.checked;
   $('work-delete-apply').onclick=()=>guard(async()=>{
    if(criteria!==JSON.stringify(readCriteria()))throw Error('条件已变化，请重新预览');
    const button=$('work-delete-apply');button.disabled=true;status('正在删除作品资料…');
    let r;
    try{r=await api('/api/studio/works/delete-preview/'+p.id+'/apply',{confirmed:true});}catch(e){button.disabled=false;throw e;}
    if(token!==generation||!$('studio-dialog').open){location.href=returnUrl;return;}
    modal('作品已移除',`<section class="delete-completion"><p>已从资料库删除 ${r.deleted} 部作品。</p><progress id="delete-progress" aria-label="作品缓存清理进度"></progress><div class="studio-task-actions"><button type="button" class="btn-secondary" id="delete-stop-cleanup">停止清理</button><button class="btn-primary" id="delete-finished">${returnLabel}</button></div></section>`);
    const stop=$('delete-stop-cleanup'),bar=$('delete-progress');stop.onclick=()=>window.WorkDeletion.stopCleanup(r,stop,status);
    $('delete-finished').onclick=()=>location.href=returnUrl;
    $('studio-dialog').addEventListener('close',()=>location.href=returnUrl,{once:true});
    const watching=()=>!!$('studio-dialog').open&&!!$('delete-finished');
    try{await window.WorkDeletion.waitCleanup(r,(message,task)=>{status(message);window.WorkDeletion.renderProgress(bar,task);},watching);if(watching())status('已清理作品的独占缓存。');}
    catch(error){if(watching())status(error.message);}finally{stop.hidden=true;}
   });
  });};
  guard(async()=>{const d=await api('/api/studio/works/delete-options'+(actor_id?'?actor_id='+actor_id:''));if(token!==generation)return;form.elements.prefixes.innerHTML=d.prefixes.map(p=>`<option value="${esc(p.name)}">${esc(p.name)} (${p.count} 部)</option>`).join('');if(!d.prefixes.length)form.elements.prefixes.innerHTML='<option disabled>当前范围没有可删除作品</option>';window.FilterPanels?.choices(form.elements.prefixes,'番号前缀');});
 }
 $('studio-dialog').addEventListener('close',()=>{generation++;clearTimeout(actorTimer);clearTimeout(tagTimer);});
 document.addEventListener('click',e=>{const add=e.target.closest('[data-add-work]'),del=e.target.closest('[data-delete-works]');if(add){e.preventDefault();open({actor_id:Number(add.dataset.actorId)||null});}if(del){e.preventDefault();deleteWorks();}});
 window.WorkManager={open,deleteWorks};
})();
