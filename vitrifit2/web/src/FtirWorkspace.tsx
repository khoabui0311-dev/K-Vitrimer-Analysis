import {useRef,useState} from "react";
import Plot from "react-plotly.js";
import type {Data} from "plotly.js";
import {api,errorMessage} from "./api";

import {pinSpectrum,overlayCsv,safePlotLabel} from "./ftirComparison";
import {saveSession,openSession} from "./ftirSession";
import type {StoredPin} from "./ftirSession";
import type {SpectrumSettings as Settings,SpectrumPreview as Preview} from "./ftirComparison";
import {DEFAULT_LAYOUT,apiSettings,declaredLayout,layoutFrom,LAYOUT_KEYS} from "./ftirLayout";
import type {Layout} from "./ftirLayout";

type Exact={exact:string;float:number|null};
type Result={raw_sha256:string;result:{peak_row:number;feature:string;peak_wavenumber_cm_inv:Exact;peak_height:Exact;
  signed_area:Exact;has_negative_residual:boolean;warnings:string[];caveats:string[];row_labels:{peak:number}};
  selection:{anchors:number[];band:number[]}};
type RatioBand={peak_row:number;peak_wavenumber_cm_inv:Exact;peak_height:Exact;signed_area:Exact};
type RatioResult={result:{ratio:Exact;quantity:"height"|"area";target:RatioBand;reference:RatioBand;warnings:string[];caveats:string[]};
  selection:{target:{anchors:number[];band:number[]};reference:{anchors:number[];band:number[]}};
  physical_lines:{target:{peak:number};reference:{peak:number}}};
