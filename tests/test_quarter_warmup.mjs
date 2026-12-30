import {test} from 'node:test';
import assert from 'node:assert/strict';
import * as T from '../static/quarter/three.module.min.js';
import {canalReflection} from '../static/quarter/reflection.js';

function fixture(t){
 const scene=new T.Scene(),camera=new T.PerspectiveCamera(54,1.6,.07,1300);
 const surface=new T.Mesh();
 surface.material.defines={CANAL:1};
 const shop=new T.Mesh(),district=new T.Group(),facade=new T.Mesh();
 const lamp=new T.DirectionalLight(),streetOnly=new T.Mesh();
 const hidden=new T.Group(),disabled=new T.Mesh();
 shop.layers.enable(2);facade.layers.enable(2);disabled.layers.enable(2);
 lamp.layers.enable(2);
 hidden.visible=false;
 hidden.add(disabled);district.add(facade);
 scene.add(surface,shop,district,lamp,streetOnly,hidden);
 const prior=new T.WebGLCubeRenderTarget(64);
 let current=[prior,3,1];
 const renderer={
  extensions:{has:()=>true},
  shadowMap:{needsUpdate:true},
  getRenderTarget:()=>current[0],
  getActiveCubeFace:()=>current[1],
  getActiveMipmapLevel:()=>current[2],
  setRenderTarget:(rt,face=0,level=0)=>{current=[rt,face,level]},
  compile(){assert.fail('unexpected compile')},
  render(){assert.fail('unexpected render')}
 };
 const reflection=canalReflection(renderer,scene,camera);
 const initial=scene.children.slice();
 const check=()=>{
  assert.deepEqual(current,[prior,3,1]);
  assert.deepEqual(scene.children,initial);
  assert.equal(district.children[0],facade);
  assert.equal(facade.parent,district);
  assert.equal(shop.parent,scene);
  assert.equal(renderer.shadowMap.needsUpdate,true);
 };
 t.after(()=>prior.dispose());
 return {scene,camera,surface,shop,facade,renderer,reflection,check};
}

test('canal warm-up queues only visible reflection layer geometry under the linear target',t=>{
 const {reflection,scene,renderer,surface,facade,shop,check}=fixture(t);
 let calls=0,disposed=0;
 renderer.compile=(group,mirror,lightScene)=>{
  ++calls;
  assert.equal(lightScene,scene);
  assert.equal(mirror.layers.mask,1<<2);
  const target=renderer.getRenderTarget();
  assert.equal(target.texture,surface.material.userData.reflected.canalMap.value);
  assert.equal(target.width,512);
  assert.equal(target.height,288);
  assert.equal(target.texture.type,T.HalfFloatType);
  assert.deepEqual(group.children,[shop,facade]);
  assert.equal(facade.parent.parent,scene);
  assert.equal(shop.parent,scene);
  target.addEventListener('dispose',()=>disposed++);
 };
 reflection.prepare();
 assert.equal(calls,1);
 check();
 reflection.dispose();
 assert.equal(disposed,1);
});

test('a failed reflection warm-up leaves the previous target and graph intact',t=>{
 const {renderer,reflection,check}=fixture(t);
 renderer.compile=()=>{throw Error('compile interrupted')};
 assert.throws(()=>reflection.prepare(),/compile interrupted/);
 check();
 reflection.dispose();
});

test('a driver without parallel compile still draws the first visible mirror and restores a cube face',t=>{
 const {renderer,reflection,camera,scene,check}=fixture(t);
 renderer.extensions.has=()=>false;
 reflection.prepare();
 check();
 let draws=0;
 renderer.render=(root,mirror)=>{
  ++draws;
  assert.equal(root,scene);
  assert.equal(renderer.shadowMap.needsUpdate,false);
  assert.equal(mirror.layers.mask,1<<2);
  assert.equal(renderer.getRenderTarget().width,896);
  assert.equal(renderer.getRenderTarget().height,504);
 };
 camera.position.set(0,9,17);
 camera.lookAt(0,1,-38);
 reflection.draw(0,true);
 assert.equal(draws,0);
 camera.lookAt(0,-1.53,60);
 reflection.draw(10,true,896);
 assert.equal(draws,1);
 check();
 reflection.draw(75,true,896);
 assert.equal(draws,1);
 reflection.draw(76,false,896);
 assert.equal(draws,2);
 check();
 reflection.dispose();
});

test('an interrupted reflection restores the previous shadow update and output target',t=>{
 const {renderer,reflection,camera,check}=fixture(t);
 camera.position.set(0,9,17);camera.lookAt(0,-1.53,60);
 renderer.render=()=>{throw Error('render interrupted')};
 assert.throws(()=>reflection.draw(0,false),/render interrupted/);
 check();
 reflection.dispose();
});
