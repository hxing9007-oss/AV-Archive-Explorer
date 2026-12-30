(() => {
 'use strict';
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');
 const defaultColor='77 142 131';
 const cache=new Map();
 const canvas=document.createElement('canvas');
 canvas.width=24;canvas.height=12;
 const context=canvas.getContext('2d',{willReadFrequently:true});

 function sample(media,split=false){
  if(!context)return null;
  try{
   context.clearRect(0,0,24,12);
   context.drawImage(media,0,0,24,12);
   const pixels=context.getImageData(0,0,24,12).data;
   const bands=[[0,0,0,0],[0,0,0,0]];
   for(let i=0;i<pixels.length;i+=4){
    const r=pixels[i],g=pixels[i+1],b=pixels[i+2];
    const max=Math.max(r,g,b),min=Math.min(r,g,b);
    if(max<24||pixels[i+3]<128)continue;
    const weight=.25+(max-min)/255;
    const sum=bands[split&&(i/4)%24>=12?1:0];
    sum[0]+=r*weight;sum[1]+=g*weight;sum[2]+=b*weight;sum[3]+=weight;
   }
   return bands.map(([r,g,b,n])=>n?[r,g,b].map(channel=>Math.round(28+channel/n*.72)).join(' '):null);
  }catch{
   canvas.width=24;
   return null;
  }
 }
 function imageTone(image){
  if(!image?.complete||!image.naturalWidth)return null;
  const key=image.currentSrc;
  if(cache.has(key))return cache.get(key);
  const tone=sample(image)?.[0]||defaultColor;
  cache.set(key,tone);
  if(cache.size>160)cache.delete(cache.keys().next().value);
  return tone;
 }
 function setTone(node,name,tone){
  const value='rgb('+tone+')';
  if(node.style.getPropertyValue(name)!==value)node.style.setProperty(name,value);
 }
 function shelfLight(shelf,image){
  setTone(shelf,'--shelf-light',imageTone(image)||defaultColor);
 }
 function player(stage,video,poster){
  let timer=0,delay=1900,disabled=false;
  let preference=true;
  try{preference=localStorage.getItem('cinema-dynamic-light')!=='off';}catch{}
  const toggle=document.createElement('button');
  toggle.type='button';toggle.className='btn-secondary cinema-ambient-toggle';
  toggle.textContent='动态环境光';
  toggle.setAttribute('aria-pressed',String(preference));
  toggle.onclick=()=>{
   preference=!preference;
   toggle.setAttribute('aria-pressed',String(preference));
   try{localStorage.setItem('cinema-dynamic-light',preference?'on':'off');}catch{}
   if(preference)start();else{stop();usePoster();}
  };
  (stage.querySelector('.cinema-player-controls')||stage).append(toggle);
  const enabled=()=>preference&&!reduced.matches&&(navigator.hardwareConcurrency||4)>2
   &&(!navigator.deviceMemory||navigator.deviceMemory>2)&&!navigator.connection?.saveData;
  const set=(left,right)=>{
   setTone(stage,'--cinema-light-left',left);setTone(stage,'--cinema-light-right',right);
  };
  function stop(){clearTimeout(timer);timer=0;}
  function usePoster(){const tone=imageTone(poster)||defaultColor;set(tone,tone);}
  function tick(){
   timer=0;
   if(disabled||!enabled()||video.paused||video.ended||document.hidden)return;
   if(video.readyState>=2&&!video.seeking){
    const start=performance.now();
    const tones=sample(video,true);
    const cost=performance.now()-start;
    if(!tones||cost>26){disabled=true;usePoster();return;}
    if(cost>9)delay=Math.min(6000,delay*1.6);
    if(tones.some(Boolean)){
     const fallback=imageTone(poster)||defaultColor;
     set(tones[0]||fallback,tones[1]||fallback);
    }
   }
   timer=setTimeout(tick,delay);
  }
  function start(){
   if(!timer&&!disabled&&enabled()&&!video.paused&&!document.hidden)timer=setTimeout(tick,300);
  }
  poster.addEventListener('load',()=>{if(!stage.classList.contains('has-video'))usePoster();});
  video.addEventListener('playing',start);
  for(const event of ['pause','ended','emptied'])video.addEventListener(event,stop);
  document.addEventListener('visibilitychange',()=>{if(document.hidden)stop();else start();});
  reduced.addEventListener('change',()=>{if(reduced.matches){stop();usePoster();}else start();});
  return {
   reset(){stop();disabled=false;delay=1900;usePoster();},
   stop
  };
 }
 window.CinemaLight={shelf:shelfLight,player,imageTone};
})();
