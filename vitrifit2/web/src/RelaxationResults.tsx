import {UnqualifiedNote,unqualifiedRuns} from "./Qualification";
import StatusLabel from "./StatusLabel";
import {SendToStudio,kineticTransfer} from "./figureTransfer";
import {fmt, MEANS, modelLabel, multi, REASONS, uncertaintyNote, type Fit} from "./relaxationSeries";
import {kineticTraces} from "./RelaxationKinetics";
import {KineticPlot} from "./RelaxationCharts";

export function download(blob:Blob,name:string) {
  const url=URL.createObjectURL(blob), a=document.createElement("a");
  a.href=url; a.download=name; a.click(); setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function json(data:unknown,name:string) {
  download(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}),name+".json");
}

export function FitDetail({title,fit,csv}:{title:string;fit:Fit;csv:()=>void}) {
  const {results:r,mapping:m,csv:_,...meta}=fit;
  const ev=r.reliability, diag=ev.residual_diagnostics, opt=ev.optimizer;
  return <section className="sr-detail" aria-label="Fit detail">
    <strong>{title} · {modelLabel(m.model)}</strong>
    <p>{modelLabel(m.model)} · {m.component??"characteristic"} τ · {m.plateau_mode} plateau</p>
    <table className="results"><thead><tr><th>Parameter</th><th>Estimate</th><th>Local SE</th></tr></thead>
      <tbody>{r.parameters.map((value,i)=><tr key={i}><td>{ev.covariance_parameter_names[i]}</td>
        <td>{fmt(value,7)}</td><td>{fmt(ev.local_standard_errors[i],3)}</td></tr>)}
        {multi(m.model) && <tr><td>slow fraction</td><td>{fmt(1-r.parameters[0])}</td><td>{fmt(ev.local_standard_errors[0],3)}</td></tr>}
        <tr><td>G∞ (MPa)</td><td>{fmt(ev.plateau_mpa)}</td><td>{fmt(ev.plateau_local_se_mpa,3)}</td></tr>
      </tbody>
    </table>
    <p className={ev.uncertainty?"hint":"sr-warn"}>{uncertaintyNote(ev.uncertainty)}</p>
    {ev.mode_moduli_mpa && <p>Loading moduli (MPa) · {ev.mode_moduli_mpa.map(x=>fmt(x)).join(" / ")}</p>}
    <p>Observed 1/e · {r.raw_1e.status==="observed"?fmt(r.raw_1e.tau_s)+" s from reference, crossing at "+fmt(r.raw_1e.crossing_s)+" s":r.raw_1e.status==="masked_bracket"?"Unavailable · excluded rows span the threshold":r.raw_1e.status}</p>
    <p>G(ref) {fmt(r.reference_modulus_mpa)} MPa at {fmt(r.reference_time_s)} s · RMSE {fmt(diag.rmse_normalized,3)} normalized</p>
    {multi(m.model) && <p className="hint">Fractions refer to the relaxing amplitude at loading. Fit quality alone cannot establish identifiable modes.</p>}
    <details><summary>Diagnostics and provenance</summary>
      <p>AICc {fmt(r.aicc)} · BIC {fmt(r.bic)} · lag-1 correlation {fmt(diag.lag1_correlation)}</p>
      <p>{ev.optimizer_method}{opt && " · "+opt.converged_starts+"/"+opt.attempted_starts+" converged · near-best τ spread (%) "+opt.near_best_tau_spread_percent.map(x=>fmt(x)).join(" / ")}</p>
      <p>{ev.limitations}</p>
      {Object.entries(m.conversions??{}).map(([k,c])=><p key={k}>{c.name??c.value} · {c.from} → {c.to} (×{c.factor}{c.offset?" "+c.offset:""})</p>)}
      <p>Rows {m.first_row??1}–{m.last_row??fit.mask.length} · {m.start_s}–{m.end_s} s · excluded {m.excluded_rows?.join(", ")||"none"}</p>
      <p>Workbook {fit.workbook_id}</p>
      {fit.saved && <p>Dataset {fit.dataset_id}<br/>Dataset SHA-256 {fit.dataset_sha256}<br/>Source SHA-256 {fit.source_sha256}<br/>Run {fit.run_id}<br/>Revision {fit.revision_id}</p>}
      <details><summary>Evaluated workbook rows</summary>{fit.grid.rows.join(", ")}</details>
    </details>
    {[...new Set([...r.flags,...r.warnings])].map(w=><p className="sr-warn" key={w}>{w}</p>)}
    <div className="sr-line"><button className="link-button" onClick={csv}>Fit CSV</button>
      <button className="link-button" onClick={()=>json({...meta,results:r,mapping:m},"relaxation-"+(fit.run_id??fit.workbook_id))}>Fit JSON</button></div>
  </section>;
}

