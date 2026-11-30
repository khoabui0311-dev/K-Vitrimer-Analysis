import {useState} from "react";
import Plot from "react-plotly.js";
import type {Data} from "plotly.js";
import {api,apiBlob,errorMessage} from "./api";

type Sample={sample_id:string;sample_name:string;project_name:string;parent_temperatures_c:number[];parent_temperature_range_c:number[]|null};
type Catalog={comparison_name:string;samples:Sample[];thresholds:{id:string;label:string;fraction:number}[]};
type Draft={min_c:string;max_c:string};
type Request={sample_id:string;threshold:string;windows:{min_c:number;max_c:number}[];confirmed_comparable:boolean};
type Source={run_id:string;revision_id:string;temperature_c:number;x_1000_per_k:number;parent_excluded:boolean;
  original_filename:string;reference_time_s:number|null;reference_modulus_mpa:number|null;retained_duration_s:number|null;
  internal_mask_gaps:number|null;ln_interval:number|null;
  observed:{status:string;reason:string|null;elapsed_interval_s:number|null;crossing_time_s:number|null;
    bracket_raw_indices:number[]|null;bracket_time_s:number[]|null;bracket_modulus_mpa:number[]|null}};
type WindowResult={window_index:number;min_c:number;max_c:number;status:string;n_observations:number;n_distinct_temperatures:number;
  retained_temperature_range_c:number[]|null;reference_time_range_s:number[]|null;Ea_kj_mol:number|null;Ea_ci95_kj_mol:number[]|null;
  r2_temperature_means:number|null;r2_observations:number|null;warnings:string[];
  membership:{run_id:string;revision_id:string;included:boolean;reason:string|null}[];
  temperature_means:{temperature_c:number;x_1000_per_k:number;mean_ln_interval:number;n_replicates:number}[];
  fitted_curve:{x_1000_per_k:number[];ln_interval:number[];extrapolated:boolean}|null};
type Report={comparison_name:string;sample_name:string;project_name:string;threshold_label:string;threshold_fraction:number;quantity:string;
  sources:Source[];windows:WindowResult[];overlaps:{window_indices:number[];n_shared_runs:number;shared_run_ids:string[]}[];limitations:string[]};
