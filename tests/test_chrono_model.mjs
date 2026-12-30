import {test} from 'node:test';
import assert from 'node:assert/strict';
import {activity,chronology,siteLayout} from '../static/chrono-model.mjs';
import {makeWorld,walkExhibit} from '../static/chrono-world.mjs';
import {architectureMeshes,buildingDesigns} from '../static/chrono-architecture.mjs';
import {civicMeshes} from '../static/chrono-civic.mjs';
import {blocked,eyeHeight,routeWalk,stepWalk,walkController} from '../static/chrono-walk.mjs';

const archive={id:'1',name:'Silver Works',years:[[1998,12],[2004,82]],unknown:2,total:96,
 series:[{id:'north',name:'North',first:2004,count:12}]};
const studio={id:'2',name:'Harbour',years:[[2001,7]],unknown:0,total:7,series:[]};
test('the civic block shares finite authored assets and all three walking destinations across quality levels',()=>{
 const assets=civicMeshes();
 for(const model of Object.values(assets)){
  assert.equal(model.stride,9);
  assert.equal(model.data.length%27,0);
  assert.ok(model.data.length&&model.data.every(Number.isFinite));
 }
 for(const quality of ['low','balanced','high']){
  const world=makeWorld([archive,studio],quality);
  for(const id of Object.keys(assets))assert.ok(world.parts.some(part=>part.kind===id));
  const views=world.views.filter(view=>view.id.startsWith('civic-'));
  assert.equal(views.length,3);
  for(const view of views){
   assert.equal(blocked(view.x,view.z,world.walk),false);
   assert.ok(routeWalk(world.lookout,view,world.walk).length);
  }
 }
});
test('annual, cumulative and unknown are independent',()=>{
 assert.deepEqual(activity(archive,2001),{annual:0,cumulative:12,unknown:2});
 assert.equal(chronology([archive],2004,1998)[0].delta,70);
});
test('layout is deterministic and year changes reuse the geometry',()=>{
 assert.deepEqual(siteLayout([archive,studio]),siteLayout([studio,archive]));
 const world=makeWorld([archive,studio],'balanced');
 const second=world.buildings.find(building=>building.district.id==='2');
 world.update(1998,false,null);world.animate(1,0,false);
 assert.equal(second.state.current,0);
 world.update(2004,false,null);world.animate(1,0,false);
 assert.ok(second.state.current>0);
 assert.ok(new Set(world.parts.map(part=>part.kind)).size>3);
});
test('district entrances stay reachable while the historical buildings change',()=>{
 const world=makeWorld([archive,studio],'balanced');
 const entrance=world.doors.find(door=>door.building.id==='1/0');
 assert.ok(entrance);
 assert.equal(blocked(entrance.x,entrance.z,world.walk),false);
 assert.equal(blocked(entrance.building.x,entrance.building.z,world.walk),true);
 for(const year of [1975,1998,2004]){
  world.update(year,false,null);world.animate(1,0,false);
  assert.equal(blocked(entrance.x,entrance.z,world.walk),false);
 }
 assert.ok(routeWalk(world.lookout,entrance,world.walk).length>=2);
});
test('movement slides past walls and routes around them without tunnelling',()=>{
 const scene={bounds:{minX:-20,maxX:20,minZ:-20,maxZ:20},cell:1,
  solids:[{x:0,z:0,width:3,depth:12,angle:.27}]};
 const player={x:-10,z:0};
 stepWalk(player,25,0,scene);
 assert.ok(player.x<0);
 assert.equal(blocked(player.x,player.z,scene),false);
 const route=routeWalk({x:-10,z:0},{x:10,z:0},scene);
 assert.ok(route.length>2);
 for(let i=1;i<route.length;i++){
  const from=route[i-1],to=route[i];
  for(let t=0;t<=1;t+=.025)assert.equal(blocked(from.x+(to.x-from.x)*t,from.z+(to.z-from.z)*t,scene),false);
 }
});
test('five independent interiors have walkable entry and the series ramp raises the camera',()=>{
 const kinds=['central','circular','annual','series','actor'];
 const rooms=kinds.map(walkExhibit);
 assert.equal(new Set(rooms.map(room=>room.name)).size,5);
 for(const room of rooms){
  const {spawn,exit}=room;
  assert.equal(blocked(spawn.x,spawn.z,room),false);
  assert.ok(routeWalk(spawn,exit,room).length);
  assert.equal(room.displays.length,5);
 }
 const series=rooms[3],walk=walkController();
 walk.spawn(series.spawn,Math.PI);walk.keys.add('KeyW');
 for(let i=0;i<100;i++)walk.advance(.035,series,8);
 assert.ok(Math.abs(walk.player.y-(eyeHeight+3.1))<.05);
 assert.ok(walk.player.z> -12.5);
});
test('outdoor viewpoints remain collision-free and the southern ramp reaches the deck',()=>{
 const districts=[{...archive,name:'S1 No. 1 Style'},{...studio,name:'Idea Pocket'},
  {...archive,id:'3',name:'MOODYZ'}];
 const world=makeWorld(districts,'balanced');
 assert.equal(world.roads.length,36);
 assert.deepEqual(world.views.map(item=>item.id).sort(),
  ['arcade','civic-portal','civic-square','civic-street','core-promenade','east-lookout','sails','terraces','west-lookout']);
 const civic=world.views.filter(view=>view.id.startsWith('civic-'));
 for(const view of civic)assert.ok(routeWalk(civic[0],view,world.walk).length);
 assert.ok(blocked(9,48,world.walk)&&blocked(-24,53,world.walk));
 for(const view of world.views)assert.equal(blocked(view.x,view.z,world.walk),false);
 for(const door of world.doors)assert.equal(blocked(door.x,door.z,world.walk),false);
 const deck=world.views.find(item=>item.id==='east-lookout');
 const bottom={x:0,z:318};
 assert.equal(world.walk.floorHeight(bottom.x,bottom.z),0);
 const route=routeWalk(bottom,deck,world.walk);
 assert.ok(route.length>=2);
 const walker=walkController();
 walker.spawn(bottom,0,world.walk);
 walker.keys.add('KeyW');
 for(let i=0;i<115;i++)walker.advance(.025,world.walk,4.5);
 assert.ok(Math.abs(walker.player.y-eyeHeight-.81)<1e-6);
});
test('walk input eases, settles without head bob, and can be stopped immediately',()=>{
 const scene={bounds:{minX:-80,maxX:80,minZ:-80,maxZ:80},solids:[]};
 const controller=walkController(),{keys,player}=controller;
 controller.spawn({x:0,z:0},0);
 controller.look(0,-35,.004);
 controller.advance(.016,scene,4.5);
 assert.ok(player.pitch>0&&player.pitch<.14);
 for(let i=0;i<60;i++)controller.advance(.016,scene,4.5);
 assert.ok(Math.abs(player.pitch-.14)<.0004);
 keys.add('KeyW');controller.advance(.016,scene,4.5);
 assert.ok(player.z>0&&player.z<.072);
 for(let i=0;i<60;i++)controller.advance(.016,scene,4.5);
 const release=player.z;keys.clear();
 for(let i=0;i<60;i++)controller.advance(.016,scene,4.5);
 assert.ok(player.z-release>.1&&player.z-release<.5);
 assert.equal(player.y,eyeHeight);
 assert.equal(controller.active(),false);
 keys.add('KeyW');controller.advance(.016,scene,4.5,true);
 controller.stop();
 const stopped=player.z;
 controller.advance(.1,scene,4.5);
 assert.equal(player.z,stopped);
});
test('each architectural design shares its skyline across two mesh detail levels',()=>{
 const assets=architectureMeshes(),outlines=new Set();
 assert.equal(buildingDesigns.length,6);
 for(const id of buildingDesigns){
  const near=assets['building-'+id+'-near'],far=assets['building-'+id];
  assert.ok(near.data.length>far.data.length*3);
  assert.equal(near.data.length%27,0);
  assert.ok(near.data.every(Number.isFinite));
  const surfaces=new Set(),bounds=asset=>{
   const result=[0,0,0];
   for(let i=0;i<asset.data.length;i+=asset.stride)
    for(let axis=0;axis<3;axis++)result[axis]=Math.max(result[axis],Math.abs(asset.data[i+axis]));
   return result;
  };
  for(let i=6;i<near.data.length;i+=near.stride)surfaces.add(near.data[i]);
  assert.ok(surfaces.has(1)&&surfaces.has(2)&&surfaces.has(3));
  assert.deepEqual(bounds(near),bounds(far));
  outlines.add(bounds(far).join(','));
 }
 assert.equal(outlines.size,6);
});
test('history retains the authored mesh instances, building origin and entrance',()=>{
 const world=makeWorld([archive,studio],'balanced');
 const building=world.buildings.find(item=>item.id==='1/0');
 const shell=world.parts.find(item=>item.kind.startsWith('building-')&&item.temporal===building.state);
 assert.ok(shell?.near);
 assert.deepEqual([shell.x,shell.z],[building.x,building.z]);
 const doorway=[building.door.x,building.door.z];
 world.update(2004,false,null);world.animate(1,0,false);
 assert.ok(shell.temporal.current>0);
 world.update(1980,false,null);world.animate(1,0,false);
 assert.equal(shell.temporal.current,0);
 assert.deepEqual([building.door.x,building.door.z],doorway);
 assert.ok(world.parts.includes(shell));
});
