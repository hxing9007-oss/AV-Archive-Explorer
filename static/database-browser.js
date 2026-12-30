(() => {
 'use strict';
 const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const labels={code:'番号',dvd_id:'原始番号',title:'标题',title_zh:'中文标题',title_ja:'日文标题',title_en:'英文标题',release_date:'发行日期',studio:'制作商',runtime_mins:'时长（分钟）',duration:'时长',id:'ID',name:'名称',name_zh:'中文名',name_ja:'日文名称',name_en:'英文名称',name_kanji:'公开艺名',name_romaji:'罗马字姓名',name_kana:'假名',custom_name:'自定义名称',stage_name:'艺名',actor_id:'演员 ID',actress_id:'女演员 ID',category_id:'分类 ID',kind:'类型',source:'来源',watch_state:'观看状态',rating:'评分',notes:'备注',followed:'关注',occupation:'职业',content_id:'来源作品 ID'};
 const number=value=>value==null?'—':Number(value).toLocaleString('zh-CN');
 const bytes=value=>value>=1024**3?(value/1024**3).toFixed(2)+' GB':(value/1024**2).toFixed(1)+' MB';
 let generation=0,controller=null;
 async function render(node){
  const mine=++generation;controller?.abort();controller=new AbortController();const signal=controller.signal;
  node.innerHTML='<section class="studio-panel db-browser"><div class="db-heading"><div><span class="section-kicker">DATABASE EXPLORER</span><h2>看看数据库里有什么</h2><p class="studio-note">只读浏览 · 每页 20 条 · 图片不自动加载</p></div><span class="studio-badge">轻量浏览</span></div><div id="db-browser-content" role="status">正在读取数据库概况…</div></section>';
  const content=node.querySelector('#db-browser-content');
  const current=()=>mine===generation&&node.isConnected;
  async function request(url,requestSignal=signal){const response=await fetch(url,{cache:'no-store',signal:requestSignal});const data=await response.json();if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'暂时无法读取数据库');return data;}
  try{
   const endpoint='/api/studio/database-browser';
   const databases={
    library:{id:'library',name:'我的资料库'},
    r18:{id:'r18',name:'R18 私人数据库'},
   };
   let selected='',table='',q='',cursor=0,history=[],page=1,revision=0,rowController=null;
   let databaseRevision=0;
   const errorMessage=error=>esc(error.message||'读取失败，请重试');
   const tableLabel=item=>`${item.label} · ${item.name}${item.count==null?'':' ('+number(item.count)+')'}`;
   content.innerHTML='<div class="db-choices"></div><div id="db-explorer"></div>';
   const choices=content.querySelector('.db-choices'),explorer=content.querySelector('#db-explorer');
   choices.innerHTML=Object.values(databases).map(item=>`<button class="db-choice" type="button" data-db-choice="${item.id}" aria-pressed="false"><span>${item.id==='library'?'本机收藏与采集':'离线原始资料'}</span><strong>${esc(item.name)}</strong><small></small><div class="db-mini-counts"></div></button>`).join('');
   function updateChoices(){
    for(const button of choices.querySelectorAll('[data-db-choice]')){
     const item=databases[button.dataset.dbChoice],active=item.id===selected;
     button.classList.toggle('is-active',active);
     button.setAttribute('aria-pressed',String(active));
     const message=item.available?bytes(item.bytes)+' · '+item.tables.length+' 张资料表':item.message||'按需读取';
     button.querySelector('small').textContent=message;
     button.querySelector('.db-mini-counts').innerHTML=(item.statistics||[]).map(stat=>`<i><b>${number(stat.count)}</b>${esc(stat.label)}</i>`).join('');
    }
   }
   choices.querySelectorAll('[data-db-choice]').forEach(button=>button.onclick=()=>{if(button.dataset.dbChoice!==selected)void selectDatabase(button.dataset.dbChoice);});
   async function selectDatabase(identity){
    rowController?.abort();revision++;
    const version=++databaseRevision;
    const active=()=>current()&&version===databaseRevision;
    selected=identity;table='';q='';cursor=0;history=[];page=1;updateChoices();
    explorer.innerHTML='<p role="status">正在读取数据库结构…</p>';
    const query=new URLSearchParams({identity});
    try{
     const data=await request(endpoint+'?'+query+'&statistics=false');
     if(!active())return;
     databases[identity]=data.items[0];updateChoices();
     if(!databases[identity].available)throw Error(databases[identity].message);
     await layout();
     if(active())void loadCounts(identity,query);
    }catch(error){
     if(!active()||error.name==='AbortError')return;
     explorer.innerHTML=`<div class="studio-error">${errorMessage(error)} <button class="btn-secondary" type="button">重新读取</button>${identity==='r18'?'<a class="btn-secondary" href="/center/epoch/theater/database-health?view=private">打开私人数据库设置</a>':''}</div>`;
     explorer.querySelector('button').onclick=()=>selectDatabase(identity);
    }
   }
   async function loadCounts(identity,query){
    const schema=databases[identity];
    try{
     const data=await request(endpoint+'?'+query);
     if(!current()||databases[identity]!==schema||!data.items[0]?.available)return;
     const counts=new Map(data.items[0].tables.map(item=>[item.name,item.count]));
     schema.statistics=data.items[0].statistics;
     for(const item of schema.tables)item.count=counts.get(item.name)??null;
     updateChoices();
     if(selected!==identity)return;
     const schemas=new Map(schema.tables.map(item=>[item.name,item]));
     for(const option of explorer.querySelectorAll('#db-table option')){
      if(schemas.has(option.value))option.textContent=tableLabel(schemas.get(option.value));
     }
     const total=explorer.querySelector('#db-result-total');
     if(total&&schemas.get(table)?.count!=null)total.textContent=number(schemas.get(table).count)+' 条 · ';
    }catch(error){if(error.name!=='AbortError')console.debug('数据库附加统计暂不可用');}
   }
   function layout(){
    const db=databases[selected];
    if(!db.tables.length){explorer.innerHTML='<div class="studio-empty">此数据库尚未找到可浏览的资料表。</div>';return;}
    if(!db.tables.some(t=>t.name===table))table=db.tables[0].name;
    explorer.innerHTML=`<div class="db-location"><span>数据库文件</span><code>${esc(db.path)}</code><small>文件更新时间：${esc(new Date(db.modified_at*1000).toLocaleString())}</small></div><form class="studio-toolbar db-controls"><label>数据表<select class="field" id="db-table">${db.tables.map(t=>`<option value="${esc(t.name)}" ${t.name===table?'selected':''}>${esc(t.label)} · ${esc(t.name)}${t.count==null?'':' ('+number(t.count)+')'}</option>`).join('')}</select></label><label class="db-search-label">检索<input class="field" id="db-query" maxlength="100" value="${esc(q)}" placeholder="番号 / 番号前缀；演员表可查姓名"></label><button class="btn-secondary" type="submit">查询</button><button class="btn-secondary" type="button" id="db-reset">清除</button></form><details class="db-schema"><summary>这张表有哪些字段 <span id="db-field-count"></span></summary><div id="db-fields"></div></details><p class="db-result-status" id="db-result-status" role="status"></p><div id="db-rows"></div><div class="studio-pagination db-pagination"><button class="btn-secondary" id="db-prev" disabled>上一页</button><span id="db-page">第 1 页</span><button class="btn-secondary" id="db-next" disabled>下一页</button></div><section class="db-record" id="db-record" hidden></section>`;
    explorer.querySelector('form').onsubmit=event=>{event.preventDefault();q=explorer.querySelector('#db-query').value.trim();cursor=0;history=[];page=1;load();};
    explorer.querySelector('#db-table').onchange=event=>{table=event.target.value;q='';explorer.querySelector('#db-query').value='';cursor=0;history=[];page=1;load();};
    explorer.querySelector('#db-reset').onclick=()=>{q='';explorer.querySelector('#db-query').value='';cursor=0;history=[];page=1;load();};
    explorer.querySelector('#db-prev').onclick=()=>{cursor=history.pop()??0;page=Math.max(1,page-1);load();};
    return load();
   }
   async function load(){
    const requestId=++revision;rowController?.abort();rowController=new AbortController();const localSignal=rowController.signal;
    const explorer=content.querySelector('#db-explorer');if(!current()||!explorer)return;
    const status=explorer.querySelector('#db-result-status'),rows=explorer.querySelector('#db-rows'),prev=explorer.querySelector('#db-prev'),next=explorer.querySelector('#db-next'),record=explorer.querySelector('#db-record');
    status.textContent='正在读取本页资料…';rows.setAttribute('aria-busy','true');prev.disabled=next.disabled=true;record.hidden=true;
    const schema=databases[selected].tables.find(item=>item.name===table);
    explorer.querySelector('#db-field-count').textContent='('+schema.columns.length+')';
    explorer.querySelector('#db-fields').innerHTML=schema.columns.map(c=>`<span><b>${esc(c.name)}</b><small>${esc(c.type)}${c.primary_key?' · 主键':''}</small></span>`).join('');
    const query=new URLSearchParams({table,cursor:String(cursor),q,page_size:'20'});
    try{
     const data=await request('/api/studio/database-browser/'+selected+'/rows?'+query,localSignal);
     if(!current()||requestId!==revision)return;
     const count=databases[selected].tables.find(item=>item.name===table)?.count;
     status.innerHTML=`<span id="db-result-total">${count==null?'':number(count)+' 条 · '}</span>本页 ${data.items.length} 条${q?' · 已应用检索条件':''}`;
     rows.innerHTML=data.items.length?`<div class="studio-table-wrap"><table class="studio-table db-data-table"><thead><tr>${data.columns.map(c=>`<th>${esc(labels[c]||c)}</th>`).join('')}<th>字段</th></tr></thead><tbody>${data.items.map(row=>`<tr>${data.columns.map(c=>`<td title="${esc(row.values[c]??'')}">${esc(row.values[c]??'—')}</td>`).join('')}<td><button class="db-open-record" data-db-record="${row.row_id}" type="button">展开查看</button></td></tr>`).join('')}</tbody></table></div>`:'<div class="studio-empty">这一页没有匹配资料，可清除检索条件或切换数据表。</div>';
     rows.querySelectorAll('[data-db-record]').forEach(button=>button.onclick=()=>inspect(Number(button.dataset.dbRecord),requestId,localSignal));
     explorer.querySelector('#db-page').textContent='第 '+page+' 页';prev.disabled=!history.length;next.disabled=!data.has_more;
     next.onclick=()=>{history.push(cursor);cursor=data.next_cursor;page++;load();};
    }catch(error){if(error.name==='AbortError'||!current()||requestId!==revision)return;status.textContent=error.message;rows.innerHTML=`<div class="studio-error">${errorMessage(error)}<button class="btn-secondary" id="db-retry" type="button">重试本页</button></div>`;rows.querySelector('#db-retry').onclick=load;prev.disabled=!history.length;}
    finally{if(current()&&requestId===revision)rows.removeAttribute('aria-busy');}
   }
   let detailRevision=0;
   async function inspect(rowId,requestId,localSignal){
    const detailId=++detailRevision,record=content.querySelector('#db-record');record.hidden=false;record.innerHTML='<p role="status">正在读取这条记录…</p>';
    try{
     const data=await request('/api/studio/database-browser/'+selected+'/record?'+new URLSearchParams({table,row_id:String(rowId)}),localSignal);
     if(!current()||requestId!==revision||detailId!==detailRevision)return;
     record.innerHTML=`<header><div><span class="section-kicker">RECORD PREVIEW</span><h3>记录字段 <small>#${data.row_id}</small></h3></div><button class="btn-secondary" id="db-record-close" type="button">收起</button></header><dl>${data.fields.map(field=>`<div><dt>${esc(labels[field.name]||field.name)}<code>${esc(field.name)}</code></dt><dd>${esc(field.value??'（空）')}${field.truncated?'<small>内容较长，仅预览前 4000 字。</small>':''}</dd></div>`).join('')}</dl>`;
     record.querySelector('#db-record-close').onclick=()=>record.hidden=true;record.scrollIntoView({block:'nearest',behavior:'auto'});
    }catch(error){if(error.name!=='AbortError'&&current()&&detailId===detailRevision)record.innerHTML=`<p class="studio-error">${errorMessage(error)}</p>`;}
   }
   await selectDatabase('library');
  }catch(error){if(error.name==='AbortError'||!current())return;content.innerHTML=`<div class="studio-error">${esc(error.message)}<button class="btn-secondary" id="db-overview-retry" type="button">重新读取</button></div>`;content.querySelector('button').onclick=()=>render(node);}
 }
 window.DatabaseBrowserUI={render,stop:()=>{generation++;controller?.abort();}};
})();
