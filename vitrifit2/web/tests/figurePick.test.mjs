import assert from "node:assert/strict";
import test from "node:test";
import {curveAt,legendCorner,pickAt} from "../src/figurePick.ts";
import {drawnLimits} from "../src/figureAnnotations.ts";

const span={min:0,max:10,scale:"linear",unit:"s"};
const g={box:[.2,.1,.9,.8],x:span,y1:span,legend:[.7,.12,.88,.2],axes:{x:[.2,.8,.9,.9],y1:[.1,.1,.2,.8]},curves:[
  {index:0,line:true,points:[[.2,.5],[.4,.5],null,[.6,.5],[.8,.5]]},{index:3,line:false,points:[[.3,.7],[.5,.7]]}]};
const at=(x,y)=>pickAt([g],{x,y},1000,1000);

test("a click finds the legend, the nearest curve, then the axis",()=>{
  assert.deepEqual(at(.75,.15),{panel:0,kind:"legend"});
  assert.deepEqual(at(.33,.504),{panel:0,kind:"curve",index:0});
  assert.deepEqual(at(.301,.703),{panel:0,kind:"curve",index:3});
  assert.deepEqual(at(.5,.85),{panel:0,kind:"axis",side:"x"});
  assert.deepEqual(at(.15,.4),{panel:0,kind:"axis",side:"y1"});
  assert.equal(at(.5,.3),null);
  assert.equal(at(.05,.95),null);
});
test("a gap in the data and the space between points belong to no curve",()=>{
  assert.equal(curveAt(g,{x:.5,y:.5},1000,1000),null);
  assert.equal(curveAt(g,{x:.4,y:.7},1000,1000),null);
});
test("a bar is picked by its column",()=>{
  const bars={...g,legend:undefined,curves:[{index:0,box:[.3,.1,.4,.8]},{index:2,box:[.6,.1,.7,.8]}]};
  assert.deepEqual(pickAt([bars],{x:.65,y:.2},1000,1000),{panel:0,kind:"curve",index:2});
});
test("the legend corner is stated in the plot area",()=>{
  assert.deepEqual(legendCorner(g,.2,.1),[0,1]);
  assert.deepEqual(legendCorner(g,.55,.45),[.5,.5]);
});
test("manual limits start where the axis is drawn",()=>{
  for(const s of [{min:5.95696261204143,max:3347.847111337796,scale:"log"},{min:-.0123456789,max:.98765432,scale:"linear"},{min:250.25,max:19.5,scale:"linear"},{min:1e-9,max:3e-9,scale:"linear"}]){
    const [lo,hi]=drawnLimits(s).map(Number), [a,b]=[s.min,s.max].sort((p,q)=>p-q);
    assert.ok(lo<hi&&Math.abs(lo-a)<=(b-a)*2e-6&&Math.abs(hi-b)<=(b-a)*2e-6,JSON.stringify([s,lo,hi]));
  }
});
