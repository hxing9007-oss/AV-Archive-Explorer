(() => {
  'use strict';
  const groups={
    cover:['封面',['cover']],samples:['剧照',['samples']],
    summary:['简介',['summary_original','summary_ja','summary_zh']],
    title:['作品名称',['title_ja','title_zh']],actors:['演员',['actors']],genres:['标签',['genres']],
    release_date:['发行日期',['release_date']],studio:['厂商',['studio']],publisher:['发行商',['publisher']],
    series:['系列',['series']],duration:['时长',['duration']],director:['导演',['director']]
  };
  const labels={...Object.fromEntries(Object.values(groups).flatMap(([label,fields])=>fields.map(field=>[field,label]))),
    summary_original:'简介原文',summary_ja:'日文简介',summary_zh:'中文简介',title_ja:'日文标题',title_zh:'中文标题'};
  const states={complete:'完整',missing:'缺失',invalid:'失效',pending:'待验证',failed:'失败',not_provided:'未提供',
    searching:'正在检索',found:'找到对应作品',comparing:'正在比较资料',completed:'已完成',skipped:'已跳过',
    mismatch:'番号匹配不一致',ambiguous:'存在多条候选',uncertain_mapping:'作品归属待确认',timeout:'请求超时',
    restricted:'访问受限',robots_forbidden:'网站访问规则禁止',robots_unknown:'访问规则待核实',rate_limited:'限流',cooldown:'冷却中',
    network_error:'网站暂时不可用',source_unavailable:'网站暂时不可用',tls_error:'TLS 验证失败',
    server_error:'网站暂时不可用',parse_error:'资料解析失败',not_found:'未找到对应作品',image_failed:'图片下载或验证失败'};
  const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const fieldText=fields=>(fields||[]).map(field=>esc(labels[field]||field)).join('、');
  function activity(task){
    const live=task.source_activity;
    function rows(sources){
      return sources.map(row=>`<article class="quality-source-entry"><strong>${row.stage?'阶段 '+esc(row.stage)+' · ':''}${esc(row.name||row.source)}</strong>
        <small>${row.state==='not_provided'&&row.code?'找到作品，但没有目标字段':esc(states[row.state]||row.state)}${row.http_status?' · HTTP '+esc(row.http_status):''}${row.cached?' · 本地缓存':''}${row.code?' · 匹配 '+esc(row.code):''}</small>
        ${row.fields?.length?`<small>${row.state==='searching'?'查询':'字段'}　${fieldText(row.fields)}</small>`:''}
        ${row.missing?.length?`<small>仍缺　${fieldText(row.missing)}</small>`:''}
        ${row.conflicts?.length?`<small>有冲突，保留原值　${fieldText(row.conflicts)}</small>`:''}
        ${row.verified_at?`<small>适配器验证　${esc(row.verified_at)}</small>`:''}
        ${row.error?`<small>${esc(row.error)}</small>`:''}</article>`).join('');
    }
    if(live?.sources?.length && ['queued','running','paused','cancelling'].includes(task.state))
      return `<section class="quality-source-list"><h3>${esc(live.code)} · 来源进度</h3>${rows(live.sources)}</section>`;
    if(task.result?.source_activity?.length)return `<details class="quality-source-list"><summary>三级资料来源</summary>${rows(task.result.source_activity)}</details>`;
    if(task.kind!=='quality_enrich')return live?.sources?.length?`<details class="quality-source-list"><summary>三级资料来源</summary>${rows(live.sources)}</details>`:'';
    const results=(task.result?.items||[]).filter(row=>row.sources?.length);
    return results.length?`<details class="quality-source-list"><summary>逐作品来源记录 · ${results.length} 部</summary>
      ${results.map(row=>`<details><summary>${esc(row.code)} · 补齐 ${row.changed?.length||0} 项</summary><div class="quality-source-record">${rows(row.sources)}</div></details>`).join('')}</details>`:'';
  }
  function open(codes,{dialog,close,send,run,watchTask}){
    const $=id=>document.getElementById(id);
    const toggle=()=>`<button type="button" class="btn-secondary" data-quality-select>取消全选</button>`;
    const grid=(entries)=>`<div class="quality-check-grid">${entries.map(([key,label])=>`<label><input type="checkbox" name="fields" value="${esc(key)}" checked><span>${esc(label)}</span></label>`).join('')}</div>`;
    const wire=form=>{
      const boxes=[...form.querySelectorAll('input')],button=form.querySelector('[data-quality-select]');
      const sync=()=>{button.textContent=boxes.every(box=>box.checked)?'取消全选':'全选';form.querySelector('[type=submit]').disabled=!boxes.some(box=>box.checked);};
      button.onclick=()=>{const value=!boxes.every(box=>box.checked);boxes.forEach(box=>{box.checked=value;});sync();};
      form.onchange=sync;
    };
    const controls=(label,extra='')=>`<div class="studio-modal-actions">${toggle()}${extra}<button type="submit" class="btn-primary">${label}</button></div>`;
    const scan=(fields,finished)=>send('/api/studio/quality/scan',{codes,fields}).then(task=>watchTask(task,'managed',finished));
    function results(result,fields,repair=null,original=null){
      const editable=new Map();
      for(const item of result.items)for(const field of item.fillable)editable.set(field,(editable.get(field)||0)+1);
      const failures=(repair?.result?.items||[]).filter(row=>row.state==='failed');
      const repaired=(repair?.result?.items||[]).reduce((count,row)=>count+(row.changed?.length||0),0);
      dialog(repair?'补全后复检':'资料体检结果',
        `<div class="studio-metrics">${[['已检查',result.count],['完整',result.complete],['有异常',result.abnormal]].map(([label,count])=>`<div class="studio-metric"><span>${label}</span><strong>${count}</strong></div>`).join('')}</div>
        ${repair?`<p class="studio-note">补齐 ${repaired} 项 · 失败 ${failures.length} 部 · 有异常作品 ${original.abnormal} → ${result.abnormal} 部</p>`:''}
        <details open><summary>检查明细</summary><div class="quality-source-list" id="quality-issues"></div><div class="studio-modal-actions" id="quality-pages"></div></details>
        ${repair?activity(repair):''}
        ${!repair&&editable.size?`<form id="quality-repair-form"><h3>是否尝试补全缺项？</h3><p class="studio-note">只处理缺失或失效资料。使用已有本地记录、已验证来源或本地翻译，实际可取得的字段以来源结果为准。</p>
          ${grid([...editable].map(([key,n])=>[key,(labels[key]||key)+' · '+n+' 部']))}
          ${controls('开始智能补全','<button type="button" class="btn-secondary" id="quality-view-only">仅查看结果</button>')}</form>`:
          `<div class="studio-modal-actions"><button type="button" class="btn-secondary" id="quality-close">完成</button></div>`}`);
      let page=0;
      function show(){
        const pageSize=16,start=page*pageSize,end=Math.min(start+pageSize,result.items.length);
        $('quality-issues').innerHTML=result.items.slice(start,end).map(item=>`<article class="quality-source-entry"><strong>${esc(item.code)}</strong>
          <small>${item.issues.map(issue=>esc(labels[issue.field]||issue.field)+' · '+esc(states[issue.state]||issue.state)+(issue.locked?'（受保护）':'')).join('、')}</small>
          <small>${item.fillable.length?'可尝试补全　'+fieldText(item.fillable):'没有可自动处理的项目'}</small></article>`).join('')||'<p class="studio-note">所选项目均通过检查。</p>';
        const nav=$('quality-pages');
        nav.innerHTML=result.items.length>pageSize?`<button type="button" class="btn-secondary" ${page===0?'disabled':''}>上一页</button><span class="studio-note">${start+1}–${end} / ${result.items.length}</span><button type="button" class="btn-secondary" ${end===result.items.length?'disabled':''}>下一页</button>`:'';
        nav.querySelectorAll('button').forEach((button,i)=>button.onclick=()=>{page+=i?1:-1;show();});
      }
      show();
      if($('quality-close'))$('quality-close').onclick=close;
      const form=$('quality-repair-form');
      if(!form)return;
      wire(form);
      $('quality-view-only').onclick=()=>form.remove();
      form.onsubmit=event=>{
        event.preventDefault();const wanted=new FormData(form).getAll('fields');
        const targets=result.items.filter(row=>row.fillable.some(field=>wanted.includes(field))).map(row=>row.code);
        run(async()=>{
          const task=await send('/api/studio/quality/enrich',{codes:targets,fields:wanted,confirmed:true});
          await watchTask(task,'managed',async repairTask=>{
            if(repairTask.state!=='failed')await scan(fields,recheck=>{
              if(recheck.result)results(recheck.result,fields,repairTask,result);
            });
          });
        },'studio-dialog-status',event.submitter);
      };
    }
    dialog('体检所选',`<p class="studio-note">已选 <strong>${codes.length}</strong> 部作品。本地体检完成后，可选择要补全的项目。</p>
      <form id="selected-quality-form">${grid(Object.entries(groups).map(([key,[label]])=>[key,label]))}${controls('开始体检')}</form>`);
    const form=$('selected-quality-form');wire(form);
    form.onsubmit=event=>{
      event.preventDefault();
      const fields=new FormData(form).getAll('fields').flatMap(key=>groups[key][1]);
      if(fields.length)run(()=>scan(fields,task=>{if(task.result)results(task.result,fields);}), 'studio-dialog-status',event.submitter);
    };
  }
  window.QualityWorkflow={open,activity};
})();
