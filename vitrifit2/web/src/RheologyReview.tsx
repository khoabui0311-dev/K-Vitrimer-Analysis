import StatusLabel from "./StatusLabel";
import {useState, type ReactNode} from "react";
import {api} from "./api";
import {fmt} from "./relaxationSeries";
import {download} from "./RelaxationResults";
import type {ContractDataset} from "./workbookModel";
import {unitProblem, type RheologyCompatibility, type RheologyConfig, type RheologyRun, type RheologySummary, type UnitEvidence} from "./rheologyTypes";

type Input={dataset:ContractDataset; config:RheologyConfig; title:string};
export type Entry={report:RheologyRun; input?:Input; requestId?:string};
const names:Record<string,string>={
  departure_detected:"Departure detected",
  no_departure_in_measured_range:"No departure in measured range",
  indeterminate:"Indeterminate",
  verified_oscillatory_lvr:"Verified oscillatory LVR",
  outside_measured_lvr:"Outside measured LVR",
  not_directly_verified:"Not directly verified"
};
const value=(n:number|null|undefined,u:string)=>n==null?"—":fmt(n,6)+" "+u;
const temperature=(n:number|null)=>n==null?"Temperature unknown":value(n,"°C");
const label=(s:string)=>names[s]??s.replaceAll("_"," ");

function Rows({headers,total,row}:{headers:string[]; total:number; row:(i:number)=>ReactNode[]}) {
  const [offset,setOffset]=useState(0);
  const end=Math.min(offset+100,total);
  return <>
    <div className="sr-scroll">
      <table className="results">
        <thead><tr>{headers.map(h=><th key={h}>{h}</th>)}</tr></thead>
        <tbody>{Array.from({length:end-offset},(_,i)=><tr key={offset+i}>
          {row(offset+i).map((cell,j)=><td key={headers[j]}>{cell}</td>)}
        </tr>)}</tbody>
      </table>
    </div>
    {total>100&&<div className="sr-line">
      <button className="subtle" disabled={offset===0} onClick={()=>setOffset(offset-100)}>Previous</button>
      {offset+1}–{end} of {total}
      <button className="subtle" disabled={end===total} onClick={()=>setOffset(end)}>Next</button>
    </div>}
  </>;
}

export function UnitNote({evidence,label=""}:{evidence?:UnitEvidence; label?:string}) {
  return evidence?<p className={evidence.status==="stated"||evidence.status==="declared"?"hint":"sr-warn"}
    role={unitProblem(evidence)?"alert":undefined}>{label&&label+": "}{evidence.message}</p>:null;
}

export function RheologyReview({report,adjust,save,sampleId}:{
  report:RheologyRun; adjust:()=>void; save:()=>void; sampleId:string;
}) {
  const {results:r,config:c}=report, cond=c.conditions;
  const amplitude=c.method==="amplitude_sweep";
  const metric=(title:string,v:string)=><div className="th-value"><span>{title}</span><b>{v}</b></div>;
  return <div className="th-panel">
    <h3>{report.id?"Saved revision · "+report.id.slice(0,8):"Sweep result"} <StatusLabel status={report.id?"current":"draft"}/></h3>
    <strong>{[report.sample_name,report.title].filter(Boolean).join(" · ")}</strong>
    <p>{temperature(cond.temperature_c)}
      {amplitude && cond.frequency_hz!=null&&" · "+value(cond.frequency_hz,"Hz")}
      {!amplitude && cond.strain_percent!=null&&" · "+value(cond.strain_percent,"% strain")}</p>
    <p className="hint">{r.source_rows.length} observations · rows {c.first_row}–{c.last_row} · {c.excluded_rows.length} excluded</p>
    <UnitNote evidence={report.unit_evidence}/>
    {amplitude?<><h3>Oscillatory LVR screening</h3>
      <strong className={r.status==="indeterminate"?"sr-warn":"sr-meta"}>{label(r.status??"indeterminate")}</strong>
      {metric("Reference G′",value(r.plateau_modulus_pa,"Pa"))}
      {metric("Plateau CV",fmt(r.plateau_cv))}
      {r.reference_trend && <>
        {metric("Reference slope",value(r.reference_trend.parameters.slope,r.reference_trend.slope_unit))}
        {metric("Slope SE",value(r.reference_trend.parameters.slope_se,r.reference_trend.slope_unit))}
        <p className="hint">Unweighted linear fit, for inspection only. The LVR screen uses median G′.
          {" "}{r.reference_trend.warnings.join(" ")}</p>
      </>}
      {metric("Last in range",value(r.highest_measured_in_range_amplitude,r.x_unit))}
      {metric("First departure",value(r.first_departure_amplitude,r.x_unit))}
      <p className="hint">Departure threshold {fmt(c.departure_fraction*100)}% · maximum CV {fmt(c.max_plateau_cv)}
        {!!r.plateau_source_rows?.length&&" · reference rows "+r.plateau_source_rows.join(", ")}</p>
      <p>Oscillatory screening alone cannot establish step-strain linearity.</p>
    </>:<>
      <h3>G′–G″ crossovers</h3>
      {r.crossovers?.length?<Rows headers={["Kind","Rows","Hz","rad/s"]} total={r.crossovers.length} row={i=>{
        const item=r.crossovers![i];
        return [item.kind,item.source_rows.join("–"),fmt(item.frequency_hz,6),fmt(item.angular_frequency_rad_s,6)];
      }}/>:<p>No crossover in the observed intervals.</p>}
      {!!r.masked_brackets?.length&&<p className="sr-warn">Gaps prevented interpolation across {r.masked_brackets.length} brackets.</p>}
    </>}
    {c.quality_flags.length>0&&<p className="sr-warn">{c.quality_flags.join(" · ")}</p>}
    {r.warning&&<p className="sr-warn">{r.warning}</p>}
    <details><summary>Source, conditions and selection</summary>
      <pre>{JSON.stringify({dataset:report.dataset_id,workbook:report.workbook_id,source_sha256:report.source_sha256,
        dataset_sha256:report.dataset_sha256,selection_sha256:report.selection_sha256,unit_evidence:report.unit_evidence,
        engine:report.engine,result_digest:report.digest,config:c},null,2)}</pre>
    </details>
    <div className="sr-line">
      <button className="subtle" onClick={adjust}>Adjust analysis</button>
      <button className="link-button" onClick={()=>download(new Blob([JSON.stringify(report,null,2)],
        {type:"application/json"}),"rheology-result.json")}>Result JSON</button>
    </div>
    {!report.id&&<button className="primary" onClick={save}>{sampleId?"Save revision":"Choose library destination"}</button>}
  </div>;
}

