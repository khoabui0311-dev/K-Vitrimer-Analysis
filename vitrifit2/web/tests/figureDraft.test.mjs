import test from "node:test";
import assert from "node:assert/strict";
import {autoSize,grownSize,overlayTraces,transferTraces} from "../src/figureDraft.ts";

const curve=(title,label,color,extra={})=>({label,color,role:"signal",axis:"y1",x:[1,2],y:[3,4],rows:[1,2],visible:true,
  inLegend:true,width:1.55,size:3,marker:"none",dash:"solid",xUnit:"°C",yUnit:"1",pin:{title,digest:title+"-d"},...extra});
const film=title=>({kind:"DMA",axes:{},traces:[curve(title,"tan δ","#126a77"),
  curve(title,"Tα · tan δ peak","#b2374b",{role:"marker",marker:"diamond",dash:"none"})]});
const data=({label,auto_label,color,...rest})=>rest;
const key=t=>t.label+t.color;

test("two films with the same quantity get distinct labels and colours, and unchanged data",()=>{
  const a=film("DMA-A"),b=film("DMA-B"),before=JSON.stringify([a,b]);
  const out=overlayTraces(a,b);
  assert.deepEqual(out.map(t=>t.label),["DMA-A · tan δ","DMA-A · Tα · tan δ peak","DMA-B · tan δ","DMA-B · Tα · tan δ peak"]);
  assert.deepEqual(out.slice(0,2).map(t=>t.color),["#126a77","#b2374b"]);
  assert.ok(!["#126a77","#b2374b"].includes(out[2].color));
  assert.equal(out[3].color,out[2].color);
  assert.deepEqual(out.map(data),[...a.traces,...b.traces].map(data));
  assert.equal(JSON.stringify([a,b]),before);
});
test("edited labels and styles on the panel are kept",()=>{
  const a=film("DMA-A");
  Object.assign(a.traces[0],{label:"Neat film",color:"#ff0000",width:3,dash:"dot"});
  const out=overlayTraces(a,film("DMA-B"));
  assert.deepEqual(out[0],a.traces[0]);
  assert.equal(out[2].label,"DMA-B · tan δ");
  assert.equal(out[2].color,"#126a77"); // free, so the source colour stays
});
test("many overlays and repeated source names stay unique",()=>{
  let plot=film("Film");
  for(let i=0;i<39;i++)plot={...plot,traces:overlayTraces(plot,film("Film"))};
  const signals=plot.traces.filter(t=>t.role==="signal");
  assert.equal(new Set(plot.traces.map(t=>t.label)).size,80);
  assert.equal(new Set(signals.map(t=>t.color)).size,40);
  assert.ok(plot.traces.every(t=>/^#[0-9a-f]{6}$/.test(t.color)));
});
test("relaxation curves keep fit and points together and name both samples",()=>{
  const relax=(title,temps)=>({kind:"relaxation",axes:{},traces:temps.flatMap((c,i)=>["measured","fit"].map(role=>
    curve(title,c+" °C"+(role==="fit"?" fit":""),["#126a77","#ba581d"][i],{role,pin:{title,mapping:{temperature_c:c}}})))});
  const out=overlayTraces(relax("A",[120,140]),relax("B",[160,180]));
  assert.deepEqual(out.map(t=>t.label).filter(l=>!l.endsWith("fit")),["A · 120 °C","A · 140 °C","B · 160 °C","B · 180 °C"]);
  assert.equal(out[4].color,out[5].color);
  assert.equal(new Set(out.map(t=>t.color)).size,4);
});
test("a label that already names its source is not prefixed again",()=>{
  const ir=title=>({kind:"FTIR",axes:{},traces:[curve(title,title,"#126a77")]});
  assert.deepEqual(overlayTraces(ir("IR-1"),ir("IR-2")).map(t=>t.label),["IR-1","IR-2"]);
});
const relax=(id,title,c,{sha,both}={})=>({kind:"relaxation",axes:{},traces:["measured","fit"].map(role=>
  curve(title,(both?title+" · ":"")+c+" °C"+(role==="fit"?" fit":""),"#126a77",{role,inLegend:role!=="fit",
    pin:{title,workbook_id:id,dataset_sha256:sha,mapping:{temperature_c:c}}}))});
const listed=traces=>traces.filter(t=>t.inLegend).map(t=>t.label);
test("numeric names that occur inside a temperature still name their curve",()=>{
  for(const [a,b] of [["2","1"],["1","2"],["12","20"]]) {
    const out=overlayTraces(relax("wbk-a"+a,a,120),relax("wbk-b"+b,b,120));
    assert.deepEqual(listed(out),[a+" · 120 °C",b+" · 120 °C"]);
    assert.deepEqual(out.map(t=>t.pin.title),[a,a,b,b]);
  }
});
test("equal names from different datasets carry a stable dataset ID in either order",()=>{
  const a=relax("sheet-aaaaaa","Film",120,{both:true}),b=relax("sheet-bbbbbb","Film",120,{both:true,sha:"c0ffee99"});
  const sent=transferTraces({...a,traces:[...a.traces,...b.traces]});
  assert.deepEqual(sent.map(t=>t.label),["Film [aaaaaa] · 120 °C","Film [aaaaaa] · 120 °C fit","Film [c0ffee] · 120 °C","Film [c0ffee] · 120 °C fit"]);
  assert.deepEqual(listed(overlayTraces(b,a)),["Film [c0ffee] · 120 °C","Film [aaaaaa] · 120 °C"]);
  // Names that become shared later are qualified later; a third overlay does not repeat the ID.
  const first={...a,traces:transferTraces(relax("sheet-aaaaaa","Film",120))};
  assert.deepEqual(listed(first.traces),["120 °C"]);
  const two={...a,traces:overlayTraces(first,b)},three=overlayTraces(two,relax("sheet-cccccc","Film",120));
  assert.deepEqual(listed(three),["Film [aaaaaa] · 120 °C","Film [c0ffee] · 120 °C","Film [cccccc] · 120 °C"]);
  two.traces[0]={...two.traces[0],label:"Control",color:"#cc0000"};
  assert.deepEqual(overlayTraces(two,relax("sheet-cccccc","Film",120))[0],two.traces[0]);
});
test("two results of one dataset are numbered, and unique labels stay as sent",()=>{
  const a=relax("sheet-aaaaaa","Film",120);
  assert.deepEqual(listed(overlayTraces(a,a)),["Film · 120 °C","Film · 120 °C (curve 2)"]);
  const series={...a,traces:[...a.traces,...relax("sheet-bbbbbb","Film",140).traces]};
  assert.deepEqual(transferTraces(series).map(t=>t.label),series.traces.map(t=>t.label));
  assert.deepEqual(transferTraces(series).map(({auto_label,...t})=>t),series.traces);
});
test("only a recorded automatic size grows",()=>{
  assert.deepEqual([1,3].map(n=>[autoSize(n).pub_w,autoSize(n).pub_h]),[[14,9],[17,18]]);
  assert.deepEqual(grownSize({...autoSize(2)},3),autoSize(3));
  for(const mode of ["chosen",undefined])
    assert.deepEqual(grownSize({pub_preset:"Custom",pub_w:17,pub_h:9,pub_size_mode:mode},3),{});
});
