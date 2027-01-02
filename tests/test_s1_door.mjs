import {test} from 'node:test';
import assert from 'node:assert/strict';
import {plan,atS1Door} from '../static/quarter/plan.mjs';

test('S1 north entrance is reachable from the map and the old bookshop stays closed',()=>{
 const {lots}=plan({items:[{slot:0,interior:'s1'},{slot:3},{slot:4}]});
 const front=lots[0];
 assert.ok(atS1Door(front,{x:front.px,z:front.pz}));
 assert.ok(atS1Door(front,{x:1,z:-57}));
 for(const point of [{x:24,z:-23},{x:0,z:-23},{x:0,z:-70},{x:8,z:-55}]){
  assert.equal(atS1Door(front,point),false);
 }
 assert.equal(atS1Door(lots[3],{x:26,z:-23}),false);
 assert.equal(atS1Door(undefined,{x:0,z:-55}),false);
});
test('door rotates with the S1 facade and does not depend on a fixed tenant slot',()=>{
 const {lots}=plan({items:[{slot:0},{slot:3,interior:'s1'}]});
 assert.equal(atS1Door(lots[0],{x:0,z:-55}),false);
 assert.ok(atS1Door(lots[3],{x:25,z:-23}));
 assert.equal(atS1Door(lots[3],{x:25,z:-30}),false);
});
