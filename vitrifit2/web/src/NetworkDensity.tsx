import {useEffect,useState} from "react";
import Plot from "react-plotly.js";
import type {Data,PlotSelectionEvent} from "plotly.js";
import {api,apiBlob,errorMessage} from "./api";
import {unitProblem,type UnitEvidence} from "./rheologyTypes";

type Catalog={analysis_id:string;sample_name:string;project_name:string;specimen_label:string;
  technique:"DMA"|"Rheology";source_filename:string;created_at:string;measurement_conditions:Record<string,unknown>};
type Provenance=Catalog&{unit_evidence?:UnitEvidence;source_sha256:string;source_digest:string;config:Record<string,unknown>;algorithm_version:string};
type Trace={source:Provenance;unit_evidence:UnitEvidence|null;modulus_kind:"E"|"G";axis:"temperature_c"|"frequency_hz";
  x:number[];storage_modulus_pa:number[];loss_modulus_pa:number[];observed_tan_delta_peak_temperature_c:number|null;minimum_points:number};
type Draft={analysis_id:string;lower:number;upper:number;isothermal_temperature_c:number|null;density_g_cm3:number|null};
type Screen={status:"candidate"|"review_required";blockers:string[];warnings:string[];
  relative_nu_span:number;maximum_tan_delta:number;maximum_relative_nu_span:number;minimum_points:number};
type Estimate={source:Provenance;modulus_kind:"E"|"G";axis:"temperature_c"|"frequency_hz";preview_digest:string;
  settings:{lower:number;upper:number;temperature_origin:string;density_g_cm3:number|null;factor:number;R_j_mol_k:number};
  screen:Screen;summary:{n_points:number;observed_axis_range:number[];temperature_range_c:number[];
    median_storage_modulus_pa:number;median_nu_mol_m3:number;nu_range_mol_m3:number[];
    median_mc_g_mol:number|null;mc_range_g_mol:number[]|null};
  points:{analysis_observation_index:number;axis_value:number;temperature_c:number;storage_modulus_pa:number;
    loss_modulus_pa:number;tan_delta:number;apparent_nu_mol_m3:number;apparent_mc_g_mol:number|null}[];
  limitations:string[]};
type Saved=Estimate&{unit_notice?:string;id:string;name:string;created_at:string};
type Summary={id:string;name:string;created_at:string;analysis_id:string};
const base="/network-estimates";
const fmt=(v:number|null|undefined)=>typeof v==="number"&&Number.isFinite(v)?Number(v.toPrecision(7)).toString():"—";
const range=(r:number[]|null|undefined)=>r?.map(fmt).join(" – ")??"—";
const axisLabel=(axis:Trace["axis"])=>axis==="temperature_c"?"Temperature (°C)":"Frequency (Hz)";
const positive=(s:string)=>s.trim()!==""&&Number.isFinite(Number(s));

