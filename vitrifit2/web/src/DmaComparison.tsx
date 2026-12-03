import {useEffect,useMemo,useState} from "react";
import {api,errorMessage} from "./api";
import StudioWorkspace from "./StudioWorkspace";
import AxisProperties,{usePlotProperties} from "./AxisProperties";
import ScientificPlot from "./ScientificPlot";
import {initialPlotSettings,type PlotDataset} from "./axisControls";

type Source={analysis_id:string;specimen_id:string;specimen_label:string;sample_name:string;project_name:string;source_filename:string;label?:string;window:{direction:string;row_start:number;row_end:number};};
type Report={condition_notes:string[];sources:(Source&{results:any;physical_rows:number[];source_sha256:string;measurement_conditions:Record<string,unknown>})[];peak:{rows:any[];blocking:string[]};modulus:{rows:any[];blocking:string[]};target_c:number;tolerance_c:number;};
const roles=["first_heating","cooling","second_heating","other"];
const fmt=(n:unknown)=>typeof n==="number"?Number(n.toPrecision(6)).toString():"—";

export default function DmaComparison(){
  const [catalog,setCatalog]=useState<Source[]>([]),[ids,setIds]=useState<string[]>([]);
  const [scanRoles,setScanRoles]=useState<Record<string,string>>({});
  const [target,setTarget]=useState("25"),[tolerance,setTolerance]=useState("0.5");
  const [report,setReport]=useState<Report|null>(null),[error,setError]=useState(""),[busy,setBusy]=useState(false);
  useEffect(()=>{let live=true;api<Source[]>("/dma-comparison/sources").then(r=>{if(live)setCatalog(r);}).catch(e=>{if(live)setError(errorMessage(e));});return()=>{live=false;};},[]);
  const selected=catalog.filter(s=>ids.includes(s.analysis_id));
  const binding=JSON.stringify([ids,target,tolerance,scanRoles]);
  const [loadedBinding,setLoadedBinding]=useState("");
  const current=loadedBinding===binding?report:null;
  useEffect(()=>{
    let live=true;setError("");setReport(null);
    if(!ids.length){setBusy(false);return;}
    if(!target.trim()||!tolerance.trim()||!Number.isFinite(Number(target))||!Number.isFinite(Number(tolerance))||Number(tolerance)<0||Number(tolerance)>5){setError("Enter a finite target and tolerance from 0 to 5 °C.");setBusy(false);return;}
    setBusy(true);
    const timer=setTimeout(()=>api<Report>("/dma-comparison/preview","POST",{analysis_ids:ids,target_c:Number(target),tolerance_c:Number(tolerance),scan_roles:Object.fromEntries(Object.entries(scanRoles).filter(([id])=>ids.includes(id)))}).then(r=>{if(live){setReport(r);setLoadedBinding(binding);}}).catch(e=>{if(live)setError(errorMessage(e));}).finally(()=>{if(live)setBusy(false);}),150);
    return()=>{live=false;clearTimeout(timer);};
  },[binding]);
  const datasets=useMemo<PlotDataset[]>(()=>current?.sources.map((s,i)=>({id:s.analysis_id,label:`${s.specimen_label} · ${s.label||s.source_filename}`,
    sourceRows:s.results.row_index,physicalRows:s.physical_rows,color:["#176d75","#397bb5","#ae650d","#7f54a7","#b34259"][i%5],
    variables:[{id:"temperature",name:"Temperature",unit:"°C",values:s.results.temperature_c},
      {id:"storage",name:"Storage modulus E′",unit:"Pa",values:s.results.storage_modulus_pa},
      {id:"loss",name:"Loss modulus E″",unit:"Pa",values:s.results.loss_modulus_pa,dash:"dot"},
      {id:"tan",name:"tan δ",unit:"dimensionless",values:s.results.tan_delta,dash:"dash"}]}))??[],[current]);
  const defaults=initialPlotSettings("temperature",["storage"],["tan"],true);defaults.y1.unit="MPa";
  const axes=usePlotProperties(datasets,defaults,JSON.stringify(ids));
  function exportReport(){if(!current)return;const url=URL.createObjectURL(new Blob([JSON.stringify({format:"vitrifit-dma-comparison-observations-v1",...current},null,2)],{type:"application/json"}));const a=document.createElement("a");a.href=url;a.download="dma-comparison-observations.json";a.click();URL.revokeObjectURL(url);}
  const blocking=Array.from(new Set([...(current?.peak.blocking??[]),...(current?.modulus.blocking??[])]));
  function reason(code:string){const [kind,key]=code.split(":");if(kind==="unresolved_repeats")return `Repeated measurements of ${selected.find(s=>s.specimen_id===key)?.specimen_label??"one specimen"}: select one acquisition for comparison; no averaging.`;
    return ({aggregation_policy_not_approved:"Aggregation awaits owner-approved criteria.",cross_batch_requires_material:"Different batches: material equivalence is not established.",fewer_than_two_specimens:"Fewer than two specimens have an available value."} as Record<string,string>)[code]??`${kind.replaceAll("_"," ")}: ${key?.replaceAll("_"," ")}`;}
  return <div className="dma-comparison">
    <StudioWorkspace explorer={<details className="source-drawer" open><summary>DMA measurements · {selected.length} selected</summary><p className="hint">Select saved guided windows. Revisions and repeated acquisitions remain separate.</p>
      <div className="dma-source-list">{catalog.map(s=><label className="dma-source" key={s.analysis_id}><input type="checkbox" aria-label={`${s.specimen_label} · ${s.label||s.source_filename}`} checked={ids.includes(s.analysis_id)} disabled={!ids.includes(s.analysis_id)&&ids.length>=40} onChange={e=>setIds(e.target.checked?[...ids,s.analysis_id]:ids.filter(id=>id!==s.analysis_id))}/><span><strong>{s.specimen_label} · {s.label||s.source_filename}</strong><small>{s.project_name} / {s.sample_name} · {s.window.direction} · rows {s.window.row_start}–{s.window.row_end}</small></span></label>)}</div>
      {!catalog.length&&<p>No guided DMA results yet. Save a DMA analysis in the measurement workspace first. Legacy analyses remain in Material Matrix.</p>}</details>}
      properties={<><h2>Comparison properties</h2><label className="field">E′ target temperature (°C)<input type="text" inputMode="decimal" value={target} onChange={e=>setTarget(e.target.value)}/></label><label className="field">Nearest-row tolerance (°C)<input type="text" inputMode="decimal" value={tolerance} onChange={e=>setTolerance(e.target.value)}/></label>
        <details open><summary>Conditions and scan roles</summary><p className="hint">Declare each scan role for this comparison only. Source records stay unchanged.</p>{selected.map(s=><details key={s.analysis_id}><summary>{s.specimen_label} · {s.label||s.source_filename}</summary><label className="field">Scan role · {s.specimen_label}<select value={scanRoles[s.analysis_id]??""} onChange={e=>setScanRoles(prev=>{const next={...prev};if(e.target.value)next[s.analysis_id]=e.target.value;else delete next[s.analysis_id];return next;})}><option value="">Not recorded</option>{roles.map(r=><option key={r} value={r}>{r.replaceAll("_"," ")}</option>)}</select></label>
          {current&&<dl>{Object.entries(current.peak.rows.find(r=>r.analysis_id===s.analysis_id)?.conditions??{}).map(([k,v])=><div key={k}><dt>{k.replaceAll("_"," ")}</dt><dd className={String(v).startsWith("not_recorded")||v==="invalid"?"warning":""}>{String(v)}</dd></div>)}<dt>Strain amplitude (%)</dt><dd>{String(current.sources.find(r=>r.analysis_id===s.analysis_id)?.measurement_conditions.strain_amplitude_percent??"not recorded")}</dd></dl>}</details>)}</details>
        {current&&<AxisProperties controller={axes} datasets={datasets}/>}</>}
      actions={<><button className="primary" disabled={!current||busy} onClick={exportReport}>Export comparison observations</button><button disabled title="Owner-approved aggregation criteria required">Calculate mean</button></>}>
      <h2>DMA · measured curve comparison</h2><p className="hint">{selected.length} analyses · {new Set(selected.map(s=>s.specimen_id)).size} specimens · no automatic averaging</p>
      {error&&<p className="error" role="alert">{error}</p>}{busy&&<p role="status">Verifying original sources…</p>}
      {current?<><ScientificPlot controller={axes} filename="dma-comparison"/><h3>Measured results</h3>
        <p className="hint">Tα is the saved observed tan δ peak, an alpha-relaxation candidate, not an assigned Tg. E′ uses a measured row; no interpolation.</p>
        <div className="dma-results"><table><thead><tr><th>Specimen / acquisition</th><th>Tα (°C) / tan δ</th><th>E′ at {current.target_c} ± {current.tolerance_c} °C (MPa)</th></tr></thead><tbody>{current.sources.map((s,i)=>{const p=current.peak.rows[i],m=current.modulus.rows[i];return <tr key={s.analysis_id}><td><strong>{s.specimen_label}</strong><small>{s.label||s.source_filename} · {s.window.direction}</small><small>{s.sample_name} · {scanRoles[s.analysis_id]?.replaceAll("_"," ")??"scan role not recorded"}</small></td><td>{p.status==="available"?`${fmt(p.value)} / ${fmt(p.tan_delta)}`:p.status.replaceAll("_"," ")}<small>Source line {p.physical_line??"—"}</small></td><td>{m.status==="available"?fmt(m.value):m.status.replaceAll("_"," ")}<small>Actual {fmt(m.actual_temperature_c)} °C · Δ {fmt(m.offset_c)} °C</small><small>Source line {m.physical_line??"—"}</small></td></tr>;})}</tbody></table></div>
        <details open className="dma-compatibility"><summary>Compatibility and aggregation limits</summary>{blocking.map(b=><p className={b.startsWith("mismatch")?"error":"warning"} key={b}>{reason(b)}</p>)}{current.condition_notes.map(n=><p className="warning" key={n}>{n.replaceAll("_"," ")}</p>)}<p className="hint">Strain and other conditions are retained below; numerical equality of the required fields alone does not establish scientific equivalence.</p></details>
        <details><summary>Source provenance and all recorded conditions</summary>{current.sources.map(s=><div key={s.analysis_id}><strong>{s.specimen_label} · {s.source_filename}</strong><pre>{JSON.stringify({analysis:s.analysis_id,sha256:s.source_sha256,physical_rows:s.physical_rows,conditions:s.measurement_conditions},null,2)}</pre></div>)}</details>
      </>:!busy&&!error&&<p>Select measurements in the explorer to overlay their saved curves and inspect results.</p>}
    </StudioWorkspace>
  </div>;
}
