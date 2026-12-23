import {useTimeAxis} from "./useTimeAxis";
import {useEffect, useState} from "react";
import Plot from "react-plotly.js";
import type {Data} from "plotly.js";
import {api, errorMessage} from "./api";
import {ExploratoryChoice,UnqualifiedNote,unqualifiedReason} from "./Qualification";

type Run = {id:string; curve_id:string; sample_id:string; sample_name:string; project_name:string;
  temperature_c:number; model:string; tau_definition:string; is_current:boolean;
  original_filename:string; source_curve_id:string; results:{tau_s?:number; flags?:string[]; flag_codes?:string[]}};
type Summary = {id:string; name:string; kind:"tts"|"spectrum"; created_at:string};
type Source = {run_id:string; curve_id:string; revision_id:string; temperature_c:number;
  sample_name:string; project_name:string; original_filename:string; source_curve_id:string;
  retained_points:number; reference_modulus_mpa:number; reference_time_s:number;
  fit_flags:string[]; row_identity?:string; tau_s?:number; model:string; tau_definition:string; unqualified_reason?:string|null};
type TTSCurve = {run_id:string; temperature_c:number; shift_factor:number; log10_shift_factor:number;
  time_s:number[]; shifted_time_s:number[]; modulus:number[]; retained_row_indices:number[]};
type Pair = {run_a:string; run_b:string; overlap_decades:number; grid_points:number;
  supported_fraction:number; relative_rmse:number|null; rmse:number|null};
type Base = {sources:Source[]; limitations:string[]};
type TTS = Base & {schema:"v2-tts-1"; settings:{normalization:string; reference_run_id:string; reference_temperature_c:number;
  reference_tau_s:number; shift_method:string; overlap_method:string};
  curves:TTSCurve[]; overlaps:Pair[]};
type Spectrum = Base & {schema:"v2-spectrum-1"; settings:{alpha:number;modes:number;subtract_tail:boolean;solver?:string};
  tail_provenance?:{status:"disabled"|"ignored_above_90_percent"|"applied_heuristic"; point_count:number;
    measured_fraction_of_first:number; applied_fraction_of_first:number; heuristic_limit_fraction:number; slow_modal_weight_fraction:number|null};
  solver_diagnostics?:{solver:string;relative_kkt_violation:number;kkt_tolerance:number;objective_normalized:number};
  tau_s:number[]; modal_weights_mpa:number[]; within_observed_time_window:boolean[];
  time_s:number[]; observed_mpa:number[]; reconstructed_mpa:number[]; residual_mpa:number[];
  retained_row_indices:number[]; estimated_plateau_mpa:number; relative_rmse:number;
  total_modal_weight_mpa:number; weighted_geometric_tau_s:number|null};
// Sessions saved before row identities were recorded stay unchanged and are labelled.
const ROWS:Record<string,string>={
  workbook_row:"Row indices are zero-based workbook rows. Excluded rows count as gaps.",
  imported_curve_position:"Row indices are zero-based positions in the imported curve. File line numbers were not recorded.",
  unverified_position:"Original rows were not recorded. Indices are positions among stored rows, so earlier exclusions cannot be detected as gaps.",
  not_recorded:"This historical session did not record row identities. Exclusions made in a workbook may be missing as gaps, so overlap can be overstated. Save a new analysis to check.",
};
function RowIdentity({sources}:{sources:Source[]}) {
  return <>{[...new Set(sources.map(s=>s.row_identity??"not_recorded"))].map(k=>
    <p key={k} className={k==="workbook_row"||k==="imported_curve_position"?"hint":"warning"}>{ROWS[k]??k}</p>)}</>;
}
type Session = Summary & {stale_run_ids:string[];report:TTS|Spectrum};

const colors=["#285bb1","#c05b32","#16816c","#8453a3","#c18b20","#397f9d","#9a475d"];
const fmt=(n:number|null|undefined)=>typeof n==="number"&&Number.isFinite(n)?n.toPrecision(4):"—";
const pct=(n:number|null)=>n===null?"—":fmt(100*n)+"%";
const label=(r:Run)=>r.temperature_c+" °C · "+r.model+" · "+r.source_curve_id+" · "+r.original_filename+" · τ "+fmt(r.results.tau_s)+" s · "+r.id.slice(0,8)+(r.is_current?"":" (historical)");

