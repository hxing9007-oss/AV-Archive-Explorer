import * as T from './three.module.min.js';

// Sky luminance retains the cloud structure of the local panorama.
export function duskSky(scene,texture,coast){
 const sky=new T.Mesh(new T.SphereGeometry(285,48,32),new T.ShaderMaterial({
  uniforms:{shore:{value:coast},atlas:{value:texture}},side:T.BackSide,depthWrite:false,
  vertexShader:`varying vec3 ray;
   void main(){ray=position;gl_Position=projectionMatrix*vec4(mat3(viewMatrix)*position,1.);gl_Position.z=gl_Position.w;}`,
  fragmentShader:`varying vec3 ray;uniform sampler2D atlas,shore;
   void main(){
    vec3 d=normalize(ray);
    vec2 uv=vec2(fract(0.5+(atan(d.z,d.x)+1.7)/6.2831853),0.5+asin(max(.012,d.y))/3.14159);
    float cloud=dot(texture2D(atlas,uv).rgb,vec3(.22,.67,.11));
    float h=max(d.y,0.);
    vec3 blue=mix(vec3(.136,.185,.37),vec3(.012,.032,.092),smoothstep(.03,.85,h));
    vec3 sunset=vec3(.52,.147,.138)*exp(-h*7.)*pow(max(-d.z,0.),3.);
    vec3 sky=(blue+sunset*vec3(.97,.88,1.4))*(.14+cloud*.76);
    float a=atan(d.z,d.x);
    // Mirrored sectors meet at identical coastal silhouettes.
    float az=1.-abs(mod((a+1.57)*.63661977+.415,2.)-1.);
    float elev=asin(d.y);
    vec3 coast=texture2D(shore,vec2(az,.425+elev*2.4)).rgb;
    sky=mix(coast*vec3(.89,.79,.64)+vec3(.035,.036,.052)
       +vec3(.59,.14,.078)*smoothstep(.026,.118,elev)*pow(max(.0,d.x*.34-d.z*.94),16.),sky,smoothstep(.135,.236,elev));
    gl_FragColor=vec4(sky,1.);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
   }`
 }));
 sky.material.depthFunc=T.LessEqualDepth;sky.frustumCulled=false;sky.renderOrder=20;scene.add(sky);
 scene.environment=texture;scene.environmentIntensity=.2;
 scene.environmentRotation.y=1.7;
 scene.fog=new T.FogExp2(0x6379a0,.00525);
 scene.add(new T.HemisphereLight(0x9ec6ff,0x8291a8,.92));
 const accent=new T.PointLight(0xffc588,41,11,2);
 accent.position.set(-2.5,1.55,-45.2);scene.add(accent);
}

