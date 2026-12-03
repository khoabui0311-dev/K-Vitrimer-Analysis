// CL-43 smoke: the compiled ftirWavenumberSelection.js must reproduce every golden case
// in docs/v2/acceptance/fixtures/cl43 (hand-written + oracle-generated, see
// tests/test_cl43_ftir_wavenumber_selection.py), and must not modify its input axis.
// Usage: node ftir_wavenumber_selection_smoke.cjs <compiled ftirWavenumberSelection.js>
const assert=require("node:assert/strict");
const {readFileSync}=require("node:fs");
const {resolve}=require("node:path");
const {selectWavenumberWindow}=require(resolve(process.argv[2]));
const golden=JSON.parse(readFileSync(resolve(__dirname,"../../docs/v2/acceptance/fixtures/cl43/wavenumber_selection_cases.json"),"utf8"));
assert.equal(golden.schema,"vitrifit-cl43-wavenumber-selection-v1");

function comparable(r){
  if(!r.ok){const o={ok:false,code:r.code};if(r.bound)o.bound=r.bound;if(r.row!==undefined)o.row=r.row;return o;}
  const side=s=>({row:s.row,wavenumber:s.wavenumber,how:s.how});
  return {ok:true,rows:r.rows,points:r.points,orientation:r.orientation,low:side(r.low),high:side(r.high)};
}
let n=0;
for(const c of golden.cases){
  const axis=c.axis.slice();Object.freeze(axis);
  const r=selectWavenumberWindow(axis,c.a,c.b,{minPoints:c.minPoints});
  assert.deepEqual(comparable(r),c.expect,c.name);
  if(!r.ok) assert.ok(typeof r.message==="string"&&r.message.length>0,c.name+": refusal needs a message");
  else{
    assert.equal(r.points,r.rows[1]-r.rows[0]+1,c.name);
    assert.equal(r.wavenumber===undefined,true);
    assert.equal(axis[r.low.row],r.low.wavenumber);assert.equal(axis[r.high.row],r.high.wavenumber);
  }
  n++;
}
// JS-only inputs the JSON file cannot carry.
const ASC=[1690,1700.5,1710,1720,1730.25,1740,1750];
for(const [a,b,code] of [[NaN,1720,"input_not_a_number"],[Infinity,1720,"input_not_a_number"],[undefined,1720,"input_missing"],[null,1720,"input_missing"]])
  assert.equal(selectWavenumberWindow(ASC,a,b,{minPoints:2}).code,code);
assert.equal(selectWavenumberWindow([1700,NaN,1720],"1700","1720",{minPoints:2}).code,"axis_not_finite");
assert.equal(selectWavenumberWindow([1700,1710],"1700","1710",{}).code,"invalid_option");
assert.equal(selectWavenumberWindow([1700,1710],"1700","1710",{minPoints:2.5}).code,"invalid_option");
assert.equal(selectWavenumberWindow(ASC,"1"+"0".repeat(60),"1720",{minPoints:2}).code,"input_not_a_number");
// Large evenly spaced spectrum: binary search agrees with a linear scan at every exact point.
const big=Array.from({length:20000},(_,i)=>Number((4000-i*0.2).toFixed(1)));   // 4000 ... 0.2, descending
for(let i=0;i<big.length;i+=97){
  const other=big[i]>2000?"1000":"3000";
  const r=selectWavenumberWindow(big,String(big[i]),other,{minPoints:1});
  const side=big[i]>2000?r.high:r.low;
  assert.ok(r.ok&&side.row===i&&side.how==="exact"&&side.wavenumber===big[i],String(i));
  const mid=selectWavenumberWindow(big,(big[i]-0.1).toFixed(2),other,{minPoints:1});   // exact midpoint below big[i]
  if(i<big.length-1){const s=big[i]>2000?mid.high:mid.low;assert.ok(mid.ok&&s.how==="tie_inward",String(i));}
}
console.log(`PASS CL-43 FTIR wavenumber selection: ${n} golden cases + JS-only refusals + 20000-point scan`);
