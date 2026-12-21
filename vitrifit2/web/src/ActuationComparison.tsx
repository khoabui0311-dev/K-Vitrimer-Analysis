import {useState} from "react";
import Plot from "react-plotly.js";
import type {Data} from "plotly.js";
import {api,apiBlob,errorMessage} from "./api";

type History={id:string;name:string;created_at:string;file_id:string};
type Source={sample_name:string;specimen_label:string;project_name:string;filename:string;file_id:string;sha256:string;conditions:Record<string,unknown>};
type Catalog={id:string;name:string;series_kind:string;snapshot_digest:string;source:Source;
  cycles:{number:number;included:boolean;reason:string;cumulative_hold_h:number|null;cold_reference_contraction_pct:number}[]};
type Mode="none"|"constant_force_cold_area"|"constant_nominal_stress_cold_area";
type Row={catalog:Catalog;cycle:number;mode:Mode;force:string;area:string;stress:string;confirmed:boolean};
type Load={mode:"none"}|{mode:"constant_force_cold_area";confirmed:boolean;force_n:number;cold_area_mm2:number}|
  {mode:"constant_nominal_stress_cold_area";confirmed:boolean;stress_mpa:number};
type Request={entries:{report_id:string;cycle_number:number;snapshot_digest:string;load:Load}[]};
type Point={index:number;source_sheet:string|null;source_row:number;time_s:number;temperature_c:number;length_mm:number;contraction_pct:number};
type Work={mode:Mode;confirmed:boolean;force_n:number|null;cold_area_mm2:number|null;stress_mpa:number|null;
  heating_work_mj:number|null;cooling_work_mj:number|null;net_work_mj:number|null;
  heating_density_kj_m3:number|null;cooling_density_kj_m3:number|null;net_density_kj_m3:number|null};
type Result={entries:{report_id:string;report_name:string;source:Source;series_kind:string;cycle_number:number;
  cumulative_hold_h:number|null;snapshot_digest:string;trace_digest:string;cold_start:Point;hot_endpoint:Point;cold_end:Point;
  legs:{cold_to_hot:Point[];hot_to_cold:Point[]};work:Work;source_warnings:string[]}[];
  plotted_rows:number;warnings:string[];limitations:string[]};
const base="/actuation";
const fmt=(n:number|null|undefined)=>typeof n==="number"&&Number.isFinite(n)?Number(n.toPrecision(6)).toString():"—";
const colors=["#2563eb","#b45309","#15803d","#9333ea","#be123c","#0e7490","#6d28d9","#475569","#a16207","#047857"];
const key=(r:Row)=>r.catalog.id+":"+r.cycle;
function positive(s:string,label:string){
  const n=Number(s);
  if (!s.trim()||!Number.isFinite(n)||n<=0) throw new Error(label+" must be a positive finite number");
  return n;
}
function requestFor(rows:Row[]):Request {
  return {entries:rows.map(r=>{
    let load:Load={mode:"none"};
    if (r.mode!=="none"){
      if (!r.confirmed) throw new Error("Confirm constant load and cold reference for each work calculation");
      load=r.mode==="constant_force_cold_area"?
        {mode:r.mode,confirmed:true,force_n:positive(r.force,"Force"),cold_area_mm2:positive(r.area,"Cold area")}:
        {mode:r.mode,confirmed:true,stress_mpa:positive(r.stress,"Nominal stress")};
    }
    return {report_id:r.catalog.id,cycle_number:r.cycle,snapshot_digest:r.catalog.snapshot_digest,load};
  })};
}
function ComparePlot({report,absolute}:{report:Result;absolute:boolean}){
  const traces:Data[]=report.entries.flatMap((r,i)=>{
    const label=(i+1)+". "+r.source.sample_name+" · "+r.source.specimen_label+" · cycle "+r.cycle_number;
    return (["cold_to_hot","hot_to_cold"] as const).map((leg,j)=>{
      const pts=r.legs[leg];
      return {x:pts.map(p=>p.temperature_c),y:pts.map(p=>absolute?p.length_mm:p.contraction_pct),
        type:"scattergl",mode:"lines+markers",marker:{size:3,color:colors[i]},line:{color:colors[i],dash:j?"dash":"solid"},
        name:label+(j?" · hot→cold":" · cold→hot"),legendgroup:String(i),
        text:pts.map(p=>"Observation "+p.index+" · "+(p.source_sheet?p.source_sheet+" · ":"")+"row "+p.source_row),
        customdata:pts.map(p=>p.time_s),hovertemplate:"%{text}<br>%{x} °C · %{y} "+(absolute?"mm":"%")+"<br>%{customdata} s<extra>%{fullData.name}</extra>"
      } as Data;
    });
  });
  return <Plot data={traces} config={{displaylogo:false,responsive:true}} useResizeHandler style={{width:"100%"}}
    layout={{autosize:true,height:520,margin:{l:70,r:25,t:35,b:90},xaxis:{title:{text:"Measured temperature (°C)"}},
      yaxis:{title:{text:absolute?"Absolute gauge length (mm)":"Contraction from each cycle’s cold start (%)"}},
      legend:{orientation:"h",y:-0.24,x:0},hovermode:"closest"}}/>;
}

