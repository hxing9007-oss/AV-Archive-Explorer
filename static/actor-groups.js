(() => {
 'use strict';
 const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 let groups=[],savingOrder=false;
 async function api(url,data,method='POST'){const r=await fetch(url,{cache:'no-store',...(data===undefined?{}:{method,headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})}),d=await r.json();if(!r.ok)throw Error(typeof d.detail==='string'?d.detail:'操作失败');return d;}
 async function run(fn){try{await fn();}catch(e){window.StudioBridge.toast(e.message);}}
 const chosen=new URLSearchParams(location.search).get('group');
 const handle=g=>`<button class="group-drag-handle" type="button" draggable="true" aria-label="拖动分组 ${esc(g.name)}，也可用 Alt 加方向键排序" title="拖动排序 · Alt + ↑ / ↓">⠿</button>`;
 async function saveOrder(ids){
  if(savingOrder||ids.every((id,i)=>id===groups[i]?.id))return;
  savingOrder=true;
  try{
   groups=await api('/api/groups/order',{group_ids:ids},'PUT');
   for(const list of document.querySelectorAll('#actor-group-nav>div,#group-rows')){
    const rows=new Map([...list.querySelectorAll(':scope > [data-order-group]')].map(row=>[Number(row.dataset.orderGroup),row]));
    const tail=list.querySelector('#actor-group-manage');
    for(const group of groups){const row=rows.get(group.id);if(row)list.insertBefore(row,tail);}
   }
   StudioBridge.toast('分组顺序已保存');
  }finally{savingOrder=false;}
 }
 function bindOrder(list){
  let dragged=null;
  const clear=()=>{list.querySelectorAll('.group-drag-target').forEach(row=>row.classList.remove('group-drag-target'));};
  list.ondragstart=event=>{
   const grip=event.target.closest('.group-drag-handle');if(!grip||savingOrder){event.preventDefault();return;}
   dragged=Number(grip.closest('[data-order-group]').dataset.orderGroup);
   event.dataTransfer.setData('text/plain',String(dragged));event.dataTransfer.effectAllowed='move';
  };
  list.ondragover=event=>{
   const row=event.target.closest('[data-order-group]');if(!dragged||!row)return;
   event.preventDefault();event.dataTransfer.dropEffect='move';clear();row.classList.add('group-drag-target');
  };
  list.ondrop=event=>{
   const row=event.target.closest('[data-order-group]');if(!dragged||!row)return;
   event.preventDefault();clear();const moved=dragged;dragged=null;
   const destination=Number(row.dataset.orderGroup);if(destination===moved)return;
   const box=row.getBoundingClientRect(),ids=groups.map(g=>g.id).filter(id=>id!==moved);
   ids.splice(ids.indexOf(destination)+Number(event.clientY>box.top+box.height/2),0,moved);
   run(()=>saveOrder(ids));
  };
  list.ondragend=()=>{dragged=null;clear();};
  list.onkeydown=event=>{
   const grip=event.target.closest('.group-drag-handle');
   if(!grip||!event.altKey||!['ArrowUp','ArrowDown'].includes(event.key))return;
   event.preventDefault();const ids=groups.map(g=>g.id),from=ids.indexOf(Number(grip.closest('[data-order-group]').dataset.orderGroup));
   const to=from+(event.key==='ArrowUp'?-1:1);if(from<0||to<0||to>=ids.length)return;
   [ids[from],ids[to]]=[ids[to],ids[from]];run(async()=>{await saveOrder(ids);if(grip.isConnected)grip.focus();});
  };
 }
 async function navigation(){
  groups=await api('/api/groups');const link=document.querySelector('#studio-navigation a[href="/center/actors"]');if(!link)return;
  let box=document.getElementById('actor-group-nav');
  if(!box){box=document.createElement('details');box.id='actor-group-nav';box.open=localStorage.getItem('actor-groups-expanded')==='true'||chosen!==null;const summary=document.createElement('summary');summary.textContent='演员分组';summary.hidden=true;box.append(summary,document.createElement('div'));const head=document.createElement('div');head.className='actor-nav-head';link.before(head);head.append(link);const toggle=document.createElement('button');toggle.id='actor-group-expand';toggle.type='button';toggle.textContent=box.open?'▾':'▸';toggle.setAttribute('aria-label','展开或收起演员分组');toggle.setAttribute('aria-controls',box.id);toggle.setAttribute('aria-expanded',String(box.open));head.append(toggle);head.after(box);toggle.onclick=()=>{box.open=!box.open;};box.addEventListener('toggle',()=>{localStorage.setItem('actor-groups-expanded',String(box.open));toggle.textContent=box.open?'▾':'▸';toggle.setAttribute('aria-expanded',String(box.open));});}
  box.lastElementChild.innerHTML=`<a href="/center/actors" class="${chosen===null?'active':''}">全部演员</a><a href="/center/actors?group=0" class="${chosen==='0'?'active':''}">未分组</a>${groups.map(g=>`<div class="actor-group-link-row" data-order-group="${g.id}"><a draggable="false" href="/center/actors?group=${g.id}" class="${chosen===String(g.id)?'active':''}"><span>${esc(g.name)}</span><small>${g.actor_count}</small></a>${handle(g)}</div>`).join('')}<button type="button" id="actor-group-manage">＋ 管理分组</button>`;
  bindOrder(box.lastElementChild);
  document.getElementById('actor-group-manage').onclick=()=>run(manage);controls();
 }
 async function manage(){
  await navigation();StudioBridge.dialog('管理演员分组',`<form id="group-create" class="studio-toolbar"><input class="field" name="name" required maxlength="100" placeholder="新分组名称"><button class="btn-primary">创建分组</button></form><p class="studio-note">拖动分组旁的手柄可调整顺序。演员可以属于多个分组，删除分组会保留演员和作品。</p><div id="group-rows">${groups.map(g=>`<div class="group-manager-row" data-order-group="${g.id}">${handle(g)}<strong>${esc(g.name)}</strong><small>${g.actor_count} 位演员</small><button class="btn-secondary" data-group-rename="${g.id}">重命名</button><button class="btn-danger" data-group-remove="${g.id}">删除分组</button></div>`).join('')||'<p class="studio-empty">还没有分组，先创建一个。</p>'}</div>`);
  bindOrder(document.getElementById('group-rows'));
  document.getElementById('group-create').onsubmit=e=>{e.preventDefault();const name=e.currentTarget.elements.name.value;run(async()=>{await api('/api/groups',{name});await manage();});};
  document.querySelectorAll('[data-group-rename]').forEach(b=>b.onclick=()=>run(async()=>{const g=groups.find(g=>g.id===Number(b.dataset.groupRename)),name=prompt('新的分组名称',g.name);if(name?.trim()){await api('/api/groups/'+g.id,{name},'PUT');await manage();}}));
  document.querySelectorAll('[data-group-remove]').forEach(b=>b.onclick=()=>run(async()=>{const id=Number(b.dataset.groupRemove),g=groups.find(g=>g.id===id);if(confirm(`删除分组“${g.name}”？演员和作品会保留。`)){await api('/api/groups/'+id,{},'DELETE');if(chosen===String(id)){location.href='/center/actors';return;}await manage();}}));
 }
 async function membership(id){
  const [all,actors]=await Promise.all([api('/api/groups'),api('/api/actors')]);groups=all;const actor=actors.find(a=>a.id===id);if(!actor)throw Error('演员不存在');const ids=new Set((actor.groups||[]).map(g=>g.id));
  StudioBridge.dialog('设置演员分组',`<p class="studio-note">${esc(actor.display_name||actor.name)} · 可以选择多个分组，不选表示未分组。</p><form id="group-membership"><div class="group-choice-list">${groups.map(g=>`<label><input type="checkbox" value="${g.id}" ${ids.has(g.id)?'checked':''}>${esc(g.name)}</label>`).join('')||'<p class="studio-note">请先通过左侧“管理分组”创建分组。</p>'}</div><button class="btn-primary">保存分组</button></form>`);
  document.getElementById('group-membership').onsubmit=e=>{e.preventDefault();const group_ids=[...e.currentTarget.querySelectorAll('input:checked')].map(i=>Number(i.value));run(async()=>{await api('/api/actors/'+id,{group_ids},'PATCH');document.getElementById('studio-dialog').close();await navigation();await LibraryActors.refresh();StudioBridge.toast('分组已保存');});};
 }
 function controls(){
  document.querySelectorAll('[data-actor-card]').forEach(card=>{if(card.querySelector('[data-actor-group]')||card.querySelector('[data-restore-actor]'))return;const b=document.createElement('button');b.type='button';b.className='actor-follow-small';b.dataset.actorGroup=card.dataset.actorCard;b.textContent='设置分组';b.onclick=()=>run(()=>membership(Number(b.dataset.actorGroup)));card.querySelector('.studio-actor-actions').append(b);});
  const dossier=document.querySelector('.dossier-actions');if(dossier&&!document.getElementById('dossier-groups')&&!document.getElementById('workspace-restore')){const b=document.createElement('button');b.id='dossier-groups';b.className='btn-secondary';b.textContent='设置分组';b.onclick=()=>run(()=>membership(Number(location.pathname.split('/').pop())));dossier.append(b);}
 }
 new MutationObserver(controls).observe(document.getElementById('studio-content'),{childList:true,subtree:true});controls();run(navigation);
})();
