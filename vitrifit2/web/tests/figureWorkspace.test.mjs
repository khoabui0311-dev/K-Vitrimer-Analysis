import assert from "node:assert/strict";
import test from "node:test";
import {previewQueue} from "../src/previewQueue.ts";
import {grownFrom,remember,remembered,styleFor,forgetStyle} from "../src/figureMemory.ts";
import {selectAt} from "../src/figurePick.ts";
import {proposeAxes,withProposal,buildPlotFromColumns,newDraft} from "../src/genericPlot.ts";

const pause=ms=>new Promise(r=>setTimeout(r,ms));
function bench(patience) {
  const open=[], log=[];
  const queue=previewQueue({wait:5,patience,run:(input,signal)=>new Promise((ok,bad)=>{open.push({input,ok:()=>ok("img "+input),bad});signal.addEventListener("abort",()=>bad(Error("aborted")));}),
    done:d=>log.push(["done",d.key,d.result]),failed:(key,e)=>log.push(["failed",key,e.message]),drop:r=>log.push(["drop",r])});
  return {queue,open,log};
}
test("one drawing at a time: only the newest change follows, and an outdated drawing is not shown",async()=>{
  const {queue,open,log}=bench();
  queue.want("a","A");await pause(12);
  queue.want("b","B");await pause(12);queue.want("c","C");await pause(12);
  assert.deepEqual(open.map(o=>o.input),["A"]);
  open[0].ok();await pause(2);
  assert.deepEqual(open.map(o=>o.input),["A","C"]);
  assert.deepEqual(log,[["drop","img A"]]);
  open[1].ok();await pause(2);
  assert.deepEqual(log.at(-1),["done","c","img C"]);
});
test("typing asks once, and going back to what is shown asks nothing",async()=>{
  const {queue,open,log}=bench();
  for(const k of ["1","12","120"]){queue.want(k,k);await pause(1);}
  await pause(12);assert.deepEqual(open.map(o=>o.input),["120"]);
  queue.clear();open[0].ok();await pause(2);
  assert.deepEqual(log,[["drop","img 120"]]);
});
test("an error belongs to its own settings, and a drawing that hangs is given up for a newer one",async()=>{
  const {queue,open,log}=bench(15);
  queue.want("a","A");await pause(12);open[0].bad(Error("no"));await pause(2);
  assert.deepEqual(log,[["failed","a","no"]]);
  queue.want("b","B");await pause(12);queue.want("c","C");await pause(40);
  assert.deepEqual(open.map(o=>o.input),["A","B","C"]);
  open[2].ok();await pause(2);
  assert.deepEqual(log.slice(1),[["done","c","img C"]]);
});
const store=()=>{const m=new Map();return {getItem:k=>m.get(k)??null,setItem:(k,v)=>m.set(k,v),removeItem:k=>m.delete(k)};};
test("size and type are remembered, scientific and file settings are not",()=>{
  const s=store(), style={pub_preset:"Custom",pub_w:8.4,pub_h:6,pub_journal:"x",pub_journal_column:"single",pub_relfont_family:"DejaVu Serif",pub_text_mode:undefined,pub_all_vertices:true,pub_dpi:1200};
  remember({pub_all_vertices:true,pub_text_mode:undefined,pub_dpi:1200},style,1,s);
  assert.equal(remembered(s),null);
  remember({pub_w:8.4},style,1,s);remember({pub_relfont_family:"DejaVu Serif"},style,1,s);
  const one=styleFor(1,remembered(s));
  assert.deepEqual(one,{pub_relfont_family:"DejaVu Serif",pub_preset:"Custom",pub_w:8.4,pub_h:6,pub_journal:"x",pub_journal_column:"single",pub_size_mode:"auto"});
  const four=styleFor(4,remembered(s));
  assert.equal(four.pub_w,8.4);assert.equal(four.pub_h,18); // the height of one panel is not forced on four
  // A panel added to a figure that still has the remembered size keeps the width. Any other size behaves as before.
  assert.deepEqual([grownFrom(one,1,4,remembered(s)).pub_w,grownFrom(one,1,4,remembered(s)).pub_h],[8.4,18]);
  assert.deepEqual(grownFrom({...one,pub_w:9,pub_size_mode:"chosen"},1,4,remembered(s)),{});
  assert.equal(grownFrom({pub_preset:"Custom",pub_w:14,pub_h:9,pub_size_mode:"auto"},1,2,remembered(s)).pub_w,17);
  remember({pub_w:14},{pub_preset:"Custom",pub_w:14,pub_h:9},1,s);
  assert.equal(remembered(s).size,undefined); // back at the automatic size
  forgetStyle(s);assert.deepEqual(styleFor(1,remembered(s)),{});
  s.setItem("vitrifit-figure-style","{broken");assert.deepEqual(styleFor(1,remembered(s)),{});
});
test("an empty plot area selects its panel, the paper selects the page",()=>{
  const g={box:[.2,.1,.9,.8],axes:{x:[.2,.8,.9,.9]},curves:[]};
  assert.deepEqual(selectAt([g],{x:.5,y:.3},1000,1000,0),{panel:0,kind:"panel"});
  assert.deepEqual(selectAt([g],{x:.05,y:.95},1000,1000,2),{panel:2,kind:"page"});
  assert.deepEqual(selectAt([g],{x:.5,y:.85},1000,1000,0),{panel:0,kind:"axis",side:"x"});
});
const sheet=units=>({key:"d",title:"S",columns:units.map((unit,i)=>({key:"k"+i,name:"C"+i,quantity:"",unit})),cells:[units.map((_,i)=>String(i+1)),units.map((_,i)=>String(i+2))],
  plot:{x:"k0",y:units.slice(1).map((_,i)=>"k"+(i+1)),y2:[]},source:"",saved:null,dirty:false,rev:0});
test("axes are proposed from the units and only used when accepted",()=>{
  const d=sheet(["s","Pa","MPa","1","°C"]), draft={...newDraft(d),axes:{y1:{unit:"Pa"},y2:{unit:"%",rangeMode:"manual",min:"0",max:"1"}}}, before=structuredClone(draft);
  assert.ok(buildPlotFromColumns(draft,[d]).errors.length);
  const p=proposeAxes(draft,[d]);
  assert.deepEqual(p.axes.map(a=>[a.side,a.names]),[["y1",["C1","C2"]],["y2",["C3"]],["y3",["C4"]]]);
  assert.deepEqual(draft,before);
  const next=withProposal(draft,p), {plot,errors}=buildPlotFromColumns(next,[d]);
  assert.deepEqual(errors,[]);assert.deepEqual(plot.traces.map(t=>t.axis),["y1","y1","y2","y3"]);
  assert.equal(plot.axes.y2.unit,"1");assert.equal(plot.axes.y2.rangeMode,"auto"); // typed for other curves
  assert.equal(proposeAxes(next,[d]),null);
});
test("a missing unit is named and never assigned; four units have no proposal",()=>{
  const d=sheet(["s","Pa","","°C"]), p=proposeAxes(newDraft(d),[d]);
  assert.deepEqual(p.unset,["C2"]);assert.equal(p.assign.s2,undefined);
  const four=sheet(["s","Pa","1","°C","Hz"]), q=proposeAxes(newDraft(four),[four]);
  assert.deepEqual([q.axes,q.units,q.assign],[[],4,{}]);
  const same=sheet(["s","Pa","kPa"]);assert.equal(proposeAxes(newDraft(same),[same]),null);
});
