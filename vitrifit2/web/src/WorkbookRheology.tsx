import {useContext, useEffect, useMemo, useState} from "react";
import {WorkbookReturns} from "./workbookReturns";
import {api, errorMessage} from "./api";
import {columnTitle, fmt} from "./relaxationSeries";
import {config, draft, matches, methods, modeOf, selection, signals, trace, type Mode, type Signal} from "./rheologyWorkbook";
import type {RheologyConfig, RheologyRun, RheologySummary} from "./rheologyTypes";
import {unitProblem} from "./rheologyTypes";
import {Compatibility, Observations, RheologyReview, UnitNote, type Entry} from "./RheologyReview";
import {contractDataset, newKey, setColumn, type ContractDataset, type WbDataset} from "./workbookModel";
import {RheologyPlot, RheologyPreview} from "./RheologyPlot";

const ROOT = "/v2/numeric/rheology";
type Props = {
  visible:boolean; datasets:WbDataset[]; active:string; sampleId:string;
  setBusy:(v:boolean,failure?:string)=>void; chooseLibrary:()=>void; updateSheet:(d:WbDataset)=>void;
  saveSheet:(d:WbDataset)=>Promise<string>; loadSheets:(ids:string[])=>Promise<WbDataset[]>; edit:(key:string)=>void;
};
type Specimen = {specimen_id:string; label:string};
// The researcher declares the workbook quantity and source unit. Plot controls
// are independent, and a declaration never rewrites the observations.
function SignalMapping({signal, d, id, map, updateSheet}:{
  signal:Signal; d:WbDataset; id:string; map:(key:string)=>void; updateSheet:Props["updateSheet"];
}) {
  const index = d.columns.findIndex(c=>c.key===id);
  const unit = d.columns[index]?.unit.trim() ?? "";
  const header = d.headers?.[id]?.join(" · ");
  function select(key:string) {
    map(key);
    const i = d.columns.findIndex(c=>c.key===key);
    if (i>=0 && !d.columns[i].quantity.trim()) updateSheet(setColumn(d,i,{quantity:signal.quantities[0]}));
  }
  return <div className="th-condition">
    <label className="field">{signal.label}
      <select value={id} onChange={e=>select(e.target.value)}>
        <option value="">Select column…</option>
        {d.columns.map((c,i)=><option key={c.key} value={c.key}
          disabled={!!c.quantity.trim() && !matches(signal,c.quantity)}>{columnTitle(d,i)}</option>)}
      </select>
    </label>
    <label className="field">Source unit
      <select aria-label={signal.label+" source unit"} disabled={index<0} value={unit}
        onChange={e=>updateSheet(setColumn(d,index,{unit:e.target.value}))}>
        <option value="">Unit…</option>
        {unit&&!signal.units.includes(unit)&&<option disabled value={unit}>{unit} ?</option>}
        {signal.units.map(u=><option key={u}>{u}</option>)}
      </select>
    </label>
    {header && header!==d.columns[index]?.name.trim()&&<p className="hint" style={{gridColumn:"1 / -1"}}>Original header: {header}</p>}
  </div>;
}

const flags = ["Noise floor","Instrument limit","Slippage","Damage","Drift","Nonmonotonic response"];
type Run = (task:()=>Promise<void>)=>Promise<void>;
type FormProps = Pick<Props,"updateSheet"|"sampleId"|"edit"> & {
  d:WbDataset; mode:Mode; initial?:RheologyConfig; specimens:Specimen[]; reload:()=>void;
  run:Run; complete:(entry:Entry)=>void;
};

