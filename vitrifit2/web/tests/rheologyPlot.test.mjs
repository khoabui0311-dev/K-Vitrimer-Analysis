import assert from "node:assert/strict";
import {test} from "node:test";
import {overlayUnits} from "../src/axisControls.ts";
import {defaults,rheologyTransfer,shown} from "../src/rheologyFigure.ts";
import {draggedRows,pickedRow} from "../src/rheologyPick.ts";

const run={
  id:"revision",dataset_id:"dataset",dataset_sha256:"ds",source_sha256:"raw",sample_id:"sample",
  sample_name:"Specimen A",title:"Sweep A",workbook_id:"sheet",digest:"saved",selection_sha256:"selected",engine:{tool_id:"RHEO-01"},
  config:{method:"frequency_sweep",conditions:{temperature_c:40},excluded_rows:[5]},
  results:{x_unit:"rad/s",x:[2*Math.PI,4*Math.PI,8*Math.PI],source_rows:[7,6,4],masked_brackets:[[6,4]],
    storage_modulus_pa:[1000,1500,2000],loss_modulus_pa:[1000,400,0],tan_delta:[1,4/15,0],
    complex_modulus_pa:[1414,1552,2000],complex_viscosity_pa_s:[225.079,123,80]}};

test("a point pick uses the displayed scales and the measured row, never a line segment",()=>{
  const datum={x:10,y:100,customdata:7,
    xaxis:{range:[0,2],type:"log",_offset:30,_length:300},
    yaxis:{range:[1,3],type:"log",_offset:10,_length:200}};
  assert.equal(pickedRow({x:180,y:110},[datum]),7);
  assert.equal(pickedRow({x:210,y:110},[datum]),null);
  for(const x of [0,null,Infinity,-1])assert.equal(pickedRow({x:180,y:110},[{...datum,x}]),null);
  assert.equal(pickedRow({x:180,y:110},[{...datum,customdata:0}]),null);
  assert.deepEqual(draggedRows([datum,datum,{customdata:4},{customdata:6}],[4,5,6,7]),[4,6,7]);
});

test("unit changes transform display arrays alone and preserve masked brackets in Figure Studio",()=>{
  const before=structuredClone(run);
  const d=defaults("Hz","kPa");
  const {plot:{axes,traces}}=rheologyTransfer([run],d);
  const [gp,gpp,tan]=traces;
  assert.deepEqual(gp.rows,[7,6,6,4]);
  assert.deepEqual(gp.x,[2*Math.PI,4*Math.PI,null,8*Math.PI]);
  assert.deepEqual(shown(gp.x,gp.xUnit,axes.x),[1,2,null,4]);
  assert.deepEqual(shown(gp.y,gp.yUnit,axes.y1),[1,1.5,null,2]);
  assert.deepEqual(shown(gpp.y,gpp.yUnit,axes.y1),[1,.4,null,null]);
  assert.equal(gpp.y.at(-1),0);
  assert.equal(tan.axis,"y2");
  assert.deepEqual(shown(tan.y,tan.yUnit,axes.y2),[1,4/15,null,0]);
  assert.deepEqual(gp.pin.config,run.config);
  assert.deepEqual(gp.pin.engine,run.engine);
  assert.equal(gp.pin.selection_sha256,run.selection_sha256);
  assert.equal(gp.pin.rheology_id,run.id);
  const viscosity=rheologyTransfer([run],{...d,mode:"viscosity",viscosityUnit:"mPa·s"}).plot;
  const eta=viscosity.traces[0];
  assert.deepEqual(shown(eta.y,eta.yUnit,viscosity.axes.y1),[225079,123000,null,80000]);
  assert.deepEqual(run,before);
});

test("overlay labels identify samples and temperatures and incompatible abscissae are rejected",()=>{
  const second=structuredClone(run);
  second.sample_name="Specimen B";
  second.config.conditions.temperature_c=180;
  const {traces}=rheologyTransfer([run,second],{...defaults("rad/s","Pa"),mode:"complex"}).plot;
  assert.equal(traces.length,2);
  assert.match(traces[0].label,/Specimen A.*40 °C/);
  assert.match(traces[1].label,/Specimen B.*180 °C/);
  assert.notEqual(traces[0].color,traces[1].color);
  const replicates=rheologyTransfer([run,run],{...defaults("Hz","kPa"),mode:"complex"}).plot;
  assert.notEqual(replicates.traces[0].label,replicates.traces[1].label);
  second.results.x_unit="%";
  assert.throws(()=>rheologyTransfer([run,second],defaults("Hz","Pa")),/same method/);
  assert.deepEqual(shown([.1,1,null],"%",{unit:"fraction",scale:"linear"}),[.001,.01,null]);
  assert.throws(()=>shown([1],"Hz",{unit:"Pa",scale:"linear"}),/Incompatible/);
});

test("a strain sweep can overlay a panel shown as fraction or %, other % data cannot",()=>{
  const strain=structuredClone(run);
  strain.config.method="amplitude_sweep";
  strain.results.x_unit="%";
  for(const unit of ["%","fraction"]) {
    const {axes,traces:[t]}=rheologyTransfer([strain],defaults(unit,"Pa")).plot;
    assert.equal(axes.x.unit,unit);
    assert.ok(overlayUnits(t.xUnit,t.role).includes(axes.x.unit));
  }
  assert.deepEqual(overlayUnits("%","raw"),["%"]);
  assert.deepEqual(overlayUnits("rad/s","rheology"),["Hz","rad/s"]);
  assert.ok(!overlayUnits("Pa","rheology").includes("%"));
});