type Sample = {
  fit_available:boolean; retained_temperature_range_c:number[]; n_distinct_temperatures:number; n_observations:number;
  warning?:string; Ea_kj_mol?:number; Ea_std_kj_mol?:number; Ea_ci95_kj_mol?:number[];
  slope?:number; intercept?:number; r2?:number; r2_observations?:number; r2_regression?:number;
  parameters?:{A:number;B:number;T0:number}; uncertainty_limitations?:string;
  temperature_means?:{temperature_c:number;mean_ln_tau:number;n_replicates:number}[];
};
type Reason = {run_id:string;temperature_c:number;reason:string};
export type Regression = {
  id:string; name:string; run_ids:string[]; csv:string;
  inputs:Record<string,{workbook_id:string;revision_id:string;dataset_id?:string;dataset_sha256?:string}>;
  report:{preview_id?:string; kinetic_model:string; arrhenius_policy:string|null; samples:Sample[]; warning?:string;
    tau_definition?:string; eligibility:{excluded:Reason[];warnings:Reason[];included_run_ids:string[];unqualified?:Reason[]}};
};
export function KineticResult({data,stale}:{data:Regression;stale:boolean}) {
  const {csv,...snapshot}=data;
  const r=data.report,s=r.samples[0],model=r.kinetic_model,vft=model==="VFT";
  const traces=kineticTraces(r,model);
  if(r.arrhenius_policy===MEANS && s?.temperature_means?.some(m=>m.n_replicates>1)) {
    const means=s.temperature_means;
    traces.push({type:"scatter",mode:"markers",name:"Mean ln(τ)",x:means.map(m=>1000/(m.temperature_c+273.15)),
      y:means.map(m=>m.mean_ln_tau),marker:{symbol:"diamond-open",size:12,color:"#15756f"}});
  }
  const stat=(label:string,value:string)=><div><span>{label}</span><b>{value}</b></div>;
  return <section aria-label="Kinetic result">
    <UnqualifiedNote show={unqualifiedRuns(r).length>0}/>
    {r.warning && <p className="warning">{r.warning}</p>}
    {[...r.eligibility.excluded,...r.eligibility.warnings].map(x=><p className="sr-warn" key={x.run_id+x.reason}>
      {x.temperature_c} °C · {r.eligibility.included_run_ids.includes(x.run_id)?"Check":"Excluded"} · {REASONS[x.reason]??x.reason.replaceAll("_"," ")}</p>)}
    {s && <div className="sr-pair">
      <div><KineticPlot traces={traces} title={model+" regression"}/>
        {s.fit_available && <SendToStudio capture={()=>kineticTransfer(data,traces)}/>}</div>
      <div className="sr-detail">
        <strong>{data.id?data.name+" · saved":model+" · preview"}</strong> <StatusLabel status={stale?"stale":data.id?"current":"draft"}/>{!s.fit_available&&<> <StatusLabel status="withheld"/></>}
        <p>{s.n_observations} included · {s.n_distinct_temperatures} temperatures · {s.retained_temperature_range_c.join("–")} °C</p>
        {s.fit_available && <>
          <div className="sr-stats">{vft?<>
            {stat("A",fmt(s.parameters?.A,7))}{stat("B (K)",fmt(s.parameters?.B,7))}{stat("T₀ (K)",fmt(s.parameters?.T0,7))}
          </>:<>
            {stat("Ea (kJ/mol)",fmt(s.Ea_kj_mol,7))}{stat("Ea SE (kJ/mol)",fmt(s.Ea_std_kj_mol,3))}
            {stat("Slope (K)",fmt(s.slope,7))}{stat("Intercept",fmt(s.intercept,7))}
          </>}
          {stat("Regression R²",fmt(vft?s.r2:s.r2_regression,7))}
          {!vft && stat("Observation R²",fmt(s.r2_observations,7))}</div>
          {vft?<p>ln(τ / s) = A + B / (T − T₀) · T in K. The VFT engine supplies no parameter confidence intervals.</p>:
            <p>95% CI for Ea · {s.Ea_ci95_kj_mol?s.Ea_ci95_kj_mol.map(v=>fmt(v,11)).join(" to ")+" kJ/mol":"unavailable"}</p>}
        </>}
        {s.warning && <p className="sr-warn">{s.warning}</p>}
        <p className="hint">Measured window only. Extrapolation beyond these temperatures is unverified. {s.uncertainty_limitations}</p>
        {data.id && <details><summary>Saved comparison</summary>{data.id}<br/>Analysis runs · {data.run_ids.join(", ")}</details>}
        <div className="sr-line"><button className="link-button" onClick={()=>download(new Blob([csv],{type:"text/csv"}),model+".csv")}>Kinetics CSV</button>
          <button className="link-button" onClick={()=>json(snapshot,model)}>Kinetics JSON</button></div>
      </div>
    </div>}
  </section>;
}
