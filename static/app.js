'use strict';
const $ = id => document.getElementById(id);
const state = {actors: [], actorId: Number(new URLSearchParams(location.search).get('actor_id')) || Number(localStorage.getItem('actorId')) || null, terms: [],
  excluded: {genre:new Set(),series:new Set(),studio:new Set()}, selected: {genre: new Set(), series: new Set(), studio: new Set(), prefix: new Set()}, genreMode: 'and', query: '',
  exactCode: '', sort: 'release', page: 1, pageSize: 24, batchId: '', job: null, busy: false, timer: null,
  requestId: 0, actorRequestId: 0, toastTimer: null, notified: new Set(), settings: null,
  suggestions: [], suggestionRequest: 0, titlesByCode: new Map(), editingCode: '', lastLiveRefresh: 0,
  imagesHidden: window.LibraryView?LibraryView.hidden():localStorage.getItem('imagesHidden') !== 'false', contextActorId: null, groups: [], activeGroup: 'all', managingActorId: null, lookupResult: null, groupBusy: false};
const names = {javbus: 'JavBus', javdb: 'JavDB', legacy: '历史资料'};
const browsing=window.LibraryNavigation?.state('browser');
const workYears=$('work-year-filter');
const readYears=()=>['year_min','year_max'].map(name=>workYears.elements.namedItem(name).value);
function setYears(min='',max=''){
  state.yearMin=workYears.elements.year_min.value=min;
  state.yearMax=workYears.elements.year_max.value=max;
}
if(browsing&&Number(browsing.actorId)===state.actorId){
  for(const key of ['genreMode','query','exactCode','sort','batchId'])if(typeof browsing[key]==='string')state[key]=browsing[key];
  state.page=Math.max(1,Number(browsing.page)||1);
  for(const key of ['selected','excluded'])for(const kind of Object.keys(state[key]))state[key][kind]=new Set(browsing[key]?.[kind]||[]);
  $('work-query').value=state.query;$('sort').value=state.sort;$('genre-mode').value=state.genreMode;$('video-status-filter').value=browsing.videoStatus||'all';
  if($('exact-code'))$('exact-code').value=state.exactCode;
  setYears(browsing.yearMin,browsing.yearMax);
}
window.LibraryNavigation?.register('browser',()=>({actorId:state.actorId,page:state.page,query:state.query,exactCode:state.exactCode,sort:state.sort,genreMode:state.genreMode,batchId:state.batchId,videoStatus:$('video-status-filter').value,yearMin:state.yearMin,yearMax:state.yearMax,filterOpen:!$('advanced-filters').hidden,filterGroups:[...document.querySelectorAll('.library-filter-group')].map(group=>group.open),selected:Object.fromEntries(Object.entries(state.selected).map(([k,v])=>[k,[...v]])),excluded:Object.fromEntries(Object.entries(state.excluded).map(([k,v])=>[k,[...v]]))}));
const icon = (name, classes = 'h-4 w-4') => `<svg class="${classes}" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><use href="#i-${name}"/></svg>`;
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));
function safeURL(value) { try { const url = new URL(value); return ['http:', 'https:'].includes(url.protocol) ? url.href : ''; } catch { return ''; } }
function timestamp(value) { return value ? new Date(value).toLocaleString('zh-CN', {hour12: false}) : '尚未同步'; }
function mode(sources) { return sources.length > 1 ? 'merge' : sources[0]; }
function sources(value) { return value === 'merge' ? ['javbus', 'javdb'] : [value]; }
function toast(message,type='info') { window.PageFlow?.toast(message,type); }
function handle(promise) { Promise.resolve(promise).catch(error => toast(error.message,'error')); }
async function api(url, options = {}) {
  const {timeoutMs = 20000, ...requestOptions} = options;
  const controller = new AbortController(), timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(url, {...requestOptions, signal: controller.signal, headers: {'Content-Type':'application/json', ...requestOptions.headers}});
    const data = await response.json();
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : Array.isArray(data.detail) ? data.detail.map(x => x.msg).join('；') : '请求失败');
    $('connection-dot').className = 'h-1.5 w-1.5 rounded-full bg-accent'; $('connection-label').textContent = '本地服务 · SQLite';
    return data;
  } catch (error) {
    if (error.name === 'AbortError' || error instanceof TypeError) {
      $('connection-dot').className = 'h-1.5 w-1.5 rounded-full bg-red-400'; $('connection-label').textContent = '连接中断 · 请检查本地服务';
      throw new Error('无法连接本地服务，请确认应用仍在运行');
    }
    throw error;
  } finally { clearTimeout(timer); }
}
const actor = () => state.actors.find(item => item.id === state.actorId);
function setBusy(busy) {
  state.busy = busy;
  const blocked = busy || window.confirmationFlowBusy;
  document.querySelectorAll('[data-refresh]').forEach(button => {button.disabled = blocked || (button.id === 'refresh-all' ? !state.actors.length : !state.actorId);});
  document.querySelectorAll('.actor-refresh').forEach(button => {button.disabled = blocked;});
  $('profile-button').disabled = !state.actorId || window.confirmationFlowBusy;
  $('manage-actor').disabled = !state.actorId || window.confirmationFlowBusy;
}
function sidebar(open) { $('sidebar').classList.toggle('-translate-x-full', !open); $('sidebar-backdrop').hidden = !open; $('sidebar-open').setAttribute('aria-expanded', String(open)); }
const sidebarTools = $('sidebar-more-tools');
document.addEventListener('click', event => {if (!sidebarTools.contains(event.target)) sidebarTools.open = false;}, true);
sidebarTools.addEventListener('click', event => {if (event.target.closest('.sidebar-tool-button')) sidebarTools.open = false;}, true);
document.addEventListener('keydown', event => {if (event.key === 'Escape' && sidebarTools.open) {sidebarTools.open = false; sidebarTools.querySelector('summary').focus({preventScroll:true});}});
let capsuleMounted=false,catalogScroll=0;
function readingLocation(){
 const panel=$('reading-time-capsule'),open=location.hash==='#time-capsule',wasOpen=!panel.hidden;
 if(open===wasOpen)return;
 panel.hidden=!open;
 $('catalog-view').hidden=open;
 const nav=$('time-capsule-nav');
 if(open){
  catalogScroll=scrollY;nav.setAttribute('aria-current','location');sidebar(false);
  if(!capsuleMounted){capsuleMounted=true;void TimeCapsule.render(panel);}
 }else nav.removeAttribute('aria-current');
 window.scrollTo({top:open?0:catalogScroll,behavior:'instant'});
}
window.addEventListener('hashchange',readingLocation);
window.addEventListener('work-view-changed',()=>{
 TimeCapsule.refresh($('reading-time-capsule'));
 const hidden=LibraryView.hidden();
 if(state.imagesHidden!==hidden){state.imagesHidden=hidden;applyImageMode();}
});
readingLocation();
function renderActors() {
  const filter = $('actor-filter').value.trim().toLocaleLowerCase();
  const actors = state.actors.filter(item => [item.name,item.name_zh,item.name_ja,item.display_name].some(name => (name || '').toLocaleLowerCase().includes(filter)))
    .filter(item => state.activeGroup === 'all' || (state.activeGroup === 'none' ? !item.groups.length : item.groups.some(group => String(group.id) === state.activeGroup)));
  $('actor-count').textContent = actors.length === state.actors.length ? state.actors.length : `${actors.length} / ${state.actors.length}`; $('actor-empty').hidden = !!actors.length;
  $('actor-empty').textContent = filter ? '没有匹配的本地演员。' : state.activeGroup !== 'all' ? '该分组还没有女优，可在「管理女优」中分组。' : '还没有演员。搜索一个名字，建立资料库。';
  $('actor-list').innerHTML = actors.map(item => `<div data-actor-row="${item.id}" class="actor-row ${item.id === state.actorId ? 'active' : ''}">
    <button class="min-w-0 flex-1 px-1 py-2 text-left" data-actor="${item.id}" title="${esc(item.name)} · ${item.work_count} 部 · 最后同步 ${esc(timestamp(item.last_synced_at))}" ${item.id === state.actorId ? 'aria-current="true"' : ''}>
    <span class="block truncate text-xs font-semibold">${esc(item.display_name || item.name_zh || item.name)}</span>${item.name_ja && item.name_ja !== (item.display_name || item.name_zh || item.name) ? `<span class="mt-1 block truncate text-[10px] opacity-60">${esc(item.name_ja)}</span>` : ''}<span class="actor-meta">${item.work_count} 部 · 已补详情 ${item.detail_count || 0} 部</span>${item.groups.length ? `<span class="actor-meta truncate">${esc(item.groups.map(group => group.name).join(' / '))}</span>` : ''}</button>
    <button class="actor-refresh" data-actor-refresh="${item.id}" aria-label="刷新 ${esc(item.name)}" ${state.busy ? 'disabled' : ''}>${icon('refresh', 'h-3.5 w-3.5')}</button><button class="actor-refresh" data-actor-menu="${item.id}" aria-label="管理 ${esc(item.display_name || item.name)}" aria-haspopup="menu">⋯</button></div>`).join('');
}
function renderHeading() {
  const item = actor(); $('sidebar-actions-title').textContent = item ? '当前：'+(item.display_name || item.name) : '请先选择演员'; $('sidebar-actions-title').title = $('sidebar-actions-title').textContent; $('collection-title').textContent = item?.display_name || item?.name_zh || item?.name || '你的作品收藏，从这里开始';
  $('actor-avatar').textContent = item ? [...item.name][0] : '映';
  $('collection-meta').textContent = item ? `${item.name_ja ? item.name_ja + ' · ' : ''}${item.work_count} 部作品 · ${Math.max(0, item.work_count - (item.detail_count || 0))} 部详情待补全 · 最后同步 ${timestamp(item.last_synced_at)}` : '支持中文别名、日文名与部分姓名匹配';
  setBusy(state.busy);
}
async function summary() {
  const [actors, stats, groups] = await Promise.all([api('/api/actors'), api('/api/stats'),api('/api/groups')]); state.actors = actors; state.groups = groups;
  if (!['all','none',...groups.map(group => String(group.id))].includes(state.activeGroup)) state.activeGroup = 'all';
  $('actor-group-filter').innerHTML = '<option value="all">全部女优</option><option value="none">未分组</option>' + groups.map(group => `<option value="${group.id}">${esc(group.name)} (${group.actor_count})</option>`).join('');
  $('actor-group-filter').value = state.activeGroup;
  $('stat-works').textContent = $('sidebar-total').textContent = stats.works.toLocaleString();
  $('stat-actors').textContent = stats.actors.toLocaleString(); $('stat-terms').textContent = stats.categories.toLocaleString();
  if (!actor()) state.actorId = actors[0]?.id || null;
  renderActors(); renderHeading();
}
function renderTerms() {
  const positive=Object.values(state.selected).reduce((sum,set)=>sum+set.size,0), negative=Object.values(state.excluded).reduce((sum,set)=>sum+set.size,0), count=positive+negative;
  $('selected-count').textContent = count ? `包含 ${positive} 项 · 排除 ${negative} 项` : '尚未选择';
  $('filter-panel').hidden = !state.actorId;
  for (const [kind, id, row] of [['genre','category-filters',null], ['series','series-filters','series-row'], ['studio','studio-filters','studio-row'], ['prefix','prefix-filters',null]]) {
    const terms = state.terms.filter(item => item.kind === kind);
    if (row) $(row).hidden = !terms.length;
    $(id).innerHTML = (kind === 'genre' ? `<button class="filter-chip ${count ? '' : 'active'}" data-clear="true">全部作品 <span class="count">${actor()?.work_count || 0}</span></button>` : '') +
      terms.map(item => `<button class="filter-chip ${filterClass(kind,item.name)}" data-filter-state="${filterState(kind,item.name)}" data-term="${esc(item.name)}" data-kind="${kind}" title="${esc(item.originals?.length ? '原站：' + item.originals.join(' / ') : item.name)}" aria-pressed="${filterState(kind,item.name)!=='none'}" aria-label="${esc(item.name)}：${filterState(kind,item.name)==='include'?'包含，下次点击排除':filterState(kind,item.name)==='exclude'?'排除，下次点击取消':'未选，下次点击包含'}">${esc(item.kind === 'series' || item.kind === 'studio' ? metadataText(item) : item.name+(item.originals?.filter(v=>v!==item.name).length?' / '+item.originals.filter(v=>v!==item.name).join(' / '):''))}<span class="count">${item.count}</span></button>`).join('');
  }
  updateLibraryFilters();
}
async function loadTerms() {
  const id = state.actorId, request = ++state.actorRequestId;
  if (!id) {state.terms = []; renderTerms(); return;}
  const terms = await api(`/api/actors/${id}/terms`);
  if (request !== state.actorRequestId || id !== state.actorId) return;
  state.terms = terms;
  for (const [kind, set] of Object.entries(state.selected)) for (const name of set) if (!terms.some(item => item.kind === kind && item.name === name)) set.delete(name);
  for (const [kind,set] of Object.entries(state.excluded)) for (const name of set) if (!terms.some(item=>item.kind===kind&&item.name===name)) set.delete(name);
  renderTerms();
}
function empty(title, description) { $('empty-state').hidden = false; $('empty-title').textContent = title; $('empty-description').textContent = description; }
function metadataText(item) {return `中：${item.translated ? item.zh : '待补译（'+item.zh+'）'} / 日：${item.ja || '待补译'}`;}
function filterState(kind,name) {return state.excluded[kind]?.has(name)?'exclude':state.selected[kind]?.has(name)?'include':'none';}
function filterClass(kind,name) {const value=filterState(kind,name); return kind==='prefix'?(value==='include'?'active':''):value==='none'?'':value;}
function metadataBadge(item,kind) {return `<button class="tag ${filterClass(kind,item.original)}" data-filter-state="${filterState(kind,item.original)}" data-term="${esc(item.original)}" data-kind="${kind}" title="原站：${esc(item.original)}">${esc(metadataText(item))}</button>`;}
function badge(name, kind, originals = []) { return `<button class="tag ${filterClass(kind,name)}" data-filter-state="${filterState(kind,name)}" data-term="${esc(name)}" data-kind="${kind}" title="${esc(originals.length ? '原站：' + originals.join(' / ') : name)}">${esc(name)}${originals.filter(v=>v!==name).length?'<small lang="ja">'+originals.filter(v=>v!==name).map(esc).join(' / ')+'</small>':''}</button>`; }
async function loadWorks() {
  const request = ++state.requestId;
  if (!state.actorId) { $('works-grid').replaceChildren(); $('pagination').hidden = true; empty('建立你的第一份演员档案', '先查询演员基础档案，再按需获取在线作品；导入前由你确认。'); return; }
  applyImageMode();
  $('works-grid').setAttribute('aria-busy', 'true');
  const params = new URLSearchParams({actor_id:state.actorId, q:state.query, genre_mode:state.genreMode, sort:state.sort, page:state.page, page_size:state.pageSize, batch_id:state.batchId, exact_code:state.exactCode,video_status:$('video-status-filter').value});
  if(state.yearMin)params.set('year_min',state.yearMin);
  if(state.yearMax)params.set('year_max',state.yearMax);
  for (const [kind, set] of Object.entries(state.selected)) for (const value of set) params.append(kind==='prefix'?'prefix':'include_'+kind, value);
  for (const [kind,set] of Object.entries(state.excluded)) for (const value of set) params.append('exclude_'+kind,value);
  let data;
  try {data = await api('/api/works?' + params);} catch (error) {if (request === state.requestId) { $('works-grid').replaceChildren(); $('pagination').hidden = true; empty('资料加载失败',error.message);} throw error;}
  finally {if (request === state.requestId) $('works-grid').removeAttribute('aria-busy');}
  if (request !== state.requestId) return;
  const pages = Math.max(1, Math.ceil(data.total/state.pageSize));
  if (state.page > pages) {state.page = pages; return loadWorks();}
  $('result-count').textContent = `${data.total} 部作品${(Object.values(state.selected).some(set => set.size) || Object.values(state.excluded).some(set=>set.size)) ? ' · 组合筛选中' : ''}`;
  state.titlesByCode = new Map(data.items.map(item => [item.code,item]));
  let lastPrefix = null;
  $('works-grid').innerHTML = data.items.map(work => {
    const heading = state.sort === 'prefix' && lastPrefix !== work.prefix ? `<h3 class="prefix-heading">${esc(work.prefix)} 系列番号</h3>` : ''; lastPrefix = work.prefix;
    const cover = grantImageURL(work.image_url || safeURL(work.cover_url));
    return `${heading}<article class="work-card" data-work-card="${esc(work.code)}"><label class="work-select"><input type="checkbox" data-select-work="${esc(work.code)}">选择</label>${LibraryView.coverSlot(`<div class="card-image-wrap" data-library-art><button type="button" class="cover w-full" data-open-work="${esc(work.code)}" aria-label="查看 ${esc(work.code)} 作品详情"><span class="card-placeholder">${icon('film')}</span>${cover ? `<img class="relative" src="${esc(cover)}" alt="${esc(work.code)} 封面" loading="lazy" referrerpolicy="no-referrer">` : ''}${work.is_new ? '<span class="new-badge">NEW</span>' : ''}</button><button class="image-retry absolute bottom-3 left-3 rounded-lg bg-white/90 px-2 py-1 text-[10px] text-ink shadow" data-retry-image="${esc(work.code)}" hidden>重试封面</button></div>`,state.imagesHidden)}
      <div class="work-card-body"><div class="card-meta"><span class="card-code"><span data-motion-code>${esc(work.code)}</span>${work.is_new ? '<span class="card-list-new"> · NEW</span>' : ''}</span><span class="card-date">${esc(work.release_date || '日期待补')}</span></div>
      <h3 class="card-title" title="${esc(LibraryView.titles(work).display)}"><button type="button" data-open-work="${esc(work.code)}">${esc(LibraryView.titles(work).display)}</button></h3>
      <p class="card-subtitle" lang="ja" title="${esc(LibraryView.titles(work).secondary)}">${esc(LibraryView.titles(work).secondary)}</p>
      <div class="card-genres">${work.genres.slice(0,3).map(name => badge(name,'genre',work.genre_original_map?.[name] || [])).join('')}${work.genres.length>3?`<a href="/works/${encodeURIComponent(work.code)}" class="more-tags" aria-label="查看全部 ${work.genres.length} 个分类">+${work.genres.length-3}</a>`:''}</div>
      <div class="card-footer"><span class="card-association ${work.video_linked?'is-linked':''}">${work.video_linked?'已关联视频':'未关联视频'}</span><div class="card-actions">${work.video_linked?`<a href="/play/${encodeURIComponent(work.code)}" class="card-play-link">▶ 播放</a>`:''}<a href="/works/${encodeURIComponent(work.code)}" class="card-detail-link">详情 →</a><button class="card-detail-link" data-delete-work="${esc(work.code)}">删除</button></div></div></div></article>`;
  }).join('');

  $('empty-state').hidden = !!data.items.length;
  if (!data.items.length) empty('没有匹配的作品', actor()?.work_count ? '尝试取消部分分类条件，或调整检索关键词。' : '点击「刷新最新作品」开始抓取，未完成的详情会自动续爬。');
  $('pagination').hidden = pages <= 1; $('page-label').textContent = `${state.page} / ${pages}`;
  $('prev-page').disabled = state.page <= 1; $('next-page').disabled = state.page >= pages; updateLibraryFilters();
  window.LibraryNavigation?.ready();
}
function clearFilters() {$('video-status-filter').value = 'all';setYears();state.exactCode = ''; if ($('exact-code')) $('exact-code').value = ''; for (const set of [...Object.values(state.selected),...Object.values(state.excluded)]) set.clear(); state.page = 1; renderTerms();}
async function selectActor(id) {if(location.hash==='#time-capsule'){history.replaceState(history.state,'',location.pathname+location.search);readingLocation();}state.actorId = Number(id); localStorage.setItem('actorId',state.actorId); clearFilters(); state.query = ''; $('work-query').value = ''; renderActors(); renderHeading(); sidebar(false); await loadTerms(); await loadWorks();}
function toggleTerm(name, kind) {if (kind === 'prefix') {chooseNumberPrefix(name); return;} if (!state.selected[kind]) return; const set = state.selected[kind], excluded=state.excluded[kind]; if (excluded.has(name)) excluded.delete(name); else if (set.has(name)) {set.delete(name); excluded.add(name);} else set.add(name); state.page = 1; renderTerms(); handle(loadWorks());}
function renderJob(job) {
  state.job = job; $('job-panel').hidden = !job; if (!job) return;
  const busy = ['queued','running','paused'].includes(job.state); setBusy(busy);
  $('job-spinner').classList.toggle('spinning',busy); $('job-message').textContent = job.message;
  $('job-detail').textContent = `演员 ${job.actors_done}/${job.actors_total} · 已扫描 ${job.pages} 页 · 新增 ${job.new_count} 部 · 详情 ${job.detail_done || 0}/${job.detail_total || 0} · 跳过已完成 ${job.skipped_details || 0} 部` + (job.finished_at ? ` · ${timestamp(job.finished_at)}` : '');
  if (job.translation_total) $('job-detail').textContent += ` · 译文 ${job.translation_done || 0}/${job.translation_total}`;
  if (job.image_total) $('job-detail').textContent += ` · 封面 ${job.image_done || 0}/${job.image_total}`;
  $('cancel-job').hidden = !busy; $('cancel-job').disabled = false; $('job-progress').hidden = !busy;
  $('job-errors').hidden = !job.error_count; $('job-error-list').innerHTML = job.errors.map(error => `<li>${esc(error)}</li>`).join('');
}
function notifyJob(job) {
  if (state.notified.has(job.id)) return; state.notified.add(job.id);
  $('result-title').textContent = ({completed:'同步完成',partial:'同步部分完成',failed:'同步未完成',cancelled:'任务已取消',interrupted:'任务已中断'})[job.state] || '同步结果';
  $('result-summary').textContent = job.state === 'failed' ? `${job.mode === 'translate' ? '部分译文尚未完成。' : job.new_count ? `已保存 ${job.new_count} 部新作品。` : '未能抓取作品。'}${job.errors[0] || job.message}` : job.mode === 'translate' ? `本次补全 ${job.translation_success || 0} 项中日文标题与中文标签。` : `本次共发现 ${job.new_count} 部新作品，完成 ${job.detail_success || 0} 次详情分类抓取，补全 ${job.translation_success || 0} 项译文。`;
  if (job.mode === 'details') $('result-summary').textContent = `本次成功补齐 ${job.detail_success || 0} 部详情，共尝试 ${job.detail_total || 0} 部；失败记录仍可再次补齐。`;
  if (job.mode === 'images') $('result-summary').textContent = `本次缓存 ${job.image_success || 0} 张封面，已缓存图片可直接本地显示。`;
  $('result-note').textContent = job.error_count ? `有 ${job.error_count} 项未完成，已保存数据保留，重新同步可续爬。` : '资料已保存到本地，新作品已标记 NEW。';
  if (!$('result-dialog').open) $('result-dialog').showModal();
}
async function pollJob(id) {
  clearTimeout(state.timer);
  try {const job = await api(`/api/jobs/${id}`); if (state.job && state.job.id !== id) return; renderJob(job); state.batchId = id;
    if (['queued','running','paused'].includes(job.state)) {
      if (Date.now() - state.lastLiveRefresh > 6000) {state.lastLiveRefresh = Date.now(); await summary(); await loadTerms(); await loadWorks();}
      state.timer = setTimeout(() => pollJob(id),1000);
    }
    else {await summary(); await loadTerms(); await loadWorks(); notifyJob(job);}
  } catch(error) {$('job-message').textContent = `${error.message}；正在尝试重连…`; state.timer = setTimeout(() => pollJob(id),3000);}
}
async function saveConnection() {
  if (!state.settings) state.settings = await api('/api/settings');
  const next = {...state.settings, sources:sources($('quick-source').value), proxy:$('quick-proxy').value.trim()};
  if (next.proxy !== state.settings.proxy || next.sources.join(',') !== state.settings.sources.join(',')) state.settings = await api('/api/settings',{method:'PUT',body:JSON.stringify(next)});
  $('quick-proxy').value = state.settings.proxy; $('quick-source').value = mode(state.settings.sources);
}
async function startRefresh(mode, id = state.actorId) {
  if (state.busy) {toast('已有同步任务正在执行'); return;}
  setBusy(true);
  try {await saveConnection(); const job = await api('/api/refresh',{method:'POST',body:JSON.stringify({mode,actor_id:mode === 'all' ? null : id})}); state.batchId = job.id; renderJob(job); await loadWorks(); await pollJob(job.id);}
  catch(error) {setBusy(false); toast(error.message);}
}
function hideSuggestions() {$('actor-suggestions').hidden = true; $('actor-name').setAttribute('aria-expanded','false');}
async function suggestions(online = false) {
  const query = $('actor-name').value.trim(), request = ++state.suggestionRequest;
  if (!query) {hideSuggestions(); return null;}
  $('actor-suggestions').hidden = false; $('actor-name').setAttribute('aria-expanded','true');
  $('suggestion-status').textContent = online ? '正在匹配中文别名与日文姓名…' : '正在搜索候选…';
  const data = await api('/api/actors/suggest?' + new URLSearchParams({q:query,online}));
  if (request !== state.suggestionRequest || query !== $('actor-name').value.trim()) return null;
  state.suggestions = data.items;
  $('suggestion-status').textContent = data.warning || (data.items.length ? '选择中文 / 日文候选，支持部分姓名与近似拼写' : '暂未找到候选，可在线搜索或按原名建立档案');
  $('suggestion-items').innerHTML = data.items.map((item,index) => `<button type="button" role="option" data-candidate="${index}" class="flex w-full items-center justify-between gap-3 rounded-lg px-3 py-3 text-left hover:bg-paper"><span class="min-w-0"><span class="block truncate text-sm font-semibold">${esc(item.display_name || item.name_zh || item.name_ja)}</span>${item.name_ja ? `<span class="mt-1 block text-xs text-muted">${esc(item.name_ja)}</span>` : ''}</span><span class="shrink-0 text-[10px] text-forest">${esc(item.origin)}</span></button>`).join('');
  return data;
}
async function chooseActor(candidate) {
  const name = candidate?.name_zh || candidate?.name_ja || $('actor-name').value.trim(); if (!name) return;
  const existing = candidate?.actor_id || state.actors.find(item => item.name === name)?.id;
  const item = await api('/api/actors',{method:'POST',body:JSON.stringify({name,name_zh:candidate?.name_zh || '',name_ja:candidate?.name_ja || '',aliases:(candidate?.aliases || []).filter(value => value.length <= 100).slice(0,30)})});
  ++state.suggestionRequest; hideSuggestions(); $('actor-name').value = ''; await summary(); await selectActor(item.id);
  if (!existing && !state.busy) await startRefresh('quick',item.id);
}
let suggestionTimer;
$('actor-name').addEventListener('input',() => {clearTimeout(suggestionTimer); ++state.suggestionRequest; suggestionTimer = setTimeout(() => handle(suggestions()),250);});
$('actor-name').addEventListener('keydown',event => {if (event.key === 'ArrowDown') {event.preventDefault(); $('suggestion-items').querySelector('button')?.focus();} if (event.key === 'Escape') hideSuggestions();});
$('suggestion-items').addEventListener('click',event => {const button = event.target.closest('[data-candidate]'); if (button) handle(chooseActor(state.suggestions[Number(button.dataset.candidate)]));});
$('suggestion-items').addEventListener('keydown',event => {if (['ArrowDown','ArrowUp'].includes(event.key)) {event.preventDefault(); const buttons = [...$('suggestion-items').querySelectorAll('button')], index = buttons.indexOf(document.activeElement); buttons[(index + (event.key === 'ArrowDown' ? 1 : -1) + buttons.length)%buttons.length]?.focus();}});
$('suggest-online').addEventListener('click',() => handle(suggestions(true)));
$('suggest-original').addEventListener('click',() => handle(chooseActor(null)));
$('actor-search').addEventListener('submit',event => {event.preventDefault(); handle((async () => {
  clearTimeout(suggestionTimer); const local = await suggestions(false); if (!local) return;
  const exact = local.items.filter(item => item.score >= 0.99);
  if (exact.length === 1) {await chooseActor(exact[0]); return;}
  const remote = await suggestions(true); if (!remote) return;
  const matches = remote.items.filter(item => item.score >= 0.99);
  if (matches.length === 1) await chooseActor(matches[0]);
})());});
document.addEventListener('click',event => {if (!event.target.closest('#actor-search')) hideSuggestions();});
$('connection-form').addEventListener('submit', event => {event.preventDefault(); handle(saveConnection().then(() => toast('资料源与代理设置已保存')));});
$('actor-filter').addEventListener('input',renderActors);
$('actor-list').addEventListener('click', event => {const menu = event.target.closest('[data-actor-menu]'), refresh = event.target.closest('[data-actor-refresh]'), select = event.target.closest('[data-actor]');
  if (menu) {showActorMenu(Number(menu.dataset.actorMenu),menu.getBoundingClientRect().right,menu.getBoundingClientRect().bottom); return;}
  if (refresh) handle((async () => {const id = Number(refresh.dataset.actorRefresh); await selectActor(id); await startRefresh('quick',id);})());
  else if (select) handle(selectActor(select.dataset.actor));
});
for (const id of ['category-filters','series-filters','studio-filters','prefix-filters','works-grid']) $(id).addEventListener('click',event => {
  const retry = event.target.closest('[data-retry-image]'); if (retry) {const item = state.titlesByCode.get(retry.dataset.retryImage), image = retry.closest('.work-card').querySelector('img'); if (item && image) {retry.hidden = true; image.hidden = false; image.src = item.image_url + '&force=true&t=' + Date.now();} return;}
  const edit = event.target.closest('[data-edit-title]'); if (edit) {editTitles(edit.dataset.editTitle); return;}
  const button = event.target.closest('[data-term]'); if (button) toggleTerm(button.dataset.term,button.dataset.kind);
  else if (event.target.closest('[data-clear]')) {clearFilters(); handle(loadWorks());}
});
$('clear-filters').addEventListener('click',() => {clearFilters(); handle(loadWorks());});
$('genre-mode').addEventListener('change',event => {state.genreMode = event.target.value; state.page = 1; handle(loadWorks());});
$('refresh-quick').addEventListener('click',() => handle(startRefresh('quick')));
$('refresh-deep').addEventListener('click',() => handle(startRefresh('deep')));
$('refresh-all').addEventListener('click',() => handle(startRefresh('all')));
$('translate-titles').addEventListener('click',() => handle(startRefresh('translate')));
$('cache-images').addEventListener('click',() => handle(startRefresh('images')));
$('cancel-job').addEventListener('click',() => handle((async () => {$('cancel-job').disabled = true; await api(`/api/jobs/${state.job.id}/cancel`,{method:'POST'}); toast('正在取消，已入库资料会保留');})()));
$('sort').addEventListener('change',event => {state.sort = event.target.value; state.page = 1; handle(loadWorks());});
let queryTimer;
$('work-query').addEventListener('input',event => {clearTimeout(queryTimer); const value = event.target.value.trim(); queryTimer = setTimeout(() => {state.query = value; state.page = 1; handle(loadWorks());},250);});
function movePage(delta) {state.page += delta; handle(loadWorks()); $('collection').scrollIntoView({behavior:'smooth',block:'start'});}
$('prev-page').addEventListener('click',() => movePage(-1)); $('next-page').addEventListener('click',() => movePage(1));
$('sidebar-open').addEventListener('click',() => sidebar(true)); $('sidebar-close').addEventListener('click',() => sidebar(false)); $('sidebar-backdrop').addEventListener('click',() => sidebar(false));
$('result-close').addEventListener('click',() => $('result-dialog').close()); $('settings-close').addEventListener('click',() => $('settings-dialog').close());
$('settings-button').addEventListener('click',() => handle((async () => {
  const [settings,connection] = await Promise.all([api('/api/settings'),api('/api/connection')]); state.settings = settings;
  for (const [key,value] of Object.entries(settings)) {const field = $('settings-form').elements.namedItem(key);if(!field)continue; if (['online_name_lookup','download_images','auto_confirm_rules'].includes(key)) field.checked = value; else field.value = key === 'sources' ? mode(value) : value;}
  $('speed-profile').value = settings.detail_workers >= 8 && settings.delay_max <= 0.22 ? 'fast' : settings.detail_workers === 4 && settings.delay_min >= 0.3 ? 'careful' : 'custom';
  $('libre-settings').hidden = !['libretranslate','ollama'].includes(settings.translation_provider);
  $('proxy-source').textContent = '当前连接：' + connection.label; $('settings-error').hidden = true; $('settings-dialog').showModal();
})()));
$('settings-form').addEventListener('submit',event => {event.preventDefault(); handle((async () => {
  $('settings-save').disabled = true; const data = Object.fromEntries(new FormData(event.target)); data.sources = sources(data.sources);
  data.online_name_lookup = $('setting-name-lookup').checked;
  data.download_images = $('setting-download-images').checked;
  data.auto_confirm_rules=!!state.settings.auto_confirm_rules;
  for (const key of ['request_timeout','request_retries','delay_min','delay_max','detail_workers','max_pages','translation_workers','translation_interval','translation_batch_size','image_workers','translation_timeout']) data[key] = Number(data[key]);
  try {state.settings = await api('/api/settings',{method:'PUT',body:JSON.stringify(data)}); $('quick-source').value = mode(state.settings.sources); $('quick-proxy').value = state.settings.proxy; $('settings-dialog').close(); toast('设置已保存，用于下一次同步');}
  catch(error) {$('settings-error').hidden = false; $('settings-error').textContent = error.message;} finally {$('settings-save').disabled = false;}
})());});
$('setting-translation').addEventListener('change',event => {$('libre-settings').hidden = !['libretranslate','ollama'].includes(event.target.value);});
for (const id of ['setting-delay-min','setting-delay-max']) $(id).step = '0.01';
$('speed-profile').addEventListener('change',event => {
  const profiles = {fast:{detail_workers:8,delay_min:0.08,delay_max:0.22,translation_workers:6,translation_interval:0.12,translation_batch_size:4,image_workers:8},balanced:{detail_workers:6,delay_min:0.15,delay_max:0.4,translation_workers:4,translation_interval:0.3,translation_batch_size:4,image_workers:6},careful:{detail_workers:4,delay_min:0.3,delay_max:0.9,translation_workers:2,translation_interval:0.65,translation_batch_size:2,image_workers:4}};
  for (const [key,value] of Object.entries(profiles[event.target.value] || {})) $('settings-form').elements.namedItem(key).value = value;
});
function editTitles(code) {const item = state.titlesByCode.get(code); if (!item) return; state.editingCode = code; $('titles-code').textContent = code; $('titles-original').value = item.title_original; $('titles-zh').value = item.title_zh || ''; $('titles-ja').value = item.title_ja || (/[\u3040-\u30ff]/.test(item.title_original) ? item.title_original : ''); $('titles-dialog').showModal();}
$('titles-close').addEventListener('click',() => $('titles-dialog').close());
$('titles-form').addEventListener('submit',event => {event.preventDefault(); handle((async () => {await api(`/api/works/${encodeURIComponent(state.editingCode)}/titles`,{method:'PUT',body:JSON.stringify({title_zh:$('titles-zh').value.trim(),title_ja:$('titles-ja').value.trim()})}); $('titles-dialog').close(); await loadWorks(); toast('双语标题已保存');})());});
async function loadProfiles() {const profiles = await api(`/api/actors/${state.actorId}/profiles`); $('profile-list').innerHTML = profiles.map(item => `<li>${names[item.source]} · <a href="${esc(safeURL(item.profile_url))}" target="_blank" rel="noopener noreferrer">${esc(item.profile_url)}</a></li>`).join('') || '<li>尚未绑定，首次同步将自动搜索演员主页。</li>';}
$('profile-button').addEventListener('click',() => handle(loadProfiles().then(() => $('profile-dialog').showModal())));
$('profile-close').addEventListener('click',() => $('profile-dialog').close());
$('profile-form').addEventListener('submit',event => {event.preventDefault(); handle((async () => {await api(`/api/actors/${state.actorId}/profiles`,{method:'PUT',body:JSON.stringify({source:$('profile-source').value,url:$('profile-url').value.trim()})}); $('profile-url').value = ''; await loadProfiles(); toast('演员主页已绑定');})());});

