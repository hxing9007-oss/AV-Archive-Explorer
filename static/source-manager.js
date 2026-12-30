(() => {
 'use strict';const $=id=>document.getElementById(id),esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),enc=encodeURIComponent;
 const labels={available:'元数据可用',partial:'部分资料',unchecked:'未验证',restricted:'访问受限',network_error:'网络错误',timeout:'超时',server_error:'来源故障',credentials_required:'需要本人授权',not_found:'未找到此作品',actor_not_found:'未找到演员',mismatch:'番号不匹配',parse_error:'解析失败',rate_limited:'限流',unsupported:'当前方式不支持',disabled:'已停用',cooldown:'冷却结束时间待核对',robots_forbidden:'访问规则禁止'};
 const fieldNames={title:'标题',cover_url:'封面地址',release_date:'发行日',actors:'演员',studio:'制作商',publisher:'发行商',duration:'时长',series:'系列',genres:'分类',description:'简介',director:'导演'};
 async function api(url,data,method='POST'){const r=await fetch(url,{cache:'no-store',...(data===undefined?{}:{method,headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})});const d=await r.json();if(!r.ok)throw Error(typeof d.detail==='string'?d.detail:'操作未完成');return d;}
 function error(e){const n=$('studio-dialog').open?$('studio-dialog-status'):$('source-manager-status');if(n)n.textContent=e.message;}
 async function run(fn){try{await fn();}catch(e){error(e);}}
 const dialog=(title,html)=>window.StudioBridge.dialog(title,html),modes=s=>(s.query_modes||[]).filter(m=>['code','actor'].includes(m));
 async function watch(id,render){while($('studio-dialog').open){const d=await api('/api/studio/tasks/'+enc(id));$('studio-dialog-status').textContent=d.message||'正在检查…';if(['queued','running','paused','cancelling'].includes(d.state)){await new Promise(r=>setTimeout(r,600));continue;}if(d.state!=='completed')throw Error(d.message||'检查未完成');await render(d.result||{});return;}}
 function addAvatarSources(node){
  const panel=document.createElement('section');
  panel.className='studio-panel';
  panel.innerHTML=`<header><div><span class="section-kicker">PORTRAIT SOURCES</span><h2>头像</h2></div></header>
   <article class="source-row portrait-source-row"><div class="source-row-main"><strong>Gfriends</strong>
   <small><a href="https://github.com/gfriends/gfriends" target="_blank" rel="noopener noreferrer">github.com/gfriends/gfriends</a></small>
   <p data-portrait-state>正在读取头像源状态…</p><small data-portrait-message></small></div>
   <div class="source-row-actions"><button class="btn-secondary" data-portrait-switch disabled>启用</button>
   <button class="btn-secondary" data-portrait-check>检测头像源</button><button class="btn-primary" data-portrait-fill>补全缺失头像</button></div></article>
   <p class="studio-note">按在库艺名和已确认别名查找。补全仅处理缺失或损坏的头像，其他已启用的头像来源仍可参与补全。</p>
   <div class="studio-progress" data-portrait-progress hidden role="progressbar" aria-label="头像任务进度"><span></span></div>
   <p role="status" data-portrait-result></p>`;
  node.append(panel);
  const get=key=>panel.querySelector('[data-portrait-'+key+']');
  const toggle=get('switch'),check=get('check'),fill=get('fill'),progress=get('progress'),result=get('result');
  const endpoint='/api/studio/avatar-sources/gfriends';
  let state,busy=false;
  const disabled=()=>{toggle.disabled=busy||!state;check.disabled=fill.disabled=busy;};
  const draw=async()=>{
   state=await api(endpoint);
   const statuses={available:'索引可用',cached:'更新失败，使用现有索引',unavailable:'连接或解析失败',unchecked:'尚未检测'};
   get('state').textContent=(state.enabled?'已启用':'已停用')+' · '+(statuses[state.state]||state.state);
   get('message').textContent=[state.message,state.count?`索引包含 ${state.count.toLocaleString()} 个头像文件`:'',
    state.checked_at?'最近检测 '+new Date(state.checked_at*1000).toLocaleString('zh-HK'):''].filter(Boolean).join(' · ');
   toggle.textContent=state.enabled?'停用':'启用';
   toggle.setAttribute('aria-pressed',String(state.enabled));
   disabled();
  };
  function invoke(action){
   if(busy)return;
   busy=true;disabled();result.textContent='';
   Promise.resolve().then(action).catch(e=>{result.textContent=e.message;}).finally(()=>{busy=false;disabled();});
  }
  async function track(endpoint,isFill){
   progress.hidden=false;progress.firstElementChild.style.width='0%';progress.removeAttribute('aria-valuenow');
   result.textContent=isFill?'正在启动头像补全任务…':'正在检测 Gfriends 头像索引…';
   try{
    const task=await api(endpoint,{});
    while(panel.isConnected){
     const value=await api('/api/studio/tasks/'+enc(task.id)),total=value.total||0,done=value.done||0;
     if(total){
      const percent=Math.min(100,Math.round(done*100/total));
      progress.firstElementChild.style.width=percent+'%';progress.setAttribute('aria-valuenow',percent);
     }
     result.textContent=(value.message||'正在处理…')+(total?` · ${done} / ${total}`:'');
     if(['queued','running','paused','cancelling'].includes(value.state)){
      await new Promise(resolve=>setTimeout(resolve,650));continue;
     }
     if(value.state==='completed'&&isFill&&value.result){
      const {downloaded,cached,failed}=value.result;
      result.textContent=`补全完毕 · 成功 ${downloaded} · 失败 ${failed} · 跳过 ${cached}`;
     }
     if(value.state==='completed'&&!isFill&&value.result)result.textContent=value.result.message;
     await draw();return;
    }
   }finally{progress.hidden=true;}
  }
  toggle.onclick=()=>invoke(async()=>{await api(endpoint,{enabled:!state.enabled},'PUT');await draw();});
  check.onclick=()=>invoke(()=>track(endpoint+'/check',false));
  fill.onclick=()=>invoke(()=>track('/api/studio/actor-avatars',true));
  draw().catch(e=>{get('state').textContent=e.message;});
 }
 function followAccess(panel,items){
  const fallback=new Map(items.map(item=>[item.id,item]));
  const media=panel.querySelector('[data-r18-media]');
  let snapshot,receivedAt=0,nextPoll=0,pending=false;
  const set=(element,value)=>{if(element.textContent!==value)element.textContent=value;};
  const date=new Intl.DateTimeFormat('zh-HK',{year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'});
  const stamp=value=>value?date.format(new Date(value*1000)):'未知';
  function display(row,state,elapsed,last={}){
   if(!state)return;
   const remaining=state.ends_at?Math.max(0,Math.ceil(state.ends_at-elapsed)):0;
   const mode=state.state==='cooldown'&&!remaining?'ready':state.state;
   const tested=state.last_test||{};
   let text,reason='';
   if(mode==='cooldown'){
    const days=Math.floor(remaining/86400),hours=Math.floor(remaining/3600)%24;
    text='冷却中，剩余 '+(days?days+' 天 ':'')+(hours?hours+' 小时 ':'')+Math.floor(remaining/60)%60+' 分 '+remaining%60+' 秒';
    reason=state.reason;
   }else if(mode==='ready'){
    text='可以重新尝试';reason=state.reason?'上次冷却原因 · '+state.reason:'';
   }else if(mode==='manual_required'){
    text='已暂停自动访问，待人工核对';
    reason=[state.http_status?'HTTP '+state.http_status:'',state.reason].filter(Boolean).join(' · ');
   }else if(mode==='unknown_end'){
    text='冷却记录 · 结束时间未知';reason=state.reason;
   }else if(mode==='disabled'){
    text='自动访问已停用';reason=tested.reason;
   }else{
    const kind=tested.state;
    if(last.state==='credentials_required'){text=labels.credentials_required;reason=last.last_error;}
    else if(tested.http_status===404||/HTTP\s*404/i.test(tested.reason||'')){text='资源未找到（HTTP 404）';reason=tested.reason;}
    else if(kind==='mismatch'||(tested.reason||'').includes('番号与输入不一致')){text='番号不匹配';reason=tested.reason;}
    else if(row===media)text='当前无已记录的访问暂停';
    else{
     text=labels[kind==='unchecked'?last.state:kind]||kind||'未验证';
     if(kind==='cooldown'&&state.state==='idle'){text='当前无冷却';}
     else reason=tested.reason;
    }
   }
   set(row.querySelector('[data-source-access]'),text);
   set(row.querySelector('[data-source-reason]'),[tested.checked_at||last.checked_at?'最近实测 '+(tested.checked_at||last.checked_at):'',reason].filter(Boolean).join(' · '));
   const window=row.querySelector('[data-source-window]');
   window.hidden=!state.ends_at;
   set(window,state.ends_at?'开始 '+stamp(state.started_at)+' · 结束 '+stamp(state.ends_at):'');
  }
  function paint(){
   if(!snapshot)return;
   const now=snapshot.server_time+(performance.now()-receivedAt)/1000;
   for(const row of panel.querySelectorAll('[data-source-id]'))display(row,snapshot.items[row.dataset.sourceId],now,fallback.get(row.dataset.sourceId));
   display(media,snapshot.r18_images,now);
  }
  async function poll(){
   if(pending||document.hidden)return;
   pending=true;nextPoll=performance.now()+20000;
   try{
    const data=await api('/api/studio/public-sources/access-status');
    if(!panel.isConnected)return;
    snapshot=data;receivedAt=performance.now();paint();
   }catch{
    if(!snapshot&&panel.isConnected)set(media.querySelector('[data-source-access]'),'暂时无法读取网络状态');
   }finally{pending=false;}
  }
  const timer=setInterval(()=>{
   if(!panel.isConnected||!media.isConnected){clearInterval(timer);return;}
   if(document.hidden)return;
   paint();if(performance.now()>=nextPoll)poll();
  },1000);
  poll();
 }

 async function policyPanel(){const p=await api('/api/studio/enrichment-settings');return `<details class="studio-details"><summary>元数据查询与补全策略</summary><form id="enrichment-settings"><p class="studio-note">本地资料和私人库优先；只补缺失字段，保留可信原值。完整度反映元数据字段，不代表封面已下载成功。</p><div class="studio-form-grid"><label>默认查询<select name="default_mode" class="field"><option value="smart" ${p.default_mode==='smart'?'selected':''}>智能补全</option><option value="quick" ${p.default_mode==='quick'?'selected':''}>快速查询</option></select></label><label>最低完整度（%）<input class="field" name="threshold" type="number" min="0" max="100" value="${p.threshold}"></label><label>单次最多查询来源<input class="field" name="max_sources" type="number" min="1" max="16" value="${p.max_sources}"></label><label>总时间预算（秒）<input class="field" name="total_timeout" type="number" min="3" max="180" value="${p.total_timeout}"></label></div><label class="video-confirm"><input type="checkbox" name="optional_fields" ${p.optional_fields?'checked':''}>在预算内补充可选元数据字段</label><details class="studio-details"><summary>字段权重与核心字段</summary><label class="video-label">字段权重 JSON<textarea class="field" name="weights" rows="4">${esc(JSON.stringify(p.weights))}</textarea></label><label class="video-label">核心字段（逗号分隔）<input class="field" name="core_fields" value="${esc(p.core_fields.join(','))}"></label></details><button class="btn-secondary">保存补全策略</button></form></details>`;}
 const endpoint='/api/studio/public-sources',siteStates={available:'可用',unavailable:'不可用',pending:'待验证',paused:'已暂停'};
 const nameFields=keys=>(keys||[]).map(key=>fieldNames[key]||({sample_images:'剧照',title_ja:'日文标题',summary_original:'简介',large_cover_url:'高清封面'})[key]||key).join('、');
 function host(url){try{return new URL(url).hostname;}catch{return '待核实';}}
 function link(url){return /^https?:\/\//i.test(url||'')?'<a href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">'+esc(host(url))+'</a>':'待核实';}
 const choicesFor=(items,all)=>'<option value="">'+all+'</option>'+items.map(([key,name])=>'<option value="'+esc(key)+'">'+esc(name)+'</option>').join('');
 const viewState=new WeakMap();
 async function render(node){
  const data=await api(endpoint);if(!node.isConnected)return;
  let shell=node.querySelector('[data-websites]');
  if(!shell){node.replaceChildren();shell=document.createElement('section');shell.dataset.websites='';shell.className='studio-panel';node.append(shell);addAvatarSources(node);}
  const previous=viewState.get(node)||{tab:'sites',catalog:{},mapping:{}};
  viewState.set(node,previous);
  shell.innerHTML='<header><h2>公开网站</h2><button class="btn-primary" type="button" id="public-source-add">＋ 添加数据源</button></header>'+
   '<div class="studio-tabs"><button type="button" data-public-view="sites">网站管理</button><button type="button" data-public-view="mapping">番号与厂商映射</button></div>'+
   '<p id="source-manager-status" role="status"></p><div data-public-content></div>'+await policyPanel();
  const mount=shell.querySelector('[data-public-content]');
  $('public-source-add').onclick=()=>editor(node,data);
  const makers=data.items.filter(x=>x.official).map(x=>[x.id,x.name]);
  const show=async tab=>{
   previous.tab=tab;
   shell.querySelectorAll('[data-public-view]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.publicView===tab)));
   if(tab==='mapping'){await mappingPanel(mount,makers,previous.mapping);return;}
   mount.innerHTML='<div class="studio-filter-grid"><label>搜索网站<input class="field" data-site-search placeholder="名称、域名、番号前缀"></label>'+
    '<label>厂商<select class="field" data-site-maker>'+choicesFor(makers,'全部厂商')+'</select></label>'+
    '<label>网站类别<select class="field" data-site-kind>'+choicesFor([['official','厂商官网'],['general','通用资料源']],'全部类别')+'</select></label>'+
    '<label>状态<select class="field" data-site-state>'+choicesFor(Object.entries(siteStates),'全部状态')+'</select></label></div>'+
    '<p class="studio-note" data-site-count role="status"></p><div data-site-results></div>'+
    '<aside class="studio-note" data-r18-media><strong>DMM 图片服务器</strong><p data-source-access>正在读取网络状态…</p><small data-source-reason></small><small data-source-window hidden></small></aside>'+
    (data.deleted_builtin_sources.length?'<details class="studio-details"><summary>已移除的内置来源</summary>'+data.deleted_builtin_sources.filter(s=>!makers.some(([id])=>id===s.id)).map(s=>'<button type="button" class="btn-secondary" data-restore="'+esc(s.id)+'">恢复 '+esc(s.name)+'</button>').join('')+'</details>':'');
   const filters=[...mount.querySelectorAll('[data-site-search],[data-site-maker],[data-site-kind],[data-site-state]')];
   ['q','maker','kind','state'].forEach((key,i)=>filters[i].value=previous.catalog[key]||'');
   const list=mount.querySelector('[data-site-results]');
   function draw(){
    const [q,maker,kind,state]=filters.map(input=>input.value);
    previous.catalog={q,maker,kind,state};
    const term=q.trim().toLowerCase();
    const current=data.items.filter(s=>(!maker||s.id===maker)&&(!kind||s.official===(kind==='official')||!s.official&&kind==='general')&&
     (!state||s.availability===state)&&(!term||[s.name,s.base_url,...(s.prefixes||[])].join(' ').toLowerCase().includes(term)));
    mount.querySelector('[data-site-count]').textContent=current.length+' 个网站';
    list.innerHTML=current.map(s=>{
     const key=esc(s.id),test=s.query_tests?.code||{};
     const button=(title,action,secondary=true)=>'<button type="button" class="'+(secondary?'btn-secondary':'btn-danger')+'" data-'+action+'="'+key+'">'+title+'</button>';
     return '<article class="source-row public-website-row" data-source-id="'+key+'"><div class="source-row-main"><strong>'+esc(s.name)+'</strong>'+
      '<small>'+link(s.base_url)+' · '+(s.official?'厂商官网':'通用资料源')+'</small>'+
      '<p><span class="studio-badge">'+siteStates[s.availability]+'</span> <span data-source-access>'+esc(labels[s.state]||s.state)+'</span></p>'+
      (s.prefixes?.length?'<p class="public-prefixes">候选前缀 · '+esc(s.prefixes.join('、'))+'</p>':'')+
      '<small data-source-reason>'+esc(s.checked_at||'尚未检测')+'</small><small data-source-window hidden></small>'+
      '<details><summary>检测与支持字段</summary><p>找到作品　'+(s.found_work?'有记录':'暂无记录')+
      ' · 最近检测　'+esc(s.checked_at||'尚未检测')+'</p><p>实测字段　'+esc(nameFields(s.detected_fields)||'暂无')+
      '</p><p>适配器声明　'+esc(nameFields(s.supported_fields)||'待验证')+'</p><p>'+esc(s.last_error||'暂无异常记录')+'</p>'+
      (test.image_error?'<p>图片验证　'+esc(test.image_error)+'</p>':'')+'</details></div>'+
      '<div class="source-row-actions">'+button('检测网站','test')+button(s.enabled?'暂停':'启用','enable')+
      (s.official?'':button('编辑','edit')+button('删除','remove',false))+'</div></article>';
    }).join('')||'<p class="studio-note">没有符合条件的网站</p>';
   }
   draw();filters.forEach(input=>input.addEventListener(input.type==='search'||input.tagName==='INPUT'?'input':'change',draw));
   list.onclick=e=>{const b=e.target.closest('button');if(!b)return;const s=data.items.find(item=>Object.values(b.dataset).includes(item.id));if(!s)return;
    if(b.dataset.test)test(node,s);
    if(b.dataset.edit)editor(node,data,s);
    if(b.dataset.enable)run(async()=>{await api(endpoint+'/'+enc(s.id)+'/enabled',{enabled:!s.enabled},'PUT');await render(node);});
    if(b.dataset.remove&&confirm('删除这个公开网站配置？已保存的作品资料保留。'))run(async()=>{await api('/api/studio/metadata-sources/'+enc(s.id),{confirmed:true},'DELETE');await render(node);});
   };
   mount.querySelectorAll('[data-restore]').forEach(b=>b.onclick=()=>run(async()=>{await api('/api/studio/metadata-sources/'+enc(b.dataset.restore)+'/restore',{confirmed:true});await render(node);}));
   followAccess(shell,data.items);
  };
  shell.querySelectorAll('[data-public-view]').forEach(button=>button.onclick=()=>run(()=>show(button.dataset.publicView)));
  $('enrichment-settings').onsubmit=e=>{e.preventDefault();const f=e.currentTarget;run(async()=>{await api('/api/studio/enrichment-settings',{default_mode:f.elements.default_mode.value,threshold:Number(f.elements.threshold.value),max_sources:Number(f.elements.max_sources.value),total_timeout:Number(f.elements.total_timeout.value),optional_fields:f.elements.optional_fields.checked,weights:JSON.parse(f.elements.weights.value),core_fields:f.elements.core_fields.value.split(',').map(s=>s.trim()).filter(Boolean)},'PUT');$('source-manager-status').textContent='补全策略已保存。';});};
  await show(previous.tab);
 }
 async function mappingPanel(mount,makers,state){
  mount.innerHTML='<form data-identify class="studio-toolbar"><label class="studio-grow video-label">番号识别测试<input class="field" name="q" value="'+esc(state.code||'')+'" placeholder="例如 SSIS-123" required></label><button class="btn-primary">本地识别</button></form>'+
    '<div data-identify-result role="status"></div><form data-map-filters class="studio-filter-grid">'+
    '<label>前缀、番号或英文厂商<input class="field" name="q"></label><label>厂商<select class="field" name="maker">'+choicesFor(makers,'全部厂商')+'</select></label>'+
    '<label>置信度<select class="field" name="confidence">'+choicesFor([['high','高'],['uncertain','待识别']],'全部')+'</select></label>'+
    '<label>最少作品数<input class="field" type="number" name="minimum" min="0" value="0"></label>'+
    '<label>排序<select class="field" name="sort"><option value="works">作品数</option><option value="confidence">置信度</option><option value="prefix">番号前缀</option></select></label>'+
    '<label class="video-confirm"><input type="checkbox" name="conflicts">仅多厂商</label><button class="btn-secondary">筛选映射</button></form>'+
    '<p class="studio-note" data-map-status role="status"></p><div class="studio-table-wrap" data-map-result></div><div class="studio-toolbar" data-map-nav></div>';
  const form=mount.querySelector('[data-map-filters]'),result=mount.querySelector('[data-map-result]');
  Object.entries(state.filters||{}).forEach(([key,value])=>{if(form.elements[key])form.elements[key].value=value;});
  form.elements.conflicts.checked=!!state.conflicts;
  const confidence=value=>value==='high'?'高':'待识别';
  const identify=mount.querySelector('[data-identify]'),output=mount.querySelector('[data-identify-result]');
  identify.onsubmit=e=>{e.preventDefault();state.code=identify.elements.q.value;const button=e.submitter||identify.querySelector('button');button.disabled=true;
    run(async()=>{try{const r=await api(endpoint+'/identify?q='+enc(state.code));output.innerHTML='<section class="public-identify-result"><h3>'+esc(r.code)+' · '+esc(r.manufacturer)+'</h3>'+
      '<p>证据　'+esc(r.basis)+' · '+confidence(r.confidence)+(r.conflict?' · 版本有冲突':'')+'</p>'+
      '<ol><li>本地 R18　'+(r.exact?'有明确番号或 CID 记录':'未找到确切作品')+(r.local_fields.length?' · '+esc(nameFields(r.local_fields)):'')+
      (r.r18_error?' · '+esc(r.r18_error):'')+'</li><li>厂商官网　'+(r.official_reason?esc(r.official_reason):link(r.website))+'</li><li>通用资料源　'+
      esc(r.unified_sources.map(x=>x.name).join('、')||'没有符合条件的来源')+'</li></ol></section>';}finally{button.disabled=false;}});};
  let request=0;
  async function load(page=1){
   const ticket=++request,values=Object.fromEntries(new FormData(form));delete values.conflicts;
   state.filters=values;state.conflicts=form.elements.conflicts.checked;
   const query=new URLSearchParams({...values,minimum:values.minimum||'0',conflicts:String(state.conflicts),page:String(page)});
   const response=await api(endpoint+'/mapping?'+query);if(ticket!==request||!result.isConnected)return;
   const label={current:response.total+' 个匹配前缀',unconfigured:'R18 私人库未启用',stale:'R18 版本已变更，正在等待该版本的厂商统计',unavailable:'暂无可读取的 R18 厂商统计'};
   mount.querySelector('[data-map-status]').textContent=label[response.state];
   result.innerHTML='<table class="studio-table"><thead><tr><th>前缀</th><th>识别厂商</th><th>R18 作品数</th><th>置信度与分布</th><th>官网状态</th></tr></thead><tbody>'+
    response.items.map(r=>'<tr><td><strong>'+esc(r.prefix)+'</strong></td><td>'+esc(r.name)+'</td><td>'+r.works.toLocaleString()+'</td><td><details><summary>'+
     confidence(r.confidence)+' · '+(r.purity*100).toFixed(1)+'%'+(r.conflict?' · 多厂商':'')+'</summary><p>'+esc(r.basis)+'</p><ul>'+
     r.candidates.map(c=>'<li>'+esc(c.name)+' · '+c.count.toLocaleString()+' 部 · '+(c.share*100).toFixed(1)+'% '+
       esc(Object.entries(c.decades).map(([year,count])=>year+'0 年代 '+count+' 部').join('、'))+'</li>').join('')+'</ul></details></td><td>'+
     link(r.site)+' · '+siteStates[r.site_status]+'</td></tr>').join('')+'</tbody></table>';
   const nav=mount.querySelector('[data-map-nav]');
   nav.innerHTML='<button class="btn-secondary" type="button" '+(page<=1?'disabled':'')+'>上一页</button><span>第 '+page+' 页</span><button class="btn-secondary" type="button" '+(page*24>=response.total?'disabled':'')+'>下一页</button>';
   nav.querySelectorAll('button').forEach((b,i)=>b.onclick=()=>run(()=>load(page+(i?1:-1))));
  }
  form.onsubmit=e=>{e.preventDefault();run(()=>load());};
  await load();
 }
 function editor(node,data,source=null){const s=source?.options||{};dialog(source?'编辑公开数据源':'添加数据源 · 先去重和实测',`<form id="public-source-editor">${!source?`<label class="video-label">已实现的来源或自定义<select class="field" id="source-preset"><option value="">自定义公开来源</option>${data.presets.map(p=>`<option value="${esc(p.id)}">${esc(p.name)}${p.present?'（已存在）':''}${p.requires_auth?' · 需要授权':''}</option>`).join('')}</select></label>`:''}<div class="studio-form-grid"><label>名称<input class="field" name="name" value="${esc(s.name||'')}" required></label><label>公开基础地址<input class="field" name="base_url" value="${esc(s.base_url||'')}" type="url" required></label></div><details class="studio-details"><summary>自定义模板与解析字段（内置适配器无需填写）</summary>${['lookup_template','actor_search_template','catalog_template','items_path','actor_items_path','has_more_path','total_path'].map(k=>`<label class="video-label">${k}<input class="field" name="${k}" value="${esc(s[k]||'')}"></label>`).join('')}<label class="video-label">格式<select name="kind" class="field"><option value="html">HTML 结构化元数据</option><option value="json" ${s.kind==='json'?'selected':''}>JSON</option></select></label>${['field_map','profile_map','catalog_map'].map(k=>`<label class="video-label">${k}<textarea class="field" name="${k}">${esc(JSON.stringify(s[k]||{}))}</textarea></label>`).join('')}</details><label class="video-confirm"><input name="permitted" type="checkbox" ${s.permitted?'checked':''}>已核对来源允许公开元数据查询，遇到访问限制时停止</label>${source?'<button class="btn-primary">保存修改</button>':'<div class="studio-form-grid"><label>实测方式<select name="test_mode" class="field"><option value="code">番号查询</option><option value="actor">姓名查询（需来源支持）</option></select></label><label>用于验证的真实查询<input name="test_query" class="field" value="SSIS-001" required></label></div><button class="btn-primary">检查重复并测试可用性</button>'}</form><div id="public-source-check-result" role="status"></div>`);
  const form=$('public-source-editor');if(!source)$('source-preset').onchange=e=>{const p=data.presets.find(p=>p.id===e.target.value);if(p){form.elements.name.value=p.name;form.elements.base_url.value=p.base_url;}};
  form.onsubmit=e=>{e.preventDefault();run(async()=>{const values={name:form.elements.name.value,base_url:form.elements.base_url.value,permitted:form.elements.permitted.checked,enabled:source?.enabled??true,kind:form.elements.kind.value};for(const k of ['lookup_template','actor_search_template','catalog_template','items_path','actor_items_path','has_more_path','total_path'])values[k]=form.elements[k].value;for(const k of ['field_map','profile_map','catalog_map'])values[k]=JSON.parse(form.elements[k].value||'{}');if(source){await api('/api/studio/public-sources/'+enc(source.id),values,'PUT');$('studio-dialog').close();await render(node);return;}const button=form.querySelector('button');button.disabled=true;try{const task=await api('/api/studio/public-sources/check-add',{adapter_id:$('source-preset').value,source:values,mode:form.elements.test_mode.value,query:form.elements.test_query.value});await watch(task.id,async result=>{const target=$('public-source-check-result');if(!target)return;if(result.duplicate){target.innerHTML='<p class="studio-alert">'+esc(result.message)+' 已有来源：'+esc(result.existing.name)+'</p>';return;}target.innerHTML=`<section class="studio-panel"><h3>${result.success?'真实资料验证通过':'未能验证可用'}</h3><p>${esc(result.message)}</p><p>${esc(result.code||'')} ${esc(result.title||'')}</p><p>${esc((result.actors||[]).join(' / '))}</p><button class="${result.success?'btn-primary':'btn-secondary'}" id="public-source-confirm">${result.success?'确认添加此来源':'仅保存为停用来源'}</button></section>`;$('public-source-confirm').onclick=()=>run(async()=>{await api('/api/studio/public-sources/add',{preview_id:result.preview_id,enabled:!!result.success,confirmed:true});$('studio-dialog').close();await render(node);});});}finally{if(button.isConnected)button.disabled=false;}});};
 }
 function test(node,source){
 const modesList=modes(source),noLookup=source.official&&!modesList.length;
 dialog('检测网站 · '+source.name,'<p class="studio-note">联网检测遵守当前访问规则、限流与冷却。'+(noLookup?'当前只核对公开站点可达性。':'同时核对番号、解析字段和候选图片。')+'</p><form id="source-data-test">'+
 (noLookup?'':('<div class="studio-form-grid"><label>方式<select class="field" name="mode">'+modesList.map(m=>'<option value="'+m+'">'+(m==='code'?'番号查询':'姓名查询')+'</option>').join('')+'</select></label><label>真实查询<input class="field" name="query" value="'+esc(source.test_example||'')+'" required></label></div>'))+
 '<button class="btn-primary" '+(!modesList.length&&!noLookup?'disabled':'')+'>开始联网检测</button></form><div id="source-data-test-result" role="status"></div>');
 $('source-data-test').onsubmit=e=>{e.preventDefault();const f=e.currentTarget;const button=e.submitter;button.disabled=true;
 run(async()=>{try{const t=await api(endpoint+'/'+enc(source.id)+'/test',{mode:f.elements.mode?.value||'code',query:f.elements.query?.value||'站点可达性'});
 await watch(t.id,async r=>{
 $('source-data-test-result').innerHTML='<section class="studio-panel"><strong>'+esc(r.message)+'</strong>'+
 '<p>站点响应　'+(r.accessed?'已读取':'未读取')+' · 作品解析　'+(r.parsed?'通过':'未通过')+' · 图片解码　'+(r.image_verified?'通过':r.image_error?'未通过':'未验证')+'</p>'+
 '<p>'+esc(r.code||'')+' '+esc(r.title||'')+'</p><p>'+esc(nameFields(r.fields))+'</p>'+
 (r.image_error?'<p>'+esc(r.image_error)+'</p>':'')+'</section>';await render(node);
 });}finally{button.disabled=false;}});
 };
 }
 window.SourceManager={render};
})();
