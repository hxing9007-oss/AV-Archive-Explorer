(() => {
 'use strict';
 const $=id=>document.getElementById(id),esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),enc=encodeURIComponent;
 async function api(url,options={}){const r=await fetch(url,{cache:'no-store',...options,headers:{'Content-Type':'application/json',...options.headers}});let d;try{d=await r.json();}catch{throw new Error('服务暂时不可用，请确认应用仍在运行');}if(!r.ok)throw new Error(typeof d.detail==='string'?d.detail:'提交内容无效，请检查输入');return d;}
 async function run(fn,where='health-status',control=null){
  try{return await (window.UIFeedback?window.UIFeedback.track(control,fn,{feedback:false}):fn());}
  catch(error){if(error.name!=='AbortError')($(where)||$('health-status')).textContent=error.message;}
 }
 function pagination(data,changePage){
  const pages=Math.max(1,Math.ceil(data.total/data.page_size));
  const node=document.createElement('div');
  node.className='studio-pagination';
  node.innerHTML=`<button class="btn-secondary" ${data.page<=1?'disabled':''}>上一页</button><span>第 ${data.page} / ${pages} 页 · ${data.total} 条</span><button class="btn-secondary" ${data.page>=pages?'disabled':''}>下一页</button>`;
  node.firstElementChild.onclick=event=>run(()=>changePage(data.page-1),'health-status',event.currentTarget);
  node.lastElementChild.onclick=event=>run(()=>changePage(data.page+1),'health-status',event.currentTarget);
  return node;
 }
 const params=new URLSearchParams(location.search);
 const empty=text=>`<div class="studio-empty">${esc(text)}</div>`;
 async function databaseHealth(node){
  node.innerHTML='<div class="studio-toolbar" aria-label="数据管理视图"><button type="button" class="btn-secondary" id="health-overview">资料与数据库</button><button type="button" class="btn-secondary" id="health-private">私人数据库与 R18 更新</button></div><div id="health-view"></div>';
  async function select(view){
   $('health-status').textContent='';
   window.DatabaseBrowserUI.stop();
   const mount=document.createElement('div');$('health-view').replaceChildren(mount);
   $('health-overview').setAttribute('aria-pressed',String(view==='overview'));
   $('health-private').setAttribute('aria-pressed',String(view==='private'));
   history.replaceState(history.state,'','/center/epoch/theater/database-health'+(view==='private'?'?view=private':''));
   if(view==='private'){await renderPanel(mount,window.PrivateSourceUI.render);return;}
   mount.innerHTML='<div id="database-browser-panel"></div><div id="media-health-panel"></div>';
   async function renderPanel(panel,render){
    panel.innerHTML='<div class="studio-loading">正在读取…</div>';
    try{await render(panel);}catch(error){
     if(!panel.isConnected)return;
     panel.innerHTML=`<div class="studio-error" role="alert">${esc(error.message||'读取失败')} <button type="button" class="btn-secondary">重试</button></div>`;
     panel.querySelector('button').onclick=()=>void renderPanel(panel,render);
    }
   }
   await Promise.all([
    renderPanel(mount.querySelector('#database-browser-panel'),window.DatabaseBrowserUI.render),
    renderPanel(mount.querySelector('#media-health-panel'),()=>mediaHealth()),
   ]);
  }
  $('health-overview').onclick=()=>run(()=>select('overview'));
  $('health-private').onclick=()=>run(()=>select('private'));
  await select(params.get('view')==='private'?'private':'overview');
 }
 const missingMedia={any:'有缺项',cover:'缺封面',summary:'缺简介',stills:'缺剧照'};
 let mediaReportRequest=0;
 async function mediaHealth(page=1,kind='any',refresh=false){
  const panel=$('media-health-panel');if(!panel)return;const request=++mediaReportRequest;
  const report=await api(`/api/studio/media-health?kind=${enc(kind)}&page=${page}${refresh?'&refresh=true':''}`);
  if(request!==mediaReportRequest||!panel.isConnected)return;
  panel.innerHTML=`<section class="studio-panel"><header><h2>作品资料完整度</h2><button class="btn-secondary" type="button" id="media-health-refresh">刷新体检</button></header><p class="studio-note">共检查 ${report.work_count} 部作品。封面与剧照按已保存的本地文件统计，简介包含已有原文和译文。</p><div class="studio-metrics">${Object.entries(missingMedia).map(([key,label])=>`<button type="button" class="studio-metric" data-media-kind="${key}" aria-pressed="${kind===key}"><span>${label}</span><strong>${report.counts[key]}</strong></button>`).join('')}</div></section>
  ${report.items.length?`<div class="studio-table-wrap"><table class="studio-table"><thead><tr><th>番号</th><th>作品名称</th><th>发行日期</th><th>缺少资料</th></tr></thead><tbody>${report.items.map(row=>`<tr><td><a href="/works/${enc(row.code)}">${esc(row.code)}</a></td><td>${esc(row.title)}</td><td>${esc(row.release_date||'日期未知')}</td><td>${row.missing.map(key=>`<span class="studio-badge warn">${missingMedia[key]}</span>`).join(' ')}</td></tr>`).join('')}</tbody></table></div>`:empty('当前条件下没有缺失记录')}<div id="media-health-pages"></div>`;
  $('media-health-pages').append(pagination(report,n=>mediaHealth(n,kind)));
  $('media-health-refresh').onclick=()=>run(()=>mediaHealth(1,kind,true),'',$('media-health-refresh'));
  panel.querySelectorAll('[data-media-kind]').forEach(button=>{button.onclick=()=>run(()=>mediaHealth(1,button.dataset.mediaKind));});
 }
 void run(()=>databaseHealth($('database-health')), 'health-status');
})();
