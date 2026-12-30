(() => {
 'use strict';
 const esc=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
 async function api(method='GET',data){const response=await fetch('/api/studio/private-source'+(method==='POST'?'/check':''),{cache:'no-store',method,headers:{'Content-Type':'application/json'},...(data?{body:JSON.stringify(data)}:{})});const result=await response.json();if(!response.ok)throw Error(typeof result.detail==='string'?result.detail:'私人数据源操作失败');return result;}
 async function render(node){
  const data=await api();
  if(!node.isConnected)return;
  node.innerHTML=`<section class="studio-panel"><header><div><span class="section-kicker">PRIVATE METADATA SOURCE</span><h2>私人数据源 · R18 离线资料库</h2></div><span class="studio-badge ${data.state==='available'?'good':'warn'}">${data.state==='available'?'已连接 · 只读':data.state==='unconfigured'?'尚未配置':'暂不可用'}</span></header><p class="studio-note">启用后优先查询此库，未命中时沿用原有公开来源顺序。不会整库导入、清空或覆盖你的正式资料库；作品仍通过原有确认流程添加。</p><form id="private-source-form"><div class="studio-form-grid"><label>来源名称<input class="field" name="name" maxlength="100" value="${esc(data.name)}"></label><label>访问方式<input class="field" value="本地 SQLite · 只读" readonly></label><label class="wide">数据库路径<input class="field" name="database_path" value="${esc(data.database_path)}" placeholder="data/private_sources/r18.db" required></label></div><label class="video-confirm"><input type="checkbox" name="enabled" ${data.enabled?'checked':''}>启用这个私人数据源</label><div class="studio-modal-actions"><button class="btn-primary">保存私人数据源</button><button class="btn-secondary" id="private-source-check" type="button">检查资料库</button></div></form><p id="private-source-status" class="studio-note" role="status">${esc(data.message||'支持番号、原始演员姓名及别名、作品名称查询和演员作品目录。')}</p>${data.state==='available'?`<div class="studio-metrics">${[['作品记录',data.works],['女演员',data.actresses],['其他演员',data.actors],['分类',data.categories]].map(([label,value])=>`<div class="studio-metric"><span>${label}</span><strong>${Number(value||0).toLocaleString()}</strong></div>`).join('')}</div>`:''}</section>`;
  node.insertAdjacentHTML('beforeend',`<section class="studio-panel" id="r18-updater"><header><div><span class="section-kicker">DATABASE UPDATE</span><h2>R18 数据库更新</h2></div><a class="studio-badge" href="https://r18.dev/dumps/" target="_blank" rel="noopener noreferrer">官方发布页</a></header><p class="studio-note">后台获取官方备份，完成转换与验证后切换私人资料库。厂商名称、星系分组及其他个人设置沿用现有配置。</p><div class="studio-metrics" data-update-metrics></div><p class="studio-note" data-update-status role="status">正在读取版本信息…</p><progress data-update-progress hidden aria-label="R18 更新进度" style="width:100%;accent-color:var(--accent,#b89871)"></progress><div class="studio-modal-actions"><button class="btn-secondary" data-update-check>检查更新</button><button class="btn-primary" data-update-start>立即更新</button><button class="btn-secondary" data-update-local>选择本地文件</button><button class="btn-secondary" data-update-cancel hidden>取消更新</button><button class="btn-secondary" data-update-retry hidden>重试</button></div></section>`);
  setupUpdater(node.querySelector('#r18-updater'),()=>render(node));
  const form=node.querySelector('#private-source-form'),status=node.querySelector('#private-source-status');
  form.onsubmit=async event=>{event.preventDefault();const button=form.querySelector('button');button.disabled=true;status.textContent='正在验证并保存…';try{await api('PUT',{name:form.elements.name.value,database_path:form.elements.database_path.value,enabled:form.elements.enabled.checked});await render(node);node.querySelector('#private-source-status').textContent='已保存。只读取私人库，没有批量写入正式作品与演员。';}catch(error){status.textContent=error.message;}finally{if(button.isConnected)button.disabled=false;}};
  node.querySelector('#private-source-check').onclick=async event=>{const button=event.currentTarget;button.disabled=true;status.textContent='正在检查已保存的资料库…';try{const result=await api('POST');await render(node);node.querySelector('#private-source-status').textContent=result.state==='available'?'数据库与字段可读取，只读连接正常。':result.message||'请先保存有效的资料库路径。';}catch(error){status.textContent=error.message;}finally{if(button.isConnected)button.disabled=false;}};
 }
 async function setupUpdater(panel,onUpdated){
  const note=panel.querySelector('[data-update-status]'),bar=panel.querySelector('progress');
  const check=panel.querySelector('[data-update-check]'),start=panel.querySelector('[data-update-start]'),local=panel.querySelector('[data-update-local]'),cancel=panel.querySelector('[data-update-cancel]'),retry=panel.querySelector('[data-update-retry]');
  const endpoint='/api/studio/private-source/update',taskEndpoint='/api/studio/tasks/';
  const activeStates=['queued','running','paused','cancelling'];
  let taskId=null,retryId=null,current={},remote=null;
  const size=n=>n?`${(n/1024**3).toFixed(2)} GiB`:'—';
  const busy=on=>{check.disabled=start.disabled=local.disabled=retry.disabled=on;};
  const message=(text,warnings=[])=>{note.textContent=[text,...warnings].join(' · ');};
  async function request(path,method='GET',data){const response=await fetch(path,{method,cache:'no-store',headers:{'Content-Type':'application/json'},...(data?{body:JSON.stringify(data)}:{})});const value=await response.json();if(!response.ok)throw Error(typeof value.detail==='string'?value.detail:'R18 更新请求失败');return value;}
  function metrics(){panel.querySelector('[data-update-metrics]').innerHTML=[['当前版本',current.version],['官方最新版本',remote?.version||'待检查'],['数据库状态',current.status],['数据库大小',size(current.size_bytes)],['作品数',Number(current.works||0).toLocaleString()]].map(([label,value])=>`<div class="studio-metric"><span>${esc(label)}</span><strong>${esc(value)}</strong></div>`).join('');}
  async function refresh(){const data=await request(endpoint);current=data.current||{};metrics();message(data.message||'可检查官方版本，或选择已下载的备份。',data.warnings);}
  async function watch(id){
   taskId=id;busy(true);retry.hidden=true;cancel.hidden=false;bar.hidden=false;bar.removeAttribute('value');
   try{
    while(panel.isConnected){
     const task=await request(taskEndpoint+id);
     if(!panel.isConnected)break;
     cancel.disabled=['replacing','analyzing','completed'].includes(task.phase)||task.state==='cancelling';
     const bytes=task.phase==='copying'||task.phase==='downloading'||(task.phase==='extracting'&&task.done);
     const detail=bytes?` · ${(Number(task.done||0)/1024**2).toFixed(1)}${task.total?` / ${(task.total/1024**2).toFixed(1)}`:''} MiB`:'';
     message(task.message+detail);
     if(task.total){bar.max=task.total;bar.value=task.done;}else bar.removeAttribute('value');
     if(!activeStates.includes(task.state)){
      if(task.state==='completed'&&task.phase==='completed'&&onUpdated){await onUpdated();}
      else{
       await refresh();message(task.result?.message||task.message,task.result?.warnings);
       if(['failed','cancelled','interrupted'].includes(task.state)){retryId=id;retry.hidden=false;}
      }
      break;
     }
     await new Promise(resolve=>setTimeout(resolve,900));
    }
   }catch(error){message(error.message);}finally{taskId=null;busy(false);cancel.hidden=true;bar.hidden=true;}
  }
  async function startTask(path,data){busy(true);try{const task=await request(path,'POST',data);await watch(task.id);}catch(error){message(error.message);}finally{busy(false);}}
  check.onclick=async()=>{busy(true);message('正在检查官方版本…');try{const result=await request(endpoint+'/check');current=result.current;remote=result.remote;metrics();message(result.available?`可更新到 ${remote.version} · 下载大小 ${size(remote.size_bytes)}`:'当前数据库已是最新版本。');}catch(error){message(error.message);}finally{busy(false);}};
  start.onclick=()=>startTask(endpoint,{automatic:true});
  local.onclick=async()=>{busy(true);try{const picker=window.pywebview?.api?.choose_r18_database;if(!picker)throw Error('请在桌面应用中选择数据库文件。');const source=await picker();if(!source){message('已取消选择。');return;}await startTask(endpoint,{source_path:source});}catch(error){message(error.message);}finally{busy(false);}};
  cancel.onclick=async()=>{if(!taskId)return;cancel.disabled=true;try{await request(taskEndpoint+taskId+'/control','POST',{action:'cancel'});message('正在取消，等待当前文件操作结束…');}catch(error){message(error.message);}};
  retry.onclick=()=>startTask(taskEndpoint+retryId+'/control',{action:'retry'});
  busy(true);
  try{await refresh();if(!panel.isConnected)return;const tasks=await request('/api/studio/tasks?page=1&page_size=100');if(!panel.isConnected)return;const last=(tasks.items||[]).find(task=>task.kind==='r18_update');if(last&&activeStates.includes(last.state)){await watch(last.id);}else if(last&&['failed','cancelled','interrupted'].includes(last.state)){retryId=last.id;retry.hidden=false;message(last.message);}}catch(error){message(error.message);}finally{busy(false);}
 }
 window.PrivateSourceUI={render};
})();
