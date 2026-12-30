const $ = id => document.getElementById(id);
const format = new Intl.NumberFormat('zh-CN');
const num = value => format.format(value);
const reduced = matchMedia('(prefers-reduced-motion: reduce)');
const state = {year:null, scope:'all',key:'',page:1,source:''};
let overview, frame, controller, epoch, playback, playTimer, drag, returnFocus;
const pendingCast = new Map(), castRunning = new Set();
let revision=0;
const castCache = new Map();
const yearsBySource = new Map();
let membership='all', recordRequest, returnScroll;
let focusQueue=[],focusIndex=0, exitScene, lastScene, refreshOnFocus=false;
const workNodes=new WeakMap();
const holdingLabels={all:'R18 总数',matched:'已收录',missing:'未收录',unmatched:'待确认'};
const theaterReturn='yingcang:theater-holdings:return';
let spectral=false, spectrumRequest, spectralMonth='', spectralPage=1;
const coverReasons={no_url:'档案海报 · 无封面地址',uncached:'档案海报 · 封面未缓存',failed:'档案海报 · 有下载失败记录',invalid:'档案海报 · 缓存缺失或图片无法解码'};
const sourceLabels = {library:'我的数据库',r18:'R18 数据库'};

function el(tag, text='', className='') {
 const node = document.createElement(tag);
 node.textContent = text;
 if (className) node.className = className;
 return node;
}
function button(text, action, className='') {
 const node = el('button', text, className);
 node.type = 'button';
 node.onclick = action;
 return node;
}
function image(url, className='') {
 const node = el('div', '', className);
 if (url) {
  const img = el('img');
  img.alt = '';
  img.decoding = 'async';
  img.loading = className === 'cover' ? 'lazy' : 'eager';
  img.onerror = () => img.remove();
  img.src = url;
  node.append(img);
 }
 return node;
}
async function request(path, params={}, signal) {
 const response = await fetch('/api/studio/time-theater/'+path+'?'+new URLSearchParams(params), {signal});
 const body = await response.json();
 if (!response.ok) throw Error(typeof body.detail === 'string' ? body.detail : '暂时无法读取本地发行记录');
 return body;
}
function showRecord(work, event) {
 const clicked=event.currentTarget;
 returnFocus=clicked;
 focusQueue=[...clicked.parentElement.children].map(node=>workNodes.get(node)).filter(Boolean);
 if(!focusQueue.includes(work))focusQueue=frame?.featured?.includes(work)?frame.featured:[work];
 focusIndex=focusQueue.indexOf(work);
 const dialog=$('record');
 stop();
 renderFocus(work);
 dialog.showModal();
 curtain(dialog);
}
function renderFocus(work) {
 recordRequest?.abort();
 $('focus-prev').disabled=focusIndex<=0;
 $('focus-next').disabled=focusIndex>=focusQueue.length-1;
 $('focus-position').textContent=(focusIndex+1)+' / '+focusQueue.length;
 $('record').scrollTop=0;
 const body = $('record-body');
 const title = el('h2', work.title || work.code);
 title.id = 'record-title';
 body.replaceChildren(artwork(work, 'record-cover'), el('p', work.code, 'code'), title);
 if (work.title_original && work.title_original !== work.title) body.append(el('p',work.title_original));
 body.append(el('p',[work.released,work.studio,work.series_name].filter(Boolean).join(' · ')));
 if(work.membership)body.append(el('p',holdingLabels[work.membership]+(work.holding_reason?' · '+work.holding_reason:'')));
 if(work.cover_state) {
  const note=el('small','','cover-note');
  body.append(note);
  const update=()=>note.textContent=coverReasons[work.cover_state]||'';
  update();
  body.querySelector('.record-cover img')?.addEventListener('error',update,{once:true});
 }
 const cast = el('div','','cast-links');
 for (const actor of work.actors || []) cast.append(button(actor.name, ()=>{
  returnFocus = null;
  $('record').close();
  go('actor',actor.kind+':'+actor.id);
 }));
 body.append(cast);
 if (work.detail) {
  const link = el('a','打开阅览详情');
  link.href = work.detail;
  link.target = '_blank';
  link.rel = 'noopener';
  link.onclick=()=>{refreshOnFocus=true;};
  body.append(link);
 } else if (work.code && work.membership==='missing') {
  const link = el('a','打开添加作品');
  link.href = '/center/works?add='+encodeURIComponent(work.code)+'&from=theater';
  link.onclick=()=>{
   try{
    const saved=history.state?.theater;
    if(saved)sessionStorage.setItem(theaterReturn,JSON.stringify({...saved,scroll:window.scrollY}));
   }catch{}
  };
  body.append(link);
 }
 if(work.cid){
  recordRequest=new AbortController();
  const extra=el('div','正在读取 R18 详情…','muted');
  body.append(extra);
  request('record',{cid:work.cid},recordRequest.signal).then(data=>{
   const text=[data.title_en,data.runtime_mins?data.runtime_mins+' 分钟':'',data.comment_ja || data.comment_en].filter(Boolean);
   extra.replaceChildren(...text.map(value=>el('p',String(value))));
  }).catch(error=>{if(error.name!=='AbortError')extra.textContent=error.message;});
 }
}
function moveFocus(delta){
 const index=focusIndex+delta;
 if(index<0||index>=focusQueue.length)return;
 focusIndex=index;
 renderFocus(focusQueue[index]);
 if(!$('record').contains(document.activeElement)||document.activeElement.disabled){
  $('focus-position').focus({preventScroll:true});
 }
 curtain($('record-body'));
}
$('focus-prev').onclick=()=>moveFocus(-1);
$('focus-next').onclick=()=>moveFocus(1);
$('record').addEventListener('keydown',event=>{
 if(!['ArrowLeft','ArrowRight'].includes(event.key)||event.altKey||event.ctrlKey||event.metaKey)return;
 event.preventDefault();
 moveFocus(event.key==='ArrowLeft'?-1:1);
});
$('record').addEventListener('close',()=>{
 recordRequest?.abort();focusQueue=[];
 returnFocus?.focus({preventScroll:true});
 refreshHoldings();
});
function createWork(work, type) {
 const node = button('', event=>showRecord(work,event),type);
 workNodes.set(node,work);
 const cover = artwork(work,type==='work'?'cover':'poster-cover');
 cover.append(el('span',work.code || work.cid,'code'));
 const title = el('strong',work.title || work.code);
 node.append(cover,title);
 if(work.membership){
  node.dataset.holding=work.membership;
  node.title=[holdingLabels[work.membership],work.holding_reason].filter(Boolean).join(' · ');
  if(type==='poster')cover.append(el('span',holdingLabels[work.membership],'holding-label'));
 }
 if (type==='work') {
  if (work.title_original && work.title_original !== work.title) node.append(el('small',work.title_original));
  node.append(el('small',[work.studio,work.released].filter(Boolean).join(' · ')));
  if (work.membership) node.append(el('small',membershipLabels[work.membership],'holding-label'));
 }
 return node;
}
function ranks(target, items, type) {
 const list = $(target), old = new Map([...list.children].map(node=>[node.dataset.key,node.getBoundingClientRect().top]));
 const max = items[0]?.count || 1;
 list.replaceChildren();
 if (!items.length) list.append(el('p','此处暂无可确认的发行记录','muted'));
 for (const [i,item] of items.entries()) {
  const key = type==='actor'?item.kind+':'+item.id:item.id;
  const node = button('',()=>go(type,key),'rank');
  node.dataset.key = key;
  node.style.setProperty('--weight',item.count/max);
  if (type==='actor') {
   const portrait = image(item.avatar,'portrait');
   portrait.prepend(el('span',item.name.slice(0,1)));
   node.append(portrait);
  } else node.append(el('span',String(i+1).padStart(2,'0'),'rank-no'));
  node.append(el('strong',item.name),el('span',num(item.count)+' 部','count'));
  list.append(node);
 }
 if (!reduced.matches) for (const node of list.children) {
  if (old.has(node.dataset.key)) {
   const offset = old.get(node.dataset.key)-node.getBoundingClientRect().top;
   if (Math.abs(offset)>1 && Math.abs(offset)<240) node.animate([{translate:'0 '+offset+'px'},{translate:'0 0'}],{duration:290,easing:'ease-out'});
  }
 }
}
function render(data) {
 const key=state.source+':'+state.year;
 const moved=lastScene!==null&&lastScene!==undefined&&key!==lastScene;
 const ghost=moved&&!reduced.matches&&$('spectrum').hidden?copyScene():null;
 lastScene=key;
 const title = state.year ?? '日期不明';
 const top = data.makers.find(maker=>maker.id!=='unknown');
 $('heading').textContent = title;
 $('heading').classList.toggle('undated',state.year===null);
 $('scope-label').textContent = data.label || '作品发行档案';
 $('summary').textContent = num(data.features?.count??data.count)+' 部作品'+(top?' · '+top.name+' 发行 '+num(top.count)+' 部':'');
 $('dock-year').textContent=title;
 $('holding-dock').hidden=state.source!=='r18';
 $('year-actors').hidden=true;
 const previous=data.features?.previous, difference=(data.features?.count||0)-(previous?.count||0);
 feature('year-change',previous?'较 '+previous.year+' 年 '+(difference>0?'+':'')+num(difference)+' 部':'');
 feature('year-prefixes',data.features?.prefixes.length?'主要前缀 · '+data.features.prefixes.map(item=>item.prefix+' '+num(item.count)).join(' / '):'');
 $('holding-stats').replaceChildren(...(data.holdings ? Object.entries(holdingLabels).map(([key,label])=>{
  const node=button(label+' '+num(key==='all'?data.count:data.holdings[key]||0),()=>setMembership(key));
  node.setAttribute('aria-pressed',String(key===membership));
  return node;
 }):[]));
 const featured = data.featured[0];
 $('spotlight').replaceChildren();
 if (featured) {
  $('spotlight').append(button((featured.code || featured.cid)+'  ·  '+(featured.title || '查看档案'),event=>showRecord(featured,event),'featured'));
 }
 $('posters').replaceChildren(...data.featured.map(item=>createWork(item,'poster')));
 const tones = [28,173,214,260];
 document.body.style.setProperty('--hue',tones[Math.floor((state.year ?? 0)/10)%tones.length]);
 const chronology = data.years.filter(([year])=>year!==null);
 $('era').hidden = state.scope === 'all';
 if (state.scope !== 'all') {
  $('era-title').textContent = chronology.length ? chronology[0][0]+'—'+chronology.at(-1)[0]+' · 发行轨迹' : '发行轨迹';
  const peak = Math.max(1,...chronology.map(([,count])=>count));
  $('history').replaceChildren(...chronology.map(([year,count])=>{
   const node = button('',()=>setYear(year),'year-stop');
   node.style.setProperty('--level',Math.sqrt(count/peak));
   node.setAttribute('aria-current',String(year===state.year));
   node.setAttribute('aria-label',year+' 年 '+num(count)+' 部');
   node.append(el('span',String(year)),el('b',num(count)));
   return node;
  }));
 }
 ranks('makers',data.makers,'maker');
 ranks('series',data.series,'series');
 $('works').replaceChildren(...data.items.map(item=>createWork(item,'work')));
 if (!data.items.length) $('works').append(el('p','当前条件下暂无作品。','muted'));
 $('program').hidden = false;
 $('more').hidden = !data.next;
 $('more').disabled = false;
 $('reset').hidden = state.scope === 'all';
 history.replaceState({...history.state,theater:{source:state.source,year:state.year,scope:state.scope,key:state.key,membership,accent:$('holding-accent').value,strength:$('holding-strength').value}},'');
 if(Number.isFinite(returnScroll)){
  window.scrollTo(0,returnScroll);
  returnScroll=undefined;
 }
 if (!reduced.matches) {
  epoch?.cancel();
  if(ghost){
   ghost.animate([{opacity:1,transform:'none'},{opacity:0,transform:'translateY(-8px) scale(.98)'}],
    {duration:280,easing:'ease-out',fill:'forwards'}).finished.then(()=>ghost.remove(),()=>ghost.remove());
  }
  epoch = $('scene').animate([{opacity:ghost ? .14 : .56,transform:'translateY(8px)'},{opacity:1,transform:'none'}],
    {duration:330,easing:'cubic-bezier(.22,.72,.28,1)'});
  for(const [index,poster] of [...$('posters').children].entries()){
   poster.animate([{opacity:0,translate:'0 8px'},{opacity:Number(getComputedStyle(poster).opacity),translate:'0 0'}],
    {duration:245,delay:index*22,fill:'backwards',easing:'ease-out'});
  }
 }
}
function feature(id,text){
 const node=$(id);node.hidden=!text;node.textContent=text;
}
function showCast(actors){
 ranks('actors',actors,'actor');
 feature('year-actors',actors.length?'活跃演员 · '+actors.slice(0,3).map(actor=>actor.name+' '+num(actor.count)).join(' / '):'');
}
function copyScene(){
 exitScene?.remove();
 const scene=$('scene'),ghost=scene.cloneNode(true);
 ghost.removeAttribute('id');
 ghost.querySelectorAll('[id]').forEach(node=>{
  node.dataset.scenePart=node.id;
  node.removeAttribute('id');
 });
 ghost.classList.add('scene-exit');
 ghost.setAttribute('aria-hidden','true');
 ghost.inert=true;
 ghost.style.width=scene.getBoundingClientRect().width+'px';
 ghost.style.left=scene.offsetLeft+'px';
 ghost.style.top=scene.offsetTop+'px';
 scene.after(ghost);
 return exitScene=ghost;
}
async function loadCast(params, version) {
 const source=params.source;
 pendingCast.set(source,{params, version});
 const cached = castCache.get(JSON.stringify(params));
 if (cached) {
  showCast(cached);
  pendingCast.delete(source);
  return;
 }
 $('actors').replaceChildren(el('p','正在统计本年演员…','muted'));
 if (castRunning.has(source)) return;
 castRunning.add(source);
 try {
  while (pendingCast.has(source)) {
   const next = pendingCast.get(source);
   pendingCast.delete(source);
   try {
    const {actors} = await request('cast',next.params);
    if (revision===next.version) {
     if (castCache.size>=18) castCache.delete(castCache.keys().next().value);
     castCache.set(JSON.stringify(next.params),actors);
     showCast(actors);
    }
   } catch {
    if (revision===next.version) $('actors').replaceChildren(el('p','暂时无法读取演员统计','muted'));
   }
  }
 } finally {castRunning.delete(source);}
}
function stop() {
 clearTimeout(playTimer);
 playback = undefined;
 $('play').textContent = '播放';
 $('play').setAttribute('aria-pressed','false');
}
function playbackNext() {
 clearTimeout(playTimer);
 if (!playback) return;
 if (state.year!==null && state.year>=Number($('year').max)) return stop();
 const token = playback;
 playTimer=setTimeout(()=>{
  if (playback!==token) return;
  const year = state.year===null ? Number($('year').min) : state.year+1;
  setYear(year,true);
 }, 1600/Number($('speed').value));
}
async function load(page=1) {
 controller?.abort();
 const current = new AbortController();
 controller = current;
 const {year,scope,key,source} = state;
 const params = {...(year===null?{}:{year}),scope,key,source,membership:source==='r18'?membership:'all'};
 if(page===1){spectrumRequest?.abort();$('spectrum').inert=true;$('spectrum-toggle').disabled=true;}
 const version = page===1?++revision:revision;
 $('more').disabled = true;
 try {
  const data = await request('exhibition',{...params,page},current.signal);
  if (current.signal.aborted) return;
  frame = data;
  state.page = page;
  if (page===1) {
   render(data);
   syncSpectrum();
   void loadCast(params,version);
   playbackNext();
  } else {
   $('works').append(...data.items.map(item=>createWork(item,'work')));
   $('more').hidden = !data.next;
  }
 } catch(error) {
  if (!current.signal.aborted) {
   stop();
   $('summary').textContent = error.message;
  }
 } finally {
  if (current===controller) {
   $('more').disabled = false;
   $('spectrum-toggle').disabled=false;
   $('spectrum').inert=false;
  }
 }
}
function setYear(year, auto=false) {
 if (!auto) stop();
 clearTimeout(drag);
 state.year = year;
 yearsBySource.set(state.source,year);
 if (year!==null) $('year').value = year;
 $('year').setAttribute('aria-valuetext',year===null?'日期不明':year+' 年');
 $('unknown').setAttribute('aria-pressed',String(year===null));
 load();
}
function go(scope,key='') {
 if (scope===state.scope && key===state.key) return;
 state.scope=scope;
 state.key=key;
 $('reset').hidden = scope==='all';
 setYear(state.year);
 window.scrollTo(0,0);
}
function setMembership(value){
 membership=value;
 $('holding-filter').value=value;
 stop();
 load();
}
$('holding-filter').onchange=event=>setMembership(event.target.value);
function holdingAppearance(){
 document.body.dataset.holdingAccent=$('holding-accent').value;
 document.body.dataset.holdingStrength=$('holding-strength').value;
 if(history.state?.theater)history.replaceState({...history.state,theater:{...history.state.theater,accent:$('holding-accent').value,strength:$('holding-strength').value}},'');
};
$('holding-accent').onchange=()=>{
 if($('holding-accent').value!=='all'&&$('holding-strength').value==='0')$('holding-strength').value='1';
 holdingAppearance();
};
$('holding-strength').onchange=()=>{
 if($('holding-strength').value!=='0'&&$('holding-accent').value==='all')$('holding-accent').value='matched';
 holdingAppearance();
};
holdingAppearance();
$('reset').onclick = ()=>go('all');
$('year').oninput = ()=>{
 stop();
 const year = Number($('year').value);
 $('year').setAttribute('aria-valuetext',year+' 年');
 clearTimeout(drag);
 controller?.abort();
 drag = setTimeout(()=>setYear(year),125);
};
$('first').onclick = ()=>setYear(Number($('year').min));
$('last').onclick = ()=>setYear(Number($('year').max));
for (const [id,delta] of [['prev',-1],['next',1]]) $(id).onclick = ()=>{
 const slider=$('year');
 setYear(Math.max(Number(slider.min),Math.min(Number(slider.max),Number(slider.value)+delta)));
};
$('unknown').onclick = ()=>setYear(state.year===null ? Number($('year').value) : null);
$('more').onclick = ()=>{if (frame?.next) {stop();load(state.page+1);}};
$('play').onclick = ()=>{
 if (playback) return stop();
 playback = Symbol();
 $('play').textContent = '暂停';
 $('play').setAttribute('aria-pressed','true');
 if (state.year===null || state.year>=Number($('year').max)) setYear(Number($('year').min),true);
 else playbackNext();
};
window.addEventListener('pagehide',()=>{stop();controller?.abort();sourceRequest?.abort();comparisonRequest?.abort();recordRequest?.abort();pendingCast.clear();revision++;clearTimeout(drag);epoch?.cancel();exitScene?.remove();});
window.addEventListener('pageshow',event=>{if(event.persisted && overview && !$('theater-stage').hidden) load();});
document.addEventListener('visibilitychange',()=>{if(document.hidden){stop();refreshOnFocus=true;}else refreshHoldings();});
window.addEventListener('focus',refreshHoldings);
function refreshHoldings(){
 if(refreshOnFocus&&state.source==='r18'&&!$('theater-stage').hidden&&!$('record').open&&!document.hidden){
  refreshOnFocus=false;
  castCache.clear();
  void load();
 }
}

