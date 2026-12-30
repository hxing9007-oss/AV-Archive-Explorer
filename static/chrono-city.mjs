import {activity,chronology,clamp,extent} from './chrono-model.mjs?v=8.59.27';
import {cameraController} from './chrono-camera.mjs?v=8.59.29';
import {renderer} from './chrono-renderer.mjs?v=8.59.29';
import {makeWorld,exhibitRoom,walkExhibit} from './chrono-world.mjs?v=8.59.29';
import {distance,eyeHeight,facing,routeWalk,safePoint,walkController} from './chrono-walk.mjs?v=8.59.27';

const $=id=>document.getElementById('city-'+id);
const canvas=$('scene'),radar=$('map'),map=radar.getContext('2d'),city=canvas.closest('.city');
const labels=$('labels'),posters=$('posters'),inspector=$('inspector'),info=$('information'),slider=$('year-control');
const reduced=matchMedia('(prefers-reduced-motion: reduce)');
const camera=cameraController(reduced), key='yingcang:chrono-city:views';
const statsFormat=new Intl.NumberFormat('zh-CN');
const num=n=>statsFormat.format(n);
let gpu,world,data,year=null,other=null,playing=false,clock=0,unknown=false,frame=0,last=0,frozen=false,wakeUntil=0;
let selected=null,currentMaker=null,room=null,returnFrame=null,hits=[],drag=null,hovered=null;
let galleryQuery=null,searchQuery=null,overviewQuery=null,galleryWait=0,requestedView=null;
let panelMode='',failed='',projected=[],indexTimer=0;
const walk=walkController(),{player,keys}=walk;
let walkMode=false,walkBlend=0,walkStarted=0,landing=null,interior=null,streetLocation=null,returning=false;
let target=null,route=[],lastRoutePoint=null,activeInteraction=null,inspection=null;
function syncScene(){
 gpu?.setScene(room?(interior?.parts||exhibitRoom()):world.parts);
}
function releaseMouse(){
 walk.stop();
 if(document.pointerLockElement===canvas)document.exitPointerLock();
}
function curtain(){
 if(!reduced.matches)city.animate([{opacity:.60},{opacity:1}],{duration:260,easing:'ease-out'});
}
function syncWalk(){
 city.dataset.view=walkMode?(interior?'interior':'street'):'overview';
 $('walk-hud').hidden=!walkMode;
 $('walk-back').hidden=!interior;
 $('vistas').hidden=Boolean(interior);
 $('walk-toggle').setAttribute('aria-pressed',String(walkMode));
 $('walk-toggle').textContent=walkMode?'返回总览':'第一视角';
 $('home').textContent=walkMode?'选择目的地':'城市全景';
 $('walk-year').textContent=unknown?'年代未明':year===null?'':year+' 年';
}
function clearRoute(){
 target=null;route=[];lastRoutePoint=null;
 $('route-clear').hidden=true;$('travel').hidden=true;schedule();
}
function doorFor(site){
 return world?.doors.find(door=>door.building.site===site&&door.building.state.target>0&&door.building.id.endsWith('/0'))
  ||world?.doors.find(door=>door.building.site===site&&door.building.state.target>0);
}
function startWalk(destination=null){
 if(!gpu||!world?.lookout)return;
 destination??=world.views[0];
 const point=safePoint(destination?.arrival||destination||world.views[0]||world.lookout,world.walk)||world.lookout;
 if(room)leaveRoom(false);
 hidePanel();clearRoute();
 walkMode=true;returning=false;landing={...camera.current};camera.move(landing);
 walk.spawn(point,destination?.heading??facing(point,destination?.building||world.core),world.walk,destination?.pitch??0);
 walkStarted=performance.now();walkBlend=reduced.matches?1:0;
 syncWalk();canvas.focus();schedule();
}
function endWalk(){
 if(room)leaveRoom(false);
 hidePanel();releaseMouse();clearRoute();
 walkMode=false;returning=!reduced.matches&&walkBlend===1;
 walkStarted=performance.now();syncWalk();schedule();
}
function setDestination(point){
 if(!point){status('所选年代尚无可进入的展馆。');return;}
 target=point;lastRoutePoint=null;
 $('route-clear').hidden=false;$('travel').hidden=Boolean(interior);schedule();
}
function travel(door){
 if(!door||door.building&&!door.building.state.target){status('该展馆在所选年份未开放。');return;}
 if(room)leaveRoom(false);
 const ground=safePoint(door,world.walk)||world.lookout;
 hidePanel();walk.spawn(ground,door.heading??facing(ground,door.building||world.core),world.walk,door.pitch??0);clearRoute();
 curtain();canvas.focus();schedule();
}
$('walk-toggle').onclick=()=>walkMode?endWalk():startWalk(doorFor(selected));
$('walk-back').onclick=()=>{if(room)leaveRoom(false);hidePanel();canvas.focus();};
$('route-clear').onclick=clearRoute;
$('travel').onclick=()=>travel(target);
$('fov').oninput=()=>{player.fov=Number($('fov').value);schedule();};
$('vistas').onclick=()=>{
 if(panelMode==='vistas'){hidePanel();return;}
 if(room)leaveRoom(false);
 releaseMouse();
 panel('街道观景点','vistas');
 for(const view of world.views){
  const row=el('div','','city-vista-row');
  row.append(el('strong',view.name),button('前往',()=>walkMode?travel(view):startWalk(view)));
  if(walkMode)row.append(button('设为目的地',()=>{setDestination(view);hidePanel();canvas.focus();}));
  info.append(row);
 }
};

