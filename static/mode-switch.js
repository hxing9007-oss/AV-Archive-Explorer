(() => {
 'use strict';
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');
 const root=document.documentElement,transitionKey='yingcang:mode-transition';
 try{
  const transition=JSON.parse(sessionStorage.getItem(transitionKey));
  if(transition?.path===location.pathname){
   sessionStorage.removeItem(transitionKey);
   if(!reduced.matches&&Date.now()-transition.time<3500)root.classList.add('mode-switch-arriving');
  }
 }catch{}
 window.CinemaModeStorage={key:'yingcang:cinema-state',read(){try{return JSON.parse(sessionStorage.getItem(this.key));}catch{return null;}},write(value){try{sessionStorage.setItem(this.key,JSON.stringify(value));}catch{}}};
 function mount(){
 if(root.classList.contains('mode-switch-arriving'))setTimeout(()=>root.classList.remove('mode-switch-arriving'),270);
 const current=document.body.dataset.mode||'reading';
 const nav=document.createElement('nav');
 nav.className='mode-navigation';
 nav.setAttribute('aria-label','应用模式');
 for(const [mode,label,path] of [['lobby','大厅','/'],['reading','阅览','/center/home'],['cinema','舞台','/center/cinema'],['epoch','纪元','/center/epoch']]){
  const link=document.createElement('a');
  link.href=path;
  link.dataset.modeSwitch=mode;
  link.textContent=label;
  if(mode===current)link.setAttribute('aria-current','page');
  nav.append(link);
 }
 document.body.prepend(nav);
 document.body.classList.add('has-mode-navigation');
 const controls=[...document.querySelectorAll('[data-mode-switch]')];
 const key='yingcang:last-reading';
 const safeRoute=value=>typeof value==='string'&&/^\/center\/(?:home|works|actors|favorites|releases|settings|time-capsule)(?:[/?#]|$)/.test(value);
 function saveReading(){
  const url=location.pathname+location.search+location.hash;
  if(!safeRoute(url))return;
  try{sessionStorage.setItem(key,JSON.stringify({url,entry:history.state?.libraryEntry||'',time:Date.now()}));}catch{}
 }
 function destination(){
  try{
   const saved=JSON.parse(sessionStorage.getItem(key));
   if(!safeRoute(saved?.url)||Date.now()-saved.time>24*60*60*1000)return '/center/home';
   const url=new URL(saved.url,location.origin);
   const snapshot=saved.entry&&JSON.parse(sessionStorage.getItem('library-return:'+saved.entry));
   if(snapshot?.url===saved.url)url.searchParams.set('resume',saved.entry);
   return url.pathname+url.search+url.hash;
  }catch{return '/center/home';}
 }
 let switching=false;
 function go(target){
  if(switching)return;
  switching=true;
  if(current==='reading')saveReading();
  if(current==='cinema')window.CinemaMode?.save();
  if(reduced.matches){location.assign(target);return;}
  try{sessionStorage.setItem(transitionKey,JSON.stringify({path:new URL(target,location.origin).pathname,time:Date.now()}));}catch{}
  root.classList.add('mode-switch-leaving');
  setTimeout(()=>location.assign(target),150);
 }
 window.ModeNavigation={go};
 for(const control of controls)control.addEventListener('click',event=>{
  if(event.button||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
  event.preventDefault();
  const mode=control.dataset.modeSwitch;
  if(mode===current)return;
  go(mode==='reading'?destination():control.getAttribute('href'));
 });
 if(current==='cinema')window.addEventListener('pagehide',()=>window.CinemaMode?.save());
 window.addEventListener('pageshow',event=>{if(event.persisted){switching=false;root.classList.remove('mode-switch-leaving');}});
 }
 // Deferred on the cinema page so the saved shelf is available before its entry script.
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',mount,{once:true});
 else mount();
})();
