import test from "node:test";
import assert from "node:assert/strict";
import {curveDisplayData,curveDisplayFromSettings} from "./comparisonCurveDisplay.ts";

const sample={
  normalized_modulus:[1,.5],modulus_mpa:[100,50],
  excluded_normalized_modulus:[.7],excluded_modulus_mpa:[70],
  fit_normalized_prediction:[.98,.51],fit_absolute_prediction_mpa:[98,51],
  fit_absolute_status:"available"
};

test("normalized display preserves previous arrays",()=>{
  const d=curveDisplayData(sample,"normalized");
  assert.deepEqual(d.retained,[1,.5]);assert.deepEqual(d.excluded,[.7]);
  assert.deepEqual(d.fit,[.98,.51]);assert.equal(d.yLabel,"G/G(ref)");
  assert.equal(d.absoluteFitUnavailable,false);
});
test("absolute selects original dimensional points rather than inferred scaling",()=>{
  const d=curveDisplayData(sample,"absolute_mpa");
  assert.deepEqual(d.retained,[100,50]);assert.deepEqual(d.excluded,[70]);
  assert.deepEqual(d.fit,[98,51]);assert.equal(d.yLabel,"Modulus (MPa)");
  assert.equal(d.absoluteFitUnavailable,false);
});
test("unverified legacy fit must not be drawn as MPa",()=>{
  for (const status of [undefined,"missing_reference_pin","reference_mismatch","invalid_fit_points"]) {
    const d=curveDisplayData({...sample,fit_absolute_status:status},"absolute_mpa");
    assert.deepEqual(d.fit,[]);assert.equal(d.absoluteFitUnavailable,true);
    assert.deepEqual(d.retained,[100,50]);
  }
});
test("no absolute arrays never silently fall back to normalized",()=>{
  const d=curveDisplayData({...sample,excluded_modulus_mpa:undefined,fit_absolute_prediction_mpa:undefined},"absolute_mpa");
  assert.deepEqual(d.excluded,[]);assert.deepEqual(d.fit,[]);assert.equal(d.absoluteFitUnavailable,true);
});
test("display-only setting restores new value and defaults for old or invalid sessions",()=>{
  assert.equal(curveDisplayFromSettings("absolute_mpa"),"absolute_mpa");
  for(const value of [undefined,null,"normalized","MPa",42,{},true])
    assert.equal(curveDisplayFromSettings(value),"normalized");
});
test("switching back to normalized never mutates input or its saved fit",()=>{
  const before=JSON.stringify(sample);
  curveDisplayData(sample,"absolute_mpa");
  assert.deepEqual(curveDisplayData(sample,"normalized").fit,[.98,.51]);
  assert.equal(JSON.stringify(sample),before);
});