function plot(data:Data[],x:string,y:string,log=true) {
  return <Plot data={data} layout={{autosize:true,height:340,
    margin:{l:80,r:20,t:32,b:65},font:{family:"Arial, sans-serif",size:12},
    xaxis:{title:{text:x},type:log?"log":"linear",gridcolor:"#e8eef5"},
    yaxis:{title:{text:y},gridcolor:"#e8eef5"},legend:{orientation:"h",y:1.14}}}
    config={{displaylogo:false,responsive:true}} style={{width:"100%"}} useResizeHandler/>;
}

function TTSResult({r}:{r:TTS}) {
  const clock=useTimeAxis();
  const [shifted,setShifted]=useState(true);
  const points = r.curves.map((c,i)=>{
    const src=r.sources.find(s=>s.run_id===c.run_id)!;
    return {x:clock.values(shifted?c.shifted_time_s:c.time_s),y:c.modulus,type:"scattergl",mode:"markers",
      name:c.temperature_c+" °C · "+src.source_curve_id+" · "+c.run_id.slice(0,6),
      marker:{color:colors[i%colors.length],size:4}} as Data;
  });
  const y=r.settings.normalization==="absolute"?"Modulus (MPa)":"G(t) / first retained G";
  const zero=r.curves.some(c=>c.time_s.includes(0));
  const name=(id:string)=>{const s=r.sources.find(v=>v.run_id===id);return s?s.temperature_c+" °C · "+s.source_curve_id+" · "+id.slice(0,6):id;};
  return <>
    <UnqualifiedNote show={r.sources.some(s=>s.unqualified_reason||s.model==="Dual_KWW")}/>
    <div className="stats"><div><strong>{r.settings.reference_temperature_c} °C</strong><small>Reference temperature</small></div>
      <div><strong>{fmt(r.settings.reference_tau_s)} s</strong><small>Reference fitted τ</small></div>
      <div><strong>{r.curves.length}</strong><small>Individual retained curves</small></div></div>
    <div className="controls"><button className={shifted?"primary":"subtle"} onClick={()=>setShifted(true)}>Shifted master curve candidate</button>
      <button className={!shifted?"primary":"subtle"} onClick={()=>setShifted(false)}>Unshifted observations</button></div>
    {zero&&<p className="hint">Linear time axis preserves measured zero-time observations.</p>}
    {clock.selector}
    {plot(points,clock.label(shifted?"Reduced time t / aT":"Elapsed time"),y,!zero)}
    <h3>Temperature shift factors</h3>
    {plot([{x:r.curves.map(c=>c.temperature_c),y:r.curves.map(c=>c.log10_shift_factor),
      type:"scatter",mode:"markers",name:"Individual shifts",marker:{size:9,color:"#285bb1"},
      text:r.curves.map(c=>name(c.run_id))}],"Temperature (°C)","log₁₀(aT)",false)}
    <div style={{overflowX:"auto"}}><table className="results"><thead><tr><th>Source</th><th>τ (s)</th><th>aT</th><th>log₁₀(aT)</th><th>Points</th></tr></thead>
      <tbody>{r.curves.map(c=>{const s=r.sources.find(s=>s.run_id===c.run_id)!;return <tr key={c.run_id}><td>{name(c.run_id)}{c.run_id===r.settings.reference_run_id?" (ref)":""}</td>
        <td>{fmt(s.tau_s)}</td><td>{fmt(c.shift_factor)}</td><td>{fmt(c.log10_shift_factor)}</td><td>{s.retained_points}</td></tr>;})}</tbody></table></div>
    <p className="hint">{r.settings.shift_method}</p>
    <h3>Pairwise overlap diagnostics</h3>
    <p className="hint">{r.settings.overlap_method}. Span is the shared positive-time envelope; supported fraction accounts for gaps in retained raw rows. No fixed pass/fail threshold is assumed.</p>
    <div style={{maxHeight:360,overflow:"auto"}}><table className="results"><thead><tr><th>Curve A</th><th>Curve B</th><th>Span (decades)</th><th>Supported grid</th><th>RMSE ({r.settings.normalization==="absolute"?"MPa":"normalized"})</th><th>Relative RMSE</th></tr></thead>
      <tbody>{r.overlaps.map(p=><tr key={p.run_a+":"+p.run_b}><td>{name(p.run_a)}</td><td>{name(p.run_b)}</td><td>{fmt(p.overlap_decades)}</td><td>{p.grid_points} / 128 ({pct(p.supported_fraction)})</td>
        <td>{fmt(p.rmse)}</td><td className={p.relative_rmse===null?"warning":""}>{p.relative_rmse===null?"Insufficient support":pct(p.relative_rmse)}</td></tr>)}</tbody></table></div>
  </>;
}
function SpectrumResult({r}:{r:Spectrum}) {
  const clock=useTimeAxis();
  return <>
    <div className="stats"><div><strong>{pct(r.relative_rmse)}</strong><small>RMSE / first observed modulus</small></div>
      <div><strong>{fmt(r.weighted_geometric_tau_s)} s</strong><small>Modal-weighted geometric τ</small></div>
      <div><strong>{fmt(r.estimated_plateau_mpa)} MPa</strong><small>Applied heuristic tail offset</small></div></div>
    <p className="hint">α = {r.settings.alpha}; {r.settings.modes} bins; tail subtraction: {r.settings.subtract_tail?"heuristic enabled":"off"}.</p>
    {r.tail_provenance?<div>
      <p className="hint">Mean of the last {r.tail_provenance.point_count} retained points: {pct(r.tail_provenance.measured_fraction_of_first)} of first measured modulus. Applied offset: {pct(r.tail_provenance.applied_fraction_of_first)}.</p>
      <p className={r.tail_provenance.status==="ignored_above_90_percent"?"warning":"hint"}>{r.tail_provenance.status==="ignored_above_90_percent"?"Strong residual modulus: the requested tail heuristic was ignored because the measured tail exceeds 90% of the first modulus. Slow decaying modes may be representing a persistent plateau.":r.tail_provenance.status==="disabled"?"Tail subtraction disabled; zero offset is a modeling choice.":"Tail heuristic applied; the measured tail is not necessarily an equilibrium plateau."}</p>
      <p className="hint">Modal weight at τ beyond the last observed time: {pct(r.tail_provenance.slow_modal_weight_fraction)} (not viscosity fraction).</p>
    </div>:<p className="hint">Historical session: tail decision diagnostics were not recorded. Create a new spectrum for these diagnostics.</p>}
    <p className="warning">A zero applied offset does not establish complete relaxation or finite zero-shear viscosity. Do not infer Tv from this spectrum.</p>
    {r.solver_diagnostics?<p className="hint">Solver: augmented nonnegative least squares · relative numerical optimality violation {fmt(r.solver_diagnostics.relative_kkt_violation)} (limit {fmt(r.solver_diagnostics.kkt_tolerance)}). This checks optimization, not physical model validity.</p>:<p className="hint">Historical saved spectrum (legacy solver; numerical optimality diagnostics were not recorded). Reopen without recalculating, or save a new analysis to compare.</p>}
    <h3>Discrete relaxation spectrum</h3>
    {clock.selector}
    {plot([{x:clock.values(r.tau_s),y:r.modal_weights_mpa,type:"bar",name:"Modal weights",
      marker:{color:r.within_observed_time_window.map(v=>v?"#285bb1":"#c5cdd9")}}],clock.label("Relaxation time τ"),"Modal weight (MPa)")}
    <p className="hint">Grey bins are outside the measured positive-time window. These are discrete weights, not a continuous spectral density.</p>
    <h3>Measured modulus and reconstructed response</h3>
    {plot([{x:clock.values(r.time_s),y:r.observed_mpa,type:"scattergl",mode:"markers",name:"Retained measured",marker:{size:4,color:"#285bb1"}},
      {x:clock.values(r.time_s),y:r.reconstructed_mpa,type:"scattergl",mode:"markers",name:"Reconstructed",marker:{size:4,color:"#c05b32"}}],
      clock.label("Elapsed time"),"Modulus (MPa)",!r.time_s.includes(0))}
    <h3>Reconstruction residuals</h3>
    {plot([{x:clock.values(r.time_s),y:r.residual_mpa,type:"scattergl",mode:"markers",name:"Observed − reconstructed",marker:{size:4,color:"#285bb1"}}],
      clock.label("Elapsed time"),"Residual (MPa)",!r.time_s.includes(0))}
  </>;
}