function SweepForm({d,mode,initial,specimens,sampleId,reload,run,complete,edit,updateSheet}:FormProps) {
  const [p,set] = useState(()=>draft(d,mode,initial));
  const [plateau,pick] = useState(false);
  const [newSpecimen,label] = useState("");
  const amplitude = mode!=="frequency";
  const dataset = useMemo(()=>contractDataset(d,undefined,"workbook"),[d]);
  const n = dataset?.rows.length ?? 0;
  const preview = useMemo(()=>{
    if (!dataset) return {message:"Review workbook size and column limits."};
    if (!p.x || !p.storage || !p.loss) return {message:"Choose the three signals to inspect the sweep."};
    try {return {view:trace(dataset,mode,p.x,p.storage,p.loss)};}
    catch (e) {return {message:errorMessage(e)};}
  },[dataset,mode,p.x,p.storage,p.loss]);
  const region = useMemo(()=>{
    try {
      const r=selection(p,n), omitted=new Set(r.excluded_rows);
      const first=plateau?r.plateau_start_row:r.first_row, last=plateau?r.plateau_end_row:r.last_row;
      const selected=first && last ? preview.view?.rows.filter(i=>i>=first && i<=last && !omitted.has(i)) : [];
      return {selected,excluded:r.excluded_rows};
    } catch (e) {return {message:errorMessage(e)};}
  },[preview.view,n,plateau,p.first,p.last,p.start,p.end,p.excluded]);

  function select(rows:number[]) {
    if (!rows.length) return;
    const first=String(rows.reduce((a,b)=>Math.min(a,b))), last=String(rows.reduce((a,b)=>Math.max(a,b)));
    set(plateau?{...p,start:first,end:last}:{...p,first,last});
  }
  function toggle(row:number) {
    // Invalid manual bounds stay visible for correction. Never discard an
    // exclusion when moving the window or toggling a different point.
    if (!region.excluded || row<Number(p.first) || row>Number(p.last||n)) return;
    const omit=new Set(region.excluded);
    if(omit.has(row)) omit.delete(row); else omit.add(row);
    set({...p,excluded:[...omit].sort((a,b)=>a-b).join(", ")});
  }
  function analyze() {
    const {view}=preview;
    if (!view || !dataset) return;
    void run(async()=>{
      const saved = !d.dirty && d.saved;
      const source = saved ? (await api<{dataset:ContractDataset}>("/v2/numeric/datasets/"+saved.id)).dataset : dataset;
      const input = {dataset:source,config:config(p,view),title:d.title.trim()||"Untitled dataset"};
      const report = await api<RheologyRun>(ROOT+"/preview","POST",input);
      complete({report,input,requestId:newKey("rheo-")});
    });
  }
  function createSpecimen() {
    void run(async()=>{
      const specimen=await api<{id:string}>("/v2/samples/"+sampleId+"/specimens","POST",{label:newSpecimen.trim()});
      set({...p,specimen:specimen.id});label("");reload();
    });
  }
  const input=(key:keyof Omit<typeof p,"flags"|"trend">,title:string,placeholder?:string,type="number")=>
    <label className="field">{title}<input type={type} step={type==="number"?"any":undefined} value={p[key]}
      placeholder={placeholder} onChange={e=>set({...p,[key]:e.target.value})}/></label>;
  return <div className="th-layout">
    <section className="th-panel">
      <h3>Shear signals</h3>
      {(["x","storage","loss"] as const).map(key=><SignalMapping key={key} signal={signals[key==="x"?mode:key]}
        d={d} id={p[key]} map={id=>set({...p,[key]:id})} updateSheet={updateSheet}/>)}
      <p className="hint">Mapping sets blank workbook quantities. Match units to the source file. Use shear moduli only.{" "}
        <button className="link-button" onClick={()=>edit(d.key)}>Edit sheet</button></p>
      <h3>Measurement conditions</h3>
      <div className="sr-fields">
        {input("temperature","Temperature (°C)")}
        {amplitude?input("frequency","Frequency (Hz)"):input("strain","Shear strain (%)")}
        {input("geometry","Geometry ID",undefined,"text")}
        {input("state","Material state ID",undefined,"text")}
      </div>
      {sampleId?<><label className="field">Specimen
        <select value={p.specimen} onChange={e=>set({...p,specimen:e.target.value})}>
          <option value="">Unknown</option>
          {p.specimen && !specimens.some(s=>s.specimen_id===p.specimen)&&
            <option disabled value={p.specimen}>Check specimen · {p.specimen}</option>}
          {specimens.map(s=><option key={s.specimen_id} value={s.specimen_id}>{s.label} · {s.specimen_id.slice(0,6)}</option>)}
        </select>
      </label>
      <details><summary>New specimen in this sample</summary>
        <div className="th-condition">
          <label className="field">Specimen label<input value={newSpecimen} maxLength={200} onChange={e=>label(e.target.value)}/></label>
          <button className="subtle" disabled={!newSpecimen.trim()} onClick={createSpecimen}>Create</button>
        </div>
      </details></>:input("specimen","Specimen ID",undefined,"text")}
      <p className="hint">Missing conditions prevent LVR verification. Use one specimen and one temperature per sweep.</p>
      {amplitude&&<>
        <h3>Plateau screening</h3>
        <div className="sr-fields">
          {input("departure","Departure fraction")}
          {input("cv","Maximum plateau CV")}
        </div>
        <p className="hint">A fraction of 0.05 means a 5% departure from the reference G′.</p>
        <label className="th-check"><input type="checkbox" checked={p.trend}
          onChange={e=>set({...p,trend:e.target.checked})}/>Show the G′ slope across the reference plateau (OLS)</label>
        <details open={p.flags.length>0}><summary>Data quality flags ({p.flags.length})</summary>
          {[...new Set([...flags,...p.flags])].map(flag=><label key={flag} className="th-check">
            <input type="checkbox" checked={p.flags.includes(flag)} onChange={e=>set({...p,
              flags:e.target.checked?[...p.flags,flag]:p.flags.filter(v=>v!==flag)})}/>{flag}</label>)}
        </details>
      </>}
      <button className="primary" disabled={!preview.view || !!region.message} onClick={analyze}>Analyze sweep</button>
    </section>
    <section>
      {preview.view?<><div className="th-regions">
        <button className="subtle" aria-pressed={!plateau} onClick={()=>pick(false)}>Analysis region</button>
        {amplitude&&<button className="subtle" aria-pressed={plateau} onClick={()=>pick(true)}>Reference plateau</button>}
        <button className="link-button" onClick={()=>set({...p,first:"1",last:"",start:"",end:"",excluded:""})}>Reset rows</button>
      </div>
      <p className="hint">Editing the {plateau?"reference plateau":"analysis region"} in acquisition order. Exclusions apply within the analysis region.</p>
      <RheologyPreview view={preview.view} selected={region.selected??[]} excluded={region.excluded??[]} onRange={select} onPoint={toggle}/>
      <div className="sr-controls">{input("first","First row")}{input("last","Last row",String(n))}
        {input("excluded","Excluded rows","e.g. 4, 8","text")}</div>
      {amplitude&&<>
        <div className="sr-controls">{input("start","Plateau first row","Auto")}{input("end","Plateau last row","Auto")}
          <button className="link-button" onClick={()=>set({...p,start:"",end:""})}>Automatic plateau</button>
        </div>
        <p className="hint">Automatic screening uses the five lowest amplitudes. Select at least three reference points and leave higher amplitudes to test.</p>
      </>}
      {region.message&&<p role="alert" className="warning">{region.message}</p>}
      </>:<p className="th-placeholder">{preview.message}</p>}
    </section>
  </div>;
}

