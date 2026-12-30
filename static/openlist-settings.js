(() => {
 'use strict';
 const base='/api/studio/openlist-auth';
 async function api(path='',method='GET',data){
  const response=await fetch(base+path,{cache:'no-store',method,headers:data?{'Content-Type':'application/json'}:undefined,
   body:data?JSON.stringify(data):undefined});
  const value=await response.json();
  if(!response.ok)throw Error(typeof value.detail==='string'?value.detail:'OpenList 设置请求未完成');
  return value;
 }
 function cachePanel(mount){
  const panel=document.createElement('details');panel.className='studio-panel studio-details';
  panel.innerHTML=`<summary>本地视频缓存</summary><div class="studio-toolbar"><button type="button" class="btn-secondary" data-refresh>刷新</button></div>
   <p class="studio-note" data-summary role="status">正在读取缓存…</p><p class="studio-note" data-directory></p>
   <div class="studio-table-wrap"><table class="studio-table"><thead><tr><th>作品番号</th><th>视频来源标识</th><th>占用</th><th></th></tr></thead><tbody></tbody></table></div>
   <div class="studio-toolbar"><button type="button" class="btn-secondary" data-prev>上一页</button><span data-page></span>
   <button type="button" class="btn-secondary" data-next>下一页</button><button type="button" class="btn-danger" data-clear>清空全部视频缓存</button></div>`;
  mount.append(panel);
  const find=name=>panel.querySelector('[data-'+name+']'),summary=find('summary'),table=panel.querySelector('tbody');
  const fmt=bytes=>bytes>=1073741824?(bytes/1073741824).toFixed(2)+' GiB':(bytes/1048576).toFixed(1)+' MiB';
  let page=1,busy=false;
  async function request(params,method='GET'){
   const response=await fetch('/api/studio/openlist-cache?'+new URLSearchParams(params),{method,cache:'no-store'});
   const data=await response.json();
   if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'无法管理视频缓存');
   return data;
  }
  async function load(target=page,remove=null){
   if(busy)return;
   busy=true;panel.querySelectorAll('button').forEach(button=>button.disabled=true);
   let state;
   try{
    if(remove)await request({confirmed:'true',...remove},'DELETE');
    state=await request({page:target});
    if(!panel.isConnected)return;
    page=state.page;find('page').textContent=page+' / '+state.pages;find('directory').textContent=state.directory;
    summary.textContent=(remove?'已清理 · ':'')+state.count+' 个视频来源 · 占用 '+fmt(state.bytes)+
     (state.stale_bytes?' · 其中失效缓存 '+fmt(state.stale_bytes):'');
    table.replaceChildren(...state.items.map(item=>{
     const row=document.createElement('tr');
     for(const value of [item.code,item.id.slice(0,10),fmt(item.bytes)+(item.stale_bytes?'（含失效数据）':'')]){
      const cell=row.insertCell();cell.textContent=value;
     }
     const button=document.createElement('button');button.type='button';button.className='btn-secondary';button.textContent='清理此视频';
     button.onclick=()=>{if(confirm('清理 '+item.code+' 此视频来源的全部本地缓存？'))load(page,{code:item.code,cache_id:item.id});};
     row.insertCell().append(button);
     return row;
    }));
   }catch(error){summary.textContent=error.message;}
   finally{
    busy=false;panel.querySelectorAll('button').forEach(button=>button.disabled=false);
    if(state){find('prev').disabled=page<=1;find('next').disabled=page>=state.pages;find('clear').disabled=!state.count;}
   }
  }
  find('refresh').onclick=()=>load();
  find('prev').onclick=()=>load(page-1);find('next').onclick=()=>load(page+1);
  find('clear').onclick=()=>{if(confirm('清理所有本地视频缓存？'))load(1,{});};
  let opened=false;
  panel.addEventListener('toggle',()=>{if(panel.open&&!opened){opened=true;load();}});
 }
 async function render(mount){
  mount.innerHTML=`<section class="studio-panel">
   <header><h2>OpenList 连接</h2><span class="studio-badge">127.0.0.1:5244</span></header>
   <p class="studio-note" data-openlist-status role="status">正在读取连接状态…</p>
   <form class="studio-form-grid" data-openlist-credentials autocomplete="off" hidden>
    <label>OpenList 管理员账号<input class="field" name="username" maxlength="128" autocomplete="off" required></label>
    <label>OpenList 密码<input class="field" type="password" name="password" maxlength="1024" autocomplete="off" required></label>
    <div class="studio-toolbar"><button class="btn-primary" type="submit">保存凭据</button></div>
   </form>
   <div class="studio-toolbar">
    <button class="btn-secondary" type="button" data-openlist-edit hidden>修改凭据</button>
    <button class="btn-secondary" type="button" data-openlist-test>测试连接</button>
    <button class="btn-danger" type="button" data-openlist-delete hidden>删除凭据</button>
   </div></section>`;
  const panel=mount.firstElementChild,form=panel.querySelector('form'),status=panel.querySelector('[role=status]');
  window.OpenListScanUI?.mount(mount);
  cachePanel(mount);
  const edit=panel.querySelector('[data-openlist-edit]'),test=panel.querySelector('[data-openlist-test]'),remove=panel.querySelector('[data-openlist-delete]');
  let busy=false;
  function apply(value){
   if(!panel.isConnected)return;
   status.textContent=value.message;
   edit.hidden=remove.hidden=!value.credentials_saved;
   form.hidden=!!value.credentials_saved;
   form.style.display=form.hidden?'none':'';
  }
  async function act(operation,message,control,successful=value=>value.state==='connected'){
   if(busy)return;
   busy=true;status.textContent=message;
   const buttons=[...panel.querySelectorAll('button')];buttons.forEach(button=>button.disabled=true);
   let success=false;
   try{const value=await operation();apply(value);success=successful(value);}
   catch(error){status.textContent=error.message;}
   finally{
    busy=false;buttons.forEach(button=>button.disabled=false);
    window.UIFeedback?.report(control,success);
   }
  }
  form.onsubmit=event=>{
   event.preventDefault();
   const username=form.elements.username.value.trim(),password=form.elements.password.value;
   form.elements.password.value='';
   act(()=>api('','PUT',{username,password}),'正在验证并加密保存凭据…',event.submitter);
  };
  edit.onclick=()=>{form.hidden=false;form.style.display='';form.elements.username.focus();};
  test.onclick=()=>act(()=>api('/test','POST'),'正在测试 OpenList 连接…',test);
  remove.onclick=()=>{
   if(confirm('删除映藏保存的 OpenList 凭据和 Token？'))act(()=>api('','DELETE'),'正在删除本机凭据…',remove,value=>!value.credentials_saved);
  };
  try{
   let value=await api();
   if(value.state==='checking'){
    await new Promise(resolve=>setTimeout(resolve,800));
    if(panel.isConnected&&!busy)value=await api();
   }
   if(!busy)apply(value);
  }catch(error){status.textContent=error.message;}
 }
 window.OpenListSettingsUI={render};
})();
