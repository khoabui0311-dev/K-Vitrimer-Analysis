import test from "node:test";
import assert from "node:assert/strict";
import {autoSize,isAutoSize,overlayTraces} from "../src/figureDraft.ts";

const curve=(title,label,color,extra={})=>({label,color,role:"signal",axis:"y1",x:[1,2],y:[3,4],rows:[1,2],visible:true,
  inLegend:true,width:1.55,size:3,marker:"none",dash:"solid",xUnit:"°C",yUnit:"1",pin:{title,digest:title+"-d"},...extra});
const film=title=>({kind:"DMA",axes:{},traces:[curve(title,"tan δ","#126a77"),
  curve(title,"Tα · tan δ peak","#b2374b",{role:"marker",marker:"diamond",dash:"none"})]});
const data=({label,color,...rest})=>rest;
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
test("automatic size is recognised only when unchanged",()=>{
  assert.ok(isAutoSize({...autoSize(4),pub_dpi:300},4));
  assert.deepEqual([autoSize(1),autoSize(3)].map(s=>[s.pub_w,s.pub_h]),[[14,9],[17,18]]);
  assert.ok(!isAutoSize({...autoSize(4),pub_h:14},4));
  assert.ok(!isAutoSize({...autoSize(1),pub_preset:"ACS/RSC Double-Column (170 x 140 mm)"},1));
});
