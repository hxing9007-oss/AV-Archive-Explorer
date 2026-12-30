(() => {
 'use strict';
 const base='/api/studio/openlist-scan';
 const states={running:'正在扫描同步',paused:'已暂停',completed:'同步完成',partial:'部分同步完成',cancelled:'已取消'};
 const activeStates=['running','paused'];
 const reviewedKey='openlist-unbound-directory';

 async function api(path,data){
  const response=await fetch(base+path,{cache:'no-store',...(data===undefined?{}:{
   method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)
  })});
  const result=await response.json();
  if(!response.ok)throw Error(typeof result.detail==='string'?result.detail:'云盘操作未完成');
  return result;
 }

 function mount(container){
  const panel=document.createElement('section');
  panel.className='studio-panel openlist-scan-panel';
  panel.innerHTML=`<header><h2>扫描迅雷云盘</h2></header>
   <div class="studio-form-grid">
    <label class="wide">扫描目录 <input class="field" id="scan-folder" maxlength="4096" value="/"></label>
   </div>
   <div class="studio-toolbar">
    <button class="btn-secondary" id="scan-browse" type="button" aria-expanded="false">浏览目录</button>
    <button class="btn-secondary" id="scan-save-dir" type="button">设为默认目录</button>
    <button class="btn-secondary" id="scan-use-dir" type="button" hidden>使用默认目录</button>
   </div>
   <p class="studio-note" id="scan-default" role="status"></p>
   <div id="scan-folders" hidden>
    <div class="studio-toolbar">
     <button class="btn-secondary" id="scan-up" type="button">上一级</button>
     <button class="btn-secondary" id="scan-folder-prev" type="button">上一页</button>
     <button class="btn-secondary" id="scan-folder-next" type="button">下一页</button>
    </div>
    <div class="studio-toolbar" id="scan-folder-items"></div>
   </div>
   <div class="studio-toolbar">
    <button class="btn-primary" id="scan-sync" type="button">扫描同步</button>
   </div>
   <p class="studio-note" id="scan-status" role="status"></p>
   <div class="studio-toolbar" id="scan-controls" hidden>
    <button class="btn-secondary" data-scan-action="pause" type="button">暂停</button>
    <button class="btn-secondary" data-scan-action="resume" type="button">继续</button>
    <button class="btn-secondary" data-scan-action="cancel" type="button">取消</button>
    <button class="btn-secondary" data-scan-action="retry" type="button">重试失败目录</button>
   </div>
   <ul id="scan-errors" hidden></ul>
   <section class="studio-panel" id="scan-results" hidden>
    <header><h2>本地未绑定作品</h2><span id="scan-count" class="studio-badge" aria-live="polite"></span></header>
    <form class="studio-toolbar" id="scan-search">
     <input class="field" type="search" name="q" maxlength="200" placeholder="按番号或标题查找" aria-label="查找未绑定作品">
     <button class="btn-secondary" type="submit">查找</button>
     <button class="btn-secondary" id="scan-reset" type="button">清除</button>
    </form>
    <p class="studio-note" id="scan-result-note" role="status"></p>
    <div class="studio-table-wrap" id="scan-table" hidden>
     <table class="studio-table"><thead><tr><th scope="col">番号</th><th scope="col">作品</th><th scope="col">关联</th></tr></thead>
      <tbody id="scan-result-items"></tbody>
     </table>
    </div>
    <div class="studio-pagination" id="scan-pages" hidden>
     <button class="btn-secondary" id="scan-result-prev" type="button">上一页</button>
     <span id="scan-page-number"></span>
     <button class="btn-secondary" id="scan-result-next" type="button">下一页</button>
    </div>
   </section>`;
  container.append(panel);
  const $=id=>panel.querySelector('#scan-'+id);
  let timer,folderRevision=0,resultRevision=0,folderPage=1,resultPage=1,parent=null,locked=false,savedDirectory=null;
  let resultQuery='',reported='',resultRoot='',feedbackTask=null;
  try{
   $('folder').value=localStorage.getItem('openlist-scan-folder')||'/';
   resultRoot=localStorage.getItem(reviewedKey)||'';
  }catch{}
  const status=text=>{$('status').textContent=text;};
  const path=()=>$('folder').value.trim()||'/';

  function showDirectory(directory){
   savedDirectory=directory;
   $('use-dir').hidden=!directory;
   $('default').textContent=directory?'默认目录 · '+directory:'';
  }

  function selectDirectory(directory){$('folder').value=directory;}

  async function folders(target=path(),page=1){
   const revision=++folderRevision;
   $('folders').hidden=false;
   $('browse').setAttribute('aria-expanded','true');
   $('folder-items').textContent='正在读取目录…';
   try{
    const rows=await api('/folders?'+new URLSearchParams({path:target,page}));
    if(revision!==folderRevision)return;
    folderPage=page;parent=rows.parent;selectDirectory(rows.path);
    $('up').disabled=parent===null;$('folder-prev').disabled=page===1;$('folder-next').disabled=!rows.next;
    $('folder-items').replaceChildren(...rows.items.map(item=>{
     const button=document.createElement('button');
     button.type='button';button.className='btn-secondary';button.textContent=item.name;
     button.onclick=()=>folders(item.path);
     return button;
    }));
    if(!rows.items.length)$('folder-items').textContent='本页没有子目录，可以扫描当前目录。';
   }catch(error){if(revision===folderRevision)$('folder-items').textContent=error.message;}
  }

  function workRow(work){
   const row=document.createElement('tr'),code=document.createElement('td'),title=document.createElement('td');
   const action=document.createElement('td'),link=document.createElement('a');
   row.dataset.work=work.code;code.textContent=work.code;
   const labels=window.LibraryView?.titles(work)||{display:work.title_zh||work.title_ja||work.title||work.code};
   title.textContent=labels.display;
   if(labels.secondary){
    const original=document.createElement('small');original.lang='ja';original.textContent=labels.secondary;title.append(original);
   }
   link.className='btn-secondary';
   link.href='/works/'+encodeURIComponent(work.code);
   link.textContent='打开作品';
   action.append(link);row.append(code,title,action);
   return row;
  }

  async function results(page=1){
   if(!resultRoot)return;
   const revision=++resultRevision;
   $('results').hidden=false;
   $('result-note').textContent='正在核对本地作品…';
   try{
    const data=await api('/unbound-works?'+new URLSearchParams({q:resultQuery,page,path:resultRoot}));
    if(revision!==resultRevision||!panel.isConnected)return;
    if(!data.items.length&&data.total&&page>1)return results(page-1);
    resultPage=page;
    $('count').textContent=data.total+' 部';
    $('table').hidden=!data.items.length;
    $('pages').hidden=page===1&&!data.next;
    $('result-prev').disabled=page===1;$('result-next').disabled=!data.next;
    $('page-number').textContent='第 '+page+' 页';
    $('result-items').replaceChildren(...data.items.map(workRow));
    $('result-note').textContent=(data.total?'扫描目录 · ':resultQuery?'此目录没有符合搜索条件的未绑定作品 · ':'此目录的扫描记录中暂无未绑定作品 · ')+resultRoot;
   }catch(error){
    if(revision!==resultRevision)return;
    $('result-note').textContent=error.message;
    return false;
   }
  }

  function show(task){
   clearTimeout(timer);
   const active=task&&activeStates.includes(task.state);
   $('sync').disabled=!!active;
   $('controls').hidden=!task;
   if(!task){status('选择云盘目录后即可扫描同步。');return;}
   const suffix=task.state==='partial'?' · 部分目录读取失败，可重试':'';
   status(states[task.state]+' · '+task.root+(active?' · 已读取 '+task.pages+' 页':'')+suffix);
   const allowed={pause:['running'],resume:['paused'],cancel:activeStates,retry:['partial']};
   for(const button of $('controls').querySelectorAll('[data-scan-action]'))button.hidden=!allowed[button.dataset.scanAction].includes(task.state);
   $('errors').hidden=!task.errors.length;
   $('errors').replaceChildren(...task.errors.map(error=>{
    const item=document.createElement('li');item.textContent=error.path+' · '+error.message;return item;
   }));
   if(active){reported='';timer=setTimeout(poll,1000);}
   if(['completed','partial'].includes(task.state)&&reported!==task.id+task.state){
    reported=task.id+task.state;
    if(feedbackTask===task.id){
     feedbackTask=null;
     window.UIFeedback?.report($('sync'),task.state==='completed');
     window.PageFlow?.toast(task.state==='completed'?'云盘同步完成':'部分云盘目录同步失败，可重试',
      task.state==='completed'?'success':'warning');
    }
    resultRoot=task.root;
    try{localStorage.setItem(reviewedKey,resultRoot);}catch{}
    results();
   }
  }

  async function poll(){
   if(!panel.isConnected)return;
   try{show((await api('/task')).task);}
   catch(error){status(error.message);}
  }

  async function act(request,feedback=false){
   if(locked)return;
   locked=true;
   try{
    const task=await request();
    if(feedback)feedbackTask=task.id;
    show(task);
   }
   catch(error){
    status(error.message);
    if(feedback){
     window.UIFeedback?.report($('sync'),false);
     window.PageFlow?.toast(error.message,'error');
    }
   }
   finally{locked=false;}
  }

  function start(){
   const folder=path();
   try{localStorage.setItem('openlist-scan-folder',folder);}catch{}
   act(()=>api('/task',{path:folder}),true);
  }

  $('browse').onclick=()=>{
   if($('folders').hidden){folders();return;}
   folderRevision++;$('folders').hidden=true;$('browse').setAttribute('aria-expanded','false');
  };
  $('save-dir').onclick=async()=>{
   const requested=path();
   $('save-dir').disabled=true;
   try{
    const data=await api('/directory',{path:requested});
    showDirectory(data.directory);
    if(path()===requested)selectDirectory(data.directory);
   }catch(error){$('default').textContent=error.message;}
   finally{$('save-dir').disabled=false;}
  };
  $('use-dir').onclick=()=>{if(savedDirectory){selectDirectory(savedDirectory);if(!$('folders').hidden)folders(savedDirectory);}};
  $('up').onclick=()=>{if(parent!==null)folders(parent);};
  $('folder-prev').onclick=()=>folders(path(),folderPage-1);
  $('folder-next').onclick=()=>folders(path(),folderPage+1);
  $('sync').onclick=start;
  $('search').onsubmit=event=>{
   event.preventDefault();resultQuery=event.currentTarget.elements.q.value.trim();
   if(window.UIFeedback)UIFeedback.track(event.submitter,()=>results(),{feedback:true});else results();
  };
  $('reset').onclick=()=>{$('search').reset();resultQuery='';results();};
  $('result-prev').onclick=()=>results(resultPage-1);$('result-next').onclick=()=>results(resultPage+1);
  for(const button of $('controls').querySelectorAll('[data-scan-action]')){
   button.onclick=()=>act(()=>api('/task/'+button.dataset.scanAction,{}));
  }
  const initialPath=path();
  api('/directory').then(data=>{
   if(savedDirectory)return;
   showDirectory(data.directory);
   if(!folderRevision&&path()===initialPath&&savedDirectory)selectDirectory(savedDirectory);
  }).catch(error=>{$('default').textContent=error.message;});
  if(resultRoot)results();
  poll();
 }
 window.OpenListScanUI={mount};
})();
