const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');

test('cover slots remove artwork before widening rows and preserve the same card controls',()=>{
 const context=vm.createContext({
  addEventListener(){},matchMedia:()=>({matches:false}),document:{addEventListener(){}},
 });
 context.window=context;
 vm.runInContext(fs.readFileSync(path.resolve(__dirname,'../static/view-mode.js'),'utf8'),context);
 const {coverSlot,syncCovers}=context.LibraryView;
 const art={hasAttribute:name=>name==='data-library-art'},body={selected:true,hasAttribute:()=>false};
 const card={children:[null,art,body]};
 const slot={
  get nextElementSibling(){return card.children[1];},
  content:{
   firstElementChild:null,
   append(node){assert.equal(node,art);this.firstElementChild=node;card.children.splice(1,1);},
  },
  after(content){card.children.splice(1,0,content.firstElementChild);content.firstElementChild=null;},
 };
 card.children[0]=slot;
 const grid={
  querySelectorAll(selector){assert.equal(selector,'template[data-library-cover]');return [slot];},
  classList:{toggle(name,hidden){assert.equal(name,'text-list');assert.equal(slot.nextElementSibling,hidden?body:art);}},
 };
 assert.match(coverSlot('<img>',true),/^<template data-library-cover><img><\/template>$/);
 assert.match(coverSlot('<img>',false),/^<template data-library-cover><\/template><img>$/);
 for(const hidden of [true,true,false,false,true,false])syncCovers(grid,'text-list',hidden);
 assert.deepEqual(card.children,[slot,art,body]);
 assert.equal(body.selected,true);
});

test('time capsule uses the same cover preference and retains filters across views',async()=>{
 const events=new Map(),store=new Map([['imagesHidden','false']]);
 const controls=new Map();
 const classes=new Set();
 let reads=0;
 const root={
  classList:{add:key=>classes.add(key),toggle:(key,on)=>on?classes.add(key):classes.delete(key)},
  setAttribute(){},removeAttribute(){},addEventListener(){},
  querySelector(key){
   if(!controls.has(key))controls.set(key,{setAttribute(){},checked:false});
   return controls.get(key);
  },
 };
 const work={code:'DEMO-001',title_zh:'雨港',title_ja:'雨の港',release_date:'2022-11-26',years_ago:4,
  match_kind:'exact_day',cover_url:'/local/cover',samples:[{image_url:'/local/still'}],
  summary_zh:'本地简介。',summary_ja:'あらすじ。',actors:[],playable:true,watched:false};
 const context=vm.createContext({
  Event:class Event {constructor(type){this.type=type;}},
  addEventListener(type,fn){if(!events.has(type))events.set(type,[]);events.get(type).push(fn);},
  dispatchEvent(event){for(const fn of events.get(event.type)||[])fn(event);},
  matchMedia:()=>({matches:false}),
  document:{addEventListener(){}},
  performance:{now:()=>10},
  localStorage:{getItem:key=>store.get(key)??null,setItem:(key,value)=>store.set(key,value)},
  fetch:async()=>{reads++;return {ok:true,json:async()=>({date:'2026-11-26',exact:[work],
   history:[{...work,code:'DEMO-002',playable:false,release_date:'2021-11-10'}],exact_count:1})};},
 });
 context.window=context;
 for(const file of ['view-mode.js','time-capsule.js'])
  vm.runInContext(fs.readFileSync(path.resolve(__dirname,'../static',file),'utf8'),context);
 context.addEventListener('work-view-changed',()=>context.TimeCapsule.refresh(root));
 await context.TimeCapsule.render(root);
 const results=root.querySelector('[data-capsule-results]');
 const playable=root.querySelector('[data-capsule-playable]');
 assert.match(results.innerHTML,/capsule-cover/);
 assert.match(results.innerHTML,/capsule-card[^>]*data-work-motion/);
 assert.match(results.innerHTML,/capsule-cover[^>]*data-work-art/);
 assert.match(results.innerHTML,/capsule-stills/);
 playable.checked=true;
 playable.onchange();
 assert.doesNotMatch(results.innerHTML,/DEMO-002/);
 context.LibraryView.set(true);
 assert.ok(classes.has('capsule-list'));
 assert.doesNotMatch(results.innerHTML,/<img/);
 assert.match(results.innerHTML,/capsule-card[^>]*data-work-motion/);
 assert.match(results.innerHTML,/data-motion-code/);
 assert.match(results.innerHTML,/data-motion-title/);
 assert.match(results.innerHTML,/雨の港/);
 assert.doesNotMatch(results.innerHTML,/DEMO-002/);
 store.set('imagesHidden','false');
 context.dispatchEvent({type:'storage',key:'imagesHidden',newValue:'false'});
 assert.ok(!classes.has('capsule-list'));
 assert.match(results.innerHTML,/<img/);
 assert.equal(reads,1);
});
