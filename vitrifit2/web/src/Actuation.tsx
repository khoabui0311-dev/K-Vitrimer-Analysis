import {useEffect,useState} from "react";
import Plot from "react-plotly.js";
import type {Data} from "plotly.js";
import {api,errorMessage} from "./api";

const base="/actuation";
type SourceFile={file_id:string;filename:string;sha256:string};
type Measurement={measurement_id:string;project_name:string;sample_name:string;specimen_label:string;
  conditions:Record<string,unknown>;files:SourceFile[]};
type Source=SourceFile&{project_name:string;sample_name:string;specimen_label:string;measurement_id:string;conditions:Record<string,unknown>};
type Mapping={sheet:string|null;delimiter:string;decimal:string;first_row:number;last_row:number;
  time_column:number;temperature_column:number;length_column:number;time_unit:string;temperature_unit:string;length_unit:string};
type Point={index:number;source_row:number;time_s:number;temperature_c:number;length_mm:number};
type Trace={source:Source;mapping:Mapping;points:Point[];skipped_blank_rows:number[];trace_digest:string};
type Inspection={source:Source;sheets:string[];sheet:string|null;last_row:number;rows:{row:number;cells:string[]}[]};
type Cycle={number:number;start:number;hot:number;end:number;included:boolean;reason:string;cumulative_hold_h:number|null};
type CycleResult=Cycle&{cold_start:Point;hot_endpoint:Point;cold_end:Point;cold_reference_contraction_pct:number;
  hot_reference_amplitude_pct:number;cold_end_drift_pct:number;retention_pct:number|null;duration_s:number};
type Kind="continuous_cycles"|"thermal_stability";
type Draft={file_id:string;mapping:Mapping;expected_trace_digest:string;series_kind:Kind;cycles:Cycle[]};
type Report={trace:Trace;series_kind:Kind;cycles:CycleResult[];preview_digest:string;warnings:string[];limitations:string[];
  summary:{included_count:number;excluded_count:number;first_included_cycle:number;mean_cold_reference_contraction_pct:number;
    min_cold_reference_contraction_pct:number;max_cold_reference_contraction_pct:number}};
type Saved=Report&{id:string;name:string;created_at:string};
type History={id:string;name:string;created_at:string;file_id:string};
const defaults:Mapping={sheet:null,delimiter:",",decimal:".",first_row:2,last_row:2,time_column:1,temperature_column:2,length_column:3,
  time_unit:"s",temperature_unit:"C",length_unit:"mm"};
const fmt=(n:number|null|undefined)=>typeof n==="number"&&Number.isFinite(n)?Number(n.toPrecision(6)).toString():"—";
const label=(m:Measurement)=>[m.project_name,m.sample_name,m.specimen_label,m.measurement_id.slice(0,8)].join(" · ");
const config={displaylogo:false,responsive:true};
const blankCycle=(n:number,start:number):Cycle=>({number:n,start,hot:start+1,end:start+2,included:true,reason:"",cumulative_hold_h:null});

