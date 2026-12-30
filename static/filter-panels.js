/* Presentation layer only: existing named form controls remain the source of truth. */
(() => {
 'use strict';
 function node(tag,className,text){const e=document.createElement(tag);if(className)e.className=className;if(text!==undefined)e.textContent=text;return e;}
 function labelText(label,text){for(const child of [...label.childNodes])if(child.nodeType===Node.TEXT_NODE)child.remove();label.prepend(document.createTextNode(text));}
 function choices(select,title){
  if(!select)return;
  const label=select.closest('label'),host=node('div','refine-choice');
  // Keep buttons outside a label: clicking a chip must never trigger its select.
  labelText(label,title);label.classList.add('refine-choice-label');select.hidden=true;select.tabIndex=-1;
  label.after(host);host.append(label);
  const top=node('div','refine-choice-tools'),search=node('input','field refine-choice-search');search.type='search';search.placeholder='搜索'+title;search.setAttribute('aria-label','搜索'+title);
  const tally=node('span','refine-tally'),clear=node('button','refine-text-button','清空');clear.type='button';top.append(search,tally,clear);
  const selected=node('div','refine-selected'),list=node('div','refine-choice-list'),empty=node('p','refine-empty','没有匹配选项');
  list.setAttribute('role','group');list.setAttribute('aria-label',title);list.append(empty);host.append(top,selected,list);
  const options=[...select.options].filter(o=>!o.disabled&&o.value),buttons=[];
  function update(){
   const current=options.filter(o=>o.selected);tally.textContent='已选 '+current.length;clear.disabled=!current.length;selected.replaceChildren();selected.hidden=!current.length;
   for(const o of current){const chip=node('button','refine-selected-chip',o.textContent+' ×');chip.type='button';chip.setAttribute('aria-label','取消选择 '+o.textContent);chip.onclick=()=>change(o,false);selected.append(chip);}
   for(const {option,button} of buttons){button.setAttribute('aria-pressed',String(option.selected));button.classList.toggle('is-selected',option.selected);}
  }
  function change(option,value){option.selected=value;select.dispatchEvent(new Event('change',{bubbles:true}));update();}
  for(const option of options){
   const button=node('button','refine-option');button.type='button';const text=option.textContent,match=text.match(/^(.*?)[（(](\d+)[）)]\s*$/);
   button.append(node('span','refine-option-name',match?match[1].trim():text));if(match)button.append(node('span','refine-option-count',match[2]));
   const tick=node('span','refine-option-check','✓');tick.setAttribute('aria-hidden','true');button.append(tick);button.title=text;button.onclick=()=>change(option,!option.selected);list.append(button);buttons.push({option,button,key:text.toLocaleLowerCase()});
  }
  function filter(){const q=search.value.trim().toLocaleLowerCase();let count=0;for(const b of buttons){b.button.hidden=!!q&&!b.key.includes(q);if(!b.button.hidden)count++;}empty.hidden=!!count;empty.textContent=options.length?'没有匹配选项':'暂无可用选项';}
  search.oninput=filter;search.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();}};
  clear.onclick=()=>{for(const option of options)option.selected=false;select.dispatchEvent(new Event('change',{bubbles:true}));update();};select.addEventListener('change',update);update();filter();
 }
 function section(grid,title,caption,names,form){
  const card=node('details','refine-section'),heading=node('summary','refine-section-heading');
  heading.append(node('strong','',title));if(caption)heading.append(node('small','',caption));
  const key='filter-group:'+form.id+':'+names[0];
  card.open=names[0]==='q';try{const saved=sessionStorage.getItem(key);if(saved!==null)card.open=saved==='open';}catch{}
  card.addEventListener('toggle',()=>{try{sessionStorage.setItem(key,card.open?'open':'closed');}catch{}});
  const fields=node('div','refine-section-fields');card.append(heading,fields);grid.append(card);
  for(const name of names){const input=form.elements.namedItem(name);const label=input?.closest('label');if(label)fields.append(label);}
  return card;
 }
 function tagChoices(form){
  const include=form.elements.include_tags,exclude=form.elements.exclude_tags,container=include.closest('.refine-section-fields');
  const panel=node('div','refine-tag-picker'),heading=node('div','refine-tag-heading');heading.append(node('strong','','作品标签'),node('small','','点击标签：包含 → 排除 → 不限'));
  const tools=node('div','refine-choice-tools'),search=node('input','field refine-choice-search');search.type='search';search.placeholder='搜索中文标签、日文原名或别名';search.setAttribute('aria-label','搜索作品标签');
  const clear=node('button','refine-text-button','清空标签');clear.type='button';tools.append(search,clear);
  const selected=node('div','refine-selected'),list=node('div','refine-choice-list'),status=node('p','refine-tag-status'),more=node('button','refine-text-button','重新读取标签');more.type='button';more.hidden=true;
  list.setAttribute('role','group');list.setAttribute('aria-label','作品标签');panel.append(heading,tools,selected,list,status,more);container.prepend(panel);
  const manual=node('details','refine-tag-manual');manual.append(node('summary','','手动输入标签（可选）'),include.closest('label'),exclude.closest('label'));container.append(manual);
  const split=value=>[...new Set(value.split(/[,，、\n]+/).map(v=>v.trim()).filter(Boolean))];let rows=[],query='',controller=null,timer=null,generation=0,busy=false;
  const known=new Map(),buttons=new Map();
  function related(row){return [row.name,row.label,...(row.aliases||[])].filter(Boolean);}
  function setRows(items){rows=items;for(const row of rows)for(const name of related(row))known.set(name,row);draw();}
  function selectedState(row){const a=split(include.value),b=split(exclude.value),names=related(row);return names.some(v=>b.includes(v))?'exclude':names.some(v=>a.includes(v))?'include':'';}
  function commit(a,b){include.value=a.join('，');exclude.value=b.join('，');include.dispatchEvent(new Event('input',{bubbles:true}));exclude.dispatchEvent(new Event('input',{bubbles:true}));update();}
  function update(){
   const a=split(include.value),b=split(exclude.value);selected.replaceChildren();selected.hidden=!a.length&&!b.length;clear.disabled=selected.hidden;
   for(const [mode,values] of [['include',a],['exclude',b]])for(const name of values){const label=known.get(name)?.label||name,chip=node('button','refine-selected-chip'+(mode==='exclude'?' is-excluded':''),(mode==='exclude'?'排除 · ':'包含 · ')+label+' ×');chip.type='button';chip.setAttribute('aria-label','取消'+(mode==='exclude'?'排除 ':'包含 ')+label);chip.onclick=()=>commit(a.filter(v=>v!==name),b.filter(v=>v!==name));selected.append(chip);}
   for(const row of rows){const button=buttons.get(row.name),mode=selectedState(row);button.classList.toggle('is-selected',mode==='include');button.classList.toggle('is-excluded',mode==='exclude');button.setAttribute('aria-pressed',String(!!mode));button.setAttribute('aria-label',(row.label||row.name)+' · '+(mode==='include'?'包含':mode==='exclude'?'排除':'不限'));button.querySelector('.refine-option-check').textContent=mode==='exclude'?'−':'✓';}
  }
  function draw(){
   list.replaceChildren();buttons.clear();
   for(const row of rows){const button=node('button','refine-option'),label=row.label||row.name;button.type='button';button.title=label+(label!==row.name?' / '+row.name:'');button.append(node('span','refine-option-name',label));if(label!==row.name)button.append(node('small','refine-tag-original',row.name));button.append(node('span','refine-option-count',String(row.count||0)),node('span','refine-option-check','✓'));
    button.onclick=()=>{const mode=selectedState(row),names=related(row),a=split(include.value).filter(v=>!names.includes(v)),b=split(exclude.value).filter(v=>!names.includes(v));if(mode==='')a.push(row.name);else if(mode==='include')b.push(row.name);if(a.length>40||b.length>40){status.textContent='包含和排除标签分别最多选择 40 个';return;}commit(a,b);};buttons.set(row.name,button);list.append(button);
   }
   update();more.hidden=true;status.textContent=rows.length?rows.length+' 个标签 · 数量为本地作品数':'没有匹配标签，可以更换关键词或手动填写';
  }
  async function load(){
   if(!form.isConnected)return;const token=++generation;controller?.abort();controller=new AbortController();const {signal}=controller;
   busy=true;more.disabled=true;status.textContent='正在读取本地标签…';rows=[];buttons.clear();list.replaceChildren();
   try{
    const matches=new Map();
    for(let page=1;;page++){
     const response=await fetch('/api/studio/tags?page_size=100&page='+page+'&q='+encodeURIComponent(query),{cache:'no-store',signal});
     if(!response.ok)throw Error('标签暂时无法读取，请点击重试');
     const data=await response.json();if(token!==generation||!form.isConnected)return;
     for(const row of data.items)matches.set(row.name,row);
     if(!data.items.length||page*100>=data.total)break;
    }
    setRows([...matches.values()]);
    if(!query)try{sessionStorage.setItem('work-filter-tags',JSON.stringify(rows));}catch{}
   }
   catch(error){if(error.name!=='AbortError'&&token===generation){status.textContent=error.message;more.textContent='重新读取标签';more.hidden=false;}}
   finally{if(token===generation){busy=false;more.disabled=false;}}
  }
  search.oninput=()=>{query=search.value.trim();clearTimeout(timer);controller?.abort();generation++;timer=setTimeout(()=>load(),250);};search.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();clearTimeout(timer);load();}};
  clear.onclick=()=>commit([],[]);more.onclick=()=>{if(!busy)load();};include.addEventListener('input',update);exclude.addEventListener('input',update);
  const group=container.closest('details'),outer=form.querySelector('.refine-panel');
  const loadWhenOpen=()=>{
   if(!group.open||!outer.open||generation)return;
   if(window.LibraryNavigation?.isReturning()){
    let previous;try{previous=JSON.parse(sessionStorage.getItem('work-filter-tags'));}catch{}
    if(Array.isArray(previous)){generation++;setRows(previous);return;}
   }
   load();
  };
  group.addEventListener('toggle',loadWhenOpen);outer.addEventListener('toggle',loadWhenOpen);update();loadWhenOpen();
 }
 function works(form){
  const details=form.querySelector('details'),summary=details.querySelector('summary'),grid=form.querySelector('.studio-filter-grid');details.classList.add('refine-panel');
  summary.replaceChildren();const heading=node('span','refine-summary-copy');heading.append(node('strong','','组合筛选'),node('small','','从演员、题材与个人收藏中，找到想看的作品'));summary.append(node('span','refine-mark','⌘'),heading,node('span','refine-summary-arrow','⌄'));
  const original=[...grid.children];
  section(grid,'演员与艺名','选择多位演员，或补充已知别名。',['actor_ids','actor_names'],form);
  section(grid,'题材与边界','包含取交集，排除项优先生效。',['include_tags','exclude_tags'],form);
  section(grid,'发行年份','可填年份范围；两个年份相同则筛选单年。',['year_min','year_max'],form);
  section(grid,'个人评分','',['rating_min','rating_max'],form);
  section(grid,'我的收藏状态','结合观看进度与资料情况筛选。',['favorite','watch_state','has_local','details_complete'],form);
  for(const label of original)if(label.parentNode===null)grid.append(label);
  const actor=form.elements.actor_ids;labelText(actor.closest('label'),'演员 · 可多选');choices(actor,'演员');
  for(const [name,text,placeholder] of [['include_tags','包含这些标签','例如：单体作品，中文字幕'],['exclude_tags','排除这些标签','例如：合集，精选集'],['actor_names','补充艺名 / 别名','多个艺名用逗号分隔']]){
   const input=form.elements[name];labelText(input.closest('label'),text);input.placeholder=placeholder;
  }
  form.elements.exclude_tags.closest('label').classList.add('refine-exclude');
  tagChoices(form);
  const footer=form.querySelector('.studio-filter-actions');footer.classList.add('refine-footer');const note=node('span','refine-footer-note','条件可自由组合，点击应用后更新作品列表');footer.prepend(note);
 }
 function catalog(form){
  form.classList.add('refine-panel','refine-catalog');const heading=node('header','refine-catalog-heading');heading.append(node('span','refine-kicker','CURATE YOUR COLLECTION'),node('h3','','挑选要收录的作品'),node('p','','按番号或题材缩小范围，再勾选想要添加的作品。'));form.prepend(heading);
  const grid=form.querySelector('.studio-form-grid');grid.classList.add('refine-catalog-grid');
  const input=form.elements.q;labelText(input.closest('label'),'番号 / 作品名称');input.rows=2;input.placeholder='例如 IPX-123，LULU-447\n支持多个番号，用逗号或换行分隔';input.closest('label').classList.add('refine-catalog-query');
  section(grid,'番号 / 作品名称','',['q'],form);
  section(grid,'番号前缀','',['prefixes'],form);
  section(grid,'题材标签','',['tags','untagged'],form);
  if(form.elements.year_min)section(grid,'发行年份','',['year_min','year_max'],form);
  choices(form.elements.prefixes,'番号系列');choices(form.elements.tags,'题材标签');
  form.querySelector(':scope > .studio-toolbar')?.classList.add('refine-footer');
  const apply=form.querySelector('.refine-footer button:not([type="button"])');if(apply)apply.classList.add('btn-primary');
  document.getElementById('studio-dialog')?.classList.add('has-refine-catalog');
 }
 let scheduled=false;
 function enhance(){
  scheduled=false;
  const dialog=document.getElementById('studio-dialog');if(dialog&&!dialog.querySelector('#catalog-filters'))dialog.classList.remove('has-refine-catalog');
  for(const [id,enhancer] of [['studio-search-form',works],['catalog-filters',catalog]]){const form=document.getElementById(id);if(!form?.querySelector('.studio-filter-grid,.studio-form-grid')||form.dataset.refined)continue;form.dataset.refined='true';enhancer(form);}
 }
 window.FilterPanels={choices};
 const observer=new MutationObserver(()=>{if(!scheduled){scheduled=true;queueMicrotask(enhance);}});
 for(const id of ['studio-content','studio-dialog-body']){const root=document.getElementById(id);if(root)observer.observe(root,{childList:true,subtree:true});}
 enhance();
})();
