'use strict';
let flowBusy = false, imageSiteToken = '', numberCache = '';
const actionLabels = {details:'一键补齐缺失详情',quick:'刷新最新作品',deep:'全量深度同步',all:'检查新作',translate:'补全中日文',images:'缓存封面',manage:'管理名字与分组',rename:'自定义名字',groups:'设置分组',delete:'删除女优',profile:'绑定主页'};
function flowStatus(text) {$('flow-status').hidden = !text; $('flow-status').textContent = text;}
async function flowAction(action) {
  if (flowBusy) {toast('请先完成或取消当前确认步骤'); return;}
  flowBusy = true; window.confirmationFlowBusy=true; setBusy(state.busy);
  try {await action();} finally {flowBusy = false; window.confirmationFlowBusy=false; setBusy(state.busy); flowStatus('');}
}
function modalChoice(id,submitId,prepare,submit) {
  const dialog=$(id); if (dialog.open) return Promise.reject(new Error('请先完成当前对话框'));
  return new Promise(resolve => {
    let result=null;
    dialog.addEventListener('close',() => {if (result===null) toast('已取消，未进入下一步'); resolve(result);},{once:true});
    prepare();
    $(submitId).onclick=async () => {
      if ($(submitId).disabled) return;
      $(submitId).disabled=true;
      try {const value=await submit(); if (value!==undefined) {result=value; dialog.close();}}
      catch(error) {toast(error.message); dialog.querySelector('[role=alert]')?.replaceChildren(document.createTextNode(error.message));}
      finally {$(submitId).disabled=false; dialog.dispatchEvent(new Event('change'));}
    };
    dialog.showModal();
  });
}
document.querySelectorAll('[data-flow-close]').forEach(button => button.addEventListener('click',() => $(button.dataset.flowClose).close()));
async function confirmSourceSites(source='') {
  const sites=await api('/api/workflow/sites'+(source?'?source='+encodeURIComponent(source):''));
  if(state.settings?.auto_confirm_rules){const result=await api('/api/workflow/sites/confirm',{method:'POST',body:JSON.stringify({sources:sites.map(s=>s.source),confirmed:true,fingerprint:sites[0].fingerprint})});imageSiteToken=result.site_token;return result.site_token;}
  return modalChoice('site-confirm-dialog','site-confirm-submit',() => {
    $('site-confirm-error').textContent='';
    $('site-confirm-list').innerHTML=sites.map(site => `<label class="workflow-check"><input type="checkbox" value="${esc(site.source)}"><span><strong>${esc(names[site.source])}</strong><br><span class="workflow-url">${esc(site.url)}</span><br><small>${site.recognized?'已知 AV 资料站域名':'自定义地址，尚未核实站点类型，请先自行核实'}</small><br>我确认此地址为 AV 作品资料网站，并同意本轮访问</span></label>`).join('');
    const update=() => {$('site-confirm-submit').disabled=![...$('site-confirm-list').querySelectorAll('input')].every(input => input.checked);};
    $('site-confirm-dialog').onchange=update; update();
  },async () => {
    const selected=[...$('site-confirm-list').querySelectorAll('input:checked')].map(input => input.value);
    if (selected.length!==sites.length) throw new Error('请确认每一个目标网站');
    const result=await api('/api/workflow/sites/confirm',{method:'POST',body:JSON.stringify({sources:selected,confirmed:true,fingerprint:sites[0].fingerprint})});
    imageSiteToken=result.site_token; return result.site_token;
  });
}
async function selectOperationActors(action,defaults=[]) {
  await summary();
  if (!state.actors.length) {toast('请先搜索并确认女优'); return null;}
  return modalChoice('actor-choice-dialog','actor-choice-submit',() => {
    $('actor-choice-title').textContent='选择女优 · '+actionLabels[action];
    $('actor-choice-list').innerHTML=state.actors.map(item => `<label class="workflow-check"><input type="checkbox" value="${item.id}" ${defaults.includes(item.id)?'checked':''}><span><strong>${esc(item.display_name)}</strong><br><small>${esc(item.name_ja || item.name)} · ${item.work_count} 部</small></span></label>`).join('');
    const update=() => {
      const ids=[...$('actor-choice-list').querySelectorAll('input:checked')].map(input=>Number(input.value));
      $('actor-choice-count').textContent=`已选 ${ids.length} / ${state.actors.length} 位`;
      $('actor-choice-summary').textContent='操作对象：'+state.actors.filter(item=>ids.includes(item.id)).map(item=>item.display_name).join('、');
      $('actor-choice-submit').disabled=!ids.length;
    };
    $('actor-choice-dialog').onchange=update;
    $('actor-choice-all').onclick=() => {$('actor-choice-list').querySelectorAll('input').forEach(input=>{input.checked=true;}); update();};
    $('actor-choice-none').onclick=() => {$('actor-choice-list').querySelectorAll('input').forEach(input=>{input.checked=false;}); update();};
    update();
  },async () => {
    const ids=[...$('actor-choice-list').querySelectorAll('input:checked')].map(input=>Number(input.value));
    if (!ids.length) throw new Error('至少选择一位女优');
    return ids;
  });
}
async function previewIdentity(identity,siteToken,index=1,total=1,sync=true) {
  flowStatus(`第 2 步 · 获取 ${identity.name} 的单体作品示例（${index}/${total}），尚未开始收集`);
  const result=await api('/api/workflow/preview',{method:'POST',timeoutMs:120000,body:JSON.stringify({...identity,site_token:siteToken})});
  flowStatus('第 2 步 · 待你确认女优身份，尚未开始收集');
  return modalChoice('identity-dialog','identity-submit',() => {
    $('identity-summary').textContent=`搜索：${identity.name}${identity.name_ja?' / '+identity.name_ja:''} · ${index}/${total}。可选择一个或多个资料源主页，逐项核对原站标为单体作品的示例；只收集你选中并确认的主页。`;
    $('identity-checked').checked=false;
    $('identity-submit').textContent=index<total?'确认该女优，继续核对下一位':sync?'确认并开始收集所选女优':'确认身份，仅保存档案';
    $('identity-candidates').innerHTML=result.candidates.map(candidate => `<section class="workflow-panel"><label class="workflow-check"><input type="checkbox" name="identity-candidate" value="${candidate.id}"><span><strong>${esc(candidate.profile.name)}</strong> · ${esc(names[candidate.profile.source])}<br><a class="workflow-url" href="${esc(safeURL(candidate.profile.url))}" target="_blank" rel="noopener noreferrer">${esc(candidate.profile.url)}</a></span></label><div class="preview-grid">${candidate.examples.map(work => {
      const params=new URLSearchParams({candidate_id:candidate.id,code:work.code,site_token:siteToken});
      return `<article>${!state.imagesHidden && state.settings?.download_images?`<img src="/api/workflow/previews/${result.id}/image?${esc(params)}" alt="${esc(work.code)} 示例封面" loading="lazy">`:''}<strong>${esc(work.code)}</strong><p>${esc(work.title)}</p><small>${esc(work.release_date)} · 单体作品（原站分类）</small><a href="${esc(safeURL(work.detail_url))}" target="_blank" rel="noopener noreferrer">核对资料页 ↗</a></article>`;
    }).join('')}</div></section>`).join('') || '<p class="workflow-panel">没有可验证的单体作品示例。请取消，换用原站姓名、资料源或绑定主页后重试。</p>';
    $('identity-errors').textContent=result.errors.join('；');
    const update=() => {const selected=[...$('identity-candidates').querySelectorAll('input:checked')]; $('identity-submit').disabled=!$('identity-checked').checked || !selected.length; $('identity-selected').textContent=`已选 ${selected.length} 个主页：`+selected.map(input=>{const item=result.candidates.find(item=>item.id===input.value);return names[item.profile.source]+' / '+item.profile.name;}).join('、');};
    $('identity-dialog').onchange=update; update();
  },async () => {
    const selected=[...$('identity-candidates').querySelectorAll('input:checked')];
    if (!selected.length || !$('identity-checked').checked) throw new Error('请核对示例并确认目标女优');
    return selected.map(input=>({preview_id:result.id,candidate_id:input.value,confirmed:true}));
  });
}
async function collectConfirmed(identities,siteToken,sync=true,mode='quick') {
  flowStatus(sync?'第 3 步 · 已确认身份，开始收集所选女优的作品':'第 3 步 · 已确认身份，仅保存档案与主页，不收集作品');
  const result=await api('/api/workflow/collect',{method:'POST',body:JSON.stringify({identities,site_token:siteToken,sync,mode})});
  await summary(); await selectActor(result.actors[0].id);
  if (result.job) {state.batchId=result.job.id; renderJob(result.job); await pollJob(result.job.id);}
  else toast(`已确认并保存 ${result.actors.length} 位女优档案，尚未开始收集作品`);
}
async function workflowCollectLookup(result,keys,sync) {
  return flowAction(async()=>{
    if (state.busy) {toast('请等待当前任务结束后再确认收录或收集'); return;}
    const selected=result.actors.filter(item=>keys.includes(item.key)),proofs=[];
    const selectedSources=[...new Set(selected.flatMap(item=>item.profiles.map(profile=>profile.source)))];
    await saveConnection(); const token=await confirmSourceSites(mode(selectedSources)); if (!token) return;
    for (const [index,item] of selected.entries()) {
      const proof=await previewIdentity({name:item.name_zh||item.name_ja,name_zh:item.name_zh||'',name_ja:item.name_ja||'',aliases:[],lookup_id:result.id,actor_key:item.key},token,index+1,selected.length,sync);
      if (!proof) {toast('已取消，所选女优均未收录或开始收集'); return;}
      proofs.push(...proof);
    }
    await collectConfirmed(proofs,token,sync);
  });
}
chooseActor=async function(candidate) {
  const name=candidate?.name_zh || candidate?.name_ja || $('actor-name').value.trim();
  if (!name) return;
  hideSuggestions();
  location.assign(candidate?.actor_id?'/center/actors/'+candidate.actor_id:'/center/actors?online=actor&q='+encodeURIComponent(name));
};
async function confirmActorsForCollection(actors,token,mode) {
    const proofs=[];
    for (const [index,item] of actors.entries()) {
      const proof=await previewIdentity({name:item.name,name_zh:item.name_zh || '',name_ja:item.name_ja || '',aliases:[],actor_id:item.id},token,index+1,actors.length);
      if (!proof) {toast('已取消，本轮所选女优均未开始全库收集'); return;}
      proofs.push(...proof);
    }
    await collectConfirmed(proofs,token,true,mode);
}
async function batchManagement(action,ids) {
  const actors=state.actors.filter(item=>ids.includes(item.id)), operation=action==='profile'?'profiles':action==='delete'?'delete':'manage';
  return modalChoice('batch-dialog','batch-submit',() => {
    $('batch-title').textContent=actionLabels[action];
    $('batch-summary').textContent=`将对 ${actors.length} 位女优执行「${actionLabels[action]}」：${actors.map(item=>item.display_name).join('、')}`;
    $('batch-error').textContent=''; $('batch-delete-confirm').checked=false; $('batch-delete-check').hidden=operation!=='delete';
    $('batch-rows').innerHTML=actors.map(item => `<section class="workflow-panel" data-batch-actor="${item.id}"><strong>${esc(item.display_name)}</strong><p class="workflow-note">${esc(item.name_ja || item.name)}</p>${operation==='delete'?'<p>移至回收站，资料保留，可恢复。</p>':operation==='profiles'?['javbus','javdb'].map(source=>`<label>${names[source]} 主页（留空保留已有绑定）<input class="field" type="url" data-batch-source="${source}" placeholder="${esc(state.settings[source+'_base_url'])}/…"></label>`).join(''):`<label>自定义名字<input class="field" data-batch-name maxlength="100" value="${esc(item.custom_name)}" placeholder="留空使用原姓名"></label><p>所属分组（保留各女优原有选择，可分别修改）</p><div class="workflow-row">${state.groups.map(group=>`<label><input type="checkbox" data-batch-group="${group.id}" ${item.groups.some(g=>g.id===group.id)?'checked':''}>${esc(group.name)}</label>`).join('') || '<small>暂无分组，可在左栏「管理」中新建。</small>'}</div>`}</section>`).join('');
    const update=()=>{$('batch-submit').disabled=operation==='delete'&&!$('batch-delete-confirm').checked;};
    $('batch-dialog').onchange=update; $('batch-submit').textContent=operation==='delete'?`确认删除 ${actors.length} 位`:`保存 ${actors.length} 位的设置`; update();
  },async () => {
    const changes=[...$('batch-rows').querySelectorAll('[data-batch-actor]')].map(row=>({actor_id:Number(row.dataset.batchActor),
      ...(operation==='manage'?{custom_name:row.querySelector('[data-batch-name]').value.trim(),group_ids:[...row.querySelectorAll('[data-batch-group]:checked')].map(input=>Number(input.dataset.batchGroup))}:{}),
      profiles:[...row.querySelectorAll('[data-batch-source]')].filter(input=>input.value.trim()).map(input=>({source:input.dataset.batchSource,url:input.value.trim()}))}));
    if (operation==='delete'&&!$('batch-delete-confirm').checked) throw new Error('请确认删除名单');
    const result=await api('/api/actors/batch',{method:'POST',body:JSON.stringify({operation,changes,confirmed:true})});
    await summary(); await loadTerms(); await loadWorks(); toast(`已对 ${result.count} 位女优完成操作`); return result;
  });
}
async function requestActorOperation(action,defaults) {
  if(window.parent!==window&&window.parent.ActorAdd&&action==='profile'){window.parent.ActorAdd.open(actor()?.name_ja||actor()?.display_name||'','actor');return;}
  if(window.parent!==window&&window.parent.LibraryActors?.syncWorks&&['quick','deep','all','details','images'].includes(action)){
    const target=(defaults||[])[0]||state.actorId;if(!target){toast('请先选择演员');return;}
    return action==='images'?window.parent.LibraryActors.repairCovers(Number(target)):window.parent.LibraryActors.syncWorks(Number(target),action==='deep'?'deep':'quick');
  }
  return flowAction(async () => {
    const ids=await selectOperationActors(action,defaults); if (!ids) return;
    if (['manage','rename','groups','delete','profile'].includes(action)) {await batchManagement(action,ids); return;}
    if (state.busy) {toast('已有任务正在执行，请等待或取消'); return;}
    await saveConnection(); const siteToken=action==='translate'?'':await confirmSourceSites(); if (action!=='translate'&&!siteToken) return;
    if (['quick','deep','all'].includes(action)) {await confirmActorsForCollection(state.actors.filter(item=>ids.includes(item.id)),siteToken,action==='deep'?'deep':'quick'); return;}
    flowStatus(`已确认 ${ids.length} 位女优，正在提交「${actionLabels[action]}」`);
    const job=await api('/api/refresh',{method:'POST',body:JSON.stringify({mode:action==='all'?'quick':action,actor_ids:ids,site_token:siteToken})});
    state.batchId=job.id; renderJob(job); await pollJob(job.id);
  });
}
startRefresh=async function(action,id=state.actorId) {return requestActorOperation(action,action==='all'?state.actors.map(item=>item.id):id?[Number(id)]:[]);};
const sidebarActions={'repair-details':'details','manage-actor':'manage','profile-button':'profile','cache-images':'images','translate-titles':'translate','refresh-quick':'quick','refresh-deep':'deep','refresh-all':'all'};
$('sidebar').addEventListener('click',event => {
  const button=event.target.closest('button'), action=sidebarActions[button?.id];
  if (action) {event.preventDefault(); event.stopImmediatePropagation(); handle(startRefresh(action));}
},true);
$('actor-context-menu').addEventListener('click',event=>{
  const action=event.target.closest('[data-actor-action]')?.dataset.actorAction; if (!action || action==='view') return;
  event.preventDefault(); event.stopImmediatePropagation(); const id=state.contextActorId; closeActorMenu(); handle(requestActorOperation(action,[id]));
},true);
function grantImageURL(value) {return value && value.startsWith('/api/') && imageSiteToken ? value+(value.includes('?')?'&':'?')+'site_token='+encodeURIComponent(imageSiteToken) : value;}
$('works-grid').addEventListener('click',event=>{
  if(event.target.closest('[data-open-work]'))return;
  const retry=event.target.closest('[data-retry-image]'), large=event.target.closest('a.cover,a.cover-large');
  if (!retry && !large) return;
  event.preventDefault(); event.stopImmediatePropagation();
  handle(flowAction(async()=>{
    await saveConnection(); const token=await confirmSourceSites(); if (!token) return;
    if (retry) {const work=state.titlesByCode.get(retry.dataset.retryImage), img=retry.closest('.work-card').querySelector('img'); if (work&&img) {img.hidden=false; retry.hidden=true; img.src=grantImageURL(work.image_url)+'&force=true&t='+Date.now();}}
    else {const dialog=$('image-view-dialog'); $('image-view').src=grantImageURL(large.getAttribute('href')); dialog.showModal();}
  }));
},true);
function numberStatus() {
  $('number-status').textContent=state.exactCode?'仅显示完整番号：'+state.exactCode:state.selected.prefix.size?'仅显示前缀：'+[...state.selected.prefix].join('、'):'全部番号';
}
function chooseNumberPrefix(name) {
  const previous=state.selected.prefix.has(name); clearFilters(); state.query=''; $('work-query').value='';
  if (!previous) state.selected.prefix.add(name);
  state.page=1; renderTerms(); numberStatus(); handle(loadWorks());
}
$('exact-code').addEventListener('change',event=>{
  const code=event.target.value; clearFilters(); state.exactCode=code; $('exact-code').value=code; state.query=''; $('work-query').value=''; numberStatus(); handle(loadWorks());
});
$('number-reset').addEventListener('click',()=>{clearFilters(); state.query=''; $('work-query').value=''; numberStatus(); handle(loadWorks());});
const loadWorksBeforeWorkflow=loadWorks;
const numberChoicesKey=()=>String(state.actorId)+':'+(actor()?.work_count || 0);
let numberChoicesRequest;
function loadNumberChoices(key) {
  if(numberChoicesRequest?.key===key)return numberChoicesRequest.promise;
  const id=state.actorId;
  const promise=(id?api(`/api/actors/${id}/codes`):Promise.resolve([])).then(codes=>{
    if(key!==numberChoicesKey())return;
    $('exact-code').innerHTML='<option value="">全部番号</option>'+codes.map(code=>`<option value="${esc(code)}">${esc(code)}</option>`).join('');
    if (!codes.includes(state.exactCode)) state.exactCode=''; $('exact-code').value=state.exactCode; numberCache=key;
    numberStatus();
  }).finally(()=>{if(numberChoicesRequest?.promise===promise)numberChoicesRequest=null;});
  numberChoicesRequest={key,promise};
  return promise;
}
loadWorks=async function() {
  const key=numberChoicesKey();
  if(numberCache!==key && state.exactCode){
    await loadNumberChoices(key);
    if(key!==numberChoicesKey())return;
  }
  numberStatus();
  await loadWorksBeforeWorkflow();
  if(numberCache!==key && key===numberChoicesKey())handle(loadNumberChoices(key));
};
handle(initializeApp());

// 旧任务重试仍经过原有网站和演员身份确认。
const retryJobId=new URLSearchParams(location.search).get('retry_job');
if(retryJobId) setTimeout(()=>handle((async()=>{
  const old=await api('/api/studio/tasks/'+encodeURIComponent(retryJobId)+'?engine=legacy');
  await requestActorOperation(old.mode==='deep'?'deep':'quick',old.actor_ids||[]);
})()),700);