function Result({report}:{report:Estimate}){
  const candidate=report.screen.status==="candidate";
  return <div className="matrix-result">
    <h3>{candidate?"Conditional estimate":"Provisional diagnostics — window rejected"}</h3>
    <p className={candidate?"muted":"warning"}>{candidate?"Numerical screen passed; physical validation remains the operator's responsibility.":"Do not use these diagnostic values as a reportable network-density result."}</p>
    <div className="stats">
      <div><strong>{fmt(report.summary.median_nu_mol_m3)} mol/m³</strong><small>Median apparent effective strand concentration</small></div>
      <div><strong>{fmt(report.summary.median_storage_modulus_pa/1e6)} MPa</strong><small>Median measured {report.modulus_kind}′</small></div>
      <div><strong>{fmt(report.summary.median_mc_g_mol)}{report.summary.median_mc_g_mol!==null?" g/mol":""}</strong><small>Apparent mass per effective strand</small></div>
      <div><strong>{fmt(100*report.screen.relative_nu_span)}%</strong><small>Pointwise ν span / median · limit {100*report.screen.maximum_relative_nu_span}%</small></div>
    </div>
    <p className="muted">Measured window: {range(report.summary.observed_axis_range)} {report.axis==="temperature_c"?"°C":"Hz"} ·
       {report.summary.n_points} measured observations · temperature {range(report.summary.temperature_range_c)} °C · max tan δ {fmt(report.screen.maximum_tan_delta)}.</p>
    <p className="hint">Pointwise range: {range(report.summary.nu_range_mol_m3)} mol/m³.
      {report.summary.mc_range_g_mol && " M₍c₎ range "+range(report.summary.mc_range_g_mol)+" g/mol."}
      Range describes window sensitivity, not statistical confidence.</p>
    {report.source.unit_evidence&&<p className="hint">{report.source.unit_evidence.message}</p>}
    {report.screen.blockers.map(w=><p className="warning" key={w}>{w}</p>)}
    {report.screen.warnings.map(w=><p className="warning" key={w}>{w}</p>)}
    <details><summary>Selected observations ({report.points.length})</summary>
      <div className="matrix-scroll" style={{maxHeight:320}}><table className="results"><thead><tr>
        <th>Analysis index</th><th>{axisLabel(report.axis)}</th><th>T (°C)</th><th>{report.modulus_kind}′ (MPa)</th><th>tan δ</th><th>ν apparent (mol/m³)</th><th>M₍c₎ apparent (g/mol)</th>
      </tr></thead><tbody>{report.points.map(p=><tr key={p.analysis_observation_index}>
        <td>{p.analysis_observation_index}</td><td>{fmt(p.axis_value)}</td><td>{fmt(p.temperature_c)}</td>
        <td>{fmt(p.storage_modulus_pa/1e6)}</td><td>{fmt(p.tan_delta)}</td><td>{fmt(p.apparent_nu_mol_m3)}</td><td>{fmt(p.apparent_mc_g_mol)}</td>
      </tr>)}</tbody></table></div>
    </details>
    <details className="matrix-provenance"><summary>Source, equation and limitations</summary>
      <p className="hint">Raw SHA-256: {report.source.source_sha256} · source digest: {report.source.source_digest}</p>
      <p>ν = {report.modulus_kind}′ / ({report.settings.factor} × R × T); storage modulus in Pa and T in K. R = {report.settings.R_j_mol_k} J/(mol K). Temperature basis: {report.settings.temperature_origin}.</p>
      <pre>{JSON.stringify({conditions:report.source.measurement_conditions,config:report.source.config,settings:report.settings},null,2)}</pre>
      <ul className="muted">{report.limitations.map(l=><li key={l}>{l}</li>)}</ul>
    </details>
  </div>;
}