let sourceRequest;
function selectSources(){
 stop();
 controller?.abort();
 comparisonRequest?.abort();
 sourceRequest?.abort();
 pendingCast.clear();
 revision++;
 clearTimeout(drag);
 $('selection').hidden=false;
 $('comparison').hidden=true;
 $('theater-stage').hidden=true;
 syncDocks(false);
 $('program').hidden=true;
 $('reset').hidden=true;
 $('change-source').hidden=!overview;
 $('change-source').textContent='回到年度';
 $('change-source').focus();
}
$('change-source').onclick=()=>{
 if($('selection').hidden)selectSources();
 else if(overview){ $('source-error').textContent=''; activateSource(state.source); }
};
function curtain(node){
 if(!reduced.matches)node.animate([{opacity:.45,transform:'translateY(8px)'},{opacity:1,transform:'none'}],{duration:300,easing:'ease-out'});
}
async function activateSource(source,restored){
 stop();
 sourceRequest?.abort();
 const selection=new AbortController();
 sourceRequest=selection;
 $('source-error').textContent='正在读取'+sourceLabels[source]+'的发行索引…';
 try {
  const result = await request('overview',{source},selection.signal);
  if(selection.signal.aborted)return;
  controller?.abort();
  overview=result;
  frame=null;
  castCache.clear();
  Object.assign(state,{source,scope:restored?.scope || 'all',key:restored?.key || '',page:1});
  if(restored){
   returnScroll=restored.scroll;
   yearsBySource.set(source,restored.year);
   membership=restored.membership || 'all';
   $('holding-filter').value=membership;
   $('holding-accent').value=restored.accent || 'all';
   $('holding-strength').value=restored.strength ?? '2';
   holdingAppearance();
  }
  $('selection').hidden=true;
  $('theater-stage').hidden=false;
  lastScene=null;
  $('dock-year').textContent='—';
  $('holding-stats').replaceChildren();
  for(const id of ['year-change','year-actors','year-prefixes'])feature(id,'');
  syncDocks(true);
  $('change-source').hidden=false;
  $('change-source').textContent='切换数据源';
  $('program').hidden=true;
  $('posters').replaceChildren();
  $('spotlight').replaceChildren();
  $('summary').textContent='正在载入年度档案…';
  $('scope-label').textContent=sourceLabels[source];
  $('heading').textContent=sourceLabels[source];
  $('heading').classList.add('undated');
  $('source-error').textContent='';
  curtain($('theater-stage'));
  mountTimeline(result,source);
  $('heading').tabIndex=-1;
  $('heading').focus();
 }catch(error){
  if(!selection.signal.aborted)$('source-error').textContent=error.message;
 }
}
function mountTimeline(overview,source){
 const years = overview.years;
 const first = years[0]?.[0], last = years.at(-1)?.[0];
 $('source').textContent = sourceLabels[source];
 $('unknown').textContent = '日期不明 · '+num(overview.unknown);
 $('unknown').hidden = !overview.unknown;
 const empty=first===undefined;
 $('year').disabled=empty;
 for(const id of ['first','prev','play','next','last','speed'])$(id).disabled=empty;
 $('decades').replaceChildren();
 if (!empty) {
  Object.assign($('year'),{min:first,max:last,value:last});
  $('decades').replaceChildren(...Array.from(new Set([first,...years.map(([year])=>year)
   .filter(year=>year%10===0 && year-first>=5 && last-year>=5),last])).map(year=>{
    const tick = button(String(year),()=>setYear(year));
    tick.style.left = first===last ? '0%' : 100*(year-first)/(last-first)+'%';
    return tick;
   }));
 }
 $('year-dock').hidden = false;
 const preferred=yearsBySource.get(source);
 const available=preferred===null?overview.unknown>0:preferred>=first&&preferred<=last;
 setYear(available?preferred:years.findLast(([year])=>year<=new Date().getFullYear())?.[0] ?? last ?? null);
}
function syncDocks(visible){
 $('year-dock').hidden=!visible;
 $('holding-dock').hidden=!visible||state.source!=='r18';
 if(!visible){exitScene?.remove(); spectrumRequest?.abort();}
 else if(frame)syncSpectrum();
}
const dockObserver=new ResizeObserver(()=>{
 document.body.style.setProperty('--year-dock-height',$('year-dock').offsetHeight+'px');
});
dockObserver.observe($('year-dock'));

