(() => {
 'use strict';
 const query=new URLSearchParams(location.search);
 const actorId=Number(query.get('actor'));
 const {year,studio,series,video}=Object.fromEntries(query);
 const referrer=document.referrer&&new URL(document.referrer);
 const fromEpoch=referrer?.origin===location.origin&&referrer.pathname==='/center/epoch';
 let leaving=false;
 async function read(path,options={}){
  const response=await fetch('/api/studio/cinema'+path,{cache:'no-store',...options});
  const data=await response.json();
  if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'无法读取星穹资料');
  return data;
 }
 const universe=CinemaUniverse.mount({
  title:'星穹',read,
  async onCurate(region){
   const params=new URLSearchParams({theme:'region',region:region.id,curation:'true'});
   const result=await read('/shelf/preset?'+params);
   if(!result.actors.length)throw Error('这个星域还没有可编排的入库演员');
   if(leaving||!universe.isOpen())return false;
   await read('/shelf',{method:'PUT',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({actor_ids:result.actors.map(actor=>actor.id)})});
   return true;
  },
  onStage(){if(!leaving)location.assign('/center/cinema?curated=1');}
 });
 const open=()=>universe.open({
  background:document.getElementById('epoch-sky-shell'),exitLabel:'返回纪元',
  actorId:Number.isSafeInteger(actorId)&&actorId>0?actorId:null,focused:query.get('work'),region:query.get('region'),
  filterItems:items=>items.filter(work=>(video!=='playable'||work.video)&&
    (!year||work.release_date.startsWith(year+'-'))&&(!studio||work.studios.includes(studio))&&
    (!series||work.series.includes(series))),
  onExit(target){
   if(leaving)return;
   if(target)location.assign('/center/cinema?'+new URLSearchParams({view_actor:target.actor.id,work:target.work.code}));
   else if(fromEpoch&&history.length>1)history.back();
   else location.replace('/center/epoch');
  }
 });
 addEventListener('pagehide',()=>{leaving=true;universe.close(null,true);});
 addEventListener('pageshow',event=>{if(event.persisted){leaving=false;void open();}});
 void open();
})();