function updateWalk(){
 const location=interior?null:world.sites.find(site=>distance(player,site)<site.radius*1.13);
 const lookout=interior?null:world.views.find(view=>distance(player,view)<14);
 const name=interior?room.name+' · '+interior.name:lookout?.name||location?.name||'纪元大道';
 if($('position').textContent!==name)$('position').textContent=name;
 if(!interior&&target?.building&&!target.building.state.target)clearRoute();
 if(target&&(!lastRoutePoint||distance(player,lastRoutePoint)>3)){
  route=routeWalk({x:player.x,z:player.z},target,interior||world.walk);lastRoutePoint={x:player.x,z:player.z};
  if(route.length===0)status('当前步行区域没有可达路线，可使用快速前往。');
  else if(statusText().startsWith('当前步行区域'))status('');
 }
 const candidate=interior?[
  {point:interior.exit,label:'返回街道',action:()=>$('walk-back').click(),range:4.4},
  ...projected.map(item=>({point:item.position,label:'查看 '+item.item.code,
   action:()=>openPoster(item),range:5})).filter(item=>item.point)
 ]:world.doors.filter(door=>door.building.state.target>0&&distance(player,door)<6).map(door=>({
  point:door,label:'进入 '+door.name,range:6,
  action:()=>{
   currentMaker=door.building.district;selected=door.building.site;
   enterRoom({name:door.name,maker:currentMaker.id,series:door.building.series?.id,door});
  }
 }));
 activeInteraction=candidate.filter(item=>distance(player,item.point)<item.range).sort((a,b)=>distance(player,a.point)-distance(player,b.point))[0];
 const prompt=$('interact');
 prompt.hidden=!activeInteraction;
 if(activeInteraction&&prompt.textContent!==('E · '+activeInteraction.label))prompt.textContent='E · '+activeInteraction.label;
}
$('interact').onclick=()=>activeInteraction?.action();
const labelNodes=new Map();
let bookmarks=[];
try{const value=JSON.parse(localStorage.getItem(key));if(Array.isArray(value))bookmarks=value.slice(0,15);}catch{}

function el(tag,label='',css=''){
 const node=document.createElement(tag);
 if(label)node.textContent=label;
 if(css)node.className=css;
 return node;
}
function button(label,action,style=''){
 const node=el('button',label,style);node.type='button';node.onclick=action;return node;
}
const status=text=>{$('status').textContent=text||failed;};
const statusText=()=>$('status').textContent;
async function request(path,params={},signal){
 const response=await fetch('/api/studio/chrono-city/'+path+'?'+new URLSearchParams(params),{cache:'no-store',signal});
 const body=await response.json();
 if(!response.ok)throw Error(typeof body.detail==='string'?body.detail:'时城暂时无法读取本地资料');
 return body;
}

