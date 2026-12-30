// Map a pair of adjacent mullion bays to one inset room. Derivatives are taken
// before the per-suite shuffle, so distant windows don't bleed into the next tile.
export function suites(shader,f){
 shader.uniforms.rooms={value:f.rooms};
 shader.fragmentShader=`
 uniform sampler2D rooms;
 vec3 suiteView(vec2 grid, float key, vec3 eyeWorld, vec3 normalWorld){
  vec2 id=floor(grid);
  vec2 uv=fract(grid);
  float hash=fract(52.982*fract(dot(id+key,vec2(.06711,.005837))));
  float idx=floor(hash*16.);
  vec2 tile=vec2(mod(idx,4.),floor(idx*.25));
  vec3 tangent=cross(normalWorld,vec3(0.,1.,0.));
  vec2 shift=vec2(dot(eyeWorld,tangent),eyeWorld.y);
  vec2 inset=clamp(uv*.86+.07-shift*.068,.026,.974);
  vec2 dx=dFdx(grid)*.215,dy=dFdy(grid)*.215;
  vec3 room=textureGrad(rooms,(tile+inset)*.25,dx,dy).rgb;
  vec2 edge=min(uv,1.-uv);
  float shade=smoothstep(.005,.049,edge.x)*smoothstep(.015,.1,edge.y);
  return room*shade;
 }
 `+shader.fragmentShader;
}
