import {readFileSync} from "node:fs";
import {test} from "node:test";
import assert from "node:assert/strict";
import {config,draft,modeOf,selection,trace} from "../src/rheologyWorkbook.ts";
import {contractDataset,datasetFromGrid,datasetFromSaved,insertColumn} from "../src/workbookModel.ts";

function sweep(axis="Strain",unit="%") {
  const d=datasetFromGrid([
    [axis,"G′","G″"], [unit,"kPa","kPa"],
    ["1","2","3"], ["2","2","3"], ["3","2","3"], ["4","2","3"], ["5","bad","3"], ["6","1","0"]
  ],{namesRow:0,unitsRow:1,dataRow:2,splitUnits:false},"A","Test grid");
  d.columns.forEach((c,i)=>c.quantity=[axis,"Storage modulus","Loss modulus"][i]);
  return d;
}
function mapped(d,mode,p=draft(d,mode)) {
  return trace(contractDataset(d,undefined,"workbook"),mode,p.x,p.storage,p.loss);
}

test("a saved selection preserves original source rows, explicit units and conditions",()=>{
  const d=sweep("Strain","1");
  const before=structuredClone(d);
  const p={...draft(d,"strain"), first:"2",last:"6",start:"2",end:"4",excluded:"5",cv:"0.02",departure:"0.08",
    trend:true,temperature:"0",frequency:"1.25",specimen:"S",geometry:"cone",state:"A",flags:["Drift"]};
  const v=mapped(d,"strain",p);
  assert.deepEqual(v.rows,[1,2,3,4,5,6]);
  assert.deepEqual(v.gp,[2,2,2,2,null,1]);
  assert.equal(v.gpp[5],0);
  const c=config(p,v);
  assert.equal(c.x_unit,"fraction");
  assert.deepEqual(c.excluded_rows,[5]);
  assert.equal(c.plateau_start_row,2);
  assert.equal(c.plateau_end_row,4);
  assert.equal(c.departure_fraction,.08);
  assert.equal(c.max_plateau_cv,.02);
  assert.equal(c.reference_trend,true);
  assert.deepEqual(c.conditions,{temperature_c:0,frequency_hz:1.25,strain_percent:null,
    specimen_id:"S",geometry_id:"cone",material_state_id:"A"});
  const reopened=datasetFromSaved({id:"dataset",sample_id:"sample",title:d.title,dataset:contractDataset(d,undefined,"workbook")});
  const restored=draft(reopened,modeOf(c),c);
  assert.deepEqual(config(restored,mapped(reopened,"strain",restored)),c);
  assert.deepEqual(d,before);
});

test("frequency and stress use different explicit axes and only relevant conditions",()=>{
  const d=sweep("Angular frequency","rad/s");
  const p={...draft(d,"frequency"),strain:"0.25",frequency:"1",excluded:"5"};
  const c=config(p,mapped(d,"frequency",p));
  assert.equal(c.x_unit,"rad/s");
  assert.equal(c.modulus_unit,"kPa");
  assert.equal(c.conditions.frequency_hz,null);
  assert.equal(c.conditions.temperature_c,null);
  assert.equal(c.conditions.strain_percent,.25);
  assert.equal(c.plateau_start_row,null);
  assert.equal(modeOf(c),"frequency");
  const stress=sweep("Stress","MPa");
  assert.equal(modeOf(config(draft(stress,"stress"),mapped(stress,"stress"))),"stress");
});

test("row masks, reference boundaries and nonfinite fields cannot be silently ignored",()=>{
  const d=sweep(),p=draft(d,"strain");
  for (const invalid of [{first:"0"},{first:"2",last:"1"},{last:"7"},{excluded:"2,2"},{excluded:"2.5"},
    {start:"2"},{start:"4",end:"3"},{first:"2",start:"1",end:"4"},{first:"2",excluded:"1"}]) {
    assert.throws(()=>selection({...p,...invalid},d.cells.length));
  }
  assert.throws(()=>config({...p,frequency:"1e400"},mapped(d,"strain")),/finite/);
});

test("missing units, conflicting headers and incompatible workbook roles are rejected",()=>{
  for(const [index,patch] of [[0,{unit:""}],[0,{name:"Tensile strain"}],[0,{name:"ε (%)"}],
    [1,{unit:"Pa"}],[1,{name:"E′"}],[1,{name:"G″"}],[1,{name:"G' (MPa)"}],[2,{name:"G′"}],
    [2,{quantity:"Storage modulus"}]]) {
    const d=sweep();
    Object.assign(d.columns[index],patch);
    assert.throws(()=>mapped(d,"strain"));
  }
  const d=sweep(),p=draft(d,"strain");
  assert.throws(()=>mapped(d,"strain",{...p,loss:p.storage}),/distinct/);
});

