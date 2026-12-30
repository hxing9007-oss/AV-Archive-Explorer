(() => {
 'use strict';
 const api='/layout-settings/mappings';
 const analysis='/layout-settings/manufacturers';
 const regions='/layout-settings/regions';
 function mount(read,onRegionsChanged){
  const dialog=document.createElement('dialog');
  dialog.className='cinema-dialog cinema-mappings';
  dialog.setAttribute('aria-labelledby','cinema-mappings-heading');
  dialog.innerHTML=`<header>
   <div><p class="cinema-mapping-section">布局设置</p><h2 id="cinema-mappings-heading">厂商与星系管理</h2></div>
   <button type="button" class="btn-secondary" data-close>关闭</button>
  </header>
  <div class="cinema-mapping-tabs" aria-label="列表类型">
   <button type="button" class="btn-secondary" data-view="analysis" aria-pressed="true">厂商自动分析</button>
   <button type="button" class="btn-secondary" data-view="regions" aria-pressed="false">星域分组</button>
   <button type="button" class="btn-secondary" data-view="official" aria-pressed="false">原有手动映射</button>
   <button type="button" class="btn-secondary" data-view="reference" aria-pressed="false">R18 识别候选</button>
  </div>
  <div class="cinema-mapping-tools">
   <input type="search" maxlength="160" aria-label="搜索厂商与番号">
   <button type="button" class="btn-secondary" data-refresh hidden>重新识别 R18</button>
   <button type="button" class="btn-secondary" data-analyze hidden>分析本地 R18</button>
   <button type="button" class="btn-secondary" data-add>新增厂商</button>
  </div>
  <p class="cinema-mapping-status" role="status"></p>
  <form class="cinema-region-controls" hidden>
   <label><span data-region-selection>未选择厂商</span><select aria-label="星域操作" name="action">
    <option value="merge">合并为联合星域</option><option value="move">移入目标星域</option>
    <option value="separate">移出并保持独立</option><option value="automatic">恢复自动分组</option>
    <option value="rename">修改星域名称</option>
   </select></label>
   <label data-region-name>星域名称<input name="regionName" maxlength="100" placeholder="例如 Aurora Collective（选填）"></label>
   <span data-region-target hidden>可在列表中选择目标星域</span>
   <button class="btn-secondary" type="submit">保存调整</button>
   <button class="btn-secondary" type="button" data-region-clear>清空选择</button>
  </form>
  <form class="cinema-mapping-edit" hidden>
   <h3>新增厂商</h3>
   <label>厂商名称<input name="maker" required maxlength="160"></label>
   <label>厂商英文名<input name="maker_en" maxlength="160"></label>
   <div class="cinema-mapping-prefix-input">
    <label>手动输入前缀<input name="prefix" maxlength="1280" placeholder="例如 STAR、STARS、START"></label>
    <button type="button" class="btn-secondary" data-prefix-add>添加前缀</button>
    <button type="button" class="btn-secondary" data-choose>从 R18 候选选择</button>
   </div>
   <div class="cinema-mapping-chips" aria-label="已选番号前缀"></div>
   <div><button class="btn-secondary" type="submit">保存厂商</button>
    <button class="btn-secondary" type="button" data-cancel-edit>取消</button></div>
  </form>
  <div class="cinema-mapping-confirm" hidden><span></span><button class="btn-secondary" type="button" data-delete>确认删除</button>
   <button class="btn-secondary" type="button" data-cancel-delete>取消</button></div>
  <div class="cinema-mapping-list"><table><thead><tr></tr></thead><tbody></tbody></table>
   <p class="cinema-mapping-empty" hidden></p></div>
  <footer><span></span><button class="btn-secondary" type="button" data-prev>上一页</button>
   <button class="btn-secondary" type="button" data-next>下一页</button></footer>`;
  document.body.append(dialog);
  const find=selector=>dialog.querySelector(selector);
  const search=find('input[type=search]'),status=find('[role=status]');
  const form=find('.cinema-mapping-edit'),confirmation=find('.cinema-mapping-confirm');
  const regionForm=find('.cinema-region-controls'),chosen=new Set();
  let target=null,regionChanged=false;
  const refresh=find('[data-refresh]'),previous=find('[data-prev]'),next=find('[data-next]');
  const choose=find('[data-choose]'),add=find('[data-add]'),chips=find('.cinema-mapping-chips');
  const head=find('thead tr'),body=find('tbody'),empty=find('.cinema-mapping-empty'),footer=find('footer span');
  const browse={official:{page:1,q:''},reference:{page:1,q:''},analysis:{page:1,q:''},regions:{page:1,q:''}};
  let mode='analysis',selecting=false,sequence=0,searchTimer=0,editing=null,draft=null,deleting=null,analyzing=false;
  let sourceAvailable=false,autoTried=false,scanning=false,writing=false;
  const note=value=>{status.textContent=value;};
  function button(text,action){
   const control=document.createElement('button');
   control.type='button';control.className='btn-secondary';control.textContent=text;control.onclick=action;
   return control;
  }
  function linkText(link){
   const label=link.label||link.label_en;
   return label?link.prefix+' · '+label:link.prefix;
  }
  function containsLink(link){
   return draft.some(item=>item.prefix===link.prefix&&
    (!(item.label||item.label_en)||!(link.label||link.label_en)||item.label===link.label&&item.label_en===link.label_en));
  }
  function renderDraft(){
   chips.replaceChildren(...draft.map((link,index)=>{
    const control=button(linkText(link)+' ×',()=>{
     draft.splice(index,1);renderDraft();
     if(selecting)void list({quiet:true});
    });
    control.setAttribute('aria-label','移除 '+linkText(link));return control;
   }));
  }
  function manualPrefix(){
   const field=form.elements.prefix;
   const parts=field.value.split(/[\s,，、;；]+/).filter(Boolean);
   const prefixes=parts.map(value=>value.normalize('NFKC').toUpperCase().replace(/^[-]+|[-]+$/g,'').replace(/_/g,'-'));
   if(prefixes.some(value=>value.length>32||!/^[A-Z0-9]+(-[A-Z0-9]+)*$/.test(value)||!/[A-Z]/.test(value))){
    note('番号前缀须包含英文字母，可使用数字和连字符。');field.focus();return false;
   }
   for(const prefix of prefixes){
    const link={prefix,label:'',label_en:''};
    if(!containsLink(link))draft.push(link);
   }
   field.value='';renderDraft();return true;
  }
  function show(modeTo,choosePrefix=false){
   if(writing)return;
   clearTimeout(searchTimer);
   mode=modeTo;selecting=choosePrefix;
   const reference=mode==='reference';
   regionForm.hidden=mode!=='regions';
   form.hidden=!draft||mode!=='official'&&!selecting;
   confirmation.hidden=true;
   choose.textContent=selecting?'完成候选选择':'从 R18 候选选择';
   refresh.hidden=!reference;add.hidden=mode!=='official';find('[data-analyze]').hidden=mode!=='analysis';
   search.value=browse[mode].q;
   search.placeholder=mode==='official'?'搜索原有手动映射':'搜索厂商、厂牌或番号';
   for(const tab of dialog.querySelectorAll('[data-view]'))tab.setAttribute('aria-pressed',String(tab.dataset.view===mode));
   const labels=reference?['R18 厂商','厂牌','番号前缀','识别来源',...(selecting?['选择']:[])]:
    mode==='analysis'?['R18 厂商','规模','作品','演员','番号与厂牌']:
    mode==='regions'?['选择','R18 厂商','星域','目标']:['厂商','关联番号前缀','操作'];
   head.replaceChildren(...labels.map(label=>{
    const th=document.createElement('th');th.scope='col';th.textContent=label;return th;
   }));
   body.replaceChildren();empty.hidden=true;footer.textContent='';
   previous.disabled=next.disabled=true;
   void list({allowScan:reference});
  }
  function showEditor(row=null){
   if(writing)return;
   confirmation.hidden=true;editing=row;draft=(row?.prefixes||[]).slice();form.hidden=false;form.reset();
   form.querySelector('h3').textContent=row?'编辑厂商':'新增厂商';
   if(row){
    form.elements.maker.value=row.maker;
    form.elements.maker_en.value=row.maker_en;
   }
   renderDraft();
   form.elements.maker.focus();
  }
  function askDelete(row){
   if(writing)return;
   draft=null;form.hidden=true;deleting=row;
   confirmation.querySelector('span').textContent='删除厂商「'+row.maker+'」及其关联番号？';
   confirmation.hidden=false;
   find('[data-delete]').focus();
  }
  function name(cell,primary,alternate){
   cell.textContent=primary||'—';
   if(alternate&&alternate!==primary){
    const detail=document.createElement('small');detail.textContent=alternate;cell.append(detail);
   }
  }
  function officialRow(row){
   const tr=document.createElement('tr');
   name(tr.insertCell(),row.maker,row.maker_en);
   const links=tr.insertCell();
   links.textContent=row.prefixes.length?row.prefixes.map(linkText).join('、'):'尚未关联';
   const controls=document.createElement('div');controls.className='cinema-mapping-actions';
   controls.append(button('编辑',()=>showEditor(row)),button('删除',()=>askDelete(row)));
   tr.insertCell().append(controls);return tr;
  }
  function candidateRow(row){
   const tr=document.createElement('tr');
   name(tr.insertCell(),row.maker,row.maker_en);name(tr.insertCell(),row.label,row.label_en);
   tr.insertCell().textContent=row.prefix;
   const source=tr.insertCell(),badge=document.createElement('span');
   badge.className='cinema-mapping-badge';
   badge.textContent=row.corrected?'已修正参考':'R18 自动识别';source.append(badge);
   if(row.count!=null){
    const detail=document.createElement('small');detail.textContent=row.count.toLocaleString()+' 条 R18 记录';
    source.append(detail);
   }
   if(selecting){
    const link={prefix:row.prefix,label:row.label,label_en:row.label_en};
    const addLink=button('加入待保存',()=>{
     if(!draft||containsLink(link))return;
     draft.push(link);renderDraft();addLink.disabled=true;addLink.textContent='已选';
    });
    if(containsLink(link)){addLink.disabled=true;addLink.textContent='已选';}
    tr.insertCell().append(addLink);
   }
   return tr;
  }
 function analysisRow(row){
  const tr=document.createElement('tr');
  name(tr.insertCell(),row.name,row.name_en);
  tr.insertCell().textContent={large:'大厂',medium:'中厂',small:'小厂'}[row.tier];
  tr.insertCell().textContent=row.works.toLocaleString();
  tr.insertCell().textContent=row.actors.toLocaleString();
  const details=document.createElement('details'),summary=document.createElement('summary');
  summary.textContent=row.prefixes.length+' 个番号前缀';
  const content=document.createElement('p');
  details.append(summary,content);tr.insertCell().append(details);
  details.ontoggle=()=>{
   if(details.open&&!content.textContent){
    content.textContent=[row.prefixes,row.labels].map(entries=>entries.map(([name,count])=>name+' ('+count+')').join('、')).filter(Boolean).join(' · ');
   }
  };
  return tr;
 }
 function regionControls(){
  find('[data-region-selection]').textContent='已选 '+chosen.size+' 家厂商';
  const operation=regionForm.elements.action.value;
  find('[data-region-name]').hidden=!['rename','merge'].includes(operation);
  regionForm.elements.regionName.placeholder=operation==='rename'?'留空恢复默认英文名':'例如 Aurora Collective（选填）';
  const label=find('[data-region-target]');
  label.hidden=regionForm.elements.action.value!=='move';
  label.textContent=target?'目标：'+target.name:'可在列表中选择目标星域';
 }
 function regionRow(row){
  const tr=document.createElement('tr'),check=document.createElement('input');
  check.type='checkbox';check.checked=chosen.has(row.id);
  check.setAttribute('aria-label','选择 '+row.name);
  check.onchange=()=>{if(check.checked)chosen.add(row.id);else chosen.delete(row.id);regionControls();};
  tr.insertCell().append(check);
  name(tr.insertCell(),row.name,row.name_en);
  const cell=tr.insertCell(),details=document.createElement('details'),summary=document.createElement('summary');
  summary.textContent=row.region.name+' · '+(row.manual?'手动':row.region.members.length>1?'自动联合':'独立');
  details.append(summary,row.region.members.map(member=>member.name_en===member.name?member.name:member.name_en+' / '+member.name).join('、'));cell.append(details);
  const controls=document.createElement('div');controls.className='cinema-mapping-actions';
  controls.append(button('设为目标',()=>{target={id:row.id,name:row.region.name};regionForm.elements.action.value='move';regionControls();}),
   button('改名',()=>{
    chosen.clear();chosen.add(row.id);regionForm.elements.action.value='rename';
    regionForm.elements.regionName.value=row.region.custom_name;regionControls();void list({quiet:true});
    regionForm.elements.regionName.focus();
   }));
  tr.insertCell().append(controls);
  return tr;
 }
 regionForm.elements.action.onchange=regionControls;
 find('[data-region-clear]').onclick=()=>{chosen.clear();target=null;regionControls();void list({quiet:true});};
 regionForm.onsubmit=async event=>{
  event.preventDefault();if(writing)return;
  const action=regionForm.elements.action.value;
  if(!chosen.size){note('请先选择厂商。');return;}
  const control=regionForm.querySelector('[type=submit]');
  writing=true;control.disabled=true;
  try{
   await read(regions,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,
    ids:[...chosen],target:action==='move'?target?.id:null,name:regionForm.elements.regionName.value})});
   regionChanged=true;chosen.clear();target=null;regionForm.elements.regionName.value='';regionControls();
   if(dialog.open&&mode==='regions'){await list({quiet:true});note('星域调整已保存。关闭后更新宇宙。');}
   else if(!dialog.open){regionChanged=false;onRegionsChanged?.();}
  }catch(error){if(dialog.open)note(error.message);}
  finally{writing=false;control.disabled=false;}
 };
  async function list({allowScan=false,quiet=false}={}){
   const version=++sequence,current=browse[mode],reference=mode==='reference';
   if(!quiet)note(reference&&scanning?'正在从本地 R18 识别候选…':'正在读取…');
   try{
    const query=new URLSearchParams({q:current.q,page:String(current.page)});
    const report=mode==='analysis';
    const regionView=mode==='regions';
    const result=await read((regionView?regions:report?analysis:api+(reference?'/candidates':''))+'?'+query);
    if(version!==sequence||!dialog.open)return;
    const pages=Math.max(1,Math.ceil(result.total/30));
    if(current.page>pages){current.page=pages;return list({allowScan,quiet});}
    body.replaceChildren(...result.items.map(regionView?regionRow:report?analysisRow:reference?candidateRow:officialRow));
    empty.hidden=!!result.items.length;
    empty.textContent=current.q?'没有符合条件的结果':report||regionView?'尚无分析结果，请先分析本地 R18。':reference?'暂无参考候选':'暂无手动映射。';
    footer.textContent='共 '+result.total.toLocaleString()+(reference?' 条候选':' 家厂商')+' · '+current.page+' / '+pages+' 页';
    previous.disabled=current.page===1;next.disabled=current.page===pages;
    if(reference){
     sourceAvailable=result.source_available;refresh.disabled=scanning||!sourceAvailable;
     if(allowScan&&result.needs_scan&&!autoTried){void scan();return;}
     if(!scanning&&!quiet)note(!sourceAvailable?'未配置可用的本地 R18。已保存的候选仍可参考。':
      result.scanned_at?'候选仅供参考 · 上次识别 '+new Date(result.scanned_at).toLocaleString('zh-CN'):'候选仅供参考。');
    }else if(report&&!quiet){
     if(result.scanned_at)note('本地 R18 · 待分类作品 '+result.unclassified_works.toLocaleString());
     else note('可分析本地 R18 的实际作品、番号与演员关联。');
    }else if(!quiet)note(regionView?'支持跨页选择。移出后可保持独立，或恢复自动分组。':'以前保存的厂商映射。');
   }catch(error){if(version===sequence&&dialog.open)note(error.message);}
  }
  async function scan(){
   if(scanning||!sourceAvailable)return;
   autoTried=scanning=true;refresh.disabled=true;
   note('正在从本地 R18 识别候选…');
   try{
    const result=await read(api+'/refresh',{method:'POST'});
    if(dialog.open&&mode==='reference'){
     await list({quiet:true});
     if(mode==='reference')note('共识别 '+result.identified.toLocaleString()+' 条参考候选。');
    }
   }catch(error){if(dialog.open&&mode==='reference')note(error.message);}
   finally{scanning=false;refresh.disabled=!sourceAvailable;}
  }
  async function mutate(path,options,control,completed){
   if(writing)return;
   writing=true;control.disabled=true;
   try{
    await read(path,options);
    draft=null;editing=null;deleting=null;form.hidden=true;confirmation.hidden=true;
    if(dialog.open){
     if(mode==='reference'){
      writing=false;show('official');
     }else{
      await list({quiet:true});
      if(mode==='official')note(completed);
     }
    }
   }catch(error){if(dialog.open)note(error.message);}
   finally{writing=false;control.disabled=false;}
  }
  form.onsubmit=event=>{
   event.preventDefault();
   if(!draft||writing||!manualPrefix())return;
   const data={maker:form.elements.maker.value,maker_en:form.elements.maker_en.value,prefixes:draft};
   const path=editing?api+'/'+encodeURIComponent(editing.id):api;
   void mutate(path,{method:editing?'PUT':'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)},
    form.querySelector('[type=submit]'),'厂商已保存。');
  };
  find('[data-delete]').onclick=()=>{
   if(!deleting)return;
   void mutate(api+'/'+encodeURIComponent(deleting.id),{method:'DELETE'},find('[data-delete]'),'厂商已删除。');
  };
  find('[data-prefix-add]').onclick=()=>{if(manualPrefix()&&selecting)void list({quiet:true});};
  form.elements.prefix.onkeydown=event=>{if(event.key==='Enter'){event.preventDefault();find('[data-prefix-add]').click();}};
  choose.onclick=()=>selecting?show('official'):show('reference',true);
  find('[data-cancel-edit]').onclick=()=>{if(!writing){draft=null;form.hidden=true;if(selecting)show('official');}};
  find('[data-cancel-delete]').onclick=()=>{confirmation.hidden=true;};
  for(const tab of dialog.querySelectorAll('[data-view]'))tab.onclick=()=>show(tab.dataset.view);
  add.onclick=()=>showEditor();
  find('[data-close]').onclick=()=>dialog.close();
  refresh.onclick=scan;
  find('[data-analyze]').onclick=async event=>{
   if(analyzing)return;
   const control=event.currentTarget;
   analyzing=true;control.disabled=true;
   note('正在分析本地 R18 作品和演员关联…');
   try{
    const result=await read(analysis+'/refresh',{method:'POST'});
    if(dialog.open)regionChanged=true;else onRegionsChanged?.();
    if(dialog.open&&mode==='analysis'){await list({quiet:true});note('已识别 '+result.manufacturers.toLocaleString()+' 家厂商 · 待分类作品 '+result.unclassified_works.toLocaleString());}
   }catch(error){if(dialog.open&&mode==='analysis')note(error.message);}
   finally{analyzing=false;control.disabled=false;}
  };
  search.oninput=()=>{
   clearTimeout(searchTimer);
   Object.assign(browse[mode],{page:1,q:search.value.trim()});
   searchTimer=setTimeout(list,160);
  };
  previous.onclick=()=>{browse[mode].page--;void list();};
  next.onclick=()=>{browse[mode].page++;void list();};
  dialog.addEventListener('close',()=>{
   sequence++;clearTimeout(searchTimer);form.hidden=true;confirmation.hidden=true;draft=null;
   if(regionChanged){regionChanged=false;onRegionsChanged?.();}
  });
  const entry=button('布局设置',()=>{
   if(dialog.open)return;
   autoTried=scanning;dialog.showModal();show('analysis');search.focus();
  });
  entry.classList.add('universe-mapping-entry');
  entry.setAttribute('aria-haspopup','dialog');
  entry.addEventListener('pointerdown',event=>event.stopPropagation());
  return {entry,isOpen:()=>dialog.open};
 }
 window.CinemaMappings={mount};
})();