function schedule(wake=true){
 if(wake)wakeUntil=performance.now()+700;
 if(!frame&&!frozen&&!document.hidden&&gpu)frame=requestAnimationFrame(paint);
}
function mapPoint(x,z){
 return [radar.width*(.5+.44*x/extent),radar.height*(.5+.44*z/extent)];
}
function paintMap(){
 if(!world)return;
 map.clearRect(0,0,radar.width,radar.height);
 if(interior){
  const {bounds}=interior;
  const local=point=>[18+(point.x-bounds.minX)*144/(bounds.maxX-bounds.minX),12+(point.z-bounds.minZ)*104/(bounds.maxZ-bounds.minZ)];
  map.strokeStyle='#879da8';map.strokeRect(18,12,144,104);
  for(const item of interior.displays){
   const [x,y]=local(item);map.fillStyle='#96cfc8';map.fillRect(x-2,y-2,4,4);
  }
  const [ex,ey]=local(interior.exit);map.fillStyle='#f6d68c';map.fillRect(ex-3,ey-3,6,6);
  drawHeading(...local(player));
  if(route.length>1)drawRoute(local);
  return;
 }
 const [mx,my]=mapPoint(0,0);
 map.strokeStyle='#67899965';map.lineWidth=1;
 for(const site of world.sites){
  const [x,y]=mapPoint(site.x,site.z);
  map.beginPath();map.moveTo(mx,my);map.lineTo(x,y);map.stroke();
  map.fillStyle=selected===site?'#ffeab1':'#9dbeca';
  map.beginPath();map.arc(x,y,selected===site?4.4:2.6,0,Math.PI*2);map.fill();
 }
 map.fillStyle='#f6d68c';map.fillRect(mx-2,my-2,4,4);
 map.beginPath();map.strokeStyle='#6b999d55';
 for(const [a,b] of world.roads){map.moveTo(...mapPoint(a.x,a.z));map.lineTo(...mapPoint(b.x,b.z));}
 map.stroke();
 for(const view of world.views){
  const [x,y]=mapPoint(view.x,view.z);
  map.fillStyle='#e6c487';map.fillRect(x-1.5,y-1.5,3,3);
 }
 if(route.length>1)drawRoute(point=>mapPoint(point.x,point.z));
 if(walkMode)drawHeading(...mapPoint(player.x,player.z));
 else{
  const [x,y]=mapPoint(camera.current.x,camera.current.z);
  map.strokeStyle='#e2f6ec';map.beginPath();map.arc(x,y,6,0,Math.PI*2);map.stroke();
 }
}
function drawHeading(x,y){
 map.strokeStyle='#e2f6ec';map.lineWidth=2;map.beginPath();
 map.arc(x,y,4,0,Math.PI*2);map.moveTo(x,y);
 map.lineTo(x+Math.sin(player.yaw)*11,y+Math.cos(player.yaw)*11);map.stroke();
}
function drawRoute(project){
 map.strokeStyle='#ffdb90';map.lineWidth=2;map.beginPath();
 route.forEach((point,n)=>map[n?'lineTo':'moveTo'](...project(point)));map.stroke();
 const [x,y]=project(route.at(-1));map.fillStyle='#ffdb90';map.fillRect(x-3,y-3,6,6);
}
function displayLabels(){
 hits=[];
 if(room){
  for(const {node,x,position,item} of projected){
   if(interior&&(distance(player,position)>23||
     (player.x-position.x)*position.nx+(player.z-position.z)*position.nz<=0)){node.hidden=true;continue;}
   const p=position||{x,y:16,z:-45,height:21};
   const center=gpu.project(p.x,p.y,p.z),top=gpu.project(p.x,p.y+p.height/2,p.z);
   if(!center||!top){node.hidden=true;continue;}
   const height=clamp(Math.abs(center.y-top.y)*1.9,18,interior?200:125);
   node.hidden=false;
   if(interior&&distance(player,position)<15&&item.cover&&!node.dataset.coverRequested){
    node.dataset.coverRequested='true';
    const picture=new Image();picture.alt='';picture.decoding='async';picture.src=item.cover;
    picture.onerror=()=>picture.remove();node.append(picture);
    picture.onload=()=>{node.querySelector('span')?.remove();};
   }
   Object.assign(node.style,{left:center.x+'px',top:center.y+'px',height:height+'px',width:height*.8+'px'});
  }
  return;
 }
 if(!world)return;
 if(walkMode){
  const present=new Set();
  for(const door of world.doors){
   if(distance(door,player)>45||!door.building.state.target)continue;
   const {x,y,z}=door.position,point=gpu.project(x,y,z);
   if(!point||point.depth<2||point.x<0||point.x>canvas.clientWidth||point.y<0||point.y>canvas.clientHeight)continue;
   const label=labelNodes.get(door)||el('span',door.name,'city-sign');
   if(!label.isConnected)labels.append(label);
   labelNodes.set(door,label);present.add(door);
   label.style.left=point.x+'px';label.style.top=point.y+'px';
  }
  for(const [item,node] of labelNodes)if(!present.has(item)){node.remove();labelNodes.delete(item);}
  return;
 }
 const close=camera.current.distance<315;
 const objects=close?world.buildings.filter(b=>b.state.current>.10):world.sites;
 const candidates=[{object:world.core,point:gpu.project(0,world.core.y,0),name:world.core.name}];
 for(const object of objects){
  const y=object.height?object.height*object.state.current*.56:object.radius*.50;
  const point=gpu.project(object.x,y,object.z);
  if(point&&point.x>-20&&point.x<canvas.clientWidth+20&&point.y>53&&point.y<canvas.clientHeight-130){
   candidates.push({object,point,name:object.series?.name||object.name||object.district.name});
  }
 }
 const present=new Set();
 for(const {object,point,name} of candidates){
  if(!point)continue;
  hits.push({object,point});
  if(close&&object!==hovered&&object!==world.core&&object!==selected)continue;
  if(!close&&object!==world.core&&object!==selected&&hits.some(hit=>hit.object!==object&&Math.abs(hit.point.x-point.x)<75&&Math.abs(hit.point.y-point.y)<23))continue;
  const label=labelNodes.get(object)||el('span',name,object===world.core?'core':'');
  if(!label.isConnected)labels.append(label);
  labelNodes.set(object,label);present.add(object);
  label.style.left=point.x+'px';label.style.top=point.y+'px';
 }
 for(const [item,node] of labelNodes)if(!present.has(item))node.remove();
}
function paint(now){
 frame=0;
 if(frozen||document.hidden||!gpu)return;
 const interval=walkMode&&walk.active()?16:now<wakeUntil||playing||drag?28:110;
 if(now-last<interval&&!reduced.matches){schedule(false);return;}
 const dt=Math.min(125,now-(last||now-30));last=now;
 const step=reduced.matches?1:1-Math.exp(-dt/145);
 const moving=camera.advance(step);
 world?.animate(step,now,playing);
 if(walkMode){
  const time=reduced.matches||interior?1:clamp((now-walkStarted)/650,0,1);
  walkBlend=time*time*(3-2*time);
  if(time===1)walk.advance(dt/1000,interior||world.walk,Number($('walk-speed').value),reduced.matches);
  updateWalk();
 }else if(returning){
  const time=clamp((now-walkStarted)/430,0,1);
  walkBlend=1-time*time*(3-2*time);
  returning=time<1;
 }
 gpu.draw(walkMode||returning?landing||camera.current:camera.current,step,
  walkMode||returning?{...player,blend:walkBlend,outdoors:!interior}:null);
 displayLabels();paintMap();
 if(walkMode&&walk.active()||returning||!reduced.matches&&
   (moving||now<wakeUntil||walkMode&&walkBlend<1||$('quality').value!=='low'&&world))schedule(false);
}
function resize(){
 if(gpu){gpu.size($('quality').value);schedule();}
}
const observer=new ResizeObserver(resize);
observer.observe(canvas);
function rebuild(){
 if(!data)return;
 world=makeWorld(data.districts,$('quality').value);
 const oldId=selected?.id;selected=world.sites.find(site=>site.id===oldId)||null;
 labels.replaceChildren();labelNodes.clear();
 if(walkMode&&!interior){
  const safe=safePoint(player,world.walk)||world.lookout;
  player.x=safe.x;player.z=safe.z;player.y=eyeHeight+world.walk.floorHeight(safe.x,safe.z);clearRoute();
 }
 syncScene();
 $('civic').disabled=$('walk-toggle').disabled=!gpu;
 $('vistas').disabled=!gpu;
 resize();updateTime(false);
}
function updateTime(updatePanel=true){
 if(!data)return;
 if(!unknown&&year!==null)slider.value=year;
 $('year').textContent=unknown?'年代未明':year??'—';
 $('walk-year').textContent=$('year').textContent+(unknown||year===null?'':' 年');
 const rows=chronology(data.districts,year??0,other??year??0);
 const sum=field=>rows.reduce((n,row)=>n+row[field],0);
 $('stats').textContent=unknown?num(sum('unknown'))+' 部无可确认发行年代':
  `当年发行 ${num(sum('annual'))} 部 · 累计 ${num(sum('cumulative'))} 部`;
 $('source').textContent=(data.source==='r18'?'R18 离线库':'映藏本地库')+' · '+num(sum('unknown'))+' 部年代未明 · 以已收录发行记录为准';
 $('undated').setAttribute('aria-pressed',String(unknown));
 world?.update(year??2100,unknown,other);
 if(updatePanel&&room){
  clearTimeout(galleryWait);galleryWait=setTimeout(()=>loadExhibit(room,1,panelMode==='exhibit'),200);
 }else if(updatePanel&&panelMode==='district'&&currentMaker){showDistrict(currentMaker,false);}
 else if(updatePanel&&panelMode==='compare'){showComparison();}
 schedule();
}
function setYear(value){
 if(!data||data.first===null)return;
 year=clamp(Number(value)||data.first,data.first,data.last);unknown=false;updateTime();
}
function playback(enabled){
 clearTimeout(clock);playing=enabled;
 $('play').textContent=playing?'暂停':'播放';$('play').setAttribute('aria-pressed',String(playing));
 if(!enabled)return;
 if(year===data.last||unknown)setYear(data.first);
 function tick(){
  if(!playing||document.hidden){playback(false);return;}
  setYear(year+1);
  if(year>=data.last)playback(false);
  else clock=setTimeout(tick,1250/Number($('speed').value));
 }
 clock=setTimeout(tick,1250/Number($('speed').value));
}
slider.oninput=()=>{playback(false);setYear(slider.value);};
for(const [id,action] of [['first',()=>data.first],['prev',()=>year-1],['next',()=>year+1],['last',()=>data.last]]){
 $(id).onclick=()=>{if(data){playback(false);setYear(action());}};
}
$('play').onclick=()=>{if(data?.first!=null)playback(!playing);};
$('undated').onclick=()=>{if(data){playback(false);unknown=!unknown;updateTime();}};
$('annual').onclick=()=>{if(data)enterRoom({name:unknown?'年代未明展馆':(year??'历年')+' 发行展馆',annual:true});};