$('actor-group-filter').addEventListener('change',event => {state.activeGroup = event.target.value; renderActors();});
function groupOptions(selected) {
  $('actor-group-options').innerHTML = state.groups.map(group => `<label class="flex items-center gap-2 text-xs"><input type="checkbox" value="${group.id}" ${selected.includes(group.id) ? 'checked' : ''}>${esc(group.name)}</label>`).join('') || '<span class="text-xs text-muted">尚无分组，可在下方新建。</span>';
}
function manageActor(id) {const item = state.actors.find(item => item.id === Number(id)); if (!item) return; state.managingActorId = item.id; $('actor-custom-name').value = item.custom_name || ''; $('actor-source-name').textContent = `原姓名：${item.name} · 日文名：${item.name_ja || '待匹配'}`; groupOptions(item.groups.map(group => group.id)); $('delete-actor').disabled = state.busy && (state.job?.actor_ids || [state.job?.actor_id]).includes(item.id); $('actor-manage-dialog').showModal();}
$('manage-actor').addEventListener('click',() => manageActor(state.actorId));
$('actor-manage-close').addEventListener('click',() => $('actor-manage-dialog').close());
$('actor-manage-form').addEventListener('submit',event => {event.preventDefault(); handle((async () => {
  const ids = [...$('actor-group-options').querySelectorAll('input:checked')].map(input => Number(input.value));
  await api(`/api/actors/${state.managingActorId}`,{method:'PATCH',body:JSON.stringify({custom_name:$('actor-custom-name').value.trim(),group_ids:ids})});
  $('actor-manage-dialog').close(); await summary(); toast('名字与分组已保存，抓取仍使用原站姓名');
})());});
$('actor-create-group').addEventListener('click',() => handle((async () => {
  const name = $('actor-new-group').value.trim(); if (!name) return;
  const selected = [...$('actor-group-options').querySelectorAll('input:checked')].map(input => Number(input.value));
  const group = await api('/api/groups',{method:'POST',body:JSON.stringify({name})}); await summary(); groupOptions([...selected,group.id]); $('actor-new-group').value = '';
})()));
$('delete-actor').addEventListener('click',() => handle((async () => {
  await api(`/api/actors/${state.managingActorId}`,{method:'DELETE'}); $('actor-manage-dialog').close(); await summary(); clearFilters(); await loadTerms(); await loadWorks(); toast('已移至回收站，可在分组管理中恢复');
})()));
async function renderGroupManager() {
  const trash = await api('/api/actors/trash');
  $('group-manage-list').innerHTML = state.groups.map(group => `<div class="flex items-center gap-2 rounded-xl border border-line p-3"><input class="field min-w-0 flex-1 !py-2" maxlength="100" data-group-name="${group.id}" value="${esc(group.name)}" aria-label="分组名称"><span class="shrink-0 text-[10px] text-muted">${group.actor_count} 位</span><button data-rename-group="${group.id}" class="shrink-0 text-xs text-forest">改名</button><button data-delete-group="${group.id}" class="shrink-0 text-xs text-red-700">删除</button></div>`).join('') || '<p class="py-3 text-xs text-muted">尚未建立分组。</p>';
  $('actor-trash-list').innerHTML = trash.map(item => `<div class="flex items-center justify-between gap-3 rounded-xl border border-line p-3"><span>${esc(item.display_name)}<span class="ml-2 text-[10px]">${item.work_count} 部</span></span><button data-restore-actor="${item.id}" class="text-xs text-forest">恢复</button></div>`).join('') || '<p>回收站为空。</p>';
  setGroupBusy(state.groupBusy);
}
function setGroupBusy(busy) {state.groupBusy = busy; $('groups-dialog').querySelectorAll('input,button').forEach(element => {element.disabled = busy;});}
async function groupMutation(action) {if (state.groupBusy) return; setGroupBusy(true); try {await action();} finally {setGroupBusy(false);}}
$('groups-button').addEventListener('click',() => handle((async () => {await summary(); await renderGroupManager(); $('groups-dialog').showModal();})()));
$('groups-close').addEventListener('click',() => $('groups-dialog').close());
$('group-create-form').addEventListener('submit',event => {event.preventDefault(); handle(groupMutation(async () => {await api('/api/groups',{method:'POST',body:JSON.stringify({name:$('group-create-name').value.trim()})}); $('group-create-name').value = ''; await summary(); await renderGroupManager();}));});
$('group-manage-list').addEventListener('click',event => {
  const rename = event.target.closest('[data-rename-group]'), remove = event.target.closest('[data-delete-group]');
  if (rename) handle(groupMutation(async () => {const id = rename.dataset.renameGroup, name = $('group-manage-list').querySelector(`[data-group-name="${id}"]`).value.trim(); await api(`/api/groups/${id}`,{method:'PUT',body:JSON.stringify({name})}); await summary(); await renderGroupManager();}));
  if (remove) handle(groupMutation(async () => {await api(`/api/groups/${remove.dataset.deleteGroup}`,{method:'DELETE'}); await summary(); await renderGroupManager(); toast('分组已删除，女优保留');}));
});
$('actor-trash-list').addEventListener('click',event => {const button = event.target.closest('[data-restore-actor]'); if (button) handle(groupMutation(async () => {await api(`/api/actors/${button.dataset.restoreActor}/restore`,{method:'POST'}); await summary(); await renderGroupManager(); await loadTerms(); await loadWorks(); toast('女优已恢复');}));});

