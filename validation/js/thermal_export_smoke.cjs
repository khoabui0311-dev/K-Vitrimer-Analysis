const assert=require("node:assert/strict");
const {thermalSavedCsv}=require(process.argv[2]);
const id="a".repeat(32),sha="b".repeat(64);
const base={analysis_id:id,source_sha256:sha,results:{window:{direction:"cooling",n_points:3},row_index:[2,3,4],csv_line:[10,12,13],temperature_c:[100,90,80]}};
const r={...base,results:{...base.results,schema:"thermal-dma-window-1",storage_modulus_pa:[1e9,1e8,1e7],loss_modulus_pa:[1e6,-0,1.2345678901234567],tan_delta:[.001,-0,1.2345678901234567e-7]}};
const before=JSON.stringify(r),rows=thermalSavedCsv(r).trimEnd().split("\r\n");
assert.equal(rows.length,4);
assert.equal(rows[0],"analysis_id,source_sha256,window_direction,observation_index_0based,source_physical_row_1based,temperature_c,storage_modulus_pa,loss_modulus_pa,tan_delta");
assert.equal(rows[1],id+","+sha+",cooling,2,10,100,1000000000,1000000,0.001");
assert.equal(rows[2].split(",").at(-1),"-0");
assert.equal(rows[3].split(",").at(-2),"1.2345678901234567");
assert.equal(JSON.stringify(r),before);
for(const schema of ["thermal-dsc-window-1","thermal-dsc-window-2"]){
  const d={...base,results:{...base.results,schema,heat_flow:[-0,-1.23,1e-10],heat_flow_unit:"mW/mg"}};
  assert.equal(thermalSavedCsv(d).split("\r\n")[1],id+","+sha+",cooling,2,10,100,-0,mW/mg");
  assert.throws(()=>thermalSavedCsv({...d,results:{...d.results,heat_flow_unit:"=bad"}}),/unit/);
}
assert.throws(()=>thermalSavedCsv({...r,analysis_id:"=bad"}),/provenance/);
assert.throws(()=>thermalSavedCsv({...r,results:{...r.results,temperature_c:[1,2]}}),/inconsistent/);
assert.throws(()=>thermalSavedCsv({...r,results:{...r.results,temperature_c:[1,2,NaN]}}),/nonfinite/);
assert.throws(()=>thermalSavedCsv({...r,results:{...r.results,csv_line:[1,2,0]}}),/row provenance/);
assert.throws(()=>thermalSavedCsv({...r,results:{...r.results,schema:"unexpected"}}),/Unsupported/);
console.log("PASS saved thermal CSV order, SI/declared units, row+hash provenance, signed zero, finite guards");
