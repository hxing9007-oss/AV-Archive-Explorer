export function atlas(city,camera,go){
 const $=id=>document.querySelector(id);
 const modal=$('dialog'),map=$('#atlas'),g=map.getContext('2d'),query=$('input');
 let scale=1,cx=0,cz=0,w,h,drag,hover,frame;
 const lots=city.lots.filter(l=>l.tenant).sort((a,b)=>b.tenant.count-a.tenant.count);
 const x=v=>w/2+(v-cx)*scale,y=v=>h/2+(v-cz)*scale;
 function schedule(){if(!frame)frame=requestAnimationFrame(draw)}
 function draw(){
  frame=0;
  if(!modal.open)return;
  g.fillStyle='#0b1824';g.fillRect(0,0,w,h);
  g.beginPath();g.arc(x(0),y(0),city.limit*scale,0,Math.PI*2);g.fillStyle='#18333a';g.fill();
  function line(a,b,c,d,width,color){
   g.beginPath();g.moveTo(x(a),y(b));g.lineTo(x(c),y(d));g.lineWidth=Math.max(1,width*scale);g.strokeStyle=color;g.stroke();
  }
  for(const r of city.rings){
   g.beginPath();g.arc(x(0),y(0),r*scale,0,Math.PI*2);
   g.lineWidth=(r===city.rings[0]?12:9)*scale;g.strokeStyle='#42616a';g.stroke();
  }
  for(const road of city.roads)line(...road,9,'#42616a');
  for(const path of city.links)for(let i=1;i<path.length;i++)line(...path[i-1],...path[i],4,'#547474');
  line(-45,60,25,60,12,'#326088');
  line(-32,49,-13,70.6,9,'#c2ad88');
  line(-13,70.6,0,70.6,6,'#779099');
  line(0,70.6,0,105,8,'#779099');
  g.beginPath();g.arc(x(0),y(-23),20*scale,0,Math.PI*2);
  g.strokeStyle='#779099';g.lineWidth=8*scale;g.stroke();
  g.beginPath();g.arc(x(0),y(-23),7.5*scale,0,Math.PI*2);g.fillStyle='#67b5be';g.fill();
  line(18,-3,18,49,7.6,'#779099');
  line(0,-3,0,49,11,'#779099');
  const colors=['#ecb779','#86c6bb','#699eb4','#8b93bc','#b69f95'];
  for(const l of city.lots){
   g.save();g.translate(x(l.x),y(l.z));g.rotate(-l.yaw);
   const a=l.w*scale,b=l.d*scale;
   g.fillStyle=l===hover?'#ffda8d':colors[l.zone%colors.length];
   g.beginPath();g.roundRect(-a/2,-b/2,a,b,Math.min(a,b)*.17);g.fill();
   g.fillStyle='#fff0c8';g.fillRect(-a*.2,b/2-1,a*.4,2);
   g.restore();
  }
  g.textAlign='center';g.font='12px system-ui';
  const boxes=[];
  for(const l of [hover,...lots]){
   if(!l?.tenant||(l!==hover&&scale<2.5&&l.tenant.count<20))continue;
   const txt=l.tenant.name,W=g.measureText(txt).width+14;
   const a=Math.max(W/2,Math.min(w-W/2,x(l.x))),b=y(l.z)-13;
   if(x(l.x)<0||x(l.x)>w||b<10||b>h||boxes.some(([u,v,t])=>Math.abs(v-b)<23&&Math.abs(u-a)<(W+t)/2+3))continue;
   boxes.push([a,b,W]);g.fillStyle='#0b1b27ed';g.fillRect(a-W/2,b-11,W,21);
   g.fillStyle=l===hover?'#ffd592':'#d1e7ea';g.fillText(txt,a,b+4);
  }
  const p=camera.position;
  g.beginPath();g.arc(x(p.x),y(p.z),6,0,Math.PI*2);g.fillStyle='#ff7956';g.fill();g.strokeStyle='#fff';g.lineWidth=2;g.stroke();
 }
 function fit(){
  const ratio=Math.min(devicePixelRatio,2);
  w=map.clientWidth;h=map.clientHeight;map.width=w*ratio;map.height=h*ratio;
  g.setTransform(ratio,0,0,ratio,0,0);
  scale=Math.min(w,h)/(city.limit*2.1);cx=cz=0;hover=null;schedule();
 }
 function fly(l){modal.close();go(l)}
 function list(){
  const q=query.value.trim().toLowerCase();
  const filtered=lots.filter(({tenant:t})=>[t.name,...t.aliases,...Object.keys(t.prefixes)].some(s=>s.toLowerCase().includes(q)));
  $('output').textContent=filtered.length+' / '+lots.length+' 家厂商 · '+city.unmatched+' 部暂未归属';
  $('section').replaceChildren(...filtered.map(l=>{
   const b=document.createElement('button'),t=l.tenant;
   b.textContent=t.name+(t.interior==='s1'?'　· 可进入':'');
   const small=document.createElement('small');
   small.textContent=(l.zone?'环区 '+l.zone:'汐光大道')+'　'+t.count+' 部　'+Object.keys(t.prefixes).slice(0,3).join(' · ');
   b.append(small);b.onmouseenter=b.onfocus=()=>{hover=l;schedule()};b.onclick=()=>fly(l);return b;
  }));
  if(q&&filtered.length){
   hover=filtered[0];cx=hover.x;cz=hover.z;scale=Math.max(3,scale);schedule();
  }else fit();
 }
 function toggle(){
  if(modal.open)return modal.close();
  modal.showModal();query.value='';fit();list();query.focus();
 }
 $('#map').hidden=false;$('#map').onclick=toggle;
 $('#closeMap').onclick=()=>modal.close();
 $('#fit').onclick=fit;
 $('#locate').onclick=()=>{cx=camera.position.x;cz=camera.position.z;scale=3;schedule()};
 query.oninput=list;
 query.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing){e.preventDefault();$('section button')?.click()}};
 map.onwheel=e=>{
  e.preventDefault();
  const prev=scale;
  scale=Math.min(14,Math.max(Math.min(w,h)/(city.limit*2.6),scale*Math.exp(-e.deltaY*.0016)));
  cx+=(e.offsetX-w/2)*(1/prev-1/scale);cz+=(e.offsetY-h/2)*(1/prev-1/scale);schedule();
 };
 function hit(e){
  return lots.find(l=>{
   const dx=(e.offsetX-x(l.x))/scale,dz=(e.offsetY-y(l.z))/scale;
   const c=Math.cos(l.yaw),s=Math.sin(l.yaw);
   return Math.abs(dx*c-dz*s)<l.w/2&&Math.abs(dx*s+dz*c)<l.d/2;
  });
 }
 map.onpointerdown=e=>{map.setPointerCapture(e.pointerId);drag={x:e.clientX,y:e.clientY,cx,cz}};
 map.onpointermove=e=>{
  if(drag){
   const dx=e.clientX-drag.x,dz=e.clientY-drag.y;
   if(Math.hypot(dx,dz)>4)drag.moved=true;
   cx=drag.cx-dx/scale;cz=drag.cz-dz/scale;
  }else{hover=hit(e);map.style.cursor=hover?'pointer':'grab'}
  schedule();
 };
 map.onpointerup=e=>{const l=hit(e);if(l&&drag&&!drag.moved)fly(l);drag=null};
 map.onlostpointercapture=()=>drag=null;
 window.addEventListener('resize',()=>{if(modal.open)fit()});
 return toggle;
}