document.addEventListener('click',e=>{if(!e.target.closest('#lookup-button'))return;e.preventDefault();e.stopImmediatePropagation();if(window.parent!==window&&window.parent.ActorAdd)window.parent.ActorAdd.open('','work');else location.assign('/center/actors?online=work');},true);
$('lookup-button').addEventListener('click',() => {$('code-sync').checked = !state.busy; $('code-dialog').showModal();});
$('code-close').addEventListener('click',() => $('code-dialog').close());
$('code-form').addEventListener('submit',event => {event.preventDefault(); handle((async () => {
  $('code-search').disabled = true; $('code-result').hidden = true; $('code-status').textContent = '正在对照原站作品编号，读取详情页中的女优主页…';
  try {
    await saveConnection();
    const permission = await confirmSourceSites($('code-source').value); if (!permission) {$('code-status').textContent='已取消网站确认，未访问资料源'; return;}
    const result = await api('/api/lookup/code',{method:'POST',timeoutMs:60000,body:JSON.stringify({code:$('code-input').value.trim(),source:$('code-source').value,force:$('code-force').checked,site_token:permission})});
    state.lookupResult = result; const primary = result.works[0];
    $('code-status').textContent = `已按编号 ${result.code} 精确匹配到 ${result.actors.length} 位女优${result.cached ? ' · 使用已验证缓存' : ''}`;
    $('code-movie').innerHTML = `<p class="font-mono text-sm font-semibold text-forest">${esc(result.code)}</p><p class="mt-2 text-sm leading-6">${esc(result.title_zh || primary.title)}</p>${result.title_ja ? `<p class="mt-1 text-xs text-muted">${esc(result.title_ja)}</p>` : ''}<p class="mt-2 text-[11px] text-muted">${esc(primary.release_date || '日期待补')} · ${result.works.map(item => names[item.source]).join(' / ')}</p>`;
    $('code-actors').innerHTML = result.actors.map(item => `<label class="flex cursor-pointer items-start gap-3 rounded-xl border border-line p-3 hover:border-forest/40"><input type="checkbox" class="mt-1" value="${item.key}" ${result.actors.length === 1 ? 'checked' : ''}><span class="min-w-0"><span class="block text-sm font-semibold">${esc(item.display_name || item.name_zh || item.name_ja)}</span><span class="mt-1 block text-xs text-muted">${esc(item.name_ja)}</span><span class="mt-1 block text-[10px] text-forest">${item.actor_id ? '已收录 · ' : ''}${esc(item.profiles.map(profile => names[profile.source]).join(' / '))}</span></span></label>`).join('');
    $('code-warnings').textContent = result.errors.join('；'); $('code-result').hidden = false;
  } catch(error) {$('code-status').textContent = error.message;}
  finally {$('code-search').disabled = false;}
})());});
$('code-select-all').addEventListener('click',() => $('code-actors').querySelectorAll('input').forEach(input => {input.checked = true;}));
$('code-select-none').addEventListener('click',() => $('code-actors').querySelectorAll('input').forEach(input => {input.checked = false;}));
$('code-import').addEventListener('click',() => handle((async () => {
  const keys = [...$('code-actors').querySelectorAll('input:checked')].map(input => input.value); if (!keys.length) {toast('请选择至少一位女优'); return;}
  $('code-import').disabled = true;
  try {
    const result = state.lookupResult, sync = $('code-sync').checked; $('code-dialog').close();
    await workflowCollectLookup(result,keys,sync);
  } finally {$('code-import').disabled = false;}
})()));
document.addEventListener('keydown',event => {if (event.key === 'Escape') {sidebar(false); hideSuggestions();}});

