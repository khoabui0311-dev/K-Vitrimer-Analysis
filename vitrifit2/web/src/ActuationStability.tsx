import {useEffect,useState} from "react";
import Plot from "react-plotly.js";
import type {Data} from "plotly.js";
import {api,errorMessage} from "./api";
import {stabilityOrderEvidence,type OrderEntry} from "./stabilityOrderEvidence";

const base="/actuation/stability";
type History={id:string;name:string;created_at:string;file_id:string};
type Source={file_id:string;filename:string;sample_name:string;specimen_label:string;specimen_id:string;conditions:Record<string,unknown>};
type Cycle={number:number;included:boolean;reason:string;carry?:number;cumulative_hold_h:number|null;cold_reference_contraction_pct:number};
type Catalog={report_id:string;name:string;series_kind:string;snapshot_digest:string;source:Source;cycles:Cycle[]};
type Entry={report_id:string;cycle_number:number;hold_value:number;included:boolean;reason:string};
type DraftRow={report_id:string;report_name:string;specimen_id:string;source_cycle_number:number;source_included:boolean;
  source_reason:string;hold:string;included:boolean;reason:string};
type Point={source_sheet?:string;source_row:number;time_s:number;temperature_c:number;length_mm:number};
type ResultRow=OrderEntry&{position:number;report_id:string;report_name:string;source:Source;source_cycle_number:number;
  source_included:boolean;source_cumulative_hold_h:number|null;hold_value:number;cumulative_hold_value:number;cumulative_hold_h:number;
  included:boolean;reason:string;cold_start:Point;hot_endpoint:Point;cold_end:Point;
  cold_reference_contraction_pct:number;hot_reference_amplitude_pct:number;cold_end_drift_pct:number;
  retention_pct:number|null;cold_start_length_change_pct:number};
type Draft={entries:Entry[];exposure_kind:"incremental"|"cumulative";exposure_unit:"s"|"min"|"h"};
type Report={exposure_kind:Draft["exposure_kind"];exposure_unit:Draft["exposure_unit"];entries:ResultRow[];preview_digest:string;
  summary:{included_count:number;excluded_count:number;source_report_count:number;baseline_cycle_number:number;
    last_included_exposure_h:number;last_included_retention_pct:number|null};warnings:string[];limitations:string[]};
type Saved=Report&{id:string;name:string;created_at:string};
type SeriesHistory={id:string;name:string;created_at:string;specimen_id:string};
const fmt=(n:number|null|undefined)=>typeof n==="number"&&Number.isFinite(n)?Number(n.toPrecision(6)).toString():"—";
const layout=(y:string,x:string)=>({autosize:true,height:310,margin:{l:65,r:25,t:18,b:58},
  xaxis:{title:{text:x}},yaxis:{title:{text:y}},legend:{orientation:"h" as const,y:1.14}});
const config={displaylogo:false,responsive:true};

