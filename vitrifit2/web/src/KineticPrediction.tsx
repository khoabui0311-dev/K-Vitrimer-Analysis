import {useEffect,useState} from "react";
import Plot from "react-plotly.js";
import type {Data} from "plotly.js";
import {api,apiBlob,errorMessage} from "./api";

type Catalog={comparison_id:string;comparison_name:string;kinetic_model:string;tau_definition:string;
  samples:{sample_id:string;sample:string;project:string;fit_available:boolean;n_distinct_temperatures:number;
    retained_temperature_range_c:number[];warning:string|null}[];warning:string|null};
type Point={temperature_c:number;ln_tau:number|null;tau_s:number|null;domain:string;status:string;
  ci95:{ln_tau:number[];tau_s:(number|null)[];df:number;kind:string}|null};
type Source={run_id:string;revision_id:string;temperature_c:number;tau_s:number;plateau_status:string;model:string};
type Tv={status:string;reason:string|null;tv_c:number|null;domain:string|null;definition:string;modulus_mode:string;
  declared_modulus_mpa:number;shear_modulus_mpa:number;threshold_pa_s:number;target_tau_s:number|null;target_ln_tau:number};
type Report={version:string;comparison_id:string;comparison_name:string;sample_id:string;sample_name:string;project_name:string;
  kinetic_model:string;tau_definition:string;parameters:Record<string,number>;arrhenius_policy:string|null;
  retained_temperature_range_c:number[];sources:Source[];predictions:Point[];tv:Tv|null;warnings:string[];limitations:string[];
  excluded:{run_id:string;reason:string;temperature_c:number}[];eligibility_warnings:{run_id:string;reason:string}[]};
const fmt=(v:number|null|undefined)=>typeof v==="number"&&Number.isFinite(v)?Number(v.toPrecision(6)).toString():"—";
const label=(s:string)=>s.replaceAll("_"," ");

function PredictionPlot({report}:{report:Report}){
  const x=(t:number)=>1000/(t+273.15);
  const observed:Data={type:"scatter",mode:"markers",name:"Included saved τ",x:report.sources.map(s=>x(s.temperature_c)),
    y:report.sources.map(s=>Math.log(s.tau_s)),marker:{symbol:"circle-open",size:9,color:"#475569"},
    text:report.sources.map(s=>s.temperature_c+" °C · "+s.run_id.slice(0,8)),hovertemplate:"%{text}<br>ln(τ/s) %{y}<extra></extra>"};
  const trace=(domain:string,name:string,color:string):Data=>{
    const p=report.predictions.filter(p=>p.domain===domain&&p.ln_tau!==null);
    return {type:"scatter",mode:"markers",name,x:p.map(s=>x(s.temperature_c)),y:p.map(s=>s.ln_tau),
      marker:{symbol:domain==="extrapolated"?"diamond":"square",size:9,color},
      error_y:{type:"data",symmetric:false,visible:true,array:p.map(s=>s.ci95?s.ci95.ln_tau[1]-s.ln_tau!:0),
        arrayminus:p.map(s=>s.ci95?s.ln_tau!-s.ci95.ln_tau[0]:0)},
      text:p.map(s=>s.temperature_c+" °C"+(s.ci95?" · conditional mean CI":" · CI unavailable")),
      hovertemplate:"%{text}<br>ln(τ/s) %{y}<extra></extra>"} as Data;
  };
  return <Plot data={[observed,trace("within_measured_window","Model within measured window","#15803d"),
      trace("extrapolated","Extrapolation","#b45309")]} config={{responsive:true,displaylogo:false}} useResizeHandler
    style={{width:"100%"}} layout={{autosize:true,height:350,margin:{l:65,r:20,t:25,b:68},
      xaxis:{title:{text:"1000/T (K⁻¹)"}},yaxis:{title:{text:"ln(τ/s)"}},legend:{orientation:"h",y:-.25}}}/>;
}

