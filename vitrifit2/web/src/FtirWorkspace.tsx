import {useState} from "react";
import Plot from "react-plotly.js";
import type {Data} from "plotly.js";
import {api,errorMessage} from "./api";

type Settings={encoding:string;delimiter:string;decimal_mark:string;header_rows:string;axis_unit:string;signal_type:string};
type Preview={source_token:string;raw_sha256:string;point_count:number;axis_orientation:string;
  axis:number[];signal:number[];physical_lines:number[];import_warnings:string[]};
type Exact={exact:string;float:number|null};
type Result={raw_sha256:string;result:{peak_row:number;feature:string;peak_wavenumber_cm_inv:Exact;peak_height:Exact;
  signed_area:Exact;has_negative_residual:boolean;warnings:string[];caveats:string[];row_labels:{peak:number}};
  selection:{anchors:number[];band:number[]}};
const choices=(values:string[])=>values.map(v=><option key={v} value={v}>{v==="\t"?"Tab":v}</option>);

export default function FtirWorkspace(){
  const [file,setFile]=useState<File|null>(null),[cfg,setCfg]=useState<Settings>({encoding:"",delimiter:"",decimal_mark:"",header_rows:"",axis_unit:"",signal_type:""});
  const [preview,setPreview]=useState<Preview|null>(null),[result,setResult]=useState<Result|null>(null);
  const [rows,setRows]=useState(["","","",""]),[tolerance,setTolerance]=useState("");
  const [busy,setBusy]=useState(false),[error,setError]=useState("");
  function reset(){setPreview(null);setResult(null);setRows(["","","",""]);setError("");}
  function change(k:keyof Settings,v:string){setCfg(s=>({...s,[k]:v}));reset();}
  function form(){
    if(!file||Object.values(cfg).some(v=>v==="")||!/^\d+$/.test(cfg.header_rows)) throw Error("Choose a file and declare all import settings.");
    const data=new FormData();data.append("file",file);
    data.append("settings",JSON.stringify({...cfg,header_rows:Number(cfg.header_rows)}));return data;
  }
  async function load(){
    reset();setBusy(true);
    try{setPreview(await api<Preview>("/ftir/preview","POST",form()));}
    catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  async function analyze(){
    setResult(null);setError("");setBusy(true);
    try{
      if(!preview||rows.some(v=>!/^\d+$/.test(v))||!tolerance.trim())throw Error("Enter two anchor rows, two band rows and decimal tolerance.");
      const [a,b,c,d]=rows.map(Number);const data=form();
      data.append("selection",JSON.stringify({source_token:preview.source_token,anchors:[a,b],band:[c,d],relative_tolerance:tolerance}));
      setResult(await api<Result>("/ftir/band","POST",data));
    }catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  function download(){
    if(!result)return;
    const url=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:"application/json"}));
    const a=document.createElement("a");a.href=url;a.download="vitrifit-ftir-band.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  const select=(name:keyof Settings,label:string,values:string[])=><label className="field">{label}<select value={cfg[name]} disabled={busy} onChange={e=>change(name,e.target.value)}><option value="">Choose</option>{choices(values)}</select></label>;
  const display=(v:Exact)=>v.float===null?v.exact:`${v.float.toPrecision(7)} (exact: ${v.exact})`;
  const traces:Data[]=preview?[{x:preview.axis,y:preview.signal,customdata:preview.physical_lines.map((line,i)=>[i,line]),type:"scattergl",mode:"lines",name:"Raw spectrum",hovertemplate:"%{x}, %{y}<br>Row %{customdata[0]}, physical line %{customdata[1]}<extra></extra>"}]:[];
  if(preview&&result){
    const [a,b]=result.selection.anchors;
    traces.push({x:[preview.axis[a],preview.axis[b]],y:[preview.signal[a],preview.signal[b]],type:"scatter",mode:"lines+markers",name:"Two-point baseline"});
    const i=result.result.peak_row;traces.push({x:[preview.axis[i]],y:[preview.signal[i]],type:"scatter",mode:"markers",name:"Observed feature",marker:{size:10,color:"#c05b32"}});
  }
  return <section className="panel"><h2>FTIR · Experimental band analysis</h2>
    <p className="hint">Local, read-only preview. No data are saved to the research library yet. Two-column text only, no automatic conversion or chemical assignment.</p>
    <label className="field">Spectrum file<input type="file" accept=".csv,.txt,.tsv,.dat" disabled={busy} onChange={e=>{setFile(e.target.files?.[0]||null);reset();}}/></label>
    <div className="controls">{select("encoding","Encoding",["utf-8","utf-8-sig","ascii"])}{select("delimiter","Delimiter",[",",";","\t"])}{select("decimal_mark","Decimal mark",[".",","])}
      <label className="field">Header rows<input type="number" min="0" step="1" value={cfg.header_rows} disabled={busy} onChange={e=>change("header_rows",e.target.value)}/></label>
      {select("axis_unit","Axis unit",["cm-1","um"])}{select("signal_type","Signal",["absorbance","transmittance_fraction","transmittance_percent"])}</div>
    <button disabled={busy||!file} onClick={load}>Load raw spectrum</button>
    {error&&<p className="warning">{error}</p>}
    {preview&&<>
      <p className="hint">{preview.point_count} points · {preview.axis_orientation} file order · SHA-256 {preview.raw_sha256}</p>
      {preview.import_warnings.map((w,i)=><p className="warning" key={i}>{w}</p>)}
      <Plot data={traces} layout={{autosize:true,height:420,margin:{l:66,r:25,t:25,b:55},xaxis:{title:{text:cfg.axis_unit},autorange:cfg.axis_unit==="cm-1"?"reversed":true},yaxis:{title:{text:cfg.signal_type}},showlegend:true}} useResizeHandler style={{width:"100%"}}/>
      <p className="hint">Hover a point to find its zero-based data row. Enter increasing file row indices (not wavenumbers). Anchors must bracket the band; an interior unique feature is required.</p>
      <div className="controls">{["Anchor first","Anchor last","Band first","Band last"].map((label,i)=><label className="field" key={label}>{label}<input type="number" min="0" max={preview.point_count-1} step="1" disabled={busy} value={rows[i]} onChange={e=>{setRows(r=>r.map((v,j)=>i===j?e.target.value:v));setResult(null);}}/></label>)}
        <label className="field">Relative tie tolerance (0 to &lt;1)<input value={tolerance} disabled={busy} placeholder="e.g. 0.001" onChange={e=>{setTolerance(e.target.value);setResult(null);}}/></label></div>
      <button disabled={busy||cfg.axis_unit!=="cm-1"} onClick={analyze}>Analyze selected band</button>
      {cfg.axis_unit!=="cm-1"&&<p className="warning">Band analysis requires wavenumber units; no wavelength conversion is performed.</p>}
    </>}
    {result&&<><h3>Selected band · {result.result.feature}</h3>
      <p>Observed wavenumber: {display(result.result.peak_wavenumber_cm_inv)} cm⁻¹ · physical line {result.result.row_labels.peak}</p>
      <p>Baseline-corrected height: {display(result.result.peak_height)}</p>
      <p>Signed band area: {display(result.result.signed_area)} · signal × cm⁻¹</p>
      {result.result.has_negative_residual&&<p className="warning">Negative corrected residuals are included in the signed area.</p>}
      {[...result.result.warnings,...result.result.caveats].map((v,i)=><p key={i} className="hint">{v}</p>)}
      <button className="subtle" onClick={download}>Download exact result JSON</button></>}
  </section>;
}
