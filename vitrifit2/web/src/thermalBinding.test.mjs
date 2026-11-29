import test from "node:test";
import assert from "node:assert/strict";
import {isStale,configFromRecord,keepParent,saveBody,sourceKey,isPendingSource,reusableUpload,verdictFor,traceBody,traceSettingsMatch} from "./thermalBinding.ts";

const dma={file_id:"f1",columns:{temperature_c:"T",storage_modulus:"Ep",loss_modulus:"Epp"},
  reversal_threshold_c:5,modulus_unit:"Pa",heat_flow_unit:"mW",scan_rate_c_min:null,temperature_unit:"C",trailing_empty:"refuse"};

test("no plotted source means stale (nothing can be saved)",()=>assert.equal(isStale(null,dma),true));
test("identical form and bound source is not stale",()=>assert.equal(isStale(dma,{...dma,columns:{...dma.columns}}),false));
test("column order does not matter, values do",()=>{
  const reordered={...dma,columns:{loss_modulus:"Epp",storage_modulus:"Ep",temperature_c:"T"}};
  assert.equal(isStale(dma,reordered),false);
  assert.equal(isStale(dma,{...dma,columns:{...dma.columns,loss_modulus:"Ep"}}),true);
});
test("changing mapping, unit, threshold, scan rate or file marks the plot stale",()=>{
  for(const change of [{columns:{...dma.columns,storage_modulus:"Epp"}},{modulus_unit:"MPa"},{reversal_threshold_c:2},
      {scan_rate_c_min:10},{heat_flow_unit:"W"},{file_id:"f2"},{temperature_unit:"K"},
      {temperature_unit:null},{trailing_empty:"exclude"}])
    assert.equal(isStale(dma,{...dma,...change}),true,JSON.stringify(change));
});
test("save payload is built from the bound source, not from edited form values",()=>{
  const edited={...dma,columns:{...dma.columns,storage_modulus:"WRONG"},modulus_unit:"GPa"};
  const body=saveBody(dma,true,{row_start:0,row_end:9,direction:"heating"},null,null," run ");
  assert.equal(body.columns.storage_modulus,"Ep");assert.equal(body.modulus_unit,"Pa");
  assert.notEqual(sourceKey(edited),sourceKey(dma));
  assert.equal(body.label,"run");assert.equal(body.parent_id,null);assert.equal(body.onset_windows,null);
  assert.equal(body.temperature_unit,"C");assert.equal(body.trailing_empty,"refuse");
});
test("DMA never sends a scan rate and DSC never sends onset windows",()=>{
  const win={row_start:0,row_end:9,direction:"cooling"};
  const onset={glassy:{row_start:0,row_end:3},transition:{row_start:5,row_end:8}};
  const d=saveBody({...dma,scan_rate_c_min:10},true,win,onset,null,"");
  assert.equal(d.scan_rate_c_min,null);assert.deepEqual(d.onset_windows,onset);
  const s=saveBody({...dma,scan_rate_c_min:10},false,win,onset,null,"");
  assert.equal(s.scan_rate_c_min,10);assert.equal(s.onset_windows,null);
  assert.deepEqual(s.midpoint_windows,{pre:onset.glassy,post:onset.transition});   // DSC: same two picks = pre/post baselines
  assert.equal(d.midpoint_windows,null);
  assert.equal(saveBody({...dma,scan_rate_c_min:10},false,win,null,null,"").midpoint_windows,null);
});
test("a stored record restores file, mapping, units, rate and threshold exactly",()=>{
  const dsc=configFromRecord({file_id:"f9",config:{columns:{temperature_c:"T",heat_flow:"q"},reversal_threshold_c:2,
    heat_flow_unit:"W/g",scan_rate_c_min:10,window:{row_start:0,row_end:5,direction:"heating"}}});
  assert.deepEqual(dsc,{file_id:"f9",columns:{temperature_c:"T",heat_flow:"q"},reversal_threshold_c:2,
    modulus_unit:"Pa",heat_flow_unit:"W/g",scan_rate_c_min:10,temperature_unit:null,trailing_empty:"refuse"});
  const d=configFromRecord({file_id:"f1",config:{columns:dma.columns,reversal_threshold_c:5,modulus_unit:"MPa"}});
  assert.equal(d.modulus_unit,"MPa");assert.equal(d.scan_rate_c_min,null);
});
test("saved Kelvin and explicit trailing exclusion restore exact trace and child payload",()=>{
  const cfg=configFromRecord({file_id:"f1",config:{columns:dma.columns,reversal_threshold_c:5,
    temperature_unit:"K",temperature_conversion:"K_to_C_subtract_273.15",trailing_empty:"exclude"}});
  const trace=traceBody(cfg);
  assert.equal(trace.temperature_unit,"K");assert.equal(trace.trailing_empty,"exclude");
  const body=saveBody(cfg,true,{row_start:0,row_end:9,direction:"heating"},null,{id:"k-parent",file_id:"f1"},"rev");
  assert.equal(body.temperature_unit,"K");assert.equal(body.trailing_empty,"exclude");assert.equal(body.parent_id,"k-parent");
  assert.equal(isStale(cfg,{...cfg,temperature_unit:"C"}),true);
  assert.equal(isStale(cfg,{...cfg,trailing_empty:"refuse"}),true);
  const echo={input_temperature_unit:"K",temperature_conversion:"K_to_C_subtract_273.15",trailing_empty:"exclude"};
  assert.equal(traceSettingsMatch(cfg,echo),true);
  assert.equal(traceSettingsMatch(cfg,{...echo,input_temperature_unit:null}),false);
  assert.equal(traceSettingsMatch(cfg,{...echo,temperature_conversion:"identity_C"}),false);
  assert.equal(traceSettingsMatch(cfg,{...echo,trailing_empty:"refuse"}),false);
});
test("legacy unknown is never transformed to explicit C by client source reconstruction",()=>{
  const cfg=configFromRecord({file_id:"f1",config:{columns:dma.columns,reversal_threshold_c:5}});
  assert.equal(cfg.temperature_unit,null);assert.equal("temperature_unit" in traceBody(cfg),false);
  assert.equal(traceSettingsMatch(cfg,{input_temperature_unit:null,temperature_conversion:null,trailing_empty:"refuse"}),true);
  assert.equal(traceSettingsMatch(cfg,{input_temperature_unit:"C",temperature_conversion:"identity_C",trailing_empty:"refuse"}),false);
  assert.equal(isStale(cfg,{...cfg,temperature_unit:"C"}),true);
});
test("invalid saved source settings refuse rather than default to Celsius",()=>{
  assert.throws(()=>configFromRecord({file_id:"x",config:{temperature_unit:"F"}}),/temperature unit/);
  assert.throws(()=>configFromRecord({file_id:"x",config:{trailing_empty:"drop"}}),/trailing-row policy/);
});
test("parent revision is dropped when a different file is loaded",()=>{
  const parent={id:"a1",file_id:"f1"};
  assert.deepEqual(keepParent(parent,dma),parent);
  assert.equal(keepParent(parent,{...dma,file_id:"f2"}),null);
  assert.equal(keepParent(null,dma),null);
});