const membershipLabels={matched:'个人已收录',missing:'个人未收录',unmatched:'番号不可比对'};
let comparisonRequest, comparisonYear, comparisonPage=1, haveComparisonYear=false, comparisonFromSelection=false;
const comparisonButton=$('compare-open');
function closeComparison(){
 comparisonRequest?.abort();
 $('comparison').hidden=true;
 if(overview&&!comparisonFromSelection){
  $('theater-stage').hidden=false;
  syncDocks(true);
  $('program').hidden=!frame;
  if(!frame)load();
 }else $('selection').hidden=false;
 comparisonButton.focus();
}
comparisonButton.onclick=()=>{
 if(!$('comparison').hidden)return closeComparison();
 stop();
 clearTimeout(drag);
 controller?.abort();
 sourceRequest?.abort();
 pendingCast.clear();
 revision++;
 comparisonFromSelection=!$('selection').hidden;
 $('selection').hidden=$('theater-stage').hidden=$('program').hidden=true;
 syncDocks(false);
 $('comparison').hidden=false;
 curtain($('comparison'));
 if(!haveComparisonYear && state.source){comparisonYear=state.year;haveComparisonYear=true;}
 void loadComparison();
};
$('compare-close').onclick=closeComparison;
$('compare-maker').onchange=$('compare-membership').onchange=()=>loadComparison();
$('compare-more').onclick=()=>loadComparison(comparisonPage+1);
async function loadComparison(page=1){
 comparisonRequest?.abort();
 const pending=new AbortController();
 comparisonRequest=pending;
 const maker=$('compare-maker').value;
 $('compare-status').textContent='正在核对两个资料库…';
 $('compare-more').disabled=true;
 if(page===1)$('compare-works').replaceChildren();
 try{
  const data=await request('compare',{...(comparisonYear==null?{}:{year:comparisonYear}),maker,
   membership:$('compare-membership').value,page},pending.signal);
  if(pending.signal.aborted)return;
  if(!haveComparisonYear && data.years.some(item=>item.year!==null)){
   const dated=data.years.filter(item=>item.year!==null);
   comparisonYear=(dated.findLast(item=>item.year<=new Date().getFullYear()) || dated.at(-1)).year;
   haveComparisonYear=true;
   return loadComparison();
  }
  comparisonPage=page;
  if(page===1)renderComparison(data,maker);
  $('compare-works').append(...data.items.map(item=>createWork(item,'work')));
  if(page===1&&!data.items.length)$('compare-works').append(el('p','当前筛选没有作品','muted'));
  $('compare-more').hidden=!data.next;
 }catch(error){
  if(!pending.signal.aborted)$('compare-status').textContent=error.message;
 }finally{
  if(pending===comparisonRequest)$('compare-more').disabled=false;
 }
}
function renderComparison(data,maker){
 const peak=Math.max(1,...data.years.map(item=>Math.max(item.r18,item.library)));
 const active=data.years.find(item=>item.year===(comparisonYear??null));
 $('compare-status').textContent=active
  ? (active.year??'日期不明')+' · 我的库 '+num(active.library)+' 部 · R18 '+num(active.r18)+' 部 · 重合 '+num(active.matched)+' 部'
  :'当前年份暂无发行记录';
 $('compare-years').replaceChildren(...data.years.map(item=>{
  const node=button('',()=>{
   haveComparisonYear=true;
   comparisonYear=item.year;
   $('compare-maker').value='';
   void loadComparison();
  },'compare-year');
  node.setAttribute('aria-current',String(item===active));
  node.setAttribute('aria-label',(item.year??'日期不明')+' 我的数据库 '+item.library+' 部，R18 '+item.r18+' 部，重合 '+item.matched+' 部');
  node.append(el('strong',String(item.year??'未定')));
  for(const kind of ['library','r18']){
   const bar=el('i','',kind);
   bar.style.setProperty('--share',Math.sqrt(item[kind]/peak));
   node.append(bar);
  }
  node.append(el('small',num(item.matched)+' 重合'));
  return node;
 }));
 $('compare-years').querySelector('[aria-current=true]')?.scrollIntoView({block:'nearest',inline:'center'});
 $('compare-maker').replaceChildren(new Option('全部厂商',''),...data.makers.map(item=>new Option(item.name,item.id)));
 $('compare-maker').value=maker;
 $('compare-actions').replaceChildren(...['matched','missing'].map(value=>button('查看'+membershipLabels[value],()=>{
  $('compare-membership').value=value;
  void loadComparison();
 })));
 const cards=maker?data.makers.filter(item=>item.id===maker):data.makers.slice(0,6);
 $('compare-makers').replaceChildren(...cards.map(item=>{
  const node=button('',()=>{$('compare-maker').value=item.id;void loadComparison();});
  node.append(el('strong',item.name),el('span',num(item.matched)+' / '+num(item.total)+' · '+(100*item.matched/item.total).toFixed(1)+'%'));
  return node;
 }));
}

