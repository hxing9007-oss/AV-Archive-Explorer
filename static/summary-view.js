(() => {
 'use strict';const $=id=>document.getElementById(id);if(!$('summary-state'))return;
 const endpoint='/api/studio/works/'+encodeURIComponent(decodeURIComponent(location.pathname.split('/').pop()))+'/summary';
 let value={},mode='both',expanded=true,timer=null,stopped=false,request=null,revision=0,measureFrame=0;
 const summary=$('summary-text'),toggle=$('summary-toggle');
 const paragraphs=['detail-description-original','detail-description'].map($);
 function measure(){
  cancelAnimationFrame(measureFrame);
  measureFrame=requestAnimationFrame(()=>{
   toggle.hidden=!paragraphs.some(node=>{
    if(!node.getClientRects().length)return false;
    const line=parseFloat(getComputedStyle(node).lineHeight);
    return node.scrollHeight>line*7+2;
   });
  });
 }
 new ResizeObserver(measure).observe(summary);
 try{mode=localStorage.getItem('summary-display-mode')||'both';}catch{}if(!['zh','ja','both'].includes(mode))mode='both';
 function render(){
  const raw=value.summary_original||'',ja=value.summary_ja||(value.summary_language==='ja'?raw:''),zh=value.summary_zh||(value.summary_language==='zh'?raw:'');
  $('summary-ja-block').hidden=mode==='zh'&&(!!zh||!ja);$('summary-zh-block').hidden=mode==='ja'&&(!!ja||!zh);
  $('detail-description-original').textContent=ja||(value.running?'正在补齐日文简介':'暂无日文简介');$('detail-description').textContent=zh||(value.running?'正在补齐中文简介':'暂无中文简介');
  $('summary-ja-label').textContent=value.summary_ja_machine?'日文 · 机器翻译':'日文 · 来源原文';
  $('summary-zh-label').textContent=value.summary_language==='zh'?'中文 · 来源原文':'中文 · 机器翻译';
  $('summary-copy-ja').disabled=!ja;$('summary-copy-zh').disabled=!zh;
  document.querySelectorAll('[data-summary-mode]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.summaryMode===mode)));
  summary.classList.toggle('summary-collapsed',!expanded);
  toggle.textContent=expanded?'收起全文':'展开全文';
  toggle.setAttribute('aria-expanded',String(expanded));
  measure();
  $('summary-translate').disabled=!!value.running||!raw;$('summary-fetch').disabled=!!value.running;
  $('summary-cancel').hidden=!value.running;
  $('summary-translate').textContent=mode==='ja'&&!ja&&zh?'生成日文译文':'重新翻译';
  const statuses={translated:'双语内容已保存',partial_translation:'部分译文已保存，其余翻译暂不可用',cancelled:'简介任务已停止，已有内容保留',incomplete:'已达到查询时间或数量上限，尚未查完所有来源，可重新获取',failed:'翻译暂不可用，原文已保留',source_failed:'来源查询失败，尚不能确定是否存在简介；可重新获取',no_summary:'已检查启用的来源，暂无可用简介',pending:'中文翻译等待后台处理',original:'来源原文已保存',empty:'暂无简介'};
  $('summary-state').textContent=(value.running?'后台正在获取 / 翻译简介，可正常浏览或返回':statuses[value.summary_status]||'正在读取简介')+(value.summary_model?' · '+value.summary_model:'')+(value.summary_error?' · '+value.summary_error:'');
  const link=$('summary-source');link.hidden=!/^https?:\/\//.test(value.summary_source_url||'');if(!link.hidden){link.href=value.summary_source_url;link.textContent=(value.summary_source||'简介来源')+' ↗';}
  const checks=value.source_checks||[];const diagnostics=$('summary-diagnostics');diagnostics.hidden=!checks.length;const list=diagnostics.querySelector('ul');list.replaceChildren();
  const states={success:'已取得独立简介',no_summary:'作品存在，但无简介',invalid_summary:'内容无效',not_found:'未收录此作品',restricted:'访问受限 / robots',rate_limited:'请求受限（429）',timeout:'查询超时',server_error:'网站数据库或服务故障',network_error:'网络或 robots 查询失败',parse_error:'页面解析失败',mismatch:'作品身份不匹配',not_applicable:'不适用此番号'};
  for(const item of checks){const li=document.createElement('li');li.textContent=item.source+' · '+(states[item.state]||item.state||'已检查')+(item.http_status?' · HTTP '+item.http_status:'')+(item.reason||item.error?' · '+(item.reason||item.error):'')+(item.cached?' · 已缓存':'');list.append(li);}
 }
 async function sync(start=false,force=false,generateJa=false,refetch=false){
  if(stopped)return;const current=++revision;clearTimeout(timer);request?.abort();request=new AbortController();
  try{const response=await fetch(endpoint+(start?'?force='+force+'&generate_ja='+generateJa+'&refetch='+refetch:''),{method:start?'POST':'GET',signal:request.signal,cache:'no-store'});const data=await response.json();if(!response.ok)throw Error(data.detail||'简介请求失败');if(stopped||current!==revision)return;value=data;render();if(value.running)timer=setTimeout(()=>sync(),1300);}
  catch(error){if(error.name!=='AbortError')$('summary-state').textContent=error.message;}
 }
 document.querySelectorAll('[data-summary-mode]').forEach(b=>b.onclick=()=>{mode=b.dataset.summaryMode;expanded=true;try{localStorage.setItem('summary-display-mode',mode);}catch{}render();});
 toggle.onclick=()=>{expanded=!expanded;render();};
 $('summary-translate').onclick=()=>sync(true,true,mode==='ja'&&!value.summary_ja&&!!value.summary_zh);
 $('summary-fetch').onclick=()=>sync(true,true,false,true);
 $('summary-cancel').onclick=async()=>{try{await fetch(endpoint+'/cancel',{method:'POST'});$('summary-state').textContent='正在停止；当前模型调用结束后停止后续处理。';timer=setTimeout(()=>sync(),1000);}catch(error){$('summary-state').textContent=error.message;}};
 for(const lang of ['ja','zh'])$('summary-copy-'+lang).onclick=async()=>{const text=value['summary_'+lang]||(value.summary_language===lang?value.summary_original:'');try{await navigator.clipboard.writeText(text||'');$('summary-state').textContent='已复制'+(lang==='ja'?'日文':'中文')+'简介';}catch{$('summary-state').textContent='复制失败，请选中文本复制';}};
 window.addEventListener('detail-work-loaded',()=>sync());
 window.addEventListener('detail-cache-update',()=>{if(!value.running)sync();});
 window.addEventListener('library:before-navigate',()=>{stopped=true;clearTimeout(timer);request?.abort();});
 window.addEventListener('pagehide',()=>{stopped=true;clearTimeout(timer);request?.abort();});window.addEventListener('pageshow',()=>{if(stopped){stopped=false;sync();}});
 if(window.DetailWork)sync();
})();