function StabilityResult({report}:{report:Report}){
  const selected=report.entries.filter(e=>e.included),excluded=report.entries.filter(e=>!e.included);
  const order=stabilityOrderEvidence(report.entries);
  const supported=order.filter(p=>p.status==="supported").length;
  const operator=order.filter(p=>p.status==="operator").length;
  const conflicts=order.filter(p=>p.status==="conflict").length;
  const x="Cumulative protocol hot dwell ("+report.exposure_unit+")";
  const trace=(rows:ResultRow[],key:"cold_reference_contraction_pct"|"retention_pct"|"cold_start_length_change_pct",name:string,excluded=false):Data=>({
    x:rows.map(r=>r.cumulative_hold_value),y:rows.map(r=>r[key]),type:"scatter",mode:excluded?"markers":"lines+markers",name,
    marker:excluded?{symbol:"x",color:"#888",size:10}:{size:7},
    text:rows.map(r=>"Original cycle "+r.source_cycle_number+" · "+r.report_name)
  } as Data);
  return <div className="matrix-result">
    <h3>Thermal stability · {report.entries[0].source.sample_name} · {report.entries[0].source.specimen_label}</h3>
    <div className="stats">
      <div><strong>{report.summary.included_count}</strong><small>Included cycle entries</small></div>
      <div><strong>{report.summary.source_report_count}</strong><small>Pinned source reports</small></div>
      <div><strong>{fmt(report.summary.last_included_exposure_h)} h</strong><small>Last included dwell</small></div>
      <div><strong>{fmt(report.summary.last_included_retention_pct)}%</strong><small>Last included contraction retention</small></div>
    </div>
    <p className="hint">Zero-exposure baseline is cycle {report.summary.baseline_cycle_number} of the first pinned report. Dwell is {report.exposure_kind}; no acquisition times are stitched.</p>
    <section aria-label="Protocol order evidence">
      <h4>Protocol order evidence · consecutive entries</h4>
      <p className="hint">{supported} source-supported · {operator} manual chronology required · {conflicts} apparent conflict. Includes excluded entries. This display-only check is not a re-validation of historical snapshots and never establishes hot dwell or chronology between independent acquisitions.</p>
      {operator>0&&<p className="warning" role="status">Some transitions lack common pinned acquisition-order evidence. Check the actual experimental sequence, including excluded cycles, before confirming the series.</p>}
      {conflicts>0&&<p className="warning" role="alert">A displayed transition appears reversed or overlapping in the pinned source evidence. Inspect the selected reports before using this series; saved data have not been changed.</p>}
      <details><summary>Inspect consecutive transition evidence</summary>
        <div className="matrix-scroll"><table className="results"><thead><tr><th>Entries</th><th>Evidence</th><th>Explanation</th></tr></thead>
          <tbody>{order.map(p=><tr key={p.to}><td>{p.from} → {p.to}</td>
            <td>{p.status==="supported"?"Source-supported":p.status==="conflict"?"Apparent conflict":"Manual chronology required"}</td><td>{p.reason}</td></tr>)}</tbody>
        </table></div>
      </details>
    </section>
    <Plot data={[trace(selected,"cold_reference_contraction_pct","Cold-reference contraction"),trace(excluded,"cold_reference_contraction_pct","Excluded",true)]}
      layout={layout("Contraction (%)",x)} config={config} style={{width:"100%"}} useResizeHandler/>
    <Plot data={[trace(selected,"retention_pct","Contraction retention"),trace(selected,"cold_start_length_change_pct","Cold-start length change")]}
      layout={layout("Relative change / retention (%)",x)} config={config} style={{width:"100%"}} useResizeHandler/>
    <div className="matrix-scroll"><table className="results"><thead><tr>
      <th>Report · cycle</th><th>Disposition</th><th>Dwell input ({report.exposure_unit})</th><th>Cumulative ({report.exposure_unit})</th>
      <th>Cold start (mm/°C)</th><th>Hot (mm/°C)</th><th>Cold end (mm/°C)</th>
      <th>Cold-ref. contraction (%)</th><th>Hot-ref. amplitude (%)</th><th>Retention (%)</th><th>Cold start change (%)</th>
    </tr></thead><tbody>{report.entries.map(e=><tr key={e.position}>
      <td>{e.report_name} · {e.source_cycle_number}</td><td>{e.included?"Included":"Excluded"} {e.reason}</td>
      <td>{fmt(e.hold_value)}</td><td>{fmt(e.cumulative_hold_value)}</td>
      {[e.cold_start,e.hot_endpoint,e.cold_end].map((p,i)=><td key={i} title={(p.source_sheet??"")+" row "+p.source_row}>{fmt(p.length_mm)} / {fmt(p.temperature_c)}</td>)}
      <td>{fmt(e.cold_reference_contraction_pct)}</td><td>{fmt(e.hot_reference_amplitude_pct)}</td>
      <td>{fmt(e.retention_pct)}</td><td>{fmt(e.cold_start_length_change_pct)}</td>
    </tr>)}</tbody></table></div>
    {report.warnings.map(w=><p className="warning" key={w}>{w}</p>)}
    <details><summary>Protocol and scientific limitations</summary>
      <ul>{report.limitations.map(w=><li key={w}>{w}</li>)}</ul>
    </details>
  </div>;
}