export default function NetworkDensity(){
  const [catalog,setCatalog]=useState<Catalog[]>([]);
  const [saved,setSaved]=useState<Summary[]>([]);
  const [sourceId,setSourceId]=useState("");
  const [trace,setTrace]=useState<Trace|null>(null);
  const [low,setLow]=useState("");const [high,setHigh]=useState("");
  const [temp,setTemp]=useState("");const [density,setDensity]=useState("");
  const [name,setName]=useState("Rubbery network estimate");
  const [preview,setPreview]=useState<Estimate|null>(null);
  const [bound,setBound]=useState<Draft|null>(null);
  const [confirmed,setConfirmed]=useState(false);
  const [ack,setAck]=useState(false);
  const [comparison,setComparison]=useState<Saved[]>([]);
  const [selected,setSelected]=useState<string[]>([]);
  const [busy,setBusy]=useState(true);const [error,setError]=useState("");

  useEffect(()=>{
    let live=true;
    Promise.all([api<Catalog[]>(base+"/sources"),api<Summary[]>(base)])
      .then(([sources,estimates])=>{if(live){setCatalog(sources);setSaved(estimates);}})
      .catch(e=>{if(live)setError(errorMessage(e));})
      .finally(()=>{if(live)setBusy(false);});
    return()=>{live=false;};
  },[]);
  function invalidate(){setPreview(null);setBound(null);setConfirmed(false);setAck(false);}
  async function run(action:()=>Promise<void>){
    setBusy(true);setError("");
    try{await action();}catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  function choose(id:string){
    setSourceId(id);setTrace(null);setLow("");setHigh("");setTemp("");invalidate();
    if(!id)return;
    void run(async()=>{
      const r=await api<Trace>(base+"/sources/"+encodeURIComponent(id));setTrace(r);
      if(r.source.measurement_conditions.temperature_c!==undefined&&r.source.measurement_conditions.temperature_c!==null)
        setTemp(String(r.source.measurement_conditions.temperature_c));
    });
  }
  function change(setter:(s:string)=>void,v:string){setter(v);invalidate();}
  function onSelection(e:PlotSelectionEvent){
    if(busy||!e?.points?.length)return;
    const coords=e.points.map(p=>Number(p.x)).filter(Number.isFinite);
    if(coords.length<2)return;
    const a=coords.reduce((m,x)=>Math.min(m,x),Infinity),b=coords.reduce((m,x)=>Math.max(m,x),-Infinity);
    if(a<b){setLow(String(a));setHigh(String(b));invalidate();}
  }
  function build(){
    invalidate();
    void run(async()=>{
      if(!trace||!positive(low)||!positive(high)||Number(low)>=Number(high))
        throw new Error("Select an increasing measured window.");
      if(density.trim()&&(!positive(density)||Number(density)<=0))
        throw new Error("Bulk density must be positive.");
      const isothermal=trace.modulus_kind==="G";
      if(isothermal&&!positive(temp))throw new Error("Enter the actual isothermal measurement temperature.");
      const body:Draft={analysis_id:trace.source.analysis_id,lower:Number(low),upper:Number(high),
        isothermal_temperature_c:isothermal?Number(temp):null,density_g_cm3:density.trim()?Number(density):null};
      const result=await api<Estimate>(base+"/preview","POST",body);
      setPreview(result);setBound(body);
    });
  }
  function save(){
    if(!bound||!preview||!confirmed||preview.screen.status!=="candidate"||(preview.screen.warnings.length&&!ack))return;
    const request={...bound,name:name.trim(),physically_confirmed:confirmed,warnings_acknowledged:ack,
      expected_preview_digest:preview.preview_digest};
    void run(async()=>{
      const report=await api<Saved>(base,"POST",request);
      setSaved(old=>[{id:report.id,name:report.name,created_at:report.created_at,analysis_id:report.source.analysis_id},...old]);
      setSelected([report.id]);setComparison([report]);invalidate();
    });
  }
  function openSelection(){
    setComparison([]);
    void run(async()=>{
      const reports=await Promise.all(selected.map(id=>api<Saved>(base+"/"+encodeURIComponent(id))));
      setComparison(reports);
    });
  }
  function download(id:string,format:"csv"|"json"){
    void run(async()=>{
      const b=await apiBlob(base+"/"+encodeURIComponent(id)+"/export."+format);
      const url=URL.createObjectURL(b);const a=document.createElement("a");
      a.href=url;a.download="VitriFit_Network_"+id.slice(0,8)+"."+format;a.click();
      setTimeout(()=>URL.revokeObjectURL(url),1000);
    });
  }
  const selectedIndices=trace&&positive(low)&&positive(high)?
    trace.x.map((x,i)=>x>=Number(low)&&x<=Number(high)?i:-1).filter(i=>i>=0):[];
  const measuredTemp=trace?.source.measurement_conditions.temperature_c;
  return <section className="card">
    <h2>Rubbery network density</h2>
    <p className="muted">Conditional affine-rubber-elasticity estimate from a manually selected measured storage-modulus window.
      No automatic Tg, gel point, network chemistry or equilibrium assignment.</p>
    {error&&<p role="alert" className="warning">{error}</p>}
    <fieldset className="matrix-fieldset" disabled={busy}>
      <legend>1 · Select saved experiment and measured window</legend>
      <label className="field">Source analysis<select value={sourceId} onChange={e=>choose(e.target.value)}>
        <option value="">Choose DMA temperature ramp or rheology frequency sweep</option>
        {catalog.map(s=><option key={s.analysis_id} value={s.analysis_id}>{s.project_name} · {s.sample_name} · {s.specimen_label} · {s.technique} · {s.source_filename} · {s.analysis_id.slice(0,8)}</option>)}
      </select></label>
      {trace&&<>
        <p className="hint">{trace.modulus_kind==="E"?"Assumes the reported DMA storage modulus is an extensional E′; G′ ≈ E′/3 under incompressible isotropic elasticity.":"Rheology shear G′; uses the actual isothermal test temperature."}
          {" "}The frequency-sweep index is the saved ordered-frequency analysis index, not the original CSV line.</p>
        {trace.unit_evidence&&<p className={unitProblem(trace.unit_evidence)?"warning":"hint"}>{trace.unit_evidence.message}
          {unitProblem(trace.unit_evidence)&&" The saved curve is shown, but it cannot support a new estimate."}</p>}
        <p className="hint">Recorded conditions: {Object.keys(trace.source.measurement_conditions).length?JSON.stringify(trace.source.measurement_conditions):"Not recorded"}</p>
        <Plot data={[
          {x:trace.x,y:trace.storage_modulus_pa.map(v=>v/1e6),type:"scattergl",mode:"lines+markers",name:trace.modulus_kind+"′"} as Data,
          {x:trace.x,y:trace.loss_modulus_pa.map(v=>v>0?v/1e6:null),type:"scattergl",mode:"lines+markers",name:trace.modulus_kind+"″ (zero values hidden on log scale)"} as Data,
          {x:selectedIndices.map(i=>trace.x[i]),y:selectedIndices.map(i=>trace.storage_modulus_pa[i]/1e6),
            type:"scattergl",mode:"markers",name:"Selected measured points",marker:{color:"#258365",size:7}} as Data
        ]} layout={{autosize:true,height:350,margin:{l:68,r:20,t:24,b:60},dragmode:"select",
          xaxis:{type:trace.axis==="frequency_hz"?"log":"linear",title:{text:axisLabel(trace.axis)}},
          yaxis:{type:"log",title:{text:"Storage / loss modulus (MPa)"}},legend:{orientation:"h",y:1.14}}}
          config={{displaylogo:false,responsive:true}} style={{width:"100%"}} useResizeHandler onSelected={onSelection}/>
        <p className="hint">Box-select observations or enter exact bounds. All measured points between the selected bounds are used. Measured domain: {String(trace.x[0])} – {String(trace.x[trace.x.length-1])} {trace.axis==="temperature_c"?"°C":"Hz"}. At least {trace.minimum_points} measured points required.</p>
        <div className="controls">
          <label className="field">Lower {axisLabel(trace.axis)}<input type="number" step="any" value={low} onChange={e=>change(setLow,e.target.value)}/></label>
          <label className="field">Upper {axisLabel(trace.axis)}<input type="number" step="any" value={high} onChange={e=>change(setHigh,e.target.value)}/></label>
          {trace.modulus_kind==="G"&&<label className="field">Isothermal temperature (°C)<input type="number" step="any"
            readOnly={measuredTemp!==undefined&&measuredTemp!==null} value={temp} onChange={e=>change(setTemp,e.target.value)}/></label>}
          <label className="field">Bulk density (g/cm³, optional)<input type="number" step="any" min="0" max="30" placeholder="Not assumed" value={density} onChange={e=>change(setDensity,e.target.value)}/></label>
          <button className="subtle" disabled={selectedIndices.length<trace.minimum_points||unitProblem(trace.unit_evidence)} onClick={build}>Preview numerical screen</button>
        </div>
        <p className="hint">{selectedIndices.length} observations selected. No interpolation, no assumed mass density. Fixed heuristic: tan δ &lt; 1 throughout and apparent ν range / median ≤ 20%; passing is not proof of a rubbery plateau.</p>
      </>}
    </fieldset>
    {preview&&<fieldset className="matrix-fieldset" disabled={busy}>
      <legend>2 · Review and confirm assumptions</legend>
      <Result report={preview}/>
      {preview.screen.status==="candidate"&&<>
        <label className="matrix-source"><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>
          <span>I confirm a physically appropriate rubbery, linear viscoelastic window, correct {preview.modulus_kind}′ modulus type and approximately isotropic, incompressible response where E′/3 is used; no known transition, degradation, slip or incompatible specimen state invalidates this estimate. Any supplied density is for this same bulk specimen state.</span></label>
        {!!preview.screen.warnings.length&&<label className="matrix-source"><input type="checkbox" checked={ack} onChange={e=>setAck(e.target.checked)}/>
          <span>I reviewed the warnings; this result remains an apparent, conditional estimate.</span></label>}
        <div className="controls"><label className="field">Estimate name<input value={name} maxLength={200} onChange={e=>setName(e.target.value)}/></label>
          <button className="primary" disabled={!name.trim()||!confirmed||(preview.screen.warnings.length>0&&!ack)} onClick={save}>Save immutable estimate</button></div>
      </>}
    </fieldset>}
    <fieldset className="matrix-fieldset" disabled={busy}>
      <legend>3 · Reopen and compare saved estimates</legend>
      <p className="muted">Select up to 12 saved estimates and reopen with raw/source integrity checks. Side-by-side values are descriptive; no pooling or assumption of matched conditions.</p>
      <div className="matrix-catalog">
        {!saved.length&&<p className="muted">No saved estimates yet.</p>}
        {saved.map(s=><label className="matrix-source" key={s.id}>
          <input type="checkbox" checked={selected.includes(s.id)} disabled={!selected.includes(s.id)&&selected.length>=12}
            onChange={e=>{setSelected(old=>e.target.checked?[...old,s.id]:old.filter(x=>x!==s.id));setComparison([]);}}/>
          <span>{s.name}<small>{s.created_at} · {s.id.slice(0,8)}</small></span>
        </label>)}
      </div>
      <button className="subtle" disabled={!selected.length} onClick={openSelection}>Verify and compare selected</button>
    </fieldset>
    {busy&&<p role="status" className="muted">Working…</p>}
    {!!comparison.length&&<>
      <h3>Saved estimates — verified at opening</h3>
      <div className="matrix-scroll"><table className="results"><thead><tr>
        <th>Estimate / sample</th><th>Modulus / window</th><th>T (°C)</th><th>ν apparent (mol/m³)</th><th>Window range</th><th>M₍c₎ (g/mol)</th><th>Export</th>
      </tr></thead><tbody>{comparison.map(s=><tr key={s.id}>
        <td><strong>{s.name}</strong><small style={{display:"block"}}>{s.source.project_name} · {s.source.sample_name} · {s.source.specimen_label}</small>
          {s.unit_notice&&<span className="warning">{s.unit_notice}</span>}</td>
        <td>{s.modulus_kind}′ · {range(s.summary.observed_axis_range)} {s.axis==="temperature_c"?"°C":"Hz"}</td>
        <td>{range(s.summary.temperature_range_c)}</td><td>{fmt(s.summary.median_nu_mol_m3)}</td>
        <td>{range(s.summary.nu_range_mol_m3)}</td><td>{fmt(s.summary.median_mc_g_mol)}</td>
        <td><button className="subtle" disabled={busy} onClick={()=>download(s.id,"csv")}>CSV</button>{" "}
          <button className="subtle" disabled={busy} onClick={()=>download(s.id,"json")}>JSON</button></td>
      </tr>)}</tbody></table></div>
      {comparison.map(s=><details className="matrix-provenance" key={s.id}><summary>{s.name} · frozen evidence</summary>
        <Result report={s}/></details>)}
    </>}
  </section>;
}
