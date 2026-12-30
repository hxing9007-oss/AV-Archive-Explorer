import {loggias} from './loggias.js';
import {skyline} from './skyline.js';
import {frontage} from './frontage.js';
import {suites} from './suites.js';
import * as T from './three.module.min.js';
import {mergeGeometries} from './BufferGeometryUtils.js';
import {sector} from './plan.mjs';

// Curved asphalt sections share the promenade's metre-scaled texture coordinates.
function boulevards(f,city){
 const line=f.std(0xcbc7ab,.97),edge=f.std(0x878d90,.86);
 const circle=(r,width,y,m,a=0,span=Math.PI*2)=>{
  const g=new T.RingGeometry(r-width/2,r+width/2,Math.max(2,Math.ceil(span*r/2)),1,a,span).rotateX(-Math.PI/2);
  const {position:p,uv}=g.attributes;
  for(let i=0;i<p.count;i++)uv.setXY(i,p.getX(i),p.getZ(i));
  f.geo(g.translate(0,y,0),m);
 };
 // A dark tidal basin grounds the peninsula at long viewing distances.
 const water=new T.MeshStandardMaterial({color:0x364f7a,normalMap:f.road.normalMap,
  normalScale:new T.Vector2(.27,.08),fog:false,roughness:.46,metalness:.42});
 water.userData.shore=f.coast;
 water.defines={HARBOR_WATER:1};
 const sea=new T.PlaneGeometry(city.limit*10,city.limit*10).rotateX(-Math.PI/2);
 const uv=sea.attributes.uv;
 for(let i=0;i<uv.count;i++)uv.setXY(i,uv.getX(i)*100,uv.getY(i)*480);
 f.geo(sea.translate(0,-.62,0),water);
 const quay=f.std(0x526772,.89);
 f.geo(new T.CylinderGeometry(city.limit,city.limit,1,320,1,true).translate(0,-.36,0),quay);
 circle(city.limit-1.4,1.3,.16,edge);
 circle((city.limit+52)/2,city.limit-52,.127,f.paving);
 for(const [k,r] of city.rings.entries()){
  const half=k===0?6:4.6;
  // Pools of light are baked into the paving shader; distant lamps use one batch.
  for(let i=0;i<8;i++){
   const n=Math.round(r*sector/16);
   for(let j=0;j<n;j++){
    const a=sector*(i+(j+.5)/n),x=(r+half+.9)*Math.sin(a),z=(r+half+.9)*Math.cos(a);
    f.trim(edge,x,2.53,z,.119,4.88,.119);
    f.trim(f.bulb,x,5,z,.36,.18,1.16,a);
   }
  }
  circle(r,2*half,.155,f.road);
  for(let i=0;i<8;i++){
   const gap=5.6/r;
   for(const s of [-1,1]){
    circle(r+s*(half-.42),.105,.166,line,i*sector+gap,sector-2*gap);
    circle(r+s*(half+.14),.28,.18,edge,i*sector+gap,sector-2*gap);
   }
   for(let a=gap;a<sector-gap-2/r;a+=5.8/r)circle(r,.115,.165,line,i*sector+a,2.16/r);
  }
 }
 for(const [x,z,u,v] of city.roads){
  const len=Math.hypot(u-x,v-z),yaw=Math.atan2(u-x,v-z);
  const g=new T.PlaneGeometry(9,len).rotateX(-Math.PI/2).rotateY(yaw).translate((x+u)/2,.16,(z+v)/2);
  const {position:p,uv}=g.attributes;
  for(let i=0;i<p.count;i++)uv.setXY(i,p.getX(i),p.getZ(i));
  f.geo(g,f.road);
  for(let t=3;t<len;t+=5){
   const cx=x+(u-x)*t/len,cz=z+(v-z)*t/len;
   if(city.rings.some(r=>Math.abs(r-Math.hypot(cx,cz))<8))continue;
   f.trim(line,cx,.172,cz,.11,.008,2.2,yaw);
   for(const s of [-4,4])f.trim(line,cx+s*Math.cos(yaw),.17,cz-s*Math.sin(yaw),.09,.008,5,yaw);
  }
 }
 for(const path of city.links){
  const curve=new T.CatmullRomCurve3(path.map(([x,z])=>f.V(x,.176,z)));
  const vertices=[],uv=[],indices=[];
  for(let i=0;i<=64;i++){
   const centre=curve.getPointAt(i/64),dir=curve.getTangentAt(i/64);
   for(const side of [-1,1]){
    const p=centre.clone().addScaledVector(f.V(dir.z,0,-dir.x),side*2.04);
    vertices.push(...p.toArray());uv.push(p.x,p.z);
   }
   const a=i*2;
   if(i)indices.push(a-2,a,a-1,a-1,a,a+1);
  }
  const g=new T.BufferGeometry();
  g.setAttribute('position',new T.Float32BufferAttribute(vertices,3));
  g.setAttribute('uv',new T.Float32BufferAttribute(uv,2));g.setIndex(indices);g.computeVertexNormals();
  f.geo(g,f.road);
  for(const offset of [-1.88,1.88])f.floor(line,Math.sign(path[0][0])*26,.19,path[14][1]+offset,35,.082);
 }
 f.flush();
}