test("a freshly picked file is pending until it has been plotted",()=>{
  assert.equal(isPendingSource(null,null),false);                  // nothing picked (e.g. restored revision)
  assert.equal(isPendingSource(null,1),true);                      // first selection, nothing loaded
  assert.equal(isPendingSource(1,1),false);                        // the plotted selection
  assert.equal(isPendingSource(1,2),true);                         // another pick after plotting
});
test("two different files with identical name/size/mtime are distinct selections (Codex regression)",()=>{
  const a=new File(["T,E\n1,2"],"a.csv",{lastModified:1}),b=new File(["T,E\n1,3"],"a.csv",{lastModified:1});
  assert.deepEqual([a.name,a.size,a.lastModified],[b.name,b.size,b.lastModified]);   // the old metadata key collided
  let counter=0;const pick=()=>++counter;
  const tokenA=pick(),tokenB=pick();                               // each picker change gets its own token
  const uploadedA={token:tokenA,file_id:"file-of-A"};
  assert.equal(isPendingSource(tokenA,tokenB),true);               // B is not the plotted source
  assert.equal(reusableUpload(uploadedA,tokenB),"");               // and must not reuse A's stored upload
  assert.equal(reusableUpload(uploadedA,tokenA),"file-of-A");      // retry of the same selection may reuse it
  assert.equal(reusableUpload(null,tokenA),"");assert.equal(reusableUpload(uploadedA,null),"");
});
test("a verification answer is shown only for the record it was requested for",()=>{
  const v={analysis_id:"A",text:"identical"};
  assert.equal(verdictFor(v,"A"),"identical");
  assert.equal(verdictFor(v,"B"),"");                              // response for A must not label B
  assert.equal(verdictFor(v,null),"");
  assert.equal(verdictFor(null,"A"),"");
});