type Cursor = {origin:string; key:string; mode:Mode; rev?:number; entry?:Entry; initial?:RheologyConfig};
const identity=(entry:Entry)=>entry.report.id??entry.report.digest;
const temperature=(t:number|null)=>t==null?"Temperature unknown":fmt(t)+" °C";

export default function WorkbookRheology({visible,datasets,active,sampleId,setBusy,chooseLibrary,edit,
  updateSheet,saveSheet,loadSheets}:Props) {
  const [cursor,go]=useState<Cursor>({origin:active,key:active,mode:"strain"});
  const [pins,pin]=useState<Entry[]>([]);
  const [busy,working]=useState(false), [error,setError]=useState("");
  const [specimens,setSpecimens]=useState<Specimen[]>([]);
  const [saved,history]=useState<RheologySummary[]>([]);
  const [all,setAll]=useState(false), [reload,refresh]=useState(0);
  const scope=all?"":sampleId;
  const returned=useContext(WorkbookReturns);
  useEffect(()=>{
    go(old=>visible && old.origin===active?old:{origin:active,key:active,mode:visible?old.mode:"strain"});
    setError("");
  },[visible,active]);
  useEffect(()=>{
    if(!visible) return;
    let live=true;
    history([]);
    api<RheologySummary[]>(ROOT+"/runs"+(scope?"?sample_id="+encodeURIComponent(scope):""))
      .then(items=>{if(live) history(items);}).catch(e=>{if(live) setError(errorMessage(e));});
    return ()=>{live=false;};
  },[visible,scope,reload,returned]);
  useEffect(()=>{
    let live=true;
    setSpecimens([]);
    if (visible && sampleId) api<{specimens:Specimen[]}>("/v2/samples/"+sampleId+"/profile")
      .then(p=>{if(live) setSpecimens(p.specimens);}).catch(e=>{if(live) setError(errorMessage(e));});
    return ()=>{live=false;};
  },[visible,sampleId,reload,returned]);
  if(!visible) return null;

  // Workbook's Library drawer can also activate a sheet while this panel is open.
  const key=cursor.origin===active?cursor.key:active;
  const d=datasets.find(s=>s.key===key)??datasets[0];
  const current=d && d.key===cursor.key && cursor.origin===active;
  const {mode}=cursor, entry=current && cursor.rev===d.rev?cursor.entry:undefined, report=entry?.report;
  const stored=!!entry && pins.some(p=>identity(p)===identity(entry));
  const overlays=pins.filter(p=>entry && identity(p)!==identity(entry) && p.report.results.x_unit===entry.report.results.x_unit);
  async function run(task:()=>Promise<void>){
    working(true);setBusy(true);setError("");
    try {await task();} catch (e) {setError(errorMessage(e));setBusy(false,errorMessage(e));}
    finally {working(false);setBusy(false);}
  }
  function focus(sheet:string,next=mode) {
    setError("");go({origin:active,key:sheet,mode:next});
  }
  function open(id:string) {
    if(!id) return;
    void run(async()=>{
      const revision=await api<RheologyRun>(ROOT+"/runs/"+id);
      if(!revision.dataset_id) throw Error("This revision is missing its source dataset.");
      const [sheet]=await loadSheets([revision.dataset_id]);
      go({origin:sheet.key,key:sheet.key,mode:modeOf(revision.config),rev:sheet.rev,entry:{report:revision}});
    });
  }
  function save() {
    if(!report || !entry || !d) return;
    if(!sampleId){chooseLibrary();return;}
    void run(async()=>{
      if(d.saved && !d.dirty && d.saved.sampleId!==sampleId)
        throw Error("Select the source dataset’s sample in Library to save a revision.");
      const specimen=report.config.conditions.specimen_id;
      if(specimen && !specimens.some(s=>s.specimen_id===specimen))
        throw Error("Adjust this analysis and select a specimen from the destination sample.");
      const dataset_id=await saveSheet(d);
      const revision=await api<RheologyRun>(ROOT+"/save","POST",{dataset_id,config:report.config,
        digest:report.digest,request_id:entry.requestId,title:report.title});
      const next={report:revision};
      pin(old=>old.map(p=>identity(p)===identity(entry)?next:p));
      go({...cursor,entry:next});refresh(i=>i+1);
    });
  }

  return <fieldset className="sr th-work" aria-label="Rheology workbook analysis" disabled={busy}>
    <div className="sr-title">
      <h2>Oscillatory rheology</h2>
      <label className="field">Workbook dataset<select aria-label="Rheology dataset" value={d?.key??""} onChange={e=>focus(e.target.value)}>
        {datasets.map(s=><option key={s.key} value={s.key}>{s.title}</option>)}
      </select></label>
      <label className="field">Sweep<select aria-label="Rheology method" value={mode} onChange={e=>focus(d?.key??"",e.target.value as Mode)}>
        {Object.entries(methods).map(([v,name])=><option key={v} value={v}>{name}</option>)}
      </select></label>
      <label className="field">Saved revisions<select aria-label="Saved rheology results"
        value={saved.some(s=>s.id===report?.id)?report?.id??"":""} onChange={e=>open(e.target.value)}>
        <option value="">Open revision…</option>
        {saved.map(s=><option key={s.id} value={s.id}>
          {s.sample_name} · {s.title} · {s.method==="frequency_sweep"?"Frequency":"Amplitude"} · {temperature(s.temperature_c)} · {s.id.slice(0,8)}
        </option>)}
      </select></label>
      {sampleId&&<label className="th-check"><input type="checkbox" checked={all} onChange={e=>setAll(e.target.checked)}/>All samples</label>}
    </div>
    {error&&<p role="alert" className="warning">{error}</p>}
    {!d?<p>Open a saved revision, or return to the workbook to import a sweep.</p>:
      !entry || !report?<SweepForm key={d.key+mode} d={d} mode={mode} initial={current && cursor.rev===d.rev?cursor.initial:undefined}
        updateSheet={updateSheet} sampleId={sampleId} specimens={specimens} reload={()=>refresh(i=>i+1)} edit={edit} run={run}
        complete={result=>go({origin:active,key:d.key,mode,rev:d.rev,entry:result})}/>:
      <div className="th-layout">
        <section>
          <RheologyReview key={identity(entry)} report={report}
            adjust={()=>{go({...cursor,entry:undefined,initial:report.config});setError("");}}
            save={save} sampleId={sampleId}/>
        </section>
        <section>
          <RheologyPlot reports={[report,...overlays.map(p=>p.report)]}/>
          <div className="sr-actions"><button className="subtle" disabled={stored}
            onClick={()=>pin([...pins,entry])}>{stored?"Pinned":"Pin for comparison"}</button></div>
          <Observations key={identity(entry)} report={report}/>
          {mode==="frequency"&&<Compatibility key={"lvr"+identity(entry)} entry={entry} pins={pins} saved={saved} run={run}/>}
        </section>
      </div>}
    {!!pins.length&&<div className="th-compare">
      <h3>Comparison</h3>
      <p className="hint">Open or analyze a second sweep with the same axis to overlay it. Compare measurement conditions before interpreting differences.</p>
      {pins.map(p=>{
        const r=p.report, c=r.config.conditions;
        return <div key={identity(p)} className="sr-line">
          <strong>{r.sample_name||"Quick Analysis"} · {r.title}</strong>
          <span>{methods[modeOf(r.config)]} · {temperature(c.temperature_c)}
            {c.frequency_hz!=null&&" · "+fmt(c.frequency_hz)+" Hz"}{c.strain_percent!=null&&" · "+fmt(c.strain_percent)+" %"}</span>
          {unitProblem(r.unit_evidence)&&<UnitNote evidence={r.unit_evidence}/>}
          <span>{c.specimen_id||"Unknown specimen"} · {c.geometry_id||"Unknown geometry"} · {c.material_state_id||"Unknown state"}</span>
          {report&&report.results.x_unit!==r.results.x_unit&&<span>Different axis · hidden</span>}
          <button className="link-button" onClick={()=>pin(pins.filter(other=>other!==p))}>Unpin</button>
        </div>;
      })}
    </div>}
    {busy&&<p role="status">Working…</p>}
  </fieldset>;
}