export default function KineticPrediction({comparisonId}:{comparisonId:string}){
  const [catalog,setCatalog]=useState<Catalog|null>(null);
  const [sample,setSample]=useState("");
  const [temperatures,setTemperatures]=useState("");
  const [extrapolate,setExtrapolate]=useState(false);
  const [mode,setMode]=useState("none");
  const [modulus,setModulus]=useState("");
  const [confirm,setConfirm]=useState(false);
  const [report,setReport]=useState<Report|null>(null);
  const [boundRequest,setBoundRequest]=useState<unknown>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const path="/comparisons/"+encodeURIComponent(comparisonId);
  const clear=()=>{setReport(null);setBoundRequest(null);setError("");};
  useEffect(()=>{
    let active=true;
    setCatalog(null);setSample("");setReport(null);setError("");setBusy(true);
    api<Catalog>(path+"/prediction-catalog").then(c=>{
      if(active){setCatalog(c);if(c.warning)setError(c.warning);}
    }).catch(e=>{if(active)setError(errorMessage(e));}).finally(()=>{if(active)setBusy(false);});
    return ()=>{active=false;};
  },[path]);
  async function predict(){
    setBusy(true);clear();
    try{
      const text=temperatures.trim();
      if(!text)throw new Error("Enter target temperatures");
      const chunks=text.split(",").map(s=>s.trim());
      if(chunks.some(s=>!s))throw new Error("Empty target temperature");
      const tokens=chunks.flatMap(s=>s.split(/\s+/));
      if(tokens.some(s=>! /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(s)))throw new Error("Invalid target temperature");
      const values=tokens.map(Number);
      if(values.some(v=>!Number.isFinite(v)))throw new Error("Invalid target temperature");
      const tv=mode==="none"?{mode}:{mode,modulus_mpa:Number(modulus),confirmed:confirm};
      if(mode!=="none"&&(!modulus.trim()||!Number.isFinite(Number(modulus))||Number(modulus)<=0||!confirm))
        throw new Error("Enter a positive rubbery modulus and confirm its assumptions");
      const request={sample_id:sample,temperatures_c:values,allow_extrapolation:extrapolate,tv};
      setReport(await api<Report>(path+"/predict","POST",request));setBoundRequest(request);
    }catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  async function exportCsv(){
    if(!boundRequest||!report)return;
    setBusy(true);setError("");
    try{
      const blob=await apiBlob(path+"/predict.csv","POST",boundRequest);
      const url=URL.createObjectURL(blob),a=document.createElement("a");
      a.href=url;a.download="VitriFit_Kinetic_Prediction.csv";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    }catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  function exportJson(){
    if(!report)return;
    const blob=new Blob([JSON.stringify(report,null,2)],{type:"application/json"});
    const url=URL.createObjectURL(blob),a=document.createElement("a");
    a.href=url;a.download="VitriFit_Kinetic_Prediction.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  const selected=catalog?.samples.find(s=>s.sample_id===sample);
  const tvAllowed=catalog?.tau_definition==="fit:Maxwell:characteristic";
  return <div className="matrix-result">
    <h3>Relaxation time prediction &amp; Maxwell-equivalent Tv</h3>
    <p className="hint">Uses the saved comparison, not unsaved changes above. This recalculates its selected fit IDs and regression settings, without refitting stress-relaxation data.</p>
    {catalog&&<p><strong>{catalog.comparison_name}</strong> · {catalog.kinetic_model} · {catalog.tau_definition}</p>}
    <fieldset className="matrix-fieldset" disabled={busy}>
      <legend>Forecast inputs</legend>
      <div className="controls">
        <label className="field">Sample<select value={sample} onChange={e=>{setSample(e.target.value);setConfirm(false);setModulus("");clear();}}>
          <option value="">Choose sample</option>{catalog?.samples.map(s=><option key={s.sample_id} value={s.sample_id} disabled={!s.fit_available}>
            {s.project} · {s.sample} {s.fit_available?"":"(fit unavailable)"}</option>)}
        </select></label>
        <label className="field">Target temperatures (°C, separated by comma or space)
          <input value={temperatures} placeholder="40, 60, 80, 100" onChange={e=>{setTemperatures(e.target.value);clear();}}/></label>
      </div>
      {selected&&<p className="hint">Measured regression window: {selected.retained_temperature_range_c.map(fmt).join(" – ")} °C · {selected.n_distinct_temperatures} distinct temperatures. {selected.warning}</p>}
      <label><input type="checkbox" checked={extrapolate} onChange={e=>{setExtrapolate(e.target.checked);clear();}}/>
        Permit model extrapolation outside the retained measured temperature window (not measured data).</label>
      <div className="controls">
        <label className="field">Tv convention<select value={mode} onChange={e=>{setMode(e.target.value);setConfirm(false);clear();}}>
          <option value="none">No Tv — forecast only</option>
          <option value="shear" disabled={!tvAllowed}>Constant rubbery shear modulus G (MPa)</option>
          <option value="tensile_incompressible" disabled={!tvAllowed}>Rubbery tensile E′ (MPa), approximate G = E′/3</option>
        </select></label>
        {mode!=="none"&&<label className="field">Rubbery modulus (MPa)<input type="number" min="0" step="any" value={modulus} onChange={e=>{setModulus(e.target.value);setConfirm(false);clear();}}/></label>}
      </div>
      {catalog&&!tvAllowed&&<p className="hint">Tv requires Maxwell characteristic tau. KWW, multi-mode and other tau definitions support forecasts only.</p>}
      {mode!=="none"&&<p><label><input type="checkbox" checked={confirm} onChange={e=>{setConfirm(e.target.checked);clear();}}/>
        I confirm an appropriate constant rubbery shear modulus (or isotropic incompressible E′/3 approximation), and no persistent equilibrium plateau. I understand Gτ = 10¹² Pa·s is only a Maxwell-equivalent proxy.</label></p>}
      <button className="primary" disabled={!selected?.fit_available||!temperatures.trim()||(mode!=="none"&&!confirm)} onClick={predict}>Calculate predictions</button>
    </fieldset>
    {busy&&<p role="status">Checking saved kinetic selection…</p>}
    {error&&<p className="error" role="alert">{error}</p>}
    {report&&<>
      <p><strong>{report.sample_name}</strong> · {report.kinetic_model} · {report.tau_definition}</p>
      <p className="hint">{Object.entries(report.parameters).map(([k,v])=>k+" = "+fmt(v)).join(" · ")}</p>
      <PredictionPlot report={report}/>
      <div style={{overflowX:"auto"}}><table><thead><tr>
        {["Target (°C)","Domain","Status","ln(τ/s)","τ (s)","Conditional mean 95% CI (ln τ)","Conditional mean 95% CI (s)"].map(c=><th key={c}>{c}</th>)}
      </tr></thead><tbody>{report.predictions.map(p=><tr key={p.temperature_c}>
        <td>{fmt(p.temperature_c)}</td><td>{label(p.domain)}</td><td>{label(p.status)}</td><td>{fmt(p.ln_tau)}</td><td>{fmt(p.tau_s)}</td>
        <td>{p.ci95?.ln_tau.map(fmt).join(" – ")??"—"}</td><td>{p.ci95?.tau_s.map(fmt).join(" – ")??"—"}</td>
      </tr>)}</tbody></table></div>
      {report.tv&&<div className="matrix-result">
        <h4>Maxwell-equivalent Tv (not measured transition)</h4>
        <div className="stats">
          <div><strong>{fmt(report.tv.tv_c)} {report.tv.tv_c!==null?"°C":""}</strong><small>{label(report.tv.status)} · {report.tv.domain&&label(report.tv.domain)}</small></div>
          <div><strong>{fmt(report.tv.shear_modulus_mpa)} MPa</strong><small>Declared / converted shear modulus</small></div>
          <div><strong>{fmt(report.tv.target_tau_s)} s</strong><small>Time at Gτ = 10¹² Pa·s</small></div>
        </div>
        {report.tv.reason&&<p className="warning">{report.tv.reason}</p>}
        <p className="hint">No Tv confidence interval or integral viscosity is inferred by this calculation.</p>
      </div>}
      <details><summary>Source provenance ({report.sources.length} included, {report.excluded.length} excluded)</summary>
        <ul>{report.sources.map(s=><li key={s.run_id}>{s.temperature_c} °C · {s.model} · τ {fmt(s.tau_s)} s · {label(s.plateau_status)} · run {s.run_id} · revision {s.revision_id}</li>)}</ul>
        {report.excluded.map(s=><p key={s.run_id}>Excluded {s.temperature_c} °C · {s.reason} · {s.run_id}</p>)}
        {report.eligibility_warnings.map((s,i)=><p key={i}>{s.reason} · {s.run_id}</p>)}
      </details>
      {report.warnings.map((w,i)=><p className="warning" key={i}>{w}</p>)}
      <ul>{report.limitations.map(l=><li key={l}>{l}</li>)}</ul>
      <div className="controls">
        <button onClick={exportJson}>Export displayed JSON with provenance</button>
        <button disabled={busy} onClick={exportCsv}>Export verified forecast CSV</button>
      </div><p className="hint">JSON is the displayed report; CSV recalculates the same request and refuses stale fits.</p>
    </>}
  </div>;
}