export function Observations({report}:{report:RheologyRun}) {
  const r=report.results;
  return <details>
    <summary>Canonical observations ({r.source_rows.length})</summary>
    <Rows total={r.source_rows.length}
      headers={["Row",r.x_unit==="rad/s"?"ω (rad/s)":"Amplitude ("+r.x_unit+")","G′ (Pa)","G″ (Pa)","tan δ","|G*| (Pa)",
        ...(r.complex_viscosity_pa_s?["|η*| (Pa·s)"]:[])]}
      row={i=>[r.source_rows[i],fmt(r.x[i],7),fmt(r.storage_modulus_pa[i],7),fmt(r.loss_modulus_pa[i],7),
        fmt(r.tan_delta[i],7),fmt(r.complex_modulus_pa[i],7),...(r.complex_viscosity_pa_s?[fmt(r.complex_viscosity_pa_s[i],7)]:[])]}/>
  </details>;
}

export function Compatibility({entry,pins,saved,run}:{
  entry:Entry; pins:Entry[]; saved:RheologySummary[]; run:(task:()=>Promise<void>)=>Promise<void>;
}) {
  const [chosen,select]=useState("");
  const [result,show]=useState<RheologyCompatibility|null>(null);
  const choices=new Map<string,{name:string; source:{id:string}|Input}>();
  for (const {report:r,input} of pins) {
    if(r.config.method!=="amplitude_sweep") continue;
    const source=r.id?{id:r.id}:input;
    const key=r.id??r.digest;
    if(source) choices.set(key,{name:[r.sample_name||"Quick Analysis",r.title,
      temperature(r.config.conditions.temperature_c),value(r.config.conditions.frequency_hz,"Hz"),key.slice(0,8)].join(" · "),source});
  }
  for(const s of saved) {
    if(s.method==="amplitude_sweep" && !choices.has(s.id)) choices.set(s.id,{
      name:[s.sample_name,s.title,temperature(s.temperature_c),s.id.slice(0,8)].join(" · "),source:{id:s.id}});
  }
  const choice=choices.get(chosen);
  function check() {
    show(null);
    const frequency=entry.report.id?{id:entry.report.id}:entry.input;
    if (!choice || !frequency) return;
    void run(async()=>{
      show(await api<RheologyCompatibility>("/v2/numeric/rheology/compatibility","POST",{frequency,amplitude:choice.source}));
    });
  }
  return <section className="th-compare">
    <h3>Oscillatory LVR by frequency</h3>
    <p className="hint">Check each observed frequency using a pinned amplitude sweep or saved revision. Intermediate temperatures require their own evidence.</p>
    <div className="sr-controls">
      <label className="field">Amplitude evidence
        <select value={choice?chosen:""} onChange={e=>{select(e.target.value);show(null);}}>
          <option value="">Select a sweep…</option>
          {[...choices].map(([key,{name}])=><option key={key} value={key}>{name}</option>)}
        </select>
      </label>
      <button className="subtle" disabled={!choice} onClick={check}>Check compatibility</button>
    </div>
    {result&&choice?<><p className={result.whole_frequency_sweep_verified?"sr-meta":"sr-warn"}>
      {result.whole_frequency_sweep_verified?"All measured frequencies verified for oscillatory shear.":"Whole sweep not directly verified."}</p>
      <UnitNote label="Frequency sweep" evidence={result.unit_evidence.frequency}/>
      <UnitNote label="Amplitude sweep" evidence={result.unit_evidence.amplitude}/>
      <Rows headers={["Row","Hz","Status","Reason"]} total={result.rows.length} row={i=>{
        const row=result.rows[i];
        return [row.source_row,fmt(row.frequency_hz,6),label(row.status),row.reason];
      }}/>
      <p className="hint">{result.warning}</p>
    </>:<p className="hint">No active verification. Oscillatory evidence cannot verify step-strain relaxation.</p>}
  </section>;
}