test("contradictory frequency declarations are refused",()=>{
  const attempt=(name,quantity,unit)=>{
    const d=sweep("Frequency",unit);
    Object.assign(d.columns[0],{name,quantity});
    return ()=>mapped(d,"frequency");
  };
  for(const [name,quantity,unit] of [["x","Angular frequency","Hz"],["omega (rad s-1)","Frequency","Hz"],
    ["ω [rad·s⁻¹]","Frequency","Hz"],["Angular frequency","Frequency","Hz"],["Frequency (mHz)","Frequency","Hz"],
    ["f_mHz","Frequency","Hz"],["Frequency (deg/s)","Frequency","rad/s"]]) assert.throws(attempt(name,quantity,unit),undefined,name);
  for(const [name,quantity,unit] of [["f","Frequency","Hz"],["Frequency (Hz)","Frequency","Hz"],["Frequency (1/s)","Frequency","Hz"],
    ["Frequency","Frequency","rad/s"],["omega (rad s-1)","Angular frequency","rad/s"],["omega_rad_s","Frequency","rad/s"]])
    assert.doesNotThrow(attempt(name,quantity,unit),undefined,name);
});

test("the web guard agrees with the server on every shared frequency header",()=>{
  const cases=JSON.parse(readFileSync(new URL("../../../tests/fixtures/rheology_frequency_headers.json",import.meta.url),"utf8"));
  const attempt=(name,unit)=>()=>{
    const d=sweep("Frequency",unit);
    d.columns[0].name=name;
    mapped(d,"frequency");
  };
  const both=names=>names.flatMap(h=>[[h,"Hz"],[h,"rad/s"]]), one=(names,unit)=>names.map(h=>[h,unit]);
  for(const [h,u] of [...both(cases.refused_for_both_units),...one(cases.refused_for_hz,"Hz"),...one(cases.refused_for_rad_s,"rad/s")])
    assert.throws(attempt(h,u),undefined,h+" as "+u);
  for(const [h,u] of [...both(cases.accepted_for_both_units),...one(cases.accepted_for_hz,"Hz"),...one(cases.accepted_for_rad_s,"rad/s")])
    assert.doesNotThrow(attempt(h,u),undefined,h+" as "+u);
});

test("the imported header stays with its column and refuses a renamed or reassigned unit",()=>{
  const rows=[["1","2","3"],["2","2","3"],["4","2","3"]];
  const load=(head,layout)=>{
    const d=datasetFromGrid([...head,...rows],{namesRow:0,unitsRow:null,dataRow:head.length,splitUnits:false,...layout},"A","Test grid");
    // What the researcher can edit: display names, quantities and units.
    d.columns.forEach((c,i)=>Object.assign(c,{name:["Frequency","G′","G″"][i],quantity:["Frequency","Storage modulus","Loss modulus"][i],unit:["Hz","kPa","kPa"][i]}));
    return d;
  };
  const names=["f (pHz)","G′","G″"];
  for(const d of [load([names]),load([names],{splitUnits:true}),load([names],{namesRow:null}),
    load([["f","G′","G″"],["pHz","kPa","kPa"]],{unitsRow:1}),load([["f","G′","G″"],["pHz","kPa","kPa"]]),
    load([["f","G′","G″"],["[pHz]","[kPa]","[kPa]"]],{namesRow:null}),
    // A units row with one filled cell, chosen as units or not, also below an empty line or beside dimensionless units.
    load([["f","G′","G″"],["pHz","",""]],{unitsRow:1}),load([["f","G′","G″"],["pHz","",""]]),load([["f","G′","G″"],["pHz","",""]],{namesRow:null}),
    load([["f","G′","G″"],["","",""],["pHz","",""]]),load([["f","G′","G″"],["pHz","1","1"]])]) {
    assert.throws(()=>mapped(d,"frequency"),/pHz/i);
    // Reopening a saved copy keeps the evidence too.
    const saved=datasetFromSaved({id:"d",sample_id:"s",title:"A",dataset:contractDataset(d,undefined,"workbook")});
    assert.deepEqual(saved.headers,d.headers);
    assert.throws(()=>mapped(saved,"frequency"),/pHz/i);
  }
  for(const d of [load([["f (Hz)","G′","G″"]]),load([["f","G′","G″"],["Hz","",""]]),load([["Frequency","G′","G″"],["[Hz]","[kPa]","[kPa]"]],{unitsRow:1}),
    load([["Frequency","G′","G″"]]),load([],{namesRow:null})]) assert.doesNotThrow(()=>mapped(d,"frequency"));
  // A converted copy belongs in a new column. It has no instrument header, and the original keeps its own.
  const d=insertColumn(load([names]),3), key=d.columns[3].key;
  Object.assign(d.columns[3],{name:"Frequency 2",quantity:"Frequency",unit:"Hz"});
  d.cells.forEach(r=>{r[3]=r[0]+"e-12";});
  const p={...draft(d,"frequency"),x:key};
  assert.doesNotThrow(()=>mapped(d,"frequency",p));
  assert.equal(contractDataset(d,undefined,"workbook").workbook.headers[key],undefined);
});