for(const node of document.querySelectorAll('[data-source-choice]')){
 node.onclick=()=>activateSource(node.dataset.sourceChoice);
}
curtain($('selection'));
try{
 const sources=await request('sources');
 for(const node of document.querySelectorAll('[data-source-choice]')){
  const info=sources[node.dataset.sourceChoice];
  node.disabled=!info.available;
  node.querySelector('[data-source-status]').textContent=info.available?num(info.count)+' 条作品记录 · 可浏览':info.message;
 }
 comparisonButton.disabled=!sources.r18.available;
 let restored=history.state?.theater;
 try{
  const saved=sessionStorage.getItem(theaterReturn);
  if(saved)restored=JSON.parse(saved);
  sessionStorage.removeItem(theaterReturn);
 }catch{}
 if(restored && sources[restored.source]?.available)void activateSource(restored.source,restored);
}catch(error){$('source-error').textContent=error.message;}


function pigment(work){
 const name=work.maker && work.maker!=='unknown'?work.maker:work.code?.match(/^[a-z]+/i)?.[0];
 let hash=0;
 for(const c of name||'')hash=(hash*31+c.charCodeAt(0))>>>0;
 return name ? (hash*137.508)%360 : 202;
}

function artwork(work,kind){
 if(!work.cover_state && !work.membership)return image(work.cover,kind);
 const box=image(work.cover,kind);
 function compose(){
  box.classList.add('has-print');
  box.style.setProperty('--ink',pigment(work));
  const print=el('span','','archive-print');
  print.append(el('span',[work.released?.slice(0,4),work.studio].filter(Boolean).join('   /   ')),
   el('b',work.code||work.cid||work.title),
   el('span',work.actors?.map(a=>a.name).join('  ·  ')||work.title));
  box.prepend(print);
 }
 if(work.cover)box.querySelector('img').addEventListener('error',()=>{
  work.cover_state='invalid';
  work.cover='';
  compose();
 },{once:true});
 else compose();
 return box;
}

