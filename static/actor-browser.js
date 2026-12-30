(() => {
 'use strict';const query=new URLSearchParams(location.search);if(query.get('embedded')!=='1')return;
 document.body.classList.add('embedded-actor-browser');document.documentElement.classList.add('embedded-actor-document');
 const groups=document.getElementById('groups-button');groups.className='btn-secondary';document.querySelector('.sidebar-tools').append(groups);
 const id=Number(query.get('actor_id'));let lastHeight=0,lastModal=false,scheduled=false;
 function measure(){
  scheduled=false;const modal=!!document.querySelector('dialog[open]');
  const body=document.body,root=document.documentElement;
  // Measure real document bounds, including filters, notices and pagination.
  // scrollHeight alone cannot shrink after filtering when the iframe is tall.
  const bounds=[document.getElementById('sidebar'),document.querySelector('.app-shell')].filter(Boolean).map(el=>el.getBoundingClientRect().bottom+scrollY);
  const height=Math.max(350,Math.ceil(Math.max(...bounds,body.offsetHeight)+12));
  if(height!==lastHeight||modal!==lastModal){lastHeight=height;lastModal=modal;parent.postMessage({type:'actor-browser-size',actor_id:id,height,modal},location.origin);}
 }
 function report(){if(!scheduled){scheduled=true;requestAnimationFrame(measure);}}
 function links(){document.querySelectorAll('a[href^="/works/"],a[href^="/play/"]').forEach(a=>{const url=new URL(a.href);url.searchParams.set('from_actor',String(id));a.href=url.pathname+url.search;a.target='_top';});report();}
 const observer=new ResizeObserver(report);observer.observe(document.querySelector('.app-shell'));observer.observe(document.getElementById('sidebar'));
 new MutationObserver(links).observe(document.getElementById('works-grid'),{childList:true});
 new MutationObserver(report).observe(document.body,{subtree:true,attributes:true,attributeFilter:['open','hidden','class']});
 window.addEventListener('resize',report);document.addEventListener('load',report,true);document.fonts?.ready.then(report);
 // A wheel over the embedded collection belongs to the outer dossier page.
 window.addEventListener('wheel',event=>{
  if(document.querySelector('dialog[open]')||event.ctrlKey||event.deltaX||!event.deltaY)return;
  let node=event.target instanceof Element?event.target:null;
  while(node&&node!==document.body){const css=getComputedStyle(node);if(/auto|scroll/.test(css.overflowY)&&node.scrollHeight>node.clientHeight+1)return;node=node.parentElement;}
  event.preventDefault();parent.postMessage({type:'actor-browser-wheel',actor_id:id,delta:event.deltaMode===1?event.deltaY*16:event.deltaMode===2?event.deltaY*parent.innerHeight:event.deltaY},location.origin);
 },{passive:false});
 window.addEventListener('storage',e=>{if(e.key==='imagesHidden'){state.imagesHidden=localStorage.getItem('imagesHidden')!=='false';applyImageMode();handle(loadWorks());}});
 links();
})();