function applyImageMode() {
  LibraryView.syncCovers($('works-grid'),'text-list',state.imagesHidden);
  $('toggle-images').setAttribute('aria-pressed',String(state.imagesHidden)); $('toggle-images').title = state.imagesHidden ? '点击显示封面图片' : '点击隐藏封面，改为列表';
  $('toggle-images').innerHTML = icon(state.imagesHidden ? 'menu' : 'grid') + `<span>${state.imagesHidden ? '列表模式' : '封面模式'}</span>`;
}
$('works-grid').addEventListener('error',event=>{
  const image=event.target;
  const cover=image.closest?.('[data-library-art]');
  if(image.tagName!=='IMG'||!cover)return;
  image.hidden=true;
  cover.querySelector('.image-retry').hidden=false;
},true);
$('toggle-images').addEventListener('click',()=>LibraryView.set(!state.imagesHidden));
function closeActorMenu() {$('actor-context-menu').hidden = true;}
function showActorMenu(id,x,y) {
  state.contextActorId = id;
  const menu = $('actor-context-menu');
  menu.innerHTML = [['view','查看作品'],['rename','自定义名字'],['groups','设置分组'],['profile','绑定主页'],['quick','刷新最新作品'],['deep','全量深度同步'],['translate','补全中日文'],['images','缓存封面'],['delete','删除女优']].map(([action,label]) => `<button role="menuitem" data-actor-action="${action}">${label}</button>`).join('');
  menu.hidden = false;
  menu.style.left = Math.max(8,Math.min(x,innerWidth-menu.offsetWidth-8))+'px';
  menu.style.top = Math.max(8,Math.min(y,innerHeight-menu.offsetHeight-8))+'px';
  menu.querySelector('button').focus({preventScroll:true});
}
$('actor-list').addEventListener('contextmenu',event => {const row = event.target.closest('[data-actor-row]'); if (!row) return; event.preventDefault(); showActorMenu(Number(row.dataset.actorRow),event.clientX,event.clientY);});
$('actor-context-menu').addEventListener('click',event => {
  const action = event.target.closest('[data-actor-action]')?.dataset.actorAction, id = state.contextActorId; if (!action) return; closeActorMenu();
  if (['rename','groups','delete'].includes(action)) {manageActor(id); if (action === 'rename') $('actor-custom-name').focus(); if (action === 'groups') $('actor-group-options').scrollIntoView({block:'nearest'}); if (action === 'delete') $('delete-actor').focus(); return;}
  handle((async () => {await selectActor(id); if (action === 'profile') $('profile-button').click(); else if (action !== 'view') await startRefresh(action,id);})());
});
document.addEventListener('pointerdown',event => {if (!event.target.closest('#actor-context-menu')) closeActorMenu();});
window.addEventListener('resize',closeActorMenu);
document.addEventListener('scroll',closeActorMenu,true);
document.addEventListener('keydown',event => {
  if (event.key === 'Escape') closeActorMenu();
  if (event.key === 'F10' && event.shiftKey) {const row = event.target.closest('[data-actor-row]'); if (row) {event.preventDefault(); const box=row.getBoundingClientRect(); showActorMenu(Number(row.dataset.actorRow),box.right,box.top);}}
  if (!$('actor-context-menu').hidden && ['ArrowDown','ArrowUp','Home','End'].includes(event.key)) {event.preventDefault(); const buttons=[...$('actor-context-menu').querySelectorAll('button')], i=buttons.indexOf(document.activeElement); buttons[event.key==='Home'?0:event.key==='End'?buttons.length-1:(i+(event.key==='ArrowDown'?1:-1)+buttons.length)%buttons.length].focus();}
});
applyImageMode();