function syncSpectrum(){
 const enabled=spectral && state.source==='r18';
 $('spectrum-toggle').setAttribute('aria-pressed',String(enabled));
 $('spectrum-toggle').textContent=enabled?'作品集合':'作品光谱';
 $('spectrum').hidden=!enabled;
 $('posters').hidden=enabled;
 spectrumRequest?.abort();
 if(enabled){
  spectralMonth='';
  loadSpectrum(1);
 }else{
  $('sp-map').replaceChildren();
  if(state.source==='r18')curtain($('posters'));
 }
}
$('spectrum-toggle').onclick=()=>{
 stop();
 spectral=!spectral;
 syncSpectrum();
};
$('sp-prev').onclick=()=>{stop();loadSpectrum(spectralPage-1);};
$('sp-next').onclick=()=>{stop();loadSpectrum(spectralPage+1);};

async function loadSpectrum(page){
 spectrumRequest?.abort();
 const current=spectrumRequest=new AbortController();
 const {year,key,scope}=state;
 const params={key,scope,membership,page};
 if(year!==null)params.year=year;
 if(spectralMonth!=='')params.month=spectralMonth;
 const map=$('sp-map');
 $('spectrum').inert=false;
 map.inert=true;
 $('sp-prev').disabled=$('sp-next').disabled=true;
 $('spectrum-count').textContent='读取中…';
 try{
  const data=await request('spectrum',params,current.signal);
  if(current.signal.aborted)return;
  spectralPage=page;
  const pages=Math.max(1,Math.ceil(data.total/data.size));
  $('spectrum-count').textContent=num(data.total)+' 部 · '+page+' / '+pages;
  $('sp-prev').disabled=page<=1;
  $('sp-next').disabled=page>=pages;
  const peak=Math.max(1,...Object.values(data.months));
  const options=year===null?['','0']:['',...Array.from({length:12},(_,i)=>String(i+1))];
  $('sp-months').replaceChildren(...options.map(value=>{
   const count=value===''?Object.values(data.months).reduce((a,b)=>a+b,0):data.months[value]||0;
   const text=value===''?'全部':value==='0'?'未知':value+'月';
   const tab=button(text,()=>{stop();spectralMonth=value;loadSpectrum(1);});
   tab.disabled=!count;
   tab.setAttribute('aria-pressed',String(value===spectralMonth));
   tab.title=text+' · '+num(count)+' 部';
   tab.setAttribute('aria-label',tab.title);
   tab.style.setProperty('--density',Math.sqrt(Math.min(1,count/peak)));
   return tab;
  }));
  const groups=new Map();
  for(const work of data.items){
   const name=work.maker!=='unknown'&&work.studio || work.code?.match(/^[a-z]+/i)?.[0] || '未标明';
   if(!groups.has(name))groups.set(name,[]);
   groups.get(name).push(work);
  }
  const info=$('sp-info');
  info.textContent='每格一部 · 亮框已收录 · 空心待确认 · 悬停查看资料';
  map.replaceChildren();
  for(const [name,items] of [...groups].sort((a,b)=>b[1].length-a[1].length)){
   const row=el('div','','sp-row'), label=el('span',name), cells=el('div');
   label.title=name;
   row.append(label,cells);
   for(const work of items){
    const text=[work.released,work.code||work.cid,work.title,work.actors.map(a=>a.name).join('、'),holdingLabels[work.membership]].filter(Boolean).join(' · ');
    const dot=button('',e=>showRecord(work,e),'sp-dot');
    dot.setAttribute('aria-label',text);
    dot.title=text;
    dot.style.setProperty('--ink',pigment(work));
    dot.dataset.holding=work.membership;
    dot.onmouseenter=dot.onfocus=()=>info.textContent=text;
    workNodes.set(dot,work);
    cells.append(dot);
   }
   map.append(row);
  }
  if(!data.items.length) info.textContent='当前条件下暂无作品';
  map.scrollTop=0;
  map.inert=false;
  curtain(map);
 }catch(error){
  if(current.signal.aborted)return;
  map.replaceChildren();
  $('spectrum-count').textContent='读取失败';
  $('sp-info').textContent=error.message;
 }
}
