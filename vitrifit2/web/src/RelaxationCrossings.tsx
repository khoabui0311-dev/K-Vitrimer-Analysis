import {useTimeAxis} from "./useTimeAxis";
import {useState} from "react";
import Plot from "react-plotly.js";
import type {Data} from "plotly.js";
import {api,apiBlob,errorMessage} from "./api";

type Crossing={status:string;reason:string|null;elapsed_interval_s:number|null;crossing_time_s:number|null;
  bracket_raw_indices:number[]|null;bracket_time_s:number[]|null;bracket_modulus_mpa:number[]|null};
type Row={run_id:string;revision_id:string;sample_id:string;sample_name:string;project_name:string;model:string;
  original_filename:string;temperature_c:number;x_1000_per_k:number;parent_exclusion:string|null;
  reference_time_s:number|null;reference_modulus_mpa:number|null;threshold_modulus_mpa:number|null;
  retained_duration_s:number|null;internal_mask_gaps:number|null;intrinsic_tau_s:number|null;
  plateau_over_reference:number|null;fit_plateau_mode:string|null;observed:Crossing;model_crossing:Crossing;
  fit_flags:string[];eligibility_warnings:string[]};
type Report={comparison_name:string;tau_definition:string;threshold_id:string;threshold_fraction:number;threshold_label:string;rows:Row[];limitations:string[]};
const opts=[["one_over_e","1/e (36.8%)"],["two_over_e","2/e (73.6%)"],["half","1/2 (50%)"],["ten_percent","1/10 (10%)"]];
const colors=["#0072B2","#D55E00","#009E73","#CC79A7","#E69F00","#56B4E9","#332288","#117733"];
const fmt=(v:number|null|undefined)=>typeof v==="number"&&Number.isFinite(v)?Number(v.toPrecision(6)).toString():"—";
const status=(s:string)=>s.replaceAll("_"," ");
function download(blob:Blob,name:string){
  const url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download=name;a.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function CrossPlot({report,inverse,log,showIntrinsic}:{report:Report;inverse:boolean;log:boolean;showIntrinsic:boolean}){
  const samples=Array.from(new Set(report.rows.map(r=>r.sample_id)));
  const clock=useTimeAxis();
  const traces:Data[]=[];
  for(const [i,sample] of samples.entries()){
    const rows=report.rows.filter(r=>r.sample_id===sample);
    const first=rows[0],color=colors[i%colors.length];
    const name=first.project_name+" · "+first.sample_name;
    const add=(label:string,symbol:string,pick:(r:Row)=>number|null)=>{
      const values=rows.flatMap(r=>{const value=pick(r);return value!==null&&value>0?[{r,value}]:[];});
      if(!values.length)return;
      traces.push({type:"scatter",mode:"markers",name:name+" · "+label,
        x:values.map(({r})=>inverse?r.x_1000_per_k:r.temperature_c),y:values.map(({value})=>clock.display(value)),
        customdata:values.map(({r})=>[r.temperature_c,r.run_id,r.revision_id,r.reference_time_s,r.fit_plateau_mode??"not verified"]),
        hovertemplate:"%{customdata[0]} °C<br>%{y:.6g} "+clock.unit+"<br>Run %{customdata[1]}<br>Revision %{customdata[2]}<br>Reference %{customdata[3]} s<br>Fit plateau %{customdata[4]}<extra></extra>",
        marker:{symbol,color,size:9}} as Data);
    };
    add("observed interpolation","circle",r=>r.observed.elapsed_interval_s);
    add("model threshold root","diamond-open",r=>r.model_crossing.status==="model_within_retained_span"?r.model_crossing.elapsed_interval_s:null);
    add("model root in masked gap","square-open",r=>r.model_crossing.status==="model_in_masked_gap"?r.model_crossing.elapsed_interval_s:null);
    add("not reached · window end only","x",r=>r.observed.status==="not_reached"?r.retained_duration_s:null);
    if(showIntrinsic)add("intrinsic fitted τ (different definition)","triangle-up-open",r=>r.intrinsic_tau_s);
  }
  if(!traces.length)return <p className="warning">No plottable crossing or observation-window markers for this selection.</p>;
  return <>{clock.selector}<Plot data={traces} layout={{autosize:true,height:440,margin:{l:80,r:20,t:25,b:130},
    xaxis:{title:{text:inverse?"1000/T (K⁻¹)":"Temperature (°C)"}},
    yaxis:{title:{text:clock.label("Threshold interval / selected time")},type:log?"log":"linear"},
    legend:{orientation:"h",y:-.3}}} config={{responsive:true,displaylogo:false}} useResizeHandler style={{width:"100%"}}/></>;
}
function Outcome({cross}:{cross:Crossing}){
  return <><strong>{fmt(cross.elapsed_interval_s)}</strong><div>{status(cross.status)}</div>
    {cross.reason&&<small>{cross.reason}</small>}
    {cross.crossing_time_s!==null&&<div className="hint">Original t = {fmt(cross.crossing_time_s)} s</div>}</>;
}
export default function RelaxationCrossings({comparisonId}:{comparisonId:string}){
  const [threshold,setThreshold]=useState("one_over_e"),[report,setReport]=useState<Report|null>(null);
  const [inverse,setInverse]=useState(true),[log,setLog]=useState(true),[showIntrinsic,setShowIntrinsic]=useState(false);
  const [busy,setBusy]=useState(false),[error,setError]=useState("");
  const path="/comparisons/"+encodeURIComponent(comparisonId)+"/relaxation-crossings";
  const query=(id:string)=>"?threshold="+encodeURIComponent(id);
  async function load(){
    setReport(null);setError("");setBusy(true);
    try{setReport(await api<Report>(path+query(threshold)));}catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  async function csv(){
    if(!report)return;
    setBusy(true);setError("");
    try{download(await apiBlob(path+".csv"+query(report.threshold_id)),"VitriFit_Relaxation_Crossings.csv");}
    catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  return <div className="matrix-result">
    <h3>Observed vs modeled relaxation threshold time</h3>
    <p className="hint">Compare the time to reach a fraction of the first retained measured modulus.
      The interval is relative to that reference, not the intrinsic fitted τ. No plateau subtraction, extrapolation or refitting.</p>
    <fieldset className="matrix-fieldset" disabled={busy}>
      <legend>Threshold</legend><div className="controls">
        <label className="field">Remaining normalized modulus<select value={threshold} onChange={e=>{setThreshold(e.target.value);setReport(null);setError("");}}>
          {opts.map(([id,name])=><option key={id} value={id}>{name}</option>)}</select></label>
        <button className="primary" onClick={load}>Calculate crossings</button>
      </div>
    </fieldset>
    {busy&&<p role="status">Verifying pinned observations and fitted model…</p>}
    {error&&<p className="error" role="alert">{error}</p>}
    {report&&<>
      <p><strong>{report.comparison_name}</strong> · threshold {report.threshold_label} · selected definition {report.tau_definition}</p>
      <div className="stats">
        <div><strong>{report.rows.filter(r=>r.observed.status==="observed_interpolation").length}</strong><small>Observed bracketed crossings</small></div>
        <div><strong>{report.rows.filter(r=>r.observed.status==="not_reached").length}</strong><small>Threshold not reached</small></div>
        <div><strong>{report.rows.filter(r=>r.model_crossing.elapsed_interval_s!==null).length}</strong><small>Verified modeled roots in time span</small></div>
      </div>
      <div className="controls">
        <label><input type="checkbox" checked={inverse} onChange={e=>setInverse(e.target.checked)}/> Inverse temperature (1000/T)</label>
        <label><input type="checkbox" checked={log} onChange={e=>setLog(e.target.checked)}/> Log time axis</label>
        <label><input type="checkbox" checked={showIntrinsic} onChange={e=>setShowIntrinsic(e.target.checked)}/> Also show intrinsic fitted τ (different definition)</label>
      </div>
      <CrossPlot report={report} inverse={inverse} log={log} showIntrinsic={showIntrinsic}/>
      <p className="hint">× indicates the end of a retained time window when the threshold was not reached; it is not a measured τ. No line is fitted through these markers.</p>
      <div style={{overflowX:"auto"}}><table><thead><tr>{["Sample / temperature","Reference t (s) / modulus (MPa)","Retained duration (s)",
        "Observed interval (s)","Modeled threshold interval (s)","Intrinsic fitted τ (s)","Evidence"].map(h=><th key={h}>{h}</th>)}</tr></thead>
        <tbody>{report.rows.map(r=><tr key={r.run_id}>
          <td>{r.project_name} · {r.sample_name}<div>{fmt(r.temperature_c)} °C · {r.model}</div></td>
          <td>{fmt(r.reference_time_s)} / {fmt(r.reference_modulus_mpa)}</td><td>{fmt(r.retained_duration_s)}</td>
          <td><Outcome cross={r.observed}/></td><td><Outcome cross={r.model_crossing}/></td><td>{fmt(r.intrinsic_tau_s)}</td>
          <td><details><summary>Run / revision / flags</summary><p>File: {r.original_filename}</p><p>Run: {r.run_id}</p><p>Revision: {r.revision_id}</p>
            <p>Threshold {fmt(r.threshold_modulus_mpa)} MPa · plateau/reference {fmt(r.plateau_over_reference)} · {r.fit_plateau_mode??"unverified"}</p>
            <p>Internal mask gaps: {fmt(r.internal_mask_gaps)}</p>
            {r.observed.bracket_raw_indices&&<p>Original zero-based bracket rows {r.observed.bracket_raw_indices.join(", ")} · t {r.observed.bracket_time_s?.map(fmt).join(" – ")} s · modulus {r.observed.bracket_modulus_mpa?.map(fmt).join(" – ")} MPa</p>}
            {r.parent_exclusion&&<p className="warning">Parent exclusion: {r.parent_exclusion}</p>}
            {[...r.eligibility_warnings,...r.fit_flags].map((msg,i)=><p key={i} className="warning">{msg}</p>)}
          </details></td>
        </tr>)}</tbody></table></div>
      <ul>{report.limitations.map(l=><li key={l}>{l}</li>)}</ul>
      <div className="controls">
        <button disabled={busy} onClick={()=>download(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}),"VitriFit_Relaxation_Crossings.json")}>Export displayed JSON</button>
        <button disabled={busy} onClick={csv}>Export verified CSV</button>
      </div><p className="hint">CSV recomputes the displayed threshold and refuses stale revisions; time and outcome definitions occupy separate columns.</p>
    </>}
  </div>;
}