async function initializeApp() {
  $('app-status').hidden=false;
  $('app-status-message').textContent='正在连接本地资料库…';
  $('app-retry').hidden=true;
  try {
  const healthRequest=api('/api/health').catch(()=>null);
  handle(api('/api/settings').then(settings=>{
    if(state.settings)return;
    state.settings=settings;
    $('quick-source').value=mode(settings.sources);
    $('quick-proxy').value=settings.proxy;
  }));
  const [,latest]=await Promise.all([summary(),api('/api/jobs/latest').catch(()=>null)]);
  if (latest) {state.batchId = latest.id; renderJob(latest);}
  if ([...Object.values(state.selected),...Object.values(state.excluded)].some(set=>set.size)) await loadTerms();
  else handle(loadTerms());
  await loadWorks();
  if (latest && ['queued','running','paused'].includes(latest.state)) pollJob(latest.id);
  const health=await healthRequest;
  if (health && !/^8\./.test(health.version || '')) {
    $('app-status-message').textContent='已读取本地资料。旧版服务仍在运行。资料已保留，请关闭旧窗口后启动新版 AV.exe，或重新运行 start.bat。';
    $('app-retry').hidden=false;
  } else $('app-status').hidden=true;
  } catch(error) {
    $('app-status-message').textContent='本地资料加载失败：'+error.message+'。请保持 start.bat 的服务窗口打开，然后点击重新加载。已有数据库不会因此清空。';
    $('app-retry').hidden=false;
    $('connection-label').textContent='资料加载失败 · 请重试';
    throw error;
  } finally {
    window.PageMotion?.ready();
  }
}
$('app-retry').addEventListener('click',()=>handle(initializeApp()));


