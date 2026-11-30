// Run after compiling vitrifit2/web/src/ftirComparison.ts to CommonJS in a temp dir.
const assert=require("node:assert/strict");
const {pinSpectrum,overlayCsv,safePlotLabel}=require(process.argv[2]);
const make=(id,axis="cm-1",signal="absorbance",count=3)=>({id:"trace_"+id,label:"=unsafe <tag>",
    settings:{axis_unit:axis,signal_type:signal},preview:{source_token:String(id).padStart(64,"0"),raw_sha256:"a".repeat(64),
        point_count:count,axis:[104,102,100],signal:[0.1,0.2,0.3],physical_lines:[2,3,4]}});
const a=make(1), b=make(2), pins=pinSpectrum([],a), pair=pinSpectrum(pins,b);
assert.equal(pins.length,1);assert.equal(pair.length,2);assert.equal(pair[0],a);
assert.throws(()=>pinSpectrum(pair,a),/already pinned/);
assert.throws(()=>pinSpectrum(pair,make(3,"um")),/identical/);
assert.throws(()=>pinSpectrum(pair,make(3,"cm-1","transmittance_percent")),/identical/);
assert.throws(()=>pinSpectrum(pair,make(3,"cm-1","absorbance",80000)),/80,000/);
assert.throws(()=>pinSpectrum(Array.from({length:8},(_,i)=>make(i+1)),make(9)),/eight/);
const csv=overlayCsv(pair),lines=csv.trim().split("\r\n");
assert.equal(lines.length,7);assert.equal(lines[1].split(",").at(-1),"0.1");assert.equal(lines[3].split(",").at(-3),"4");
assert.equal(lines[4].split(",")[0],"trace_2");assert(!csv.includes("unsafe"));
assert.equal(safePlotLabel("<script>&\u0000"),"_script___");
console.log("PASS: FTIR overlay guards, original point order, per-source CSV provenance and safe plot labels");