function panel(title,mode){
 panelMode=mode;inspector.hidden=false;$('inspector-title').textContent=title;
 $('districts').setAttribute('aria-expanded','true');info.replaceChildren();
 $('vistas').setAttribute('aria-expanded',String(mode==='vistas'));
}
function hidePanel(){
 panelMode='';inspector.hidden=true;$('districts').setAttribute('aria-expanded','false');
 searchQuery?.abort();galleryQuery?.abort();clearTimeout(galleryWait);
 $('vistas').setAttribute('aria-expanded','false');
}
function listSiteFor(district){
 return world?.sites.find(site=>site.districts.some(d=>d.id===district.id));
}
function districtRow(district){
 const control=button(district.name,()=>showDistrict(district,true),'city-list-row');
 control.append(el('small',num(district.total)+' 部'));return control;
}
function directory(site=null){
 if(room)leaveRoom(false);
 if(!data)return;
 panel(site?.name||'城市索引','directory');
 const input=el('input');input.type='search';input.placeholder='筛选城区';
 input.setAttribute('aria-label','筛选城区');info.append(input);
 const list=el('div');info.append(list);
 const items=site?.districts||data.districts;
 const render=()=>{
  const matching=items.filter(item=>item.name.toLowerCase().includes(input.value.trim().toLowerCase()));
  list.replaceChildren(...matching.slice(0,180).map(districtRow));
  if(matching.length>180)list.append(el('small','还有 '+num(matching.length-180)+' 个匹配城区，输入名称继续筛选。'));
 };
 input.oninput=render;render();
}
function showDistrict(district,focus){
 if(room)leaveRoom(false);
 currentMaker=district;selected=listSiteFor(district);
 if(focus&&selected){camera.focus(selected);schedule();}
 const stats=activity(district,year);
 panel(district.name,'district');
 info.append(el('p',`总收录 ${num(district.total)} 部 · ${year??'—'} 年发行 ${num(stats.annual)} 部 · 累计 ${num(stats.cumulative)} 部`));
 if(district.unknown)info.append(el('small',num(district.unknown)+' 部年代未明'));
 const years=district.years.filter(point=>point[0]<=(year??2100)).slice(-6);
 if(years.length)info.append(el('small',years.map(([n,count])=>n+' · '+num(count)+' 部').join('　')));
 const buttons=el('div','','city-filter');
 const entrance=world?.doors.find(door=>door.building.district.id===district.id&&
  door.building.state.target>0&&door.building.id.endsWith('/0'));
 if(entrance){
  buttons.append(button(walkMode?'前往主馆':'进入城区',()=>walkMode?travel(entrance):startWalk(entrance)));
  if(walkMode)buttons.append(button('导航至主馆',()=>{setDestination(entrance);hidePanel();canvas.focus();}));
 }
 buttons.append(button('进入厂商展馆',()=>enterRoom({name:district.name,maker:district.id})),
  button('仅看选中年份',()=>enterRoom({name:district.name+' · '+(year??'年代未明'),maker:district.id,annual:true})));
 info.append(buttons);
 if(district.series.length)info.append(el('h3','重点系列'));
 for(const group of district.series){
  const entry=button(group.name,()=>{
   const building=world.buildings.find(b=>b.district===district&&b.series?.id===group.id);
   if(building)camera.focus(building,true);
   enterRoom({name:group.name,maker:district.id,series:group.id},Boolean(building));
  },'city-list-row');
  entry.append(el('small',num(group.count)+' 部'));info.append(entry);
 }
}
function selectSite(site){
 if(site===world.core){$('time').scrollIntoView({block:'nearest'});slider.focus();camera.preset('core');schedule();return;}
 selected=site;camera.focus(site);schedule();
 if(site.districts.length!==1)directory(site);else showDistrict(site.districts[0],false);
}
function selectBuilding(building){
 camera.focus(building,true);schedule();currentMaker=building.district;selected=building.site;
 enterRoom({name:building.series?.name||building.district.name,maker:building.district.id,series:building.series?.id},true);
}
function enterRoom(value,advance=false){
 if(room)leaveRoom(false);
 returnFrame={...camera.goal};
 room=value;
 if(walkMode){
  streetLocation={...player};clearRoute();releaseMouse();hidePanel();
  const kind=value.annual?'annual':value.actor?'actor':value.series?'series':
   value.door&&[2,4,6].includes(value.door.building.type)?'circular':'central';
  interior=walkExhibit(kind);
  inspection={loading:true,page:1};
  walk.spawn(interior.spawn,Math.PI,interior);
  labels.replaceChildren();labelNodes.clear();
  syncScene();syncWalk();curtain();canvas.focus();
  void loadExhibit(value,1,false);schedule();return;
 }
 const enter=()=>{
  if(room!==value)return;
  hits=[];labels.replaceChildren();labelNodes.clear();
  gpu?.setScene(exhibitRoom());camera.preset('room');schedule();
  void loadExhibit(value,1);
 };
 if(advance&&!reduced.matches&&gpu){
  panel(value.name,'exhibit');
  info.append(el('p','正在进入展馆…'),button('取消',()=>leaveRoom()));
  clearTimeout(galleryWait);galleryWait=setTimeout(enter,230);
 }else enter();
}
function leaveRoom(show=true){
 clearTimeout(galleryWait);galleryQuery?.abort();room=null;
 posters.replaceChildren();projected=[];inspection=null;
 if(world)gpu?.setScene(world.parts);
 if(interior){
  interior=null;clearRoute();releaseMouse();
  const point=safePoint(streetLocation,world.walk)||world.lookout;
  walk.spawn(point,streetLocation.yaw,world.walk,streetLocation.pitch);
  streetLocation=null;syncWalk();curtain();
 }
 if(returnFrame)camera.move(returnFrame);
 returnFrame=null;schedule();
 if(show){
  if(currentMaker)showDistrict(currentMaker,false);else directory();
 }
}
function openPoster({item}){
 if(!room)return;
 releaseMouse();panel(item.code||item.title,'work');
 info.append(button('展馆目录',()=>showExhibitPanel(room)),workCard(item));
}
function showExhibitPanel(target){
 panel(target.name,'exhibit');
 if(!inspection){info.append(el('p','正在读取真实作品…'));return;}
 if(inspection.loading){info.append(el('p','正在读取真实作品…'));return;}
 if(inspection.error){info.append(el('p',inspection.error),button('重试',()=>loadExhibit(target,inspection.page)));return;}
 const {page,items,next}=inspection;
 info.append(button('← 返回城区',()=>leaveRoom()));
 const paging=el('div','','city-paging');
 const previous=button('上一页',()=>loadExhibit(target,page-1)),following=button('下一页',()=>loadExhibit(target,page+1));
 previous.disabled=page===1;following.disabled=!next;
 paging.append(previous,el('small','第 '+page+' 页'),following);info.append(paging);
 if(target.focusCode)info.append(button('浏览同馆其他作品',()=>{room={...target,focusCode:''};void loadExhibit(room,1);}));
 if(target.maker&&!target.focusCode){
  const maker=data.districts.find(item=>item.id===target.maker);
  const series=el('select');
  series.setAttribute('aria-label','展馆系列');
  series.replaceChildren(new Option('全部系列',''),...(maker?.series||[]).map(item=>new Option(item.name,item.id)));
  series.value=target.series||'';
  series.onchange=()=>{room={...target,series:series.value};void loadExhibit(room,1);};
  info.append(series);
 }
 if(!items.length)info.append(el('p','所选年代下暂无可核对的作品。'));
 info.append(...items.map(workCard));
}
async function loadExhibit(target,page,showPanel=true){
 galleryQuery?.abort();const controller=new AbortController();galleryQuery=controller;
 inspection={loading:true,page};
 if(showPanel)showExhibitPanel(target);
 const params={maker:target.maker||'',series:target.series||'',page,view:unknown?'unknown':target.annual?'annual':'history'};
 if(target.focusCode)params.code=target.focusCode;
 if(year!==null&&!unknown)params.year=year;
 try{
  const result=await request('gallery',params,controller.signal);
  if(controller.signal.aborted||room!==target)return;
  inspection={...result,page};
  if(panelMode==='exhibit')showExhibitPanel(target);
  posters.replaceChildren();projected=[];
  for(const [index,item] of result.items.entries()){
   if(index<5){
    const poster=button('',()=>openPoster({item}));
    poster.setAttribute('aria-label','查看 '+(item.code||item.title||'作品'));
    const marker=el('span',item.code||item.cid);poster.append(marker);
    if(item.cover&&!interior){
     const picture=new Image();picture.alt='';picture.decoding='async';picture.src=item.cover;
     picture.onload=()=>poster.replaceChildren(picture);
    }
    posters.append(poster);projected.push({node:poster,item,x:[-54,-28,0,28,54][index],position:interior?.displays[index]});
   }
  }
  schedule();
  info.scrollTop=0;
 }catch(error){if(!controller.signal.aborted&&room===target){
  inspection={error:error.message,page};status(error.message);
  if(panelMode==='exhibit')showExhibitPanel(target);
 }}
}
function workCard(item){
 const card=el('article','','city-work');
 if(item.cover){
  const image=new Image();image.loading='lazy';image.decoding='async';image.alt='';image.src=item.cover;
  image.onerror=()=>image.remove();card.append(image);
 }
 const heading=el('strong',item.code||item.cid||'番号未提供');
 card.append(heading,el('p',item.title||'标题未提供'));
 if(item.title_original&&item.title_original!==item.title)card.append(el('small',item.title_original));
 card.append(el('small',[item.released||'发行日期未知',item.studio,item.series_name].filter(Boolean).join(' · ')));
 if(item.actors.length){
  const cast=el('div','','city-tags');
  for(const actor of item.actors.slice(0,12))cast.append(button(actor.name,()=>showActor(actor,item.maker)));
  card.append(cast);
 }
 if(item.tags?.length)card.append(el('small',item.tags.join(' · ')));
 if(item.detail){const link=el('a','打开阅览档案');link.href=item.detail;card.append(link);}
 return card;
}
async function showActor(actor,maker){
 searchQuery?.abort();const controller=new AbortController();searchQuery=controller;
 const target=room;
 panel(actor.name,'actor');info.append(el('p','正在核对演员作品记录…'));
 try{
  const profile=await request('actors/'+encodeURIComponent(actor.id),{maker,kind:actor.kind},controller.signal);
  if(controller.signal.aborted||panelMode!=='actor')return;
  info.replaceChildren(button('← 返回展馆',()=>target?loadExhibit(target,1):directory()),
   el('p',num(profile.total)+' 部已核对作品 · '+num(profile.unknown)+' 部年代未明'));
  if(profile.avatar){
   const portrait=new Image();portrait.className='city-portrait';portrait.alt=profile.name;portrait.src=profile.avatar;
   info.append(portrait);
  }
  if(profile.biography)info.append(el('p',profile.biography));
  for(const [stamp,count] of profile.years)info.append(el('small',stamp+' 年 · '+num(count)+' 部'));
  for(const work of profile.examples)info.append(button([work.code,work.title].filter(Boolean).join(' · '),()=>{
   if(work.year!==null)setYear(work.year);
   enterRoom({name:profile.name,maker:work.maker,focusCode:work.code,actor:true});
  },'city-list-row'));
 }catch(error){if(!controller.signal.aborted)info.append(el('p',error.message));}
}
function showComparison(){
 if(!data||data.first===null)return;
 if(room)leaveRoom(false);
 if(other===null)other=Math.max(data.first,year-10);
 panel('历史对比','compare');
 const controls=el('div','','city-compare-row'),field=el('input');field.type='number';field.min=data.first;field.max=data.last;field.value=other;
 field.setAttribute('aria-label','对比年份');
 field.onchange=()=>{other=clamp(Number(field.value)||data.first,data.first,data.last);updateTime();};
 controls.append(el('span','基准年份'),field,button('切换两个年份',()=>{const old=year;year=other;other=old;updateTime();}));
 info.append(controls);
 const rows=chronology(data.districts,year,other);
 const delta=rows.reduce((n,row)=>n+row.delta,0);
 info.append(el('p',`${other} → ${year} · 当年发行差 ${delta>0?'+':''}${num(delta)} 部`));
 const ranked=rows.slice().sort((a,b)=>Math.abs(b.delta)-Math.abs(a.delta));
 for(const row of ranked.slice(0,28)){
  const entry=button(row.district.name,()=>{const site=listSiteFor(row.district);if(site){selected=site;camera.focus(site);schedule();}},'city-list-row');
  const extra=row.cumulative&&!row.previous.cumulative?' · 首次出现':!row.annual?' · 本年无新增':'';
  entry.append(el('small',num(row.previous.annual)+' → '+num(row.annual)+extra));info.append(entry);
 }
}
$('compare').onclick=()=>{
 if(other!==null){other=null;$('compare').setAttribute('aria-pressed','false');if(panelMode==='compare')hidePanel();updateTime(false);}
 else if(data?.first!=null){unknown=false;showComparison();$('compare').setAttribute('aria-pressed','true');updateTime(false);}
};

