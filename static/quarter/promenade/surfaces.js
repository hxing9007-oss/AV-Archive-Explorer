import * as T from '../three.module.min.js';

// The shared radiance probe is complete before the shop glass enters the scene.
// Project onto the same opposite frontage at all view distances.
function glass(f,probe){
 const m=new T.MeshStandardMaterial({color:0x506a77,transparent:true,depthWrite:false,
  opacity:.25,metalness:.18,roughness:.14,normalMap:f.stone.normalMap,normalScale:new T.Vector2(.012,.009)});
 m.onBeforeCompile=shader=>{
  shader.uniforms.promenadeProbe=probe;
  shader.fragmentShader='uniform samplerCube promenadeProbe;\n'+shader.fragmentShader.replace('#include <opaque_fragment>',`
   vec3 eye=normalize(vViewPosition);
   vec3 ray=inverseTransformDirection(reflect(-eye,normal),viewMatrix);
   vec3 pt=cameraPosition-inverseTransformDirection(eye,viewMatrix)*length(vViewPosition);
   vec3 wall=mix(vec3(-28.,.14,-57.),vec3(28.,45.,49.),step(vec3(0.),ray));
   vec3 dist=abs(wall-pt)/max(vec3(.0001),abs(ray));
   vec3 hit=pt+ray*min(min(dist.x,dist.z),dist.y);
   vec3 projected=normalize(hit-vec3(0.,8.,0.));
   vec3 refl=textureLod(promenadeProbe,mix(ray,projected,.86),.58).rgb;
   float grazing=pow(1.-clamp(dot(eye,normal),0.,1.),3.);
   float top=smoothstep(2.78,4.12,pt.y);
   float smudge=texture2D(normalMap,vNormalMapUv*vec2(1.36,.71)).x-.5;
   outgoingLight=vec3(.015,.046,.065)+refl*vec3(.88,1.03,1.25)*(.8+.21*top)
    +reflectedLight.directSpecular+.026*smudge;
   float cabinet=smoothstep(.6,.75,pt.x-(pt.z<0.?28.:27.));
   diffuseColor.a=clamp(.246+grazing*.47+top*.193+.08*smudge,.18,.82)*(1.-.53*cabinet);
   #include <opaque_fragment>`);
 };
 m.customProgramCacheKey=()=> 'promenade-glass-1';
 return m;
}

// A warm grazing light lifts the lower branches. The upper shoots still take
// the cooler skylight, with a soft transmitted component on back-facing leaves.
function treeMaterial(name,f){
 const bark=name==='Cambium',flowers=name==='PetalTwig',cutout=name==='Twig'||flowers;
 const base=f.trunk||f.stone;
 const m=new T.MeshStandardMaterial({
  vertexColors:true,roughness:.94,...(bark?{
   color:0xb99373,map:base.map,normalMap:base.normalMap,roughnessMap:base.roughnessMap,
   normalScale:new T.Vector2(.72,.68),defines:{STREET_BARK:1}
  }:{side:T.DoubleSide,map:flowers?f.petals:cutout?f.zelkova:null,alphaTest:cutout?.29:0,alphaToCoverage:cutout,
      color:flowers?new T.Color(3.32,1.953,3.24):0xffffff})
 });
 m.customProgramCacheKey=()=> 'promenade-tree-1';
 m.onBeforeCompile=shader=>{
  shader.fragmentShader=shader.fragmentShader.replace('#include <opaque_fragment>',`
   vec3 N=inverseTransformDirection(normal,viewMatrix);
   vec3 V=inverseTransformDirection(normalize(vViewPosition),viewMatrix);
   vec3 P=cameraPosition-V*length(vViewPosition);
   float crown=smoothstep(2.38,6.91,P.y);
   float lower=exp(-.69*abs(P.y-1.34));
   float soil=smoothstep(.498,.84,P.y);
   vec3 upLight=vec3(1.,.573,.27)*(.36+lower*1.06);
   #ifdef STREET_BARK
    outgoingLight=outgoingLight*.79+diffuseColor.rgb*(upLight+vec3(.26,.31,.42));
   #else
    float edge=pow(1.-abs(dot(N,V)),2.);
    float back=max(0.,dot(V,normalize(vec3(.52,-.74,-.41))));
    float holes=.57+.43*sin(P.x*3.7+P.y)*cos(P.z*3.1+P.y);
    vec3 sky=vec3(.37,.53,.72)*(.35+crown+.7*back);
    outgoingLight=outgoingLight*(.45+.44*crown)+diffuseColor.rgb*
     (sky+upLight*(.48+holes+.34*edge))*(.84+.38*edge);
   #endif
   outgoingLight*=.53+.47*soil;
   #include <opaque_fragment>`);
 };
 return m;
}

