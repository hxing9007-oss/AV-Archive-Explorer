(() => {
 'use strict';
 const TAU=Math.PI*2, inclination=25*Math.PI/180;
 const palettes=[
  [109,190,199],[163,141,223],[188,149,127],[104,171,216],
  [170,150,203],[103,194,171],[202,153,176],[134,159,220]
 ];
 const clamp=(v,min,max)=>Math.min(max,Math.max(min,v));
 const mix=(a,b,t)=>a+(b-a)*t;
 const smooth=(start,end,v)=>{const t=clamp((v-start)/(end-start),0,1);return t*t*(3-2*t);};
 const armAngle=r=>2.74*Math.log(.12+r)+2.48;
 function seed(x,y){
  let n=Math.imul(x,374761393)+Math.imul(y,668265263);
  n=Math.imul(n^(n>>>13),1274126177);
  return ((n^(n>>>16))>>>0)/4294967296;
 }
 function noise(x,y){
  const a=Math.floor(x),b=Math.floor(y),u=smooth(0,1,x-a),v=smooth(0,1,y-b);
  return mix(mix(seed(a,b),seed(a+1,b),u),mix(seed(a,b+1),seed(a+1,b+1),u),v);
 }
 function texture(size,spiral){
  const canvas=document.createElement('canvas');canvas.width=canvas.height=size;
  const context=canvas.getContext('2d'),image=context.createImageData(size,size),data=image.data;
  for(let j=0;j<size;j++)for(let i=0;i<size;i++){
   const x=(i+.5)/size*2-1,y=(j+.5)/size*2-1,r=Math.hypot(x,y);
   if(r>1)continue;
   const large=noise(x*3.8+8,y*4.5+3),thread=noise(x*13+large*2,y*11+large*2),
    grain=noise(x*29-8,y*29+3),cloud=clamp(large*.50+thread*.34+grain*.16,0,1);
   const edge=1-smooth(.63,1,r);
   let opacity,warmth;
   if(spiral){
    const theta=Math.atan2(y,x)-armAngle(r)+(large-.5)*.40;
    const ridge=(1+Math.cos(2*theta))/2;
    const arm=Math.pow(ridge,5.7)*Math.exp(-r*1.32)*edge*smooth(.06,.21,r);
    const dustLane=Math.pow((1+Math.cos(2*(theta+.23)))/2,20)*smooth(.15,.45,r);
    const veil=Math.pow(ridge,1.65)*Math.exp(-2.6*r)*edge;
    const nucleus=Math.exp(-r*22),bulge=Math.exp(-r*7);
    const filaments=Math.pow(cloud,1.7)*(.54+thread*.66);
    const dust=Math.max(0,arm*(filaments*1.8+.11)-dustLane*(.09+.24*thread));
    const sparkle=seed(i,j)>.994?(arm+veil*.12)*(.37+grain):0;
    opacity=clamp(nucleus*.85+bulge*.28+veil*(.14+grain*.10)+dust*.82+sparkle,0,.98);
    warmth=clamp(nucleus*1.05+bulge*.48+sparkle*.60,0,1);
   }else{
    const strand=noise(x*7+large*4,y*5+thread*3);
    opacity=Math.pow(clamp((cloud*.65+strand*.35-.23)*1.84,0,1),1.73)*edge*(1-r*.53);
    warmth=grain*.09;
   }
   const p=(j*size+i)*4;
   data[p]=Math.round(255*warmth);data[p+1]=data[p];data[p+2]=data[p];
   data[p+3]=Math.round(255*opacity);
  }
  context.putImageData(image,0,0);
  return canvas;
 }
 function colorize(base,palette){
  const canvas=document.createElement('canvas');canvas.width=base.width;canvas.height=base.height;
  const ctx=canvas.getContext('2d');
  ctx.drawImage(base,0,0);
  const image=ctx.getImageData(0,0,canvas.width,canvas.height),data=image.data;
  for(let i=0;i<data.length;i+=4){
   const light=data[i]/255;
   data[i]=mix(palette[0]*.77,255,light);
   data[i+1]=mix(palette[1]*.79,242,light);
   data[i+2]=mix(palette[2]*.92,220,light);
  }
  ctx.putImageData(image,0,0);
  return canvas;
 }
 function pose(id){
  const variant=Math.floor(seed(id,5)*palettes.length);
  return {variant,roll:(seed(id,7)-.5)*1.91,turn:seed(id,8)*TAU,flat:Math.cos(inclination)};
 }
 function armPoint(id,index,radius){
  const view=pose(id),angle=armAngle(radius/970)+index*Math.PI+view.turn;
  const x=Math.cos(angle)*radius,y=Math.sin(angle)*radius*view.flat;
  return {x:x*Math.cos(view.roll)-y*Math.sin(view.roll),y:x*Math.sin(view.roll)+y*Math.cos(view.roll)};
 }
 function create(ctx){
  let disk,miniDisk,cloud;
  const skins=new Map(),mips=new Map(),clouds=new Map();
  function paletteFor(variant){
   if(typeof variant==='number')return palettes[variant];
   if(variant==='neutral')return [148,165,178];
   const hue=Number(variant.slice(4)),chroma=.47,segment=hue/60;
   const secondary=chroma*(1-Math.abs(segment%2-1)),base=.71-chroma/2;
   return [[chroma,secondary,0],[secondary,chroma,0],[0,chroma,secondary],[0,secondary,chroma],
    [secondary,0,chroma],[chroma,0,secondary]][Math.floor(segment)%6].map(value=>(base+value)*255);
  }
  function sprite(variant,isDisk){
   const cache=isDisk?skins:clouds;
   if(!cache.has(variant)){
    if(isDisk)disk??=texture(512,true);
    else cloud??=texture(192,false);
    cache.set(variant,colorize(isDisk?disk:cloud,paletteFor(variant)));
   }
   return cache.get(variant);
  }
  function galaxy(id,x,y,radius,time,opacity=1,detail=true,hue=null){
   if(opacity<.012||radius<15)return;
   const view=pose(id);
   const variant=hue===-1?'neutral':Number.isFinite(hue)?'hue:'+Math.round(hue/24)*24%360:view.variant;
   ctx.save();ctx.globalAlpha*=opacity;ctx.translate(x,y);
   ctx.rotate(view.roll);ctx.scale(1,view.flat);
   ctx.rotate(view.turn+time*.000009);
   if(!detail&&!mips.has(variant)){
    miniDisk??=texture(160,true);
    mips.set(variant,colorize(miniDisk,paletteFor(variant)));
   }
   ctx.drawImage(detail?sprite(variant,true):mips.get(variant),-radius,-radius,radius*2,radius*2);
   if(detail&&radius>155&&opacity>.72){
    const mist=sprite(variant,false),alpha=ctx.globalAlpha;
    for(let i=0;i<4;i++){
     const phase=(time*.000016+i*.27+view.variant*.17)%1;
     const r=.28+phase*.51,a=armAngle(r)+(i%2)*Math.PI;
     const span=radius*(.21+phase*.13),x=Math.cos(a)*radius*r,y=Math.sin(a)*radius*r;
     ctx.globalAlpha=alpha*.22*Math.sin(phase*Math.PI);
     ctx.drawImage(mist,x-span/2,y-span*.32,span,span*.65);
    }
   }
   ctx.restore();
  }
  function nebula(id,x,y,radius,time,opacity,split=0,angle=0){
   if(radius<5||opacity<.015)return;
   const view=pose(id),image=sprite(view.variant,false);
   ctx.save();ctx.globalAlpha*=opacity;ctx.translate(x,y);ctx.rotate(angle+view.roll*.28+time*.000006);
   if(split>.06){
    const gap=radius*split*.74;
    ctx.drawImage(image,-radius-gap,-radius*.54,radius*1.22,radius*1.08);
    ctx.rotate(.18);
    ctx.drawImage(image,-radius*.22+gap,-radius*.65,radius*1.2,radius*1.25);
   }else ctx.drawImage(image,-radius,-radius*.73,radius*2,radius*1.46);
   ctx.restore();
  }
  const backgroundClouds=[[-27,.16,.26,.61,.10,-.38],[-15,.53,.39,.63,.13,.34],
   [-19,.89,.67,.57,.12,-.72],[-6,.22,.81,.45,.19,.22],[-12,.73,.10,.52,.14,-.52]];
  function deepSky(width,height,x,y,zoom,time){
   const extent=Math.max(width,height),close=smooth(.07,.32,zoom);
   ctx.save();ctx.globalCompositeOperation='screen';
   for(const [id,u,v,size,drift,angle] of backgroundClouds){
    const parallax=drift*1.6;
    const dx=Math.tanh(x*zoom/850)*width*parallax,dy=Math.tanh(y*zoom/640)*height*parallax;
    nebula(id,u*width-dx,v*height-dy,extent*size*(.79+close*.21),time,
     drift*(1.06-close*.54),0,angle);
   }
   ctx.restore();
  }
  return {galaxy,nebula,deepSky};
 }
 window.CinemaGalaxyArt={create,armPoint,smooth};
})();
