import assert from "node:assert/strict";
import test from "node:test";
import {sourceView,viewText,withView} from "../src/sourceView.ts";

const axis=(unit,scale="linear",more={})=>({unit,scale,title:"",rangeMode:"auto",min:"",max:"",...more});
const plot={kind:"workbook",axes:{x:axis("s","log"),y1:axis("MPa"),y2:axis("1")},traces:[{x:[1,2,3],y:[1,2,3]}]};
const graph=(x,y,more={})=>({data:[{x:[1,2,3]}],_fullLayout:{xaxis:{type:"log",autorange:false,range:x},yaxis:{type:"linear",autorange:!y,range:y??[0,1]},...more}});

test("a zoomed source is read in the units of its axes",()=>{
  assert.deepEqual(sourceView(graph([0,2],[5,1]),plot),{x:[1,100],y1:[1,5]});
  assert.deepEqual(sourceView(graph([0,2]),plot),{x:[1,100]});
});
test("no zoom, other data, another scale or manual limits give no offer",()=>{
  assert.equal(sourceView(null,plot),null);
  assert.equal(sourceView({...graph([0,2]),data:[{x:[1]}]},plot),null);
  assert.equal(sourceView({data:[{x:[1,2,3]}],_fullLayout:{xaxis:{type:"linear",autorange:false,range:[0,2]}}},plot),null);
  assert.equal(sourceView(graph([0,2]),{...plot,axes:{...plot.axes,x:axis("s","log",{rangeMode:"manual"})}}),null);
});
test("using the zoom sets limits only",()=>{
  const view={x:[1,100],y1:[1,5]}, next=withView(plot,view);
  assert.equal(next.traces,plot.traces);
  assert.deepEqual([next.axes.x.rangeMode,next.axes.x.min,next.axes.x.max,next.axes.y2],["manual","1","100",plot.axes.y2]);
  assert.equal(viewText(view,plot),"X 1 to 100 s, left Y 1 to 5 MPa");
});
