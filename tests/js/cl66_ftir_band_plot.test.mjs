// CL-66: plot selections use the CL-43 mapping and never alter the measured axis.
// Run: node --experimental-strip-types --test tests/js/cl66_ftir_band_plot.test.mjs   (Node 22)
import test from "node:test";
import assert from "node:assert/strict";
import {snapDrag,baselinePreview,anchorsBracketBand,shapeEdits,selectionShapes} from "../../vitrifit2/web/src/ftirBandPlot.ts";
import {selectWavenumberWindow} from "../../vitrifit2/web/src/ftirWavenumberSelection.ts";

const asc=Object.freeze(Array.from({length:201},(_,i)=>1500+2*i));
const desc=Object.freeze([...asc].reverse());

test("a drag snaps exactly as typed input would (both file orders, either drag direction)",()=>{
  for(const axis of [asc,desc])for(const [a,b] of [[1661.3,1739.2],[1739.2,1661.3]]){
    const s=snapDrag(axis,a,b,3);
    assert.equal(s.ok,true);
    const typed=selectWavenumberWindow(axis,String(a),String(b),{minPoints:3});
    assert.deepEqual(s.selection.rows,typed.rows);
    assert.deepEqual(s.values,["1662","1740"]);
    assert.equal(s.notice,"");
    // the snapped field values map back to the same rows, exactly
    const again=selectWavenumberWindow(axis,s.values[0],s.values[1],{minPoints:3});
    assert.deepEqual(again.rows,s.selection.rows);assert.equal(again.low.how,"exact");assert.equal(again.high.how,"exact");
  }
});
test("midpoint ties select inward, as for typed input",()=>{
  const s=snapDrag(asc,1661,1741,3);
  assert.deepEqual(s.values,["1662","1740"]);
});
test("drag past the spectrum end is moved to the end and disclosed",()=>{
  const s=snapDrag(desc,1450,1520,2);
  assert.equal(s.ok,true);assert.deepEqual(s.values,["1500","1520"]);assert.match(s.notice,/past the measured spectrum/);
});
test("too-narrow drags are refused, not widened",()=>{
  assert.equal(snapDrag(asc,1600.2,1600.4,2).ok,false);
  const r=snapDrag(asc,1600,1602,3);assert.equal(r.ok,false);assert.match(r.message,/at least 3 measured points/);
  assert.equal(snapDrag(asc,NaN,1600,2).ok,false);
});
test("baseline preview is the line through the measured anchor points (backend definition)",()=>{
  const signal=asc.map((x,i)=>0.1+i/1000);
  const anchors=selectWavenumberWindow(asc,"1580","1820",{minPoints:2});
  assert.deepEqual(baselinePreview(asc,signal,anchors),{x0:1580,y0:signal[40],x1:1820,y1:signal[160],rows:[40,160]});
  const band=selectWavenumberWindow(asc,"1600","1700",{minPoints:3});
  assert.equal(anchorsBracketBand(anchors,band),true);
  assert.equal(anchorsBracketBand(band,anchors),false);
});
test("shapes and roles stay aligned; the axis is not modified",()=>{
  const band=selectWavenumberWindow(desc,"1620","1680",{minPoints:3}),anchors=selectWavenumberWindow(desc,"1560","1760",{minPoints:2});
  const {shapes,roles}=selectionShapes("target",band,anchors,desc,desc.map(()=>50),true);
  assert.deepEqual(roles.map(r=>r.part),["band","anchor-low","anchor-high","baseline"]);
  assert.equal(shapes[0].x0,1620);assert.equal(shapes[0].x1,1680);assert.equal(shapes[1].x0,1560);assert.equal(shapes[2].x0,1760);
  assert.equal(selectionShapes("target",band,anchors,desc,desc,false).shapes.length,3);
  assert.equal(desc[0],1900);
});
test("relayout parsing reads only shape x positions",()=>{
  const e=shapeEdits({"shapes[1].x0":1581.2,"shapes[1].x1":1581.2,"shapes[1].y0":0.1,"xaxis.range[0]":1900,"shapes[0].x1":1700});
  assert.deepEqual([...e.entries()],[[1,{x0:1581.2,x1:1581.2}],[0,{x1:1700}]]);
});
