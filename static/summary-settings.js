(() => {
 'use strict';
 const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 async function request(url,options={}){const response=await fetch(url,{cache:'no-store',...options}),data=await response.json();if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'翻译设置暂时不可用');return data;}
 function glossary(section){
  const base='/api/studio/translation-glossary',panel=document.createElement('details');
  panel.className='studio-details';
  panel.innerHTML=`<summary>翻译词库与演员艺名记忆</summary>
   <p class="studio-note">用于后续本地翻译。已有译文默认保留。</p>
   <div class="studio-toolbar"><input class="field" type="search" aria-label="搜索词条" placeholder="搜索原词、译名或别名"><button type="button" class="btn-secondary" data-find>搜索</button><button type="button" class="btn-secondary" data-add>新增词条</button></div>
   <p class="studio-note" data-defaults></p><p role="status" class="studio-note"></p><div data-entries></div>
   <div class="studio-toolbar"><button type="button" class="btn-secondary" data-prev>上一页</button><button type="button" class="btn-secondary" data-next>下一页</button></div>
   <form class="studio-panel" hidden><div class="studio-form-grid">
    <label>类别<select class="field" name="kind"><option value="term">术语</option><option value="actor">演员艺名</option></select></label>
    <label>日文原词<input class="field" name="ja" required maxlength="160"></label><label>中文译名<input class="field" name="zh" required maxlength="160"></label>
    <label data-actor-field>假名<input class="field" name="kana" maxlength="160"></label><label data-actor-field>罗马音<input class="field" name="romaji" maxlength="160"></label>
    <label data-actor-field>历史别名，用逗号分隔<input class="field" name="aliases" maxlength="1200"></label>
    <label data-actor-field>搜索本地演员<input class="field" name="actorQuery" maxlength="100"><button type="button" class="btn-secondary" data-actors>查找</button></label>
    <label data-actor-field>关联档案<select class="field" name="actor"></select></label>
   </div><div class="studio-toolbar"><button class="btn-primary" type="submit">保存词条</button><button class="btn-secondary" type="button" data-cancel>取消</button></div></form>
   <details class="studio-details"><summary>按番号重译历史自动译文</summary><form data-history>
    <p class="studio-note">只重译匹配当前词库的中文自动译文，原文、人工校对及锁定字段会保留。</p>
    <div class="studio-toolbar"><input class="field" name="code" aria-label="作品番号" required maxlength="64" placeholder="作品番号"><button class="btn-secondary" type="submit">重新翻译</button></div>
    <label class="video-confirm"><input type="checkbox" required> 确认更新这部作品的历史自动译文</label><p class="studio-note" role="status"></p>
   </form></details>`;
  section.append(panel);
  const find=selector=>panel.querySelector(selector),form=find('form'),fields=form.elements;
  const list=find('[data-entries]'),status=find('[role=status]'),search=find('input[type=search]');
  let page=1,editing=null,version=0,actorVersion=0,busy=false;
  const note=value=>{status.textContent=value;};
  function action(text,handler){const button=document.createElement('button');button.type='button';button.className='btn-secondary';button.textContent=text;button.onclick=handler;return button;}
  async function load(){
   const current=++version;
   try{
    const result=await request(base+'?'+new URLSearchParams({q:search.value,page}));
    if(current!==version||!panel.isConnected)return;
    const pages=Math.max(1,Math.ceil(result.total/25));
    if(page>pages){page=pages;return load();}
    find('[data-defaults]').textContent='内置术语 · '+Object.entries(result.defaults).map(([ja,zh])=>ja+' / '+zh).join('　');
    find('[data-prev]').disabled=page===1;find('[data-next]').disabled=page===pages;
    list.replaceChildren(...result.items.map(row=>{
     const line=document.createElement('div');line.className='studio-toolbar';
     const label=document.createElement('span');label.textContent=row.ja+' / '+row.zh+(row.kind==='actor'?' · 演员艺名':' · 术语');
     line.append(label,action('编辑',()=>edit(row)),action('删除',()=>{
      if(busy||!confirm('删除这条翻译词条？已保存译文会保留。'))return;
      void save(base+'/'+row.id+'?confirmed=true','DELETE');
     }));return line;
    }));
    note(result.total?`${result.total} 条 · 第 ${page} / ${pages} 页`:'暂无自定义词条。');
   }catch(error){if(current===version)note(error.message);}
  }
  function mode(){const actor=fields.kind.value==='actor';for(const label of panel.querySelectorAll('[data-actor-field]'))label.hidden=!actor;fields.actor.required=actor;}
  function edit(row=null){
   actorVersion++;editing=row;form.reset();form.hidden=false;
   for(const key of ['kind','ja','zh','kana','romaji'])if(row)fields[key].value=row[key];
   fields.aliases.value=row?.aliases.join('，')||'';
   fields.actor.replaceChildren(new Option('选择本地演员',''));
   if(row?.actor_id)fields.actor.add(new Option(row.ja,row.actor_id,true,true));
   mode();fields.ja.focus();
  }
  async function lookup(){
   const q=fields.actorQuery.value.trim();if(!q)return;
   const current=++actorVersion;
   try{
    const result=await request('/api/studio/actors?'+new URLSearchParams({q,page_size:20}));
    if(current!==actorVersion||form.hidden)return;
    fields.actor.replaceChildren(new Option('选择本地演员',''),...result.items.map(row=>new Option(row.display_name_zh||row.display_name||row.name,row.id)));
    if(!result.items.length)note('没有匹配的本地演员。');
   }catch(error){if(current===actorVersion)note(error.message);}
  }
  async function save(url,method,data){
   if(busy)return;
   busy=true;const control=form.querySelector('[type=submit]');control.disabled=true;
   try{
    await request(url,{method,...(data?{headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}:{})});
    form.hidden=true;await load();note('词库已更新。');
   }catch(error){note(error.message);}
   finally{busy=false;control.disabled=false;}
  }
  form.onsubmit=event=>{
   event.preventDefault();
   const {kind,ja,zh,kana,romaji,aliases,actor}=fields,entry={kind:kind.value,ja:ja.value,zh:zh.value};
   if(kind.value==='actor')Object.assign(entry,{kana:kana.value,romaji:romaji.value,aliases:aliases.value.split(/[,，]/).filter(item=>item.trim()),actor_id:Number(actor.value)});
   void save(editing?base+'/'+editing.id:base,editing?'PUT':'POST',entry);
  };
  fields.kind.onchange=mode;find('[data-actors]').onclick=lookup;
  const history=find('[data-history]');
  history.onsubmit=async event=>{
   event.preventDefault();const control=event.submitter,message=history.querySelector('[role=status]');
   if(control.disabled)return;
   control.disabled=true;message.textContent='正在本地翻译…';
   try{
    const result=await request('/api/studio/translation-history/'+encodeURIComponent(history.elements.code.value.trim()),
     {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({confirmed:true})});
    message.textContent=result.updated.length?'已更新 '+result.updated.map(field=>field==='title_zh'?'中文标题':'中文简介').join('、'):'没有可更新的自动译文。';
   }catch(error){message.textContent=error.message;}
   finally{control.disabled=false;}
  };
  fields.actorQuery.onkeydown=event=>{if(event.key==='Enter'){event.preventDefault();void lookup();}};
  find('[data-cancel]').onclick=()=>{form.hidden=true;};find('[data-add]').onclick=()=>edit();
  find('[data-find]').onclick=()=>{page=1;void load();};
  search.onkeydown=event=>{if(event.key==='Enter'){event.preventDefault();find('[data-find]').click();}};
  find('[data-prev]').onclick=()=>{page--;void load();};find('[data-next]').onclick=()=>{page++;void load();};
  panel.ontoggle=()=>{if(panel.open&&!version)void load();};
 }
 window.SummarySettingsUI={async render(node){
  const [cfg,settings]=await Promise.all([request('/api/studio/summary-settings'),request('/api/settings')]);
  if(!node.isConnected)return;
  const section=document.createElement('section');section.className='studio-panel';
  section.innerHTML=`<header><h2>中日文翻译</h2><span class="studio-badge">Ollama · 本机运行</span></header><p class="studio-note">标题、分类与简介使用同一个本地模型。日译中与中译日均在本机完成，保留原文与已有译文；服务不可用时提示失败，不切换其他模型。</p><form id="summary-settings"><div class="translation-switches"><label class="video-confirm"><input type="checkbox" name="titles_enabled" ${settings.translation_provider==='ollama'?'checked':''}>使用本地模型翻译标题与标签</label><label class="video-confirm"><input type="checkbox" name="enabled" ${cfg.enabled?'checked':''}>自动汉化作品简介</label></div><div class="studio-form-grid"><label>本地服务地址<input class="field" name="endpoint" value="${esc(cfg.endpoint)}" required></label><label>翻译模型<input class="field" name="model" value="${esc(cfg.model)}" required></label><label>单次超时（秒）<input class="field" name="timeout" type="number" min="3" max="90" value="${cfg.timeout}" required></label></div><div class="studio-form-grid"><label>简介最多查询来源数<input class="field" name="max_sources" type="number" min="1" max="16" value="${cfg.max_sources}"></label><label>简介查询总超时（秒）<input class="field" name="source_timeout" type="number" min="5" max="120" value="${cfg.source_timeout}"></label></div><label class="video-confirm"><input type="checkbox" name="generate_japanese" ${cfg.generate_japanese?'checked':''}>只有英文原文时，自动生成日文机器译文</label><p class="studio-note">简介来源沿用公开数据源列表，可分别停用或调整顺序。原文先显示，翻译在后台进行。</p><p class="studio-note">Hy-MT2 首次加载可能较慢，加载后会复用模型。原有翻译缓存保留，新模型的缓存单独保存。</p><div class="studio-modal-actions"><button class="btn-primary" type="submit">保存翻译设置</button><button class="btn-secondary" id="translation-test" type="button">测试中日文翻译</button></div><p id="summary-settings-status" class="translation-test-status" role="status"></p></form>`;
  node.append(section);
  const form=section.querySelector('form'),status=section.querySelector('[role=status]');
  async function save(test,button){
   const operation=async()=>{
    status.textContent=test?'正在加载本地模型并测试双向翻译…':'正在保存…';status.dataset.state='loading';
    const values=Object.fromEntries(new FormData(form));values.enabled=form.elements.enabled.checked;values.titles_enabled=form.elements.titles_enabled.checked;values.timeout=Number(values.timeout);values.max_sources=Number(values.max_sources);values.source_timeout=Number(values.source_timeout);values.generate_japanese=form.elements.generate_japanese.checked;
    try{
     await request('/api/studio/summary-settings',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(values)});
     if(test){const result=await request('/api/studio/summary-settings/test',{method:'POST'});status.textContent=`${result.model} 已连接\n日译中：${result.translated}\n中译日：${result.translated_ja}`;}
     else status.textContent='翻译设置已保存，下次翻译使用当前模型。';
     status.dataset.state='success';
    }catch(error){status.dataset.state='error';status.textContent=error.message;}
   };
   if(window.UIFeedback)await UIFeedback.track(button,operation);else await operation();
  }
  form.onsubmit=e=>{e.preventDefault();save(false,e.submitter);};
  section.querySelector('#translation-test').onclick=e=>{if(form.reportValidity())save(true,e.currentTarget);};
  const progress=document.createElement('div');progress.className='bilingual-progress';progress.innerHTML='<span><strong>中文 / 日文对照</strong><small role="status">正在读取补全状态…</small></span><button class="btn-secondary" type="button">补齐双语资料</button>';section.append(progress);
  const message=progress.querySelector('[role=status]'),button=progress.querySelector('button');
  async function refresh(){if(!progress.isConnected)return;try{const data=await request('/api/studio/bilingual/status');message.textContent=data.state==='running'?data.message:data.pending?`还有 ${data.pending} 项可补齐，原文完整保留。`:'现有资料已就绪；新入库资料自动提供中文与日文对照。';button.disabled=data.state==='running';}catch{message.textContent='补全状态暂不可读，原有资料仍可浏览。';}if(progress.isConnected)setTimeout(refresh,5000);}
  button.onclick=()=>window.UIFeedback.track(button,async()=>{try{await request('/api/studio/bilingual/sync',{method:'POST'});message.textContent='已开始补全，完成前可以继续浏览资料库。';await refresh();}catch(error){message.textContent=error.message;}});
  refresh();
  glossary(section);
 }};
})();
