// CL-60: client-side formulation validation mirrors the CL-58 server rules; conversion never invents values.
const assert=require("node:assert/strict");
const f=require(process.argv[2]);
const row=(o)=>({name:"DGEBA",role:"monomer",amount:"10",unit:"g",basis:"",...o});
const has=(rows,text)=>assert.ok(f.validateRows(rows).some(p=>p.includes(text)),`${text} in ${JSON.stringify(f.validateRows(rows))}`);

assert.deepEqual(f.validateRows([row()]),[]);
assert.deepEqual(f.validateRows([row(),row({name:"Anhydride",role:"hardener",amount:"0.9",unit:"eq",basis:"relative to epoxide"})]),[]);
has([],"at least one component");
has([row({name:" "})],"enter the chemical name");
has([row(),row({name:"dgeba"})],"listed twice");
has([row({role:""})],"choose a role");
has([row({unit:""})],"choose a unit");
has([row({amount:""})],"enter the quantity");
has([row({amount:"1,5"})],"must be a number");
has([row({amount:"abc"})],"must be a number");
has([row({amount:"0"})],"must be positive");
has([row({amount:"-1"})],"must be positive");
has([row({unit:"eq"})],"needs a calculation basis");
has([row({unit:"phr",basis:"   "})],"needs a calculation basis");
has([row({unit:"wt%",amount:"101",basis:"of total"})],"cannot exceed 100");
has([row({unit:"wt%",amount:"70",basis:"of total"}),row({name:"B",unit:"wt%",amount:"40",basis:"of total"})],"above 100");
assert.deepEqual(f.validateRows([row({unit:"wt%",amount:"70",basis:"of total"}),row({name:"B",unit:"wt%",amount:"40",basis:"of resin"})]),[]);
assert.ok(f.validateRows([row({name:"",amount:"",unit:""})]).length>=3,"each missing field reported");

// Conversion: exact numbers, trimmed names, basis only for relative units, nothing added.
assert.deepEqual(f.toComponents([row({name:" DGEBA ",amount:" 10.030 "})]),[{name:"DGEBA",role:"monomer",amount:10.03,unit:"g"}]);
assert.deepEqual(f.toComponents([row({unit:"eq",basis:" relative to epoxide ",amount:"0.9"})]),
  [{name:"DGEBA",role:"monomer",amount:0.9,unit:"eq",basis:"relative to epoxide"}]);
assert.deepEqual(f.toRows([{name:"X",role:"catalyst",amount:5,unit:"mol%",basis:"of anhydride"}]),
  [{name:"X",role:"catalyst",amount:"5",unit:"mol%",basis:"of anhydride"}]);
assert.deepEqual(f.blankRow(),{name:"",role:"",amount:"",unit:"",basis:""});
assert.deepEqual([...f.ABSOLUTE,...f.RELATIVE],["g","mg","mol","mmol","eq","wt%","mol%","phr"]);
console.log("PASS CL-60 formulation rows: 19 validation cases, exact conversion, blank rows carry no values");
