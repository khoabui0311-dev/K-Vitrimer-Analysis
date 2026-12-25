import { SpecimenRelaxation } from "./SpecimenRelaxation";
import { ProvenanceNotice, type Provenance } from "./ProvenanceNotice";
import { useEffect, useRef, useState } from "react";
import Plot from "react-plotly.js";
import { api, errorMessage } from "./api";
import ThermalWorkspace from "./ThermalWorkspace";
import DmaConditions from "./DmaConditions";
import type {WorkbookTechnique as Technique} from "./ThermalPlot";

type Measurement = {measurement_id:string;specimen_id:string;technique:string;method:string;
  conditions:Record<string,unknown>;files:{file_id:string;filename:string;sha256:string}[]};
type Specimen = {specimen_id:string;label:string;metadata:Record<string,unknown>;measurements:Measurement[]};
type Profile = {sample_id:string;name:string;specimens:Specimen[];
  techniques:Record<string,Measurement[]>};
type Analysis = {provenance?:Provenance;analysis_id:string;measurement_id:string;file_id:string;method:string;
  source_sha256:string;algorithm_version:string;config:Record<string,any>;
  results:Record<string,any>};

const request = <T,>(url: string, method = "GET", body?: unknown) =>
  api<T>("/v2"+url,method,body);

const columnFields: Record<string, {key:string; label:string; example:string}[]> = {
  temperature_ramp: [
    {key:"temperature_c",label:"Temperature (°C)",example:"T"},
    {key:"storage_modulus",label:"Storage modulus E′",example:"Ep"},
    {key:"loss_modulus",label:"Loss modulus E″",example:"Epp"},
  ],
  calorimetry: [
    {key:"temperature_c",label:"Temperature (°C)",example:"T"},
    {key:"heat_flow",label:"Heat flow",example:"heat"},
  ],
  tensile_test: [
    {key:"displacement_mm",label:"Displacement",example:"extension"},
    {key:"force_n",label:"Force",example:"load"},
  ],
  amplitude_sweep: [
    {key:"strain_percent",label:"Strain amplitude",example:"strain"},
    {key:"storage_modulus",label:"Storage modulus G′",example:"Gp"},
    {key:"loss_modulus",label:"Loss modulus G″ (optional)",example:""},
  ],
  frequency_sweep: [
    {key:"frequency",label:"Frequency",example:"freq"},
    {key:"storage_modulus",label:"Storage modulus G′",example:"Gp"},
    {key:"loss_modulus",label:"Loss modulus G″",example:"Gpp"},
  ],
};

