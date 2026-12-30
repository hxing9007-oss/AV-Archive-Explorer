(() => {
 'use strict';
 function titles(work){
  const asian=value=>/[\u3400-\u9fff\u3040-\u30ff]/.test(value||'');
  const kana=value=>/[\u3040-\u30ff]/.test(value||'');
  const original=work.title_original||work.title;
  const zh=[work.title_zh,work.title,original].find(value=>asian(value)&&!kana(value))||'';
  const ja=[work.title_ja,work.title,original].find((value,index)=>index===0?asian(value):kana(value))||'';
  return {display:zh||ja||work.display_code||work.code,secondary:zh&&ja&&zh!==ja?ja:''};
 }
 try{if(localStorage.getItem('imagesHidden')===null)localStorage.setItem('imagesHidden','true');if(localStorage.getItem('work-view-default')!=='list-v1')localStorage.setItem('work-view-default','list-v1');}catch{}
 let revealUntil=0;
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');
 function reveal(hidden){revealUntil=hidden||reduced.matches?0:performance.now()+2500;}
 function syncCovers(grid,listClass,hidden){
  for(const slot of grid.querySelectorAll('template[data-library-cover]')){
   const current=slot.nextElementSibling;
   if(hidden&&current?.hasAttribute('data-library-art'))slot.content.append(current);
   else if(!hidden&&slot.content.firstElementChild)slot.after(slot.content);
  }
  grid.classList.toggle(listClass,hidden);
 }
 function coverSlot(markup,hidden){
  return hidden?`<template data-library-cover>${markup}</template>`:`<template data-library-cover></template>${markup}`;
 }
 window.LibraryView={titles,coverSlot,syncCovers,hidden(){try{return localStorage.getItem('imagesHidden')!=='false';}catch{return true;}},set(hidden){try{localStorage.setItem('imagesHidden',String(hidden));}catch{}reveal(hidden);window.dispatchEvent(new Event('work-view-changed'));}};
 window.addEventListener('storage',event=>{
  if(event.key!=='imagesHidden')return;
  reveal(event.newValue!=='false');
  window.dispatchEvent(new Event('work-view-changed'));
 });
 document.addEventListener('load',event=>{
  const image=event.target;
  if(performance.now()>=revealUntil||image?.tagName!=='IMG'||!image.closest('.studio-work-image,#works-grid')||
      !/^\/api\/(?:works\/.*\/image|library\/works\/.*\/cover)/.test(image.getAttribute('src')||''))return;
  image.animate([{opacity:0,scale:.985},{opacity:1,scale:1}],{duration:300,easing:'ease-out'});
 },true);
 document.addEventListener('load',event=>{const image=event.target;if(image?.tagName!=='IMG'||!image.naturalWidth||image.naturalWidth>=300||!/^\/api\/(?:works\/.*\/image|library\/works\/.*\/cover)/.test(image.getAttribute('src')||''))return;image.style.maxWidth=image.naturalWidth+'px';image.style.maxHeight=image.naturalHeight+'px';image.style.objectFit='contain';image.style.margin='auto';image.title='旧版缩略图，待补齐高清封面';},true);
})();
