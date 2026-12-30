(() => {
 'use strict';
 const names={backend:'本机后端',library:'正式资料库',r18:'R18 私人库',network:'资料源缓存',openlist:'OpenList',translation:'本地翻译'};
 const states={running:'运行中',available:'可读取',unconfigured:'未配置',disabled:'未启用',unchecked:'尚未检查',
  checking:'检查中',connected:'已连接',error:'读取异常',idle:'空闲',queued:'排队中',paused:'已暂停',
  cancelling:'正在停止',normal:'正常',cooldown:'冷却中',restricted:'限制访问',robots_forbidden:'禁止自动访问',
  timeout:'超时',temporary_failure:'临时故障',recheck_required:'待核对'};
 const formatBytes=n=>{
  const units=['B','KiB','MiB','GiB','TiB'];
  let value=n,index=0;
  while(value>=1024&&index<units.length-1){value/=1024;index++;}
  return value.toLocaleString('zh-CN',{maximumFractionDigits:1})+' '+units[index];
 };
 function line(label,value){
  const row=document.createElement('tr'),head=document.createElement('th'),cell=document.createElement('td');
  head.scope='row';head.textContent=label;cell.textContent=value;row.append(head,cell);return row;
 }
 async function render(node,api){
  node.innerHTML=`<section class="studio-panel"><header><h2>系统维护</h2><button type="button" class="btn-secondary" data-recheck>重新诊断</button></header>
   <p class="studio-note" role="status"></p><div class="studio-table-wrap"><table class="studio-table" aria-label="本机服务与缓存"><tbody></tbody></table></div>
   <details class="studio-details"><summary>最近错误摘要</summary><ul data-errors></ul></details>
   <div class="studio-toolbar"><a class="btn-secondary" href="/center/settings?tab=my-tasks">查看任务</a><a class="btn-secondary" href="/center/epoch/theater/database-health">数据库体检</a>
   <a class="btn-secondary" href="/center/settings?tab=sources">资料源详情</a><a class="btn-secondary" href="/center/settings?tab=openlist">检查 OpenList</a></div></section>`;
  const button=node.querySelector('[data-recheck]'),note=node.querySelector('[role="status"]');
  async function refresh(){
   button.disabled=true;note.textContent='正在检查本机服务与缓存…';
   try{
    const d=await api('/api/studio/system-diagnostics');
    if(!node.isConnected)return;
    const rows=[];
    for(const [key,name] of Object.entries(names))rows.push(line(name,states[d.services[key]]||'未知'));
    const counts=values=>Object.entries(values).map(([state,count])=>(states[state]||'其他')+' '+count).join(' · ');
    rows.push(line('后台任务',d.tasks?counts(d.tasks)||'当前没有运行中的任务':'状态暂不可读'));
    rows.push(line('资料源运行状态',counts(d.sources)||'暂无本地记录'));
    for(const cache of d.caches)rows.push(line(cache.label,(cache.complete?'':'至少 ')+formatBytes(cache.size_bytes)));
    node.querySelector('tbody').replaceChildren(...rows);
    const errors=d.errors.length?d.errors.map(e=>e.time+' · '+e.category+' · '+(e.level==='WARNING'?'警告':'错误')):['日志末尾暂无错误或警告。'];
    node.querySelector('[data-errors]').replaceChildren(...errors.map(text=>{
     const item=document.createElement('li');item.textContent=text;return item;
    }));
    note.textContent='最近诊断 '+new Date(d.checked_at).toLocaleString('zh-CN')+'。缓存统计达到扫描上限时显示已确认的大小。';
   }catch(error){if(node.isConnected)note.textContent=error.message||'诊断未完成，可重新尝试。';}
   finally{button.disabled=false;}
  }
  button.onclick=refresh;
  await refresh();
 }
 window.SystemDiagnosticsUI={render};
})();