export default function ActuationComparison({history}:{history:History[]}){
  const [catalog,setCatalog]=useState<Catalog|null>(null);
  const [cycle,setCycle]=useState("");
  const [rows,setRows]=useState<Row[]>([]);
  const [result,setResult]=useState<{report:Result;request:Request}|null>(null);
  const [absolute,setAbsolute]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const changeRows=(next:Row[])=>{setRows(next);setResult(null);setError("");};
  const update=(i:number,part:Partial<Row>)=>changeRows(rows.map((r,j)=>j===i?{...r,...part}:r));
  async function pick(id:string){
    setCatalog(null);setCycle("");setError("");
    if(!id)return;
    setBusy(true);
    try{setCatalog(await api<Catalog>(base+"/reports/"+encodeURIComponent(id)+"/cycle-catalog"));}
    catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  function add(){
    if(!catalog||!cycle||rows.length>=10)return;
    const number=Number(cycle);
    if(!catalog.cycles.some(c=>c.number===number&&c.included)||rows.some(r=>r.catalog.id===catalog.id&&r.cycle===number))return;
    changeRows([...rows,{catalog,cycle:number,mode:"none",force:"",area:"",stress:"",confirmed:false}]);
    setCycle("");
  }
  async function calculate(){
    setBusy(true);setError("");setResult(null);
    try{const request=requestFor(rows);const report=await api<Result>(base+"/compare-cycles","POST",request);setResult({report,request});}
    catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  async function download(){
    if(!result)return;
    setBusy(true);setError("");
    try{
      const blob=await apiBlob(base+"/compare-cycles.csv","POST",result.request);
      const url=URL.createObjectURL(blob),a=document.createElement("a");
      a.href=url;a.download="VitriFit_Actuation_Comparison.csv";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    }catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  return <div className="matrix-result">
    <h3>Cross-report cycle comparison &amp; constant-load work</h3>
    <p className="hint">Select 2–10 included cycles from frozen reports. Overlay actual observations without interpolation or pooling. Solid = cold→hot, dashed = hot→cold (operator-selected legs, not inferred ramp direction).</p>
    <fieldset className="matrix-fieldset" disabled={busy}>
      <legend>Select cycles and independently confirm load inputs</legend>
      <div className="controls">
        <label className="field">Saved report<select value={catalog?.id??""} onChange={e=>pick(e.target.value)}>
          <option value="">Choose a report</option>{history.map(h=><option key={h.id} value={h.id}>{h.name} · {h.id.slice(0,8)}</option>)}
        </select></label>
        <label className="field">Included cycle<select value={cycle} disabled={!catalog} onChange={e=>setCycle(e.target.value)}>
          <option value="">Choose cycle</option>{catalog?.cycles.map(c=><option key={c.number} value={c.number}
            disabled={!c.included||rows.some(r=>r.catalog.id===catalog.id&&r.cycle===c.number)}>
            {c.number} · {fmt(c.cold_reference_contraction_pct)}% {c.included?"":"(excluded)"}
            {c.cumulative_hold_h===null?"":" · "+fmt(c.cumulative_hold_h)+" h"}
          </option>)}
        </select></label>
        <button onClick={add} disabled={!catalog||!cycle||rows.length>=10}>Add cycle</button>
      </div>
      {catalog&&<p className="hint">{catalog.source.project_name} · {catalog.source.sample_name} · {catalog.source.specimen_label} · {catalog.series_kind}</p>}
      {rows.map((r,i)=><div className="matrix-result" key={key(r)}>
        <div className="controls">
          <strong>{i+1}. {r.catalog.name} · {r.catalog.source.sample_name} · {r.catalog.source.specimen_label} · cycle {r.cycle}</strong>
          <button onClick={()=>changeRows(rows.filter((_,j)=>i!==j))}>Remove</button>
        </div>
        <p className="hint">{r.catalog.series_kind} · {r.catalog.source.filename} · report {r.catalog.id.slice(0,8)}</p>
        <details><summary>Recorded measurement conditions (not used as load inputs)</summary><pre>{JSON.stringify(r.catalog.source.conditions,null,2)}</pre></details>
        <div className="controls">
          <label className="field">Work calculation<select value={r.mode} onChange={e=>update(i,{mode:e.target.value as Mode,confirmed:false})}>
            <option value="none">None — curves only</option>
            <option value="constant_force_cold_area">Constant force + measured cold area</option>
            <option value="constant_nominal_stress_cold_area">Constant nominal stress (cold area)</option>
          </select></label>
          {r.mode==="constant_force_cold_area"&&<>
            <label className="field">Force (N)<input type="number" min="0" step="any" value={r.force} onChange={e=>update(i,{force:e.target.value,confirmed:false})}/></label>
            <label className="field">Cold area (mm²)<input type="number" min="0" step="any" value={r.area} onChange={e=>update(i,{area:e.target.value,confirmed:false})}/></label>
          </>}
          {r.mode==="constant_nominal_stress_cold_area"&&<label className="field">Nominal stress (MPa)<input type="number" step="any" min="0" value={r.stress} onChange={e=>update(i,{stress:e.target.value,confirmed:false})}/></label>}
        </div>
        {r.mode!=="none"&&<label><input type="checkbox" checked={r.confirmed} onChange={e=>update(i,{confirmed:e.target.checked})}/>
          I confirm a constant tensile load throughout both legs, with area/stress referenced to this cycle’s measured cold start (not instantaneous true stress).</label>}
      </div>)}
      <button onClick={calculate} disabled={rows.length<2}>Compare {rows.length} cycles</button>
    </fieldset>
    {busy&&<p role="status">Verifying saved reports…</p>}
    {error&&<p className="error" role="alert">{error}</p>}
    {result&&<>
      <div className="controls"><label><input type="checkbox" checked={absolute} onChange={e=>setAbsolute(e.target.checked)}/> Show absolute length (mm)</label>
        <button onClick={download} disabled={busy}>Export exact plotted rows + work CSV</button></div>
      <ComparePlot report={result.report} absolute={absolute}/>
      <p className="hint">{result.report.plotted_rows} plotted leg observations (hot endpoint shared). Negative work indicates extension against the sign convention; blank work/density means unavailable, not zero.</p>
      <div style={{overflowX:"auto"}}><table><thead><tr>
        {["Selection","Cold / hot / end (mm)","Heating contraction (%)","Nominal stress (MPa)","Heating work (mJ)","Cooling work (mJ)","Net work (mJ)","Heating density (kJ/m³)","Cooling density (kJ/m³)","Net density (kJ/m³)"].map(s=><th key={s}>{s}</th>)}
      </tr></thead><tbody>{result.report.entries.map((r,i)=><tr key={r.report_id+":"+r.cycle_number}>
        <td>{i+1}. {r.source.sample_name} · {r.source.specimen_label} · cycle {r.cycle_number}<div>{r.series_kind}{r.cumulative_hold_h!==null?" · "+fmt(r.cumulative_hold_h)+" h":""}</div></td>
        <td>{[r.cold_start,r.hot_endpoint,r.cold_end].map(p=>fmt(p.length_mm)).join(" / ")}</td><td>{fmt(r.hot_endpoint.contraction_pct)}</td>
        {[r.work.stress_mpa,r.work.heating_work_mj,r.work.cooling_work_mj,r.work.net_work_mj,r.work.heating_density_kj_m3,r.work.cooling_density_kj_m3,r.work.net_density_kj_m3].map((v,j)=><td key={j}>{fmt(v)}</td>)}
      </tr>)}</tbody></table></div>
      {result.report.warnings.map((w,i)=><p key={i} className="hint">{w}</p>)}
      {result.report.entries.map((r,i)=>r.source_warnings.length>0&&<details key={i}><summary>Selection {i+1} · saved report warnings</summary><ul>{r.source_warnings.map((w,j)=><li key={j}>{w}</li>)}</ul></details>)}
      <ul>{result.report.limitations.map(l=><li key={l}>{l}</li>)}</ul>
    </>}
  </div>;
}
