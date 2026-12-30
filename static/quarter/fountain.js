import * as T from './three.module.min.js';

// Both water levels share a material and the existing street probe. Keep spray
// trajectories and the water shader on the same nozzle and impact circles (m).
const upper={level:.733,count:36,start:3.3,end:2.46};
const lower={level:.237,count:48,start:8.43,end:7.43};
const crown={...lower,count:88,start:5.53,end:5.25};
const tau=2*Math.PI;

function water(normal,probe){
 const m=new T.MeshBasicMaterial();
 m.name='Plaza water';
 m.onBeforeCompile=shader=>{
  shader.uniforms.grain={value:normal};
  shader.uniforms.reflections={value:probe};
  for(const [name,row] of Object.entries({upper,lower,crown})){
   shader.uniforms[name]={value:new T.Vector3(row.count,row.start,row.end)};
  }
  shader.vertexShader='varying vec3 pond;\n'+shader.vertexShader.replace('#include <begin_vertex>',
   '#include <begin_vertex>\npond=position;');
  shader.fragmentShader=`
   varying vec3 pond;
   uniform sampler2D grain;
   uniform samplerCube reflections;
   uniform vec3 upper,lower,crown;
   // The nearest impact is computed in metres, including across the atan seam.
   float impact(float angle,float r,vec3 row){
    float along=fract(angle*row.x+.5)-.5;
    return length(vec2(along*6.2831853*row.z/row.x,r-row.z));
   }
   `+shader.fragmentShader.replace('#include <opaque_fragment>',`
    vec2 p=pond.xz+vec2(0.,23.);
    float r=length(p),angle=atan(p.x,p.y)/6.2831853;
    bool raised=pond.y>.5;
    vec3 row=raised?upper:lower;
    float d=impact(angle,r,row);
    if(!raised)d=min(d,impact(angle,r,crown));
    float footprint=max(length(dFdx(p)),length(dFdy(p)));
    float close=1.-smoothstep(.035,.28,footprint);
    vec2 grain1=texture2D(grain,mat2(.42,.17,-.13,.65)*p).xy-.5;
    vec2 grain2=texture2D(grain,mat2(.042,-.023,.018,.073)*p).xy-.5;
    // Two crossing swells, fine capillary waves and local splash crowns.
    vec2 swell=vec2(sin(8.1*p.x+11.3*p.y+1.5*sin(4.*p.y)),
                    sin(17.3*p.y-5.1*p.x+1.8*cos(3.2*p.x)));
    float chop=dot(swell,vec2(.71,.39))+8.*grain2.x;
    float ripple=sin(38.*d+chop)*exp(-5.8*d);
    vec2 slope=(.046*swell+grain1*.47+.13*ripple*p/r)*close+grain2*.52;
    vec3 eye=normalize(cameraPosition-pond);
    vec3 reflected=reflect(-eye,normalize(vec3(slope.x,1.,slope.y)));
    // Parallax correct the street capture against the facades around the pool.
    vec3 wall=mix(vec3(-28.,0.,-58.),vec3(27.,59.,54.),step(vec3(0.),reflected));
    vec3 hit=abs(wall-pond)/max(abs(reflected),vec3(.0001));
    vec3 ray=pond+reflected*min(hit.x,min(hit.y,hit.z))-vec3(0.,8.,0.);
    vec3 facade=textureLod(reflections,ray,1.1+1.9*(1.-close)).rgb;
    float fresnel=pow(1.-clamp(eye.y,0.,1.),3.);
    float facet=clamp(.5+2.6*dot(slope,vec2(.65,.94)),.05,1.);
    vec3 gold=vec3(1.,.432,.099),silver=vec3(.46,.67,1.);
    vec3 deep=vec3(.009,.043,.086)*(.66+.77*facet);
    outgoingLight=deep+min(facade,vec3(2.7))*(.059+.29*fresnel)*(.28+1.14*facet);
    // The sculpture and lip are added after capture. Approximate their
    // broken specular highlights locally on the viewer's side of the bowl.
    vec2 sight=normalize(eye.xz+vec2(.00001));
    float crossAxis=dot(p,vec2(sight.y,-sight.x))+r*(slope.x+slope.y);
    float glint=exp(-crossAxis*crossAxis*.81)*smoothstep(0.,1.,dot(sight,p)/r);
    float crest=r+.235*dot(swell,slope)+.61*grain2.y;
    float rim=abs(crest-(raised?3.52:8.7));
    float lip=abs(crest-(raised?.9:4.17));
    outgoingLight+=gold*(glint*(.04+1.36*pow(facet,4.))+.33*exp(-6.*rim));
    outgoingLight+=silver*(.12+.48*facet)*exp(-7.*lip);
    float plume=pow(.5+.5*cos(angle*50.26548),2.);
    vec3 lamp=raised?silver:mix(vec3(.32,.24,.19),gold*3.32,plume);
    outgoingLight+=lamp*exp(-5.*abs(crest-row.y))*(.14+.93*facet);
    if(!raised)outgoingLight+=silver*exp(-8.*abs(crest-crown.y))*(.09+.48*facet);
    vec3 foamLight=raised?silver:mix(silver,mix(vec3(.41,.34,.28),gold*1.37,plume),smoothstep(6.,7.,r));
    float foam=exp(-d*d*42.)*(.065+.45*facet+.48*abs(ripple));
    outgoingLight+=foamLight*(foam+.16*abs(ripple)*close);
    #include <opaque_fragment>`);
 };
 return m;
}