// Shared analytic pools avoid one additional lighting pass per lamp and shop.
export const lampStations=[-30,-8,14,36];
export function streetLight(material){
 material.customProgramCacheKey=()=> 'dusk-mineral-v2';
 material.onBeforeCompile=shader=>{
  if(material.userData.precinct){
   const {map,extent}=material.userData.precinct;
   shader.uniforms.lightPlan={value:map};
   shader.uniforms.lightExtent={value:extent};
   shader.fragmentShader='uniform sampler2D lightPlan;uniform float lightExtent;\n'+shader.fragmentShader;
  }
  if(material.userData.shore){
   shader.uniforms.coastMap={value:material.userData.shore};
   shader.fragmentShader='uniform sampler2D coastMap;\n'+shader.fragmentShader;
  }
  if(material.userData.reflected){
   Object.assign(shader.uniforms,material.userData.reflected);
   shader.fragmentShader='uniform sampler2D canalMap; uniform mat4 canalVP;\n'+shader.fragmentShader;
  }
  shader.vertexShader='varying vec3 blockPos;\n'+shader.vertexShader.replace('#include <project_vertex>',`
   vec4 localPt=vec4(transformed,1.);
   #ifdef USE_INSTANCING
    localPt=instanceMatrix*localPt;
   #endif
   blockPos=(modelMatrix*localPt).xyz;
   #include <project_vertex>`);
  if(material.defines?.CAST_METAL){
   shader.fragmentShader=shader.fragmentShader.replace('#include <roughnessmap_fragment>',`
    #include <roughnessmap_fragment>
    float grain=texture2D(roughnessMap,vRoughnessMapUv*vec2(2.,18.)).g;
    roughnessFactor=clamp(roughness+.53*(grain-.76),.265,.64);
   `);
  }
  if(material.defines?.BRUSHED){
   shader.fragmentShader=shader.fragmentShader.replace('#include <roughnessmap_fragment>',`
    #include <roughnessmap_fragment>
    float satin=texture2D(roughnessMap,vRoughnessMapUv*vec2(3.,28.)).g;
    roughnessFactor=clamp(roughnessFactor+(satin-.768)*1.6,.42,.8);
   `);
  }
  if(material.defines?.MINERAL){
   shader.fragmentShader=shader.fragmentShader.replace('#include <map_fragment>',`
    diffuseColor.rgb*=mix(vec3(1.),texture2D(map,vMapUv).rgb,.58);
   `);
  }
  if(material.defines?.DRY_ASPHALT){
   shader.fragmentShader=shader.fragmentShader.replace('#include <map_fragment>',`
    vec2 shifted=mat2(.6,.8,-.8,.6)*vMapUv*1.31;
    float blend=.42+.29*sin(blockPos.z*.54+blockPos.x*.73);
    diffuseColor.rgb*=mix(texture2D(map,vMapUv).rgb,texture2D(map,shifted).rgb,blend);
   `);
   shader.fragmentShader=shader.fragmentShader.replace('#include <roughnessmap_fragment>',`
    #include <roughnessmap_fragment>
    vec2 street=blockPos.xz;
    // Break the scan's five metre repeat at both fine and broad scales.
    vec2 uv2=mat2(.8,-.6,.6,.8)*street;
    float grit=texture2D(roughnessMap,uv2*.93).g;
    float lowFreq=texture2D(roughnessMap,uv2*.047).g;
    float grainDelta=grit-.77;
    float coarse=lowFreq-.77;
    float lane=abs(street.x);
    float track=exp(-6.*pow(abs(abs(lane-2.48)-.81),2.));
    float join=abs(street.x+.34+.016*sin(street.y*1.18)+grainDelta*.057);
    float seam=1.-smoothstep(.009,.025+fwidth(street.x),join);
    float repair=1.-smoothstep(.018,.036+fwidth(street.y),abs(street.y-8.7+street.x*.057+grainDelta*.11));
    diffuseColor.rgb*=clamp(1.+grainDelta*.86+coarse*.62-track*.065-seam*.32-repair*.24,.48,1.32);
    roughnessFactor=clamp(.88+.24*(roughnessFactor-.77)+.22*coarse+.18*grainDelta-.038*track,.76,.98);
   `);
  }
  shader.fragmentShader='varying vec3 blockPos;\n'+shader.fragmentShader.replace('#include <opaque_fragment>',`
   vec3 p=blockPos;
   #ifdef CUT_QUAY
    if(p.y<.151 && p.x> -45. && p.x<25. && p.z>54. && p.z<66.)discard;
   #endif
   #ifdef CANAL
    // A broken reflection comes from the reflected scene plus the point-source
    // highlights on the far bank. Ripple offsets use world lengths, never pixels.
    vec3 view=normalize(cameraPosition-p);
    vec2 v=normalize(view.xz+vec2(.00001));
    vec2 slope=texture2D(normalMap,p.xz*vec2(.052,.15)).xy-.5;
    vec2 wind=texture2D(normalMap,mat2(.125,.08,-.034,.56)*p.xz).xy-.5;
    vec2 swell=texture2D(normalMap,p.xz*vec2(.032,.047)).xy-.5;
    float h=dot(slope,vec2(.72,.98))+dot(wind,vec2(.41,.64));
    float shear=.054*sin(p.z*13.2+.75*p.x+14.*swell.y)+.034*sin(p.z*21.-p.x*1.7+slope.x*25.);
    float rough=clamp(h+shear,-.48,.48);
    float fromSouth=step(0.,v.y);
    float across=mix(66.-p.z,p.z-54.,fromSouth);
    float range=across/max(.16,abs(v.y));
    float glintX=p.x-v.x*range;
    float lampX=5.*floor(glintX*.2+.5);
    float bridgeGap=abs(lampX+28.-10.56*(1.-fromSouth));
    float lamp=step(6.4,bridgeGap)*step(-44.,lampX)*step(lampX,24.);
    float shine=fract(sin(37.*lampX+.92)*1325.76);
    float offset=(glintX-lampX)*abs(v.y)+(.93+range*.56)*(rough+.36*wind.x);
    float glint=exp(-offset*offset/(.036+.018*range));
    float lobe=exp(-1.28*offset*offset)*.13;
    float facet=smoothstep(.011,.16,wind.y+rough*.48+swell.x);
    float reflections=(glint*(.09+2.85*facet)+lobe)*exp(-.33*range)*(.69+.49*shine);
    vec4 projected=canalVP*vec4(p,1.);
    vec2 uv=projected.xy/projected.w*.5+.5;
    vec2 drift=vec2(.022*(wind.x+swell.y)+.006*shear,.074*rough+.021*swell.x);
    float valid=smoothstep(0.,.035,min(min(uv.x,uv.y),min(1.-uv.x,1.-uv.y)));
    vec3 mirror=texture2D(canalMap,clamp(uv+drift,.002,.998)).rgb;
    float fresnel=pow(1.-clamp(view.y,0.,1.),3.);
    float visibility=valid*(.22+.50*fresnel)*(.63+.66*facet);
    vec3 deep=vec3(.018,.035,.076)*clamp(1.+.86*rough+.81*swell.y,.52,1.39);
    vec3 ripples=vec3(.017,.036,.067)*smoothstep(.061,.28,h+wind.y);
    vec3 glow=mix(vec3(1.,.44,.135),vec3(.98,.68,.51),shine);
    outgoingLight=deep+ripples+visibility*min(mirror,vec3(4.5))+glow*lamp*reflections;
    float under=abs(p.x+28.-(p.z-54.)*.88);
    outgoingLight*=.34+.66*smoothstep(4.3,6.8,under);
    outgoingLight+=vec3(.38,.159,.067)*exp(-abs(under-5.73+rough*2.)*1.36)*(.18+.84*facet);
   #endif
   #ifdef HARBOR_WATER
    if(p.x> -45. && p.x<25. && p.z>54. && p.z<66.)discard;
    vec3 gaze=normalize(p-cameraPosition);
    float wave=texture2D(normalMap,vNormalMapUv).x-.5;
    float shoreU=1.-abs(mod((atan(gaze.z,gaze.x)+1.57)*.63661977+.415,2.)-1.);
    vec3 distant=texture2D(coastMap,vec2(shoreU,.425+asin(gaze.y)*2.4)).rgb;
    float a=atan(gaze.x,gaze.z);
    float flicker=texture2D(normalMap,vNormalMapUv*vec2(.29,3.2)).y-.5;
    float glint=pow(max(0.,cos(137.*a+sin(a*51.)*6.+flicker*77.+wave*31.)),9.);
    glint*=pow(.5+.5*sin(a*23.+2.*cos(12.*a)),3.)*smoothstep(.025,.11,-gaze.y);
    float depth=smoothstep(.0,.21,-gaze.y);
    outgoingLight=mix(vec3(.073,.093,.165),vec3(.03,.048,.094),depth)
      +vec3(.12,.065,.041)*glint*(1.-depth)*(.4+wave)+vec3(.137,.174,.24)*wave;
    outgoingLight=mix(distant*vec3(.89,.79,.64)+vec3(.035,.036,.052),outgoingLight,smoothstep(.068,.166,-gaze.y));
   #endif
   #if !defined(CANAL) && !defined(HARBOR_WATER)
   if(length(p.xz)>=87. && p.y<.3 && p.y>=0.){
    float r=length(p.xz);
    float ring=max(0.,round((r-105.)/72.));
    float mid=105.+ring*72.;
    float a=atan(p.x,p.z);
    float freq=round(mid*.78539816/16.)*8.;
    float along=(fract(a*.15915494*freq)-.5)*6.2831853*mid/freq;
    float d=r-mid;
    vec3 amber=vec3(1.,.52,.23);
    float pool=exp(-.045*(along*along+(d-4.8)*(d-4.8)));
    float strip=exp(-.064*pow(abs(abs(d)-10.),2.))*(.72+.28*cos(a*freq*2.));
    outgoingLight+=diffuseColor.rgb*amber*(pool*.84+strip*.63);
    outgoingLight+=amber*.039*pool;
    float green=smoothstep(28.,33.,abs(d));
    outgoingLight*=mix(vec3(1.),vec3(.21,.48,.32),green);
   }
   if(length(p.xz)<87.){
   float x=abs(p.x);
   // Contact darkening along the four podium footprints, softened at the chamfers.
   if(p.y<.24 && p.y>=0. && x>21.){
    vec2 footprint=vec2(abs(x-40.),abs(abs(p.z)-24.))-vec2(6.7,15.);
    float curb=length(max(footprint,0.))-5.;
    outgoingLight*=mix(.24,1.,smoothstep(-.4,3.7,curb));
   }
   float lampZ=clamp(round((p.z+30.)/22.)*22.-30.,-30.,36.);
   vec3 lamp=vec3(sign(p.x)*4.18,6.58,lampZ);
   vec3 toLamp=lamp-p;
   vec3 nWorld=inverseTransformDirection(normal,viewMatrix);
   float pool=exp(-.045*dot(toLamp.xz,toLamp.xz))*max(dot(nWorld,normalize(toLamp)),0.);
   float frontage=p.z<0.?28.:(p.x<0.?29.:27.);
   float band=exp(-.21*pow(abs(x-frontage),2.))*(1.-smoothstep(41.,47.,abs(p.z)));
   float wave=.71+.29*cos((p.z-2.)*1.570796);
   float entry=exp(-.047*pow(abs(p.z+55.4),2.))*(1.-smoothstep(15.,23.,x));
   float wash=(band*wave+entry)*smoothstep(0.,.21,p.y+.15)*(1.-smoothstep(4.9,6.2,p.y));
   float fade=1.-smoothstep(6.45,7.,p.y);
   vec3 gold=vec3(1.,.454,.146);
   if(p.y<5.51&&p.y>0. && abs(p.z)<47.){
    float threshold=exp(-.63*abs(x-frontage-.8));
    float ground=exp(-.44*abs(x-frontage+2.))*max(nWorld.y,0.);
    outgoingLight+=gold*(.36*threshold+.5*ground)*(.68+.31*cos(1.58*p.z))*(.22+diffuseColor.r);
   }
   if(p.y<.49 && (p.z<54.||p.z>66.)){
    float plaza=length(p.xz+vec2(0.,23.));
    float bearing=atan(p.x,p.z+23.);
    float pools=pow(abs(cos(bearing*12.)),8.);
    float planting=smoothstep(.065,.126,abs(mod(bearing,.785398)-.392699)*.5);
    float edge=abs(plaza-12.)-1.56;
    outgoingLight*=1.-.51*exp(-max(edge,0.)*2.6)*(1.-planting);
    if(plaza<16.9&&plaza>8.75){
     vec2 cut=abs(fract(vec2(bearing*15.2789,plaza*1.45))-.5);
     float mortar=smoothstep(.44,.49,max(cut.x,cut.y));
     float band=abs(plaza-9.52);
     outgoingLight*=1.29-.27*mortar-.16*(1.-smoothstep(.0,.06,band));
     outgoingLight*=1.-.36*exp(-abs(plaza-10.24)*6.);
     outgoingLight+=gold*.088*(1.-smoothstep(.012,.03,abs(band-.125)));
    }
    outgoingLight+=gold*(.168*exp(-abs(plaza-9.))+.26*exp(-abs(plaza-15.)*.73)*pools+
      .38*exp(-abs(x-frontage)*.39)*(.65+.35*cos(p.z))+.078*exp(-abs(p.z-52.)*.54));
   }
   if(p.z< -58. && p.y>23. && x<22.){
    float height=clamp((p.y-24.)/42.,0.,1.);
    // The luminaires sit under the folded piers, and under the silver crown.
    // Model the footprint of each wash separately from the rough metal reflection.
    float up=max(0.,p.y-24.);
    float roof=x<5.8?58.8:x<8.2?52.:x<15.7?44.9:34.4;
    float lip=exp(-.95*abs(roof-p.y));
    float side=exp(-.39*abs(p.z+64.26));
    float facing=.35+.65*max(dot(nWorld,vec3(.36,.12,.89)),0.);
    float beam=.065+.935*pow(abs(cos(1.33*p.x)),9.);
    float spread=(.1+beam)/(1.+.215*up);
    float cutoff=step(p.y,roof+.59);
    outgoingLight+=vec3(.99,.59,.237)*(2.05*spread+.9*lip*cutoff)*(.078+diffuseColor.r)*(.17+.83*side)*facing;
    outgoingLight*=mix(vec3(1.),vec3(.68,.67,.65),.54*smoothstep(26.,30.,p.y));
    outgoingLight+=vec3(.011,.017,.034)*height*height;
    if(p.y>51.7 && x<7.2){
     float top=exp(-.126*abs(p.y-59.1));
     float rim=pow(clamp(1.-abs(dot(nWorld,normalize(cameraPosition-p))),0.,1.),2.);
     float shafts=.33+.67*pow(abs(sin(p.x*1.342+p.z*1.72)),4.);
     outgoingLight+=vec3(.29,.48,.77)*shafts*top*(.072+diffuseColor.r)*(1.21*rim+.42);
    }
    #ifdef MINERAL
     float cut=abs(fract((p.y-24.)*.55)-.5);
     outgoingLight*=1.-.39*smoothstep(.473,.499,cut);
    #endif
   }
   if(p.y>5.9&&p.y<25.&&x<45.&&nWorld.y<.6){
    float distanceToSlab=mod(p.y-6.12,3.55);
    // A modulo step on the exact soffit plane previously produced black stippling.
    float lateral=1.-smoothstep(.54,.91,abs(nWorld.y));
    float graze=mix(.27,exp(-min(distanceToSlab,3.55-distanceToSlab)*2.26),lateral);
    outgoingLight+=gold*graze*(.14+.29*diffuseColor.r);
   }
   if(nWorld.y>.84 && p.y>15. && p.y<26. && x>26. && x<54. && abs(p.z)<47.){
    vec2 tile=abs(fract(p.xz/1.42)-.5);
    float joint=smoothstep(.465,.499,max(tile.x,tile.y));
    outgoingLight*=.93-.31*joint;
    float gap=abs(abs(x-40.)-7.6);
    outgoingLight*=1.-.42*exp(-gap*1.65);
    outgoingLight+=vec3(.027,.036,.061)*(.68+.32*max(0.,nWorld.y));
    outgoingLight+=gold*.123*exp(-gap*.98)*pow(.5+.5*cos(p.z*.81),3.);
   }
   if(x>51. && x<73. && p.z> -11.5 && p.z<34.5 && p.y<.56){
    vec2 local=vec2(x-61.,mod(p.z+11.5,23.)-11.5);
    float edge=abs(length(local)-8.45);
    float pin=pow(abs(cos(atan(local.x,local.y)*4.)),12.);
    outgoingLight+=gold*(.039+.29*pin)*exp(-edge*.96);
   }
   if(x>6. && x<9. && p.y>.55 && p.y<5.2){
    float z0=min(abs(p.z-2.),min(abs(p.z-24.),abs(p.z-43.)));
    float glow=exp(-3.6*abs(x-7.43)-2.23*z0)*exp(-.52*abs(p.y-1.28));
    outgoingLight+=gold*glow*(.34+diffuseColor.r);
   }
   #ifdef BARK
    float chisel=texture2D(normalMap,vNormalMapUv*vec2(2.3,1.36)).x-.5;
    float rough=texture2D(normalMap,vNormalMapUv*vec2(2.8,1.3)).g;
    float side=.5+.5*dot(nWorld,normalize(vec3(.73,-.47,.45)));
    float shaft=1.-smoothstep(.28,4.2,p.y);
    outgoingLight*=clamp(.66+chisel*1.9+.4*rough,.41,1.42);
    outgoingLight+=gold*diffuseColor.rgb*(shaft*side*1.84+.11);
   #endif
   #ifdef PETALS
    vec3 flower=texture2D(map,vMapUv).rgb;
    float bloom=smoothstep(.19,.73,flower.r);
    float mottling=.5+.5*sin(p.x*2.43+p.y*1.81)*cos(p.z*2.1-p.y);
    float uplight=exp(-abs(p.y-3.2)*.51);
    float glint=.17+.47*max(nWorld.y,0.)+.28*mottling;
    vec3 rose=vec3(1.,.74,.86)*glint*1.31;
    vec3 lit=vec3(2.24,.97,1.23)*uplight*(.25+.83*mottling);
    outgoingLight=diffuseColor.rgb*(.28*glint+bloom*(lit+rose));
    outgoingLight+=flower*vec3(.5,.19,.31)*bloom*uplight;
   #endif
   #ifdef LEAF_SPRAY
    float rim=pow(max(0.,1.-abs(dot(nWorld,normalize(cameraPosition-p)))),2.);
    float topLight=smoothstep(1.6,7.6,p.y);
    float rootZ=min(abs(p.z-2.),min(abs(p.z-24.),abs(p.z-43.)));
    float spot=length(vec2(x-7.43,rootZ));
    float plume=exp(-spot*spot/(.31+.48*p.y))*exp(-.23*abs(p.y-1.6));
    float basement=exp(-.83*abs(p.y-2.6));
    float clump=.46+.38*cos(p.x*2.5+p.y*.42)*sin(p.z*2.7-p.y);
    vec3 through=vec3(.21,.24,.39)*topLight+gold*(.5*pool+.29*band+.04+1.8*plume+basement*clump*2.);
    outgoingLight=outgoingLight*(.32+.34*topLight)+diffuseColor.rgb*through*(.54+rim);
   #endif
   #ifdef DRY_ASPHALT
    outgoingLight-=reflectedLight.indirectSpecular*.68;
    // Diffuse skylight follows the gravel albedo, independent of the eye vector.
    outgoingLight+=diffuseColor.rgb*(vec3(.162,.186,.249)+pool*gold*.66);
    if(p.x>14.2&&p.x<21.8&&p.z>2.&&p.z<45.){
     float lane=abs(abs(p.x-18.)-1.88);
     float tyre=1.-smoothstep(.06,.34,abs(lane-.793));
     float influence=smoothstep(2.,8.,p.z)*(1.-smoothstep(39.,45.,p.z));
     float pits=texture2D(roughnessMap,p.xz*vec2(.71,.23)).g;
     outgoingLight*=1.-influence*(tyre*(.032+.086*pits)+.227*exp(-7.*abs(p.x-21.79)));
    }
   #endif
   #ifdef ROAD_PAINT
    if(p.y<.23){
     float wear=texture2D(roughnessMap,p.xz*.78).g;
     float eroded=smoothstep(.51,.77,wear);
     if(p.x>14.2&&p.x<21.8&&p.z>2.&&p.z<45.){
      float chip=texture2D(roughnessMap,p.xz*3.83).g;
      float edge=smoothstep(.019,.052,abs(abs(p.x-18.)-3.5));
      eroded*=mix(.48,1.,smoothstep(.47,.679,chip+.18*wear-.09*edge));
     }
     outgoingLight*=mix(.26,1.,eroded);
     diffuseColor.rgb*=mix(.26,1.,eroded);
    }
   #endif
   if(p.y>.11 && p.y<.25 && abs(p.z)<48. && x>21. && x<33.){
    float seam=abs(fract((p.z-2.)*.25)-.5);
    float pierShadow=exp(-abs(x-frontage+.72)*.94-seam*10.);
    outgoingLight*=1.-.68*pierShadow;
   }
   float floorY=mod(p.y-6.12,3.55);
   float atJoint=1.-smoothstep(0.,.62,min(floorY,3.55-floorY));
   outgoingLight*=1.-.41*atJoint*smoothstep(6.,6.18,p.y)*(1.-smoothstep(.65,.95,abs(nWorld.y)));

   outgoingLight+=gold*diffuseColor.rgb*(pool*.75+wash*(.16+.37*smoothstep(.4,5.,p.y)))*fade;
   // Cool diffuse bounce below the canopy and warm pools spilling across the pavement.
   if(x>21. && x<32. && p.y<5.3 && abs(p.z)<46.){
    float doorZ=p.z<0.?-23.:(p.x>0.?22.:26.);
    float lobby=exp(-.2*pow(abs(p.z-doorZ),2.)-.16*pow(abs(x-27.),2.));
    float under=exp(-.34*pow(abs(x-24.),2.));
    outgoingLight+=diffuseColor.rgb*(vec3(.082,.11,.158)*under+gold*(lobby*.66+under*(.04+.14*wave)));
   }
   if(p.y<.25){
    float foot=length(vec2(x-5.59,p.z+54.28));
    outgoingLight*=1.-.68*exp(-2.75*max(0.,foot-.4));
    outgoingLight+=gold*.93*entry*exp(-.103*x);
    float dome=length(p.xz-vec2(-17.,19.));
    outgoingLight+=gold*(.42+.28*pow(abs(sin(6.*atan(p.x+17.,p.z-19.))),5.))*exp(-abs(dome-6.)*.63);
    float row=abs(x-11.);
    float nearTree=length(vec2(row,mod(p.z+.4,5.6)-2.8));
    outgoingLight+=gold*.42*exp(-nearTree*.84);
   }
   // Narrow wall washers are recessed at the feet of the stone blades.
   // Use distance to the reveal, so the intervening glazing stays dark.
   #ifdef MINERAL
    if(p.z< -56. && p.z> -67. && x<20.){
     float upper=step(23.9,p.y);
     float shaft=mix(min(abs(x-8.14),min(abs(x-15.93),abs(x-17.93))),
       min(min(abs(x-3.74),abs(x-6.26)),min(abs(x-10.16),min(abs(x-13.72),abs(x-17.7)))),upper);
     float lift=max(.0,p.y-upper*24.);
     float cone=exp(-shaft*shaft/(.075+lift*.055))/(1.+.105*lift);
     float grazing=.32+.68*max(nWorld.z,0.);
     outgoingLight+=vec3(1.,.52,.22)*diffuseColor.rgb*cone*grazing*5.6;
    }
   #endif
   // Warm, grazing sill washers live on the mullions, not on the glazing.
   #if defined(BRUSHED) || defined(MINERAL) || defined(CAST_METAL)
    if(p.y>.15 && p.y<25. && x<56.){
     float vert=1.-smoothstep(.57,.97,abs(nWorld.y));
     if(x>24. && abs(p.z)<48.){
      float angle=atan(p.x-39.,p.z-32.65);
      float drum=1.-smoothstep(.37,.9,abs(length(p.xz-vec2(39.,32.65))-11.66));
      float ribs=pow(.5+.5*cos(11.*angle),4.)*drum;
      float stoneArch=(1.-smoothstep(.0,.57,abs(abs(mod(p.z-26.,5.94)-2.97)-.21)));
      float arcade=step(.0,p.z)*step(p.x,-25.);
      float strip=mix(pow(.5+.5*cos(p.z*1.11+p.x*.93),4.),stoneArch,arcade);
      float rise=max(0.,p.y-6.14);
      float beam=exp(-.184*rise)*(.34+.89*strip+1.15*ribs);
      vec3 washTint=mix(vec3(1.,.57,.23),vec3(1.,.26,.36),arcade);
      outgoingLight+=washTint*beam*(.13+1.15*diffuseColor.r)*vert*smoothstep(4.62,6.2,p.y);
      outgoingLight+=gold*.26*vert*exp(-.82*abs(p.y-1.1))*(.5+.5*cos(p.z*1.4+p.x));
     }
     if(p.z< -55. && p.z> -59. && x<24.){
      float upperWash=1.52*exp(-.155*abs(p.y-11.35));
      outgoingLight+=gold*upperWash*vert*(.16+diffuseColor.r)*(.51+.39*cos(3.57*p.x-1.28));
     }
    }
   #endif
   #ifdef GARDEN_VAULT
    float rim=pow(1.-clamp(abs(dot(normalize(cameraPosition-p),nWorld)),0.,1.),3.);
    float light=exp(-.8*abs(p.y-3.2));
    float skyLight=smoothstep(.27,.98,nWorld.y);
    outgoingLight=.42*outgoingLight+vec3(.16,.21,.31)*(.64+skyLight)
      +vec3(1.,.54,.22)*(.26+light*.92+.52*rim);
    diffuseColor.a=.19+.21*skyLight+.38*rim;
   #endif
   #ifdef COPPER_LENS
    vec2 dome=p.xz-vec2(39.,32.65);
    vec3 N=normalize(nWorld);
    vec3 incident=normalize(p-cameraPosition);
    vec3 specular=reflect(incident,N);
    float a=atan(dome.y,dome.x);
    float panels=fract(5.092958*a)-.5;
    float line=pow(max(0.,cos(a*8.+.44)),6.);
    float gloss=pow(max(0.,dot(specular,normalize(vec3(-.49,.73,-.25)))),17.);
    float edge=exp(-1.5*abs(8.3-length(dome)));
    outgoingLight*=.6+.27*panels;
    outgoingLight+=vec3(.086,.12,.17)*smoothstep(.1,1.,specular.y)*(.82+.25*cos(32.*a));
    outgoingLight+=gold*(.085+.23*line)*(edge+.47);
    outgoingLight+=vec3(1.,.64,.38)*gloss*(.21+line*.56);
   #endif
   if(p.z>49. && p.z<71. && p.y<3.86){
    float along=abs(p.x+28.-(p.z-54.)*.88);
    float beam=exp(-.73*abs(along-5.4));
    float anchor=exp(-.56*abs(abs(p.z-60.)-6.));
    outgoingLight+=vec3(1.,.54,.26)*beam*anchor*(.32+diffuseColor.r);
    if(p.y>=.2 && p.y<.3 && along<5.6){
     // Light grazes only the deck verge. Preserve scanned asphalt and expansion joints.
     float edge=exp(-1.63*abs(along-5.14));
     float abutment=abs(abs((p.z-60.)*.751+(p.x+22.72)*.661)-8.34);
     outgoingLight*=1.-.22*(1.-smoothstep(.019,.065+fwidth(abutment),abutment));
     outgoingLight+=vec3(.19,.133,.091)*edge*(.71+.27*cos(3.33*p.z))*(.34+diffuseColor.r);
    }
    if(p.y<.36 && abs(abs(p.z-60.)-6.)<.67 && along>6.4){
     float pool=exp(-1.3*abs(mod(p.x+2.5,5.)-2.5));
     outgoingLight*=.85+.12*cos(p.x*3.14);
     outgoingLight+=gold*.7*pool*exp(-1.53*abs(p.y+.42));
    }
   }
   // Raking light on the existing bronze ring, with a cool rim opposite the plinth.
   if(p.z< -55. && p.z> -59. && x<16.){
    float jamb=exp(-1.9*abs(x-6.1));
    outgoingLight+=gold*diffuseColor.rgb*(.75+jamb)*exp(-.1*abs(p.y-5.));
   }
   if(p.z< -18. && p.z> -28. && p.y>.62 && x<4.){
    float edge=pow(max(0.,1.-abs(dot(normalize(cameraPosition-p),nWorld))),2.);
    outgoingLight+=vec3(.072,.105,.167)*edge+gold*(.39+.84*max(0.,dot(nWorld,normalize(vec3(.55,1.,.22)))))*diffuseColor.rgb;
   }
   if(p.y<5.38 && x>23. && x<31.){
    float rail=exp(-abs(p.y-5.26)*3.4)*band;
    outgoingLight+=gold*rail*(.16+.25*diffuseColor.r);
   }
   if(p.y<.23 && nWorld.y>.85 && x<18.){
    // The near shopfront washes the paving, interrupted by projecting piers.
    float apron=exp(-.23*pow(abs(x-10.55),2.))*(1.-smoothstep(41.,46.,abs(p.z)));
    outgoingLight+=gold*apron*diffuseColor.rgb*wave*1.15;
    float baseDistance=length(vec2(x-6.24,lampZ-p.z));
    outgoingLight*=.55+.45*smoothstep(.11,.43,baseDistance);
    // Dry aggregate scatters a little light only within each luminaire's footprint.
    float grain=clamp(1.-roughnessFactor+.14*nWorld.x,.015,.42);
    float facing=clamp(dot(normalize(cameraPosition-p),nWorld),0.,1.);
    outgoingLight+=gold*grain*(pool*.081+band*.24*wave+entry*.16);
    outgoingLight+=vec3(.012,.021,.033)*grain*(1.-facing);
    outgoingLight*=.39+.61*smoothstep(.03,.6,abs(x-5.47));
   }
   }
   #ifdef PRECINCT_LIGHT
    if(p.y<.25 && p.y>=0. && length(p.xz)<lightExtent){
     vec4 plan=texture2D(lightPlan,.5+.5*p.xz/lightExtent);
     outgoingLight*=1.-vec3(.52,.44,.33)*plan.a;
     outgoingLight*=1.-vec3(.66,.54,.31)*plan.b;
     outgoingLight*=1.-.77*plan.r;
     outgoingLight+=vec3(.66,.294,.116)*plan.g*(1.-.7*plan.r)*(.35+diffuseColor.r);
     #ifdef DRY_ASPHALT
      // Warm spill at the curb, falling off before the centre of each carriageway.
      float walkway=length(p.xz-vec2(0.,-23.));
      float verge=min(abs(walkway-17.),abs(walkway-24.));
      if(p.z>0.&&p.z<47.)verge=min(verge,min(abs(abs(p.x)-5.36),abs(abs(p.x-18.)-3.84)));
      outgoingLight+=vec3(.011,.011,.018)+vec3(.069,.032,.010)*exp(-.91*verge)*(.75+.25*cos(p.x+p.z*.65));
     #endif
     #ifdef STONE_APRON
      // Fan-cut limestone at the fountain, running bond on the walks.
      vec2 axis=p.xz+vec2(0.,23.);
      float radius=length(axis);
      bool fan=radius>8.7 && radius<16.9;
      vec2 slab=fan?vec2(atan(axis.x,axis.y)*15.278875,radius*1.45):p.xz*vec2(.92,1.62);
      slab.x+=.5*mod(floor(slab.y),2.);
      vec2 cell=floor(slab);
      vec2 edgeSize=fwidth(slab);
      vec2 grout=min(fract(slab),1.-fract(slab));
      vec2 seam=1.-smoothstep(vec2(.003),vec2(.011)+edgeSize,grout);
      float fadeTile=(1.-smoothstep(.06,.32,max(edgeSize.x,edgeSize.y)))*(1.-.82*smoothstep(16.,96.,length(vViewPosition)));
      float salt=fract(52.982*fract(dot(cell,vec2(.06711,.005837))));
      vec3 tile=mix(vec3(.78,.8,.88),vec3(1.19,1.12,1.04),salt);
      float rim=fan?min(abs(radius-9.88),abs(radius-14.53)):abs(abs(p.x)-6.54);
      float border=1.-smoothstep(.12,.17+fwidth(radius),rim);
      outgoingLight=mix(outgoingLight,outgoingLight*tile*(1.-.37*max(seam.x,seam.y)),fadeTile);
      outgoingLight*=1.-.49*border;
      // Brass and slate edging along the curved corner shopfronts.
      if(p.z>0. && p.z<53. && p.x>20. && p.x<57.){
       vec2 q=abs(p.xz-vec2(39.,22.))-vec2(2.,12.5);
       float rimDist=length(max(q,0.))-10.;
       float filterWidth=min(.16,fwidth(rimDist));
       float stripe=1.-smoothstep(.16,.2+filterWidth,abs(rimDist-3.2));
       outgoingLight*=1.-.51*stripe;
       outgoingLight+=vec3(.37,.168,.061)*exp(-.93*abs(rimDist-.88))
        *(.48+.41*cos(2.2*length(p.xz-vec2(37.,39.))))*(.36+diffuseColor.r)
        *smoothstep(.0,4.,p.z);
      }
      if(fan)outgoingLight+=vec3(.073,.064,.055)*(1.-border);
     #endif
    }
   #endif
   #endif
   #include <opaque_fragment>`);
 };
}

export function lamps(scene){
 const emit=new T.MeshBasicMaterial({color:new T.Color(6,2.6,.8)});
 const glow=new T.ShaderMaterial({
  transparent:true,depthWrite:false,blending:T.AdditiveBlending,
  vertexShader:`varying vec2 v;void main(){v=uv-.5;
   vec4 c=modelViewMatrix*vec4(0,0,0,1);
   c.xy+=position.xy;gl_Position=projectionMatrix*c;}`,
  fragmentShader:`varying vec2 v;void main(){
   float r=length(v);float a=(exp(-r*9.)*.36+exp(-r*24.)*.57)*(1.-smoothstep(.31,.49,r));
   gl_FragColor=vec4(1.,.63,.29,a);
  }`
 });
 const plane=new T.PlaneGeometry(4,4);
 for(const s of [-1,1])for(const z of lampStations.filter(v=>v>0)){
  const sprite=new T.Mesh(plane,glow);
  sprite.position.set(s*4.18,6.51,z);sprite.renderOrder=25;scene.add(sprite);
 }
 return emit;
}
