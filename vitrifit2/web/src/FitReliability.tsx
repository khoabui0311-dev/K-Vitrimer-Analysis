import {useTimeAxis} from "./useTimeAxis";
import {useEffect, useState} from "react";
import Plot from "react-plotly.js";
import FitModelComparison from "./FitModelComparison";
import {api, errorMessage} from "./api";
import {modelLabel, uncertaintyNote} from "./relaxationSeries";

type FitRun = {
  id:string; curve_id:string; project_name:string; sample_name:string;
  temperature_c:number; original_filename:string; source_curve_id:string;
  model:string; is_current:boolean; results:any; revision_id?:string;
};

function number(value:any, digits=4) {
  return typeof value==="number" && Number.isFinite(value) ? value.toPrecision(digits) : "—";
}
function downloadJson(value:unknown, name:string) {
  const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)], {type:"application/json"}));
  const link=document.createElement("a");
  link.href=url; link.download=name; link.click();
  setTimeout(()=>URL.revokeObjectURL(url), 1000);
}

export default function FitReliability({runs, selected, onSelect}:{
  runs:FitRun[]; selected:string; onSelect:(id:string)=>void;
}) {
  const run=runs.find(r=>r.id===selected);
  const evidence=run?.results?.reliability;
  const clock=useTimeAxis();
  const [reviews,setReviews]=useState<any[]>([]);
  const [reviewId,setReviewId]=useState("");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [loadedRun,setLoadedRun]=useState("");
  useEffect(()=>{
    let live=true;
    setReviews([]);setReviewId("");setError("");setLoadedRun("");
    if(!selected)return;
    api<any[]>("/analyses/"+encodeURIComponent(selected)+"/reliability").then(items=>{
      if(live){setReviews(items);setReviewId(items[0]?.id||"");setLoadedRun(selected);}
    }).catch(e=>{if(live)setError(errorMessage(e));});
    return ()=>{live=false;};
  },[selected]);
  const review=loadedRun===selected?reviews.find(r=>r.id===reviewId):undefined;
  async function check(){
    if(!run||busy)return;
    const id=run.id;
    setBusy(true);setError("");
    try{
      const result=await api<any>("/analyses/"+encodeURIComponent(id)+"/reliability","POST");
      setReviews(old=>[result,...old.filter(r=>r.id!==result.id)]);setReviewId(result.id);setLoadedRun(id);
    }catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  return <section className="card">
    <div className="card-head"><h2>Fit reliability</h2><span className="tag">Pinned analysis evidence</span></div>
    <p className="muted">A high R² does not establish physical identifiability. Inspect residual structure, local covariance, optimizer alternatives and time-window sensitivity independently.</p>
    <label className="field" style={{maxWidth:680}}>Saved analysis
      <select value={selected} disabled={busy} onChange={e=>onSelect(e.target.value)}>
        <option value="">Choose a saved fit</option>
        {runs.map(r=><option key={r.id} value={r.id}>{r.sample_name} · {r.temperature_c} °C · {r.source_curve_id} · {r.model} {r.is_current?"":"(historical)"}</option>)}
      </select>
    </label>
    {error&&<p className="warning" role="alert">{error}</p>}
    {!run&&<p className="hint">Fit a curve in Analysis first. Every newly saved fit has a frozen reliability record.</p>}
    {run&&!run.is_current&&<p className="warning">Historical fit: this panel uses its pinned revision, not the current trimming selection.</p>}
    {run&&!evidence&&<p className="warning">Optimizer and covariance evidence was not recorded by this historical run. It has not been inferred or recreated. Create an explicit new fit to enable reliability checks.</p>}
    {run&&<FitModelComparison key={run.id} run={run} runs={runs}/>}
    {run&&evidence&&<>
      <p className="hint">{run.project_name} · {run.sample_name} · {run.original_filename} · {run.temperature_c} °C · {run.model}<br/>
        Engine: {evidence.engine?.policy} · {evidence.engine?.software_version} · SciPy {evidence.engine?.scipy_version} · revision {run.revision_id}</p>
      <div className="stats">
        <div><strong>{number(run.results.r2)}</strong><small>R² of primary fit</small></div>
        <div><strong>{number(evidence.residual_diagnostics?.rmse_normalized)}</strong><small>Normalized residual RMSE</small></div>
        <div><strong>{number(evidence.residual_diagnostics?.lag1_correlation)}</strong><small>Adjacent residual correlation</small></div>
        <div><strong>{evidence.optimizer?evidence.optimizer.converged_starts+" / "+evidence.optimizer.attempted_starts:"Single start"}</strong><small>Converged starts</small></div>
      </div>
      {evidence.residual_diagnostics?.structured_residuals&&<p className="warning">Adjacent residual correlation suggests structured errors; inspect systematic mismatch or correlated measurements.</p>}
      {(run.results.flags||[]).map((f:string,i:number)=><p className="warning" key={i}>{f}</p>)}
      <h3>Residuals vs instrument time</h3>
      {clock.selector}
      <Plot data={[{x:clock.values(run.results.fit_time_s),y:evidence.residuals_normalized,mode:"markers",type:"scatter",name:"Observed − fitted",marker:{size:5,color:"#2563eb"}}]}
        layout={{autosize:true,height:320,margin:{l:80,r:24,t:15,b:65},xaxis:{title:{text:clock.label("Elapsed time")},type:run.results.fit_time_s?.some((x:number)=>x<=0)?"linear":"log"},yaxis:{title:{text:"Normalized residual"},zeroline:true,zerolinewidth:2}}}
        config={{responsive:true,displaylogo:false}} useResizeHandler style={{width:"100%"}}/>
      <h3>Parameters and local uncertainty</h3>
      <p className={evidence.uncertainty?"hint":"warning"}>{uncertaintyNote(evidence.uncertainty)} Blank values are unavailable, not zero.</p>
      <div style={{overflowX:"auto"}}><table className="results"><thead><tr><th>Parameter</th><th>Primary fit</th><th>Local SE</th></tr></thead>
        <tbody>{(evidence.covariance_parameter_names||[]).map((name:string,i:number)=><tr key={name}>
          <td>{name}</td><td>{number(i<run.results.parameters.length?run.results.parameters[i]:evidence.plateau_mpa/run.results.reference_modulus_mpa)}</td>
          <td>{number(evidence.local_standard_errors?.[i])}</td></tr>)}
        </tbody></table></div>
      <p>Plateau G∞: {number(evidence.plateau_mpa)} MPa ({evidence.plateau_mode}); local SE: {number(evidence.plateau_local_se_mpa)} MPa.</p>
      <details><summary>Full covariance matrix</summary><div style={{overflowX:"auto"}}><table className="results"><thead><tr><th>Parameter</th>{evidence.covariance_parameter_names?.map((name:string)=><th key={name}>{name}</th>)}</tr></thead>
        <tbody>{evidence.covariance?.map((row:any[],i:number)=><tr key={i}><td>{evidence.covariance_parameter_names[i]}</td>{row.map((v,j)=><td key={j}>{number(v)}</td>)}</tr>)}</tbody></table></div></details>
      {evidence.optimizer&&<>
        <h3>{modelLabel(run.model)} optimizer alternatives</h3>
        <p>Best start: #{evidence.optimizer.best_start}; near-best starts: {evidence.optimizer.near_best_starts}. Fast / slow time spread: {evidence.optimizer.near_best_tau_spread_percent?.map((v:any)=>number(v)+"%").join(" / ")}.</p>
        <details><summary>Inspect all starting guesses</summary><div style={{overflowX:"auto"}}><table className="results"><thead><tr><th>Start</th><th>Status</th><th>Initial parameters</th><th>RSS</th><th>Optimized parameters</th></tr></thead><tbody>
          {evidence.optimizer.trials?.map((t:any)=><tr key={t.start}><td>{t.start}{t.start===evidence.optimizer.best_start?" (best)":""}</td><td>{t.success?"Converged":t.error||"Failed"}</td><td>{t.initial_parameters?.map((v:any)=>number(v)).join(", ")}</td><td>{number(t.rss)}</td><td>{t.parameters?.map((v:any)=>number(v)).join(", ")||"—"}</td></tr>)}
        </tbody></table></div></details>
        {run.model==="Two-Maxwell (Prony)"&&<>
        <h3>Controlled time-window sensitivity</h3>
        <p className="hint">Compare the pinned primary fit with all retained observations and the first 80% and 60% of its time span. Reference modulus, loading origin, exclusions and plateau policy remain fixed. The check does not change the analysis or kinetics.</p>
        <div className="controls"><button className="primary" disabled={busy||loadedRun!==selected} onClick={check}>{busy?"Running sensitivity checks…":"Run sensitivity checks"}</button>
          {loadedRun===selected&&reviews.length>0&&<label className="field">Saved reviews
            <select value={reviewId} disabled={busy} onChange={e=>setReviewId(e.target.value)}>{reviews.map(r=><option value={r.id} key={r.id}>{new Date(r.created_at).toLocaleString()}</option>)}</select>
          </label>}
        </div>
        {review&&<><p className="hint">{review.method}</p><div style={{overflowX:"auto"}}><table className="results"><thead>
          <tr><th>Scenario</th><th>Points</th><th>τ fast (s)</th><th>τ slow (s)</th><th>Fast change</th><th>Slow change</th><th>Review</th></tr></thead>
          <tbody>{review.rows.map((r:any)=><tr key={r.Scenario}><td>{r.Scenario}</td><td>{r.Points}</td><td>{number(r["Tau fast (s)"])}</td><td>{number(r["Tau slow (s)"])}</td>
            <td>{r["Fast change (%)"]!=null?number(r["Fast change (%)"])+"%":"—"}</td><td>{r["Slow change (%)"]!=null?number(r["Slow change (%)"])+"%":"—"}</td>
            <td className={r["Above 20% review threshold"]?"warning":""}>{r.Status==="Fitted"?(r["Above 20% review threshold"]?"Above 20% review threshold":"Inspect results"):r["Review notes"]}</td></tr>)}</tbody></table></div></>}
        </>}
      </>}
      <p className="hint">{evidence.limitations}</p>
      <button className="subtle" onClick={()=>downloadJson({run,review:review||null},"vitrifit-fit-reliability-"+run.id+".json")}>Download evidence JSON</button>
    </>}
  </section>;
}