async function search(term){
 const q=term.trim();if(!q)return;
 if(room)leaveRoom(false);
 searchQuery?.abort();const controller=new AbortController();searchQuery=controller;
 panel('搜索结果','search');info.append(el('p','正在核对本地目录…'));
 try{
  const result=await request('search',{q},controller.signal);
  if(controller.signal.aborted)return;
  info.replaceChildren();
  for(const item of result.items){
   const label=item.kind==='actor'?item.name+' · '+(item.code||'暂无可定位作品'):
    item.kind==='work'?(item.code||'未提供番号')+' · '+item.title:item.name;
   const district=data?.districts.find(d=>d.id===(item.kind==='district'?item.id:item.maker));
   const hit=button(label,()=>{
    if(!district){status('该记录没有可定位的厂商城区。');return;}
    if(item.year!=null)setYear(item.year);else if(item.kind==='work'){unknown=true;updateTime(false);}
    showDistrict(district,true);
    if(item.kind!=='district')enterRoom({name:label,maker:district.id,series:item.series||'',focusCode:item.code},true);
   },'city-list-row');
   info.append(hit);
  }
  if(!result.items.length)info.append(el('p','没有匹配的本地记录。'));
 }catch(error){if(!controller.signal.aborted)info.replaceChildren(el('p',error.message));}
}
$('search').onsubmit=event=>{event.preventDefault();void search(event.currentTarget.elements.q.value);};
$('districts').onclick=()=>inspector.hidden?(interior?showExhibitPanel(room):directory()):closeInspector();
function closeInspector(){if(room&&!interior)leaveRoom(false);hidePanel();}
$('close').onclick=closeInspector;

