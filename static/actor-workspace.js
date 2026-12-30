(() => {
 'use strict';
 const $=id=>document.getElementById(id),esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),enc=encodeURIComponent;
 let generation=0,currentActor=null,selected=new Set(),currentPreview=null,previewPage=1,importMode='no',catalogFilters={q:'',prefixes:[],tags:[],untagged:false,status:'missing'};
 let catalogCache=null,catalogRequest=0,catalogSearch=null;const startingTasks=new Set();
  const bridge=()=>window.StudioBridge;
 async function api(url,data,method='POST'){const r=await fetch(url,{cache:'no-store',...(data===undefined?{}:{method,headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})});const d=await r.json();if(!r.ok)throw Error(typeof d.detail==='string'?d.detail:'操作未完成，请重试');return d;}
 const name=a=>a.display_name_zh||a.display_name||a.name_zh||a.name;
 const paired=(v,fallback)=>{const zh=v?.zh||fallback||'',ja=v?.ja||'';return `<span class="paired-text"><span>${esc(zh)}</span>${ja&&ja!==zh?`<small lang="ja">${esc(ja)}</small>`:''}</span>`;};
 function modal(title,html){generation++;bridge().dialog(title,html);}
 async function run(fn){try{await fn();}catch(e){if($('studio-dialog').open)$('studio-dialog-status').textContent=e.message;else bridge().toast(e.message);}}
 function taskKey(id){return 'actor-workspace-task:'+id;}
 async function watch(task,kind,id,onBack=null){
  localStorage.setItem(taskKey(id),JSON.stringify({id:task.id,kind}));
  modal({scan:'扫描缺失作品',import:'导入所选作品',portraits:'搜索多来源头像',covers:'补齐与升级低清封面',tags:'补齐作品目录标签',lookup:'补查目录缺失番号'}[kind],'<div class="studio-loading" id="workspace-task-message">正在准备任务…</div><div id="workspace-cover-warnings" role="status"></div><div id="workspace-source-trace"></div><div class="studio-modal-actions"><button class="btn-secondary" id="workspace-task-cancel">取消任务</button></div>');
  const token=generation;
  $('workspace-task-cancel').onclick=()=>run(async()=>{await api('/api/studio/tasks/'+task.id+'/control',{action:'cancel'});});
  while(token===generation&&$('studio-dialog').open){
   const t=await api('/api/studio/tasks/'+task.id);if(token!==generation)return;
   $('workspace-task-message').textContent=(t.message||'正在采集公开资料')+(t.total?` · ${t.done||0} / ${t.total}`:'');
   if(kind!=='portraits'&&$('workspace-source-trace'))$('workspace-source-trace').innerHTML=window.QualityWorkflow?.activity(t)||'';
   if($('workspace-cover-warnings'))$('workspace-cover-warnings').innerHTML=(t.cover_warnings||[]).slice(-10).map(w=>'<p class="studio-alert">'+esc(w.message)+'</p>').join('');
   if(['queued','running','paused','cancelling'].includes(t.state)){await new Promise(r=>setTimeout(r,650));continue;}
   if(['failed','cancelled','interrupted'].includes(t.state)){
     modal('本次任务未完成',`<p class="workspace-result">${esc(t.message||'任务未完成，原有资料保留')} · ${t.done||0}/${t.total||0}</p><p class="studio-note">已完成项目保留，重试仅处理失败或未处理的作品。</p>${(t.result?.items||[]).filter(x=>x.state==='failed').map(x=>`<p class="studio-note">${esc(x.code)} · ${esc(x.message||x.error)}</p>`).join('')}<div class="studio-modal-actions"><button class="btn-primary" id="workspace-task-retry">重试失败及未处理项目</button><button class="btn-secondary" id="workspace-finish">返回演员档案</button></div>`);
     $('workspace-task-retry').onclick=()=>run(async()=>watch(await api('/api/studio/tasks/'+t.id+'/control',{action:'retry'}),kind,id,onBack));
     $('workspace-finish').onclick=()=>{if(onBack){onBack();return;}$('studio-dialog').close();run(()=>render(id));};return;
    }
   const r=t.result||{};
   if(kind==='scan'){
    catalogCache=null;currentPreview=r.preview_id;selected.clear();catalogFilters={q:'',prefixes:[],tags:[],untagged:false,status:'missing'};importMode='no';localStorage.setItem('actor-catalog-preview:'+id,r.preview_id);await catalog(id,1);return;
   }
   if(kind==='tags'||kind==='lookup'){catalogCache=null;currentPreview=r.preview_id;await catalog(id,kind==='lookup'?1:previewPage);if(kind==='lookup'){const errors=(r.items||[]).filter(i=>i.state==='failed').map(i=>i.code+'：'+i.message);$('studio-dialog-status').textContent=[r.message,...errors].filter(Boolean).join('；');}return;}
   if(kind==='portraits'){portraitResults(id,r,onBack);return;}
   localStorage.removeItem(taskKey(id));
       modal(kind==='import'?'所选作品处理完成':'封面补齐完成',`<p class="workspace-result">${esc(r.message||'任务已完成')}</p>${(r.items||[]).filter(x=>x.cover_error||x.state==='failed').map(x=>`<p class="studio-note">${esc(x.code)} · ${esc(x.cover_error||x.message)}</p>`).join('')}${r.failed?'<button class="btn-secondary" id="workspace-task-retry">仅重试失败项目</button>':''}<button class="btn-primary" id="workspace-finish">返回演员档案</button>`);
if($('workspace-task-retry'))$('workspace-task-retry').onclick=()=>run(async()=>watch(await api('/api/studio/tasks/'+t.id+'/control',{action:'retry'}),kind,id));$('workspace-finish').onclick=()=>{$('studio-dialog').close();run(()=>render(id));};return;
  }
 }
 async function beginTask(id,kind,path,data={},onBack=null){
  const key=id+':'+kind;if(startingTasks.has(key))return;startingTasks.add(key);
  modal('正在启动任务','<div class="studio-loading" role="status">正在提交，请稍候…</div>');const token=generation;
  try{
   const task=await api('/api/studio/actors/'+id+'/'+path,data);
   localStorage.setItem(taskKey(id),JSON.stringify({id:task.id,kind}));
   if(token!==generation||!$('studio-dialog').open)return;
   await watch(task,kind,id,onBack);
  }catch(e){if(token===generation&&$('studio-dialog').open)$('studio-dialog-status').textContent=e.message;else bridge().toast(e.message);}
  finally{startingTasks.delete(key);}
 }
 async function render(id){
  const a=await api('/api/studio/actors/'+id);id=a.id;currentActor=a;bridge().state.actor=a;bridge().state.actorTab='local';$('studio-title').textContent=name(a);
  const followed=!!a.followed,avatar=`<span data-actor-avatar-initial>${esc(name(a).slice(0,1))}</span>`;
  $('studio-content').innerHTML=`<div class="workspace-breadcrumb"><a id="actor-list-back" href="/center/actors">← 演员中心</a><span>/</span><span>${esc(name(a))}</span></div><section class="actor-dossier"><div class="dossier-art"><button class="actor-portrait-trigger" id="workspace-portrait" data-actor-avatar="${esc(a.avatar_image||'')}" data-avatar-label="${esc(name(a))}的头像" aria-label="选择或更换演员头像" ${a.deleted_at?'disabled':''}>${avatar}<span class="portrait-overlay">更换头像</span></button><button class="btn-secondary actor-avatar-toggle" type="button" data-actor-avatar-toggle aria-pressed="true">头像已隐藏 · 显示头像</button><span class="dossier-label">ACTOR ARCHIVE</span></div><div class="dossier-main"><div class="dossier-eyebrow">${a.deleted_at?'回收站档案':'我的演员'}<span>·</span>${a.work_count} 部本地作品</div><h2>${esc(name(a))}</h2>${a.display_name_ja&&a.display_name_ja!==name(a)?`<p class="actor-original-name" lang="ja">${esc(a.display_name_ja)}</p>`:''}<p class="dossier-aliases">${esc((a.aliases||[]).filter(n=>n!==name(a)).join(' / ')||'公开艺名资料')}</p><div class="dossier-actions">${a.deleted_at?'<button class="btn-primary" id="workspace-restore">恢复演员</button><button class="btn-danger" id="workspace-purge">彻底删除</button>':`<button class="${followed?'btn-follow is-followed':'btn-follow'}" id="workspace-follow" aria-pressed="${followed}">${followed?'♥ 已关注':'♡ 关注演员'}</button><button class="btn-secondary" id="workspace-edit">编辑资料与备注</button><button class="btn-primary" id="workspace-update" type="button" aria-haspopup="dialog">更新资料</button><button class="dossier-delete" id="workspace-delete">删除演员</button>`}</div><details class="dossier-details"><summary>演员资料、备注与来源</summary><div class="dossier-info"><p>${paired(a.biography_label,a.biography||'暂无职业简介')}</p><p>个人评分：${a.rating==null?'未评分':esc(a.rating)+' / 10'}<br>备注：${paired(a.notes_label,a.notes||'未填写')}</p><p>${a.source_url?`资料来源：<a href="${esc(a.source_url)}" target="_blank" rel="noopener">${esc(a.source_name||'公开资料页')}</a>`:'资料来源：本地档案'}<br>同步时间：${esc(a.synced_at||'尚未同步')}</p></div></details></div></section><div id="workspace-inline-status" class="workspace-inline-status"></div><section class="actor-library"><header><div><span class="section-kicker">LOCAL COLLECTION</span><h2>已添加的作品 <small>${a.work_count}</small></h2></div><span class="studio-note">分类与排序只影响当前演员的作品</span></header>${a.deleted_at?'<div id="workspace-recycled-works"></div>':`<div class="studio-actor-browser-wrap"><iframe id="actor-works-browser" title="${esc(name(a))}的作品浏览" src="/browse?actor_id=${id}&embedded=1" style="height:700px" loading="eager"></iframe></div>`}</section>`;
   const viewToggle=bridge().viewToggle;
   const collectionHeader=$('studio-content').querySelector('.actor-library>header');
   const note=collectionHeader.querySelector('.studio-note');
   note.remove();
   const collectionActions=document.createElement('div');
   collectionActions.className='actor-library-actions';
   collectionActions.append(viewToggle);collectionHeader.append(collectionActions);
   viewToggle.hidden=!!a.deleted_at;
   window.ActorAvatarView?.bind();window.LibraryNavigation?.bindBack($('actor-list-back'));
   if(a.deleted_at){
   $('workspace-restore').onclick=()=>run(async()=>{await api('/api/studio/actors/'+id+'/restore',{confirmed:true});await render(id);});$('workspace-purge').onclick=()=>bridge().purgeActor(a,()=>{location.href='/center/actors?mode=trash';});
   const rows=await api('/api/studio/actors/'+id+'/works');$('workspace-recycled-works').innerHTML=bridge().workGrid(rows.items);return;
  }
  $('workspace-portrait').onclick=()=>portraitMenu(id);
  $('workspace-follow').onclick=e=>run(async()=>window.UIFeedback.track(e.currentTarget,async()=>{const followed=!a.followed;await api('/api/studio/actors/'+id,{followed},'PATCH');a.followed=followed;const button=$('workspace-follow');button.classList.toggle('is-followed',followed);button.setAttribute('aria-pressed',String(followed));button.textContent=followed?'♥ 已关注':'♡ 关注演员';}));
  $('workspace-edit').onclick=()=>bridge().editActor(a);
  const fuse=document.createElement('button');
  fuse.type='button';fuse.className='btn-secondary';fuse.textContent='融合演员';
  fuse.onclick=()=>run(()=>fusionDialog(id));$('workspace-edit').after(fuse);
  $('workspace-update').onclick=()=>updateMenu(id,a);
   const deleteWorks=document.createElement('button');deleteWorks.type='button';deleteWorks.className='btn-danger';deleteWorks.id='workspace-delete-works';deleteWorks.textContent='删除作品';deleteWorks.onclick=()=>window.WorkManager.deleteWorks({actor_id:id,actor_name:name(a)});
   const deleteControl=document.createElement('div');deleteControl.className='actor-library-delete';
   note.id='workspace-delete-works-note';note.classList.add('actor-library-delete-note');note.setAttribute('role','tooltip');
   deleteWorks.setAttribute('aria-describedby',note.id);
   deleteControl.append(deleteWorks,note);collectionActions.append(deleteControl);
  $('workspace-delete').onclick=()=>{
   modal('删除演员',`<p class="studio-alert">将「${esc(name(a))}」移入回收站？</p><p class="studio-note">作品资料和视频文件保留，可从演员中心回收站恢复。</p><div class="studio-modal-actions"><button class="btn-secondary" id="workspace-delete-cancel">取消</button><button class="btn-danger" id="workspace-delete-confirm">确认删除演员</button></div>`);
   $('workspace-delete-cancel').onclick=()=>$('studio-dialog').close();$('workspace-delete-confirm').onclick=()=>run(async()=>{await api('/api/studio/actors/'+id+'?confirmed=true',{},'DELETE');$('studio-dialog').close();location.href='/center/actors';});
  };
  const saved=localStorage.getItem(taskKey(id)),previous=localStorage.getItem('actor-catalog-preview:'+id);
  if(saved){try{const t=JSON.parse(saved);$('workspace-inline-status').innerHTML='<span>已有任务或扫描结果</span><button class="btn-secondary" id="workspace-resume">查看进度 / 结果</button>';$('workspace-resume').onclick=()=>run(()=>watch(t,t.kind,id));}catch{localStorage.removeItem(taskKey(id));}}
  else if(previous){$('workspace-inline-status').innerHTML='<span>已保存上次目录扫描</span><button class="btn-secondary" id="workspace-last-preview">查看缺失作品</button>';$('workspace-last-preview').onclick=()=>run(async()=>{currentPreview=previous;selected.clear();await catalog(id,1);});}
 }
 async function catalog(id,page){
  const request=++catalogRequest,identity=currentPreview;
   if(!catalogCache||catalogCache.id!==identity||catalogCache.actor_id!==id||catalogCache.expires_at*1000<=Date.now()){
    modal('选择要补齐的作品','<div class="studio-loading" role="status">正在加载候选目录，加载后筛选和选择将在本地即时完成…</div>');
    const result=await api(`/api/studio/actors/${id}/catalog-previews/${enc(identity)}?include_all=true`);
    if(request!==catalogRequest||identity!==currentPreview||!$('studio-dialog').open)return;
    catalogCache=result;
   }
    const data=catalogCache;
   if(catalogSearch?.data!==data){
    const aliases=data.normalization_aliases||{},known=new Set(data.normalization_prefixes||[]),common=new Set(data.normalization_common_prefixes||[]),protectedPrefixes=new Set(data.normalization_protected_prefixes||[]),suffixes=[...known].filter(p=>p.length>=3).sort((a,b)=>b.length-a.length||a.localeCompare(b));
    const key=value=>{let text=String(value||'').normalize('NFKC').trim().toUpperCase();const match=text.match(/^([A-Z0-9][A-Z0-9 _-]*[A-Z])[-_\s]*(\d{1,10})$/);if(match){const raw=match[1].replace(/[-_\s]/g,'');let target=aliases[raw]||raw;const numeric=raw.match(/^\d{1,4}([A-Z]{2,15})$/);if(target===raw&&!known.has(raw)&&!protectedPrefixes.has(raw)&&numeric&&known.has(numeric[1]))target=numeric[1];if(!known.has(raw)&&!protectedPrefixes.has(raw)&&target===raw)target=suffixes.find(p=>raw.length>p.length&&raw.endsWith(p)&&(common.has(p)||/^(?:\d{1,4}K?|TK|K9)$/.test(raw.slice(0,-p.length))))||raw;text=target+'-'+String(Number(match[2])).padStart(3,'0');}return text.replace(/[-_\s]/g,'');};
    catalogSearch={data,key,rows:data.all_items.map(work=>({work,code:key(work.code),title:key(work.title),titleZh:key(work.title_zh),genres:new Set(work.genres||[])}))};
   }
   const queries=catalogFilters.q.split(/[,，、\n]+/).map(catalogSearch.key).filter(Boolean),tags=catalogFilters.tags,prefixes=catalogFilters.prefixes;
   const scopedRows=catalogSearch.rows.filter(({work:w})=>catalogFilters.status==='all'||(catalogFilters.status==='added'?w.already_added:!w.already_added));
   const rows=scopedRows.filter(({work:w,code,title,titleZh,genres})=>(!prefixes.length||prefixes.some(p=>w.code.toUpperCase().startsWith(p)))&&(!queries.length||queries.some(q=>code.includes(q)||title.includes(q)||titleZh.includes(q)))&&tags.every(t=>genres.has(t))&&(!catalogFilters.untagged||!genres.size)&&matchesCatalogYear(w.release_date)).map(row=>row.work);
   page=Math.max(1,Math.min(page,Math.max(1,Math.ceil(rows.length/data.page_size))));previewPage=page;
   const remainingPrefixes=new Map();for(const {work:w} of scopedRows){const prefix=w.code.split('-')[0]+'-';remainingPrefixes.set(prefix,(remainingPrefixes.get(prefix)||0)+1);}
   const d={...data,prefixes:[...remainingPrefixes].sort(([a],[b])=>a.localeCompare(b)).map(([name,count])=>({name,count})),total:rows.length,codes:rows.filter(w=>!w.already_added).map(w=>w.code),items:rows.slice((page-1)*data.page_size,page*data.page_size)};
  modal('选择要补齐的作品',`<div class="catalog-review-summary"><strong>${d.missing_count??d.codes.length}</strong><div><h3>部待添加 · ${d.already_added_count??0} 部已添加</h3><p>分类已就绪 ${(d.unfiltered_total??d.total)-(d.untagged_count||0)} 部，${d.untagged_count||0} 部待补齐或核对；优先从本地资料读取，不会自动导入作品。已核对 ${d.useful_site_count??d.reports.filter(r=>r.count>0).length} 个有可用信息的网站${d.source_limit_reached?'，达到 3 个后已停止其他来源查询':''}。番号已自动统一，重复作品仅保留一条；勾选后才会获取详情并写入作品库。</p></div></div>${d.tag_enrichment?.errors?.length?'<p class="studio-alert">分类补齐提示：'+d.tag_enrichment.errors.map(esc).join('<br>')+'</p>':''}${d.reports.some(r=>r.state!=='completed')?'<p class="studio-alert">部分来源未完成扫描。下面的清单不是完整目录，请展开扫描说明查看原因；已有资料保留。</p>':''}<div class="catalog-status-tabs" role="group" aria-label="目录收录状态">${[['missing','待添加',d.missing_count??d.codes.length],['added','已添加',d.already_added_count??0],['all','全部',data.all_items.length]].map(([value,label,count])=>`<button type="button" class="btn-secondary ${catalogFilters.status===value?'active':''}" data-catalog-status="${value}" aria-pressed="${catalogFilters.status===value}">${label} (${count})</button>`).join('')}</div><form id="catalog-filters" class="studio-panel"><div class="studio-form-grid"><label>番号 / 名称<textarea class="field" name="q" rows="3" placeholder="完整或部分番号；搜索时同时查找已添加作品，多个番号用逗号或换行分隔">${esc(catalogFilters.q)}</textarea></label><label>番号前缀（${({missing:'待添加',added:'已添加',all:'全部'})[catalogFilters.status]}作品数量，可多选）<select class="field" name="prefixes" multiple size="4">${(d.prefixes||[]).map(p=>`<option value="${esc(p.name)}" ${catalogFilters.prefixes.includes(p.name)?'selected':''}>${esc(p.name.replace(/-$/,''))}（${p.count}）</option>`).join('')}</select></label><label class="wide">标签（多选取交集）<select class="field" name="tags" multiple size="5">${!d.tags?.length?'<option disabled>现有目录尚缺分类，可点击“补齐缺失标签”</option>':''}${(d.tags||[]).map(t=>`<option value="${esc(t.name)}" ${catalogFilters.tags.includes(t.name)?'selected':''}>${esc(t.label)}${t.label!==t.name?' / '+esc(t.name):''} (${t.count})</option>`).join('')}</select></label><label>起始年份<input class="field" type="number" name="year_min" min="1900" max="2100" value="${esc(catalogFilters.yearMin||'')}"></label><label>结束年份<input class="field" type="number" name="year_max" min="1900" max="2100" value="${esc(catalogFilters.yearMax||'')}"></label></div><label class="video-confirm"><input name="untagged" type="checkbox" ${catalogFilters.untagged?'checked':''}>只看来源未提供标签的作品 (${d.untagged_count||0})</label><p class="studio-note">标签来自实际资料。已添加作品不会重复导入；找不到某番号时，可切换“全部”核对收录状态。筛选命中 ${d.total} / ${d.unfiltered_total??d.total} 部。输入目录缺失的完整番号会自动补查并核对演员，确认后仅导入勾选作品。</p><div class="studio-toolbar"><button class="btn-secondary">应用筛选</button><button type="button" class="btn-secondary" id="catalog-filter-clear">清除筛选</button><button type="button" class="btn-secondary" id="catalog-tags" ${d.untagged_count?'':'disabled'}>补齐缺失标签 (${d.untagged_count||0})</button><button type="button" class="btn-secondary" id="catalog-refresh">重新扫描目录</button></div></form><div class="studio-toolbar"><button class="btn-secondary" id="catalog-select-page" ${d.codes.length?'':'disabled'}>选择本页</button><button class="btn-secondary" id="catalog-select-all" ${d.codes.length?'':'disabled'}>${d.total>500?'选择前 500 部（分批添加）':'选择筛选结果 '+d.codes.length+' 部'}</button><button class="btn-secondary" id="catalog-clear">取消选择</button><span id="catalog-selected">已选 ${selected.size} 部</span></div><div class="catalog-review-table">${d.items.map(w=>`<label data-work-motion class="catalog-review-row ${w.already_added?'is-added':''}"><input type="checkbox" data-catalog-code="${esc(w.code)}" ${selected.has(w.code)?'checked':''} ${w.already_added?'disabled':''}><strong data-motion-code>${esc(w.code)}</strong><span><span data-motion-title>${esc(w.title_zh||w.title)}</span>${w.title_ja&&w.title_ja!==(w.title_zh||w.title)?`<small lang="ja">${esc(w.title_ja)}</small>`:''}<small>${esc(w.sources.join(' / '))}<br>${esc((w.genres||[]).join(' / ')||(w.genre_status==='identity_pending'?'本地同号记录存在差异，分类待核对':w.genre_status==='not_provided'?'已检查来源，暂未提供分类':['failed','cooldown'].includes(w.genre_status)?'分类获取暂受限或失败，可稍后重试':'分类待补齐'))}</small></span><small>${w.already_added?`<span class="catalog-added-label">已在本演员作品中</span>${w.detail_url?`<a href="${esc(w.detail_url)}" class="catalog-detail-link">查看作品详情 →</a>`:''}`:w.already_in_library?'本地已有，可建立关联':'尚未入库'}</small></label>`).join('')||'<p class="studio-empty">当前状态或筛选条件下没有作品。可切换“已添加 / 全部”，或清除筛选；来源访问情况请查看扫描说明。</p>'}</div><div class="studio-pagination"><button class="btn-secondary" id="catalog-prev" ${page<=1?'disabled':''}>上一页</button><span>第 ${page} / ${Math.max(1,Math.ceil(d.total/d.page_size))} 页</span><button class="btn-secondary" id="catalog-next" ${page*d.page_size>=d.total?'disabled':''}>下一页</button></div><div class="studio-modal-actions"><button class="btn-primary" id="catalog-import" ${selected.size?'':'disabled'}>确认添加所选作品</button></div><details class="studio-details"><summary>各来源扫描说明</summary>${d.reports.map(r=>`<p>${esc(r.name||r.source)}：${esc(r.state==='completed'?'目录扫描完成':r.message||r.state)}</p>`).join('')}</details>`);
  $('catalog-filters').onsubmit=e=>{e.preventDefault();const f=e.currentTarget,yearMin=f.elements.year_min.value,yearMax=f.elements.year_max.value;if(yearMin&&yearMax&&yearMin>yearMax){$('studio-dialog-status').textContent='起始年份不能晚于结束年份';return;}catalogFilters={yearMin,yearMax,q:f.elements.q.value,prefixes:[...f.elements.prefixes.selectedOptions].map(o=>o.value),tags:[...f.elements.tags.selectedOptions].map(o=>o.value),untagged:f.elements.untagged.checked,status:f.elements.q.value.trim()?'all':catalogFilters.status};selected.clear();run(async()=>{
   const missing=[...new Set(catalogFilters.q.split(/[,，、\n]+/).map(v=>v.trim()).filter(v=>/^(?:[A-Z0-9][A-Z0-9 _-]*[A-Z][-_\s]*\d{3,10}|FC2[-_ ]?(?:PPV[-_ ]?)?\d{5,10}|\d{6}[-_]\d{2,4})$/i.test(v)))].filter(v=>!data.all_items.some(w=>catalogSearch.key(w.code)===catalogSearch.key(v)));
   if(missing.length){if(missing.length>20)throw Error('目录缺失番号每次最多补查 20 部，请分批查询');await beginTask(id,'lookup','catalog-lookup',{preview_id:currentPreview,codes:missing});}
   else await catalog(id,1);
  });};$('catalog-filter-clear').onclick=()=>{catalogFilters={q:'',prefixes:[],tags:[],untagged:false,status:'missing'};selected.clear();run(()=>catalog(id,1));};
      document.querySelectorAll('[data-catalog-status]').forEach(button=>button.onclick=()=>{catalogFilters.status=button.dataset.catalogStatus;selected.clear();run(()=>catalog(id,1));});$('catalog-tags').onclick=()=>beginTask(id,'tags','catalog-tags',{preview_id:currentPreview});$('catalog-refresh').onclick=()=>{catalogCache=null;beginTask(id,'scan','catalog-scan',{force:true});};
const update=()=>{document.querySelectorAll('[data-catalog-code]').forEach(b=>b.checked=selected.has(b.dataset.catalogCode));$('catalog-selected').textContent='已选 '+selected.size+' 部'+(selected.size>500?'，单次最多 500 部，请分批添加':'');$('catalog-import').disabled=!selected.size||selected.size>500;};
  document.querySelectorAll('[data-catalog-code]').forEach(b=>b.onchange=()=>{b.checked?selected.add(b.dataset.catalogCode):selected.delete(b.dataset.catalogCode);update();});
  $('catalog-select-page').onclick=()=>{d.items.filter(w=>!w.already_added).forEach(w=>selected.add(w.code));update();};
  $('catalog-select-all').onclick=()=>{selected.clear();d.codes.slice(0,500).forEach(c=>selected.add(c));update();};
  $('catalog-clear').onclick=()=>{selected.clear();update();};$('catalog-prev').onclick=()=>run(()=>catalog(id,page-1));$('catalog-next').onclick=()=>run(()=>catalog(id,page+1));
  $('catalog-import').onclick=()=>beginTask(id,'import','catalog-import',{preview_id:currentPreview,codes:[...selected],confirmed:true});
 }
  async function chooseWorks(id){
   selected.clear();catalogFilters={q:'',prefixes:[],tags:[],untagged:false,status:'missing'};currentPreview=localStorage.getItem('actor-catalog-preview:'+id);
   if(currentPreview){try{await catalog(id,1);return;}catch(e){if(!/过期|不存在/.test(e.message))throw e;localStorage.removeItem('actor-catalog-preview:'+id);}}
   await beginTask(id,'scan','catalog-scan');
  }
 function matchesCatalogYear(date){
  const {yearMin,yearMax}=catalogFilters;if(!yearMin&&!yearMax)return true;
  const year=Number(String(date||'').match(/^(\d{4})(?:\D|$)/)?.[1]);
  return !!year&&(!yearMin||year>=Number(yearMin))&&(!yearMax||year<=Number(yearMax));
 }
 function updateMenu(id,actor){
  modal('更新资料',`<div class="dossier-update-options">
   <button class="btn-secondary" type="button" id="workspace-add">添加作品</button>
   <button class="btn-secondary" type="button" id="workspace-scan">补齐作品</button>
   <button class="btn-secondary" type="button" id="workspace-covers">补齐／升级封面</button>
  </div>`);
  $('workspace-add').onclick=()=>window.WorkManager.open({actor_id:id,code:actor.basis_code||''});
  $('workspace-scan').onclick=()=>beginTask(id,'scan','catalog-scan');
  $('workspace-covers').onclick=()=>beginTask(id,'covers','repair-covers',{mode:'quick'});
 }
 async function fusionDialog(id){
  const endpoint='/api/studio/actors/'+id+'/fusion', identity=await api(endpoint);
  const selected=new Map(),current=new Set(identity.members.map(member=>member.id));
  const person=member=>`<strong>${esc(member.name)}</strong><small>${member.work_count} 部原始作品</small><small>${esc(member.source_ids.map(row=>row.source+' · '+row.external_id).join(' / '))}</small>`;
  modal('融合演员',`<div class="actor-fusion">
   <p class="studio-note">融合后合并展示作品。原有档案、参演记录及来源 ID 保留，可逐个解除。</p>
   <h3>已关联身份</h3><div class="actor-fusion-members">${identity.members.map(member=>`<div>${person(member)}${member.id===id?'<span>主档案</span>':`<button class="btn-secondary" type="button" data-detach="${member.id}">解除</button>`}</div>`).join('')}</div>
   ${identity.members.length>2?'<button class="btn-secondary" type="button" data-detach="all">解除全部融合</button>':''}
   <form id="fusion-search"><label for="fusion-query">搜索待融合的演员</label><input id="fusion-query" class="field" maxlength="100" type="search" placeholder="输入艺名或别名"><button class="btn-secondary" type="submit">搜索</button><button class="btn-secondary" type="button" id="fusion-radar">查找疑似重复档案</button></form>
   <div id="fusion-results" class="actor-fusion-members"></div><p id="fusion-selected" class="studio-note" aria-live="polite"></p>
   <form id="fusion-commit"><label>主显示名称<input class="field" name="name" maxlength="150" value="${esc(identity.name)}" required></label>
   <label>使用哪个档案的头像<select class="field" name="portrait"></select></label><div id="fusion-portrait-preview"></div>
   <label><input name="confirmed" type="checkbox" required> 我已核对，这些艺名属于同一位演员。</label>
   <div class="studio-modal-actions"><button class="btn-primary" type="submit">保存融合设置</button></div></form></div>`);
  const form=$('fusion-commit'),results=$('fusion-results'),self=$('studio-dialog'),portrait=form.elements.portrait;
  const submit=form.querySelector('[type=submit]');
  let pending=0,searchVersion=0;
  function refreshChoices(){
   const value=portrait.value||String(identity.portrait_id);
   const choices=new Map(identity.members.map(member=>[member.id,member]));
   for(const members of selected.values())for(const member of members)choices.set(member.id,member);
   portrait.replaceChildren(...[...choices.values()].map(member=>new Option(member.name+(member.has_avatar?'':'（暂无头像）'),member.id)));
   portrait.value=choices.has(Number(value))?value:String(id);
   $('fusion-selected').textContent=selected.size?'待加入：'+[...selected.values()].flat().map(member=>member.name).join('、'):'';
   const preview=$('fusion-portrait-preview');preview.replaceChildren();
   if(choices.get(Number(portrait.value))?.has_avatar){
    const image=new Image();image.alt='所选头像';image.src='/api/studio/actors/'+portrait.value+'/avatar?original=true';preview.append(image);
   }
  }
  refreshChoices();portrait.onchange=refreshChoices;
  const search=$('fusion-search');
  function loadMatches(path,radar=false){
   run(async()=>{
    const version=++searchVersion;
    const data=await api(path);
    if(version!==searchVersion||!self.open||!results.isConnected)return;
    const rows=data.items.filter(actor=>!current.has(actor.id));
    results.innerHTML=(radar?`<p class="studio-note">已比较本地档案${data.r18_checked?'及已关联的 R18 艺名':''}。请核对证据与冲突，再决定是否勾选。</p>`:'')+
     (rows.map(actor=>`<label><input type="checkbox" value="${actor.id}" ${selected.has(actor.id)?'checked':''}><strong>${esc(name(actor))}</strong><small>${actor.work_count} 部本地作品</small>${radar?`<small>${esc(actor.confidence)} · 合并展示 ${actor.combined_count} 部，重合 ${actor.shared_count} 部</small><small>${actor.evidence.map(esc).join('；')}</small>${actor.conflicts.length?`<small class="studio-alert">${actor.conflicts.map(esc).join('；')}</small>`:''}`:''}</label>`).join('')||'<p class="studio-note">没有匹配的其他档案。</p>');
    for(const checkbox of results.querySelectorAll('input'))checkbox.onchange=()=>run(async()=>{
     const other=Number(checkbox.value);checkbox.disabled=true;pending++;submit.disabled=true;
     try{
      if(checkbox.checked)selected.set(other,(await api('/api/studio/actors/'+other+'/fusion')).members);
      else selected.delete(other);
      if(form.isConnected)refreshChoices();
     }catch(error){checkbox.checked=selected.has(other);throw error;}
     finally{checkbox.disabled=false;submit.disabled=--pending>0;}
    });
   });
  }
  search.onsubmit=event=>{
   event.preventDefault();
   const query=$('fusion-query').value.trim();
   if(query)loadMatches('/api/studio/actors?'+new URLSearchParams({q:query,page_size:'24'}));
  };
  $('fusion-radar').onclick=()=>loadMatches(endpoint+'/candidates',true);
  const save=async payload=>{
   await api(endpoint,{...payload,confirmed:true},'PUT');
   self.close();localStorage.removeItem('actor-catalog-preview:'+id);await render(id);
  };
  form.onsubmit=event=>{
   event.preventDefault();
   if(pending||form.dataset.saving||!form.reportValidity())return;
   run(async()=>{
    if(!selected.size&&identity.members.length===1)throw Error('请先搜索并选择要融合的演员');
    form.dataset.saving='1';submit.disabled=true;
    try{await save({add:[...selected.keys()],name:form.elements.name.value,portrait_id:Number(portrait.value)});}
    finally{delete form.dataset.saving;submit.disabled=false;}
   });
  };
  for(const button of self.querySelectorAll('[data-detach]'))button.onclick=()=>{
   const remove=button.dataset.detach==='all'?identity.members.filter(row=>row.id!==id):
    identity.members.filter(row=>row.id===Number(button.dataset.detach));
   modal('解除融合',`<p>解除「${esc(remove.map(row=>row.name).join('、'))}」的关联并恢复为独立档案？按这些艺名收录的作品会回到原档案。</p><div class="studio-modal-actions"><button class="btn-secondary" id="fusion-back">返回</button><button class="btn-danger" id="fusion-detach">确认解除</button></div>`);
   $('fusion-back').onclick=()=>run(()=>fusionDialog(id));
   $('fusion-detach').onclick=event=>run(async()=>{
    const control=event.currentTarget;control.disabled=true;
    try{await save({remove:remove.map(row=>row.id)});}finally{control.disabled=false;}
   });
  };
 }
 function portraitMenu(id){
  modal('选择演员头像',`<p class="studio-note">优先查找已启用的 Gfriends。没有可用头像时，会继续查找其他来源。你也可以上传自己的图片。</p><div class="portrait-menu-actions"><button class="btn-primary" id="portrait-search">查找候选头像</button><label class="btn-secondary">从电脑上传头像<input type="file" id="portrait-upload" accept="image/png,image/jpeg,image/webp" hidden></label></div>`);
  $('portrait-search').onclick=()=>beginTask(id,'portraits','portrait-candidates');
  $('portrait-upload').onchange=e=>run(async()=>{
   const file=e.target.files[0];if(!file)return;if(file.size>8*1024*1024)throw Error('请选择小于 8 MB 的图片');
   const content=await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result.split(',')[1]);r.onerror=reject;r.readAsDataURL(file);});
   await api('/api/studio/actors/'+id+'/avatar',{content},'PUT');$('studio-dialog').close();await render(id);bridge().toast('头像已更新');
  });
 }
 function portraitResults(id,r,onBack){
  modal('选择候选头像',`<p class="studio-note">${esc(r.message||'当前头像尚未改变。')} ${r.candidates.length?'请选择一张候选图片，再点击使用。':''}</p><div class="portrait-candidate-grid">${r.candidates.map(c=>`<label class="portrait-candidate"><input type="radio" name="portrait-choice" value="${esc(c.id)}"><img src="/api/studio/actors/${id}/portrait-previews/${enc(r.preview_id)}/${enc(c.id)}" alt="${esc(c.sources.join(' / '))}的演员头像" loading="lazy" decoding="async"><strong>${esc(c.sources.join(' / '))}${c.collection?' · '+esc(c.collection):''}</strong><small>${c.width} × ${c.height}${c.license?' · '+esc(c.license):''}</small></label>`).join('')||'<p class="studio-empty">没有取得可靠候选头像。当前头像保留，可返回头像菜单上传图片。</p>'}</div><div class="studio-modal-actions"><button class="btn-secondary" id="portrait-back">返回头像菜单</button>${r.preferred_only?'<button class="btn-secondary" id="portrait-more">继续查找其他来源</button>':''}<button class="btn-primary" id="portrait-use" disabled>使用所选头像</button></div><details class="studio-details"><summary>来源访问情况</summary>${r.errors.map(e=>`<p>${esc(e)}</p>`).join('')||'<p>本次查询已完成。</p>'}</details>`);
  document.querySelectorAll('[name="portrait-choice"]').forEach(n=>n.onchange=()=>$('portrait-use').disabled=false);
  if($('portrait-more'))$('portrait-more').onclick=()=>beginTask(id,'portraits','portrait-candidates',{all_sources:true},onBack);
  $('portrait-back').onclick=()=>onBack?onBack():portraitMenu(id);$('portrait-use').onclick=()=>run(async()=>{const key=document.querySelector('[name="portrait-choice"]:checked')?.value;if(!key)return;await api('/api/studio/actors/'+id+'/portrait-choice',{preview_id:r.preview_id,candidate_id:key,confirmed:true});localStorage.removeItem(taskKey(id));if(onBack){onBack();return;}$('studio-dialog').close();await render(id);});
 }
 $('studio-dialog')?.addEventListener('close',()=>{generation++;catalogRequest++;catalogCache=null;catalogSearch=null;});
 window.ActorWorkspaceUI={render,portraitMenu,watch,chooseWorks,reviewPortrait:(id,back)=>beginTask(id,'portraits','portrait-candidates',{},back)};
})();