export default function ActuationStability({history}:{history:History[]}){
  const [sourceId,setSourceId]=useState("");
  const [catalog,setCatalog]=useState<Catalog|null>(null);
  const [cycle,setCycle]=useState("");
  const [rows,setRows]=useState<DraftRow[]>([]);
  const [kind,setKind]=useState<Draft["exposure_kind"]>("incremental");
  const [unit,setUnit]=useState<Draft["exposure_unit"]>("min");
  const [name,setName]=useState("Thermal stability series");
  const [preview,setPreview]=useState<Report|null>(null);
  const [bound,setBound]=useState<Draft|null>(null);
  const [confirmed,setConfirmed]=useState(false);
  const [ack,setAck]=useState(false);
  const [saved,setSaved]=useState<SeriesHistory[]>([]);
  const [opened,setOpened]=useState<Saved|null>(null);
  const [busy,setBusy]=useState(true);
  const [error,setError]=useState("");
  useEffect(()=>{
    let live=true;
    api<SeriesHistory[]>(base+"/series").then(r=>{if(live)setSaved(r);}).catch(e=>{if(live)setError(errorMessage(e));}).finally(()=>{if(live)setBusy(false);});
    return()=>{live=false;};
  },[]);
  const invalidate=()=>{setPreview(null);setBound(null);setConfirmed(false);setAck(false);};
  async function run(fn:()=>Promise<void>){
    setBusy(true);setError("");
    try{await fn();}catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  function choose(id:string){
    setSourceId(id);setCatalog(null);setCycle("");
    if(id)void run(async()=>setCatalog(await api<Catalog>(base+"/sources/"+encodeURIComponent(id))));
  }
  function add(){
    if(!catalog||!cycle)return;
    const c=catalog.cycles.find(c=>c.number===Number(cycle));
    if(!c||rows.some(r=>r.report_id===catalog.report_id&&r.source_cycle_number===c.number))return;
    if(rows.length===0&&!c.included){setError("Choose an included source cycle as reference.");return;}
    if(rows.length&&rows[0].specimen_id!==catalog.source.specimen_id){setError("This series requires the same physical specimen as its baseline.");return;}
    setRows(old=>[...old,{report_id:catalog.report_id,report_name:catalog.name,specimen_id:catalog.source.specimen_id,
      source_cycle_number:c.number,source_included:c.included,source_reason:c.reason,hold:old.length?"":"0",included:c.included,
      reason:c.included?"":c.reason||"Excluded in source report"}]);
    invalidate();
  }
  function edit(i:number,p:Partial<DraftRow>){setRows(r=>r.map((r,j)=>i===j?{...r,...p}:r));invalidate();}
  function move(i:number,delta:number){
    setRows(old=>{
      const j=i+delta;if(j<0||j>=old.length)return old;
      const next=[...old];[next[i],next[j]]=[next[j],next[i]];return next;
    });invalidate();
  }
  function calculate(){
    invalidate();
    void run(async()=>{
      if(rows.some(r=>!r.hold.trim()||!Number.isFinite(Number(r.hold))))throw new Error("Enter every actual dwell value, including the zero reference.");
      const draft:Draft={exposure_kind:kind,exposure_unit:unit,entries:rows.map(r=>({report_id:r.report_id,cycle_number:r.source_cycle_number,
        hold_value:Number(r.hold),included:r.included,reason:r.reason}))};
      const result=await api<Report>(base+"/preview","POST",draft);setPreview(result);setBound(draft);
    });
  }
  function save(){
    if(!bound||!preview||!confirmed||(preview.warnings.length&&!ack))return;
    void run(async()=>{
      const r=await api<Saved>(base+"/series","POST",{...bound,name:name.trim(),expected_preview_digest:preview.preview_digest,
        confirmed,warnings_acknowledged:ack});
      setSaved(old=>[{id:r.id,name:r.name,created_at:r.created_at,specimen_id:rows[0].specimen_id},...old]);setOpened(r);invalidate();
    });
  }
  function open(id:string){setOpened(null);if(id)void run(async()=>setOpened(await api<Saved>(base+"/series/"+encodeURIComponent(id))));}
  const picked=catalog?.cycles.find(c=>c.number===Number(cycle));
  return <section className="card" style={{marginTop:20}}>
    <h2>Thermal stability across saved reports</h2>
    <p className="muted">Select a zero-exposure reference cycle (e.g. a reviewed cycle from continuous cycling) and later cycles of the same physical specimen. Source files may have independent time origins; dwell is separately recorded from the protocol.</p>
    {error&&<p className="warning" role="alert">{error}</p>}
    <fieldset className="matrix-fieldset" disabled={busy}>
      <legend>1 · Choose source cycles and exposure</legend>
      <div className="controls">
        <label className="field">Saved actuation report<select value={sourceId} onChange={e=>choose(e.target.value)}>
          <option value="">Choose report</option>{history.map(h=><option key={h.id} value={h.id}>{h.name} · {h.id.slice(0,8)}</option>)}
        </select></label>
        {catalog&&<label className="field">Original measured cycle<select value={cycle} onChange={e=>setCycle(e.target.value)}>
          <option value="">Choose cycle</option>{catalog.cycles.map(c=><option key={c.number} value={c.number}>
            Cycle {c.number} · {fmt(c.cold_reference_contraction_pct)}% {c.included?"":"(excluded)"}
          </option>)}</select></label>}
        <button disabled={!picked||rows.length>=100||(!rows.length&&!picked.included)||rows.some(r=>r.report_id===sourceId&&r.source_cycle_number===picked?.number)}
          onClick={add}>Add {rows.length?"post-exposure cycle":"baseline cycle"}</button>
      </div>
      {catalog&&<p className="hint">{catalog.source.sample_name} · {catalog.source.specimen_label} · {catalog.source.filename} · {catalog.series_kind}.
        Source-reported dwell for selected cycle (h): {fmt(picked?.cumulative_hold_h)}. Conditions: {JSON.stringify(catalog.source.conditions)}</p>}
      <div className="controls">
        <label className="field">Exposure values<select value={kind} onChange={e=>{setKind(e.target.value as Draft["exposure_kind"]);invalidate();}}>
          <option value="incremental">Incremental dwell (e.g. 0, 10, 30 → 0, 10, 40)</option><option value="cumulative">Already cumulative dwell</option>
        </select></label>
        <label className="field">Dwell unit<select value={unit} onChange={e=>{setUnit(e.target.value as Draft["exposure_unit"]);invalidate();}}>
          <option value="s">Seconds</option><option value="min">Minutes</option><option value="h">Hours</option>
        </select></label>
      </div>
      <p className="hint">Arrange in chronological protocol order; first entry must be included and have zero dwell. Exclusions retain the entered exposure in the cumulative axis. Do not use acquisition time or ramp duration. The preview identifies consecutive transitions that have source-order evidence; independent files or disjoint sheet mappings may require manual protocol confirmation.</p>
      <div className="matrix-scroll"><table className="results"><thead><tr><th>Order</th><th>Source report / cycle</th><th>{kind} dwell ({unit})</th>
        <th>Include</th><th>Reason</th><th>Order / remove</th></tr></thead>
        <tbody>{rows.map((r,i)=><tr key={r.report_id+":"+r.source_cycle_number}>
          <td>{i+1}{i===0?" (reference)":""}</td><td>{r.report_name} · {r.source_cycle_number}{!r.source_included?" (excluded in source)":""}</td>
          <td><input aria-label={"Dwell entry "+(i+1)} type="number" min="0" step="any" value={r.hold} onChange={e=>edit(i,{hold:e.target.value})}/></td>
          <td><input aria-label={"Include entry "+(i+1)} type="checkbox" checked={r.included} disabled={!r.source_included} onChange={e=>edit(i,{included:e.target.checked})}/></td>
          <td><input aria-label={"Reason entry "+(i+1)} maxLength={500} value={r.reason} onChange={e=>edit(i,{reason:e.target.value})}/></td>
          <td><button disabled={i===0} onClick={()=>move(i,-1)}>↑</button><button disabled={i===rows.length-1} onClick={()=>move(i,1)}>↓</button>
            <button onClick={()=>{setRows(old=>old.filter((_,j)=>i!==j));invalidate();}}>Remove</button></td>
        </tr>)}</tbody>
      </table></div>
      <button className="primary" disabled={rows.length<2} onClick={calculate}>Preview cumulative stability</button>
    </fieldset>
    {preview&&<fieldset className="matrix-fieldset" disabled={busy}>
      <legend>2 · Confirm and save</legend>
      <StabilityResult report={preview}/>
      <label className="field">Series name<input maxLength={200} value={name} onChange={e=>setName(e.target.value)}/></label>
      <label><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/> I confirmed the same specimen, gauge marks, baseline, chronological order and actual protocol dwell.</label>
      {preview.warnings.length>0&&<label><input type="checkbox" checked={ack} onChange={e=>setAck(e.target.checked)}/> I reviewed all warnings.</label>}
      <button className="primary" disabled={!name.trim()||!confirmed||(preview.warnings.length>0&&!ack)} onClick={save}>Save exact stability series</button>
    </fieldset>}
    <fieldset className="matrix-fieldset" disabled={busy}><legend>3 · Saved stability series</legend>
      <label className="field">Open saved series<select value={opened?.id??""} onChange={e=>open(e.target.value)}>
        <option value="">Select saved series</option>{saved.map(s=><option key={s.id} value={s.id}>{s.name} · {s.id.slice(0,8)}</option>)}
      </select></label>
      {opened&&<><StabilityResult report={opened}/><div className="controls">
        {["csv","json"].map(fmt=><a key={fmt} download href={"/api"+base+"/series/"+encodeURIComponent(opened.id)+"/export."+fmt}>Download {fmt.toUpperCase()}</a>)}
      </div></>}
    </fieldset>
  </section>;
}