function TracePlot({trace,cycles}:{trace:Trace;cycles:Cycle[]}){
  const points=trace.points;
  const endpts=cycles.flatMap(c=>[c.start,c.hot,c.end]).map(i=>points[i-1]).filter(Boolean);
  const data:Data[]=[
    {x:points.map(p=>p.time_s),y:points.map(p=>p.length_mm),type:"scattergl",mode:"lines+markers",
      marker:{size:3},name:"Absolute length",customdata:points.map(p=>[p.index,p.source_row,p.temperature_c]),
      hovertemplate:"Observation %{customdata[0]} · source row %{customdata[1]}<br>%{x} s · %{y} mm<br>%{customdata[2]} °C<extra></extra>"},
    {x:points.map(p=>p.time_s),y:points.map(p=>p.temperature_c),type:"scattergl",mode:"lines",name:"Temperature",yaxis:"y2",
      line:{color:"#d48234"},customdata:points.map(p=>[p.index,p.source_row]),
      hovertemplate:"Observation %{customdata[0]} · source row %{customdata[1]}<br>%{x} s · %{y} °C<extra></extra>"},
    {x:endpts.map(p=>p.time_s),y:endpts.map(p=>p.length_mm),type:"scatter",mode:"markers",name:"Selected cycle endpoints",
      marker:{size:9,color:"#278565",symbol:"diamond"},text:endpts.map(p=>"Observation "+p.index+" · row "+p.source_row)}
  ];
  return <Plot data={data} layout={{autosize:true,height:380,margin:{l:64,r:64,t:35,b:55},
    xaxis:{title:{text:"Measured time (s)"}},yaxis:{title:{text:"Absolute length (mm)"}},
    yaxis2:{title:{text:"Temperature (°C)"},side:"right",overlaying:"y",showgrid:false},legend:{orientation:"h",y:1.12}}}
    config={config} style={{width:"100%"}} useResizeHandler/>;
}

