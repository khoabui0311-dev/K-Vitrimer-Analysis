import {useTimeAxis} from "./useTimeAxis";
import {useState} from "react";
import Plot from "react-plotly.js";
import {api, errorMessage} from "./api";

type RunPin = {id:string; curve_id:string; revision_id?:string; model:string; is_current:boolean; results:any};
type ModelRow = {
  run_id:string; model:string; tau_definition:string; is_current:boolean;
  parameters:number[]; parameter_names:string[];
  plateau_mode:string; plateau_mpa:number; free_mean_parameters:number;
  likelihood_parameters:number; rmse_normalized:number; rmse_mpa:number;
  r2_excluding_reference:number|null; conditional_aicc:number|null; conditional_bic:number|null;
  delta_aicc:number|null; score_status:string; flags:string[];
  prediction:number[]; residuals_normalized:number[];
};
type Comparison = {
  revision_id:string; historical_revision:boolean; retained_observations:number;
  sampled_observations:number; score_observations:number;
  reference_modulus_mpa:number; reference_time_s:number;
  time_s:number[]; normalized_observed:number[]; rows:ModelRow[];
  comparison_status:string; limitations:string;
};
function fmt(v:number|null|undefined) {
  return typeof v==="number"&&Number.isFinite(v)?v.toPrecision(5):"—";
}
export default function FitModelComparison({run,runs}:{run:RunPin;runs:RunPin[]}) {
  const clock=useTimeAxis();
  const [selected,setSelected]=useState<string[]>([]);
  const [report,setReport]=useState<Comparison|null>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const candidates=runs.filter(r=>r.id!==run.id&&r.curve_id===run.curve_id&&
    !!run.revision_id&&r.revision_id===run.revision_id);
  const valid=selected.filter(id=>candidates.some(r=>r.id===id));
  async function compare() {
    setError("");setReport(null);setBusy(true);
    try {
      setReport(await api<Comparison>("/analyses/model-comparison","POST",{run_ids:[run.id,...valid]}));
    } catch(e) {setError(errorMessage(e));}
    finally {setBusy(false);}
  }
  return <div className="card">
    <h3>Compare saved relaxation models</h3>
    <p className="hint">Select alternatives already fitted on this exact curve revision. No new fit is performed. Different τ definitions are allowed only for model diagnostics, never pooled for kinetics. At most 12 runs.</p>
    <p>Reference run: <strong>{run.model}</strong> · {run.id.slice(0,8)} {run.is_current?"":"(historical)"}</p>
    {!candidates.length&&<p className="muted">No other saved fit on this revision. Fit an alternative model in Analysis using the same unchanged selection first.</p>}
    {candidates.map(r=><label className="figure-check" key={r.id} style={{display:"block"}}>
      <input type="checkbox" checked={valid.includes(r.id)} disabled={busy||(!valid.includes(r.id)&&valid.length>=11)}
        onChange={e=>{setReport(null);setError("");setSelected(old=>e.target.checked?[...old,r.id]:old.filter(id=>id!==r.id));}}/>
      {r.model} · {r.id.slice(0,8)} · {r.results?.reliability?.plateau_mode||"unknown plateau"} {r.is_current?"":" · historical"}
    </label>)}
    <button disabled={busy||valid.length===0} onClick={compare}>{busy?"Verifying saved fits…":"Compare selected fits"}</button>
    {error&&<p className="warning" role="alert">{error}</p>}
    {report&&<div>
      <p className="hint">{report.retained_observations} retained rows · {report.sampled_observations} identical sampled rows · {report.score_observations} score observations (reference omitted) · Reference {fmt(report.reference_modulus_mpa)} MPa at {fmt(report.reference_time_s)} s · revision {report.revision_id}</p>
      {report.historical_revision&&<p className="warning">Historical selection: pinned revision, not the active trim.</p>}
      {report.comparison_status!=="comparable_conditional_scores"&&<p className="warning">ΔAICc unavailable for this selection; do not rank by partially available scores.</p>}
      <div style={{overflowX:"auto"}}><table className="results"><thead><tr>
        <th>Run / model</th><th>Plateau (MPa)</th><th>Free mean parameters</th><th>RMSE (MPa)</th><th>R²*</th><th>Conditional AICc</th><th>ΔAICc</th><th>Conditional BIC</th><th>Score status</th>
      </tr></thead><tbody>{report.rows.map(r=><tr key={r.run_id}>
        <td>{r.model} · {r.run_id.slice(0,8)}</td><td>{r.plateau_mode} · {fmt(r.plateau_mpa)}</td>
        <td>{r.free_mean_parameters}</td><td>{fmt(r.rmse_mpa)}</td><td>{fmt(r.r2_excluding_reference)}</td>
        <td>{fmt(r.conditional_aicc)}</td><td>{fmt(r.delta_aicc)}</td><td>{fmt(r.conditional_bic)}</td><td>{r.score_status}</td>
      </tr>)}</tbody></table></div>
      <p className="muted">*R², RMSE and conditional scores omit the first fixed normalization reference. They are deliberately separate from the original saved fitter scores. Lower conditional scores are descriptive, not a mechanism recommendation.</p>
      {clock.selector}
      <Plot data={[
        {x:clock.values(report.time_s),y:report.normalized_observed,type:"scatter",mode:"markers",name:"Saved observations",marker:{color:"#252a32",size:5}},
        ...report.rows.map(r=>({x:clock.values(report.time_s),y:r.prediction,type:"scatter" as const,mode:"lines" as const,name:r.model+" · "+r.run_id.slice(0,8)}))
      ]} layout={{autosize:true,height:360,margin:{l:70,r:20,t:20,b:65},xaxis:{title:{text:clock.label("Instrument time")},type:report.time_s.some(t=>t<=0)?"linear":"log"},yaxis:{title:{text:"Modulus / observed reference"}}}}
        useResizeHandler style={{width:"100%"}} config={{responsive:true,displaylogo:false}}/>
      <Plot data={report.rows.map(r=>({x:clock.values(report.time_s),y:r.residuals_normalized,type:"scatter",mode:"markers",name:r.model+" · "+r.run_id.slice(0,8)}))}
        layout={{autosize:true,height:320,margin:{l:70,r:20,t:20,b:65},xaxis:{title:{text:clock.label("Instrument time")},type:report.time_s.some(t=>t<=0)?"linear":"log"},yaxis:{title:{text:"Observed − fitted (normalized)"},zeroline:true}}}
        useResizeHandler style={{width:"100%"}} config={{responsive:true,displaylogo:false}}/>
      {report.rows.map(r=><details key={r.run_id}><summary>{r.model} · {r.run_id.slice(0,8)} · saved parameters and warnings</summary>
        <p>{r.tau_definition}</p>
        <ul>{r.parameter_names.map((name,i)=><li key={name}>{name}: {fmt(r.parameters[i])}</li>)}</ul>
        {r.flags.map((flag,i)=><p className="warning" key={i}>{flag}</p>)}
      </details>)}
      <p className="hint">{report.limitations}</p>
    </div>}
  </div>;
}