function nearest(x,y){
 return hits.map(hit=>({...hit,distance:Math.hypot(hit.point.x-x,hit.point.y-y)}))
  .filter(hit=>hit.distance<(hit.object.height?38:45)).sort((a,b)=>a.distance-b.distance||a.point.depth-b.point.depth)[0]?.object;
}
canvas.oncontextmenu=event=>event.preventDefault();
canvas.onpointerdown=event=>{
 if(walkMode){
  if(event.button!==0)return;
  canvas.focus();
  drag={id:event.pointerId,x:event.clientX,y:event.clientY,distance:0};
  canvas.setPointerCapture(event.pointerId);return;
 }
 drag={id:event.pointerId,x:event.clientX,y:event.clientY,distance:0,pan:event.button===2||event.shiftKey};
 canvas.setPointerCapture(event.pointerId);
};
canvas.onpointermove=event=>{
 if(walkMode){
  if(document.pointerLockElement===canvas){
   walk.look(event.movementX,event.movementY,Number($('sensitivity').value)*.001);
  }else if(drag){
   const x=event.clientX-drag.x,y=event.clientY-drag.y;
   drag.x=event.clientX;drag.y=event.clientY;drag.distance+=Math.hypot(x,y);
   walk.look(x,y,Number($('sensitivity').value)*.001);
  }else return;
  schedule();return;
 }
 if(!drag){
  const hit=nearest(event.offsetX,event.offsetY);
  if(hovered!==hit){hovered=hit;canvas.style.cursor=hit?'pointer':'';schedule();}
  return;
 }
 const dx=event.clientX-drag.x,dy=event.clientY-drag.y;
 drag.x=event.clientX;drag.y=event.clientY;drag.distance+=Math.hypot(dx,dy);
 if(drag.distance>3){
  if(drag.pan)camera.pan(dx,dy);else camera.rotate(dx,dy);
  schedule();
 }
};
canvas.onpointerup=event=>{
 if(walkMode){
  if(event.button===0&&drag?.distance<4&&document.pointerLockElement!==canvas){
   try{canvas.requestPointerLock()?.catch(()=>{$('walk-help').textContent='WASD 移动 · 按住鼠标拖动转向 · E 互动';});}
   catch{$('walk-help').textContent='WASD 移动 · 按住鼠标拖动转向 · E 互动';}
  }
  drag=null;return;
 }
 if(drag?.distance<5&&event.button===0){
  const hit=nearest(event.offsetX,event.offsetY);
  if(hit?.height)selectBuilding(hit);
  else if(hit)selectSite(hit);
 }
 drag=null;
};
canvas.onpointercancel=()=>{drag=null;};
canvas.onpointerleave=()=>{hovered=null;canvas.style.cursor='';schedule();};
canvas.addEventListener('wheel',event=>{event.preventDefault();if(!walkMode){camera.zoom(Math.exp(clamp(event.deltaY,-140,140)*.003));schedule();}},{passive:false});
canvas.onkeydown=event=>{
 if(walkMode)return;
 const delta={ArrowLeft:[-20,0],ArrowRight:[20,0],ArrowUp:[0,-20],ArrowDown:[0,20]}[event.key];
 if(delta){
  event.preventDefault();
  if(event.shiftKey)camera.pan(...delta);else camera.rotate(...delta);
 }else if(['+','=','-'].includes(event.key)){event.preventDefault();camera.zoom(event.key==='-'?1.2:.83);}
 else return;
 schedule();
};
radar.onclick=event=>{
 if(!world||room&&!interior)return;
 const x=event.offsetX*radar.width/radar.clientWidth,y=event.offsetY*radar.height/radar.clientHeight;
 if(interior){
  const {bounds}=interior;
  const point=safePoint({x:bounds.minX+(x-18)*(bounds.maxX-bounds.minX)/144,
   z:bounds.minZ+(y-12)*(bounds.maxZ-bounds.minZ)/104},interior);
  if(point)setDestination(point);
  return;
 }
 const closest=[world.core,...world.sites].map(site=>{
  const [sx,sy]=mapPoint(site.x,site.z);return [Math.hypot(x-sx,y-sy),site];
 }).sort((a,b)=>a[0]-b[0])[0];
 const scenic=world.views.map(view=>{
  const [sx,sy]=mapPoint(view.x,view.z);return [Math.hypot(x-sx,y-sy),view];
 }).sort((a,b)=>a[0]-b[0])[0];
 if(walkMode&&scenic&&scenic[0]<5&&scenic[0]<closest[0])setDestination(scenic[1]);
 else if(closest[0]<15){
  if(walkMode)setDestination(closest[1]===world.core?world.lookout:doorFor(closest[1]));
  else selectSite(closest[1]);
 }
};
radar.onkeydown=event=>{
 if(event.key==='Enter'||event.key===' '){event.preventDefault();directory();}
};
function preset(view){if(walkMode){endWalk();returning=false;}if(room)leaveRoom(false);hidePanel();camera.preset(view);schedule();}
$('civic').onclick=()=>{if(gpu&&world)startWalk(world.views.find(view=>view.id==='civic-street'));};
$('home').onclick=()=>walkMode?(interior?showExhibitPanel(room):directory()):preset('overview');
$('views').onchange=event=>preset(event.target.value);
function environment(name){city.dataset.environment=name;gpu?.environment(name);schedule();}
$('environment').onchange=event=>environment(event.target.value);
$('quality').onchange=rebuild;
$('skip').onclick=()=>{camera.preset('overview');camera.advance(1);$('skip').hidden=true;schedule();};

