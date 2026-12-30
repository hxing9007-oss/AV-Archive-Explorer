(() => {
 'use strict';
 const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const nav=document.getElementById('studio-navigation'),aside=document.getElementById('studio-sidebar');if(!nav||!aside)return;
 const label=text=>{const p=document.createElement('p');p.className='sidebar-section-label';p.textContent=text;return p;};
 nav.prepend(label('资料库'));
 const settings=nav.querySelector('a[href="/center/settings"]');if(settings)settings.before(label('管理'));
 const counts=document.createElement('div');counts.className='sidebar-library-counts';counts.setAttribute('aria-label','本地资料统计');counts.textContent='正在读取资料统计';nav.before(counts);
 const recent=document.createElement('section');recent.className='sidebar-recent';recent.setAttribute('aria-label','最近浏览的演员');recent.innerHTML='<p class="sidebar-section-label">最近浏览</p><div class="sidebar-recent-items"></div>';nav.after(recent);
 const note=aside.querySelector('.studio-local-note');if(note){note.classList.add('sidebar-status');note.innerHTML='<span><i></i>本地资料库</span><small>映藏 · 8.57.0</small>';}
 async function json(url){const r=await fetch(url,{cache:'no-store'});if(!r.ok)throw Error('读取失败');return r.json();}
 async function renderRecent(visitId){
  try{
   const rows=visitId?await fetch('/api/studio/recent-actors',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({actor_id:visitId})}).then(r=>{if(!r.ok)throw Error();return r.json();}):await json('/api/studio/recent-actors');
   recent.querySelector('div').innerHTML=rows.map(a=>`<a href="/center/actors/${a.id}" ${location.pathname==='/center/actors/'+a.id?'aria-current="page"':''}><span class="recent-actor-initial">${esc(a.name.slice(0,1))}</span><span>${esc(a.name)}</span><small>↗</small></a>`).join('')||'<p class="sidebar-recent-empty">打开演员档案后<br>可在这里快速回看</p>';
  }catch{recent.querySelector('div').innerHTML='<p class="sidebar-recent-empty">最近浏览暂不可读</p>';}
 }
 const visitId=Number(location.pathname.match(/^\/center\/actors\/(\d+)$/)?.[1]);
 json('/api/stats').then(d=>counts.textContent=`${Number(d.actors).toLocaleString()} 位演员 · ${Number(d.works).toLocaleString()} 部作品`).catch(()=>counts.textContent='资料保存在本机');
 renderRecent(visitId||null);
})();
