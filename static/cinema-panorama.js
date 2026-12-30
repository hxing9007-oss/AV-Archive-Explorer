(() => {
 'use strict';
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');
 const TAU=Math.PI*2, golden=2.39996322973;
 const clamp=(value,low,high)=>Math.max(low,Math.min(high,value));
 const mix=(a,b,t)=>a+(b-a)*t;
 const yearOf=work=>work.release_date?.slice(0,4)||'日期未知';
 const distance=(a,b)=>Math.hypot(a.x-b.x,a.y-b.y);
 const length=(dx,dy)=>Math.hypot(dx,dy)||1;
 const hash=code=>Array.from(code).reduce((value,char)=>Math.imul(value^char.charCodeAt(0),16777619)>>>0,2166136261);
 const {armPoint,smooth}=window.CinemaGalaxyArt;
 const {affinity,placement,FREE_REGION}=window.CinemaUniverseLayout;
 const MAX_ZOOM=48, TILE_WIDTH=208, TILE_HEIGHT=142;
 function solveInWorker(rows,edges,options,signal){
  return new Promise(resolve=>{
   if(signal?.aborted){resolve(null);return;}
   let worker;
   try{worker=new Worker('/static/cinema-layout-worker.js?v=8.59.14');}
   catch{resolve(null);return;}
   const finish=value=>{
    clearTimeout(timer);signal?.removeEventListener('abort',cancel);
    worker.terminate();resolve(value);
   };
   const cancel=()=>finish(null);
   const timer=setTimeout(()=>finish(null),10000);
   signal?.addEventListener('abort',cancel,{once:true});
   worker.onmessage=event=>finish(event.data);
   worker.onerror=()=>finish(null);
   try{worker.postMessage({rows,edges,options});}
   catch{finish(null);}
  });
 }
 const dust=Array.from({length:108},(_,i)=>({
  x:(hash('x'+i)%10007)/10007,y:(hash('y'+i)%10009)/10009,radius:i%12===0?1.35:.65,
  depth:i%3+1
 }));
 const deepStars=Array.from({length:208},(_,i)=>{
  const x=(hash('deep-x'+i)%10007)/10007, spread=(hash('deep-y'+i)%10009)/10009-.5;
  return {x,y:.31+x*.35+spread*(.24+Math.abs(x-.5)*.16),spread,
   light:.16+(hash('deep-l'+i)%73)/120,depth:1+i%3,size:i%17===0?1.4:.49+i%4*.13};
 });

 function galaxy(actor,works,relations,stars,edges){
  const groups=new Map(),nearby=new Map(),shared=new Map();
  const links=new Map(relations.map(item=>[item.code,item.actors]));
  for(const work of works){
   const year=yearOf(work);
   if(!groups.has(year))groups.set(year,{year,works:[]});
   groups.get(year).works.push(work);
   for(const partner of links.get(work.code)||[]){
    if(!stars.has(partner.id))continue;
    nearby.set(partner.id,(nearby.get(partner.id)||0)+1);
   }
  }
  const center=stars.get(actor.id);
  const closest=[...nearby].sort((a,b)=>b[1]-a[1]||a[0]-b[0]).slice(0,7);
  const similar=edges.filter(edge=>!edge.shared&&(edge.a===actor.id||edge.b===actor.id))
   .sort((a,b)=>affinity(b)-affinity(a));
  for(const edge of similar){
   if(closest.length>=7)break;
   const id=edge.a===actor.id?edge.b:edge.a;
   if(!nearby.has(id))closest.push([id,0]);
  }
  const neighbors=closest.map(([id,count],index)=>{
   const star=stars.get(id);
   let angle=Math.atan2(star.y-center.y,star.x-center.x);
   return {star,count,angle,index};
  }).sort((a,b)=>a.angle-b.angle);
  // Keep linked neighbors separate without moving their persisted positions in the actor sky.
  const occupied=[];
  for(const node of neighbors){
   let angle=node.angle;
   for(let attempt=0;attempt<24&&occupied.some(other=>Math.cos(angle-other)>.94);attempt++)angle+=.37;
   occupied.push(angle);
   const radius=node.count?1010:1240;
   node.x=center.x+Math.cos(angle)*radius;node.y=center.y+Math.sin(angle)*radius;
  }
  const preview=new Map(neighbors.map(node=>[node.star.id,node]));
  const years=[...groups.values()].sort((a,b)=>a.year.localeCompare(b.year,'zh-CN'));
  for(const [index,group] of years.entries()){
   group.radius=Math.max(50,30*Math.sqrt(group.works.length));
   const ring=Math.floor(index/2),radius=190+ring*(650/Math.max(3,Math.ceil(years.length/2)))+Math.min(115,group.radius*.28);
   const offset=armPoint(actor.id,index,radius);
   group.x=center.x+offset.x;group.y=center.y+offset.y;
   // Keep the date anchors on or just beside the arms, with room for dense years.
   for(let attempt=0;attempt<8;attempt++){
    const blocked=years.slice(0,index).find(other=>distance(other,group)<Math.min(other.radius,102)+Math.min(group.radius,102)+34);
    if(!blocked)break;
    const angle=Math.atan2(group.y-center.y,group.x-center.x);
    group.x+=Math.cos(angle)*56;group.y+=Math.sin(angle)*56;
   }
   group.nodes=[];
   const ordered=group.works.slice().sort((a,b)=>a.release_date.localeCompare(b.release_date)||a.code.localeCompare(b.code));
   const across=Math.atan2(group.y-center.y,group.x-center.x)+Math.PI/2;
   const rows=ordered.length>8?2:1;
   const width=Math.max(100,Math.ceil(ordered.length/rows)*57);
   group.radius=Math.max(group.radius,width*.54);
   ordered.forEach((work,i)=>{
    const partners=links.get(work.code)||[];
    const projected=partners.map(other=>preview.get(other.id)).filter(Boolean);
    if(projected.length){
     const scored=projected.slice().sort((a,b)=>b.count-a.count||a.star.id-b.star.id);
     const inBetween=scored[0];
     shared.set(work.code,{work,signature:hash(work.code),actors:[{id:actor.id,name:actor.name},...partners],
      x:mix(center.x,inBetween.x,.56),y:mix(center.y,inBetween.y,.56),group,shared:true});
     return;
    }
    const signature=hash(work.code);
    const position=(Math.floor(i/rows)+.5)/Math.ceil(ordered.length/rows)-.5;
    const along=position*width,offset=position*position*width*.39+(rows===2?(i%2===0?-30:30):0);
    group.nodes.push({work,signature,actors:[{id:actor.id,name:actor.name},...partners],
     group,x:group.x+Math.cos(across)*along-Math.sin(across)*offset,y:group.y+Math.sin(across)*along+Math.cos(across)*offset,
     tilt:((hash(work.code)%15)-7)});
   });
  }
  const regions=new Map();
  for(const node of shared.values()){
   const key=Math.round(node.x/95)+':'+Math.round(node.y/95);
   if(!regions.has(key))regions.set(key,{x:node.x,y:node.y,nodes:[]});
   const region=regions.get(key),index=region.nodes.length;
   region.nodes.push(node);
   const angle=index*golden,radius=30*Math.sqrt(index);
   node.x=region.x+Math.cos(angle)*radius;node.y=region.y+Math.sin(angle)*radius;
  }
  const nodes=[...years.flatMap(group=>group.nodes),...shared.values()],packs=new Map();
  for(const node of nodes){
   const series=node.work.series?.[0];
   if(!series||node.shared)continue;
   const key=node.group.year+'\0'+series;
   if(!packs.has(key))packs.set(key,{key,series,nodes:[],x:node.x,y:node.y,group:node.group});
   const pack=packs.get(key);pack.nodes.push(node);node.pack=pack;
  }
  return {actor,center,years,neighbors,nodes,regions:[...regions.values()],packs:[...packs.values()].filter(pack=>pack.nodes.length>1)};
 }

 function mount({read,onCurate,onStage,title='演员宇宙'}){
  const panel=document.createElement('section');
  panel.hidden=true;panel.className='cinema-universe';
  panel.setAttribute('aria-label',title);
  panel.innerHTML=`<header class="universe-toolbar">
   <button type="button" class="btn-secondary" data-exit>退出宇宙</button>
   <h2></h2><div class="universe-tools" role="group" aria-label="浏览宇宙"><button type="button" class="btn-secondary" data-back>返回上一层</button>
   <button type="button" class="btn-secondary" data-all>查看整个宇宙</button>
   <button type="button" class="btn-secondary" data-fit disabled>适应当前星系</button>
   <select aria-label="按星域突出显示" data-region-filter><option value="">全部星域</option></select>
   <button type="button" class="btn-secondary" data-insights disabled aria-expanded="false">关系查看</button>
   <select aria-label="定位年份" data-years disabled></select></div>
   <form class="universe-search" role="search"><input type="search" placeholder="搜索演员或星域" aria-label="搜索演员或星域" autocomplete="off">
    <button type="submit" class="btn-secondary">定位</button><div class="universe-suggestions" hidden></div></form>
  </header>
  <div class="universe-space" role="region" tabindex="0" aria-label="宇宙画布，方向键移动，加减键缩放">
   <canvas class="universe-sky" aria-hidden="true"></canvas><div class="universe-covers"></div>
   <div class="universe-box" hidden></div><output class="universe-status" role="status"></output>
   <aside class="universe-info" hidden></aside><output class="universe-hover" hidden></output>
   <aside class="universe-insights" aria-label="演员关系解释" hidden>
    <header><strong>演员关系解释</strong><button type="button" class="btn-secondary" data-insights-close>关闭</button></header>
    <div class="universe-insights-pair">
     <label>第一位演员<select data-insights-a></select></label>
     <label>第二位演员<select data-insights-b></select></label>
    </div>
    <div data-insights-result aria-live="polite"></div>
   </aside>
   <figure class="universe-portrait" hidden><img alt=""></figure>
   <div class="universe-legend"><span>共演</span><span>番号或厂牌关联</span></div>
   <button type="button" class="universe-radar" aria-label="宇宙雷达，点击跳转"><span>宇宙雷达</span>
    <b><canvas width="240" height="140" aria-hidden="true"></canvas><i></i></b></button>
  </div>`;
  document.body.append(panel);
  const find=selector=>panel.querySelector(selector),space=find('.universe-space'),sky=find('.universe-sky');
  find('h2').textContent=title;
  const ctx=sky.getContext('2d',{alpha:true}),coverLayer=find('.universe-covers'),box=find('.universe-box');
  const art=ctx&&window.CinemaGalaxyArt.create(ctx);
  const info=find('.universe-info'),hover=find('.universe-hover'),status=find('.universe-status');
  const insights=find('.universe-insights'),insightButton=find('[data-insights]');
  const selectors=[find('[data-insights-a]'),find('[data-insights-b]')],insightResult=find('[data-insights-result]');
  let insightRequest;
  function closeInsights(focus=false){
   insightRequest?.abort();
   insights.hidden=true;
   insightButton.setAttribute('aria-expanded','false');
   insightResult.replaceChildren();
   selectors.forEach(select=>select.replaceChildren());
   if(focus)insightButton.focus();
  }
  const insightNode=(tag,text)=>{
   const element=document.createElement(tag);
   element.textContent=text;
   return element;
  };
  const share=(count,total)=>count+' 部 · '+(total?new Intl.NumberFormat('zh-CN',{style:'percent',maximumFractionDigits:1}).format(count/total):'—');
  async function explainPair(){
   insightRequest?.abort();
   const [left,right]=selectors.map(select=>Number(select.value));
   insightResult.textContent=left===right&&left?'请选择两个不同的演员':'请选择要比较的两位演员';
   if(!left||!right||left===right)return;
   const pending=new AbortController();
   insightRequest=pending;
   insightResult.textContent='正在核对当前库的作品关联…';
   try{
    const data=await read('/universe/insights?'+new URLSearchParams({left,right}),{signal:pending.signal});
    if(pending.signal.aborted)return;
    insightResult.replaceChildren();
    if(data.warning)insightResult.append(insightNode('p',data.warning));
    const totals=data.actors.map(actor=>actor.total);
    for(const [title,rows] of [['共同厂商',data.makers],['共享番号前缀',data.prefixes]]){
     insightResult.append(insightNode('h3',title));
     if(!rows.length)insightResult.append(insightNode('p','当前资料暂无可核对的共同项'));
     for(const row of rows){
      const line=insightNode('div','');
      line.className='insight-stat';
      line.append(insightNode('strong',row.name),...row.counts.map((n,i)=>insightNode('span',(i===0?'第一位 ':'第二位 ')+share(n,totals[i]))));
      insightResult.append(line);
     }
    }
    insightResult.append(insightNode('h3','可确认的共同出演'));
    if(!data.shared_count)insightResult.append(insightNode('p','未发现可确认的共同作品。同厂商、同前缀记录单独统计。'));
    else{
     insightResult.append(insightNode('p','同一作品档案的已确认演员关联 · '+data.shared_count+' 部'+(data.shared_count>data.works.length?'，以下展示前 '+data.works.length+' 部':'')));
     const works=insightNode('ul','');
     for(const work of data.works){
      const row=insightNode('li',''),link=insightNode('a',work.code+' · '+work.title);
      link.href=work.detail;link.target='_blank';link.rel='noopener';
      row.append(link);works.append(row);
     }
     insightResult.append(works);
    }
    const edge=edges.find(item=>(item.a===left&&item.b===right)||(item.a===right&&item.b===left));
    insightResult.append(insightNode('h3','当前布局的依据'));
    const score=value=>Number(value||0).toFixed(3);
    insightResult.append(insightNode('p',edge?
     '当前关系边 · 共演 '+edge.shared+' 部 · 前缀相似度 '+score(edge.similarity)+' · 前缀关联 '+score(edge.prefix_affinity)+' · 厂牌关联 '+score(edge.label_affinity):
     '当前布局中，两人之间没有直接关系边。共同厂商和共享前缀仍可作为资料参考。'));
    insightResult.append(insightNode('p','前缀相似度综合稀有度加权的余弦相似度、加权重合度和前缀集合重合度。共演约束优先。厂商星域归属、年代引导、节点排斥和边界约束也会影响最终坐标，屏幕距离无法用来推断关系强度。'));
    for(const actor of data.actors){
     const star=stars.get(actor.id),home=star?.home,region=regions[home?.key];
     const details=insightNode('details','');
     details.append(insightNode('summary',actor.name+' · 星系位置'));
     const location=home?.kind==='free'?'企划自由星带':region?.name?region.name+(home.kind==='core'?' · 主星域':' · 边缘停泊'):'前缀或加权星团布局';
     details.append(insightNode('p',location+' · '+actor.total+' 部 · 厂商未确认 '+actor.unresolved+' 部'));
     if(home?.kind==='core')details.append(insightNode('p','主星域约束来自至少两部作品且占比达到 60%。'));
     for(const maker of actor.makers)details.append(insightNode('p',maker.name+' · '+share(maker.count,actor.total)+(maker.region?' · '+maker.region:'')+(maker.manual?' · 应用用户分组或命名':'') ));
     if(actor.prefixes.length)details.append(insightNode('p','主要前缀 · '+actor.prefixes.slice(0,5).map(([prefix,count])=>prefix+' '+share(count,actor.total)).join(' / ')));
     insightResult.append(details);
    }
   }catch(error){if(!pending.signal.aborted)insightResult.textContent=error.message;}
  }
  insightButton.onclick=()=>{
   if(!insights.hidden)return closeInsights(true);
   const names=[...stars.values()].sort((a,b)=>a.name.localeCompare(b.name,'zh-CN')||a.id-b.id);
   selectors.forEach(select=>select.replaceChildren(new Option('选择演员',''),...names.map(actor=>new Option(actor.name,actor.id))));
   if(model?.actor)selectors[0].value=model.actor.id;
   insights.hidden=false;
   insightButton.setAttribute('aria-expanded','true');
   selectors[0].focus();
   explainPair();
  };
  selectors.forEach(select=>select.onchange=explainPair);
  find('[data-insights-close]').onclick=()=>closeInsights(true);
  const portrait=find('.universe-portrait'),portraitImage=portrait.querySelector('img');
  portraitImage.onerror=()=>{portrait.hidden=true;};
  const radar=find('.universe-radar'),mini=radar.querySelector('canvas'),miniCtx=mini.getContext('2d');
  const windowBox=radar.querySelector('i'),form=find('form'),query=form.querySelector('input');
  const suggestions=find('.universe-suggestions'),years=find('[data-years]');
  const stars=new Map(),cache=new Map(),covers=new Map(),tilePool=new Map(),lastLayout=new Map();
  const camera={x:0,y:0,s:.1};
  const orbit={yaw:0,pitch:0};
  let centers=[],regions={};
  const expandedPacks=new Set();
  let hoverPack=null;
  const skyFrame={x:0,y:0,width:1400,height:1400};
  let source=null,model=null,year=null,selected=null,revision=0,frame=0,motion=0,aim=null;
  let width=1,height=1,pixel=1,drag=null,skipClick=false,hits=[],radarFrame=null,radarKey=null;
  let far=.03,exitAnimation=null,closing=false,magnet=null,magnetTimer=0,pointer=null;
  let edges=[],featuredEdges=new Set(),featuredSimilar=new Set(),adjacent=new Map(),edgeFade=new Map(),hoverActor=null,hoverYear=null,hoverAt=0,expandingAt=0,ambientTimer=0,layoutAt=0;
  let radarDrag=null;
  let rotation={yaw:null,pitch:null};
  let galleryRequest=null;
  const textMeasures=new Map();
  const regionFilter=find('[data-region-filter]');
  const parking='edge';
  const regionHue=key=>148+hash(key)%156;
  const hueText=(hue,light=77)=>`hsl(${hue} 62% ${light}%)`;
  function actorHue(actor){
   const region=actor.home?.key||actor.affiliation?.primary;
   return region?(region===FREE_REGION?260:regionHue(region)):null;
  }
  const matchesFilter=actor=>!regionFilter.value||actor.affiliation?.regions.some(region=>region.id===regionFilter.value);
  function setRegions(value){
   regions=value||{};
   const previous=regionFilter.value;
   const entries=Object.values(regions).sort((a,b)=>a.name.localeCompare(b.name));
   regionFilter.replaceChildren(new Option('全部星域',''),...entries.map(region=>new Option(region.name,region.id)));
   if(regions[previous])regionFilter.value=previous;
  }
  regionFilter.onchange=()=>{if(regions[regionFilter.value])goRegion(regions[regionFilter.value]);schedule();};

  function control(text,action){
   const button=document.createElement('button');button.type='button';button.className='btn-secondary';
   button.textContent=text;button.onclick=action;return button;
  }
  function stop(){cancelAnimationFrame(motion);motion=0;aim=null;}
  function schedule(){if(!frame&&!panel.hidden&&!document.hidden)frame=requestAnimationFrame(paint);}
  function ambient(){
   const level=space.dataset.level;
   if(hoverActor||hoverYear||level==='galaxy'||level==='universe'&&stars.size<220||edgeFade.size)schedule();
  }
  function syncVisibility(){
   clearInterval(ambientTimer);ambientTimer=0;
   if(panel.hidden||document.hidden){cancelAnimationFrame(frame);frame=0;return;}
   if(!reduced.matches)ambientTimer=setInterval(ambient,48);
   schedule();
  }
  document.addEventListener('visibilitychange',syncVisibility);
  reduced.addEventListener('change',syncVisibility);
  function message(text){status.textContent=text;}
  function project(position){
   return {x:width/2+(position.x-camera.x)*camera.s,y:height/2+(position.y-camera.y)*camera.s};
  }
  function unproject(point,target=camera){
   return {x:target.x+(point.x-width/2)/target.s,y:target.y+(point.y-height/2)/target.s};
  }
  function point(event){
   const rect=space.getBoundingClientRect();
   return {x:event.clientX-rect.left,y:event.clientY-rect.top};
  }
  function move(x,y,scale,duration=420,travel=false,anchor=null){
   stop();
   const target={x,y,s:clamp(scale,far*.56,MAX_ZOOM)};
   if(reduced.matches||!duration){Object.assign(camera,target);schedule();return;}
   const from={...camera},start=performance.now();aim=target;
   function tick(now){
    const t=Math.min(1,(now-start)/duration),ease=travel?smooth(0,1,t):1-(1-t)**3;
    camera.x=mix(from.x,x,ease);camera.y=mix(from.y,y,ease);
    const near=Math.exp(mix(Math.log(from.s),Math.log(target.s),ease));
    camera.s=travel?near*Math.exp(-1.46*Math.sin(Math.PI*t)**2):near;
    if(anchor){
     camera.x=anchor.world.x-(anchor.point.x-width/2)/camera.s;
     camera.y=anchor.world.y-(anchor.point.y-height/2)/camera.s;
    }
    schedule();
    if(t<1)motion=requestAnimationFrame(tick);else{motion=0;aim=null;}
   }
   motion=requestAnimationFrame(tick);
  }
  function size(){
   const rect=space.getBoundingClientRect();
   if(!rect.width||!rect.height)return;
   const nextPixel=Math.min(1.65,devicePixelRatio||1);
   width=rect.width;height=rect.height;pixel=nextPixel;
   const w=Math.round(width*pixel),h=Math.round(height*pixel);
   if(sky.width!==w)sky.width=w;
   if(sky.height!==h)sky.height=h;
   far=Math.min(.105,Math.min(width/skyFrame.width,height/skyFrame.height)*.92);
   radarKey=null;schedule();
  }
  async function register(rows,links=[],layoutKey=null,previous=null,regionEdges=[]){
   const current=revision;
   stars.clear();
   for(const actor of rows){
    const radius=2250*Math.sqrt(actor.id-1),theta=actor.id*golden;
    stars.set(actor.id,{...actor,home:placement(actor,parking),x:Math.cos(theta)*radius,y:Math.sin(theta)*radius,
     ...lastLayout.get(actor.id)});
   }
   if(source?.actor&&!stars.has(source.actor.id)){
    const actor=source.actor,theta=actor.id*golden,r=2250*Math.sqrt(actor.id-1);
    stars.set(actor.id,{...actor,x:Math.cos(theta)*r,y:Math.sin(theta)*r});
   }
   edges=links.filter(edge=>stars.has(edge.a)&&stars.has(edge.b)&&edge.a!==edge.b);
   featuredEdges=new Set(edges.filter(edge=>edge.shared).sort((a,b)=>b.shared-a.shared).slice(0,16));
   featuredSimilar=new Set(edges.filter(edge=>!edge.shared&&affinity(edge)>=.53).sort((a,b)=>affinity(b)-affinity(a)).slice(0,28));
   adjacent.clear();
   for(const edge of edges)for(const id of [edge.a,edge.b]){
    if(!adjacent.has(id))adjacent.set(id,[]);
    adjacent.get(id).push(edge);
   }
   for(const [id,links] of adjacent){
    links.sort((a,b)=>b.shared-a.shared||affinity(b)-affinity(a));
    adjacent.set(id,new Set(links.slice(0,12)));
   }
   const layout=window.CinemaUniverseLayout;
   const modelRows=[...stars.values()].sort((a,b)=>a.id-b.id),storageKey='cinema-universe-layout-3-'+parking;
   const options={regions,regionEdges,parking};
   const signature=layoutKey||JSON.stringify([5,parking,modelRows.map(a=>[a.id,a.prefix_weights,a.layout_weights,a.affiliation,a.active_year]),edges,regionEdges]);
   let positions,verified;
   try{
    const local=JSON.parse(localStorage.getItem(storageKey)||'null');
    const saved=previous?.key===signature?{...previous,signature}:local;
    if(previous?.key!==signature)for(const p of previous?.positions||[]){
     if(!lastLayout.has(p.id))lastLayout.set(p.id,p);
    }
    if(saved?.signature===signature&&saved.positions.length===stars.size&&saved.positions.every(p=>
      stars.has(p.id)&&[p.x,p.y,p.z].every(Number.isFinite))){
     positions=new Map(saved.positions.map(p=>[p.id,p]));
     centers=saved.centers||[];
    }
   }catch{}
   if(!positions){
    const computed=await solveInWorker(modelRows,edges,options,galleryRequest?.signal);
    if(current!==revision||panel.hidden)return;
    const solved=computed?.solved||layout.solve(modelRows,edges,options);
    verified=computed?.check;
    positions=solved.nodes;
    const named=c=>Boolean(regions[c.key]||c.key===FREE_REGION);
    centers=solved.centers.filter(c=>named(c)||c.count>1).sort((a,b)=>
     Number(b.key===FREE_REGION)-Number(a.key===FREE_REGION)||Number(named(b))-Number(named(a))||b.count-a.count).slice(0,128);
    const data={signature,positions:[...positions.values()],centers};
    if(signature.length<600000)try{localStorage.setItem(storageKey,JSON.stringify(data));}catch{}
    if(layoutKey&&positions.size<=5000)read('/universe/layout?parking='+parking,{method:'PUT',headers:{'Content-Type':'application/json'},
     body:JSON.stringify({key:layoutKey,positions:data.positions,centers})}).catch(()=>{});
   }
   const check=verified||layout.verify(positions,edges);
   space.dataset.neighborCheck=check.nearby+'/'+check.checked;
   for(const [id,coordinates] of positions)Object.assign(stars.get(id),coordinates);
   edgeFade.clear();
   layoutAt=!source?.actor&&lastLayout.size&&!reduced.matches?performance.now():0;
   for(const star of stars.values()){star.before=lastLayout.get(star.id);lastLayout.set(star.id,{x:star.x,y:star.y,z:star.z});}
   for(const id of lastLayout.keys())if(!stars.has(id))lastLayout.delete(id);
   let left=Infinity,right=-Infinity,top=Infinity,bottom=-Infinity;
   for(const star of stars.values()){
    left=Math.min(left,star.x);right=Math.max(right,star.x);top=Math.min(top,star.y);bottom=Math.max(bottom,star.y);
   }
   if(stars.size){
    Object.assign(skyFrame,{x:left-480,y:top-480,width:right-left+960,height:bottom-top+960});
   }else Object.assign(skyFrame,{x:-700,y:-700,width:1400,height:1400});
   size();
  }
  function whole(){
   if(closing)return;
   if(stars.size)revision++;
   orbit.yaw=orbit.pitch=0;radarKey=null;
   deselect();year=null;years.value='';years.disabled=true;
   portrait.hidden=true;
   message(stars.size+' 位已收录演员 · 滚轮缩放 · 双击探索演员 · 右键 / Alt 拖动旋转 · Shift 拖动框选');
   move(skyFrame.x+skyFrame.width/2,skyFrame.y+skyFrame.height/2,far,520);
  }
  function fitsGalaxy(travel=false){
   if(!model)return;
   years.disabled=!model.years.length;
   deselect();year=null;years.value='';
   const span=[...model.neighbors,...model.years];
   const halfWidth=Math.max(750,...span.map(node=>Math.abs(node.x-model.center.x)+(node.radius||0)));
   const halfHeight=Math.max(590,...span.map(node=>Math.abs(node.y-model.center.y)+(node.radius||0)));
   const fit=clamp(Math.min((width-110)/(2*halfWidth),(height-100)/(2*halfHeight)),.255,.68);
   move(model.center.x,model.center.y,fit,travel?880:580,travel);
  }
  function focusYear(group){
   if(!group)return;
   deselect();year=group;
   const focus=group.nodes.length?group:model.nodes.find(node=>node.group===group)||group;
   move(focus.x,focus.y,clamp(Math.min(width,height)/(group.radius*1.87+65),1.42,4.4),660);
   years.value=group.year;
  }
  async function payload(actor,seed){
   if(seed){
    const value=await relations(actor);
    return {works:seed,...value};
   }
   if(!cache.has(actor.id)){
    const filter=actor.id===source.actorId?source.filterItems:null;
    const request=Promise.all([read('/actors/'+actor.id+'/timeline',{signal:galleryRequest?.signal}),relations(actor)]).then(([data,links])=>({works:filter?filter(data.items):data.items,...links}));
    cache.set(actor.id,request);
    if(cache.size>12)cache.delete(cache.keys().next().value);
    request.then(data=>{if(data.missing&&cache.get(actor.id)===request)cache.delete(actor.id);},
     ()=>{if(cache.get(actor.id)===request)cache.delete(actor.id);});
   }
   return cache.get(actor.id);
  }
  async function relations(actor){
   try{return {links:(await read('/universe/'+actor.id+'/relations',{signal:galleryRequest?.signal})).shared||[],missing:false};}
   catch{return {links:[],missing:true};}
  }
  async function focusActor(actor,{at=null}={}){
   if(closing||!stars.has(actor.id))return;
   const current=++revision,seed=actor.id===source.actor?.id?source.items:null;
   message('正在读取 '+actor.name+' 的星系…');
   try{
    const data=await payload(actor,seed);
    if(current!==revision||panel.hidden)return;
    const travelling=!!model&&model.actor.id!==actor.id;
    orbit.yaw=orbit.pitch=0;
    const display=stars.get(actor.id);
    model=galaxy(display||actor,data.works,data.links,stars,edges);expandedPacks.clear();hoverPack=null;
    portrait.hidden=!display?.has_avatar;
    if(display?.has_avatar){
     portraitImage.alt=display.name+'的头像';
     portraitImage.src='/api/studio/actors/'+display.id+'/avatar?v='+encodeURIComponent(display.avatar_revision||'');
    }
    expandingAt=reduced.matches?0:performance.now();
    coverLayer.replaceChildren();covers.clear();tilePool.clear();hoverYear=null;
    year=null;deselect();radarKey=null;
    find('[data-fit]').disabled=false;
    years.replaceChildren(new Option('定位年份',''),...model.years.map(group=>new Option(group.year,group.year)));
    years.disabled=!model.years.length;
    const profile=display?.affiliation,leading=profile?.regions[0];
    const membership=leading?` · ${regions[leading.id]?.name||leading.id} ${leading.count}/${profile.total}${profile.primary?'':' · 跨星域'}`:' · 归属待确认';
    message(actor.name+' · '+data.works.length+' 部作品'+membership+(data.missing?' · 共演暂不可读取':''));
    {
     const target=model.nodes.find(node=>node.work.code===at);
     if(target&&!reduced.matches){
      const startScale=clamp(Math.min(width,height)/260,1.15,2.55);
      move(target.x,target.y,startScale,0);
     }
     fitsGalaxy(travelling);
    }
    schedule();
   }catch(error){
    if(current===revision&&!panel.hidden)message(error.message||'无法读取演员星系');
   }
  }

  function glow(x,y,radius,color){
   const gradient=ctx.createRadialGradient(x,y,0,x,y,radius);
   gradient.addColorStop(0,color);gradient.addColorStop(1,'transparent');
   ctx.fillStyle=gradient;ctx.fillRect(x-radius,y-radius,radius*2,radius*2);
  }
  function dot(x,y,radius,color){
   ctx.fillStyle=color;ctx.beginPath();ctx.arc(x,y,radius,0,TAU);ctx.fill();
  }
  function label(text,x,y,{large=false,color='#bcdcd8',plate=false}={}){
   ctx.font=(large?'600 14':'12')+'px "Segoe UI","Microsoft YaHei",sans-serif';
   ctx.textAlign='center';ctx.textBaseline='middle';
   if(plate){
    const key=ctx.font+'\0'+text;
    if(!textMeasures.has(key)){
     if(textMeasures.size>=2048)textMeasures.clear();
     textMeasures.set(key,ctx.measureText(text).width+17);
    }
    const w=textMeasures.get(key);
    ctx.fillStyle='#173839dd';ctx.beginPath();ctx.roundRect(x-w/2,y-11,w,22,5);ctx.fill();
   }
   ctx.fillStyle=color;ctx.fillText(text,x,y,180);
  }
  function visible(p,margin=32){return p.x>=-margin&&p.x<=width+margin&&p.y>=-margin&&p.y<=height+margin;}
  function starPoint(actor,position,linked=false,showName=true,lit=false){
   const p=project(position);
   if(!visible(p))return;
   const radius=lit?4:linked?3.4:actor.shelf?3:1.7;
   if(lit||linked||actor.shelf)glow(p.x,p.y,radius*4,lit?'#c3f8e998':'#9bcba86d');
   const primary=actor.home?.key||actor.affiliation?.primary,name=primary===FREE_REGION?'企划自由星带':regions[primary]?.name;
   const hue=actorHue(actor),color=hue===null?'#c9eee4':hueText(hue);
   dot(p.x,p.y,radius,color);
   if(showName){
    label(actor.name,p.x,p.y+radius+11,{plate:linked,color:linked?'#e5edcd':'#bfd8d9'});
    if(name&&(actor.id===hoverActor||actor.id===model?.actor.id||camera.s>far*1.6))label(name,p.x,p.y+radius+25,{color});
   }
   hits.push({kind:'actor',value:actor,...p,radius:17});
  }
  function bloom(position,progress){
   return {x:mix(model.center.x,position.x,progress),y:mix(model.center.y,position.y,progress)};
  }
  function markGroup(group,progress,now){
   const p=project(bloom(group,progress)),radius=Math.min(Math.max(width,height)*.62,
    Math.max(20,group.radius*camera.s*1.20)*mix(.35,1,progress));
   if(!visible(p,radius))return;
   const hovered=hoverYear===group;
   const active=year===group||hovered;
   const near=smooth(.78,3.0,camera.s);
   const shift=hovered&&!reduced.matches?smooth(0,330,now-hoverAt):0;
   const angle=Math.atan2(group.y-model.center.y,group.x-model.center.x);
   art.nebula(model.actor.id+hash(group.year)%41,p.x,p.y,radius*(1+shift*.24),reduced.matches?0:now,
    (active ? .60 : .34)*(1-near*.78),near,angle);
   if(camera.s<2.1&&visible(p)){
    dot(p.x,p.y,active?3.4:1.65,active?'#defbf3':'#adc4db');
    if(active)glow(p.x,p.y,18,'#90decc55');
    if(hovered)label(group.year+' · '+group.works.length+' 部',p.x,p.y-16,{plate:true,large:true});
    hits.push({kind:'year',value:group,...p,radius:Math.min(34,radius)});
   }
  }
  function driftPoint(actor,now){
   if(!layoutAt||!actor.before)return orbitPoint(actor);
   const t=smooth(0,620,now-layoutAt);
   return orbitPoint({x:mix(actor.before.x,actor.x,t),y:mix(actor.before.y,actor.y,t),z:mix(actor.before.z,actor.z,t)});
  }
  function orbitPoint(position){
   if(!orbit.yaw&&!orbit.pitch)return position;
   if(rotation.yaw!==orbit.yaw||rotation.pitch!==orbit.pitch){
    rotation={...orbit,cy:Math.cos(orbit.yaw),sy:Math.sin(orbit.yaw),cx:Math.cos(orbit.pitch),sx:Math.sin(orbit.pitch)};
   }
   const {cy,sy,cx,sx}=rotation;
   const z=(position.z||0)*cy-position.x*sy;
   return {x:position.x*cy+(position.z||0)*sy,y:position.y*cx-z*sx,z:position.y*sx+z*cx};
  }
  function drawEdge(a,b,edge,alpha,now,active){
   if(!alpha||distance(a,b)>Math.max(width,height)*1.65||(!visible(a,130)&&!visible(b,130)))return;
   const dx=b.x-a.x,dy=b.y-a.y,curve=(edge.a%2?1:-1)*.12;
   const cx=(a.x+b.x)/2-dy*curve,cy=(a.y+b.y)/2+dx*curve;
   const tint=edge.shared?'231,190,125':'114,211,195';
   if(edge.shared>=3&&(active||edge.shared>=7)){
    const spread=active?4:2;
    for(const direction of [-1,1]){
     ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.quadraticCurveTo(cx+spread*direction,cy-spread*direction,b.x,b.y);
     ctx.strokeStyle=`rgba(${tint},${alpha*.32})`;ctx.lineWidth=1.6;ctx.stroke();
    }
   }
   ctx.lineWidth=active?1.1:.65;
   ctx.strokeStyle='rgba('+tint+','+alpha+')';
   ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.quadraticCurveTo(cx,cy,b.x,b.y);ctx.stroke();
   if(reduced.matches||!edge.shared)return;
   const period=active?2800:8800;
   const phase=((now+(edge.a*3061+edge.b*1279)%period)%period)/1600;
   if(phase>1)return;
   const pulse=t=>{const s=1-t;return {x:s*s*a.x+2*s*t*cx+t*t*b.x,y:s*s*a.y+2*s*t*cy+t*t*b.y};};
   const brightness=Math.sin(phase*Math.PI)*(active ? .76 : .5);
   ctx.beginPath();
   for(let i=0;i<8;i++){
    const p=pulse(clamp(phase-(7-i)*.009,0,1));
    const waviness=i===0||i===7?0:Math.sin(i*2.1+now*.02)*1.1;
    if(i===0)ctx.moveTo(p.x,p.y);else ctx.lineTo(p.x+waviness,p.y-waviness);
   }
   ctx.lineWidth=active?3:2;
   ctx.strokeStyle='rgba(233,167,94,'+brightness*.3+')';ctx.stroke();
   ctx.lineWidth=.9;ctx.strokeStyle='rgba(255,240,209,'+brightness+')';ctx.stroke();
  }
  function workButton(node){
   const button=control('',event=>{
    if(skipClick){skipClick=false;return;}
    if(event.detail<2)choose(node);
   });button.className='universe-work';
   button.ondblclick=event=>{event.preventDefault();event.stopPropagation();choose(node,true);};
   button.dataset.code=node.work.code;button.dataset.shared=String(!!node.shared);button.dataset.playable=String(!!node.work.video);
   const pref=node.work.preference||{};
   const badges=[pref.favorite?'★':'',pref.watch_state==='want'?'◇':'',pref.watched_at||pref.watch_state==='watched'||node.work.video?.completed?'✓':'',Number(pref.rating)>=8?'◆':''].join(' ');
   button.setAttribute('aria-label',node.work.code+' '+node.work.title);
   button.title=[node.work.code,node.work.release_date,node.work.title,node.shared?node.actors.map(actor=>actor.name).join('、'):''].filter(Boolean).join(' · ');
   const image=new Image();image.alt='';image.decoding='async';image.draggable=false;
   const layer=document.createElement('span');layer.className='universe-artwork';
   if(badges){const badge=document.createElement('i');badge.className='universe-work-state';badge.textContent=badges;layer.append(badge);}
   image.onload=()=>{layer.classList.toggle('is-portrait',image.naturalHeight>image.naturalWidth);};
   image.addEventListener('error',()=>{
    if(image.dataset.quality==='large'){
     image.dataset.quality='cover';image.src=button.dataset.image;return;
    }
    image.hidden=true;
   });
   button.dataset.image='/api/works/'+encodeURIComponent(node.work.code)+'/image?local_only=true';
   layer.style.setProperty('--artwork',`url("${button.dataset.image}")`);
   const code=document.createElement('small');code.textContent=[node.work.code,node.work.release_date].filter(Boolean).join(' · ');
   const placeholder=document.createElement('b');placeholder.textContent=node.work.code;
   layer.append(placeholder,image,code);button.append(layer);
   image.dataset.quality='cover';image.src=button.dataset.image;
   return button;
  }
  function paint(now){
   frame=0;
   if(panel.hidden||document.hidden||!ctx)return;
   ctx.setTransform(pixel,0,0,pixel,0,0);ctx.clearRect(0,0,width,height);
   const wrap=(value,span)=>(value%span+span)%span;
   const artTime=reduced.matches?0:now;
   art.deepSky(width,height,camera.x+orbit.yaw*1150,camera.y+orbit.pitch*950,camera.s,artTime);
   const distanceFade=1-.53*smooth(.09,1.5,camera.s);
   for(const star of deepStars){
    const depth=star.depth*.006;
    const x=wrap(star.x*width-(camera.x+orbit.yaw*3300)*depth,width);
    const y=wrap(star.y*height-(camera.y+orbit.pitch*3300)*depth+Math.sin(Math.log1p(camera.s*22)+star.x*15)*star.depth*2,height);
    ctx.globalAlpha=star.light*distanceFade*(.89+.11*Math.sin(artTime/1650+star.x*40));
    dot(x,y,star.size,star.spread>0?'#acc9e4':'#c6d5ef');
   }
   ctx.globalAlpha=1;
   for(const star of dust){
    const depth=star.depth*.015;
    const drift=Math.sin(artTime*.00016+star.y*8)*star.depth*4;
    dot(wrap(star.x*width-camera.x*depth+drift,width),wrap(star.y*height-camera.y*depth,width),
     star.radius*(1+.12*Math.sin(star.x*30+artTime*.0009)),star.depth===1?'#c2dcec75':'#96b8d34f');
   }
   if(layoutAt&&now-layoutAt>=620)layoutAt=0;
   hits=[];
   const blend=model?smooth(.115,.31,camera.s)*(1-smooth(1420,2240,distance(camera,model.center))):0;
   const local=blend>0;
   const active=hoverActor||(local?model.actor.id:null);
   const related=new Set(active?[active]:[]);
   const hovered=!!hoverActor;
   const coverPhase=smooth(.94,1.75,camera.s);
   space.dataset.level=local?(camera.s>=1.16?'works':'galaxy'):'universe';
   const visibleCodes=new Set();
   const neighborhood=local?new Set([model.actor.id,...model.neighbors.map(node=>node.star.id)]):null;
   if(blend<1){
    ctx.globalAlpha=1-blend;
    if(camera.s<.16){
     const named=centers.filter(center=>regions[center.key]||center.key===FREE_REGION).slice(0,18);
     for(const center of named.length?named:centers.slice(0,10)){
      const p=project(orbitPoint(center)),radius=Math.min(270,center.radius*camera.s*.88);
      if(!visible(p,radius))continue;
      const glow=ctx.createRadialGradient(p.x,p.y,0,p.x,p.y,radius);
      const free=center.key===FREE_REGION,hue=free?260:regionHue(center.key);
      glow.addColorStop(0,`hsla(${hue},52%,64%,${regionFilter.value===center.key?.29:.16})`);glow.addColorStop(1,'transparent');
      ctx.fillStyle=glow;ctx.fillRect(p.x-radius,p.y-radius,2*radius,2*radius);
      if(radius>25&&(free||regions[center.key])){
       label(free?'企划自由星带':regions[center.key].name,p.x,p.y-12,{color:hueText(hue)});
       if(!free&&visible(p))hits.push({kind:'region',value:regions[center.key],x:p.x,y:p.y-12,radius:18});
      }
     }
    }
    const multi=stars.get(active),profile=multi?.affiliation;
    if(multi&&profile?.regions.length>1){
     const from=project(driftPoint(multi,now));
     for(const entry of profile.regions.slice(0,5)){
      if(entry.id===multi.home?.key)continue;
      const hub=centers.find(center=>center.key===entry.id);
      if(!hub)continue;
      const to=project(orbitPoint(hub));
      ctx.save();ctx.setLineDash([3,5]);ctx.strokeStyle=hueText(regionHue(entry.id));
      ctx.globalAlpha*=.19;ctx.beginPath();ctx.moveTo(from.x,from.y);ctx.lineTo(to.x,to.y);ctx.stroke();ctx.restore();
     }
    }
    const starsHere=[];
    for(const actor of stars.values()){
     if(neighborhood?.has(actor.id))continue;
     const anchor=driftPoint(actor,now),p=project(anchor);
     if(visible(p,Math.min(260,camera.s*850)))starsHere.push({actor,anchor,p});
    }
    if(starsHere.length){
     const viewCenter={x:width/2,y:height/2};
     const priority=starsHere.map(obj=>({obj,rank:distance(obj.p,viewCenter)-(obj.actor.id===active?1200:0)-(obj.actor.shelf?110:0)}));
     priority.sort((a,b)=>a.rank-b.rank);
     const footprint=clamp(Math.sqrt(width*height/Math.max(1,starsHere.length))*.20,19,44);
     const field=new Map();
     for(const {obj:{actor,p,anchor}} of priority.slice(0,92)){
      const slot=Math.floor(p.x/32)+':'+Math.floor(p.y/32),hits=field.get(slot)||0;
      if(hits>=2&&actor.id!==active)continue;
      field.set(slot,hits+1);
      const radius=Math.min(760,Math.max(footprint,camera.s*955))*(.85+Math.min(.31,Math.log1p(actor.work_count||0)*.047));
      const depth=clamp(.91+(anchor.z||0)/65000,.77,1);
      const opacity=(hovered&&actor.id!==active ? .54 : .96)*(hits ? .70 : 1)*depth*(matchesFilter(actor)?1:.25);
      art.galaxy(actor.id,p.x,p.y,Math.max(16,radius),artTime,opacity,radius>140,actorHue(actor));
     }
    }
    let lines=0,similarLines=0;
    for(const edge of edges){
     if(neighborhood?.has(edge.a)&&neighborhood?.has(edge.b))continue;
     const hot=adjacent.get(active)?.has(edge);
     if(!edge.shared){
      if(!hot&&(!featuredSimilar.has(edge)||similarLines>=24))continue;
      const a=project(driftPoint(stars.get(edge.a),now)),b=project(driftPoint(stars.get(edge.b),now));
      if(!visible(a,90)&&!visible(b,90))continue;
      const gleam=reduced.matches?1:.65+.35*Math.sin(now/1500+(edge.a+edge.b)*.73)**2;
      drawEdge(a,b,edge,(hot ? .28 : .095+affinity(edge)*.105)*gleam,now,false);
      if(hot){related.add(edge.a);related.add(edge.b);}
      similarLines++;
      continue;
     }
     if(hot){related.add(edge.a);related.add(edge.b);}
     if(!hot&&(!featuredEdges.has(edge)||lines>=15)&&!edgeFade.has(edge))continue;
     const a=project(driftPoint(stars.get(edge.a),now)),b=project(driftPoint(stars.get(edge.b),now));
     if(!visible(a,130)&&!visible(b,130))continue;
     const resting=featuredEdges.has(edge) ? .20 : 0;
     const delay=(edge.b*37+edge.a*13)%260;
     const reveal=hovered&&!reduced.matches?smooth(delay,delay+270,now-hoverAt):1;
     const target=hot ? mix(resting,.67,reveal) : hovered ? .045 : resting;
     const previous=edgeFade.get(edge)??resting;
     const alpha=reduced.matches?target:mix(previous,target,.34);
     if(hot||Math.abs(alpha-target)>.012)edgeFade.set(edge,alpha);else edgeFade.delete(edge);
     drawEdge(a,b,edge,alpha,now,hot);
     lines++;
    }
    const cell=Math.max(4,56/camera.s),occupied=new Set();
    let labels=0;
    for(const {actor,anchor,p} of starsHere){
     if(!visible(p))continue;
     const key=Math.floor(actor.x/cell)+':'+Math.floor(actor.y/cell);
     const showName=labels<39&&(!occupied.has(key)||actor.shelf);
     if(showName){labels++;occupied.add(key);}
     ctx.globalAlpha=(1-blend)*(hovered&&!related.has(actor.id) ? .43 : 1)*(matchesFilter(actor)?1:.35);
     starPoint(actor,anchor,false,showName||actor.id===hoverActor,related.has(actor.id));
    }
   }
   if(local){
    if(blend>=1)edgeFade.clear();
    const progress=expandingAt?smooth(0,830,now-expandingAt):1;
    if(progress>=1)expandingAt=0;
    ctx.globalAlpha=blend*mix(.18,1,progress);
    const center=project(model.center);
    const opacity=(1-smooth(.85,2.55,camera.s))*(hoverActor===model.actor.id?1:.91);
    const radius=Math.min(1600,camera.s*995);
    if(visible(center,radius)){
     art.galaxy(model.actor.id,center.x,center.y,radius,artTime,opacity*(.94+.06*Math.sin(artTime*.0009)),true,actorHue(model.actor));
     const flare=Math.min(78,radius*.13);
     if(opacity>.16)glow(center.x,center.y,flare*(1+.08*Math.sin(artTime/2100)),'#abf4e637');
    }
    for(const neighbor of model.neighbors){
     const point=project(bloom(neighbor,progress)),r=Math.min(radius*.68,650);
     if(visible(point,r))art.galaxy(neighbor.star.id,point.x,point.y,r,artTime,opacity*(neighbor.star.id===hoverActor ? .78 : .47),r>205,actorHue(neighbor.star));
    }
    const localStars=new Map([[model.actor.id,model.center],...model.neighbors.map(node=>[node.star.id,node])]);
    const rootLinks=adjacent.get(model.actor.id)||new Set();
    const links=new Set([...rootLinks,...(adjacent.get(hoverActor)||[])]);
    for(const edge of links){
     const a=localStars.get(edge.a),b=localStars.get(edge.b);
     const highlighted=hoverActor===edge.a||hoverActor===edge.b;
     const delay=(edge.a*13+edge.b*37)%230;
     const base=rootLinks.has(edge) ? (edge.shared ? .25 : .103+affinity(edge)*.082) : 0;
     const reveal=reduced.matches?1:smooth(delay,delay+290,now-hoverAt);
     if(a&&b)drawEdge(project(bloom(a,progress)),project(bloom(b,progress)),edge,
      highlighted?mix(base,edge.shared ? .64 : .32,reveal):base,now,highlighted);
    }
    starPoint(model.actor,model.center,true);
    for(const group of model.years)markGroup(group,progress,now);
    for(const node of model.neighbors)starPoint(node.star,bloom(node,progress),true,true,node.star.id===hoverActor);
    for(const region of model.regions){
     const p=project(bloom(region,progress)),radius=Math.min(100,28+Math.sqrt(region.nodes.length)*8);
     if(!visible(p,radius))continue;
     art.nebula(model.actor.id+2,p.x,p.y,radius*1.6,artTime,.48*(1-coverPhase*.78),coverPhase,-.32);
     if(coverPhase<.72){ctx.strokeStyle='#e7bf703b';ctx.lineWidth=.85;ctx.beginPath();ctx.ellipse(p.x,p.y,radius*.7,radius*.34,-.32,0,TAU);ctx.stroke();}
     if(camera.s<.91){
      dot(p.x,p.y,5,'#ffe1a2');
      label('共演 · '+region.nodes.length,p.x,p.y+18,{plate:true,color:'#efd7a2'});
      hits.push({kind:'joint',value:region,...p,radius:25});
     }
    }
    const visibleNodes=[],workDots=new Set();
    const openPack=pack=>pack.nodes.length<2||pack===hoverPack||expandedPacks.has(pack.key)||camera.s>=1.45||selected?.pack===pack;
    for(const pack of model.packs){
     if(camera.s<.60||camera.s>=1.45)continue;
     const p=project(bloom(pack,progress));if(!visible(p,25))continue;
     if(!openPack(pack)){dot(p.x,p.y,4,'#8fd7d1');label(String(pack.nodes.length),p.x,p.y+13,{color:'#b4e1dc'});}
     hits.push({kind:'pack',value:pack,...p,radius:17});
    }
    for(const node of model.nodes){
     if(node.shared&&camera.s<.72)continue;
     if(node.pack&&camera.s>=.60&&!openPack(node.pack))continue;
     const p=project(bloom(node,progress));
     if(!visible(p,Math.min(Math.max(width,height)*.45,Math.max(45,camera.s*34))))continue;
     if(node===selected)glow(p.x,p.y,clamp(camera.s*42,60,220),'#8bf0d04a');
     const related=selected&&(node.pack&&node.pack===selected.pack||node.work.series?.some(value=>selected.work.series?.includes(value))||node.shared&&selected.shared&&node.actors.slice(1).some(actor=>selected.actors.slice(1).some(other=>actor.id===other.id)));
     const highlight=node===selected||related||pointer&&distance(p,pointer)<92;
     const depth=selected&&node!==selected&&!related ? .43 : year&&year!==node.group&&!node.shared ? .4 : 1;
     const separation=magnet?distance(node,magnet):Infinity;
     if(magnet&&!reduced.matches&&separation<magnet.radius){
      const offset=14*(1-separation/magnet.radius), divisor=separation||1;
      p.x+=(node.x-magnet.x)/divisor*offset;p.y+=(node.y-magnet.y)/divisor*offset;
     }
     if(coverPhase>.005||node===selected&&camera.s>.72)visibleNodes.push({node,p,highlight,depth,
      rank:node===selected?-1:distance(p,{x:width/2,y:height/2})});
     if(coverPhase<.98){
      const cell=camera.s<.62?7:4,key=Math.floor(p.x/cell)+':'+Math.floor(p.y/cell);
      if(node.shared||!workDots.has(key)){
       workDots.add(key);
       const previous=ctx.globalAlpha;
       const glint=node.signature%9;
       ctx.globalAlpha*=(1-coverPhase)*depth*(highlight?1:.44+glint*.058);
       dot(p.x,p.y,node.shared?3.3:highlight?2.4:1+glint*.085,node.shared?'#f6d292':highlight?'#e2f7ee':node.work.video?'#a6ddbe':'#b4ccd5');
       ctx.globalAlpha=previous;
      }
      if(camera.s>=.70&&coverPhase<.25)hits.push({kind:'work',value:node,...p,radius:Math.max(8,4*camera.s)});
     }
    }
    visibleNodes.sort((a,b)=>a.rank-b.rank);
    const maxScale=Math.min(width*.87/TILE_WIDTH,height*.80/TILE_HEIGHT);
    const occupied=[];
    for(const {node,p,highlight,depth,rank} of visibleNodes.slice(0,180)){
     const selectedCard=node===selected, facing=selectedCard||highlight||rank<24||camera.s>3;
     const scale=clamp(camera.s*.218,.16,maxScale);
     const extentX=TILE_WIDTH*scale*.64,extentY=TILE_HEIGHT*scale*.68;
     if(visibleCodes.size>=96||!selectedCard&&occupied.some(other=>Math.abs(p.x-other.x)<extentX&&Math.abs(p.y-other.y)<extentY))continue;
     occupied.push(p);
     const tile=covers.get(node.work.code)||tilePool.get(node.work.code)||workButton(node);
     if(!tile.isConnected){coverLayer.append(tile);covers.set(node.work.code,tile);tilePool.delete(node.work.code);}
     visibleCodes.add(node.work.code);
     tile.style.transform=`translate3d(${p.x}px,${p.y}px,0) translate(-50%,-50%) scale(${scale})`;
     const visibility=selectedCard?Math.max(coverPhase,smooth(.72,1.23,camera.s)):coverPhase;
     const edge=selectedCard?1:smooth(-45,26,Math.min(p.x,p.y,width-p.x,height-p.y));
     tile.style.opacity=String(blend*visibility*progress*depth*edge*(highlight?1:.86));
     const rotation=node.tilt??(node.signature%13)-6;
     tile.style.setProperty('--tilt-y',facing?'0deg':rotation*2+'deg');
     tile.style.setProperty('--tilt-x',facing?'0deg':Math.sign(rotation)*6+'deg');
     tile.style.setProperty('--caption-font',Math.min(12,15/scale)+'px');
     tile.style.zIndex=String(facing?8:Math.max(0,5-Math.floor(rank/140)));
     tile.setAttribute('aria-pressed',String(selectedCard));
     tile.dataset.detail=String(scale>=.72||selectedCard);
     if((scale>=.9&&rank<Math.min(width,height)*.42||selectedCard&&scale>=.64)&&
       tile.querySelector('img').dataset.quality==='cover'&&!tile.dataset.hd){
      const image=tile.querySelector('img');tile.dataset.hd='1';
      image.hidden=false;image.dataset.quality='large';image.src=tile.dataset.image+'&kind=large';
     }
    }
   }
   ctx.globalAlpha=1;
   for(const [code,tile] of covers)if(!visibleCodes.has(code)){tile.remove();covers.delete(code);tilePool.set(code,tile);}
   while(tilePool.size>120)tilePool.delete(tilePool.keys().next().value);
   paintRadar(local);
   if(!reduced.matches&&(expandingAt||motion||layoutAt))schedule();
  }

  function paintRadar(local){
   if(!miniCtx)return;
   const key=local?model.actor.id:'all';
   if(key!==radarKey){
    radarKey=key;
    radarFrame=local?{x:model.center.x-1250,y:model.center.y-1250,width:2500,height:2500}:skyFrame;
    miniCtx.clearRect(0,0,mini.width,mini.height);
    const mark=(p,size,color)=>{
     miniCtx.fillStyle=color;
     miniCtx.fillRect((p.x-radarFrame.x)/radarFrame.width*mini.width,(p.y-radarFrame.y)/radarFrame.height*mini.height,size,size);
    };
    if(local){
     mark(model.center,4,'#d8f1df');
     for(const group of model.years)mark(group,4,'#9cddc2');
     for(const region of model.regions)mark(region,3,'#e9c084');
     for(const neighbor of model.neighbors)mark(neighbor,3,'#b7cfc0');
    }else{
     for(const actor of stars.values())mark(orbitPoint(actor),actor.shelf?3:1.7,actor.shelf?'#d4f2bf':'#89bdb3');
     for(const center of centers.filter(center=>regions[center.key]).slice(0,18))mark(orbitPoint(center),3,'#86dbea');
    }
   }
   const corner=unproject({x:0,y:0}),end=unproject({x:width,y:height});
   const left=clamp((corner.x-radarFrame.x)/radarFrame.width,0,1),top=clamp((corner.y-radarFrame.y)/radarFrame.height,0,1);
   const right=clamp((end.x-radarFrame.x)/radarFrame.width,0,1),bottom=clamp((end.y-radarFrame.y)/radarFrame.height,0,1);
   Object.assign(windowBox.style,{left:left*100+'%',top:top*100+'%',width:Math.max(0,right-left)*100+'%',height:Math.max(0,bottom-top)*100+'%'});
  }
  function hit(p){
   const order={work:0,joint:1,actor:2,pack:3,year:4,region:5};
   return hits.filter(item=>distance(p,item)<=item.radius)
    .sort((a,b)=>order[a.kind]-order[b.kind]||distance(p,a)-distance(p,b))[0];
  }
  function deselect(){selected=null;info.hidden=true;schedule();}
  function choose(node,inspect=false){
   if(closing)return;
   if(inspect){
    const viewScale=Math.min(width*.74/TILE_WIDTH,height*.67/TILE_HEIGHT)/.218;
    if(selected!==node)choose(node);
    move(node.x,node.y,Math.max(camera.s,viewScale),540);return;
   }
   if(selected===node)return;
   selected=node;
   info.replaceChildren();
   const heading=document.createElement('strong');heading.textContent=node.work.code+' · '+node.work.title;
   const notes=document.createElement('p');
   notes.textContent=[node.work.release_date,node.work.video?'可播放':'暂无视频',
    node.actors.length>1?node.actors.map(actor=>actor.name).join('、'):''].filter(Boolean).join(' · ');
   const actions=document.createElement('div');
   actions.append(control('定位到时间轴',()=>locate(model.actor,node.work)));
   const details=document.createElement('a');details.textContent='查看作品档案';details.href='/works/'+encodeURIComponent(node.work.code);
   actions.append(details,control('聚焦作品',()=>choose(node,true)));info.append(heading,notes,actions);
   if(node.actors.length>1){
    for(const other of node.actors.slice(1)){
     const star=stars.get(other.id);
     if(star)actions.append(control(other.name+' 的时间轴',()=>locate(star,node.work)));
    }
   }
   info.hidden=false;
   // Leave the first click in place so a double-click can land on the same cover.
   if(camera.s<1.16)move(node.x,node.y,1.44,300);
   schedule();
  }
  function locate(actor,work){close({actor,work});}
  function stepBack(){
   if(selected){deselect();return;}
   if(model&&camera.s>=1.16){fitsGalaxy();return;}
   if(model&&camera.s>=.115){whole();return;}
   close();
  }
  function zoomAt(p,factor){
   const target=aim||camera,world=unproject(p,target);
   const s=clamp(target.s*factor,far*.56,MAX_ZOOM);
   move(world.x-(p.x-width/2)/s,world.y-(p.y-height/2)/s,s,220,false,{world,point:p});
  }
  space.addEventListener('wheel',event=>{
   if(event.ctrlKey||closing||event.target.closest('.universe-insights'))return;
   event.preventDefault();
   zoomAt(point(event),Math.exp(-clamp(event.deltaY*(event.deltaMode===1?16:1),-210,210)*.0032));
  },{passive:false});
  space.addEventListener('pointerdown',event=>{
   if(![0,2].includes(event.button)||event.target.closest('button,a,.universe-info,.universe-radar,.universe-insights'))return;
   stop();skipClick=false;drag={pointer:event.pointerId,start:point(event),x:camera.x,y:camera.y,box:event.shiftKey,
    rotate:event.button===2||event.altKey&&!event.shiftKey,yaw:orbit.yaw,pitch:orbit.pitch,moved:false};
   if(drag.rotate)drag.box=false;
  });
  space.addEventListener('pointermove',event=>{
   if(!drag&&event.target.closest('.universe-insights'))return;
   pointer=point(event);
   if(!drag||drag.pointer!==event.pointerId||!event.buttons){
    const found=hit(pointer),value=found?.value;
    const actor=found?.kind==='actor'?value.id:null,group=found?.kind==='year'?value:null;
    if(actor!==hoverActor||group!==hoverYear)hoverAt=performance.now();
    hoverActor=actor;hoverYear=group;hoverPack=found?.kind==='pack'?value:null;
    hover.hidden=!value;
    if(found?.kind==='work')hover.textContent=[value.work.code,value.work.title,value.shared?value.actors.map(actor=>actor.name).join('、'):''].filter(Boolean).join(' · ');
    else if(found?.kind==='actor'){
     const profile=stars.get(value.id)?.affiliation;
     const leading=profile?.regions[0];
     const text=leading?`${regions[leading.id]?.name||leading.id} ${leading.count}/${profile.total}${profile.primary?'':' · 跨星域'}`:'归属待确认';
     hover.textContent=`${value.name} · ${text}`;
    }
    else if(found?.kind==='joint')hover.textContent='共演交汇 · '+value.nodes.length+' 部作品';
    else if(found?.kind==='pack')hover.textContent=value.series+' · '+value.nodes.length+' 部作品';
    else if(found?.kind==='year')hover.textContent=value.year+' · '+value.works.length+' 部作品';
    else if(found?.kind==='region')hover.textContent=value.name+' · 星域';
    schedule();return;
   }
   const dx=pointer.x-drag.start.x,dy=pointer.y-drag.start.y;
   if(!drag.moved&&Math.hypot(dx,dy)<5)return;
   if(!drag.moved){drag.moved=true;space.setPointerCapture(event.pointerId);space.classList.add('is-dragging');}
   if(drag.box){
    box.hidden=false;
    Object.assign(box.style,{left:Math.min(pointer.x,drag.start.x)+'px',top:Math.min(pointer.y,drag.start.y)+'px',
     width:Math.abs(dx)+'px',height:Math.abs(dy)+'px'});
   }else if(drag.rotate){
    orbit.yaw=drag.yaw+dx*.008;orbit.pitch=clamp(drag.pitch+dy*.008,-1.22,1.22);radarKey=null;schedule();
   }else move(drag.x-dx/camera.s,drag.y-dy/camera.s,camera.s,0);
  });
  function release(event){
   if(!drag||drag.pointer!==event.pointerId)return;
   const start=drag;drag=null;box.hidden=true;skipClick=start.moved;space.classList.remove('is-dragging');
   if(!start.box||!start.moved||event.type!=='pointerup')return;
   const end=point(event),w=Math.abs(end.x-start.start.x),h=Math.abs(end.y-start.start.y);
   if(w<12||h<12)return;
   const target=unproject({x:(end.x+start.start.x)/2,y:(end.y+start.start.y)/2});
   magnet={...target,radius:Math.max(w,h)/camera.s};clearTimeout(magnetTimer);
   magnetTimer=setTimeout(()=>{magnet=null;schedule();},1050);
   move(target.x,target.y,camera.s*Math.min((width-70)/w,(height-70)/h),415);
  }
  for(const event of ['pointerup','pointercancel','lostpointercapture'])space.addEventListener(event,release);
  space.addEventListener('contextmenu',event=>{if(!event.target.closest('a,button,.universe-info'))event.preventDefault();});
  space.addEventListener('pointerleave',()=>{pointer=null;hoverActor=null;hoverYear=null;hoverPack=null;hover.hidden=true;schedule();});
  space.addEventListener('click',event=>{
   if(event.target.closest('button,a,.universe-info,.universe-insights'))return;
   if(skipClick){skipClick=false;return;}
   const found=hit(point(event));
   if(!found)return;
   if(found.kind==='actor'){
    const actor=stars.get(found.value.id)||found.value,profile=actor.affiliation;
    const heading=document.createElement('strong');heading.textContent=`${actor.name} · ${actor.work_count} 部作品`;
    const list=document.createElement('div');list.className='universe-actor-affiliations';
    for(const entry of profile?.regions||[]){
     const region=regions[entry.id];if(!region)continue;
     const button=control(`${region.name} · ${entry.count}/${profile.total}${entry.id===actor.home?.key&&actor.home.kind==='core'?' · 主归属':''}`,()=>goRegion(region));
     button.style.setProperty('--affiliation-color',`hsl(${regionHue(entry.id)},59%,71%)`);list.append(button);
    }
    if(profile?.unmatched||!list.children.length){
     const unclear=document.createElement('small');unclear.textContent=profile?.unmatched?`${profile.unmatched} 部作品的厂商归属待确认`:'暂无已确认星域';list.append(unclear);
    }
    if(actor.home?.kind!=='core'&&actor.home){
     const note=document.createElement('small');
     note.textContent=actor.home.kind==='free'?'停泊于企划自由星带':'停泊于 '+(regions[actor.home.key]?.name||actor.home.key)+' 边缘';
     list.append(note);
    }
    if(actor.active_year){
     const note=document.createElement('small');note.textContent='作品中位发行年 '+actor.active_year;list.append(note);
    }
    info.replaceChildren(heading,list,control('探索星系',()=>focusActor(actor)));
    info.hidden=false;
   }
   else if(found.kind==='region')goRegion(found.value);
   else if(found.kind==='year'){if(year===found.value)fitsGalaxy();else focusYear(found.value);}
   else if(found.kind==='pack'){
    const pack=found.value;
    if(expandedPacks.has(pack.key))expandedPacks.delete(pack.key);else expandedPacks.add(pack.key);
    schedule();
   }
   else if(found.kind==='work')choose(found.value);
   else move(found.value.x,found.value.y,1.45,420);
  });
  space.addEventListener('dblclick',event=>{
   if(event.target.closest('button,a,.universe-info,.universe-insights'))return;
   const found=hit(point(event));
   if(found?.kind==='work')choose(found.value,true);
   if(found?.kind==='actor')focusActor(found.value);
  });
  space.addEventListener('keydown',event=>{
   if(event.target.closest('button,a,.universe-insights'))return;
   const arrows={ArrowLeft:[-90,0],ArrowRight:[90,0],ArrowUp:[0,-90],ArrowDown:[0,90]};
   if(arrows[event.key]){
    const [x,y]=arrows[event.key];move(camera.x+x/camera.s,camera.y+y/camera.s,camera.s,220);
   }else if(['+','=','-'].includes(event.key))zoomAt({x:width/2,y:height/2},event.key==='-'?.72:1.38);
   else return;
   event.preventDefault();
  });
  radar.onclick=event=>{
   if(radarDrag?.moved){radarDrag=null;return;}
   if(!radarFrame)return;
   const rect=mini.getBoundingClientRect(),u=event.detail?clamp((event.clientX-rect.left)/rect.width,0,1):.5;
   const v=event.detail?clamp((event.clientY-rect.top)/rect.height,0,1):.5;
   move(radarFrame.x+u*radarFrame.width,radarFrame.y+v*radarFrame.height,Math.max(camera.s,radarKey==='all'?far*1.85:.35),350);
  };
  radar.addEventListener('pointerdown',event=>{
   if(event.button===0&&radarFrame)radarDrag={id:event.pointerId,x:event.clientX,y:event.clientY,
    camera:{...camera},frame:{...radarFrame},bounds:mini.getBoundingClientRect(),moved:false};
  });
  radar.addEventListener('pointermove',event=>{
   const start=radarDrag;
   if(!start||start.id!==event.pointerId||!event.buttons)return;
   const dx=event.clientX-start.x,dy=event.clientY-start.y;
   if(!start.moved&&Math.hypot(dx,dy)<4)return;
   if(!start.moved){start.moved=true;radar.setPointerCapture(event.pointerId);}
   move(start.camera.x+dx*start.frame.width/start.bounds.width,
    start.camera.y+dy*start.frame.height/start.bounds.height,start.camera.s,0);
  });
  radar.addEventListener('pointercancel',()=>{radarDrag=null;});
  const matches=()=>{
   const token=query.value.trim().normalize('NFKC').toLowerCase();
   const includes=name=>name.normalize('NFKC').toLowerCase().includes(token);
   const actors=[...stars.values()].filter(actor=>[actor.name,...(actor.aliases||[])].some(includes)).slice(0,10);
   const named=Object.values(regions).filter(region=>[region.name,...region.members.flatMap(row=>[row.name,row.name_en].filter(Boolean))].some(includes)).slice(0,6);
   return named.map(region=>({region,name:region.name})).concat(actors).slice(0,12);
  };
  function searchTo(item){
   suggestions.hidden=true;query.value=item.name;space.focus({preventScroll:true});
   if(!item.region){focusActor(item);return;}
   goRegion(item.region);
  }
  function goRegion(region){
   const key=region.id;
   const center=centers.find(entry=>entry.key===key)||[...stars.values()].find(actor=>actor.layout_weights?.some(([id])=>id.startsWith(key+'/')));
   if(!center)return;
   regionFilter.value=key;
   whole();
   const target=orbitPoint(center);
   move(target.x,target.y,Math.min(.145,Math.max(far*1.4,Math.min(width,height)/6400)),610);
   message(region.members.length>1?`${region.name} · ${region.members.length} 家厂商`:region.name);
   const title=document.createElement('strong');title.textContent=region.name;
   const count=document.createElement('small');count.textContent=(region.local_actor_count||0)+' 位入库演员';
   info.replaceChildren(title,count);
   if(onCurate){
    const apply=control('设为展厅阵容',async()=>{
     apply.disabled=true;
     try{
      if(await onCurate(region)&&!panel.hidden)close(null,false,onStage);
     }catch(error){message(error.message);}
     finally{apply.disabled=false;}
    });
    apply.title='替换当前展厅阵容，并返回舞台';
    info.append(apply);
   }
   info.hidden=false;
  }
  query.oninput=()=>{
   const results=query.value.trim()?matches():[];
   suggestions.replaceChildren(...results.map(item=>control(item.name+(item.region?' · 星域':''),()=>searchTo(item))));
   suggestions.hidden=!results.length;
  };
  form.onsubmit=event=>{
   event.preventDefault();
   const target=query.value.trim()&&matches()[0];if(target)searchTo(target);else message('没有匹配的演员或星域');
  };
  find('[data-exit]').onclick=()=>close();
  find('[data-back]').onclick=stepBack;
  find('[data-all]').onclick=whole;
  find('[data-fit]').onclick=()=>fitsGalaxy();
  years.onchange=()=>{focusYear(model?.years.find(group=>group.year===years.value));};
  const resize=new ResizeObserver(size);resize.observe(space);
  document.addEventListener('keydown',event=>{
   if(panel.hidden||event.key!=='Escape')return;
   event.preventDefault();event.stopImmediatePropagation();
   if(!insights.hidden){closeInsights(true);return;}
   if(!suggestions.hidden){suggestions.hidden=true;return;}
   stepBack();
  },true);

  async function open(options){
   if(!panel.hidden)return;
   source=options;model=null;year=null;selected=null;closing=false;
   insightButton.disabled=true;
   closeInsights();
   cache.clear();stars.clear();edges=[];featuredEdges.clear();featuredSimilar.clear();adjacent.clear();query.value='';suggestions.hidden=true;info.hidden=true;portrait.hidden=true;
   find('[data-fit]').disabled=true;years.disabled=true;years.replaceChildren(new Option('定位年份',''));
   find('[data-exit]').textContent=options.exitLabel||(options.actor?'返回时间轴':'返回电影馆');
   options.background.inert=true;
   panel.hidden=false;document.body.classList.add('universe-open');
   galleryRequest=new AbortController();
   syncVisibility();
   space.focus({preventScroll:true});size();
   if(!reduced.matches)panel.animate([{opacity:0,scale:1.025},{opacity:1,scale:1}],{duration:270,easing:'ease-out'});
   const current=++revision;
   message('正在读取演员资料库…');
   try{
    const data=await read('/universe?parking='+parking,{signal:galleryRequest.signal});
    if(current!==revision||panel.hidden)return;
    setRegions(data.regions);
    await register(data.actors,data.edges,data.layout_key,data.layout,data.region_edges);
    if(current!==revision||panel.hidden)return;
    insightButton.disabled=stars.size<2;
    if(options.region&&regions[options.region])goRegion(regions[options.region]);
    else if(options.actorId&&stars.has(options.actorId))await focusActor(stars.get(options.actorId),{at:options.focused});
    else if(options.focusActor&&stars.has(options.focusActor.id))await focusActor(stars.get(options.focusActor.id),{at:options.focused});
    else if(options.actor)await focusActor(options.actor,{at:options.focused});
    else{
     move(skyFrame.x+skyFrame.width/2,skyFrame.y+skyFrame.height/2,far,0);
     message(data.region_warning||stars.size+' 位已收录演员 · 滚轮缩放 · 双击探索演员 · 右键 / Alt 拖动旋转 · Shift 拖动框选');
    }
   }catch(error){
    if(current===revision&&!panel.hidden)message(error.message||'无法读取演员资料库');
   }
  }
  function close(target=null,instant=false,after=null){
   if(panel.hidden||closing&&!instant)return false;
   closing=true;revision++;
   const saved=source;
   const commit=()=>{
    if(source!==saved||panel.hidden)return;
    stop();exitAnimation?.cancel();exitAnimation=null;
    closeInsights();
    galleryRequest?.abort();galleryRequest=null;
    radarDrag=null;
    edgeFade.clear();hoverActor=null;hoverYear=null;expandingAt=0;
    clearTimeout(magnetTimer);magnet=pointer=null;drag=null;skipClick=false;box.hidden=true;hover.hidden=true;
    panel.hidden=true;panel.inert=false;closing=false;source=null;space.classList.remove('is-dragging');
    syncVisibility();
    coverLayer.replaceChildren();covers.clear();tilePool.clear();radarKey=null;
    cache.clear();stars.clear();adjacent.clear();edges=[];featuredEdges.clear();featuredSimilar.clear();
    model=null;year=null;selected=null;hits=[];centers=[];regions={};
    portraitImage.removeAttribute('src');
    saved.background.inert=false;document.body.classList.remove('universe-open');
    if(after)after();
    else saved.onExit(target,instant);
   };
   if(instant||reduced.matches){commit();return true;}
   panel.inert=true;
   if(target&&selected)move(selected.x,selected.y,Math.max(camera.s*1.38,2.3),300);
   exitAnimation=panel.animate([{opacity:1},{opacity:.96,offset:.28},{opacity:0}],{duration:320,fill:'forwards'});
   exitAnimation.finished.then(commit,()=>{});
   return true;
  }
  return {open,close,isOpen:()=>!panel.hidden,preference(code,value){
   const apply=works=>{
    for(const work of works)if(work.code===code)work.preference={...work.preference,...value};
   };
   if(model)apply(model.nodes.map(node=>node.work));
   for(const pending of cache.values())pending.then(data=>apply(data.works),()=>{});
   schedule();
  }};
 }
 window.CinemaUniverse={mount};
})();