const colors=["#0072B2","#D55E00","#009E73","#CC79A7","#E69F00","#56B4E9"];
const fmt=(v:number|null|undefined)=>typeof v==="number"&&Number.isFinite(v)?Number(v.toPrecision(6)).toString():"—";
const range=(r:number[]|null)=>r?r.map(fmt).join(" – "):"—";
const fresh=():Draft=>({min_c:"",max_c:""});
const label=(s:string)=>s.replaceAll("_"," ");
function download(blob:Blob,name:string){
  const url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download=name;a.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function number(s:string){
  if(!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(s.trim())||!Number.isFinite(Number(s)))
    throw new Error("Enter a finite temperature for every bound");
  return Number(s);
}
function RawPlot({report}:{report:Report}){
  const source=report.sources.filter(s=>s.ln_interval!==null);
  const traces:Data[]=[{type:"scatter",mode:"markers",name:"Observed bracketed intervals (parent range)",
    x:source.map(s=>s.x_1000_per_k),y:source.map(s=>s.ln_interval!),
    customdata:source.map(s=>[s.temperature_c,s.observed.elapsed_interval_s,s.run_id,
      report.windows.filter(w=>w.membership.some(m=>m.run_id===s.run_id&&m.included)).map(w=>w.window_index).join(", ")||"None"]),
    hovertemplate:"%{customdata[0]} °C<br>Observed interval %{customdata[1]:.6g} s<br>Run %{customdata[2]}<br>Windows %{customdata[3]}<extra></extra>",
    marker:{symbol:"circle-open",size:8,color:"#737881"}}];
  for(const w of report.windows){
    const color=colors[w.window_index-1];
    if(w.temperature_means.length)traces.push({type:"scatter",mode:"markers",name:"W"+w.window_index+" equal-temperature log means",
      x:w.temperature_means.map(m=>m.x_1000_per_k),y:w.temperature_means.map(m=>m.mean_ln_interval),
      customdata:w.temperature_means.map(m=>[m.temperature_c,m.n_replicates]),
      hovertemplate:"%{customdata[0]} °C<br>Mean ln(interval) %{y:.5g}<br>n=%{customdata[1]}<extra></extra>",
      marker:{symbol:"diamond-open",size:9,color}});
    if(w.fitted_curve)traces.push({type:"scatter",mode:"lines",name:"W"+w.window_index+" observed-only Arrhenius",
      x:w.fitted_curve.x_1000_per_k,y:w.fitted_curve.ln_interval,line:{color,width:2.5}});
  }
  if(!source.length)return <p className="warning">No observed bracketed intervals in this parent selection.</p>;
  return <Plot data={traces} layout={{autosize:true,height:440,margin:{l:80,r:20,t:25,b:115},
    xaxis:{title:{text:"1000 / T (K⁻¹)"}},yaxis:{title:{text:"ln(observed reference-relative interval / s)"}},
    legend:{orientation:"h",y:-.25}}} config={{responsive:true,displaylogo:false}} useResizeHandler style={{width:"100%"}}/>;
}
export default function ObservedKinetics({comparisonId}:{comparisonId:string}){
  const [catalog,setCatalog]=useState<Catalog|null>(null);
  const [sample,setSample]=useState(""),[threshold,setThreshold]=useState("one_over_e");
  const [drafts,setDrafts]=useState<Draft[]>([fresh()]),[confirm,setConfirm]=useState(false);
  const [report,setReport]=useState<Report|null>(null),[bound,setBound]=useState<Request|null>(null);
  const [error,setError]=useState(""),[busy,setBusy]=useState(false);
  const path="/comparisons/"+encodeURIComponent(comparisonId);
  const clear=()=>{setReport(null);setBound(null);setError("");};
  async function load(){
    clear();setBusy(true);setConfirm(false);setSample("");setDrafts([fresh()]);
    try{setCatalog(await api<Catalog>(path+"/observed-kinetics-catalog"));}
    catch(e){setCatalog(null);setError(errorMessage(e));}finally{setBusy(false);}
  }
  const selected=catalog?.samples.find(s=>s.sample_id===sample);
  function changeSample(id:string){
    const r=catalog?.samples.find(s=>s.sample_id===id)?.parent_temperature_range_c;
    setSample(id);setDrafts(r?[{min_c:String(r[0]),max_c:String(r[1])}]:[fresh()]);setConfirm(false);clear();
  }
  function edit(i:number,update:Partial<Draft>){setDrafts(ds=>ds.map((d,j)=>i===j?{...d,...update}:d));clear();}
  async function calculate(){
    clear();setBusy(true);
    try{
      if(!selected?.parent_temperature_range_c||!confirm)throw new Error("Select a sample and confirm comparable conditions");
      const windows=drafts.map(d=>({min_c:number(d.min_c),max_c:number(d.max_c)}));
      const [lo,hi]=selected.parent_temperature_range_c;
      if(windows.some(w=>!(lo<=w.min_c&&w.min_c<w.max_c&&w.max_c<=hi)))throw new Error("Every window requires min < max within the parent temperature range");
      const request={sample_id:sample,threshold,windows,confirmed_comparable:confirm};
      setReport(await api<Report>(path+"/observed-kinetics","POST",request));setBound(request);
    }catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  async function csv(){
    if(!bound||!report)return;
    setBusy(true);setError("");
    try{download(await apiBlob(path+"/observed-kinetics.csv","POST",bound),"VitriFit_Observed_Kinetics.csv");}
    catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  return <div className="matrix-result">
    <h3>Observed-only threshold kinetics (Arrhenius)</h3>
    <p className="hint">Use only bracketed raw crossing intervals from the saved comparison's pinned curves, independent of all fitted τ values and model flags. Choose one fraction and one to six temperature windows. Missing crossings are never filled.</p>
    <button disabled={busy} onClick={load}>{catalog?"Refresh source selection":"Load observed kinetics source selection"}</button>
    {catalog&&<fieldset className="matrix-fieldset" disabled={busy}>
      <legend>Observed interval definition and temperature windows</legend>
      <div className="controls">
        <label className="field">Sample<select value={sample} onChange={e=>changeSample(e.target.value)}><option value="">Choose sample</option>
          {catalog.samples.map(s=><option key={s.sample_id} value={s.sample_id} disabled={s.parent_temperatures_c.length<2}>
            {s.project_name} · {s.sample_name} ({s.parent_temperatures_c.length} parent temperatures)</option>)}</select></label>
        <label className="field">Remaining modulus fraction<select value={threshold} onChange={e=>{setThreshold(e.target.value);clear();}}>
          {catalog.thresholds.map(t=><option key={t.id} value={t.id}>{t.label} ({fmt(100*t.fraction)}%)</option>)}</select></label>
      </div>
      {selected&&<p className="hint">Parent-selected temperatures (not necessarily valid crossings): {selected.parent_temperatures_c.map(fmt).join(", ")} °C.
        Both bounds are inclusive. Shared boundary temperatures may reuse evidence.</p>}
      {drafts.map((d,i)=><div className="controls" key={i} style={{borderLeft:"3px solid "+colors[i],paddingLeft:10}}>
        <strong>W{i+1}</strong><label className="field">Min °C<input type="number" step="any" value={d.min_c} onChange={e=>edit(i,{min_c:e.target.value})}/></label>
        <label className="field">Max °C<input type="number" step="any" value={d.max_c} onChange={e=>edit(i,{max_c:e.target.value})}/></label>
        <button disabled={drafts.length===1} onClick={()=>{setDrafts(ds=>ds.filter((_,j)=>j!==i));clear();}}>Remove W{i+1}</button>
      </div>)}
      <button disabled={drafts.length>=6} onClick={()=>{setDrafts(ds=>[...ds,fresh()]);clear();}}>Add temperature window</button>
      <p><label><input type="checkbox" checked={confirm} onChange={e=>{setConfirm(e.target.checked);clear();}}/>
        I confirm comparable specimen, measurement protocol and reference convention. I understand different retained reference times, missing crossings and masked gaps may bias this descriptive slope.</label></p>
      <button className="primary" disabled={!selected||!confirm||drafts.some(d=>!d.min_c.trim()||!d.max_c.trim())} onClick={calculate}>Calculate observed-only Arrhenius</button>
    </fieldset>}
    {busy&&<p role="status">Checking pinned raw observations…</p>}
    {error&&<p className="error" role="alert">{error}</p>}
    {report&&<>
      <p><strong>{report.project_name} · {report.sample_name}</strong> · {report.threshold_label} of first retained modulus</p>
      <RawPlot report={report}/>
      <p className="hint">Points without a valid crossing are not shown as ln(interval). See source membership below. No extrapolation or fitted-tau points.</p>
      <div style={{overflowX:"auto"}}><table><thead><tr>{["Window","Requested °C","Retained °C","Included curves / temperatures","Status",
        "Apparent Ea (kJ/mol)","Conditional Ea 95% CI (kJ/mol)","R² means / observations","Reference times (s)"].map(h=><th key={h}>{h}</th>)}</tr></thead>
        <tbody>{report.windows.map(w=><tr key={w.window_index}>
          <td style={{borderLeft:"3px solid "+colors[w.window_index-1]}}>W{w.window_index}</td><td>{range([w.min_c,w.max_c])}</td>
          <td>{range(w.retained_temperature_range_c)}</td><td>{w.n_observations} / {w.n_distinct_temperatures}</td><td>{label(w.status)}</td>
          <td>{fmt(w.Ea_kj_mol)}</td><td>{range(w.Ea_ci95_kj_mol)}</td>
          <td>{fmt(w.r2_temperature_means)} / {fmt(w.r2_observations)}</td><td>{range(w.reference_time_range_s)}</td>
        </tr>)}</tbody></table></div>
      {report.overlaps.map(o=><p className="warning" key={o.window_indices.join("-")}>W{o.window_indices[0]} / W{o.window_indices[1]} overlap; {o.n_shared_runs} shared included curves. Results are not independent.</p>)}
      {report.windows.map(w=><div key={w.window_index}>{w.warnings.map((msg,i)=><p className="warning" key={i}>W{w.window_index}: {msg}</p>)}
        <details><summary>W{w.window_index} source membership and exclusions</summary><ul>{w.membership.map(m=>{
          const s=report.sources.find(r=>r.run_id===m.run_id)!;
          return <li key={m.run_id}>{fmt(s.temperature_c)} °C · {m.included?"Included":label(m.reason??"excluded")} · interval {fmt(s.observed.elapsed_interval_s)} s ·
            reference {fmt(s.reference_time_s)} s / {fmt(s.reference_modulus_mpa)} MPa · duration {fmt(s.retained_duration_s)} s ·
            {s.observed.bracket_raw_indices&&" bracket rows "+s.observed.bracket_raw_indices.join(", ")+" · "}
            run {m.run_id} · revision {m.revision_id}</li>;})}</ul></details></div>)}
      <ul>{report.limitations.map(l=><li key={l}>{l}</li>)}</ul>
      <div className="controls"><button disabled={busy} onClick={()=>download(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}),"VitriFit_Observed_Kinetics.json")}>Export displayed JSON</button>
        <button disabled={busy} onClick={csv}>Export observed kinetics CSV</button></div>
      <p className="hint">CSV rechecks the exact bound request. Distinct row kinds for observations, temperature means, summaries and fit line points.</p>
    </>}
  </div>;
}
