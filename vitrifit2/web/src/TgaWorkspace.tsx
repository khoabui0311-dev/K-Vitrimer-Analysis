import {useState} from "react";
import Plot from "react-plotly.js";
import {api,errorMessage} from "./api";

type Config={encoding:string;delimiter:string;decimal_mark:string;header_rows:string;temperature_unit:string;mass_unit:string;reference_mass_mg:string;gas_mode:string;gas:string};
type Preview={source_token:string;raw_sha256:string;point_count:number;temperature_c:number[];mass:number[];gas:string[];physical_lines:number[]};
type Step={rows:number[];temperature_start_c:string;temperature_end_c:string;gas:string;loss_mg:string;loss_percent_of_reference:string;mass_end_percent_of_reference:string};
type Result={result:{definition_id:string;steps?:Step[];summary?:Record<string,string>;peak_temperature_c?:string;dtg_min?:string;dtg_unit?:string;onset_temperature_c?:string;bounds_policy?:string;warnings?:string[];caveats?:string[]}};
function rows(text:string){
  const m=text.trim().match(/^(\d+)\s*,\s*(\d+)$/);
  if(!m)throw Error("Enter two zero-based row indices: first,last.");
  const pair=[Number(m[1]),Number(m[2])];
  if(pair.some(v=>!Number.isSafeInteger(v)))throw Error("Invalid row indices.");
  return pair;
}
const shown=(s:string)=>{const [a,b]=s.split("/");const n=Number(a)/(b===undefined?1:Number(b));return Number.isFinite(n)&&(n!==0||s==="0")?n.toPrecision(7)+(b?" (exact "+s+")":""):s;};
export default function TgaWorkspace(){
  const [cfg,setCfg]=useState<Config>({encoding:"",delimiter:"",decimal_mark:"",header_rows:"",temperature_unit:"",mass_unit:"",reference_mass_mg:"",gas_mode:"",gas:""});
  const [file,setFile]=useState<File|null>(null),[preview,setPreview]=useState<Preview|null>(null),[result,setResult]=useState<Result|null>(null);
  const [method,setMethod]=useState("steps"),[window,setWindow]=useState(""),[loss,setLoss]=useState(""),[tol,setTol]=useState(""),[policy,setPolicy]=useState("");
  const [busy,setBusy]=useState(false),[error,setError]=useState("");
  function reset(){setPreview(null);setResult(null);setWindow("");setLoss("");setError("");}
  function edit(k:keyof Config,v:string){setCfg(s=>({...s,[k]:v,...(k==="gas_mode"?{gas:""}:{})}));reset();}
  function form(){
    if(!file||Object.entries(cfg).some(([k,v])=>k!=="gas"&&!v)||!/^\d+$/.test(cfg.header_rows))throw Error("Declare all source settings.");
    const f=new FormData();f.append("file",file);f.append("settings",JSON.stringify({...cfg,header_rows:Number(cfg.header_rows)}));return f;
  }
  async function load(){reset();setBusy(true);try{setPreview(await api<Preview>("/tga/preview","POST",form()));}catch(e){setError(errorMessage(e));}finally{setBusy(false);}}
  async function analyze(){
    setResult(null);setError("");setBusy(true);
    try{
      if(!preview)throw Error("Load the source first.");
      const selection={source_token:preview.source_token,method,...(method==="steps"?{windows:window.trim().split("\n").map(rows)}:method==="dtg"?{window:rows(window),relative_tolerance:tol}:{baseline:rows(window),loss:rows(loss),bounds_policy:policy})};
      const f=form();f.append("selection",JSON.stringify(selection));setResult(await api<Result>("/tga/analyze","POST",f));
    }catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  function download(){if(!result)return;const u=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:"application/json"}));const a=document.createElement("a");a.href=u;a.download="vitrifit-tga.json";a.click();setTimeout(()=>URL.revokeObjectURL(u),1000);}
  const select=(k:keyof Config,label:string,values:string[])=><label className="field">{label}<select disabled={busy} value={cfg[k]} onChange={e=>edit(k,e.target.value)}><option value="">Choose</option>{values.map(v=><option key={v} value={v}>{v==="\t"?"Tab":v}</option>)}</select></label>;
  return <section className="panel"><h2>TGA · Experimental analysis</h2><p className="hint">Stateless local import. Two columns (temperature, mass) with declared constant gas, or three columns including gas. No automatic renormalization, smoothing, kinetics or mechanism assignment.</p>
    <label className="field">TGA file<input type="file" accept=".csv,.txt,.tsv" disabled={busy} onChange={e=>{setFile(e.target.files?.[0]||null);reset();}}/></label>
    <div className="controls">{select("encoding","Encoding",["utf-8","utf-8-sig","ascii"])}{select("delimiter","Delimiter",[",",";","\t"])}{select("decimal_mark","Decimal mark",[".",","])}
    <label className="field">Header rows<input type="number" min="0" value={cfg.header_rows} disabled={busy} onChange={e=>edit("header_rows",e.target.value)}/></label>
    {select("temperature_unit","Temperature unit",["C","K"])}{select("mass_unit","Mass unit",["mg","percent"])}
    <label className="field">Declared reference mass (mg)<input value={cfg.reference_mass_mg} disabled={busy} onChange={e=>edit("reference_mass_mg",e.target.value)}/></label>
    {select("gas_mode","Gas source",["constant","column"])}{cfg.gas_mode==="constant"&&<label className="field">Declared gas<input disabled={busy} value={cfg.gas} onChange={e=>edit("gas",e.target.value)}/></label>}</div>
    <button disabled={!file||busy} onClick={load}>Load TGA trace</button>{error&&<p className="warning">{error}</p>}
    {preview&&<><p className="hint">{preview.point_count} observations · SHA-256 {preview.raw_sha256}</p>
      <Plot data={[{x:preview.temperature_c,y:preview.mass,customdata:preview.physical_lines.map((line,i)=>[i,line,preview.gas[i]]),type:"scattergl",mode:"lines",name:"TGA",hovertemplate:"%{x} °C · %{y}<br>Row %{customdata[0]}, line %{customdata[1]}<br>Gas %{customdata[2]}<extra></extra>"}]} layout={{height:400,autosize:true,xaxis:{title:{text:"Temperature (°C)"}},yaxis:{title:{text:"Mass ("+cfg.mass_unit+")"}}}} useResizeHandler style={{width:"100%"}}/>
      <p className="hint">Hover to find file-order row indices. Each window must be one strictly increasing heating pass under one gas.</p>
      <label className="field">Method<select value={method} disabled={busy} onChange={e=>{setMethod(e.target.value);setWindow("");setLoss("");setResult(null);}}><option value="steps">Mass loss intervals</option><option value="dtg">DTG fastest loss</option><option value="onset">Two-window onset</option></select></label>
      <label className="field">{method==="steps"?"Windows (first,last; one per line)":method==="onset"?"Baseline rows (first,last)":"DTG window (first,last)"}<textarea value={window} disabled={busy} onChange={e=>{setWindow(e.target.value);setResult(null);}} placeholder="0,4"/></label>
      {method==="dtg"&&<label className="field">Relative tie tolerance<input value={tol} disabled={busy} onChange={e=>{setTol(e.target.value);setResult(null);}} placeholder="0.001"/></label>}
      {method==="onset"&&<><label className="field">Mass-loss fit rows<input value={loss} disabled={busy} onChange={e=>{setLoss(e.target.value);setResult(null);}}/></label><label className="field">Onset bounds policy<select value={policy} disabled={busy} onChange={e=>{setPolicy(e.target.value);setResult(null);}}><option value="">Choose</option><option value="after_baseline_end_to_loss_end">After baseline end to loss end</option><option value="legacy_baseline_start_to_loss_end">Legacy: baseline start to loss end</option></select></label></>}
      <button disabled={busy} onClick={analyze}>Analyze selected window(s)</button>
    </>}
    {result&&<><h3>{result.result.definition_id}</h3>
      {result.result.steps&&<table><thead><tr><th>Rows</th><th>Temperature (°C)</th><th>Gas</th><th>Loss (mg)</th><th>Loss (% reference)</th><th>Remaining (% reference)</th></tr></thead><tbody>{result.result.steps.map(s=><tr key={s.rows.join(",")}><td>{s.rows.join("–")}</td><td>{shown(s.temperature_start_c)} – {shown(s.temperature_end_c)}</td><td>{s.gas}</td><td>{shown(s.loss_mg)}</td><td>{shown(s.loss_percent_of_reference)}</td><td>{shown(s.mass_end_percent_of_reference)}</td></tr>)}</tbody></table>}
      {result.result.summary&&<dl>{Object.entries(result.result.summary).map(([k,v])=><div key={k}><dt>{k.replaceAll("_"," ")}</dt><dd>{shown(v)}</dd></div>)}</dl>}
      {result.result.peak_temperature_c!==undefined&&<p>DTG minimum at {shown(result.result.peak_temperature_c)} °C: {shown(result.result.dtg_min!)} {result.result.dtg_unit}</p>}
      {result.result.onset_temperature_c!==undefined&&<p>Extrapolated onset: {shown(result.result.onset_temperature_c)} °C · {result.result.bounds_policy}</p>}
      {[...(result.result.warnings||[]),...(result.result.caveats||[])].map((w,i)=><p className="hint" key={i}>{w}</p>)}
      <button className="subtle" onClick={download}>Download exact result JSON</button></>}
  </section>;
}