// Contact falls off over centimetres. Keep this lighting local to the loose
// stonework, leaving the plaza light field and the road materials untouched.
function hardscape(name,f,textures){
 const soil=name==='Loam',source=soil?f.road:(textures.granite||f.stone);
 const m=new T.MeshStandardMaterial({
  vertexColors:true,roughness:.97,map:source.map,normalMap:source.normalMap,
  normalScale:new T.Vector2(soil?.63:.38,soil?.63:.38),roughnessMap:source.roughnessMap,
  defines:soil?{BED_MULCH:1}:{}
 });
 m.customProgramCacheKey=()=> 'promenade-hardscape-1';
 m.onBeforeCompile=shader=>{
  shader.fragmentShader=shader.fragmentShader.replace('#include <opaque_fragment>',`
   vec3 P=cameraPosition-inverseTransformDirection(normalize(vViewPosition),viewMatrix)*length(vViewPosition);
   vec2 p=P.xz;
   vec3 gold=vec3(1.,.583,.292);
   vec2 bed=abs(p-vec2(23.85,23.7));
   bed.y=abs(bed.y-12.3);
   float planter=length(max(vec2(0.),bed-vec2(.31,1.15)))-.93;
   #ifdef BED_MULCH
    float spot=length(vec2(p.x-23.73,bed.y-1.548));
    float shade=.61+.39*smoothstep(.05,.67,abs(planter));
    outgoingLight=(outgoingLight*.91+diffuseColor.rgb*vec3(1.16,1.05,.81)
      +gold*(.043*exp(-6.*spot)+.147*exp(-22.*abs(spot-.118))))*shade;
   #else
    bool library=p.y<0.;
    float dx=(library?28.:27.)-p.x;
    float u=abs(p.y-(library?-23.:22.));
    float stepEdge=length(max(vec2(0.),vec2(dx-1.12,u-2.19)));
    float pier=min(abs(u-2.075),min(abs(u-7.15),abs(u-12.18)));
    float post=length(vec2(p.x-22.46,min(abs(p.y-15.62),abs(p.y-29.83))));
    if(library){
     post=length(vec2(p.x-23.94,min(abs(p.y+31.36),abs(p.y+15.91))));
     pier=min(abs(u-2.075),min(abs(u-6.96),min(abs(u-10.42),abs(u-14.74))));
     planter=min(length(p-vec2(25.909,-27.)),min(length(p-vec2(25.141,-20.5)),
       length(p-vec2(24.243,-14.))))-.71;
    }
    float facing=exp(-.65*max(0.,dx));
    float fixture=exp(-.247*post*post);
    float shadow=1.-.64*exp(-12.*abs(planter+.043));
    shadow*=1.-.72*exp(-14.*stepEdge);
    shadow*=1.-.69*exp(-9.*max(0.,post-.19));
    shadow*=1.-.44*exp(-14.*max(0.,dx-.46))*exp(-1.33*pier);
    shadow*=1.-.32*exp(-12.*abs(p.x-22.02));
    shadow*=.67+.33*smoothstep(0.,1.57,planter);
    float n=texture2D(normalMap,vNormalMapUv*2.43).r;
    float warm=.17+(.75+.63*exp(-.65*pier))*facing+.69*fixture
      +.26*exp(-.27*u*u-1.38*abs(dx-1.56))+.28*exp(-2.48*abs(planter));
    vec3 skylight=vec3(.474,.531,.793)*(.52+.48*min(dx*.38,1.));
    outgoingLight=(outgoingLight*.74+diffuseColor.rgb*(skylight+gold*(warm*1.85))+
      gold*(.008+.026*n)*warm)*shadow*(.78+.44*n);
   #endif
   #include <opaque_fragment>`);
 };
 return m;
}

