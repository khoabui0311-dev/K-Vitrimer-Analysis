import test from "node:test";
import assert from "node:assert/strict";
import {stabilityOrderEvidence as evidence} from "../src/stabilityOrderEvidence.ts";
const sha="a".repeat(64),other="b".repeat(64);
const range=(sheet,first_row=2,last_row=4)=>({sheet,first_row,last_row});
const entry=(position,ranges,order=[],hash=sha)=>({position,source:{sha256:hash},
 source_mapping:{sheet_ranges:order.map(sheet=>({sheet}))},raw_ranges:ranges});
const statuses=entries=>evidence(entries).map(x=>x.status);

test("same raw forward rows and shared cold boundary",()=>{
 assert.deepEqual(statuses([entry(1,[range(null,2,4)]),entry(2,[range(null,4,6)]),entry(3,[range(null,8,10)])]),["supported","supported"]);
});
test("reverse/overlap and single-point boundary are conflicts",()=>{
 assert.deepEqual(statuses([entry(1,[range("A",5,8)]),entry(2,[range("A",2,4)])]),["conflict"]);
 assert.deepEqual(statuses([entry(1,[range(null,2,4)]),entry(2,[range(null,3,6)])]),["conflict"]);
 assert.deepEqual(statuses([entry(1,[range(null,2,4)]),entry(2,[range(null,4,4)])]),["conflict"]);
});
test("independent files and unmapped sheets remain operator-confirmed",()=>{
 assert.deepEqual(statuses([entry(1,[range("z")],["z","a"]),entry(2,[range("a")],[],other)]),["operator"]);
 assert.deepEqual(statuses([entry(1,[range("z")]),entry(2,[range("a")])]),["operator"]);
});
test("same SHA across reports and transitive mapped sheet order",()=>{
 assert.deepEqual(statuses([entry(1,[range("z")],["z","a"]),entry(2,[range("p")],["a","p"])]),["supported"]);
 assert.deepEqual(statuses([entry(1,[range("p")],["a","p"]),entry(2,[range("z")],["z","a"])]),["conflict"]);
});
test("later mapping supplies earlier order evidence, including excluded entry",()=>{
 const a=entry(1,[range("z")]),b=entry(2,[range("a")]),c={...entry(3,[range("p")],["z","a","p"]),included:false};
 assert.deepEqual(statuses([a,b,c]),["supported","supported"]);
 assert.deepEqual(statuses([b,a,c]),["conflict","supported"]);
});
test("spanning sheet ranges require every pair to be forward",()=>{
 assert.deepEqual(statuses([entry(1,[range("z"),range("a",2,4)],["z","a","p"]),
 entry(2,[range("a",4,6),range("p")])]),["supported"]);
 assert.deepEqual(statuses([entry(1,[range("z"),range("p")],["z","a","p"]),entry(2,[range("a")])]),["conflict"]);
});
test("legacy/malformed evidence is never labelled supported",()=>{
 const a=entry(1,[range("A")]),b=entry(2,[range("A",5,7)]);
 assert.deepEqual(statuses([a,{...b,raw_ranges:undefined}]),["operator"]);
 assert.deepEqual(statuses([a,{...b,source:{}}]),["operator"]);
 assert.deepEqual(statuses([a,{...b,raw_ranges:[range("A",7,5)]}]),["operator"]);
});
test("zero or one entry gives no transition; contradictory mapping is conflict",()=>{
 assert.deepEqual(evidence([]),[]); assert.deepEqual(evidence([entry(1,[range("A")])]),[]);
 assert.deepEqual(statuses([entry(1,[range("A")],["A","B"]),entry(2,[range("B")],["B","A"])]),["conflict"]);
});
