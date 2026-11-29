import {useEffect,useRef,useState} from "react";
import Plot from "react-plotly.js";
import {api,errorMessage} from "./api";
import {SourceConfig,Window,Parent,Verdict,isStale,isPendingSource,reusableUpload,verdictFor,configFromRecord,keepParent,saveBody,traceBody,traceSettingsMatch} from "./thermalBinding";

type Direction="heating"|"cooling";
type Pick="window"|"glassy"|"transition";
type Rows={row_start:number;row_end:number};
type Segment={segment_index:number;direction:string;row_start:number;row_end:number;n_points:number;
  temperature_start_c:number;temperature_end_c:number};
type Trace={file_id:string;source_sha256:string;n_rows:number;csv_line:number[];trace:Record<string,number[]>;
  input_temperature_unit:"C"|"K"|null;temperature_conversion:string|null;trailing_empty:"refuse"|"exclude";
  excluded_trailing_rows:{first_csv_line:number;last_csv_line:number;count:number}|null;
  segments:Segment[];segmenter:{version:string;reversal_threshold_c:number;note:string}};
type Peak={temperature_c:number|null;value:number|null;row_index:number|null;csv_line:number|null;
  is_interior:boolean;is_unique:boolean};
type Onset={valid:boolean;onset_temperature_c:number|null;reason:string|null;caveat:string;
  glassy:{r_squared:number|null;n_points:number};transition:{r_squared:number|null;n_points:number}};
type Saved={analysis_id:string;file_id:string;method:string;parent_id:string|null;label:string|null;source_sha256:string;algorithm_version:string;
  created_at:string;config:Record<string,any>;results:Record<string,any>};

const num=(v:number|null|undefined,digits=2)=>v==null?"not captured":v.toFixed(digits);