// Expand a single transparent tube into a broken fan near impact. Its UVs
// follow the length and circumference. Only a shared draw is needed per pass.
function streams(normal){
 const m=new T.MeshBasicMaterial({transparent:true,depthWrite:false,vertexColors:true});
 m.name='Plaza jets';
 m.onBeforeCompile=shader=>{
  shader.uniforms.grain={value:normal};
  const varyings='varying vec2 stream; varying vec3 jetNormal,jetView;\n';
  shader.vertexShader=varyings+shader.vertexShader.replace('#include <begin_vertex>',`
   #include <begin_vertex>
   stream=uv;
   jetNormal=normalMatrix*normal;
   jetView=-(modelViewMatrix*vec4(position,1.)).xyz;`);
  shader.fragmentShader=varyings+'uniform sampler2D grain;\n'+shader.fragmentShader.replace('#include <opaque_fragment>',`
   float trail=smoothstep(.34,.91,stream.x);
   float edge=1.-abs(dot(normalize(jetNormal),normalize(jetView)));
   vec2 n=texture2D(grain,stream*vec2(.43,.165)).xy-.5;
   float phase=stream.y*12.566+stream.x*3.1+sin(stream.x*39.)*.18+n.x*4.;
   float thread=pow(abs(cos(phase)),7.);
   float glitter=smoothstep(.074,.179,n.y+.21*edge);
   float light=.19+1.08*edge+2.26*thread+2.38*glitter;
   outgoingLight*=light;
   float body=.127+.46*edge+.29*thread+.22*glitter+.095*smoothstep(-.036,.051,n.x);
   float scatter=smoothstep(-.09,.125,n.x+n.y+thread*.058);
   diffuseColor.a=mix(body,scatter*.8,trail);
   #include <opaque_fragment>`);
 };
 return m;
}

function droplets(positions,colors,sizes){
 const g=new T.BufferGeometry();
 g.setAttribute('position',new T.Float32BufferAttribute(positions,3));
 g.setAttribute('color',new T.Float32BufferAttribute(colors,3));
 g.setAttribute('diameter',new T.Float32BufferAttribute(sizes,1));
 const m=new T.ShaderMaterial({
  transparent:true,depthWrite:false,vertexColors:true,blending:T.AdditiveBlending,
  uniforms:{screenHeight:{value:1}},
  vertexShader:`uniform float screenHeight;
   attribute float diameter;
   varying vec4 tint;
   void main(){
    vec4 v=modelViewMatrix*vec4(position,1.);
    gl_Position=projectionMatrix*v;
    float px=.5*diameter*screenHeight*projectionMatrix[1][1]/max(.1,-v.z);
    gl_PointSize=clamp(px,1.,24.);
    tint=vec4(color,min(1.,px*px));
   }`,
  fragmentShader:`varying vec4 tint;
   void main(){
    float r=length(gl_PointCoord-.5);
    gl_FragColor=vec4(tint.rgb,tint.a*(1.-smoothstep(.025,.49,r)));
   }`
 });
 const points=new T.Points(g,m);
 points.name='Plaza spray';
 points.onBeforeRender=renderer=>{m.uniforms.screenHeight.value=renderer.domElement.height};
 return points;
}

