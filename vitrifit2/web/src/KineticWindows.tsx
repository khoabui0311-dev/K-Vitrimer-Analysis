import {useEffect,useState} from "react";
import Plot from "react-plotly.js";
import type {Data} from "plotly.js";
import {api,apiBlob,errorMessage} from "./api";

type Model="Arrhenius"|"VFT";
type Draft={model:Model;min_c:string;max_c:string};
type Request={sample_id:string;windows:{model:Model;min_c:number;max_c:number}[]};
type Sample={sample_id:string;sample:string;project:string;n_distinct_temperatures:number;retained_temperature_range_c:number[]};
type Catalog={comparison_name:string;tau_definition:string;samples:Sample[];warning:string|null};
type Source={run_id:string;revision_id:string;temperature_c:number;tau_s:number;ln_tau:number;x_1000_per_k:number;model:string};
type Excluded={run_id:string;revision_id:string;temperature_c:number;reason:string};
type WindowResult={window_index:number;model:Model;min_c:number;max_c:number;status:string;
  n_observations:number;n_distinct_temperatures:number;retained_temperature_range_c:number[]|null;
  Ea_kj_mol:number|null;Ea_ci95_kj_mol:number[]|null;r2_regression:number|null;r2_observations:number|null;r2_basis:string;
  parameters:Record<string,number>|null;warnings:string[];eligibility_warnings:{run_id:string;reason:string}[];
  membership:{run_id:string;revision_id:string;included:boolean;reason:string|null}[];
  temperature_means:{temperature_c:number;mean_ln_tau:number;n_replicates:number}[]|null;
  fitted_curve:{x_1000_per_k:number[];ln_tau:number[];measured_window_c:number[];extrapolated:boolean}|null};
type Report={sample_name:string;project_name:string;comparison_name:string;tau_definition:string;
  windows:WindowResult[];sources:Source[];parent_excluded:Excluded[];
  parent_eligibility_warnings:{run_id:string;reason:string}[];
  overlaps:{window_indices:number[];n_shared_runs:number;shared_run_ids:string[]}[];limitations:string[]};

const fresh=():Draft=>({model:"Arrhenius",min_c:"",max_c:""});
const fmt=(n:number|null|undefined)=>typeof n==="number"&&Number.isFinite(n)?Number(n.toPrecision(6)).toString():"—";
const range=(r:number[]|null)=>r?r.map(fmt).join(" – "):"—";
const color=["#0072B2","#D55E00","#009E73","#CC79A7","#E69F00","#56B4E9"];
const labels=(s:string)=>s.replaceAll("_"," ");
const number=(s:string)=>{
  if(!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(s.trim())||!Number.isFinite(Number(s)))
    throw new Error("Enter a finite temperature for every bound");
  return Number(s);
};

function WindowPlot({report}:{report:Report}){
  const traces:Data[]=[{
    type:"scatter",mode:"markers",name:"Parent retained fitted τ",
    x:report.sources.map(s=>s.x_1000_per_k),y:report.sources.map(s=>s.ln_tau),
    customdata:report.sources.map(s=>[s.temperature_c,s.tau_s,s.run_id,
      report.windows.filter(w=>w.membership.some(m=>m.run_id===s.run_id&&m.included)).map(w=>w.window_index).join(", ")||"None"]),
    hovertemplate:"%{customdata[0]} °C<br>τ %{customdata[1]:.5g} s<br>Fit %{customdata[2]}<br>Windows %{customdata[3]}<extra></extra>",
    marker:{color:"#767C85",size:7,symbol:"circle-open"},
  }];
  for(const w of report.windows){
    const c=color[w.window_index-1];
    if(w.temperature_means?.length)traces.push({
      type:"scatter",mode:"markers",name:"W"+w.window_index+" log-time means",
      x:w.temperature_means.map(m=>1000/(m.temperature_c+273.15)),y:w.temperature_means.map(m=>m.mean_ln_tau),
      customdata:w.temperature_means.map(m=>[m.temperature_c,m.n_replicates]),
      hovertemplate:"%{customdata[0]} °C<br>Mean ln τ %{y:.5g}<br>n=%{customdata[1]}<extra></extra>",
      marker:{color:c,size:8,symbol:"diamond-open"},
    });
    if(w.fitted_curve)traces.push({
      type:"scatter",mode:"lines",name:"W"+w.window_index+" "+w.model+" · "+range(w.retained_temperature_range_c)+" °C",
      x:w.fitted_curve.x_1000_per_k,y:w.fitted_curve.ln_tau,line:{color:c,width:2.4,dash:w.model==="VFT"?"dash":"solid"},
      hovertemplate:"1000/T %{x:.5g} K⁻¹<br>Fitted ln τ %{y:.5g}<extra></extra>",
    });
  }
  return <Plot data={traces} layout={{autosize:true,height:420,margin:{l:70,r:20,t:24,b:100},
    xaxis:{title:{text:"1000 / T (K⁻¹)"}},yaxis:{title:{text:"ln(τ / s)"}},
    legend:{orientation:"h",y:-.23}}} config={{responsive:true,displaylogo:false}} style={{width:"100%"}} useResizeHandler/>;
}