export function finishes(f,textures,probe){
 const shared=new Map();
 const load=(name,opts)=>new T.MeshStandardMaterial({name,vertexColors:true,...opts});
 const stone=textures.granite||{map:f.stone.map,roughnessMap:f.stone.roughnessMap,normalMap:f.stone.normalMap};
 const marble=textures.marble||stone,wood=textures.walnut||stone;
 const profiles={
  Alloy:{metalness:.87,roughness:.31,envMapIntensity:.48,normalMap:f.stone.normalMap,normalScale:new T.Vector2(.037,.012),defines:{SHOP_ALLOY:1}},
  Coat:{metalness:.19,roughness:.43,normalMap:f.stone.normalMap,normalScale:new T.Vector2(.033,.033)},
  Mineral:{...stone,roughness:1,normalScale:new T.Vector2(.31,.31),defines:{SHOP_PLINTH:1}},
  Ashlar:{...marble,roughness:.87,normalScale:new T.Vector2(.5,.5)},
  Joinery:{...wood,roughness:.76,normalScale:new T.Vector2(.37,.37)},
  Display:{roughness:.49,metalness:.04,normalMap:stone.normalMap,
   normalScale:new T.Vector2(.067,.067),defines:{WINDOW_OBJECT:1}},
  Binding:{map:textures.foil,roughness:.66,metalness:.09,defines:{BOOK_CLOTH:1}}
 };
 function get(name){
  if(shared.has(name))return shared.get(name);
  let m;
  if(name==='Pane')m=glass(f,probe);
  else if(['Cambium','Twig','PetalTwig','Leaf'].includes(name))m=treeMaterial(name,f);
  else if(['Pavior','Loam'].includes(name))m=hardscape(name,f,textures);
  else if(name==='Light')m=new T.MeshBasicMaterial({vertexColors:true,color:new T.Color(4.1,3.07,2.34)});
  else{
   m=load(name,profiles[name]);
   m.customProgramCacheKey=()=> 'promenade-millwork-1';
   m.onBeforeCompile=shader=>{
    shader.uniforms.promenadeProbe=probe;
    shader.fragmentShader='uniform samplerCube promenadeProbe;\n'+shader.fragmentShader;
    shader.fragmentShader=shader.fragmentShader.replace('#include <roughnessmap_fragment>',`
     #include <roughnessmap_fragment>
     roughnessFactor=clamp(roughnessFactor,.295,.96);`)
     .replace('#include <map_fragment>',`
      #ifdef BOOK_CLOTH
       float stamping=texture2D(map,vMapUv).r;
       vec3 title=dot(vColor.rgb,vec3(.333))<.28?vec3(.93,.668,.29):vec3(.03,.015,.013);
       float weave=.975+.025*sin(vMapUv.x*13880.)*sin(vMapUv.y*8160.);
       diffuseColor.rgb=mix(diffuseColor.rgb*weave,title,stamping);
      #else
       #include <map_fragment>
      #endif`)
     .replace('#include <opaque_fragment>',`
      vec3 N=inverseTransformDirection(normal,viewMatrix);
      vec3 V=inverseTransformDirection(normalize(vViewPosition),viewMatrix);
      vec3 pt=cameraPosition-V*length(vViewPosition);
      float depth=pt.x-(pt.z<0.?28.:27.);
      float u=abs(pt.z-(pt.z<0.?-23.:22.));
      float soffit=1.-smoothstep(4.92,5.41,pt.y);
      float baseAO=.6+.4*smoothstep(.144,.39,pt.y);
      float windowLight=smoothstep(-.32,.82,depth);
      float spots=pow(.5+.5*cos(u*1.312),3.);
      float wall=exp(-abs(depth+.28)*1.31);
      float kick=exp(-abs(pt.y-.48)*2.1);
      float shaft=exp(-abs(pt.y-2.39)*1.12);
      float trim=exp(-abs(pt.y-3.49)*3.71);
      float pool=exp(-abs(pt.y-1.24)*1.2);
      vec3 warm=vec3(1.,.59,.304);
      vec3 fill=vec3(.138,.172,.273)+warm*(.076+windowLight*(.31+pool*.49)
        +wall*(.12+.112*spots+.54*shaft+.26*trim+.17*kick))*soffit;
      vec3 ray=reflect(-V,N);
      float heightLight=.74+.26*N.y;
      float pierDist=min(abs(u-2.075),min(abs(u-7.15),abs(u-12.18)));
      if(pt.z<0.)pierDist=min(abs(u-2.075),min(abs(u-6.96),min(abs(u-10.42),abs(u-14.74))));
      float recess=.31*exp(-5.*abs(pierDist-.32))*smoothstep(-.6,.1,depth);
      float cove=.42*exp(-3.1*abs(pt.y-3.39))*(1.-smoothstep(1.9,2.44,u));
      float darken=(1.-recess)*(1.-cove);
      outgoingLight=(outgoingLight*.88+diffuseColor.rgb*fill*heightLight)*darken;
      // Give each raised dish a soft footprint on the display slab. Rear
      // lighting reaches the top glaze and recedes under the lip of the dish.
      if(pt.z>24.8&&pt.z<28.6&&depth>.65&&depth<1.81){
       float plate=length(vec2(mod(pt.z-26.647,.773)-.3865,depth-1.117));
       float under=1.-smoothstep(1.065,1.101,pt.y);
       outgoingLight*=1.-under*(.38*exp(-plate*5.6)+.4*exp(-plate*plate*79.));
      }
      if(depth>.34&&depth<2.16&&pt.y<.44&&u>2.56){
       outgoingLight*=.38+.53*smoothstep(.02,.39,abs(depth-1.11)-.377);
      }
      #ifdef WINDOW_OBJECT
       if(pt.z>0.&&pt.y<1.56){
        float facet=.52+.36*N.y+.12*N.z;
        float crumb=texture2D(normalMap,vNormalMapUv*13.7).g;
        float sheen=pow(max(dot(N,normalize(vec3(-.51,.77,.41)+V)),0.),24.);
        outgoingLight=outgoingLight*(.53+.59*facet)*(.77+.46*crumb)
          +vec3(1.,.697,.417)*(.142*sheen+.017*facet);
        outgoingLight*=.68+.32*smoothstep(1.1,1.16,pt.y);
       }
      #endif
      if(pt.z< -25.8&&pt.z> -29.25&&depth>.73&&depth<1.68&&pt.y>.896&&pt.y<2.57){
       float band=fract((pt.y-.939)/.504);
       float foot=smoothstep(.047,.244,band);
       float cover=1.-smoothstep(.78,.962,band);
       float shade=.3+.7*min(foot,cover);
       outgoingLight*=shade*mix(1.,.54,smoothstep(1.06,1.39,depth));
       outgoingLight+=diffuseColor.rgb*warm*.29*exp(-abs(depth-1.01)*6.);
      }
      #ifdef SHOP_ALLOY
       vec3 reflection=textureLod(promenadeProbe,ray,1.85).rgb;
       float grain=texture2D(normalMap,vNormalMapUv*vec2(1.7,32.)).r;
       float rim=pow(1.-max(dot(V,N),.0),4.);
       float streak=exp(-31.*abs(ray.y-.51))+.43*exp(-22.*abs(ray.y+.28));
       float pins=pow(.5+.5*cos(ray.z*18.),14.)*exp(-1.57*abs(ray.y));
       vec3 glint=vec3(.04,.07,.15)*smoothstep(-.04,.8,ray.y)
        +warm*(.057+1.86*streak+.57*pins+.49*rim);
       outgoingLight=outgoingLight*.36+diffuseColor.rgb*(glint+reflection*.86)*(.79+.4*grain);
      #endif
      #ifdef SHOP_PLINTH
       outgoingLight+=vColor.rgb*vec3(.285,.287,.306)*(.84+.43*N.y)
        *(.35+1.1*texture2D(normalMap,vNormalMapUv*4.).g);
      #endif
      outgoingLight*=baseAO*(.84+.16*smoothstep(.01,.66,5.38-pt.y));
      #include <opaque_fragment>`);
   };
  }
  m.name=name;
  shared.set(name,m);
  return m;
 }
 return {get,dispose(){for(const m of shared.values())m.dispose();shared.clear();}};
}