// Folded perimeter mesh. UVs carry bay number and floor; negative V denotes solid trim.
const ridge=new Map([[43,9],[50,11],[51,12],[74,9],[75,6],[83,14],[85,8],[115,10],
 [122,14],[123,9],[124,7],[125,11],[126,8],[158,7],[166,7],[167,12],[168,9]]);
export function levels(l){
 // Concentrate a few slender upper volumes on the two ridges already behind
 // the square. The cap is architectural; the occupied height follows lot weight.
 // Slot numbers, not changing ranks, keep the view corridor above the fountain.
 const shoulder=ridge.get(l.slot);
 if(shoulder&&l.zone>=2)return Math.min(15,shoulder+Math.round((l.floors-6)*.41));

 if(l.z>55&&l.zone===1)return 1+Math.floor(l.floors*.076);
 if(l.zone===1)return 2+Math.round(l.floors*(.079+.134*Math.abs(Math.sin(l.slot))));
 // Leave a low shoulder behind the central lantern along the harbour axis.
 const corridor=Math.abs(l.x*.954-l.z*.301);
 const skyline=l.z<0?Math.min(1,.31+Math.max(0,corridor-17)/52):1;
 return Math.max(3,Math.round(skyline*(l.floors*[.51,.91,.34,.6][l.style]*(.72+.29*Math.cos(l.slot*1.89))+
    Math.max(0,Math.sin(l.slot*4.34))**5*8)));
}
export function tower(f,l,kit){
 const {x,z,w,d,style,yaw}=l;
 const floors=levels(l);
 const pts=[],uv=[],colors=[],sin=Math.sin(yaw),cos=Math.cos(yaw);
 const tint=new T.Color([0x526c80,0x38546c,0x4e6a72,0x405575][style]);
 tint.multiplyScalar(.82+.22*Math.sin(l.slot*5.2));
 const trim=new T.Color([0xadc0c9,0xb0a492,0x7d96a0,0xd1c6ab][style]);
 function point(p,h,u,v,color){
  pts.push(x+p[0]*cos+p[1]*sin,h,z+p[1]*cos-p[0]*sin);
  uv.push(u,v);colors.push(color.r,color.g,color.b);
 }
 function ring(inset,shift){
  const width=w-inset*2,depth=d-inset*2;
  const radius=Math.min([1.26,.51,6.2,2.6][style],depth*.46,width*.46);
  const chamfer=style===3||l.slot%7===2;
  const path=[];
  for(let i=0;i<4;i++)for(let j=0;j<=4;j++){
   if(chamfer&&j>0&&j<4)continue;
   const a=(i+j/4)*Math.PI/2;
   path.push([shift+(i===0||i===3?1:-1)*(width/2-radius)+radius*Math.cos(a),
    (i<2?1:-1)*(depth/2-radius)+radius*Math.sin(a)]);
  }
  return path;
 }
 function band(lo,hi,y,h,v,v2,color){
  let u=l.slot*43;
  const at=(v,i)=>Array.isArray(v)?v[i]:v;
  for(let i=0;i<lo.length;i++){
   const j=(i+1)%lo.length;
   const end=u+Math.hypot(lo[i][0]-lo[j][0],lo[i][1]-lo[j][1])/1.37;
   point(lo[i],at(y,i),u,v,color);point(hi[i],at(h,i),u,v2,color);point(lo[j],at(y,j),end,v,color);
   point(hi[i],at(h,i),u,v2,color);point(hi[j],at(h,j),end,v2,color);point(lo[j],at(y,j),end,v,color);
   u=end;
  }
 }
 const facade=frontage(l,band);
 facade.podium();
 const base=ring(.53,0),lip=ring(-.34,0);
 band(base,base,.13,4.55,0,.999,tint);
 band(base,lip,4.55,4.56,-1,-1,trim);
 band(lip,lip,4.56,5,-1,-1,trim);
 if(!skyline(l,band,lip,floors))buildSetbackProfile();
 function buildSetbackProfile(){
  let last=lip,y=5,level=0;
  const firstTier=Math.ceil(floors*.56);
  const setbacks=style===3&&floors>=7?[firstTier,Math.ceil(floors*.8),floors]:[firstTier,floors];
  for(const end of new Set(setbacks)){
   const step=level?[.48,2.99,.89,level>firstTier?4.4:2.12][style]:.06;
   const shift=level?(style%2?1.24:-.42):0;
   const wall=ring(step,shift),top=y+3.36*(end-level);
   band(last,wall,y,y,-1,-1,trim);
   band(wall,wall,y,top,level+1,end+1,tint);
   const ledge=ring(step-.43,shift);
   facade.tier(wall,ledge,y,top,step,shift,level,end-level);
   band(wall,ledge,top,top,-1,-1,trim);
   band(ledge,ledge,top,top+.46,-1,-1,trim);
   last=ledge;y=top+.46;level=end;
  }
  if(!facade.roof(last,y,ring)){
   const crown=ring([4,3.2,4.9,4.1][style],style===1?1.54:0);
   band(last,crown,y-.03,y,-1,-1,trim);
   band(crown,crown,y,y+1.38,-1,-1,tint);
   last=crown;y+=1.38;
   const equipment=ring(style===2?5.42:6,style===3?-1.62:.23);
   band(last,equipment,y,y,-1,-1,tint);
   const lift=[.33,1.22,2.38,.68][style];
   if(l.zone<=2){
    const loc=(i,j,h)=>[x+i*cos+j*sin,h,z+j*cos-i*sin];
    const width=Math.max(2,w-12),depth=Math.max(2,d-12);
    const shift=style===3?-1.62:.23;
    const {ivory,slate,brass,vent}=kit;
    const beam=(m,i,j,h,a,b,c)=>f.trim(m,...loc(i,j,h),a,b,c,yaw);
    // Recessed plant deck, perimeter curb, louver banks and fan housings.
    const lid=y+lift;
    for(const side of [-1,1]){
     beam(brass,shift,side*depth*.39,lid+.14,width*.83,.27,.09);
     beam(slate,shift+side*width*.41,0,lid+.14,.1,.27,depth*.8);
     if(l.zone===1){
      // Cast parapet, recessed clerestory and a service walk around the lift core.
      const offset=style===1?1.54:0;
      const reach=Math.max(1,w*.5-[4,3.2,4.9,4.1][style]-1.4);
      const depthEdge=d*.5-[4,3.2,4.9,4.1][style];
      beam(ivory,offset,side*depthEdge,y-.07,reach*2,.14,.25);
      beam(brass,offset,side*depthEdge,y+.055,reach*2,.11,.14);
      if(width>4 && depth>4){
       for(let k=-1;k<=1;k++){
        const pos=loc(shift+k*width*.249,side*depth*.297,lid+.36);
        const radius=Math.min(.65,width*.097,depth*.11);
        f.instance(vent,ivory,...pos,radius,.49,radius);
        pos[1]+=.25;
        f.instance(vent,slate,...pos,radius*.82,.029,radius*.82);
        for(let j=-1;j<=1;j++)beam(brass,shift+k*width*.249,side*depth*.297+j*radius*.4,lid+.633,radius*1.45,.034,.047);
       }
      }
     }
    }
    if(style%2){
     for(let k=-5;k<=5;k++)beam(slate,shift,k*depth*.066,lid+.1,width*.78,.18,.126);
    }else{
     for(const dir of [-1,1]){
      const pos=loc(shift+dir*width*.19,0,lid+.17);
      const r=Math.min(depth*.32,width*.155);
      f.instance(vent,slate,...pos,r,.31,r);
      pos[1]+=.18;
      f.instance(vent,brass,...pos,r*.34,.08,r*.34);
      for(let k=-2;k<=2;k++)beam(slate,shift+dir*width*.19,k*r*.35,lid+.42,1.54*r,.08,.058);
     }
    }
   }
   band(equipment,equipment,y,y+lift,-1,-1,trim);
   last=equipment;y+=lift;
   band(last,last.map(()=>[0,0]),y,y,-1,-1,trim);
  }
 }
 const g=new T.BufferGeometry();
 for(const [name,values,size] of [['position',pts,3],['uv',uv,2],['color',colors,3]])g.setAttribute(name,new T.Float32BufferAttribute(values,size));
 g.computeVertexNormals();return g;
}