function download(blob:Blob,name:string){
  const url=URL.createObjectURL(blob),a=document.createElement("a");
  a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}

export default function KineticWindows({comparisonId}:{comparisonId:string}){
  const [catalog,setCatalog]=useState<Catalog|null>(null);
  const [sample,setSample]=useState("");
  const [drafts,setDrafts]=useState<Draft[]>([fresh(),fresh()]);
  const [report,setReport]=useState<Report|null>(null);
  const [bound,setBound]=useState<Request|null>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const path="/comparisons/"+encodeURIComponent(comparisonId);
  const clear=()=>{setReport(null);setBound(null);setError("");};
  useEffect(()=>{
    let active=true;setBusy(true);setCatalog(null);setSample("");setDrafts([fresh(),fresh()]);
    setReport(null);setBound(null);setError("");
    api<Catalog>(path+"/prediction-catalog").then(c=>{if(active){setCatalog(c);if(c.warning)setError(c.warning);}})
      .catch(e=>{if(active)setError(errorMessage(e));}).finally(()=>{if(active)setBusy(false);});
    return ()=>{active=false;};
  },[path]);
  const selected=catalog?.samples.find(s=>s.sample_id===sample);
  function edit(i:number,update:Partial<Draft>){
    setDrafts(ds=>ds.map((d,j)=>i===j?{...d,...update}:d));clear();
  }
  async function compare(){
    clear();setBusy(true);
    try{
      if(!selected)throw new Error("Select a sample");
      const windows=drafts.map(d=>({model:d.model,min_c:number(d.min_c),max_c:number(d.max_c)}));
      const [lo,hi]=selected.retained_temperature_range_c;
      if(windows.some(w=>!(lo<=w.min_c&&w.min_c<w.max_c&&w.max_c<=hi)))
        throw new Error("Every window must have min < max inside the retained parent range");
      const request:Request={sample_id:sample,windows};
      setReport(await api<Report>(path+"/kinetic-windows","POST",request));setBound(request);
    }catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  async function csv(){
    if(!bound||!report)return;
    setBusy(true);setError("");
    try{download(await apiBlob(path+"/kinetic-windows.csv","POST",bound),"VitriFit_Kinetic_Windows.csv");}
    catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  return <div className="matrix-result">
    <h3>Same-sample kinetic temperature windows</h3>
    <p className="hint">Compare 2–6 researcher-defined temperature regions within one saved kinetic comparison.
      Each window is fitted separately with only retained source fits. No automatic transition temperature,
      significance test or preferred model is inferred.</p>
    {catalog&&<p><strong>{catalog.comparison_name}</strong> · {catalog.tau_definition}</p>}
    <fieldset className="matrix-fieldset" disabled={busy}>
      <legend>Temperature range and model per window</legend>
      <label className="field">Sample<select value={sample} onChange={e=>{setSample(e.target.value);setDrafts([fresh(),fresh()]);clear();}}>
        <option value="">Choose sample</option>{catalog?.samples.map(s=><option key={s.sample_id} value={s.sample_id}
          disabled={s.n_distinct_temperatures<2}>{s.project} · {s.sample} ({s.n_distinct_temperatures} temperatures)</option>)}</select></label>
      {selected&&<p className="hint">Retained source range: {range(selected.retained_temperature_range_c)} °C.
        Boundaries are inclusive; a temperature on a shared boundary belongs to both windows.
        No source excluded by the parent can be recovered here.</p>}
      {drafts.map((d,i)=><div className="controls" key={i} style={{borderLeft:"3px solid "+color[i],paddingLeft:10}}>
        <strong>W{i+1}</strong>
        <label className="field">Model<select value={d.model} onChange={e=>edit(i,{model:e.target.value as Model})}>
          <option>Arrhenius</option><option>VFT</option></select></label>
        <label className="field">Minimum (°C)<input type="number" step="any" value={d.min_c} onChange={e=>edit(i,{min_c:e.target.value})}/></label>
        <label className="field">Maximum (°C)<input type="number" step="any" value={d.max_c} onChange={e=>edit(i,{max_c:e.target.value})}/></label>
        <button disabled={drafts.length<=2} onClick={()=>{setDrafts(ds=>ds.filter((_,j)=>j!==i));clear();}}>Remove W{i+1}</button>
      </div>)}
      <div className="controls">
        <button disabled={drafts.length>=6} onClick={()=>{setDrafts(ds=>[...ds,fresh()]);clear();}}>Add window</button>
        <button className="primary" disabled={!selected||drafts.some(d=>!d.min_c.trim()||!d.max_c.trim())} onClick={compare}>Compare windows</button>
      </div>
    </fieldset>
    {busy&&<p role="status">Checking saved source selection…</p>}
    {error&&<p className="error" role="alert">{error}</p>}
    {report&&<>
      <p><strong>{report.project_name} · {report.sample_name}</strong> · {report.tau_definition}</p>
      <WindowPlot report={report}/>
      <div style={{overflowX:"auto"}}><table><thead><tr>{[
        "Window / model","Requested °C","Retained °C","Fits / temperatures","Status","Ea (kJ/mol)","Conditional 95% Ea CI (kJ/mol)",
        "R² regression (basis)","R² observations","Parameters"].map(h=><th key={h}>{h}</th>)}</tr></thead><tbody>
        {report.windows.map(w=><tr key={w.window_index}>
          <td style={{borderLeft:"3px solid "+color[w.window_index-1]}}>W{w.window_index} · {w.model}</td>
          <td>{range([w.min_c,w.max_c])}</td><td>{range(w.retained_temperature_range_c)}</td>
          <td>{w.n_observations} / {w.n_distinct_temperatures}</td><td>{labels(w.status)}</td>
          <td>{fmt(w.Ea_kj_mol)}</td><td>{range(w.Ea_ci95_kj_mol)}</td>
          <td>{fmt(w.r2_regression)} · {labels(w.r2_basis)}</td><td>{fmt(w.r2_observations)}</td>
          <td>{w.parameters?Object.entries(w.parameters).map(([k,v])=>k+" = "+fmt(v)).join(" · "):"—"}</td>
        </tr>)}</tbody></table></div>
      {report.overlaps.map(o=><p className="warning" key={o.window_indices.join("-")}>W{o.window_indices[0]} / W{o.window_indices[1]} bounds overlap;
        {o.n_shared_runs? " "+o.n_shared_runs+" shared source fit(s). Do not treat these results as independent.":" no shared retained fit."}</p>)}
      {report.windows.map(w=><div key={w.window_index}>
        {w.warnings.map((msg,i)=><p className="warning" key={i}>W{w.window_index}: {msg}</p>)}
        <details><summary>W{w.window_index} membership ({w.n_observations} included)</summary>
          <ul>{w.membership.map(m=>{const s=report.sources.find(r=>r.run_id===m.run_id)!;return <li key={m.run_id}>
            {s.temperature_c} °C · τ {fmt(s.tau_s)} s · {m.included?"included":labels(m.reason??"excluded")} · run {m.run_id} · revision {m.revision_id}</li>;})}</ul>
          {w.eligibility_warnings.map((m,i)=><p key={i}>{m.run_id} · {m.reason}</p>)}
        </details>
      </div>)}
      <details><summary>Parent exclusions ({report.parent_excluded.length}) and eligibility warnings</summary>
        {report.parent_excluded.map(e=><p key={e.run_id}>{e.temperature_c} °C · {e.reason} · run {e.run_id} · revision {e.revision_id}</p>)}
        {report.parent_eligibility_warnings.map((e,i)=><p key={i}>{e.run_id} · {e.reason}</p>)}
      </details>
      <ul>{report.limitations.map(l=><li key={l}>{l}</li>)}</ul>
      <div className="controls">
        <button onClick={()=>download(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}),"VitriFit_Kinetic_Windows.json")}>Export displayed JSON</button>
        <button disabled={busy} onClick={csv}>Export long-format CSV</button>
      </div><p className="hint">CSV recalculates the bound request and refuses stale fits. Source, mean, summary and fit line rows are explicitly separated.</p>
    </>}
  </div>;
}
