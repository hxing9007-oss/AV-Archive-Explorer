(() => {
 'use strict';
 const esc=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
 const workURL=work=>'/works/'+encodeURIComponent(work.code);
 const playURL=work=>workURL(work)+'?play=1';
 const years=rows=>[...new Set(rows.map(work=>work.release_date.slice(0,4)))];
 const rendered=new WeakMap();
 function card(work,feature=false,hidden=false){
  const {display,secondary}=LibraryView.titles(work);
  const title=display===work.code?'':display;
  const stills=!hidden&&feature&&work.samples.length?'<div class="capsule-stills" aria-label="本地剧照">'+work.samples.map((sample,index)=>
   `<img loading="lazy" decoding="async" alt="剧照 ${index+1}" src="${esc(sample.image_url)}">`).join('')+'</div>':'';
  const badges=`<span class="capsule-badges"><span>${work.years_ago} 年前</span>${work.playable?'<span>可播</span>':''}${work.watched?'<span>已看</span>':''}</span>`;
  return `<article class="capsule-card${feature?' capsule-feature':''}" data-work-motion data-work="${esc(work.code)}" data-match-kind="${work.match_kind}">
   ${hidden?'':`<div class="capsule-media"><a class="studio-work-image capsule-cover" data-work-art href="${workURL(work)}" aria-label="查看 ${esc(work.code)} 详情">
    <img loading="lazy" decoding="async" alt="" src="${esc(work.cover_url)}">
    ${badges}
   </a>${stills}</div>`}
   <div class="capsule-copy">
    <div class="capsule-meta"><strong data-motion-code>${esc(work.code)}</strong><time datetime="${work.release_date}">${work.release_date}</time>${hidden?badges:''}</div>
    ${title?`<h3><a data-motion-title href="${workURL(work)}">${esc(title)}</a></h3>`:''}
    ${secondary?`<p class="capsule-original" lang="ja">${esc(secondary)}</p>`:''}
    ${work.label?`<span class="capsule-maker">${esc(work.label)}</span>`:''}
    ${feature&&work.summary_zh?`<p class="capsule-summary">${esc(work.summary_zh)}</p>`:''}
    ${feature&&work.summary_ja&&work.summary_ja!==work.summary_zh?`<p class="capsule-summary capsule-original" lang="ja">${esc(work.summary_ja)}</p>`:''}
    <div class="capsule-cast">${work.actors.map(actor=>`<a href="/center/actors/${actor.id}">${esc(actor.name)}</a>`).join('')}</div>
    <div class="capsule-actions"><a class="btn-secondary" href="${workURL(work)}">查看详情</a>
    ${work.playable?`<a class="btn-primary" href="${playURL(work)}">立即放映</a>`:''}</div>
   </div>
  </article>`;
 }
 const groupByYear=(rows,descending)=>years(rows).sort((a,b)=>descending?b-a:a-b)
  .map(year=>[year,rows.filter(work=>work.release_date.startsWith(year+'-'))]);

 async function render(root){
  root.classList.add('time-capsule');
  root.setAttribute('aria-busy','true');
  root.innerHTML='<p class="capsule-note" role="status">正在读取本地发行档案…</p>';
  try{
   const response=await fetch('/api/cinema/time-capsule',{cache:'no-store'});
   if(!response.ok)throw Error('无法读取本地发行档案');
   const data=await response.json();
   const [,month,day]=data.date.split('-');
   const all=[...data.exact,...data.history],span=years(all).sort();
   const restored=window.LibraryNavigation?.state('time-capsule')||{};
   root.innerHTML=`<header class="capsule-heading"><div>
    <h2>${Number(month)} 月 ${Number(day)} 日 · 那年今日</h2>
    <p>${data.exact_count?'往年同日 · '+data.exact_count+' 部':'今日无同日记录'}${span.length?` · ${span[0]===span.at(-1)?span[0]:span[0]+'—'+span.at(-1)} 年`:''}</p>
    </div><div class="capsule-tools" role="group" aria-label="纪念画廊筛选">
     <label><input type="checkbox" data-capsule-playable ${restored.playable?'checked':''}> 只看本地可播</label>
     <button class="btn-secondary" type="button" data-capsule-order aria-pressed="false">年份倒序</button>
     <button class="btn-secondary" type="button" data-capsule-random>手气随机看一部</button>
    </div></header>
    <p class="capsule-note" data-capsule-status role="status"></p>
    <div data-capsule-results></div>`;
   const playable=root.querySelector('[data-capsule-playable]'),order=root.querySelector('[data-capsule-order]');
   const random=root.querySelector('[data-capsule-random]'),results=root.querySelector('[data-capsule-results]');
   let descending=restored.descending!==false;
   function paint(){
    const hidden=window.LibraryView?.hidden()??true;
    root.classList.toggle('capsule-list',hidden);
    const filter=work=>!playable.checked||work.playable;
    const exact=data.exact.filter(filter),history=data.history.filter(filter);
    const candidates=exact.concat(history);
    random.disabled=!candidates.length;
    order.textContent=descending?'年份倒序':'年份正序';
    order.setAttribute('aria-pressed',String(!descending));
    const status=root.querySelector('[data-capsule-status]');
    status.textContent=!all.length?'本地资料库暂无这段时间的往年发行记录。':
     !candidates.length?'当前没有可放映的作品，关闭筛选可浏览本地记忆。':
     data.exact_count>data.exact.length?`已展示同日记录中排序靠前的 ${data.exact.length} 部。`:
     `当前显示 ${candidates.length} 部`;
    const exactGroups=groupByYear(exact,descending);
    const present=exactGroups.map(([year,works])=>`<section class="capsule-year">
      <h3>${year} 年 · ${works[0].years_ago} 年前的今天</h3>
      <div class="${data.exact_count>=4?'capsule-grid':'capsule-features'}">${works.map(work=>card(work,data.exact_count<4,hidden)).join('')}</div>
     </section>`).join('');
    const historySection=(works,label)=>works.length?`<section class="capsule-history"><h3>${label}</h3>
     <div class="capsule-grid">${groupByYear(works,descending).flatMap(([,items])=>items).map(work=>card(work,false,hidden)).join('')}</div></section>`:'';
    results.innerHTML=present+historySection(history.filter(work=>work.release_date.slice(5,7)===month),'往年本月发行精选')+
     historySection(history.filter(work=>work.release_date.slice(5,7)!==month),'往年相近日发行精选');
    random.onclick=()=>{
     const videos=candidates.filter(work=>work.playable),pool=videos.length?videos:candidates;
     const work=pool[Math.floor(Math.random()*pool.length)];
     if(!work)return;
     results.querySelector(`[data-work="${CSS.escape(work.code)}"] .capsule-actions a:last-child`)?.click();
    };
   }
   playable.onchange=paint;
   order.onclick=()=>{descending=!descending;paint();};
   root.addEventListener('error',event=>{
    const image=event.target;
    if(image.matches('.capsule-stills img')){
     const strip=image.parentElement;image.remove();
     if(!strip.childElementCount)strip.remove();
    }
   },true);
   window.LibraryNavigation?.register('time-capsule',()=>({playable:playable.checked,descending}));
   rendered.set(root,paint);
   paint();
  }catch(error){
   root.querySelector('.capsule-note').textContent=error.message;
   const retry=document.createElement('button');
   retry.type='button';retry.className='btn-secondary';retry.textContent='重试';
   retry.onclick=()=>void render(root);root.append(retry);
  }finally{root.removeAttribute('aria-busy');}
 }
 window.TimeCapsule={render,refresh:root=>rendered.get(root)?.()};
})();