function setPhoto(enabled){
 city.classList.toggle('is-photo',enabled);$('photo-tools').hidden=!enabled;
 if(enabled)canvas.focus();else $('photo').focus();
}
$('photo').onclick=()=>setPhoto(true);
$('photo-exit').onclick=()=>setPhoto(false);
$('shot').onclick=()=>{
 if(!gpu)return;
 const image=document.createElement('canvas');image.width=canvas.width;image.height=canvas.height;
 const context=image.getContext('2d'),palette={dusk:['#1e273a','#929183'],day:['#415d78','#a7c2ca'],night:['#080e1c','#375478']};
 const gradient=context.createLinearGradient(0,0,0,image.height);
 const colors=palette[$('environment').value];
 gradient.addColorStop(0,colors[0]);gradient.addColorStop(1,colors[1]);
 context.fillStyle=gradient;context.fillRect(0,0,image.width,image.height);context.drawImage(canvas,0,0);
 image.toBlob(blob=>{
  if(!blob)return;
  const link=el('a');link.href=URL.createObjectURL(blob);link.download='ChronoCity-'+(year??'undated')+'.png';
  link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);
 });
};
function updateBookmarks(){
 $('bookmarks').replaceChildren(new Option('选择书签',''),...bookmarks.map((item,index)=>new Option(item.name,String(index))));
 $('remove-view').disabled=true;
}
function persistBookmarks(){
 try{localStorage.setItem(key,JSON.stringify(bookmarks));}catch{status('此窗口无法保存本地书签。');}
 updateBookmarks();
}
$('save-view').onclick=()=>{
 if(room||walkMode){status('请先返回城市总览，再保存视角。');return;}
 const name=prompt('书签名称',`${year??'年代未明'} · ${selected?.name||'城市全景'}`);
 if(!name?.trim())return;
 bookmarks.unshift({name:name.trim().slice(0,80),camera:{...camera.current},year,unknown,environment:$('environment').value});
 bookmarks=bookmarks.slice(0,15);persistBookmarks();
};
$('bookmarks').onchange=event=>{
 const choice=event.target.value;
 $('remove-view').disabled=!choice;
 const item=choice?bookmarks[Number(choice)]:null;
 if(!item)return;
 if(walkMode){endWalk();returning=false;}
 if(room)leaveRoom(false);
 hidePanel();
 camera.move(item.camera||{});
 if(item.year!=null)setYear(item.year);
 unknown=Boolean(item.unknown);updateTime(false);
 $('environment').value=['day','dusk','night'].includes(item.environment)?item.environment:'dusk';
 environment($('environment').value);
};
$('remove-view').onclick=()=>{
 const choice=$('bookmarks').value;
 if(choice){bookmarks.splice(Number(choice),1);persistBookmarks();}
};
updateBookmarks();
const movement=new Set(['KeyW','KeyA','KeyS','KeyD','ShiftLeft','ShiftRight']);
document.addEventListener('keydown',event=>{
 if(walkMode&&!city.classList.contains('is-photo')&&(event.target===canvas||document.pointerLockElement===canvas)){
  if(movement.has(event.code)){
   event.preventDefault();keys.add(event.code);schedule();return;
  }
  if(event.code==='KeyE'){
   event.preventDefault();if(!event.repeat)activeInteraction?.action();return;
  }
 }
 if(event.key!=='Escape')return;
 if(city.classList.contains('is-photo'))setPhoto(false);
 else if(document.pointerLockElement===canvas)releaseMouse();
 else if(walkMode&&!inspector.hidden)closeInspector();
 else if(walkMode)return;
 else if(room||!inspector.hidden)closeInspector();
 else if($('options').open)$('options').open=false;
 else preset('overview');
});
document.addEventListener('keyup',event=>keys.delete(event.code));
document.addEventListener('pointerlockchange',()=>{if(document.pointerLockElement!==canvas)walk.stop();});
canvas.addEventListener('blur',()=>walk.stop());
window.addEventListener('blur',releaseMouse);