export default function AdvancedRelaxation({runs}:{runs:Run[]}) {
  const [kind,setKind]=useState<"tts"|"spectrum">("tts");
  const [name,setName]=useState("");
  const [sample,setSample]=useState("");
  const [selected,setSelected]=useState<string[]>([]);
  const [exploratory,setExploratory]=useState<string[]>([]);
  const [reference,setReference]=useState("");
  const [normalization,setNormalization]=useState("observed");
  const [modes,setModes]=useState(50);
  const [alpha,setAlpha]=useState(.1);
  const [tail,setTail]=useState(false);
  const [sessions,setSessions]=useState<Summary[]>([]);
  const [session,setSession]=useState<Session|null>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  useEffect(()=>{let live=true;api<Summary[]>("/advanced-relaxation").then(r=>{if(live)setSessions(r);}).catch(e=>{if(live)setError(errorMessage(e));});return()=>{live=false;};},[]);
  const samples=Array.from(new Map(runs.map(r=>[r.sample_id,r])).values());
  const available=runs.filter(r=>r.sample_id===sample);
  function changeKind(value:"tts"|"spectrum"){
    setKind(value);setSelected([]);setReference("");setError("");
  }
  async function create(){
    setBusy(true);setError("");
    try{
      const body=kind==="tts"?{name,run_ids:selected,reference_run_id:reference,normalization,exploratory_run_ids:exploratory.filter(id=>selected.includes(id))}:
        {name,run_id:selected[0],modes,alpha,subtract_tail:tail};
      const result=await api<Session>("/advanced-relaxation/"+kind,"POST",body);
      setSession(result);setSessions(old=>[result,...old]);setName("");
    }catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  async function load(id:string){
    if(!id){setSession(null);return;}
    setError("");setBusy(true);
    try{setSession(await api<Session>("/advanced-relaxation/"+encodeURIComponent(id)));}
    catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  function choose(id:string,checked:boolean){
    setSelected(old=>checked?[...old,id]:old.filter(v=>v!==id));
    if(!checked&&reference===id)setReference("");
  }
  const selectedRuns=runs.filter(r=>selected.includes(r.id));
  const ready=name.trim()&&(kind==="tts"?selectedRuns.length>=2&&selectedRuns.length<=40&&selected.includes(reference)
    &&new Set(selectedRuns.map(r=>r.temperature_c)).size>=2&&new Set(selectedRuns.map(r=>r.curve_id)).size===selectedRuns.length
    &&new Set(selectedRuns.map(r=>r.tau_definition)).size===1: selectedRuns.length===1&&Number.isInteger(modes)&&modes>=10&&modes<=100&&alpha>=1e-6&&alpha<=100);
  function download(){
    if(!session)return;
    const url=URL.createObjectURL(new Blob([JSON.stringify(session,null,2)],{type:"application/json"}));
    const a=document.createElement("a");a.href=url;a.download="vitrifit-"+session.kind+"-"+session.id+".json";a.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  return <div className="profile-stack">
    <section className="card">
      <div className="card-head"><h2>Advanced relaxation analysis</h2><span className="tag">Pinned measurements</span></div>
      <p className="muted">Build a TTS candidate from compatible saved fits, or invert measured relaxation data into discrete nonnegative modal weights. New sessions never alter fits or trimming.</p>
      <div className="controls">
        <button className={kind==="tts"?"primary":"subtle"} disabled={busy} onClick={()=>changeKind("tts")}>Time–temperature superposition</button>
        <button className={kind==="spectrum"?"primary":"subtle"} disabled={busy} onClick={()=>changeKind("spectrum")}>Relaxation spectrum</button>
      </div>
      <div className="controls"><label className="field">Sample<select value={sample} disabled={busy} onChange={e=>{setSample(e.target.value);setSelected([]);setReference("");}}>
        <option value="">Choose a sample</option>{samples.map(r=><option key={r.sample_id} value={r.sample_id}>{r.project_name} · {r.sample_name}</option>)}</select></label>
        <label className="field">Session name<input value={name} maxLength={200} disabled={busy} placeholder="e.g. 120 °C reference" onChange={e=>setName(e.target.value)}/></label></div>
      {!runs.length&&<p className="hint">Save fits in Analysis to select pinned measurements here.</p>}
      {kind==="tts"?<>
        <p className="hint">Select one fit per measured curve, one sample, ≥2 distinct temperatures, and the same model, component and plateau policy. Replicates are retained. Historical fits use their original masks. Maximum 100,000 retained points across a new TTS session; no automatic downsampling.</p>
        <div style={{maxHeight:260,overflow:"auto"}}>{available.map(r=><label className="profile-analysis-row" key={r.id} style={{padding:"9px",fontSize:12}}>
          <input type="checkbox" checked={selected.includes(r.id)} disabled={busy||(!selected.includes(r.id)&&selected.length>=40)} onChange={e=>choose(r.id,e.target.checked)}/>{label(r)}</label>)}</div>
        <ExploratoryChoice disabled={busy} chosen={exploratory} onChange={setExploratory}
          items={selectedRuns.map(r=>({id:r.id,label:label(r),reason:unqualifiedReason(r.model,r.results)}))}/>
        <div className="controls"><label className="field">Reference fit<select value={reference} disabled={busy} onChange={e=>setReference(e.target.value)}>
          <option value="">Choose reference</option>{selectedRuns.map(r=><option key={r.id} value={r.id}>{label(r)}</option>)}</select></label>
          <label className="field">Modulus axis<select value={normalization} disabled={busy} onChange={e=>setNormalization(e.target.value)}>
            <option value="observed">G / first retained G</option><option value="absolute">Absolute modulus (MPa)</option></select></label></div>
        <p className="hint">Horizontal shifts are computed from the saved fitted τ ratio; no overlap-driven optimization or vertical fit is performed.</p>
      </>:<>
        <label className="field">Pinned measurement<select value={selected[0]||""} disabled={busy} onChange={e=>setSelected(e.target.value?[e.target.value]:[])}>
          <option value="">Choose a saved fit as the revision anchor</option>{available.map(r=><option value={r.id} key={r.id}>{label(r)}</option>)}</select></label>
        <div className="controls"><label className="field">Time bins<input type="number" min={10} max={100} step={1} value={modes} disabled={busy} onChange={e=>setModes(Number(e.target.value))}/></label>
          <label className="field">Ridge regularization α<input type="number" min={1e-6} max={100} step="any" value={alpha} disabled={busy} onChange={e=>setAlpha(Number(e.target.value))}/></label>
          <label className="figure-check"><input type="checkbox" checked={tail} disabled={busy} onChange={e=>setTail(e.target.checked)}/>Estimate tail offset (heuristic)</label></div>
        <p className="hint">Uses absolute measured modulus at the selected revision, not the nonlinear fit. Create separate saved sessions to inspect sensitivity to α or tail subtraction. Compare α only with comparable sampling density and grid.</p>
      </>}
      <button className="primary" disabled={!ready||busy} onClick={create}>{busy?"Working…":"Compute and save session"}</button>
      {error&&<p className="warning" role="alert">{error}</p>}
    </section>
    <section className="card">
      <div className="card-head"><h2>Saved advanced analyses</h2><span className="tag">{sessions.length} sessions</span></div>
      <label className="field">Open a saved result<select value={session?.id||""} disabled={busy} onChange={e=>load(e.target.value)}>
        <option value="">Choose a session</option>{sessions.map(s=><option key={s.id} value={s.id}>{s.kind.toUpperCase()} · {s.name} · {new Date(s.created_at).toLocaleString()}</option>)}</select></label>
      {session&&<>
        <h3>{session.name}</h3>
        {session.stale_run_ids.length>0&&<p className="warning">{session.stale_run_ids.length} source revisions are historical. This saved result still uses the original pinned measurements.</p>}
        <p className="hint">{session.report.sources[0].project_name} · {session.report.sources[0].sample_name} · {session.report.schema}</p>
        {session.report.schema==="v2-tts-1"?<TTSResult key={session.id} r={session.report}/>:<SpectrumResult key={session.id} r={session.report}/>}
        <details><summary>Source revision and fit warnings</summary>
          {session.report.sources.map(s=><p key={s.run_id} className="hint" style={{overflowWrap:"anywhere"}}>{s.temperature_c} °C · {s.original_filename} · {s.source_curve_id} · {s.retained_points} retained points<br/>Run {s.run_id} · revision {s.revision_id}<br/>Fit warnings: {s.fit_flags.join("; ")||"None recorded"}</p>)}</details>
        <RowIdentity sources={session.report.sources}/>
        <ul className="hint">{session.report.limitations.map(v=><li key={v}>{v}</li>)}</ul>
        <div className="controls"><button className="subtle" onClick={download}>Download full JSON</button>
          <a href={"/api/advanced-relaxation/"+session.id+"/csv?section=points"} download>Measured points CSV</a>
          <a href={"/api/advanced-relaxation/"+session.id+"/csv?section="+(session.kind==="tts"?"overlap":"weights")} download>{session.kind==="tts"?"Overlap CSV":"Modal weights CSV"}</a>
          {session.kind==="spectrum"&&<a href={"/api/advanced-relaxation/"+session.id+"/csv?section=diagnostics"} download>Tail diagnostics CSV</a>}</div>
      </>}
    </section>
  </div>;
}