export default function ThermalWorkspace({measurementId,technique}:{measurementId:string;technique:"DMA"|"DSC"}) {
  const dma=technique==="DMA";
  const [file,setFile]=useState<File|null>(null);
  const [inputKey,setInputKey]=useState(0);
  // Every picker change gets a fresh token; metadata (name/size/mtime) never identifies file bytes.
  const selections=useRef(0);
  const [selToken,setSelToken]=useState<number|null>(null);
  // Token of the selection that produced the confirmed trace (null when restored from a stored record).
  const [loadedToken,setLoadedToken]=useState<number|null>(null);
  // Stored-but-not-yet-plotted upload kept apart from the confirmed trace so a retry does not re-upload.
  const [uploaded,setUploaded]=useState<{token:number;file_id:string}|null>(null);
  const [cols,setCols]=useState({temperature_c:"",a:"",b:""});
  const [temperatureUnit,setTemperatureUnit]=useState<SourceConfig["temperature_unit"]>(null);
  const [trailingEmpty,setTrailingEmpty]=useState<SourceConfig["trailing_empty"]>("refuse");
  const [modulusUnit,setModulusUnit]=useState("Pa");
  const [heatUnit,setHeatUnit]=useState("mW");
  const [scanRate,setScanRate]=useState("");
  const [threshold,setThreshold]=useState(5);
  // The trace and the source it was parsed with are set together, only after a successful load.
  const [trace,setTrace]=useState<Trace|null>(null);
  const [bound,setBound]=useState<SourceConfig|null>(null);
  const [xAxis,setXAxis]=useState<"row"|"temperature">("row");
  const [pick,setPick]=useState<Pick>("window");
  const [window_,setWindow]=useState<Window|null>(null);
  const [glassy,setGlassy]=useState<Rows|null>(null);
  const [transition,setTransition]=useState<Rows|null>(null);
  const [selection,setSelection]=useState<Rows|null>(null);
  const [useOnset,setUseOnset]=useState(false);
  const [parent,setParent]=useState<Parent|null>(null);
  const [label,setLabel]=useState("");
  const [history,setHistory]=useState<Saved[]>([]);
  const [active,setActive]=useState<Saved|null>(null);
  const [verdict,setVerdict]=useState<Verdict|null>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const base="/measurements/"+measurementId+"/thermal/workspace";
  const columns=():Record<string,string>=>dma?{temperature_c:cols.temperature_c,storage_modulus:cols.a,loss_modulus:cols.b}
    :{temperature_c:cols.temperature_c,heat_flow:cols.a};
  const form=(file_id:string):SourceConfig=>({file_id,columns:columns(),reversal_threshold_c:threshold,
    modulus_unit:modulusUnit,heat_flow_unit:heatUnit,scan_rate_c_min:!dma&&scanRate!==""?Number(scanRate):null,
    temperature_unit:temperatureUnit,trailing_empty:trailingEmpty});
  const pending=isPendingSource(loadedToken,selToken);
  const stale=pending||isStale(bound,form(bound?.file_id??""));
  async function run(task:()=>Promise<void>){
    setBusy(true);setError("");
    try{await task();}catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  const refresh=async()=>setHistory(await api<Saved[]>(base+"/analyses"));
  useEffect(()=>{let live=true;
    api<Saved[]>(base+"/analyses").then(h=>{if(live)setHistory(h);}).catch(e=>{if(live)setError(errorMessage(e));});
    return()=>{live=false;};},[measurementId]);
  function showRecord(record:Saved|null){setActive(record);setVerdict(null);}
  function invalidate(){
    setTrace(null);setBound(null);setSelection(null);setWindow(null);setGlassy(null);setTransition(null);
    setUseOnset(false);showRecord(null);
  }
  /** Returns true only if the trace parsed; on failure nothing from an earlier source stays selectable. */
  async function load(cfg:SourceConfig):Promise<boolean>{
    invalidate();
    try{
      const result=await api<Trace>(base+"/trace","POST",traceBody(cfg));
      if(!traceSettingsMatch(cfg,result))throw Error("The server did not confirm the selected temperature unit and trailing-row policy. No trace is bound.");
      setTrace(result);setBound(cfg);setParent(p=>keepParent(p,cfg));return true;
    }catch(e){setParent(null);throw e;}
  }
  function pickFile(f:File|null){
    setFile(f);setSelToken(f?++selections.current:null);
    setUploaded(null);                                   // a new selection never inherits an earlier upload
    if(f){setTemperatureUnit(null);setTrailingEmpty("refuse");}
  }
  async function open(){
    if(!file||selToken===null||temperatureUnit===null)return;
    const token=selToken;
    await run(async()=>{
      invalidate();setLoadedToken(null);                 // nothing from an earlier source stays selectable
      let id=reusableUpload(uploaded,token);
      if(!id){
        const form_=new FormData();form_.append("file",file);
        id=(await api<{file_id:string}>(base+"/files","POST",form_)).file_id;
        setUploaded({token,file_id:id});
      }
      await load(form(id));setLoadedToken(token);await refresh();
    });
  }
  async function replot(){
    if(!bound||temperatureUnit===null)return;
    await run(async()=>{await load(form(bound.file_id));});
  }
  function onSelected(event:any){
    const rows:number[]=(event?.points||[]).map((p:any)=>p.pointIndex).filter((v:any)=>Number.isInteger(v));
    if(rows.length<2){setSelection(null);return;}
    setSelection({row_start:Math.min(...rows),row_end:Math.max(...rows)});
  }
  function applySelection(){
    if(!selection||!trace)return;
    if(pick==="glassy")setGlassy(selection);
    else if(pick==="transition")setTransition(selection);
    else{
      const t=trace.trace.temperature_c;
      setWindow({...selection,direction:t[selection.row_end]>=t[selection.row_start]?"heating":"cooling"});
    }
  }
  function useSegment(s:Segment){
    if(s.direction==="heating"||s.direction==="cooling")
      setWindow({row_start:s.row_start,row_end:s.row_end,direction:s.direction});
  }
  async function analyze(){
    if(!window_||!bound||stale||bound.temperature_unit===null)return;
    await run(async()=>{
      const onset=useOnset&&glassy&&transition?{glassy,transition}:null;
      const saved=await api<Saved>(base+"/analyses","POST",saveBody(bound,dma,window_,onset,parent,label));
      showRecord(saved);setParent(null);await refresh();
    });
  }
  async function verify(){
    if(!active)return;
    const requested=active.analysis_id;
    await run(async()=>{
      const v=await api<{reproduced:boolean}>("/thermal/workspace/analyses/"+requested+"/verify");
      setVerdict({analysis_id:requested,text:v.reproduced?"Recomputed from the original file: identical.":"Recomputation differs from the stored record."});
    });
  }
  /** Restore the exact stored source first; the revision is enabled only after that trace loads. */
  async function reanalyzeFrom(record:Saved){
    await run(async()=>{
      const cfg=configFromRecord(record),c=record.config;
      setCols(dma?{temperature_c:cfg.columns.temperature_c,a:cfg.columns.storage_modulus,b:cfg.columns.loss_modulus}
        :{temperature_c:cfg.columns.temperature_c,a:cfg.columns.heat_flow,b:""});
      setModulusUnit(cfg.modulus_unit);setHeatUnit(cfg.heat_flow_unit);
      setTemperatureUnit(cfg.temperature_unit);setTrailingEmpty(cfg.trailing_empty);
      setScanRate(cfg.scan_rate_c_min==null?"":String(cfg.scan_rate_c_min));setThreshold(cfg.reversal_threshold_c);
      pickFile(null);setInputKey(k=>k+1);setLoadedToken(null);
      if(!await load(cfg))return;
      const w2=dma?c.onset_windows:c.midpoint_windows&&{glassy:c.midpoint_windows.pre,transition:c.midpoint_windows.post};
      setWindow(c.window);setGlassy(w2?.glassy||null);setTransition(w2?.transition||null);
      setUseOnset(!!w2);setParent({id:record.analysis_id,file_id:record.file_id});showRecord(record);
    });
  }
  const t=trace?.trace.temperature_c||[];
  const rows=trace?t.map((_,i)=>i):[];
  const xs=xAxis==="row"?rows:t;
  const shapes:any[]=[];
  const band=(r:Rows|null,color:string)=>{if(r&&trace)shapes.push({type:"rect",xref:"x",yref:"paper",y0:0,y1:1,
    x0:xAxis==="row"?r.row_start:Math.min(t[r.row_start],t[r.row_end]),
    x1:xAxis==="row"?r.row_end:Math.max(t[r.row_start],t[r.row_end]),fillcolor:color,opacity:.18,line:{width:0}});};
  band(window_,"#2f7dd1");band(glassy,"#2e9e5b");band(transition,"#d9822b");
  const series:any[]=!trace?[]:dma
    ?[{x:xs,y:trace.trace.storage_modulus,name:"E′ (raw column)",type:"scattergl",mode:"markers",marker:{size:3}},
      {x:xs,y:trace.trace.loss_modulus,name:"E″ (raw column)",type:"scattergl",mode:"markers",marker:{size:3}}]
    :[{x:xs,y:trace.trace.heat_flow,name:"Heat flow (raw column)",type:"scattergl",mode:"markers",marker:{size:3}}];
  const r=active?.results;
  return <section className="card" aria-label="Thermal analysis workspace">
    <div className="card-head"><h2>{technique} workspace</h2><span className="tag">thermal_workspace_v1</span></div>
    <p className="muted">Pick the file, say which CSV columns mean what, confirm a heating or cooling window, and save it.
      Every save is a new immutable record linked to the original file’s SHA-256; nothing is assigned automatically.</p>
    <div className="controls">
      <label className="field">CSV file<input key={inputKey} type="file" accept=".csv,text/csv" onChange={e=>pickFile(e.target.files?.[0]||null)}/></label>
      <label className="field">Temperature column<input value={cols.temperature_c} onChange={e=>setCols({...cols,temperature_c:e.target.value})}/></label>
      <label className="field">Input temperature unit<select value={temperatureUnit??""}
        disabled={busy} onChange={e=>setTemperatureUnit(e.target.value==="C"||e.target.value==="K"?e.target.value:null)}>
        <option value="">Select unit / legacy unknown</option><option value="C">°C (Celsius)</option><option value="K">K (Kelvin)</option>
      </select></label>
      <label className="field">Incomplete trailing rows<select value={trailingEmpty} disabled={busy}
        onChange={e=>setTrailingEmpty(e.target.value==="exclude"?"exclude":"refuse")}>
        <option value="refuse">Refuse incomplete data</option><option value="exclude">Exclude final incomplete block only</option>
      </select></label>
      <label className="field">{dma?"E′ column":"Heat-flow column"}<input value={cols.a} onChange={e=>setCols({...cols,a:e.target.value})}/></label>
      {dma&&<label className="field">E″ column<input value={cols.b} onChange={e=>setCols({...cols,b:e.target.value})}/></label>}
      {dma?<label className="field">Modulus unit<select value={modulusUnit} onChange={e=>setModulusUnit(e.target.value)}>
          {["Pa","kPa","MPa","GPa"].map(u=><option key={u}>{u}</option>)}</select></label>
        :<><label className="field">Heat-flow unit<select value={heatUnit} onChange={e=>setHeatUnit(e.target.value)}>
          {["mW","W","W/g","mW/mg"].map(u=><option key={u}>{u}</option>)}</select></label>
          <label className="field">Scan rate (°C/min, optional)<input type="number" min=".001" step=".5" value={scanRate} onChange={e=>setScanRate(e.target.value)}/></label></>}
      <label className="field">Reversal threshold (°C)<input type="number" min=".01" step=".5" value={threshold} onChange={e=>setThreshold(Number(e.target.value))}/></label>
      <button className="primary" disabled={busy||!file||temperatureUnit===null||!cols.temperature_c||!cols.a||(dma&&!cols.b)||!(threshold>0)} onClick={open}>Store file and plot</button>
      {bound&&!pending&&<button className={stale?"primary":"subtle"} disabled={busy||temperatureUnit===null||!(threshold>0)||!cols.temperature_c||!cols.a||(dma&&!cols.b)} onClick={replot}>
        {stale?"Replot with these settings (required before saving)":"Re-propose segments"}</button>}
    </div>
    {busy&&<p className="loading">Working…</p>}
    {error&&<p className="warning" role="alert">{error}</p>}
    {trace&&<>
      <p className="hint">Original file SHA-256 <code>{trace.source_sha256}</code> · {trace.n_rows} rows ·
        segments proposed by <code>{trace.segmenter.version}</code> from the temperature column only (threshold {trace.segmenter.reversal_threshold_c} °C).</p>
      {trace.input_temperature_unit===null?<p className="warning" role="status">Historical Celsius interpretation; the original unit was not declared.
        To save a revision, explicitly choose the input unit and replot.</p>:<p className="hint">Declared input: {trace.input_temperature_unit==="K"?"Kelvin (converted to °C)":"Celsius (identity conversion)"}. Plot temperature is in °C.</p>}
      {trace.excluded_trailing_rows&&<p className="warning" role="status">
        Excluded {trace.excluded_trailing_rows.count} incomplete trailing rows (CSV lines {trace.excluded_trailing_rows.first_csv_line}–{trace.excluded_trailing_rows.last_csv_line}). Raw file unchanged; this choice is pinned in the saved analysis.</p>}
      {pending&&<p className="warning" role="status">A different CSV file is selected but not stored or plotted. The plot below still shows the previous source;
        saving is disabled until you click “Store file and plot” and re-confirm the window.</p>}
      {stale&&!pending&&<p className="warning" role="status">Source settings (column mapping, units, incomplete-row policy, scan rate or threshold) differ from the plot above.
        Saving is disabled until you replot with the current settings and re-confirm the window.</p>}
      <p className="hint">This plot and any record you save use: {bound?Object.entries(bound.columns).map(([k,v])=>`${k}=“${v}”`).join(", "):""}
        {dma?` · modulus unit ${bound?.modulus_unit}`:` · heat-flow unit ${bound?.heat_flow_unit}${bound?.scan_rate_c_min==null?" · scan rate not supplied":` · scan rate ${bound.scan_rate_c_min} °C/min`}`}.</p>
      <div className="controls">{trace.segments.map(s=><button key={s.segment_index} className="subtle"
        disabled={s.direction!=="heating"&&s.direction!=="cooling"}
        onClick={()=>useSegment(s)}>Segment {s.segment_index+1}: {s.direction}, rows {s.row_start}–{s.row_end} ({s.temperature_start_c.toFixed(1)}→{s.temperature_end_c.toFixed(1)} °C)</button>)}</div>
      <div className="controls">
        <label className="field">Plot x-axis<select value={xAxis} onChange={e=>setXAxis(e.target.value as "row"|"temperature")}>
          <option value="row">Row index</option><option value="temperature">Temperature</option></select></label>
        <label className="field">Box-select sets<select value={pick} onChange={e=>setPick(e.target.value as Pick)}>
          <option value="window">Analysis window</option>
          <option value="glassy">{dma?"Glassy baseline (onset)":"Pre-transition baseline (Tg midpoint)"}</option><option value="transition">{dma?"Transition tangent (onset)":"Post-transition baseline (Tg midpoint)"}</option></select></label>
        <button className="subtle" disabled={!selection} onClick={applySelection}>
          Apply selection{selection?` (rows ${selection.row_start}–${selection.row_end})`:""}</button>
        <label className="field">Direction<select value={window_?.direction??"heating"} disabled={!window_}
          onChange={e=>window_&&setWindow({...window_,direction:e.target.value as Direction})}>
          <option value="heating">heating</option><option value="cooling">cooling</option></select></label>
        <label className="field">Window rows<input readOnly value={window_?`${window_.row_start}–${window_.row_end}`:"not chosen"}/></label>
      </div>
      <Plot data={series} layout={{autosize:true,dragmode:"select",selectdirection:"h",shapes,
        margin:{l:75,r:20,t:20,b:65},legend:{orientation:"h"},
        xaxis:{title:{text:xAxis==="row"?"Row index (0-based data rows)":"Temperature (°C)"}},
        yaxis:{title:{text:dma?"Raw column values (unit chosen above)":"Heat flow ("+(bound?.heat_flow_unit??heatUnit)+")"},type:dma?"log":"linear"}} as any}
        onSelected={onSelected} onDeselect={()=>setSelection(null)}
        useResizeHandler style={{width:"100%",height:380}} config={{responsive:true,displaylogo:false}}/>
      <p className="hint">Blue = analysis window{dma?", green = glassy baseline, orange = transition tangent":", green = pre-transition baseline, orange = post-transition baseline"}. The temperature axis uses °C under the pinned input interpretation; modulus and heat-flow columns are shown in their raw units.</p>
      <label className="figure-check"><input type="checkbox" checked={useOnset} onChange={e=>setUseOnset(e.target.checked)}/>
        {dma?"Also compute the E′ onset from my two windows (glassy rows":"Also compute the Tg midpoint from my two baselines (pre rows"} {glassy?`${glassy.row_start}–${glassy.row_end}`:"–"}, {dma?"transition rows":"post rows"} {transition?`${transition.row_start}–${transition.row_end}`:"–"})</label>
      {!dma&&<p className="warning">DSC: Tg is the half-step-height midpoint between two baselines you select (no onset, no enthalpy). Without both baselines only the maximum heat-flow slope is reported.</p>}
      <div className="controls">
        <label className="field">Label (optional)<input maxLength={120} value={label} onChange={e=>setLabel(e.target.value)}/></label>
        <button className="primary" disabled={busy||stale||!window_||bound?.temperature_unit==null||(useOnset&&(!glassy||!transition))} onClick={analyze}>
          {parent?"Save as new revision of the selected record":"Save analysis (new immutable record)"}</button>
      </div>
    </>}
    {active&&r&&<div className="profile-analysis">
      <h3>{active.label||"Analysis"} · {r.window.direction} rows {r.window.row_start}–{r.window.row_end} ({r.window.n_points} points, CSV lines {r.window.csv_line_first}–{r.window.csv_line_last})</h3>
      <p className="hint">Record <code>{active.analysis_id}</code>{active.parent_id&&<> · revises <code>{active.parent_id}</code></>} · file SHA-256 <code>{active.source_sha256}</code></p>
      {active.config.temperature_unit==null?<p className="warning">Input temperature unit was not declared (historical Celsius interpretation).</p>:
        <p className="hint">Declared input unit: {active.config.temperature_unit}; conversion: {active.config.temperature_conversion}.</p>}
      {active.config.excluded_trailing_rows&&<p className="warning">Pinned incomplete trailing block: {active.config.excluded_trailing_rows.count} rows excluded, original CSV retained.</p>}
      {dma?<>
        <p className="muted">T<sub>α</sub> (observed tan δ peak; not Tg): {r.tan_delta_peak.temperature_c==null?"not captured (no unique interior maximum)":
          `${num(r.tan_delta_peak.temperature_c)} °C, tan δ ${num(r.tan_delta_peak.value,3)} at row ${r.tan_delta_peak.row_index} (CSV line ${r.tan_delta_peak.csv_line})`}</p>
        <p className="muted">Observed E″ peak: {r.loss_modulus_peak.temperature_c==null?"not captured":`${num(r.loss_modulus_peak.temperature_c)} °C at row ${r.loss_modulus_peak.row_index}`}</p>
        {r.storage_modulus_onset&&(r.storage_modulus_onset as Onset).valid&&<p className="muted">E′ onset (tangent intersection of your two windows): {num((r.storage_modulus_onset as Onset).onset_temperature_c)} °C ·
          R² {num((r.storage_modulus_onset as Onset).glassy.r_squared,4)} / {num((r.storage_modulus_onset as Onset).transition.r_squared,4)}</p>}
        {r.storage_modulus_onset&&!(r.storage_modulus_onset as Onset).valid&&<p className="warning">No onset reported: {(r.storage_modulus_onset as Onset).reason}</p>}
        {r.storage_modulus_onset&&<p className="hint">{(r.storage_modulus_onset as Onset).caveat}</p>}
        <Plot data={[{x:r.temperature_c,y:r.storage_modulus_pa,name:"E′",type:"scatter",mode:"lines"},
          {x:r.temperature_c,y:r.loss_modulus_pa,name:"E″",type:"scatter",mode:"lines"},
          {x:r.temperature_c,y:r.tan_delta,name:"tan δ",type:"scatter",mode:"lines",yaxis:"y2"}] as any}
          layout={{autosize:true,margin:{l:75,r:60,t:20,b:65},legend:{orientation:"h"},
            xaxis:{title:{text:"Temperature (°C)"}},yaxis:{title:{text:"Modulus (Pa)"},type:"log"},
            yaxis2:{title:{text:"tan δ"},overlaying:"y",side:"right"}} as any}
          useResizeHandler style={{width:"100%",height:340}} config={{responsive:true,displaylogo:false}}/>
      </>:<>
        <p className="muted">Largest |dQ/dT| in this window at {num(r.max_abs_heat_flow_slope.temperature_c)} °C (row {r.max_abs_heat_flow_slope.row_index}) — not a Tg.
          Heat-flow sign convention: {r.heat_flow_sign_convention}.</p>
        {r.dsc_midpoint&&(r.dsc_midpoint.valid
          ?<p className="muted">Tg (midpoint, half step height): {num(r.dsc_midpoint.midpoint_temperature_c)} °C · step {num(r.dsc_midpoint.step_height,4)} {r.dsc_midpoint.step_height_unit} ·
            baseline R² {num(r.dsc_midpoint.pre.r_squared,4)} / {num(r.dsc_midpoint.post.r_squared,4)}</p>
          :<p className="warning">No Tg midpoint reported: {r.dsc_midpoint.reason}</p>)}
        {r.dsc_midpoint&&<p className="hint">{r.dsc_midpoint.caveat}</p>}
        <Plot data={[{x:r.temperature_c,y:r.heat_flow,name:"Heat flow",type:"scatter",mode:"lines"}] as any}
          layout={{autosize:true,margin:{l:75,r:20,t:20,b:65},xaxis:{title:{text:"Temperature (°C)"}},
            yaxis:{title:{text:"Heat flow ("+r.heat_flow_unit+")"}}} as any}
          useResizeHandler style={{width:"100%",height:340}} config={{responsive:true,displaylogo:false}}/>
      </>}
      <p className="warning">{String(r.warning)}</p>
      <div className="controls"><button className="subtle" disabled={busy} onClick={verify}>Verify against original file</button>
        <button className="subtle" disabled={busy||technique!==(active.method==="temperature_ramp"?"DMA":"DSC")} onClick={()=>reanalyzeFrom(active)}>Start a revision from this record</button></div>
      {verdictFor(verdict,active.analysis_id)&&<p className="hint">{verdictFor(verdict,active.analysis_id)}</p>}
    </div>}
    {history.length>0&&<details><summary>{history.length} saved workspace record{history.length===1?"":"s"}</summary>
      {history.map(h=><div key={h.analysis_id} className="controls">
        <button className="subtle" disabled={busy} onClick={()=>showRecord(h)}>{h.label||h.analysis_id.slice(0,8)} · {h.config.window.direction} {h.config.window.row_start}–{h.config.window.row_end}{h.parent_id?" · revision":""}</button></div>)}</details>}
  </section>;
}