function downloadBlob(content:string,name:string,type:string){
  const url=URL.createObjectURL(new Blob([content],{type}));
  const a=document.createElement("a");a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
const choices=(values:string[])=>values.map(v=><option key={v} value={v}>{v==="\t"?"Tab":v==="whitespace"?"Whitespace (spaces/tabs)":v}</option>);
type Required6={encoding:string;delimiter:string;decimal_mark:string;header_rows:string;axis_unit:string;signal_type:string};

export default function FtirWorkspace(){
  const [file,setFile]=useState<File|null>(null),[cfg,setCfg]=useState<Required6>({encoding:"",delimiter:"",decimal_mark:"",header_rows:"",axis_unit:"",signal_type:""});
  const [layout,setLayout]=useState<Layout>(DEFAULT_LAYOUT);
  const [preview,setPreview]=useState<Preview|null>(null),[result,setResult]=useState<Result|null>(null);
  const [rows,setRows]=useState(["","","",""]),[tolerance,setTolerance]=useState("");
  const [pinned,setPinned]=useState<StoredPin[]>([]),nextId=useRef(1),rawInput=useRef<HTMLInputElement>(null);
  const [reference,setReference]=useState(["","","",""]),[quantity,setQuantity]=useState("");
  const [ratio,setRatio]=useState<RatioResult|null>(null);
  const [busy,setBusy]=useState(false),[error,setError]=useState("");
  function reset(){setPreview(null);setResult(null);setRatio(null);setRows(["","","",""]);setReference(["","","",""]);setError("");}
  function change(k:keyof Required6,v:string){setCfg(s=>({...s,[k]:v}));reset();}
  function changeLayout(patch:Partial<Layout>){setLayout(l=>({...l,...patch}));reset();}
  /** Six required settings plus only the switched-on layout opt-ins (CL-35). */
  function current():Settings{return {...cfg,...declaredLayout(layout,cfg.delimiter)};}
  function form(){
    if(!file||Object.values(cfg).some(v=>v==="")||!/^\d+$/.test(cfg.header_rows)) throw Error("Choose a file and declare all import settings.");
    return sourceForm(file,current());
  }
  function sourceForm(raw:File,settings:Settings){
    const data=new FormData();data.append("file",raw);data.append("settings",JSON.stringify(apiSettings(settings as unknown as Record<string,string>)));return data;
  }
  async function load(){
    reset();setBusy(true);
    try{setPreview(await api<Preview>("/ftir/preview","POST",form()));}
    catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  async function analyze(){
    setResult(null);setRatio(null);setError("");setBusy(true);
    try{
      if(!preview||rows.some(v=>!/^\d+$/.test(v))||!tolerance.trim())throw Error("Enter two anchor rows, two band rows and decimal tolerance.");
      const [a,b,c,d]=rows.map(Number);const data=form();
      data.append("selection",JSON.stringify({source_token:preview.source_token,anchors:[a,b],band:[c,d],relative_tolerance:tolerance}));
      setResult(await api<Result>("/ftir/band","POST",data));
    }catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  async function analyzeRatio(){
    setResult(null);setRatio(null);setError("");setBusy(true);
    try{
      if(!preview||[...rows,...reference].some(v=>!/^\d+$/.test(v))||!tolerance.trim()||!quantity)
        throw Error("Enter target and reference row ranges, tolerance and ratio quantity.");
      function spec(r:string[]){const [a,b,c,d]=r.map(Number);return {anchors:[a,b],band:[c,d]};}
      const data=form();data.append("selection",JSON.stringify({source_token:preview.source_token,target:spec(rows),
        reference:spec(reference),quantity,relative_tolerance:tolerance}));
      setRatio(await api<RatioResult>("/ftir/ratio","POST",data));
    }catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  function pin(){
    setError("");
    if(!preview||!file)return;
    try{
      const item={id:"trace_"+nextId.current,label:safePlotLabel(file.name),settings:current(),preview,file};
      setPinned(pinSpectrum(pinned,item));nextId.current++;
    }catch(e){setError(errorMessage(e));}
  }
  async function save(){
    setBusy(true);setError("");
    try{downloadBlob(await saveSession(pinned),"vitrifit-ftir-session.json","application/json");}catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  async function restore(session:File){
    setBusy(true);setError("");
    try{const restored=await openSession(session,(raw,cfg)=>api<Preview>("/ftir/preview","POST",sourceForm(raw,cfg)));setPinned(restored);nextId.current=restored.length+1;}catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  function reopen(p:StoredPin){
    reset();if(rawInput.current)rawInput.current.value="";setFile(p.file);
    const six={...p.settings} as Record<string,unknown>;for(const k of LAYOUT_KEYS)delete six[k];
    setCfg(six as Required6);setLayout(layoutFrom(p.settings as unknown as Record<string,unknown>));setPreview(p.preview);
  }
  function download(){if(result)downloadBlob(JSON.stringify(result,null,2),"vitrifit-ftir-band.json","application/json");}

  const select=(name:keyof Required6,label:string,values:string[])=><label className="field">{label}<select value={cfg[name]} disabled={busy} onChange={e=>change(name,e.target.value)}><option value="">Choose</option>{choices(values)}</select></label>;
  const display=(v:Exact)=>v.float===null?v.exact:`${v.float.toPrecision(7)} (exact: ${v.exact})`;
  const traces:Data[]=preview?[{x:preview.axis,y:preview.signal,customdata:preview.physical_lines.map((line,i)=>[i,line]),type:"scattergl",mode:"lines",name:"Raw spectrum",hovertemplate:"%{x}, %{y}<br>Row %{customdata[0]}, physical line %{customdata[1]}<extra></extra>"}]:[];
  if(preview&&result){
    const [a,b]=result.selection.anchors;
    traces.push({x:[preview.axis[a],preview.axis[b]],y:[preview.signal[a],preview.signal[b]],type:"scatter",mode:"lines+markers",name:"Two-point baseline"});
    const i=result.result.peak_row;traces.push({x:[preview.axis[i]],y:[preview.signal[i]],type:"scatter",mode:"markers",name:"Observed feature",marker:{size:10,color:"#c05b32"}});
  }
  if(preview&&ratio){
    for(const name of ["target","reference"] as const){
      const [a,b]=ratio.selection[name].anchors,i=ratio.result[name].peak_row;
      traces.push({x:[preview.axis[a],preview.axis[b]],y:[preview.signal[a],preview.signal[b]],type:"scatter",mode:"lines+markers",name:name+" baseline"});
      traces.push({x:[preview.axis[i]],y:[preview.signal[i]],type:"scatter",mode:"markers",name:name+" peak",marker:{size:10}});
    }
  }
  return <section className="panel"><h2>FTIR · Experimental band analysis</h2>
    <p className="hint">Local, read-only preview. No data are saved to the research library yet. Delimited text; two columns unless a column mapping is declared under File layout options. No automatic conversion or chemical assignment.</p>
    <label className="field">Spectrum file<input ref={rawInput} type="file" accept=".csv,.txt,.tsv,.dat" disabled={busy} onChange={e=>{setFile(e.target.files?.[0]||null);reset();}}/></label>
    <div className="controls">{select("encoding","Encoding",["utf-8","utf-8-sig","ascii"])}{select("delimiter","Delimiter",[",",";","\t","whitespace"])}{select("decimal_mark","Decimal mark",[".",","])}
      <label className="field">Header rows<input type="number" min="0" step="1" value={cfg.header_rows} disabled={busy} onChange={e=>change("header_rows",e.target.value)}/></label>
      {select("axis_unit","Axis unit",["cm-1","um"])}{select("signal_type","Signal",["absorbance","transmittance_fraction","transmittance_percent"])}</div>
    <details className="panel"><summary>File layout options (only if your export needs them)</summary>
      <p className="hint">Each option is off by default and must be switched on explicitly. Nothing is detected automatically; rows inside the data are never skipped.</p>
      <div className="controls">
        <label className="field">Trailing delimiter<select value={layout.trailing_delimiter} disabled={busy} onChange={e=>changeLayout({trailing_delimiter:e.target.value})}><option value="refuse">Refuse (default)</option><option value="ignore_one_empty">Ignore one empty trailing cell</option></select></label>
        <label className="field">Footer lines at end of file<input type="number" min="0" max="1000" step="1" value={layout.footer_rows} disabled={busy} onChange={e=>changeLayout({footer_rows:e.target.value})}/></label>
        <label className="field">Quoted cells<select value={layout.quote} disabled={busy} onChange={e=>changeLayout({quote:e.target.value})}><option value="none">No quotes (default)</option><option value="double">Double-quoted cells</option></select></label>
        <label className="field"><input type="checkbox" checked={layout.map_columns} disabled={busy} onChange={e=>changeLayout({map_columns:e.target.checked})}/> Map columns (file has more than two columns)</label>
        {layout.map_columns&&<>
          <label className="field">Columns per line<input type="number" min="2" max="64" step="1" value={layout.column_count} disabled={busy} onChange={e=>changeLayout({column_count:e.target.value})}/></label>
          <label className="field">Wavenumber/wavelength column (1-based)<input type="number" min="1" max="64" step="1" value={layout.axis_column} disabled={busy} onChange={e=>changeLayout({axis_column:e.target.value})}/></label>
          <label className="field">Signal column (1-based)<input type="number" min="1" max="64" step="1" value={layout.signal_column} disabled={busy} onChange={e=>changeLayout({signal_column:e.target.value})}/></label>
        </>}
      </div>
    </details>
    {file&&<p className="hint">Active source: {safePlotLabel(file.name)}</p>}
    <button disabled={busy||!file} onClick={load}>Load raw spectrum</button>
    {error&&<p className="warning">{error}</p>}
    {preview&&<>
      <button className="subtle" disabled={busy} onClick={pin}>Pin spectrum for comparison</button>
      <p className="hint">{preview.point_count} points · {preview.axis_orientation} file order · SHA-256 {preview.raw_sha256}</p>
      {preview.import_warnings.map((w,i)=><p className="warning" key={i}>{w}</p>)}
      <Plot data={traces} layout={{autosize:true,height:420,margin:{l:66,r:25,t:25,b:55},xaxis:{title:{text:cfg.axis_unit},autorange:cfg.axis_unit==="cm-1"?"reversed":true},yaxis:{title:{text:cfg.signal_type}},showlegend:true}} useResizeHandler style={{width:"100%"}}/>
      <p className="hint">Hover a point to find its zero-based data row. Enter increasing file row indices (not wavenumbers). Anchors must bracket the band; an interior unique feature is required.</p>
      <div className="controls">{["Anchor first","Anchor last","Band first","Band last"].map((label,i)=><label className="field" key={label}>{label}<input type="number" min="0" max={preview.point_count-1} step="1" disabled={busy} value={rows[i]} onChange={e=>{setRows(r=>r.map((v,j)=>i===j?e.target.value:v));setResult(null);setRatio(null);}}/></label>)}
        <label className="field">Relative tie tolerance (0 to &lt;1)<input value={tolerance} disabled={busy} placeholder="e.g. 0.001" onChange={e=>{setTolerance(e.target.value);setResult(null);setRatio(null);}}/></label></div>
      <button disabled={busy||cfg.axis_unit!=="cm-1"} onClick={analyze}>Analyze selected band</button>
      {cfg.axis_unit!=="cm-1"&&<p className="warning">Band analysis requires wavenumber units; no wavelength conversion is performed.</p>}
      {cfg.axis_unit==="cm-1"&&cfg.signal_type==="absorbance"&&<div className="panel">
        <h3>Internal reference band ratio</h3>
        <p className="hint">The four rows above define the target. Choose a separate, non-overlapping reference band on the same spectrum. Reference stability and Beer–Lambert behavior are experiment assumptions, not automatically verified.</p>
        <div className="controls">{["Reference anchor first","Reference anchor last","Reference band first","Reference band last"].map((label,i)=><label className="field" key={label}>{label}<input type="number" min="0" max={preview.point_count-1} step="1" value={reference[i]} disabled={busy} onChange={e=>{setReference(r=>r.map((v,j)=>i===j?e.target.value:v));setRatio(null);}}/></label>)}
          <label className="field">Ratio quantity<select value={quantity} disabled={busy} onChange={e=>{setQuantity(e.target.value);setRatio(null);}}><option value="">Choose</option><option value="height">Baseline-corrected height</option><option value="area">Signed band area</option></select></label></div>
        <button disabled={busy} onClick={analyzeRatio}>Calculate target/reference ratio</button>
      </div>}
    </>}
    {result&&<><h3>Selected band · {result.result.feature}</h3>
      <p>Observed wavenumber: {display(result.result.peak_wavenumber_cm_inv)} cm⁻¹ · physical line {result.result.row_labels.peak}</p>
      <p>Baseline-corrected height: {display(result.result.peak_height)}</p>
      <p>Signed band area: {display(result.result.signed_area)} · signal × cm⁻¹</p>
      {result.result.has_negative_residual&&<p className="warning">Negative corrected residuals are included in the signed area.</p>}
      {[...result.result.warnings,...result.result.caveats].map((v,i)=><p key={i} className="hint">{v}</p>)}
      <button className="subtle" onClick={download}>Download exact result JSON</button></>}
    {ratio&&<><h3>Target/reference {ratio.result.quantity} ratio: {display(ratio.result.ratio)}</h3>
      <table><thead><tr><th>Band</th><th>Peak location (cm⁻¹)</th><th>Height</th><th>Signed area</th><th>Physical peak line</th></tr></thead><tbody>
      {(["target","reference"] as const).map(name=><tr key={name}><td>{name}</td><td>{display(ratio.result[name].peak_wavenumber_cm_inv)}</td><td>{display(ratio.result[name].peak_height)}</td><td>{display(ratio.result[name].signed_area)}</td><td>{ratio.physical_lines[name].peak}</td></tr>)}</tbody></table>
      {[...ratio.result.warnings,...ratio.result.caveats].map((v,i)=><p key={i} className="hint">{v}</p>)}
      <button className="subtle" onClick={()=>downloadBlob(JSON.stringify(ratio,null,2),"vitrifit-ftir-ratio.json","application/json")}>Download exact ratio JSON</button></>}
    <div className="panel"><h3>Spectrum comparison ({pinned.length}/8)</h3>
      <p className="hint">Load a spectrum with its own settings, then pin it. Pinned raw traces stay in this session when loading a different file. Only identical declared axis and signal units are allowed. No resampling, normalization or baseline subtraction is applied to this overlay. Exported points are binary64 display values, not the original raw file.</p>
      <p className="hint">Session files contain original research data. Store them privately. Opening a session replaces pinned traces only after all sources are verified; it does not restore analysis results or write to the library.</p>
      <button disabled={busy||!pinned.length} onClick={save}>Save FTIR session</button>
      <label className="field">Open saved FTIR session (replace pinned traces)<input type="file" accept=".json" disabled={busy} onChange={e=>{const f=e.target.files?.[0];e.target.value="";if(f)void restore(f);}}/></label>
      {pinned.length>0&&<>
        <table><thead><tr><th>Trace</th><th>Source</th><th>Points</th><th>Action</th></tr></thead><tbody>{pinned.map(p=><tr key={p.id}><td>{p.id}</td><td title={p.preview.raw_sha256}>{p.label}</td><td>{p.preview.point_count}</td><td><button disabled={busy} className="subtle" onClick={()=>setPinned(a=>a.filter(x=>x.id!==p.id))}>Remove {p.id}</button> <button disabled={busy} className="subtle" onClick={()=>reopen(p)}>Use {p.id} for analysis</button></td></tr>)}</tbody></table>
        <Plot data={pinned.map(p=>({x:p.preview.axis,y:p.preview.signal,type:"scatter",mode:"lines",name:p.id+" · "+p.label,line:{width:2}}))} layout={{autosize:true,height:500,paper_bgcolor:"#fff",plot_bgcolor:"#fff",font:{family:"Arial",size:14,color:"#111"},margin:{l:80,r:25,t:25,b:70},xaxis:{title:{text:pinned[0].settings.axis_unit==="cm-1"?"Wavenumber (cm⁻¹)":"Wavelength (µm)"},autorange:pinned[0].settings.axis_unit==="cm-1"?"reversed":true,showline:true,linecolor:"#111",mirror:true},yaxis:{title:{text:pinned[0].settings.signal_type},showline:true,linecolor:"#111",mirror:true},showlegend:true}} config={{displaylogo:false,toImageButtonOptions:{format:"svg",filename:"vitrifit-ftir-overlay",width:1200,height:800,scale:1}}} useResizeHandler style={{width:"100%"}}/>
        <button className="subtle" onClick={()=>downloadBlob(overlayCsv(pinned),"vitrifit-ftir-overlay-display.csv","text/csv")}>Export display points CSV</button>{" "}
        <button className="subtle" onClick={()=>downloadBlob(JSON.stringify({schema:"ftir-overlay-display-v1",traces:pinned.map(p=>({id:p.id,label:p.label,settings:p.settings,raw_sha256:p.preview.raw_sha256,source_token:p.preview.source_token,point_count:p.preview.point_count,axis_orientation:p.preview.axis_orientation,import_warnings:p.preview.import_warnings}))},null,2),"vitrifit-ftir-overlay-provenance.json","application/json")}>Export overlay provenance JSON</button>
        <p className="hint">Use the plot camera icon to export SVG.</p>
      </>}
    </div>
  </section>;
}