function glazing(f){
 const m=f.std(0xffffff,.56,.17,{vertexColors:true});
 m.defines={USE_UV:1};
 m.onBeforeCompile=s=>{
  suites(s,f);
  s.uniforms.bays={value:f.bays};
  s.uniforms.atelier={value:f.atelier};
  s.uniforms.roofTex={value:f.stone.map};
  s.fragmentShader='uniform sampler2D roofTex,bays,atelier;\n'+s.fragmentShader;
  s.fragmentShader=s.fragmentShader.replace('#include <opaque_fragment>',`
   vec3 N=inverseTransformDirection(normal,viewMatrix);
   vec3 E=inverseTransformDirection(normalize(vViewPosition),viewMatrix);
   vec2 suite=vec2(vUv.x*.5,vUv.y);
   vec3 behind=suiteView(suite,3.94,E,N);
   vec2 facadeUV=vUv/vec2(16.,6.);
   vec3 masonry=texture2D(bays,facadeUV).rgb;
   vec3 worldPt=cameraPosition-E*length(vViewPosition);
   // Shift the atlas per suite row without affecting mip selection.
   vec2 frost=vUv/vec2(16.,8.);
   vec2 phase=vec2(floor(16.*fract(0.69*floor(vUv.y))),0.)/vec2(16.,8.);
   vec3 office=textureGrad(atelier,frost+phase,dFdx(frost),dFdy(frost)).rgb;
   if(vUv.y < -2.5){
    float leaves=texture2D(roofTex,worldPt.xz*.67+worldPt.y*.22).r;
    outgoingLight=vec3(.022,.061,.023)*(.29+leaves*2.4)*(.86+.65*max(N.y,0.));
   }else if(vUv.y < -1.5){
    outgoingLight=vColor.rgb*(.89+.37*abs(N.z)+.39*smoothstep(.62,.86,sin(worldPt.y*1.8)));
   }else if(vUv.y>=0.){
    vec2 unit=fract(vUv);
    float shop=1.-step(1.,vUv.y);
    float edge=min(unit.x,1.-unit.x);
    float fin=smoothstep(.02,.06,edge);
    float floorMask=smoothstep(.1,.2,unit.y)*(1.-smoothstep(.89,.96,unit.y));
    float seed=fract(sin(dot(floor(suite),vec2(.735,7.11)))*1274.);
    float slot=fract(sin(floor(vUv.x/43.)*13.53)*394.);
    float pier=step(.78,fract(floor(vUv.x)*.2))*step(.57,slot);
    float window=fin*floorMask*(1.-.92*pier);
    float fresnel=pow(max(0.,1.-abs(dot(E,N))),3.);
    vec3 glass=outgoingLight*(.32+.61*fresnel)+vec3(.008,.017,.034);
    vec3 frame=outgoingLight*(.32+.52*slot)+vec3(.021,.016,.014);
    vec3 light=vec3(1.,.53,.21);
    float reveal=smoothstep(.035,.28,unit.y);
    float litRoom=smoothstep(.03,.24,behind.r);
    behind*=mix(vec3(.39,.31,.19),vec3(1.1,.99,.85),litRoom);
    behind*=mix(.36,2.42,seed)+shop*1.24;
    float profile=step(.46,slot);
    frame*=mix(vec3(.51,.6,.68),vec3(1.35,1.14,.83),profile);
    window*=1.-profile*.78*step(.67,fract(vUv.x*.25))*(1.-shop);
    glass*=vec3(.87,.84,.73);
    outgoingLight=mix(frame,glass+behind,window)*reveal;
    outgoingLight+=light*(shop*.48+.04)*smoothstep(.69,.98,unit.y);
    outgoingLight+=light*.17*pier*smoothstep(.46,.94,unit.y);
    vec3 plate=masonry*(.74+1.37*slot+.97*shop);
    plate+=vec3(.014,.023,.046)*(.55+fresnel);
    float facing=.68+.27*N.z+.14*N.x;
    float warmth=.18+.82*seed;
    plate*=mix(vec3(.48,.64,.96),vec3(1.21,1.04,.9),warmth);
    float mixPlate=smoothstep(20.,72.,length(vViewPosition));
    float tenant=fract(sin(floor(vUv.x/86.)*4.67+floor(vUv.y)*19.3)*6.428);
    // Give each floor a tenancy pattern with occasional linked bays.
    float fitout=fract(sin(dot(vec2(floor(vUv.x/5.),floor(vUv.y)),vec2(1.72,8.37)))*521.8);
    float occupied=smoothstep(.44,.68,seed*.46+tenant*.09+fitout*.45);
    float blackout=mix(.045,.91,occupied);
    // Preserve dark curtain wall between suites. Group ground lights in pairs.
    float bayLight=.46+.65*smoothstep(.18,.73,seed);
    plate*=mix(blackout*.76,bayLight,shop);
    plate+=vec3(.01,.026,.062)*pow(max(.0,N.z*.6+N.x*.8),4.);
    plate+=vec3(.014,.024,.045)*(.46+.54*N.z);
    float pilaster=1.-smoothstep(.015,.067,abs(fract(vUv.x*.25)-.5));
    plate=mix(plate,frame*.7,pilaster*step(.48,slot));
    outgoingLight=mix(outgoingLight,plate,mixPlate*.79)*facing;
    float transom=smoothstep(.68,.81,unit.y)*(1.-smoothstep(.86,.94,unit.y));
    // A luminous pelmet over set-back glazing, not a glow on the spandrel.
    float lamp=occupied*window*(.084+.53*transom)*(1.-shop);
    outgoingLight+=light*lamp*(.15+.86*fitout)*mixPlate;
    outgoingLight*=mix(.69,1.,smoothstep(.03,.21,edge));
    outgoingLight+=light*.29*shop*reveal*bayLight;
    outgoingLight+=vec3(.014,.032,.058)*(.4+.6*max(0.,N.x))*window;
    float studio=step(.36,slot);
    float occupancy=mix(.27,3.22,smoothstep(.23,.81,fitout));
    vec3 night=office*mix(vec3(.81,.89,1.),vec3(1.17,.96,.72),litRoom);
    night*=mix(.57,occupancy,smoothstep(.009,.084,office.r));
    night+=vec3(.009,.021,.041)*(.54+.6*fresnel+.43*N.x);
    night*=.82+.32*N.z;
    outgoingLight=mix(outgoingLight,night,(1.-shop)*(.54+.38*studio));
    // Long views lose the exposed clerestories in the atlas mip chain.
    // Sample the actual bay cadence analytically, with a sub-pixel roll-off.
    float terrace=smoothstep(.051,.21,fwidth(vUv.x));
    float tenants=smoothstep(.52,.83,.36*tenant+.64*seed);
    float clerestory=smoothstep(.54,.81,unit.y)*(1.-smoothstep(.83,.98,unit.y));
    float tower=smoothstep(13.,35.,worldPt.y);
    vec3 whitePoint=mix(vec3(1.,.51,.23),vec3(.59,.79,1.19),step(.63,fitout));
    outgoingLight*=vec3(.91,.89,1.02)*(.86+.29*slot);
    outgoingLight+=whitePoint*(.13+.62*clerestory)*tenants*window*(.57+.57*tower);
    outgoingLight+=whitePoint*tenants*.24*terrace*window;
    float crease=exp(-2.43*abs(worldPt.y-5.32));
    outgoingLight+=light*crease*.29*(.64+.36*seed);
    float eave=smoothstep(.02,.31,1.-unit.y);
    outgoingLight*=mix(.71,1.,eave);
    outgoingLight*=.64+.36*smoothstep(0.,14.,worldPt.y);
    outgoingLight+=light*vec3(1.,.78,.64)*shop*bayLight*pow(unit.y,6.)*.46;
   }else{
    outgoingLight*=.54+.21*max(N.y,0.);
    float azimuth=max(dot(N,normalize(vec3(.63,.4,.79))),0.);
    outgoingLight+=vec3(.039,.042,.073)*azimuth*azimuth;
    float pins=pow(.5+.5*cos(dot(worldPt.xz,vec2(1.5,.79))),4.);
    outgoingLight+=vec3(.39,.176,.068)*pins*exp(-abs(worldPt.y-6.))*(1.-abs(N.y));
    float kick=exp(-.47*abs(worldPt.y-4.8));
    outgoingLight+=vec3(.41,.17,.07)*kick*(.62+.38*N.z);
    if(N.y>.9){
     vec2 world=worldPt.xz;
     float patina=texture2D(roofTex,world*.16).r;
     vec2 seam=abs(fract(world*.62)-.5);
     float cut=smoothstep(.45,.496,max(seam.x,seam.y));
     outgoingLight*=.57+1.22*patina-.21*cut;
     outgoingLight+=vec3(.018,.024,.034)*patina;
    }
   }
   #include <opaque_fragment>`);
 };
 return m;
}