function CycleResultPanel({report}:{report:Report}){
  const [cycleNo,setCycleNo]=useState(report.cycles[0].number);
  const c=report.cycles.find(c=>c.number===cycleNo)??report.cycles[0];
  const pts=report.trace.points.slice(c.start-1,c.end);
  const heating=pts.slice(0,c.hot-c.start+1),cooling=pts.slice(c.hot-c.start);
  const contraction=(p:Point)=>100*(c.cold_start.length_mm-p.length_mm)/c.cold_start.length_mm;
  const included=report.cycles.filter(c=>c.included),excluded=report.cycles.filter(c=>!c.included);
  const x=(c:CycleResult)=>report.series_kind==="thermal_stability"?c.cumulative_hold_h:c.number;
  const renderLeg=(p:Point[],name:string,color:string):Data=>({x:p.map(v=>v.temperature_c),y:p.map(contraction),
    type:"scattergl",mode:"lines+markers",marker:{size:4},line:{color},name,text:p.map(v=>"Observation "+v.index+" · row "+v.source_row)});
  return <div className="matrix-result">
    <h3>{report.series_kind==="thermal_stability"?"Thermal stability — operator-recorded cumulative hold":"Continuous thermal cycling"}</h3>
    <p className="muted">{report.trace.source.project_name} · {report.trace.source.sample_name} · {report.trace.source.specimen_label} · {report.trace.source.filename}</p>
    <div className="stats">
      <div><strong>{report.summary.included_count}</strong><small>Included cycles (not specimens)</small></div>
      <div><strong>{report.summary.excluded_count}</strong><small>Excluded, retained in audit</small></div>
      <div><strong>{fmt(report.summary.mean_cold_reference_contraction_pct)}%</strong><small>Descriptive mean cold-reference contraction</small></div>
      <div><strong>{fmt(report.summary.min_cold_reference_contraction_pct)} – {fmt(report.summary.max_cold_reference_contraction_pct)}%</strong><small>Included cycle range</small></div>
    </div>
    <Plot data={[
      {x:included.map(x),y:included.map(c=>c.cold_reference_contraction_pct),type:"scatter",mode:"lines+markers",name:"Cold-reference contraction"},
      {x:included.map(x),y:included.map(c=>c.hot_reference_amplitude_pct),type:"scatter",mode:"lines+markers",name:"Hot-reference amplitude"},
      {x:excluded.map(x),y:excluded.map(c=>c.cold_reference_contraction_pct),type:"scatter",mode:"markers",name:"Excluded cold-reference",
        marker:{symbol:"x",color:"#888",size:10}}
    ] as Data[]} layout={{autosize:true,height:330,margin:{l:64,r:22,t:35,b:58},legend:{orientation:"h",y:1.16},
      xaxis:{title:{text:report.series_kind==="thermal_stability"?"Recorded cumulative hot hold (h)":"Original cycle number"}},
      yaxis:{title:{text:"Signed length-change amplitude (%)"}}}} config={config} style={{width:"100%"}} useResizeHandler/>
    <label className="field">Inspect individual cycle<select value={String(c.number)} onChange={e=>setCycleNo(Number(e.target.value))}>
      {report.cycles.map(c=><option key={c.number} value={c.number}>Cycle {c.number}{c.included?"":" (excluded)"}</option>)}
    </select></label>
    <Plot data={[renderLeg(heating,"Cold start → hot endpoint","#c75e37"),renderLeg(cooling,"Hot endpoint → cold end","#3879b7")]}
      layout={{autosize:true,height:330,margin:{l:65,r:20,t:32,b:55},legend:{orientation:"h",y:1.14},
        xaxis:{title:{text:"Observed temperature (°C)"}},yaxis:{title:{text:"Cold-start-reference contraction (%)"}}}}
      config={config} style={{width:"100%"}} useResizeHandler/>
    <div className="matrix-scroll"><table className="results"><thead><tr>
      <th>Cycle</th><th>Use / reason</th><th>Hold (h)</th><th>Cold start (mm / °C)</th><th>Hot (mm / °C)</th><th>Cold end (mm / °C)</th>
      <th>Cold ref. (%)</th><th>Hot ref. (%)</th><th>Cold drift (%)</th><th>Retention (%)</th><th>Duration (s)</th>
    </tr></thead><tbody>{report.cycles.map(c=><tr key={c.number}>
      <td>{c.number}</td><td>{c.included?"Included":"Excluded"}{c.reason&&" · "+c.reason}</td><td>{fmt(c.cumulative_hold_h)}</td>
      {[c.cold_start,c.hot_endpoint,c.cold_end].map(p=><td key={p.index} title={"Observation "+p.index+" · source row "+p.source_row}>{fmt(p.length_mm)} / {fmt(p.temperature_c)}</td>)}
      <td>{fmt(c.cold_reference_contraction_pct)}</td><td>{fmt(c.hot_reference_amplitude_pct)}</td><td>{fmt(c.cold_end_drift_pct)}</td>
      <td>{fmt(c.retention_pct)}</td><td>{fmt(c.duration_s)}</td>
    </tr>)}</tbody></table></div>
    <p className="hint">Retention uses first included cycle {report.summary.first_included_cycle} as reference (only if its contraction is positive); cold drift is signed. Neither amplitude is a shape-fixity or recovery ratio.</p>
    {report.warnings.map(w=><p className="warning" key={w}>{w}</p>)}
    <details><summary>Source, mapping and method limitations</summary>
      <p>SHA-256: {report.trace.source.sha256}</p><p>Trace digest: {report.trace.trace_digest}</p>
      <pre>{JSON.stringify({mapping:report.trace.mapping,conditions:report.trace.source.conditions,blank_rows:report.trace.skipped_blank_rows},null,2)}</pre>
      <ul>{report.limitations.map(l=><li key={l}>{l}</li>)}</ul>
    </details>
  </div>;
}