const workbookRecord=(m:Measurement)=>!!m.conditions.workbook_dataset||m.technique==="TGA";
export default function SampleProfile({sampleId,open,openRevision}:{sampleId:string;open?:{specimenId:string;measurementId:string;nonce:number}|null;
  openRevision:(id:string,technique:Technique)=>void}){
  const [results,setResults]=useState<{id:string;label:string;technique:Technique;measurement_id:string}[]>([]);
  const [profile,setProfile]=useState<Profile|null>(null);
  const [specimenId,setSpecimenId]=useState("");
  const [measurementId,setMeasurementId]=useState("");
  const [technique,setTechnique]=useState("Rheology");
  const [method,setMethod]=useState("amplitude_sweep");
  const [conditions,setConditions]=useState("{}");
  const [file,setFile]=useState<File|null>(null);
  const [columns,setColumns]=useState<Record<string,string>>({});
  const [frequencyUnit,setFrequencyUnit]=useState("");
  const [strainUnit,setStrainUnit]=useState("");
  const [forceUnit,setForceUnit]=useState("");
  const [displacementUnit,setDisplacementUnit]=useState("");
  const [modulusUnit,setModulusUnit]=useState("");
  const [heatFlowUnit,setHeatFlowUnit]=useState("");
  const [thermalConfirmed,setThermalConfirmed]=useState("");
  const [heatingRate,setHeatingRate]=useState("");
  // Specimen geometry is measured, never pre-filled (CL-50 P1-4).
  const [gaugeLength,setGaugeLength]=useState("");
  const [width,setWidth]=useState("");
  const [thickness,setThickness]=useState("");
  const [analyses,setAnalyses]=useState<Analysis[]>([]);
  const [active,setActive]=useState<Analysis|null>(null);
  const [departure,setDeparture]=useState(.05);
  const [comparisonIds,setComparisonIds]=useState<string[]>([]);
  const [comparisonKeys,setComparisonKeys]=useState("temperature_c,geometry_id,material_state_id");
  const [comparison,setComparison]=useState<Record<string,any>|null>(null);
  const [busy,setBusy]=useState(false);
  const [backupFile,setBackupFile]=useState<File|null>(null);
  const [backupReport,setBackupReport]=useState<Record<string,unknown>|null>(null);
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");

  async function refresh(){
    const p=await request<Profile>("/samples/"+sampleId+"/profile");
    setProfile(p);
    return p;
  }
  useEffect(()=>{
    setProfile(null);setSpecimenId("");setMeasurementId("");setAnalyses([]);setActive(null);setConditions("{}");
    if(sampleId) refresh().catch(e=>setError(errorMessage(e)));
  },[sampleId]);
  useEffect(()=>{
    setAnalyses([]);setActive(null);setComparisonIds([]);setComparison(null);setFile(null);setColumns({});setModulusUnit("");setHeatFlowUnit("");setHeatingRate("");
    setFrequencyUnit("");setStrainUnit("");setForceUnit("");setDisplacementUnit("");
    let current = true;
    setResults([]);
    const currentMeasurement=profile?.specimens.flatMap(s=>s.measurements).find(m=>m.measurement_id===measurementId);
    if(currentMeasurement&&workbookRecord(currentMeasurement)){
      request<typeof results>("/numeric/samples/"+sampleId+"/thermal")
        .then(items=>{if(current)setResults(items.filter(r=>r.measurement_id===measurementId));})
        .catch(e=>{if(current)setError(errorMessage(e));});
    }else if(currentMeasurement){
      const technique=currentMeasurement.technique;
      const adapter=technique==="Tensile"?"tensile":technique==="DMA"||technique==="DSC"?"thermal":"rheology";
      request<Analysis[]>("/measurements/"+measurementId+"/"+adapter+"/analyses")
        .then(items=>{ if (current) setAnalyses(items); })
        .catch(e=>{ if (current) setError(errorMessage(e)); });
    }
    return ()=>{ current = false; };
  },[measurementId]);
  // CL-67: open the measurement chosen in Overview or created by New measurement.
  useEffect(()=>{
    if(!open||!profile)return;
    const spec=profile.specimens.find(s=>s.specimen_id===open.specimenId);
    if(spec&&spec.measurements.some(m=>m.measurement_id===open.measurementId)){setSpecimenId(open.specimenId);setMeasurementId(open.measurementId);}
  },[open?.nonce,profile?.sample_id]);
  async function execute(task:()=>Promise<void>){
    setBusy(true);setError("");setNotice("");
    try{await task();}catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  async function verifyBackup(){
    if(!backupFile)return;
    await execute(async()=>{
      const body=new FormData();
      body.append("file",backupFile);
      setBackupReport(await request<Record<string,unknown>>("/backup/verify","POST",body));
      setNotice("Archive integrity verified. No data were restored or modified.");
    });
  }
  async function addSpecimen(){
    const label=window.prompt("Specimen label (unique physical piece)","specimen-1");
    if(!label?.trim())return;
    await execute(async()=>{
      const created=await request<{id:string}>("/samples/"+sampleId+"/specimens","POST",{label});
      await refresh();setSpecimenId(created.id);setMeasurementId("");setConditions("{}");setNotice("Specimen created.");
    });
  }
  async function addMeasurement(){
    if(!specimenId)return;
    await execute(async()=>{
      const parsed=JSON.parse(conditions.trim()||"{}");
      if(!parsed||typeof parsed!=="object"||Array.isArray(parsed))throw Error("Conditions must be an object");
      if(technique==="DMA")for(const key of ["frequency_hz","strain_amplitude_percent","heating_rate_c_min"]){
        if(key in parsed&&(typeof parsed[key]!=="number"||!Number.isFinite(parsed[key])||parsed[key]<=0))throw Error(key+" must be a positive number or omitted.");
      }
      const created=await request<{id:string}>("/specimens/"+specimenId+"/measurements","POST",
        {technique,method,conditions:parsed});
      await refresh();setConditions("{}");setMeasurementId(created.id);setNotice("Measurement created.");
    });
  }
  /** One-click DMA/DSC entry: same endpoint, fixed technique/method, NO assumed conditions. */
  async function quickMeasurement(t:"DMA"|"DSC"){
    if(!specimenId)return;
    await execute(async()=>{
      const created=await request<{id:string}>("/specimens/"+specimenId+"/measurements","POST",
        {technique:t,method:t==="DMA"?"temperature_ramp":"calorimetry",conditions:{}});
      await refresh();setMeasurementId(created.id);setNotice(t+" measurement created. Import its file in the workspace below.");
    });
  }
  const workspaceRef=useRef<HTMLDivElement>(null);
  useEffect(()=>{
    if(!measurementId)return;
    const timer=window.setTimeout(()=>workspaceRef.current?.scrollIntoView({block:"start",behavior:"smooth"}),0);
    return ()=>window.clearTimeout(timer);
  },[measurementId]);
  async function importCsv(){
    if(!measurementId||!file)return;
    await execute(async()=>{
      const mapping = Object.fromEntries(fields.map(field=>[
        field.key,(columns[field.key]??field.example).trim(),
      ]));
      if (selected?.method==="amplitude_sweep" && !mapping.loss_modulus) delete mapping.loss_modulus;
      const headers = Object.values(mapping);
      if (headers.some(header=>!header) || new Set(headers).size!==headers.length) {
        throw new Error("Enter a different CSV column header for each measurement quantity.");
      }
      const form=new FormData();
      form.append("file",file);form.append("method",selected?.method||method);
      form.append("columns_json",JSON.stringify(mapping));
      if(selected?.method==="frequency_sweep")form.append("frequency_unit",frequencyUnit);
      if(selected?.technique==="Rheology"||selected?.technique==="DMA")form.append("modulus_unit",modulusUnit);
      if(selected?.method==="amplitude_sweep")form.append("strain_unit",strainUnit);
      form.append("departure_fraction",String(departure));
      if(selected?.method==="calorimetry"){
        form.append("heat_flow_unit",heatFlowUnit);
        if(heatingRate!=="")form.append("heating_rate_c_min",heatingRate);
      }
      if(selected?.method==="tensile_test"){
        form.append("gauge_length_mm",gaugeLength.trim());
        form.append("width_mm",width.trim());
        form.append("thickness_mm",thickness.trim());
        form.append("force_unit",forceUnit);form.append("displacement_unit",displacementUnit);
      }
      const adapter=selected?.technique==="Tensile"?"tensile":
        selected?.technique==="DMA"||selected?.technique==="DSC"?"thermal":"rheology";
      const result=await request<Analysis>("/measurements/"+measurementId+"/"+adapter+"/import","POST",form);
      setAnalyses(await request<Analysis[]>("/measurements/"+measurementId+"/"+adapter+"/analyses"));
      setActive(result);await refresh();setNotice("Raw CSV and analysis saved with provenance.");
    });
  }
  const positive=(v:string)=>v.trim()!==""&&Number.isFinite(Number(v))&&Number(v)>0;
  /** Every unit and the measured geometry must be chosen before import; nothing is assumed. */
  function unitsChosen(m:string){
    if(m==="frequency_sweep")return !!modulusUnit&&!!frequencyUnit;
    if(m==="amplitude_sweep")return !!modulusUnit&&!!strainUnit;
    if(m==="tensile_test")return !!forceUnit&&!!displacementUnit&&positive(gaugeLength)&&positive(width)&&positive(thickness);
    return true;
  }
  async function reanalyze(){
    if(!active)return;
    await execute(async()=>{
      const result=await request<Analysis>("/rheology/analyses/"+active.analysis_id+"/reanalyze",
        "POST",{departure_fraction:departure});
      setAnalyses(await request<Analysis[]>("/measurements/"+measurementId+"/rheology/analyses"));
      setActive(result);setNotice("New immutable analysis revision created.");
    });
  }
  async function manifest(){
    if(!active)return;
    await execute(async()=>{
      const response=await fetch("/api/v2/analyses/manifest",{
        method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({analysis_ids:[active.analysis_id]})});
      if(!response.ok)throw Error("Manifest export failed");
      const url=URL.createObjectURL(await response.blob());
      const link=document.createElement("a");link.href=url;link.download="vitrifit-sample-analysis-manifest.json";
      link.click();URL.revokeObjectURL(url);
    });
  }
  async function compareSelected(){
    if(comparisonIds.length<2)return;
    await execute(async()=>{
      const result=await request<Record<string,any>>("/rheology/compare","POST",{
        analysis_ids:comparisonIds,
        required_condition_keys:comparisonKeys.split(",").map(s=>s.trim()).filter(Boolean)
      });
      setComparison(result);
    });
  }
  const selected=profile?.specimens.flatMap(s=>s.measurements).find(m=>m.measurement_id===measurementId);
  const thermalKey=JSON.stringify([measurementId,file?.name,columns,modulusUnit,heatFlowUnit,heatingRate]);
  useEffect(()=>setThermalConfirmed(""),[thermalKey]);
  const fields = columnFields[selected?.method??""]??[];
  const traces=active?.method==="frequency_sweep" ? [
    {x:active.results.angular_frequency_rad_s,y:active.results.storage_modulus_pa,
      name:"G′",type:"scatter" as const,mode:"lines+markers" as const},
    {x:active.results.angular_frequency_rad_s,y:active.results.loss_modulus_pa,
      name:"G″",type:"scatter" as const,mode:"lines+markers" as const},
  ]:[];

  if(!sampleId)return <section className="card"><p className="muted">Show Data Explorer and choose a project and sample to open its measurements.</p></section>;
  return <div className={"profile-stack "+(selected?.technique==="DMA"||selected?.technique==="DSC"?"thermal-profile":"")}>
    {error&&<div className="error">{error}</div>}
    {notice&&<p className="ok-text" role="status">{notice}</p>}
    <details className="measurement-picker" open={!selected}><summary>Measurements and specimen · {profile?.name} · {selected?.technique??"Choose measurement"}</summary>
    <section className="card">
      <div className="card-head"><h2>{profile?.name||"Loading sample..."}</h2>
        <button className="subtle" disabled={busy} onClick={addSpecimen}>+ New specimen</button></div>
      <p className="muted">Sample → physical specimen → measurement → immutable raw file → analysis.</p>
      <div className="profile-techniques">{["DMA","DSC","Rheology","Tensile","TGA","FTIR"].map(t=>
        <div key={t}><strong>{t}</strong><small>{profile?.techniques[t]?.length||0} measurements</small></div>)}</div>
      <label className="field">Specimen<select aria-label="Specimen" value={specimenId} disabled={busy} onChange={e=>{setSpecimenId(e.target.value);setMeasurementId("");setConditions("{}");}}>
        <option value="">Choose specimen</option>{profile?.specimens.map(s=>
          <option key={s.specimen_id} value={s.specimen_id}>{s.label}</option>)}</select></label>
      {specimenId?<div className="controls">
        <button className="primary" disabled={busy} onClick={()=>quickMeasurement("DMA")}>New DMA measurement (temperature ramp)</button>
        <button className="primary" disabled={busy} onClick={()=>quickMeasurement("DSC")}>New DSC measurement (calorimetry)</button>
      <p className="hint">Quick entry starts with no assumed measurement conditions. To record conditions, use the generic form below.</p></div>:<p className="hint">Choose a specimen (or create one with “+ New specimen”) to add DMA, DSC, rheology or tensile measurements.</p>}
      {specimenId&&<SpecimenRelaxation specimenId={specimenId}/>}
    </section>
    {specimenId&&<section className="card">
      <h2>Create measurement with optional conditions</h2><div className="controls">
        <label className="field">Technique<select aria-label="Technique" value={technique} disabled={busy} onChange={e=>{setTechnique(e.target.value);setConditions("{}");
          setMethod(e.target.value==="Rheology"?"amplitude_sweep":e.target.value==="DMA"?"temperature_ramp":e.target.value==="DSC"?"calorimetry":"tensile_test");}}>
          {["Rheology","DMA","DSC","Tensile"].map(t=><option key={t}>{t}</option>)}</select></label>
        <label className="field">Method<select value={method} disabled={busy} onChange={e=>{setMethod(e.target.value);setConditions("{}");}}>
          {(technique==="Rheology"?["amplitude_sweep","frequency_sweep","stress_relaxation"]:
            technique==="DMA"?["temperature_ramp"]:
            technique==="DSC"?["calorimetry"]:["tensile_test"]).map(m=><option key={m}>{m}</option>)}</select></label>
      </div>
      {technique==="DMA"&&<DmaConditions value={conditions} onChange={setConditions} disabled={busy}/>}
      <details><summary>Measurement conditions (advanced){conditions.trim()&&conditions.trim()!=="{}"?" · draft entered":""}</summary>
        <p className="hint">Optional. Enter only known experimental conditions as a JSON object; an empty object means not recorded. Draft conditions reset after generic creation or changing specimen, technique or method.</p>
        <label className="field">Conditions JSON<textarea rows={3} value={conditions} disabled={busy} onChange={e=>setConditions(e.target.value)}/></label></details>
      <button className="primary" disabled={busy} onClick={addMeasurement}>Create measurement</button>
      <h2 style={{marginTop:20}}>Saved measurements</h2>
      <div className="run-list">{profile?.specimens.find(s=>s.specimen_id===specimenId)?.measurements.map(m=>
        <button className={"profile-measurement "+(measurementId===m.measurement_id?"selected":"")}
          key={m.measurement_id} disabled={busy} onClick={()=>setMeasurementId(m.measurement_id)}>
          <strong>{m.technique} · {m.method}</strong>
          {workbookRecord(m)?<small>Workbook · {m.files[0]?.filename}</small>:
            <small>{m.conditions.temperature_c==null?"Temperature not supplied":String(m.conditions.temperature_c)+" °C"} · {m.files.length} legacy-import file{m.files.length===1?"":"s"}</small>}
        </button>)}</div>
    </section>}
    </details>
    <div ref={workspaceRef}>{selected&&<p className="hint" aria-label="Location">{profile?.name} › {profile?.specimens.find(s=>s.specimen_id===specimenId)?.label} › {selected.technique} · {selected.method}</p>}
    {selected&&workbookRecord(selected)&&<section className="card">
      <h2>Saved workbook results</h2>
      <div className="run-list">{results.map(r=><button className="subtle" key={r.id} onClick={()=>openRevision(r.id,r.technique)}>
        {r.label} · {r.id.slice(0,8)} · Open in workbook</button>)}</div>
    </section>}
    {selected&&!workbookRecord(selected)&&((selected.technique==="DMA"&&selected.method==="temperature_ramp")||(selected.technique==="DSC"&&selected.method==="calorimetry"))&&
      <ThermalWorkspace key={measurementId} measurementId={measurementId} technique={selected.technique as "DMA"|"DSC"}/>}</div>
    {selected?.technique==="Tensile"&&<section className="card"><h3>DMA &amp; Tensile Studio</h3><p className="muted">Use the dedicated studio for manually selected modulus and break points, multiple specimens and publication figures. Save the project to the library or as .vdma. The existing project-linked CSV records below retain their original format.</p><a href="/api/mechanical-studio/" target="_blank" rel="noopener noreferrer">Open dedicated studio</a></section>}
    {selected&&!workbookRecord(selected)&&<details className="card legacy-records" open={selected.technique!=="DMA"&&selected.technique!=="DSC"}><summary>Original files and legacy analyses</summary><section>
      <h2>{selected.method} · Original files and legacy analyses</h2>
      {!((selected.technique==="Rheology"&&["amplitude_sweep","frequency_sweep"].includes(selected.method))||
         (selected.technique==="Tensile"&&selected.method==="tensile_test")||
         (selected.technique==="DMA"&&selected.method==="temperature_ramp")||
         (selected.technique==="DSC"&&selected.method==="calorimetry"))
        ?<p className="warning">Metadata only. This method has no CSV analysis adapter yet.</p>
        :<>
        <details open={selected.technique!=="DMA"&&selected.technique!=="DSC"}><summary>{selected.technique==="DMA"||selected.technique==="DSC"?"Legacy CSV import (optional; use workspace above for Excel)":"Import CSV"}</summary><p className="muted">CSV with header row, numeric values and explicit mapping. No automatic instrument parsing or hidden unit assumptions.</p>
        {selected.method==="calorimetry"&&<div className="controls">
          <label className="field">Heat-flow unit<select value={heatFlowUnit} onChange={e=>setHeatFlowUnit(e.target.value)}>
            <option value="">Choose unit</option>{["mW","W","W/g","mW/mg"].map(u=><option key={u}>{u}</option>)}</select></label>
          <label className="field">Heating rate (°C/min)<input type="number" min=".001" step=".5"
            value={heatingRate} onChange={e=>setHeatingRate(e.target.value)}/></label>
        </div>}
        {selected.method==="tensile_test"&&<div className="controls">
          <label className="field">Gauge length (mm)<input type="number" min=".001" step="any" placeholder="Measured value" value={gaugeLength} onChange={e=>setGaugeLength(e.target.value)}/></label>
          <label className="field">Width (mm)<input type="number" min=".001" step="any" placeholder="Measured value" value={width} onChange={e=>setWidth(e.target.value)}/></label>
          <label className="field">Thickness (mm)<input type="number" min=".001" step="any" placeholder="Measured value" value={thickness} onChange={e=>setThickness(e.target.value)}/></label>
          <label className="field">Force unit<select aria-label="Force unit" value={forceUnit} onChange={e=>setForceUnit(e.target.value)}>
            <option value="">Choose unit</option>{["N","kN"].map(u=><option key={u}>{u}</option>)}</select></label>
          <label className="field">Displacement unit<select aria-label="Displacement unit" value={displacementUnit} onChange={e=>setDisplacementUnit(e.target.value)}>
            <option value="">Choose unit</option>{["mm","m"].map(u=><option key={u}>{u}</option>)}</select></label>
        </div>}
        <div className="controls">
          <label className="field">CSV file<input key={measurementId} type="file" accept=".csv,text/csv"
            onChange={e=>{setThermalConfirmed("");setFile(e.target.files?.[0]||null);setModulusUnit("");setHeatFlowUnit("");setHeatingRate("");}}/></label>
          {selected.method!=="tensile_test"&&selected.method!=="calorimetry"&&<label className="field">Modulus unit<select aria-label="Modulus unit" value={modulusUnit} onChange={e=>setModulusUnit(e.target.value)}>
            <option value="">Choose unit</option>{(selected.method==="temperature_ramp"?["Pa","kPa","MPa","GPa"]:["Pa","kPa","MPa"]).map(u=><option key={u}>{u}</option>)}</select></label>}
          {selected.method==="frequency_sweep"&&<label className="field">Frequency unit
            <select aria-label="Frequency unit" value={frequencyUnit} onChange={e=>setFrequencyUnit(e.target.value)}>
              <option value="">Choose unit</option>{["Hz","rad/s"].map(u=><option key={u}>{u}</option>)}</select></label>}
          {selected.method==="amplitude_sweep"&&<label className="field">Strain unit
            <select aria-label="Strain unit" value={strainUnit} onChange={e=>setStrainUnit(e.target.value)}>
              <option value="">Choose unit</option><option value="%">% (percent)</option><option value="fraction">fraction (mm/mm)</option></select></label>}
        </div>
        <fieldset className="profile-columns" key={measurementId}>
          <legend>CSV column headers</legend>
          <div className="controls">{fields.map(field=><label className="field" key={field.key}>{field.label}
            <input type="text" value={columns[field.key]??field.example}
              onChange={event=>setColumns(previous=>({...previous,[field.key]:event.target.value}))}/>
          </label>)}</div>
        </fieldset>
        {(selected.technique==="DMA"||selected.technique==="DSC")&&<label className="unit-confirmation"><input type="checkbox" checked={thermalConfirmed===thermalKey} onChange={e=>setThermalConfirmed(e.target.checked?thermalKey:"")}/>I confirm temperature is °C and the selected signal unit is correct. No conversion from K or °F.</label>}
        <button className="primary" disabled={!file||busy||((selected.technique==="DMA"||selected.technique==="DSC")&&thermalConfirmed!==thermalKey)||(selected.technique==="DMA"&&!modulusUnit)||(selected.technique==="DSC"&&!heatFlowUnit)||!unitsChosen(selected.method)} onClick={importCsv}>Import, analyze and save</button>
        </details></>}
      <h2 style={{marginTop:22}}>Legacy CSV import files ({selected.files.length})</h2>
      {selected.files.length===0&&<p className="muted">No files from the legacy CSV import.{(selected.technique==="DMA"||selected.technique==="DSC")?" Files used in the workspace above are kept with its saved records (see “saved workspace records”).":""}</p>}
      {selected.files.map(original=><div className="profile-raw-file" key={original.file_id}>
        <span><strong>{original.filename}</strong><small>SHA-256: {original.sha256}</small></span>
        <a href={"/api/v2/files/"+encodeURIComponent(original.file_id)+"/raw"}
          download="vitrifit-original.bin">Download original bytes</a>
      </div>)}
      <h2 style={{marginTop:22}}>Analysis history ({analyses.length})</h2>
      {analyses.length===0&&<p className="muted">No saved analyses for this measurement.</p>}
      <div className="run-list">{analyses.map(a=><div key={a.analysis_id} className="profile-analysis-row">
        {selected.technique==="Rheology"&&<input type="checkbox" aria-label={"Select analysis "+a.analysis_id+" for comparison"}
          checked={comparisonIds.includes(a.analysis_id)}
          onChange={e=>setComparisonIds(ids=>e.target.checked?[...ids,a.analysis_id]:ids.filter(id=>id!==a.analysis_id))}/>}
        <button
        className={"profile-measurement "+(active?.analysis_id===a.analysis_id?"selected":"")}
        onClick={()=>{setActive(a);setDeparture(Number(a.config.departure_fraction??.05));}}>
        <strong>{a.method} · {a.analysis_id.slice(0,8)}</strong>
        <small>Source SHA256 {a.source_sha256.slice(0,16)}… · {a.algorithm_version}</small>
      </button></div>)}</div>
      {selected.technique==="Rheology"&&<div className="controls">
        <label className="field">Required matching conditions (comma-separated)
          <input value={comparisonKeys} onChange={e=>setComparisonKeys(e.target.value)}/></label>
        <button className="subtle" disabled={busy||comparisonIds.length<2} onClick={compareSelected}>
          Compare selected analyses</button>
      </div>}
      {comparison&&<div className={comparison.status==="conditions_matched"?"muted":"warning"}>
        <strong>{comparison.status}</strong> · mismatched or missing keys:{" "}
        {(comparison.mismatched_or_missing_keys||[]).join(", ")||"none"}.
        {(comparison.unit_problems||[]).map((p:{analysis_id:string;reason:string})=><p key={p.analysis_id}>{p.analysis_id.slice(0,8)} · {p.reason}</p>)}
        <details><summary>Comparison provenance</summary><pre className="profile-json">{JSON.stringify(comparison,null,2)}</pre></details>
      </div>}
      {active&&<div className="profile-analysis">
        <ProvenanceNotice provenance={active.provenance}/>
        <div className="controls"><button className="subtle" disabled={busy} onClick={manifest}>
          Export provenance JSON</button>
          {active.method==="amplitude_sweep"&&<>
            <label className="field">LVR departure fraction<input type="number" min=".001" max=".99"
              step=".01" value={departure} onChange={e=>setDeparture(Number(e.target.value))}/></label>
            <button className="primary" disabled={busy} onClick={reanalyze}>Reanalyze (new revision)</button>
          </>}</div>
        {active.method==="temperature_ramp"&&<>
          <p className="muted">Observed tan δ peak: {active.results.tan_delta_peak_temperature_c??"not captured"} °C (not DSC Tg onset).</p>
          <Plot data={[{x:active.results.temperature_c,y:active.results.storage_modulus_pa,name:"E′",type:"scatter",mode:"lines"},
            {x:active.results.temperature_c,y:active.results.loss_modulus_pa,name:"E″",type:"scatter",mode:"lines"}] as any}
            layout={{autosize:true,margin:{l:75,r:20,t:20,b:65},
              xaxis:{title:{text:"Temperature (°C)"}},yaxis:{title:{text:"Modulus (Pa)"},type:"log"}}}
            useResizeHandler style={{width:"100%",height:360}} config={{responsive:true,displaylogo:false}}/>
          <p className="warning">{String(active.results.warning)}</p>
        </>}
        {active.method==="calorimetry"&&<>
          <Plot data={[{x:active.results.temperature_c,y:active.results.heat_flow,
            name:"Heat flow",type:"scatter",mode:"lines"}] as any}
            layout={{autosize:true,margin:{l:75,r:20,t:20,b:65},
              xaxis:{title:{text:"Temperature (°C)"}},
              yaxis:{title:{text:"Heat flow ("+active.results.heat_flow_unit+")"}}}}
            useResizeHandler style={{width:"100%",height:360}} config={{responsive:true,displaylogo:false}}/>
          <p className="warning">{String(active.results.warning)}</p>
        </>}
        {active.method==="tensile_test"&&<>
          <p className="muted">Young’s modulus: {active.results.youngs_modulus_mpa===null?"not determined":
            Number(active.results.youngs_modulus_mpa).toFixed(2)+" MPa"} · Max engineering stress:{" "}
            {Number(active.results.max_engineering_stress_mpa).toFixed(2)} MPa</p>
          <Plot data={[{x:active.results.engineering_strain,y:active.results.engineering_stress_mpa,
            name:"Engineering",type:"scatter",mode:"lines"},
            ...(active.results.true_strain_estimate?[{x:active.results.true_strain_estimate,
              y:active.results.true_stress_mpa_estimate,name:"True (estimated)",type:"scatter",mode:"lines"}]:[])] as any}
            layout={{autosize:true,margin:{l:75,r:20,t:20,b:65},
              xaxis:{title:{text:"Strain (dimensionless)"}},
              yaxis:{title:{text:"Stress (MPa)"}}}}
            useResizeHandler style={{width:"100%",height:380}}
            config={{responsive:true,displaylogo:false}}/>
          <p className="warning">{String(active.results.warning)}</p>
        </>}
        {active.method==="frequency_sweep"&&<Plot data={traces as any}
          layout={{autosize:true,margin:{l:75,r:20,t:20,b:65},
            xaxis:{title:{text:"Angular frequency (rad/s)"},type:"log"},
            yaxis:{title:{text:"Modulus (Pa)"},type:"log"},showlegend:true}}
          useResizeHandler style={{width:"100%",height:380}}
          config={{responsive:true,displaylogo:false}}/>}
        {active.method==="amplitude_sweep"&&active.results.observations&&<Plot
          data={[{x:active.results.observations.strain_percent,
            y:active.results.observations.storage_modulus_pa,
            type:"scatter",mode:"lines+markers",name:"Measured G′"}] as any}
          layout={{autosize:true,margin:{l:75,r:20,t:20,b:65},
            xaxis:{title:{text:"Oscillatory strain amplitude (%)"},type:"log"},
            yaxis:{title:{text:"Storage modulus G′ (Pa)"},type:"log"}}}
          useResizeHandler style={{width:"100%",height:360}}
          config={{responsive:true,displaylogo:false}}/>}
        {active.method==="amplitude_sweep"&&<p className="warning">
          LVR: {String(active.results.status)} · last measured in-range amplitude:
          {" "}{String(active.results.highest_measured_in_range_strain_percent??"not established")}%.
          This does not verify step-strain relaxation.</p>}
        <details><summary>Full analysis and provenance</summary>
          <pre className="profile-json">{JSON.stringify(active,null,2)}</pre></details>
      </div>}
    </section></details>}
    <details className="card"><summary>Verify backup integrity (optional)</summary>
      <p className="muted">Checks a VitriFit ZIP without restoring files or changing the current workspace.</p>
      <div className="controls">
        <label className="field">Backup ZIP<input type="file" accept=".zip,application/zip"
          onChange={e=>{setBackupFile(e.target.files?.[0]||null);setBackupReport(null);}}/></label>
        <button className="subtle" disabled={!backupFile||busy} onClick={verifyBackup}>Verify ZIP</button>
      </div>
      {backupReport&&<p className="ok-text" role="status">Verified: {String(backupReport.raw_blob_count)} raw blobs,
        {" "}{String(backupReport.database_integrity)} SQLite integrity.
        No restore performed.</p>}
    </details>
  </div>;
}

