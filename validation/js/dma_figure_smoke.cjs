const assert=require("node:assert/strict");
const {modulusDisplay,DMA_UNITS}=require(process.argv[2]);
const raw=Object.freeze([2e9,1e6,0,25]);
for(const [unit,scale] of Object.entries(DMA_UNITS)){
  assert.deepEqual(modulusDisplay(raw,unit,"linear"),{y:raw.map(v=>v/scale),hidden:0});
  assert.deepEqual(modulusDisplay(raw,unit,"log"),{y:[2e9/scale,1e6/scale,null,25/scale],hidden:1});
}
assert.deepEqual(modulusDisplay([Number.MIN_VALUE,0],"GPa","linear"),{y:[null,0],hidden:1});
assert.deepEqual(raw,[2e9,1e6,0,25]);
console.log("PASS: DMA display-only SI conversions, log zero gap, underflow guard and immutable input");
