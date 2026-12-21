import {useTimeAxis} from "./useTimeAxis";
import {useState} from "react";
import Plot from "react-plotly.js";
import type {Data} from "plotly.js";
import {api,apiBlob,errorMessage} from "./api";

type Metric={key:string;label:string;unit:string;positive_log_axis:boolean};
type Group={group_id:string;sample_id:string;sample_name:string;project_name:string;model:string;plateau_mode:string;fixed_plateau_mpa:number|null};
type Row={run_id:string;curve_id:string;revision_id:string;sample_id:string;sample_name:string;project_name:string;
  model:string;tau_definition:string;original_filename:string;temperature_c:number;x_1000_per_k:number;
  status:"verified"|"unverified_fit"|"parent_excluded";reason:string|null;saved_tau_s:number|null;
  group_id:string|null;plateau_mode:string|null;reference_time_s:number|null;
  values:Record<string,number|null>;fit_flags:string[];eligibility_warnings:string[]};
type Report={comparison_id:string;comparison_name:string;tau_definition:string;metrics:Metric[];groups:Group[];rows:Row[];limitations:string[]};
const fmt=(v:number|null|undefined)=>typeof v==="number"&&Number.isFinite(v)?Number(v.toPrecision(7)).toString():"—";
const label=(s:string)=>s.replaceAll("_"," ");
const palette=["#0072B2","#D55E00","#009E73","#CC79A7","#E69F00","#56B4E9","#332288","#117733"];
function download(blob:Blob,name:string){
  const url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download=name;a.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
const groupName=(g:Group)=>g.project_name+" · "+g.sample_name+" · "+g.model+" · "+g.plateau_mode+
  (g.fixed_plateau_mpa===null?"":" "+fmt(g.fixed_plateau_mpa)+" MPa");

function TrendPlot({report,metric,axis,log}:{report:Report;metric:Metric;axis:string;log:boolean}){
  const clock=useTimeAxis();
  const traces:Data[]=report.groups.flatMap((g,i)=>{
    const rows=report.rows.filter(r=>r.group_id===g.group_id&&r.status==="verified"&&r.values[metric.key]!=null);
    if(!rows.length)return [];
    return [{type:"scatter",mode:"markers",name:groupName(g),
      x:rows.map(r=>axis==="inverse"?r.x_1000_per_k:r.temperature_c),
      y:rows.map(r=>metric.unit==="s"?clock.display(r.values[metric.key]!):r.values[metric.key]!),
      customdata:rows.map(r=>[r.temperature_c,r.run_id,r.revision_id,r.reference_time_s,r.fit_flags.length]),
      hovertemplate:"%{customdata[0]} °C<br>Value %{y:.6g}<br>Run %{customdata[1]}<br>Revision %{customdata[2]}<br>Reference time %{customdata[3]} s<br>Recorded flags %{customdata[4]}<extra></extra>",
      marker:{size:9,color:palette[i%palette.length],symbol:rows.map(r=>r.fit_flags.length||r.eligibility_warnings.length?"diamond-open":"circle")}} as Data];
  });
  const title=metric.unit==="s"?clock.label(metric.label):metric.label+(metric.unit==="1"?"": " ("+metric.unit+")");
  return <>{metric.unit==="s"&&clock.selector}<Plot data={traces} layout={{autosize:true,height:420,margin:{l:85,r:20,b:115,t:25},
    xaxis:{title:{text:axis==="inverse"?"1000 / T (K⁻¹)":"Temperature (°C)"}},
    yaxis:{title:{text:title},type:log&&metric.positive_log_axis?"log":"linear"},
    legend:{orientation:"h",y:-.28}}} config={{responsive:true,displaylogo:false}} useResizeHandler style={{width:"100%"}}/></>;
}

export default function ParameterTrends({comparisonId}:{comparisonId:string}){
  const [report,setReport]=useState<Report|null>(null);
  const [metricKey,setMetricKey]=useState("tau_selected_s");
  const [axis,setAxis]=useState("temperature");
  const [log,setLog]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const path="/comparisons/"+encodeURIComponent(comparisonId)+"/parameter-trends";
  async function load(){
    setReport(null);setBusy(true);setError("");
    try{setReport(await api<Report>(path));}
    catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  async function csv(){
    setBusy(true);setError("");
    try{download(await apiBlob(path+".csv"),"VitriFit_Parameter_Trends.csv");}
    catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  const metric=report?.metrics.find(m=>m.key===metricKey);
  const n=report?.rows.filter(r=>r.status==="verified"&&r.values[metricKey]!=null).length??0;
  return <div className="matrix-result">
    <h3>Relaxation parameters vs temperature</h3>
    <p className="hint">Read-only diagnostics for the saved kinetics selection. Plot individual verified fit parameters,
      separated by sample, model and plateau convention; no refitting, averaged replicates or connected lines.</p>
    <button className="primary" disabled={busy} onClick={load}>{report?"Refresh verified parameters":"Load verified parameters"}</button>
    {busy&&<p role="status">Checking saved fits against pinned revisions…</p>}
    {error&&<p className="error" role="alert">{error}</p>}
    {report&&metric&&<>
      <p><strong>{report.comparison_name}</strong> · {report.tau_definition}</p>
      <div className="stats">
        <div><strong>{report.rows.filter(r=>r.status==="verified").length}</strong><small>Verified source fits</small></div>
        <div><strong>{report.rows.filter(r=>r.status==="unverified_fit").length}</strong><small>Withheld: unverified fit</small></div>
        <div><strong>{report.rows.filter(r=>r.status==="parent_excluded").length}</strong><small>Excluded by parent</small></div>
      </div>
      <div className="controls">
        <label className="field">Parameter<select value={metricKey} onChange={e=>{setMetricKey(e.target.value);setLog(false);}}>
          {report.metrics.map(m=><option key={m.key} value={m.key}>{m.label} {m.unit==="1"?"":"("+m.unit+")"} · {report.rows.filter(r=>r.status==="verified"&&r.values[m.key]!=null).length} points</option>)}</select></label>
        <label className="field">Horizontal axis<select value={axis} onChange={e=>setAxis(e.target.value)}>
          <option value="temperature">Temperature (°C)</option><option value="inverse">1000/T (K⁻¹)</option>
        </select></label>
        {metric.positive_log_axis&&<label><input type="checkbox" checked={log} onChange={e=>setLog(e.target.checked)}/> Logarithmic parameter axis</label>}
      </div>
      {n?<TrendPlot report={report} metric={metric} axis={axis} log={log}/>:<p className="warning">No verified, applicable values for this parameter in the saved selection.</p>}
      <p className="hint">{n} individual points. Open diamonds indicate recorded fit or eligibility warnings. No inferred mechanism or significance.</p>
      <div style={{overflowX:"auto"}}><table><thead><tr>{["Sample","Temperature (°C)","Model / plateau","Status",
        metric.label+(metric.unit==="1"?"":" ("+metric.unit+")"),"Reference time (s)","Source & flags"].map(h=><th key={h}>{h}</th>)}</tr></thead>
        <tbody>{report.rows.map(r=><tr key={r.run_id}>
          <td>{r.project_name} · {r.sample_name}</td><td>{fmt(r.temperature_c)}</td><td>{r.model} · {r.plateau_mode??"—"}</td>
          <td>{label(r.status)}{r.reason&&<div className="hint">{r.reason}</div>}</td>
          <td>{fmt(r.values[metricKey])}{r.status==="verified"&&r.values[metricKey]==null&&<small> Not available / applicable</small>}</td>
          <td>{fmt(r.reference_time_s)}</td><td><details><summary>Fit provenance {r.fit_flags.length+r.eligibility_warnings.length>0?"· warnings":""}</summary>
            <p>File: {r.original_filename}</p><p>Run: {r.run_id}</p><p>Revision: {r.revision_id}</p>
            <p>Parent stored τ: {fmt(r.saved_tau_s)} s (audit only if withheld)</p>
            {[...r.fit_flags,...r.eligibility_warnings].map((msg,i)=><p className="warning" key={i}>{msg}</p>)}
          </details></td>
        </tr>)}</tbody></table></div>
      <ul>{report.limitations.map(l=><li key={l}>{l}</li>)}</ul>
      <div className="controls">
        <button disabled={busy} onClick={()=>download(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}),"VitriFit_Parameter_Trends.json")}>Export displayed JSON</button>
        <button disabled={busy} onClick={csv}>Export verified CSV</button>
      </div>
      <p className="hint">CSV re-verifies source revisions; each row is one selected fit, including exclusions and withheld evidence.</p>
    </>}
  </div>;
}