// 常用浏览优先，精细筛选与批量操作按需展开。
function updateLibraryFilters() {
  const entries=[];
  for (const [kind,set] of Object.entries(state.selected)) for (const value of set) entries.push({kind,value,excluded:false});
  for (const [kind,set] of Object.entries(state.excluded)) for (const value of set) entries.push({kind,value,excluded:true});
  if (state.exactCode) entries.push({kind:'exact',value:state.exactCode});
  if ($('video-status-filter').value!=='all') entries.push({kind:'video',value:$('video-status-filter').value});
  if(state.yearMin||state.yearMax)entries.push({kind:'year',value:state.yearMin===state.yearMax?state.yearMin+' 年':state.yearMin&&state.yearMax?state.yearMin+'–'+state.yearMax+' 年':(state.yearMin?state.yearMin+' 年起':state.yearMax+' 年及以前')});
  $('selected-count').textContent=entries.length?'已应用 '+entries.length+' 项':'尚未选择';
  $('filter-toggle-count').hidden=!entries.length; $('filter-toggle-count').textContent=entries.length;
  $('filter-toggle').disabled=!state.actorId;
  $('active-filter-list').innerHTML=entries.map(item=>`<button class="active-filter-chip ${item.excluded?'is-exclude':''}" data-active-kind="${esc(item.kind)}" data-active-value="${esc(item.value)}" aria-label="移除${item.excluded?'排除':'包含'}筛选：${esc(item.value)}">${item.excluded?'排除 · ':''}${esc(item.kind==='video'?(item.value==='linked'?'已关联视频':'未关联视频'):item.value)}<span aria-hidden="true">×</span></button>`).join('')+(entries.length?'<button class="ui-quiet" data-filter-reset style="font-size:11px;min-height:26px;padding:3px 6px">清空</button>':'');
}
function setFilterDrawer(open) {$('advanced-filters').hidden=!open; $('filter-toggle').setAttribute('aria-expanded',String(open));}
if(browsing?.filterOpen)setFilterDrawer(true);
if(browsing?.filterGroups)document.querySelectorAll('.library-filter-group').forEach((group,index)=>{group.open=!!browsing.filterGroups[index];});
workYears.addEventListener('submit',event=>{
  event.preventDefault();const [min,max]=readYears();
  if(min&&max&&Number(min)>Number(max)){toast('起始年份不能晚于结束年份');return;}
  setYears(min,max);state.page=1;handle(loadWorks());
});
$('filter-toggle').addEventListener('click',()=>setFilterDrawer($('advanced-filters').hidden));
$('filter-close').addEventListener('click',()=>{setFilterDrawer(false);$('filter-toggle').focus({preventScroll:true});});
$('active-filter-list').addEventListener('click',event=>{
  if(event.target.closest('[data-filter-reset]')) {$('clear-filters').click();return;}
  const button=event.target.closest('[data-active-kind]');if(!button)return;
  const {activeKind:kind,activeValue:value}=button.dataset;
  if(kind==='exact'){state.exactCode='';$('exact-code').value='';}
  else if(kind==='video')$('video-status-filter').value='all';
  else if(kind==='year')setYears();
  else{state.selected[kind]?.delete(value);state.excluded[kind]?.delete(value);}
  state.page=1;renderTerms();handle(loadWorks());
});
function setBatchMode(open){$('catalog-view').classList.toggle('is-selecting',open);$('batch-toolbar').hidden=!open;$('batch-toggle').textContent=open?'退出批量管理':'批量管理作品';if(!open)$('clear-work-selection').click();}
$('batch-toggle').addEventListener('click',()=>setBatchMode(!$('catalog-view').classList.contains('is-selecting')));
$('batch-exit').addEventListener('click',()=>setBatchMode(false));
document.addEventListener('click',event=>{document.querySelectorAll('details[data-ui-popover][open]').forEach(menu=>{if(!menu.contains(event.target)||event.target.closest('.popover-item,.card-extra-tags button'))menu.open=false;});},true);
document.addEventListener('keydown',event=>{if(event.key==='Escape'){const open=[...document.querySelectorAll('details[data-ui-popover][open]')];for(const menu of open)menu.open=false;if(open.length)open[open.length-1].querySelector('summary').focus({preventScroll:true});}});

document.addEventListener('click',event=>{if(event.target.closest('[data-open-settings]'))$('settings-button').click();});
