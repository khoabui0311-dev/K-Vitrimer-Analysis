import test from "node:test";
import assert from "node:assert/strict";
import {suggestLayout} from "../src/workbookModel.ts";
import {accepts,buildPlotFromColumns,canJoin,newDraft,parseRows,rowText,splitBy,typeOf,withAxis,withBars,withMeasure,withType,settle} from "../src/genericPlot.ts";

const col=(key,name,unit="",quantity="")=>({key,name,unit,quantity,letter:""});
const sheet=(extra={})=>({key:"d1",title:"Sheet",file:"a.csv",rev:3,dirty:false,saved:{id:"rec",dataset_sha256:"f".repeat(64)},datasetId:"w",
  columns:[col("t","Time","s","Time"),col("s","Stress","MPa","Stress"),col("e","SD","MPa"),col("k","Strain","%","Strain"),col("c","Film")],
  cells:[["3","0.30000000000000004","0.1","5","A"],["1","2","0.2","6","B"],["2","n/a","0.3","","A"],["","","","",""]],
  plot:{x:"t",y:["s"],y2:["k"]},...extra});
const d=sheet();

test("chosen columns become curves in row order, with units, row numbers and stable ids",()=>{
  const {plot,errors,warnings}=buildPlotFromColumns(newDraft(d),[d]);
  assert.deepEqual(errors,[]);
  const [a,b]=plot.traces;
  assert.deepEqual([a.x,a.y,a.rows],[[3,1,2],[.1+.2,2,null],[1,2,3]]);
  assert.deepEqual([a.axis,b.axis,a.xUnit,a.yUnit,b.yUnit],["y1","y2","s","MPa","%"]);
  assert.deepEqual([a.pin.x_id,a.pin.y_id,a.pin.dataset_id,a.pin.workbook_id],["t","s","rec","w"]);
  assert.equal(plot.axes.y2.unit,"%");assert.equal(plot.axes.y1.color,a.color);
  assert.match(warnings.join(),/1 cell\(s\) of “Stress” are not numbers \(first: row 3, “n\/a”\)/);
});
test("unsaved sheets carry no saved identity",()=>{
  const {plot}=buildPlotFromColumns(newDraft(d),[sheet({dirty:true})]);
  assert.equal(plot.traces[0].pin.dataset_id,undefined);
});
test("rows are typed as ranges and never sorted by value",()=>{
  assert.deepEqual(parseRows("2-3, 1",3),[1,2,3]);assert.deepEqual(parseRows("",2),[1,2]);
  assert.equal(rowText([1,2,3,5,8,9]),"1-3, 5, 8-9");
  for(const bad of ["0","4","3-2","a","1.5"])assert.throws(()=>parseRows(bad,3));
});
test("bars, errors and bins must be chosen, nothing is assumed",()=>{
  const base=newDraft(d), one={...base,series:[base.series[0]]};
  assert.match(buildPlotFromColumns({...one,type:"bar",positions:"category"},[d]).errors.join(),/Choose what the bars show/);
  assert.match(buildPlotFromColumns({...one,type:"bar",bars:{...one.bars,basis:"mean"}},[d]).errors.join(),/error bars of the means/);
  assert.match(buildPlotFromColumns({...one,type:"histogram"},[d]).errors.join(),/Choose the bins/);
});
test("categories keep the text of the cells",()=>{
  const base=newDraft(d), draft={...base,type:"bar",positions:"category",series:[{...base.series[0],x:"c",yerr:"e",rows:"1-2"}],bars:{...base.bars,basis:"values"}};
  const {plot,errors}=buildPlotFromColumns(draft,[d]);
  assert.deepEqual(errors,[]);
  assert.deepEqual([plot.traces[0].categories,plot.traces[0].x,plot.traces[0].errors.y.values],[["A","B"],[],[.1,.2]]);
});
test("a histogram takes one column, and its Y unit follows the height",()=>{
  const base=newDraft(d), draft={...base,type:"histogram",series:[base.series[0]],histogram:{...base.histogram,measure:"density",bins:{mode:"count",count:4}}};
  const {plot}=buildPlotFromColumns(draft,[d]);
  assert.deepEqual([plot.axes.y1.unit,plot.histogram.unit,plot.traces[0].y],["1/MPa","MPa",[]]);
  const next=settle(withMeasure(plot,{measure:"percent"}));
  assert.deepEqual([next.axes.y1.unit,next.axes.y1.title],["%","Percent"]);
  assert.equal(settle({...plot,axes:{...plot.axes,x:{...plot.axes.x,unit:"kPa"}}}).axes.y1.unit,"1/kPa");
});
test("other units on one axis, removed columns and closed sheets are named",()=>{
  const base=newDraft(d), same={...base,series:base.series.map(s=>({...s,axis:"y1"}))};
  assert.match(buildPlotFromColumns(same,[d]).errors.join(),/“Strain” is in %, the Left Y axis is in MPa/);
  const gone=sheet({columns:d.columns.filter(c=>c.key!=="s"),cells:d.cells.map(r=>r.filter((_,i)=>i!==1))});
  assert.match(buildPlotFromColumns(base,[gone]).errors.join(),/The Y column was removed/);
  assert.match(buildPlotFromColumns(base,[]).errors.join(),/Its sheet was closed/);
});
test("one curve per entry of a column keeps every row once",()=>{
  const base=newDraft(d), next=splitBy(base,"s1",d,"c");
  assert.deepEqual(next.series.map(s=>[s.id,s.label,s.rows]),[["s1","A","1, 3"],["s3","B","2"],["s2","",""]]);
});
test("type and axis changes keep the data of the curve",()=>{
  const {plot}=buildPlotFromColumns(newDraft(d),[d]);
  for(const type of ["line","scatter","linesymbol","step","bar"]) {
    const next=withType(plot,0,type);
    assert.equal(typeOf(next.traces[0]),type);
    assert.equal(next.traces[0].y,plot.traces[0].y);assert.equal(next.traces[0].rows,plot.traces[0].rows);
  }
  assert.equal(accepts(plot,0,"y2"),false);
  assert.equal(withAxis(plot,0,"y2"),plot);
  const third=withAxis(plot,1,"y3");
  assert.deepEqual([third.traces[1].axis,third.axes.y3.unit,third.axes.y3.title],["y3","%","Strain"]);
  const counts=withBars(withType(third,0,"bar"),{basis:"count"});
  assert.deepEqual([counts.axes.y1.unit,withBars(counts,{basis:"sum"}).axes.y1.unit],["1","MPa"]);
});
test("the error of a mean is asked for whenever means are chosen",()=>{
  const {plot}=buildPlotFromColumns(newDraft(d),[d]), one=withType(plot,0,"bar");
  assert.equal(one.bars.basis,"values");
  const mean=withBars(one,{basis:"mean"});
  assert.equal(mean.bars.error,"");
  assert.equal(withBars(mean,{width:.5}).bars.error,"");
  const chosen=withBars(mean,{error:"sd"});
  assert.equal(chosen.bars.error,"sd");
  assert.equal(withBars(chosen,{gap:.2}).bars.error,"sd");
  assert.equal(withBars(withBars(chosen,{basis:"sum"}),{basis:"mean"}).bars.error,"");
  assert.equal(withBars(mean,{error:"none"}).bars.error,"none");
});
test("a histogram says how values on bin edges are compared",()=>{
  const base=newDraft(d), draft={...base,type:"histogram",series:[base.series[0]],histogram:{...base.histogram,bins:{mode:"count",count:4}}};
  const {plot}=buildPlotFromColumns(draft,[d]), {rule,...older}=plot.histogram;
  assert.equal(rule,"decimal");
  assert.equal(withMeasure({...plot,histogram:older},{bins:{mode:"count",count:5}}).histogram.rule,"decimal");
});
test("plots join only with fitting units, X kind and bar rules",()=>{
  const {plot}=buildPlotFromColumns(newDraft(d),[d]);
  assert.equal(canJoin(plot,plot),true);
  assert.equal(canJoin(plot,{...plot,x_mode:"category"}),false);
  assert.equal(canJoin(plot,{...plot,traces:plot.traces.map(t=>({...t,yUnit:"s"}))}),false);
  assert.equal(canJoin(plot,withType(plot,0,"bar")),false);
});
test("a column of names does not turn measurements into header rows",()=>{
  const names=[["Time","Modulus","Film"],["s","Pa",""],["0","5","A"],["10","4","B"],["20","3",""],["30","2","A"]];
  assert.deepEqual(suggestLayout(names),{namesRow:0,unitsRow:1,dataRow:2,splitUnits:false});
  assert.equal(suggestLayout(names.filter((_,i)=>i!==1)).dataRow,1);
  // Text above numbers in the same column stays a header.
  assert.equal(suggestLayout([["Time","Modulus"],["s","Pa"],["run 1","2"],["0","5"],["10","4"]]).dataRow,3);
  const meta=[["Sample","PMMA"],["Mass","5"],["Rate","3"],["Gas","N2"],["Flow","50"],["Pan","2"],["Time","T"],["0","20"],["1","21"],["2","22"]];
  assert.deepEqual(suggestLayout(meta),{namesRow:6,unitsRow:null,dataRow:7,splitUnits:false});
});
