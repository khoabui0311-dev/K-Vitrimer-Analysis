import test from "node:test";
import assert from "node:assert/strict";
import {isStale,configFromRecord,keepParent,saveBody,sourceKey,fileKey,isPendingSource,verdictFor} from "./thermalBinding.ts";

const dma={file_id:"f1",columns:{temperature_c:"T",storage_modulus:"Ep",loss_modulus:"Epp"},
  reversal_threshold_c:5,modulus_unit:"Pa",heat_flow_unit:"mW",scan_rate_c_min:null};

test("no plotted source means stale (nothing can be saved)",()=>assert.equal(isStale(null,dma),true));
test("identical form and bound source is not stale",()=>assert.equal(isStale(dma,{...dma,columns:{...dma.columns}}),false));
test("column order does not matter, values do",()=>{
  const reordered={...dma,columns:{loss_modulus:"Epp",storage_modulus:"Ep",temperature_c:"T"}};
  assert.equal(isStale(dma,reordered),false);
  assert.equal(isStale(dma,{...dma,columns:{...dma.columns,loss_modulus:"Ep"}}),true);
});
test("changing mapping, unit, threshold, scan rate or file marks the plot stale",()=>{
  for(const change of [{columns:{...dma.columns,storage_modulus:"Epp"}},{modulus_unit:"MPa"},{reversal_threshold_c:2},
      {scan_rate_c_min:10},{heat_flow_unit:"W"},{file_id:"f2"}])
    assert.equal(isStale(dma,{...dma,...change}),true,JSON.stringify(change));
});
test("save payload is built from the bound source, not from edited form values",()=>{
  const edited={...dma,columns:{...dma.columns,storage_modulus:"WRONG"},modulus_unit:"GPa"};
  const body=saveBody(dma,true,{row_start:0,row_end:9,direction:"heating"},null,null," run ");
  assert.equal(body.columns.storage_modulus,"Ep");assert.equal(body.modulus_unit,"Pa");
  assert.notEqual(sourceKey(edited),sourceKey(dma));
  assert.equal(body.label,"run");assert.equal(body.parent_id,null);assert.equal(body.onset_windows,null);
});
test("DMA never sends a scan rate and DSC never sends onset windows",()=>{
  const win={row_start:0,row_end:9,direction:"cooling"};
  const onset={glassy:{row_start:0,row_end:3},transition:{row_start:5,row_end:8}};
  const d=saveBody({...dma,scan_rate_c_min:10},true,win,onset,null,"");
  assert.equal(d.scan_rate_c_min,null);assert.deepEqual(d.onset_windows,onset);
  const s=saveBody({...dma,scan_rate_c_min:10},false,win,onset,null,"");
  assert.equal(s.scan_rate_c_min,10);assert.equal(s.onset_windows,null);
});
test("a stored record restores file, mapping, units, rate and threshold exactly",()=>{
  const dsc=configFromRecord({file_id:"f9",config:{columns:{temperature_c:"T",heat_flow:"q"},reversal_threshold_c:2,
    heat_flow_unit:"W/g",scan_rate_c_min:10,window:{row_start:0,row_end:5,direction:"heating"}}});
  assert.deepEqual(dsc,{file_id:"f9",columns:{temperature_c:"T",heat_flow:"q"},reversal_threshold_c:2,
    modulus_unit:"Pa",heat_flow_unit:"W/g",scan_rate_c_min:10});
  const d=configFromRecord({file_id:"f1",config:{columns:dma.columns,reversal_threshold_c:5,modulus_unit:"MPa"}});
  assert.equal(d.modulus_unit,"MPa");assert.equal(d.scan_rate_c_min,null);
});
test("parent revision is dropped when a different file is loaded",()=>{
  const parent={id:"a1",file_id:"f1"};
  assert.deepEqual(keepParent(parent,dma),parent);
  assert.equal(keepParent(parent,{...dma,file_id:"f2"}),null);
  assert.equal(keepParent(null,dma),null);
});

const A={name:"a.csv",size:10,lastModified:1},B={name:"b.csv",size:10,lastModified:1};
test("a freshly picked file is pending until it has been plotted",()=>{
  assert.equal(isPendingSource(null,null),false);
  assert.equal(isPendingSource(null,A),true);                      // first selection, nothing loaded
  assert.equal(isPendingSource(fileKey(A),A),false);               // the plotted file
  assert.equal(isPendingSource(fileKey(A),B),true);                // different file picked after plotting A
  assert.equal(isPendingSource(fileKey(A),{...A,lastModified:2}),true);   // same name, modified file
  assert.equal(isPendingSource(null,null),false);                  // restored revision: no local file, not pending
});
test("a verification answer is shown only for the record it was requested for",()=>{
  const v={analysis_id:"A",text:"identical"};
  assert.equal(verdictFor(v,"A"),"identical");
  assert.equal(verdictFor(v,"B"),"");                              // response for A must not label B
  assert.equal(verdictFor(v,null),"");
  assert.equal(verdictFor(null,"A"),"");
});
