import * as T from '../three.module.min.js';

// This assembly is fixed to the front of lot 3. Use the original block layout
// and the existing environment probe. All relief, glazing and baffles are mesh.
const slots=['Limestone','Concrete','Brass','Millwork','Glazing','Cove','Lining','Frit','Binding'];

export function checkHouse(root){
 const found=new Set();
 root.traverse(o=>{
  if(!o.isMesh)return;
  const s=o.material.name;
  if(!slots.includes(s)||o.name.split('_')[2]!==s)throw Error('书店构件材质不符 '+s);
  found.add(s);
 });
 if(slots.some(s=>!found.has(s)))throw Error('书店结构缺少材质组');
 return root;
}

// During the six-face capture the window shader must not sample its own
// target. Reuse the base meshes with a temporary vertex-colour material.
export function captureFolio(house,scene){
 if(!house)return;
 const dim=new T.MeshBasicMaterial({color:new T.Color(.45,.46,.53),vertexColors:true});
 const bright=new T.MeshBasicMaterial({color:new T.Color(1.12,.91,.71),vertexColors:true});
 const clone=house.clone(true);
 clone.traverse(o=>{
  if(!o.isMesh)return;
  o.visible=o.name.includes('_base_')&&!o.material.transparent;
  o.material=['Cove','Lining'].includes(o.material.name)?bright:dim;
 });
 scene.add(clone);
 return ()=>{clone.removeFromParent();dim.dispose();bright.dispose();};
}

