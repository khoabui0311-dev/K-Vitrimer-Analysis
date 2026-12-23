import test from "node:test";
import assert from "node:assert/strict";
import {changedPath,record,redo,start,undo} from "../src/figureHistory.ts";
import {convert,create,moved,panelAt,plain,points,toPage,toPanel,valueAt} from "../src/figureAnnotations.ts";

const g={box:[.1,.1,.6,.9],x:{min:0,max:200,scale:"linear",unit:"°C"},y1:{min:1,max:1000,scale:"log",unit:"MPa"},y2:{min:1,max:0,scale:"linear",unit:"1"}};

test("undo and redo return the same objects, and a new change drops the redo steps",()=>{
  const a={n:1},b={n:2},c={n:3};
  let h=record(record(start(a),b,0),c,5000);
  h=undo(h);assert.equal(h.present,b);
  h=undo(h);assert.equal(h.present,a);assert.equal(undo(h),h);
  h=redo(h);assert.equal(h.present,b);
  h=record(h,a,9000);assert.equal(h.future.length,0);assert.equal(redo(h),h);
});
test("typing in one field is one step, other fields and pauses are separate steps",()=>{
  const d=(t,u)=>({style:{size:8},panels:[{title:t,unit:u}]});
  let h=start(d("","m"));
  for(const [i,t] of ["a","ab","abc"].entries())h=record(h,{...d(t,"m"),style:h.present.style},i*300);
  assert.equal(h.past.length,1);
  h=record(h,{...d("abc","s"),style:h.present.style},700);assert.equal(h.past.length,2);
  h=record(h,{...d("abc","t"),style:h.present.style},9000);assert.equal(h.past.length,3);
  assert.equal(changedPath({a:1,b:1},{a:2,b:2}),"");
  assert.equal(changedPath({p:[{x:1}]},{p:[{x:2}]}),"/p/0/x");
});
test("history is bounded",()=>{
  let h=start({n:0});
  for(let i=1;i<300;i++)h=record(h,{n:i},i*5000);
  assert.equal(h.past.length,100);
});
test("pointer positions, plot fractions and values agree",()=>{
  assert.equal(panelAt([g],{x:.2,y:.5}),0);assert.equal(panelAt([g],{x:.7,y:.5}),-1);
  const p=toPanel(g,{x:.35,y:.5});assert.ok(Math.abs(p.x-.5)<1e-12&&Math.abs(p.y-.5)<1e-12);
  assert.deepEqual(toPage(g,{x:0,y:0}),{x:.1,y:.9});
  assert.equal(valueAt(.5,g.x),100);assert.equal(valueAt(2/3,g.y1),100);assert.equal(valueAt(.25,g.y2),.75);
});
test("placing, moving and converting keep the drawn place",()=>{
  const a=create("arrow",g,{x:.5,y:1/3},{x:.75,y:2/3},["arrow-1"]);
  assert.equal(a.id,"arrow-2");assert.deepEqual([a.x,a.y,a.x2,a.y2],[100,10,150,100]);
  const head=moved(a,g,1,{x:.25,y:0});assert.deepEqual([head.x,head.y,head.x2,head.y2],[100,10,50,1]);
  const page=convert(a,{space:"axes"},g);assert.deepEqual([page.x,page.y,page.x2],[.5,.3333,.75]);assert.equal(page.xUnit,undefined);
  const right=convert(create("hline",g,{x:0,y:.25},undefined,[]),{axis:"y2"},g);assert.equal(right.y,.75);assert.equal(right.yUnit,"1");
  assert.equal(right.x,undefined);
});
test("annotations keep their place when the display unit changes, and hide outside the axes",()=>{
  const line=create("hline",g,{x:0,y:2/3},undefined,[]);
  const gpa={...g,y1:{min:.001,max:1,scale:"log",unit:"GPa"}};
  assert.ok(Math.abs(points(line,gpa)[0].y-2/3)<1e-9);
  assert.equal(points({...line,y:5000},g),null);assert.equal(points({...line,y:-5},g),null);
  assert.deepEqual(convert({...line,y:5000},{space:"axes"},g),{...line,y:5000});
});
test("plain text drops markup only",()=>assert.equal(plain("<i>T</i>_{α} 10^{-3} a_b"),"Tα 10-3 a_b"));
