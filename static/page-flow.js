(() => {
 'use strict';
 if(window.parent!==window){
  window.PageFlow={toast:(...args)=>{try{window.parent.PageFlow?.toast(...args);}catch{}}};
  return;
 }
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');
 const sharedRoute=url=>{try{return /^\/(works\/[^/]+|center\/actors\/\d+)(\/|$)/.test(new URL(url,location.origin).pathname);}catch{return false;}};
 let leaving=false,notice=null;
 window.addEventListener('pageshow',()=>{
  leaving=false;
 });

 function enter(element){
  if(!element?.animate||reduced.matches)return null;
  return element.animate([{opacity:.35,translate:'0 8px'},{opacity:1,translate:'0 0'}],
   {duration:270,easing:'cubic-bezier(.22,.65,.34,1)'});
 }

 function navigate(url){
  if(leaving)return;
  leaving=true;
  window.dispatchEvent(new Event('library:before-navigate'));
  url=window.LibraryNavigation?.revisit(url)||url;
  location.assign(url);
 }

 function dismiss(current,animated=true){
  if(notice!==current)return;
  clearTimeout(current.timer);
  current.animation?.cancel();
  if(!animated||reduced.matches){current.node.remove();notice=null;return;}
  current.animation=current.node.animate([{opacity:1,translate:'0 0'},{opacity:0,translate:'8px -3px'}],
   {duration:170,easing:'ease-in',fill:'forwards'});
  current.animation.finished.then(()=>dismiss(current,false),()=>{});
 }

 function toast(message,type='info'){
  const text=String(message??'').trim();
  if(!text)return;
  const symbols={success:'✓',error:'×',warning:'!',info:'i'};
  if(!Object.hasOwn(symbols,type))type='info';
  const host=[...document.querySelectorAll('dialog[open]')].at(-1)||document.fullscreenElement||document.body;
  if(notice?.text===text&&notice.type===type&&notice.node.parentElement===host&&!notice.leaving)return;
  if(notice)dismiss(notice,false);
  const node=document.createElement('div'),icon=document.createElement('span'),detail=document.createElement('span');
  node.className='library-notice';node.dataset.kind=type;
  node.setAttribute('role',type==='error'?'alert':'status');
  node.setAttribute('aria-atomic','true');
  icon.className='library-notice-icon';icon.textContent=symbols[type];icon.setAttribute('aria-hidden','true');
  detail.textContent=text;node.append(icon,detail);host.append(node);
  const current=notice={node,text,type,timer:0,animation:null};
  if(!reduced.matches)current.animation=node.animate([
   {opacity:0,translate:'16px -6px'},{opacity:1,translate:'0 0'}
  ],{duration:230,easing:'cubic-bezier(.2,.7,.3,1)'});
  current.timer=setTimeout(()=>{current.leaving=true;dismiss(current);},type==='error'?4200:3000);
 }

 window.PageFlow={enter,toast,navigate};
 window.addEventListener('pagehide',()=>{if(notice)dismiss(notice,false);});
 document.addEventListener('click',event=>{
  if(event.defaultPrevented||event.button!==0||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
  const link=event.target.closest('a[href]');
  if(!link||link.hasAttribute('download')||(link.target&&link.target!=='_self'))return;
  const url=new URL(link.href,location.origin);
  if(url.origin!==location.origin||!(/^\/(center|browse)(\/|$)/.test(url.pathname)||url.pathname==='/')
     ||sharedRoute(url.href))return;
  if(url.pathname===location.pathname&&url.search===location.search){
   if(url.hash===location.hash&&link.matches('.studio-nav-link'))event.preventDefault();
   return;
  }
  event.preventDefault();navigate(url.href);
 });
})();