export function fitHouse(root,f,textures,probe,owned){
 const stone=textures.marble||f.stone;
 const timber=textures.walnut||f.stone;
 const micro=(source,x,y)=>({
  normalMap:source.normalMap,normalScale:new T.Vector2(x,y),
  roughnessMap:source.roughnessMap
 });
 const props={
  Limestone:{map:stone.map,...micro(stone,.28,.28),roughness:.9,metalness:.018},
  Concrete:{map:stone.map,...micro(f.stone,.52,.52),roughness:1},
  Binding:{map:textures.foil,roughness:.68,metalness:.045},
  Millwork:{map:timber.map,...micro(timber,.39,.39),roughness:.74},
  Brass:{...micro(f.stone,.044,.016),roughness:.55,metalness:.84,envMapIntensity:.69},
  Glazing:{transparent:true,depthWrite:false,roughness:.127,metalness:.13,opacity:.48},
  Lining:{roughness:.89},
  Frit:{roughness:.34,metalness:.54},
 };
 const shared=new Map();
 function finish(name){
  if(shared.has(name))return shared.get(name);
  const m=name==='Cove'?new T.MeshBasicMaterial({
   vertexColors:true,color:new T.Color(3.34,2.88,2.12)
  }):new T.MeshStandardMaterial({vertexColors:true,...props[name]});
  m.name=name;
  if(name!=='Cove'){
   m.defines={['FOLIO_'+name.toUpperCase()]:1};
   m.customProgramCacheKey=()=> 'folio-envelope-1';
   m.onBeforeCompile=shader=>{
    shader.uniforms.folioCube=probe;
    shader.fragmentShader='uniform samplerCube folioCube;\n'+shader.fragmentShader
     .replace('#include <map_fragment>',`
       #ifdef FOLIO_BINDING
        float foil=texture2D(map,vMapUv).r;
        vec3 ink=dot(vColor.rgb,vec3(.333))<.24?vec3(.93,.62,.31):vec3(.038,.014,.01);
        diffuseColor.rgb=mix(vColor.rgb,ink,foil);
       #else
        #include <map_fragment>
       #endif`)
     .replace('#include <roughnessmap_fragment>',`
       #include <roughnessmap_fragment>
       #ifdef FOLIO_BRASS
        roughnessFactor=clamp(roughnessFactor,.284,.49);
       #endif`)
     .replace('#include <opaque_fragment>',`
       vec3 V=inverseTransformDirection(normalize(vViewPosition),viewMatrix);
       vec3 N=inverseTransformDirection(normal,viewMatrix);
       vec3 P=cameraPosition-V*length(vViewPosition);
       vec3 R=reflect(-V,N);
       vec3 warm=vec3(1.,.584,.271);
       float floorY=mod(P.y-6.12,3.55);
       float street=1.-smoothstep(5.23,6.04,P.y);
       float base=1.-smoothstep(5.91,10.1,P.y);
       float incidence=max(0.,dot(N,V));
       float edge=pow(1.-clamp(incidence,0.,1.),3.);

       float west=1.-smoothstep(28.,31.,P.x);
       float reveal=1.-smoothstep(2.08,3.59,abs(P.z+23.));
       float alcove=smoothstep(28.37,29.49,P.x)*west;
       // Restrict the slab washes to the slab. Projecting masonry receives
       // vertical up-light from the shoes of the ribs, clear of the glass.
       float span=abs(P.z+23.);
       float ribDist=min(abs(span-6.96),min(abs(span-9.9),abs(span-12.84)));
       float rib=(1.-smoothstep(.9,1.02,ribDist))*step(P.x,33.72);
       float stoneZone=max(rib,step(span,3.672)*west);
       float coveLimit=(1.-stoneZone)*smoothstep(5.99,6.32,P.y);
       float coves=exp(-4.6*abs(floorY-.594))*coveLimit;
       float uplight=rib*exp(-.153*max(0.,P.y-6.24))*exp(-1.46*abs(P.x-27.));
       float jambShadow=exp(-6.76*abs(ribDist-.928))*west;
       vec3 cool=vec3(.168,.267,.489);
       float kick=exp(-.618*abs(P.y-1.987));
       #ifdef FOLIO_GLAZING
        // The unit is solid glass. Only the front surface blends against
        // geometry behind it. A local box projection corrects parallax.
        vec3 wall=mix(vec3(-28.,.14,-57.),vec3(28.,53.,49.),step(vec3(0.),R));
        vec3 d=abs(wall-P)/max(abs(R),vec3(.001));
        vec3 hit=P+R*min(d.x,min(d.y,d.z));
        vec3 dir=normalize(hit-vec3(0.,8.,0.));
        vec3 env=textureLod(folioCube,mix(R,dir,.8*west+.11),.68).rgb;
        float horizon=smoothstep(-.47,.32,R.y);
        vec3 sky=vec3(.021,.043,.106)*(.37+.63*horizon);
        outgoingLight=env*vec3(.42,.662,1.064)*(.467+.13*west)+sky+
          reflectedLight.directSpecular;
        diffuseColor.a=clamp(mix(.392,.276,street)+edge*.504,.16,.863);
       #elif defined(FOLIO_LINING)
        float lamp=exp(-1.7*abs(floorY-2.893));
        float edgeFalloff=.34+.66*smoothstep(.76,2.593,floorY);
        float shade=.67+.33*abs(N.x*.84+N.z*.67);
        float backlight=1.-.63*smoothstep(1.7,4.65,abs(P.x-28.));
        float wall=.49+.307*kick+.28*exp(-abs(P.y-3.56));
        float contrast=smoothstep(.195,.56,vColor.r);
        float fade=mix(edgeFalloff*(.638+lamp*2.32+.72*contrast),wall*backlight,street);
        outgoingLight=outgoingLight*.093+vColor.rgb*shade*fade*
         (vec3(1.423,.843,.556)+street*vec3(.656,.628,.567));
       #elif defined(FOLIO_BINDING)
        float top=smoothstep(.13,.64,fract((P.y-1.482)/.679));
        outgoingLight=outgoingLight*.34+diffuseColor.rgb*
         (cool*.721+warm*(.534+top*.76+.29*abs(N.x)));
       #elif defined(FOLIO_BRASS)
        vec3 echo=textureLod(folioCube,R,2.23).rgb;
        outgoingLight=outgoingLight*.51+vColor.rgb*(.263*echo+cool*.594+
           warm*(.169+.268*edge+.208*base+.61*coves+.372*uplight+
                 .314*exp(-abs(P.y-3.64))+.543*exp(-31.*abs(R.y-.361))));
       #elif defined(FOLIO_FRIT)
        outgoingLight=outgoingLight*.84+vec3(.032,.052,.092)+
         .196*textureLod(folioCube,R,2.3).rgb;
       #else
        float sky=.63+.37*N.y;
        float recess=1.-.292*coveLimit*(1.-smoothstep(.091,.526,3.57-floorY));
        float shoe=1.-smoothstep(6.1,6.96,P.y);
        float night=exp(-2.01*abs(P.x-27.04));
        float front=.32+.68*night;
        vec3 wash=cool*sky*(.827+.23*stoneZone)+
          warm*(.068+.42*coves+.41*uplight+.237*stoneZone*front+
                .329*shoe+.322*street*kick);
        float ao=(.68+.32*smoothstep(.15,.62,P.y))*(1.-.31*jambShadow);
        #ifdef FOLIO_MILLWORK
         float bounce=exp(-abs(P.y-3.32)*1.6);
         wash=cool*.53+warm*(.26+street*(.16+kick*.63+alcove*.103+
                   .53*reveal*bounce));
         ao*=.65+.35*sky;
        #endif
        outgoingLight=(outgoingLight*.74+diffuseColor.rgb*wash)*recess*ao;
       #endif
       #include <opaque_fragment>`);
   };
  }
  owned.add(m);shared.set(name,m);return m;
 }
 root.traverse(o=>{
  if(!o.isMesh)return;
  o.material=finish(o.material.name);
  o.receiveShadow=true;
  o.castShadow=o.name.includes('_base_')&&!o.material.transparent&&!o.material.isMeshBasicMaterial;
  o.layers.enable(2);
 });
}