export default function Actuation(){
  const [measurements,setMeasurements]=useState<Measurement[]>([]);
  const [history,setHistory]=useState<History[]>([]);
  const [measurementId,setMeasurementId]=useState("");
  const [fileId,setFileId]=useState("");
  const [upload,setUpload]=useState<File|null>(null);
  const [uploadKey,setUploadKey]=useState(0);
  const [inspection,setInspection]=useState<Inspection|null>(null);
  const [sheets,setSheets]=useState<string[]>([]);
  const [previewRow,setPreviewRow]=useState(1);
  const [mapping,setMapping]=useState<Mapping>(defaults);
  const [trace,setTrace]=useState<Trace|null>(null);
  const [kind,setKind]=useState<Kind>("continuous_cycles");
  const [cycles,setCycles]=useState<Cycle[]>([]);
  const [cold,setCold]=useState("");const [hot,setHot]=useState("");
  const [proposalNote,setProposalNote]=useState("");
  const [report,setReport]=useState<Report|null>(null);
  const [bound,setBound]=useState<Draft|null>(null);
  const [confirmed,setConfirmed]=useState(false);const [ack,setAck]=useState(false);
  const [name,setName]=useState("LCE thermal actuation");
  const [opened,setOpened]=useState<Saved|null>(null);
  const [busy,setBusy]=useState(true);const [error,setError]=useState("");
  const measurement=measurements.find(m=>m.measurement_id===measurementId);
  useEffect(()=>{
    let live=true;
    Promise.all([api<Measurement[]>(base+"/measurements"),api<History[]>(base+"/reports")])
      .then(([m,h])=>{if(live){setMeasurements(m);setHistory(h);}})
      .catch(e=>{if(live)setError(errorMessage(e));}).finally(()=>{if(live)setBusy(false);});
    return()=>{live=false;};
  },[]);
  async function run(action:()=>Promise<void>){
    setBusy(true);setError("");
    try{await action();}catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  function clearReport(){setReport(null);setBound(null);setConfirmed(false);setAck(false);}
  function clearTrace(){setTrace(null);setCycles([]);setProposalNote("");clearReport();}
  function clearSource(){setFileId("");setSheets([]);setInspection(null);setMapping({...defaults});setPreviewRow(1);clearTrace();}
  function changeMeasurement(id:string){setMeasurementId(id);setUpload(null);setUploadKey(k=>k+1);clearSource();}
  async function inspectFile(id:string,sheet:string|null,delimiter:string,fromRow:number,resetRange:boolean){
    const params=new URLSearchParams({delimiter,from_row:String(fromRow)});
    if(sheet!==null)params.set("sheet",sheet);
    const r=await api<Inspection>(base+"/files/"+encodeURIComponent(id)+"/inspect?"+params);
    setInspection(r);setSheets(r.sheets);
    setMapping(m=>({...m,sheet:r.sheet,delimiter,...(resetRange?{last_row:r.last_row}: {})}));
  }
  function chooseFile(id:string){
    setUpload(null);setUploadKey(k=>k+1);clearSource();setFileId(id);
    if(id)void run(()=>inspectFile(id,null,",",1,true));
  }
  function uploadFile(){
    if(!upload||!measurementId)return;
    const f=upload;
    clearSource();
    void run(async()=>{
      const form=new FormData();form.append("file",f);
      const r=await api<{file_id:string}>(base+"/measurements/"+encodeURIComponent(measurementId)+"/files","POST",form);
      // Once attached, clear pending picker even if table inspection fails; retry the saved file.
      setUpload(null);setUploadKey(k=>k+1);setFileId(r.file_id);
      setMeasurements(await api<Measurement[]>(base+"/measurements"));
      await inspectFile(r.file_id,null,",",1,true);
    });
  }
  function changeMapping<K extends keyof Mapping>(key:K,value:Mapping[K]){
    setMapping(m=>({...m,[key]:value}));clearTrace();
    if(key==="sheet"||key==="delimiter")setInspection(null);
  }
  function inspectAgain(){
    if(!fileId)return;setInspection(null);clearTrace();
    void run(()=>inspectFile(fileId,mapping.sheet,mapping.delimiter,previewRow,true));
  }
  function loadTrace(){
    clearTrace();
    void run(async()=>{
      const r=await api<Trace>(base+"/trace","POST",{file_id:fileId,mapping});
      setTrace(r);
    });
  }
  function propose(){
    if(!trace)return;
    clearReport();setProposalNote("");
    void run(async()=>{
      if(!cold.trim()||!hot.trim()||!Number.isFinite(Number(cold))||!Number.isFinite(Number(hot)))throw new Error("Enter measured cold and hot threshold temperatures.");
      const r=await api<{cycles:Cycle[];unfinished_excursion:boolean;note:string}>(base+"/propose","POST",{
        file_id:trace.source.file_id,mapping:trace.mapping,expected_trace_digest:trace.trace_digest,
        cold_threshold_c:Number(cold),hot_threshold_c:Number(hot)});
      setCycles(r.cycles);setProposalNote(r.note+(r.unfinished_excursion?" Last hot excursion has no cold return and was not proposed.":"")+
        (!r.cycles.length?" No complete candidate found.":""));
    });
  }
  function edit(i:number,patch:Partial<Cycle>){setCycles(c=>c.map((v,j)=>j===i?{...v,...patch}:v));clearReport();}
  function add(){
    const prev=cycles.at(-1),start=prev?.end??1;
    setCycles(c=>[...c,blankCycle((prev?.number??0)+1,start)]);clearReport();
  }
  function preview(){
    if(!trace)return;
    clearReport();
    const draft:Draft={file_id:trace.source.file_id,mapping:trace.mapping,expected_trace_digest:trace.trace_digest,series_kind:kind,cycles};
    void run(async()=>{
      const r=await api<Report>(base+"/preview","POST",draft);setReport(r);setBound(draft);
    });
  }
  function save(){
    if(!report||!bound||!confirmed||(report.warnings.length&&!ack))return;
    void run(async()=>{
      const r=await api<Saved>(base+"/reports","POST",{...bound,name:name.trim(),expected_preview_digest:report.preview_digest,
        confirmed,warnings_acknowledged:ack});
      setHistory(h=>[{id:r.id,name:r.name,created_at:r.created_at,file_id:r.trace.source.file_id},...h]);setOpened(r);clearReport();
    });
  }
  function open(id:string){
    setOpened(null);
    if(id)void run(async()=>setOpened(await api<Saved>(base+"/reports/"+encodeURIComponent(id))));
  }
  return <section className="card">
    <h2>LCE thermal actuation</h2>
    <p className="muted">Absolute gauge length during heating/cooling · explicit measured endpoints · cycle retention or cumulative thermal exposure.</p>
    {error&&<p role="alert" className="warning">{error}</p>}
    <fieldset className="matrix-fieldset" disabled={busy}>
      <legend>1 · Specimen-linked original data</legend>
      <p className="hint">Create a specimen with a DMA / other measurement in Sample Profile first. Record the loading mode, applied force, direction, protocol and gauge marks in its conditions. Use raw CSV, TSV, XLS or XLSX here, not the modulus/DSC importer.</p>
      <label className="field">DMA / other measurement<select value={measurementId} onChange={e=>changeMeasurement(e.target.value)}>
        <option value="">Select recorded measurement</option>{measurements.map(m=><option key={m.measurement_id} value={m.measurement_id}>{label(m)}</option>)}
      </select></label>
      {measurement&&<>
        <p className="hint">Conditions: {Object.keys(measurement.conditions).length?JSON.stringify(measurement.conditions):"Not recorded — verify protocol separately."}</p>
        <label className="field">Attached original<select value={fileId} onChange={e=>chooseFile(e.target.value)}>
          <option value="">Choose attached file or upload</option>{measurement.files.map(f=><option key={f.file_id} value={f.file_id}>{f.filename} · {f.sha256.slice(0,12)}</option>)}
        </select></label>
        <div className="controls"><label className="field">New original file<input key={uploadKey} type="file" accept=".csv,.tsv,.xls,.xlsx"
          onChange={e=>{clearSource();setUpload(e.target.files?.[0]??null);}}/></label>
          <button disabled={!upload} onClick={uploadFile}>Attach raw file</button></div>
        {fileId&&<>
          <div className="controls">
            {sheets.length>0&&<label className="field">Sheet<select value={mapping.sheet??""} onChange={e=>changeMapping("sheet",e.target.value)}>
              {sheets.map(s=><option key={s}>{s}</option>)}</select></label>}
            <label className="field">Text delimiter<select value={mapping.delimiter} onChange={e=>changeMapping("delimiter",e.target.value)}>
              <option value=",">Comma</option><option value=";">Semicolon</option><option value={"\t"}>Tab</option></select></label>
            <label className="field">Inspect from source row<input type="number" min="1" max="50000" step="1" value={previewRow}
              onChange={e=>setPreviewRow(Number(e.target.value))}/></label>
            <button onClick={inspectAgain}>Inspect table</button>
          </div>
          {inspection&&<>
            <p className="hint">Column numbers and source row numbers are 1-based. Raw SHA-256 {inspection.source.sha256}. Last source row {inspection.last_row}.</p>
            <div className="matrix-scroll" style={{maxHeight:260}}><table className="results"><thead><tr><th>Row</th>
              {Array.from({length:Math.max(0,...inspection.rows.map(r=>r.cells.length))},(_,i)=><th key={i}>{i+1}</th>)}</tr></thead>
              <tbody>{inspection.rows.map(r=><tr key={r.row}><td>{r.row}</td>{r.cells.map((v,i)=><td key={i}>{v}</td>)}</tr>)}</tbody></table></div>
          </>}
          <div className="controls">
            {(["first_row","last_row","time_column","temperature_column","length_column"] as const).map((k,i)=><label key={k} className="field">
              {["First data row (inclusive)","Last data row (inclusive)","Time column","Temperature column","Absolute gauge length column"][i]}
              <input type="number" min="1" step="1" value={mapping[k]||""} onChange={e=>changeMapping(k,Number(e.target.value))}/></label>)}
          </div>
          <div className="controls">
            {([{key:"time_unit",label:"Time unit",options:["s","min","h"]},{key:"temperature_unit",label:"Temperature unit",options:["C","K"]},
              {key:"length_unit",label:"Length unit",options:["mm","cm","um"]},{key:"decimal",label:"Decimal mark (text cells)",options:[".",","]}] as const)
              .map(({key,label,options})=><label key={key} className="field">{label}<select value={mapping[key]} onChange={e=>changeMapping(key,e.target.value)}>
                {options.map(o=><option key={o}>{o}</option>)}</select></label>)}
            <button className="primary" onClick={loadTrace} disabled={!inspection}>Review normalized trace</button>
          </div>
        </>}
      </>}
    </fieldset>
    {trace&&<fieldset className="matrix-fieldset" disabled={busy}>
      <legend>2 · Review measured trace and define cycles</legend>
      <p className="hint">{trace.points.length} observations; {trace.skipped_blank_rows.length} completely blank rows skipped. Hover to see observation index and original source row.
        Indices below refer to the normalized observations, not the file row numbers.</p>
      <TracePlot trace={trace} cycles={cycles}/>
      <label className="field">Series type<select value={kind} onChange={e=>{const k=e.target.value as Kind;setKind(k);
        setCycles(c=>c.map(v=>({...v,cumulative_hold_h:null})));clearReport();}}>
        <option value="continuous_cycles">Continuous heating/cooling cycles</option><option value="thermal_stability">Thermal stability — accumulated hold before each cycle</option>
      </select></label>
      {kind==="thermal_stability"&&<p className="hint">Enter cumulative actual dwell hours from your protocol; never total elapsed acquisition time. This report uses one continuous-time source, not multiple independent instrument files.</p>}
      <div className="controls"><label className="field">Cold threshold (°C)<input type="number" step="any" value={cold} onChange={e=>setCold(e.target.value)}/></label>
        <label className="field">Hot threshold (°C)<input type="number" step="any" value={hot} onChange={e=>setHot(e.target.value)}/></label>
        <button onClick={propose}>Replace with threshold proposals</button><button onClick={add} disabled={cycles.length>=500}>Add manual cycle</button>
      </div>
      {proposalNote&&<p className="hint">{proposalNote}</p>}
      <p className="hint">Adjust start / hot / end to the intended measured protocol endpoints. Do not equate a threshold crossing with a stabilized length. Shared cold boundary allowed; overlapping cycle windows prohibited.</p>
      <div className="matrix-scroll"><table className="results"><thead><tr><th>Original cycle #</th><th>Cold start index</th><th>Hot index</th><th>Cold end index</th>
        {kind==="thermal_stability"&&<th>Cumulative hold (h)</th>}<th>Include</th><th>Reason / note</th><th>Remove</th></tr></thead><tbody>
        {cycles.map((c,i)=><tr key={i}>{(["number","start","hot","end"] as const).map(k=><td key={k}>
          <input aria-label={"Cycle "+(i+1)+" "+k} style={{width:100}} type="number" min="1" step="1" value={c[k]||""}
            onChange={e=>edit(i,{[k]:Number(e.target.value)})}/>
          {k!=="number"&&trace.points[c[k]-1]&&<small>row {trace.points[c[k]-1].source_row}: {fmt(trace.points[c[k]-1].temperature_c)} °C, {fmt(trace.points[c[k]-1].length_mm)} mm</small>}
        </td>)}{kind==="thermal_stability"&&<td><input aria-label={"Cycle "+(i+1)+" cumulative hold hours"} type="number" min="0" step="any"
            value={c.cumulative_hold_h??""} onChange={e=>edit(i,{cumulative_hold_h:e.target.value===""?null:Number(e.target.value)})}/></td>}
          <td><input type="checkbox" aria-label={"Include cycle "+(i+1)} checked={c.included} onChange={e=>edit(i,{included:e.target.checked})}/></td>
          <td><input aria-label={"Cycle "+(i+1)+" reason"} type="text" maxLength={500} value={c.reason} onChange={e=>edit(i,{reason:e.target.value})}/></td>
          <td><button onClick={()=>{setCycles(old=>old.filter((_,j)=>j!==i));clearReport();}}>Remove</button></td>
        </tr>)}
      </tbody></table></div>
      <p className="hint">For an intentionally excluded measured cycle, uncheck Include and record a reason rather than removing it; its original number remains in exported results.</p>
      <button className="primary" disabled={!cycles.length} onClick={preview}>Calculate reviewed cycle report</button>
    </fieldset>}
    {report&&<fieldset className="matrix-fieldset" disabled={busy}><legend>3 · Confirm and save immutable report</legend>
      <CycleResultPanel key={report.preview_digest} report={report}/>
      <label className="field">Report name<input value={name} maxLength={200} onChange={e=>setName(e.target.value)}/></label>
      <label><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/> I confirmed the absolute specimen gauge length, loading/direction, mapping, measured endpoints and series protocol.</label>
      {report.warnings.length>0&&<label><input type="checkbox" checked={ack} onChange={e=>setAck(e.target.checked)}/> I reviewed all warnings.</label>}
      <button className="primary" onClick={save} disabled={!name.trim()||!confirmed||(report.warnings.length>0&&!ack)}>Save exact reviewed report</button>
    </fieldset>}
    <fieldset className="matrix-fieldset" disabled={busy}><legend>4 · Saved reports and exports</legend>
      <label className="field">Open saved report<select value={opened?.id??""} onChange={e=>open(e.target.value)}>
        <option value="">Choose saved report</option>{history.map(h=><option key={h.id} value={h.id}>{h.name} · {h.created_at} · {h.id.slice(0,8)}</option>)}
      </select></label>
      {opened&&<><p className="hint">Frozen report {opened.id}</p><CycleResultPanel key={opened.id} report={opened}/>
        <div className="controls">{["csv","trace.csv","json"].map(f=><a key={f} download href={"/api"+base+"/reports/"+encodeURIComponent(opened.id)+"/export."+f}>
          {f==="csv"?"Download cycles CSV":f==="trace.csv"?"Download normalized trace CSV":"Download full JSON"}</a>)}</div>
      </>}
    </fieldset>
  </section>;
}