export function districts(f,scene,city,world,green){
 boulevards(f,city);
 loggias(f,city,levels);
 const blocks=new Map(),near=new Map(),glass=glazing(f);
 const bronze=f.finish(0xb69976,.58,.62),trim=f.finish(0xb6c4cd,.71,.51);
 const fascia=f.std(0x203343,.76),lamp=f.std(0xffddaa,.54,0,{emissive:0xffb468,emissiveIntensity:1.35});
 const outside=city.lots.filter(l=>l.zone);
 // The landscaped mid-block spine follows the rear setbacks. Keep the radial crossings clear.
 // Distant leaves use a single cutout shader and baked canopy colours.
 // They do not need the central plaza lamp, paving or water calculations.
 const foliage=(map,color)=>new T.MeshBasicMaterial({
  map,color,alphaTest:.29,alphaToCoverage:true,side:T.DoubleSide
 });
 const blossom=foliage(f.petals,0xffccdf),stem=foliage(f.zelkova,0x819681);
 const park=f.std(0x64805b,.97,0,{emissive:0x293425,emissiveIntensity:.34,map:f.stone.map,normalMap:f.stone.normalMap,normalScale:new T.Vector2(.35,.35)});
 const stone=f.std(0xb6b4a8,.77);
 for(const side of [-1,1]){
  for(const z of [0,23]){
   const x=side*61;
   const ring=f.rim(16,17,7);
   f.shell(f.bulb,x,z,ring,.418,.034,.021);
   for(let i=0;i<8;i++){
    const a=i*sector,px=x+7.3*Math.sin(a),pz=z+7.4*Math.cos(a);
    f.rod(stone,f.V(px,.36,pz),f.V(px,2.75,pz),.055);
    f.geo(new T.SphereGeometry(.19,8,6).translate(px,2.75,pz),f.bulb);
   }
   f.shell(stone,x,z,ring,.13,.28,0,true);
   f.shell(park,x,z,ring,.408,.046,-.35,true);
   world.solids.push({x,z,width:16,depth:17});
   // Scatter a broken understory below the canopies, not an opaque lawn.
   for(let i=0;i<246;i++){
    const a=i*2.39996+side*.8,r=Math.sqrt(i/246)*6.29;
    const h=.6+.29*Math.sin(a*3.1)+.23*Math.cos(r*.72);
    const q=new T.Quaternion().setFromEuler(new T.Euler(.43+.23*(i%6),a,.52,'YXZ'));
    const c=new T.Color(.53+h*.24,.45+.26*Math.cos(5*a)*h,.28+h*.27);
    f.instance(green.spray,i%17?stem:blossom,x+r*Math.sin(a),.61+.28*h,z+r*Math.cos(a),
     1.46,1.8*h+.44,1,q,c);
   }
   // Understorey in three arcs leaves gaps between the larger trees.
   for(let i=0;i<114;i++){
    const a=i*2.39996,rad=6.44+.45*Math.sin(i*3.62);
    if(Math.sin(3*a+z*.8)<-.58)continue;
    const px=x+rad*Math.sin(a),pz=z+rad*Math.cos(a);
    const tint=new T.Color(.28,.42+.15*Math.sin(a),.22);
    f.instance(green.spray,i%6?stem:blossom,px,.88+.16*Math.cos(a*6),pz,
     1.35,1.27,1,new T.Quaternion().setFromEuler(new T.Euler(.47+i*.39,a,i*.83)),tint);
   }
   for(let i=0;i<10;i++){
    const a=i*2.4+side+z*.4,r=Math.sqrt(i/10)*5.85;
    const tx=x+r*Math.cos(a),tz=z+r*Math.sin(a),h=4.41+1.1*Math.sin(4*a)+(i===0?2.76:0);
    const branch=f.V(tx+.28*Math.cos(a),h*.57,tz+.22*Math.sin(a));
    f.rod(green.bark,f.V(tx,.45,tz),branch,.132);
    for(let j=0;j<6;j++){
     const b=a+j*2.4;
     const p=f.V(tx+1.13*Math.sin(b),h+j*.29,tz+1.29*Math.cos(b));
     f.rod(green.bark,branch,p,.058);
     for(let k=0;k<6;k++){
      const t=k*2.4+j;
      const flower=(i+z)%3===0;
      const tint=flower?new T.Color(.83,.58,.64):new T.Color(.38+j*.061,.45+j*.07,.31);
      f.instance(green.spray,flower?blossom:stem,p.x+.66*Math.cos(t),p.y+.51*Math.sin(t*2),p.z+.67*Math.sin(t),
       2.51,2.17,1,new T.Quaternion().setFromEuler(new T.Euler(.3+k*.72,t,j*.62,'YXZ')),tint);
     }
    }
   }
  }
 }
 const trunk=new T.CylinderGeometry(.064,.16,4.13,6);
 for(const [index,r] of city.rings.entries()){
  for(let a=.105;a<Math.PI*2;a+=8.73/(r+35)){
   const rad=r+34+1.23*Math.sin(a*91);
   if(Math.abs(Math.sin(a*4))*rad<37&&index<city.rings.length-1)continue;
   const x=rad*Math.sin(a),z=rad*Math.cos(a);
   const h=3.72+.46*Math.cos(a*31);
   f.instance(trunk,green.bark,x,2.12,z,1,1,1);
   world.solids.push({x,z,width:.24,depth:.24});
   const sprays=index===0?19:11;
   for(let i=0;i<sprays;i++){
    const theta=i*2.4,spread=Math.sqrt(1-i/sprays)*1.43;
    const tilt=new T.Quaternion().setFromEuler(new T.Euler(i*.56,theta,i*.23));
    f.instance(green.spray,stem,x+Math.sin(theta)*spread,h+i*2.35/sprays,z+Math.cos(theta)*spread,
      2.13,2.27,1,tilt,new T.Color(.38+i*.024,.55,.36));
   }
  }
 }
 f.flush();
 for(const l of city.lots){
  world.solids.push({x:l.x,z:l.z,width:l.w,depth:l.d,angle:-l.yaw});
  if(!l.zone)continue;
  for(const side of [-1,1]){
   const dx=side*(l.w/2-1.6),dz=l.d/2+1.87;
   // The existing planter collision footprint doubles as the tree anchor.
   // Retain a branching skeleton in the first two districts when detail unloads.
   if(l.zone<=2){
    const u=l.x+Math.cos(l.yaw)*dx+Math.sin(l.yaw)*dz;
    const v=l.z+Math.cos(l.yaw)*dz-Math.sin(l.yaw)*dx;
    const flower=(l.slot+side)%4===0;
    const h=flower?4.15:4.6+.67*Math.sin(l.slot+side);
    f.instance(trunk,green.bark,u,2.13,v,1,1,1);
    f.trim(stone,u,.39,v,2.18,.51,2.23,l.yaw);
    f.trim(park,u,.65,v,1.99,.043,2.05,l.yaw);
    for(let j=0;j<5;j++){
     const a=j*2.4+l.slot,ex=u+Math.sin(a),ez=v+Math.cos(a);
     f.rod(green.bark,f.V(u,2.3,v),f.V(ex,h-.7,ez),.049);
     for(let k=0;k<4;k++){
      const b=a+k*1.33;
      f.instance(green.spray,flower?blossom:stem,ex+.39*Math.sin(b),h+.41*Math.sin(k*4+j),ez+.39*Math.cos(b),
       2.24,2.19,1,new T.Quaternion().setFromEuler(new T.Euler(.59+k*.61,b,j*.52,'YXZ')));
     }
    }
   }
   world.solids.push({x:l.x+Math.cos(l.yaw)*dx+Math.sin(l.yaw)*dz,
    z:l.z+Math.cos(l.yaw)*dz-Math.sin(l.yaw)*dx,width:2.18,depth:2.23,angle:-l.yaw});
  }
  const id=l.zone+':'+Math.floor((Math.atan2(l.x,l.z)+Math.PI)/sector);
  if(!blocks.has(id))blocks.set(id,[]);
  blocks.get(id).push(l);
 }
 // Keep a single inexpensive silhouette mesh per sector in the overview.
 const kit={
  brass:f.finish(0xb99b75,.49,.66),slate:f.finish(0x454f5a,.75,.19),
  ivory:f.finish(0xefe5d3,.81,.09),vent:new T.CylinderGeometry(1,1,1,18)
 };
 for(const lots of blocks.values()){
  const parts=lots.map(l=>tower(f,l,kit));
  const mesh=new T.Mesh(mergeGeometries(parts),glass);
  parts.forEach(g=>g.dispose());scene.add(mesh);
  mesh.layers.enable(2);mesh.geometry.computeBoundingSphere();
 }
 f.flush();
 const cylinder=new T.CylinderGeometry(.08,.145,3.94,7);
 // One shared lobby surface for near façades. Image stays on the existing
 // texture cache when a sign and its local detail group leave the view.
 const lobby=new T.PlaneGeometry(4.27,3.06);
 const aperture=lobby.attributes.uv;
 for(let i=0;i<aperture.count;i++)aperture.setX(i,.266+.468*aperture.getX(i));
 const recess=new T.MeshBasicMaterial({map:f.foyer,color:new T.Color(1.46,1.38,1.26)});
 function details(l){
  const node=new T.Group(),{w,d,style}=l,b=d/2;
  node.rotation.y=l.yaw;node.position.set(l.x,0,l.z);
  const finish=style%2?bronze:trim;
  const batches=new Map();
  const bar=new T.BoxGeometry();
  function add(shape,m,x,y,z,width,height,depth,rot=0){
   if(!batches.has(m))batches.set(m,{shape,matrices:[]});
   batches.get(m).matrices.push(new T.Matrix4().compose(f.V(x,y,z),
    typeof rot==='number'?new T.Quaternion().setFromAxisAngle(f.V(0,1,0),rot):rot,f.V(width,height,depth)));
  }
  const beam=(...args)=>add(bar,...args);
  const high=Math.ceil(levels(l)*.56)*3.36;
  for(const s of [-1,1]){
   for(let i=0;i<4;i++){
    const x=s*(2.21+i*.23);
    beam(finish,x,2.36,b,.092,4.47,.72);
    if(!i)beam(lamp,x,2.36,b+.38,.044,4.36,.035);
   }
   for(const u of [.042,1.57,2.03])beam(fascia,s*u,1.79,b-.17,.077,3.06,.118);
   for(const h of [.28,2.78,3.29])beam(finish,s*1.02,h,b-.13,2.07,.069,.128);
   beam(lamp,s*.99,3.22,b-.096,1.92,.032,.055);
   beam(bronze,s*.24,1.43,b-.045,.048,1.18,.16);
   for(let i=0;i<3;i++){
    const x=s*(1+i*1.75);
    if(style===2||style===0)beam(finish,x,5+high/2,b+.15,.115,high,.52);
    else beam(finish,x,2.3,-b,.18,4.36,.42);
   }
   const tx=s*(w/2-1.6),tz=b+1.87;
   if(l.zone>2)beam(f.stone,tx,.39,tz,2.18,.51,2.23);
   beam(bronze,tx,.66,tz,2.19,.043,2.25);
   beam(lamp,tx,.53,tz+1.13,1.88,.032,.02);
   if(l.zone>2)add(cylinder,green.bark,tx,2.48,tz,1,1,1);
   const shoots=l.zone<=2?32:52;
   for(let i=0;i<shoots;i++){
    const a=i*2.4,h=i/shoots,r=Math.sqrt(1-h)*1.46;
    add(green.spray,l.zone<=2&&(l.slot+s)%4===0?blossom:stem,tx+r*Math.cos(a),3.33+2.5*h+.31*Math.sin(i),tz+r*Math.sin(a),1.52,1.61,1,
     new T.Quaternion().setFromEuler(new T.Euler(i*.84,a,i*.4)));
   }
   const lx=s*(w/2-4.1);
   beam(fascia,lx,2.43,b+3.05,.11,4.62,.11);
   beam(lamp,lx,4.64,b+3.24,.17,.14,.55);
  }
  const portal=new T.Mesh(lobby,recess);
  portal.position.set(0,1.79,b-.405);node.add(portal);
  beam(fascia,0,3.98,b+.21,7.74,1.06,.53);
  beam(finish,0,3.37,b+.92,7.92,.15,2.18);
  beam(lamp,0,3.28,b+1.93,7.8,.05,.043);
  if(style%2)for(let i=1;i<Math.ceil(levels(l)*.56);i++){
   beam(finish,0,5+i*3.36,b+.16,w-4,.16,.64);
  }
  for(const [m,{shape,matrices}] of batches){
   const instance=new T.InstancedMesh(shape,m,matrices.length);
   matrices.forEach((v,i)=>instance.setMatrixAt(i,v));node.add(instance);
  }
  const c=document.createElement('canvas');c.width=1024;c.height=128;
  const g=c.getContext('2d');g.fillStyle='#17232d';g.fillRect(0,0,1024,128);
  g.fillStyle='#ffe9c7';g.textAlign='center';g.font='500 76px Georgia';g.fillText(l.tenant.name,512,89,976);
  const map=new T.CanvasTexture(c);map.colorSpace=T.SRGBColorSpace;map.anisotropy=4;
  const name=new T.Mesh(new T.PlaneGeometry(7.58,.95),new T.MeshBasicMaterial({map}));
  name.position.set(0,3.98,b+.483);node.add(name);scene.add(node);
  return ()=>{
   scene.remove(node);node.children.forEach(m=>{if(m.isInstancedMesh)m.dispose()});
   bar.dispose();name.geometry.dispose();name.material.dispose();map.dispose();
  };
 }
 return (pos,film=false)=>{
  for(const l of outside){
   const distance=(pos.x-l.x)**2+(pos.y-2)**2+(pos.z-l.z)**2;
   if(distance<(film?81:58)**2&&!near.has(l))near.set(l,details(l));
   if(distance>(film?94:72)**2&&near.has(l)){near.get(l)();near.delete(l)}
  }
 };
}
