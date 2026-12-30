(() => {
 'use strict';
 const labels={queued:'排队中',running:'运行中',paused:'已暂停',cancelling:'正在停止'};
 const engines=new Set(['managed','metadata','legacy']);
 let dispose=()=>{};
 async function request(path,options){
  const response=await fetch(path,{cache:'no-store',...options});
  const data=await response.json();
  if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'任务服务暂不可用，请重试。');
  return data;
 }
 function render(container){
  dispose();
  container.innerHTML='<section class="studio-panel my-tasks"><header><h2>我的任务</h2><span class="studio-badge" data-task-count>正在读取</span></header><p class="studio-note">停止请求会在当前处理步骤结束后生效，已保存的结果会保留。</p><div data-task-items></div><p class="studio-note" data-task-notice role="status"></p></section>';
  const panel=container.querySelector('.my-tasks'),list=panel.querySelector('[data-task-items]');
  const count=panel.querySelector('[data-task-count]'),notice=panel.querySelector('[data-task-notice]');
  const controller=new AbortController(),cards=new Map(),stopping=new Set();
  let timer,refreshing=false;
  function visibilityChanged(){
   clearTimeout(timer);
   if(!document.hidden)refresh();
  }
  document.addEventListener('visibilitychange',visibilityChanged);
  dispose=()=>{clearTimeout(timer);controller.abort();document.removeEventListener('visibilitychange',visibilityChanged);};

  async function stop(task,key,button){
   if(stopping.has(key)||!confirm('停止「'+task.name+'」？已保存的结果会保留。'))return;
   stopping.add(key);button.disabled=true;button.textContent='正在停止…';
   try{
    await request('/api/studio/tasks/'+encodeURIComponent(task.id)+'/control?engine='+encodeURIComponent(task.engine),{
     method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'cancel'}),signal:controller.signal
    });
    if(!controller.signal.aborted)notice.textContent='已请求停止「'+task.name+'」。';
   }catch(error){
    stopping.delete(key);button.disabled=false;button.textContent='停止任务';
    if(!controller.signal.aborted)notice.textContent=error.message;
   }
   refresh();
  }
  function show(task,key){
   let card=cards.get(key);
   if(!card){
    card=document.createElement('article');card.className='studio-task';
    card.innerHTML='<header><h3></h3><span class="studio-badge"></span></header><p data-message></p><progress aria-label="任务进度"></progress><footer><small data-progress></small><button type="button" class="btn-danger">停止任务</button></footer>';
    cards.set(key,card);list.append(card);
   }
   card.querySelector('h3').textContent=task.name||'后台资料任务';
   card.querySelector('header span').textContent=labels[task.state]||task.state;
   card.querySelector('[data-message]').textContent=task.message||'';
   const done=Math.max(0,Number(task.done)||0),total=Math.max(0,Number(task.total)||0);
   const bar=card.querySelector('progress');
   if(total){bar.max=total;bar.value=Math.min(done,total);}else bar.removeAttribute('value');
   card.querySelector('[data-progress]').textContent=total?`${done} / ${total} · ${Math.min(100,Math.floor(100*done/total))}%`:'总量待确认';
   const button=card.querySelector('button');button.disabled=stopping.has(key)||task.state==='cancelling';
   button.textContent=button.disabled?'正在停止…':'停止任务';button.onclick=()=>stop(task,key,button);
  }
  async function refresh(){
   if(refreshing||controller.signal.aborted||!panel.isConnected||document.hidden)return;
   clearTimeout(timer);refreshing=true;
   try{
    const data=await request('/api/studio/task-conflicts',{signal:controller.signal});
    const tasks=(data.items||[]).filter(task=>engines.has(task.engine));
    for(const task of tasks){
     if(task.engine!=='legacy')continue;
     if('detail_done' in task){
      task.done=task.detail_done??task.done;task.total=task.detail_total??task.total;
      continue;
     }
     // Legacy synchronization exposes its real detail counters in its own status.
     try{
      const detail=await request('/api/studio/tasks/'+encodeURIComponent(task.id)+'?engine=legacy',{signal:controller.signal});
      task.done=detail.detail_done??task.done;task.total=detail.detail_total??task.total;
     }catch(error){if(error.name==='AbortError')throw error;}
    }
    if(controller.signal.aborted||!panel.isConnected)return;
    const active=new Set();
    for(const task of tasks){const key=task.engine+':'+task.id;active.add(key);show(task,key);}
    for(const [key,card] of cards){if(!active.has(key)){card.remove();cards.delete(key);stopping.delete(key);}}
    count.textContent=tasks.length+' 个进行中';
    let empty=list.querySelector('.studio-empty');
    if(tasks.length)empty?.remove();
    else if(!empty){empty=document.createElement('p');empty.className='studio-empty';empty.textContent='当前没有运行中的任务。';list.append(empty);}
    if(notice.dataset.pollError){notice.textContent='';delete notice.dataset.pollError;}
   }catch(error){
    if(!controller.signal.aborted){notice.textContent=error.message;notice.dataset.pollError='true';}
   }finally{
    refreshing=false;
    if(!controller.signal.aborted&&panel.isConnected&&!document.hidden)timer=setTimeout(refresh,1500);
   }
  }
  refresh();
 }
 window.MyTasksUI={render,stop:()=>dispose()};
 window.addEventListener('pagehide',()=>dispose());
 window.addEventListener('pageshow',event=>{
  if(event.persisted&&document.querySelector('#settings-content .my-tasks'))render(document.getElementById('settings-content'));
 });
})();