async function load(force=false){
 overviewQuery?.abort();const controller=new AbortController();overviewQuery=controller;
 status(force?'正在重新生成历史统计…':'正在读取本地历史记录，首次生成需要一些时间…');
 $('refresh').disabled=true;
 clearInterval(indexTimer);
 indexTimer=setInterval(async()=>{
  try{
   const progress=await request('progress',{},controller.signal);
   if(!controller.signal.aborted&&overviewQuery===controller&&$('refresh').disabled&&progress.state!=='idle'){
    status((progress.state==='indexing'?'正在生成年度和展馆索引':'正在核对原始作品')+' · '+num(progress.processed)+' 条');
   }
  }catch{}
 },1250);
 try{
  const response=await request('overview',force?{refresh:true}:{},controller.signal);
  if(controller.signal.aborted)return;
  if(room)leaveRoom(false);
  data=response;
  if(data.first!==null){
   year=clamp(year??new Date().getFullYear(),data.first,data.last);
   slider.min=data.first;slider.max=data.last;slider.disabled=false;
  }else{year=null;slider.disabled=true;}
  rebuild();
  if(!force&&!reduced.matches&&gpu&&!sessionStorage.getItem('yingcang:city-intro')){
   sessionStorage.setItem('yingcang:city-intro','1');
   camera.move({distance:1130,pitch:.46});camera.advance(1);camera.preset('overview');
   $('skip').hidden=false;setTimeout(()=>$('skip').hidden=true,1500);
  }
  status(data.districts.length?'':'本地资料库暂无可映射到时城的作品。');
 }catch(error){if(!controller.signal.aborted)status(error.message);}
 finally{if(overviewQuery===controller){clearInterval(indexTimer);$('refresh').disabled=false;}}
}
$('refresh').onclick=()=>void load(true);
function startRenderer(){
 try{
  gpu=renderer(canvas);world ||= makeWorld([],$('quality').value);
  syncScene();
  $('civic').disabled=$('walk-toggle').disabled=!data;
  $('vistas').disabled=!data;
  failed='';$('photo').disabled=false;
  environment($('environment').value);resize();
 }catch(error){failed=error.message;$('photo').disabled=true;}
}
startRenderer();
canvas.addEventListener('webglcontextlost',event=>{
 event.preventDefault();releaseMouse();cancelAnimationFrame(frame);frame=0;gpu=null;
 $('civic').disabled=$('walk-toggle').disabled=$('vistas').disabled=true;
 failed='三维绘图设备已中断。可继续浏览资料，重新打开时城后恢复画面。';status('');
});
canvas.addEventListener('webglcontextrestored',()=>{if(!frozen){startRenderer();status('');}});
document.addEventListener('visibilitychange',()=>{
 if(document.hidden){releaseMouse();cancelAnimationFrame(frame);frame=0;playback(false);}else schedule();
});
window.addEventListener('pagehide',event=>{
 frozen=true;releaseMouse();cancelAnimationFrame(frame);frame=0;playback(false);
 clearTimeout(galleryWait);clearInterval(indexTimer);overviewQuery?.abort();galleryQuery?.abort();searchQuery?.abort();
 if(!event.persisted){observer.disconnect();gpu?.dispose();}
});
window.addEventListener('pageshow',event=>{
 if(!event.persisted)return;
 frozen=false;
 if(!data)void load();else if(room)void loadExhibit(room,1,panelMode==='exhibit');
 schedule();
});
reduced.addEventListener('change',()=>{camera.advance(1);schedule();});
void load();