// Water leaves the underside of the bronze rim on a shallow ballistic arc.
// The horizontal reach clears all three existing steps before entering the pool.
function spillways(f,rand,drops,colors,sizes){
 const sheetMaterial=new T.MeshBasicMaterial({transparent:true,depthWrite:false});
 sheetMaterial.name='Plaza spillways';
 sheetMaterial.onBeforeCompile=shader=>{
  shader.uniforms.grain={value:f.road.normalMap};
  shader.vertexShader='varying vec2 sheet;\n'+shader.vertexShader.replace('#include <begin_vertex>',
   '#include <begin_vertex>\nsheet=uv;');
  shader.fragmentShader='uniform sampler2D grain; varying vec2 sheet;\n'+shader.fragmentShader.replace('#include <opaque_fragment>',`
   float u=fract(sheet.x),fall=sheet.y;
   vec2 fine=texture2D(grain,sheet*vec2(.27,.077)).xy-.5;
   vec2 flow=texture2D(grain,sheet*vec2(.061,.014)).xy-.5;
   float edge=smoothstep(0.,.066,min(u,1.-u)+.18*fine.x*fall);
   float filament=smoothstep(-.066,.15,fine.y+flow.x+flow.y*.55);
   float froth=smoothstep(.66,1.02,fall+fine.y);
   vec3 top=vec3(1.63,.78,.26),bottom=vec3(.43,.74,1.);
   outgoingLight=mix(top,bottom,smoothstep(.08,.47,fall))*(.27+filament*1.18+froth);
   diffuseColor.a=edge*(.147+.59*filament+.21*froth);
   #include <opaque_fragment>`);
 };
 for(let i=0;i<24;i++){
  const panel=new T.PlaneGeometry(1,1,7,6);
  const {position,uv}=panel.attributes;
  for(let k=0;k<position.count;k++){
   const x=uv.getX(k)-.5,t=1-uv.getY(k);
   const a=tau*(i+x*(.972-.039*t))/24;
   const r=3.57+.63*t+.066*t*t*(rand()-.5);
   position.setXYZ(k,r*Math.sin(a),.712-.52*t*t,-23+r*Math.cos(a));
   uv.setXY(k,i+x+.5,t);
  }
  f.geo(panel,sheetMaterial);
  for(let j=0;j<58;j++){
   const a=tau*(i+(rand()-.5)*.94)/24,r=4.17+.25*(rand()-.5);
   drops.push(r*Math.sin(a),lower.level+.017+.115*rand()**2,-23+r*Math.cos(a));
   colors.push(.18,.24,.285);
   sizes.push(.016+.035*rand());
  }
 }
}

// Equal intervals of flight time concentrate the tube segments at the apex.
class Jet extends T.QuadraticBezierCurve3{
 getUtoTmapping(t){return t}
}

export function fountain(scene,f,probe){
 const surface=water(f.road.normalMap,probe),jet=streams(f.road.normalMap);
 const drops=[],colors=[],sizes=[];
 let seed=427;
 const rand=()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/4294967296);
 for(const [row,min,max] of [[upper,.84,3.56],[lower,3.59,8.74]]){
  f.geo(new T.RingGeometry(min,max,160).rotateX(-Math.PI/2).translate(0,row.level,-23),surface);
 }
 for(const row of [upper,lower,crown]){
  const {count,start,end,level}=row;
  const small=row===crown;
  for(let i=0;i<count;i++){
   const angle=tau*i/count,s=Math.sin(angle),c=Math.cos(angle);
   const point=(r,y)=>new T.Vector3(s*r,level+y,-23+c*r);
   // Eight warm crests around the perimeter, staggered cool jets in the centre.
   const accent=.5+.5*Math.cos(8*angle);
   const warm=row===lower ? .22+.78*accent**2 : 0;
   let height;
   if(small)height=.12+.13*rand();
   else if(row===upper)height=i%3 ? .42+.15*rand() : 1.5;
   else height=.37+1.55*accent**4+.18*rand();
   const curve=new Jet(point(start,-.016),point((start+end)/2,2*height),point(end,-.016));
   const tube=new T.TubeGeometry(curve,small?8:24,small ? .016 : .024+.009*warm,small?4:5);
   const {position,normal,uv}=tube.attributes;
   const tint=[];
   for(let k=0;k<position.count;k++){
    const t=uv.getX(k),light=.57+(1.06+warm*1.4)*Math.abs(2*t-1);
    const spread=(small ? .019 : .06)*t*t*t;
    position.setXYZ(k,position.getX(k)+normal.getX(k)*spread,
     position.getY(k)+normal.getY(k)*spread,position.getZ(k)+normal.getZ(k)*spread);
    tint.push((.73+2.03*warm)*light,(1.09-.24*warm)*light,(1.64-1.495*warm)*light);
   }
   tube.setAttribute('color',new T.Float32BufferAttribute(tint,3));
   f.geo(tube,jet);
   for(let j=0;j<(small?28:97);j++){
    const t=.23+.77*rand(),a=tau*rand();
    const splash=j%3!==0;
    const p=splash ? point(end,.012+rand()**2*(small ? .11 : .24)) : curve.getPoint(t);
    const radius=splash ? .255*rand() : (.049+.19*t*t)*rand();
    drops.push(p.x+radius*Math.sin(a),Math.max(level+.008,p.y+radius*(rand()-.43)),p.z+radius*Math.cos(a));
    const amount=(.088+.42*rand())*(small ? .87 : 1+.45*warm);
    colors.push(amount*(.72+.67*warm),amount*(.89-.17*warm),amount*(1-.77*warm));
    sizes.push(.011+.027*rand());
   }
  }
 }
 spillways(f,rand,drops,colors,sizes);
 scene.add(droplets(drops,colors,sizes));
 f.flush();
}
