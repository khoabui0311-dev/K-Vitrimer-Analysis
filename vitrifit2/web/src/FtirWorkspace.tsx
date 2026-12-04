import {useMemo,useRef,useState} from "react";
import StudioWorkspace from "./StudioWorkspace";
import AxisProperties,{usePlotProperties} from "./AxisProperties";
import ScientificPlot from "./ScientificPlot";
import {initialPlotSettings,PlotDataset} from "./axisControls";
import FtirWavenumberRange from "./FtirWavenumberRange";
import {selectWavenumberWindow} from "./ftirWavenumberSelection";
import type {Selection,Refusal} from "./ftirWavenumberSelection";
import {api,errorMessage} from "./api";
import {snapDrag,selectionShapes,shapeEdits,anchorsBracketBand,baselinePreview} from "./ftirBandPlot";
import type {ShapeRole} from "./ftirBandPlot";

import {pinSpectrum,overlayCsv,safePlotLabel,moveSpectrum,overlayView,offsetOverlayCsv} from "./ftirComparison";
import {saveSession,openSession} from "./ftirSession";
import type {StoredPin} from "./ftirSession";
import type {SpectrumSettings as Settings,SpectrumPreview as Preview} from "./ftirComparison";

type Suggestion={settings:Omit<Settings,"axis_unit"|"signal_type"|"header_rows">&{header_rows:number};point_count:number;first_line:number;last_line:number;first_axis:number;last_axis:number;warnings:string[]};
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
type Tool="zoom"|"band"|"anchors"|"reference-band"|"reference-anchors";
const toolNames:Record<Tool,string>={zoom:"Zoom / pan",band:"Select band",anchors:"Select baseline anchors","reference-band":"Select reference band","reference-anchors":"Select reference anchors"};
const choices=(values:string[])=>values.map(v=><option key={v} value={v}>{v==="\t"?"Tab":v==="utf-16"?"UTF-16 (BOM required)":v}</option>);

export default function FtirWorkspace(){
  const [file,setFile]=useState<File|null>(null),[cfg,setCfg]=useState<Settings>({encoding:"",delimiter:"",decimal_mark:"",header_rows:"",axis_unit:"",signal_type:""});
  const [preview,setPreview]=useState<Preview|null>(null),[result,setResult]=useState<Result|null>(null);
  const [rows,setRows]=useState(["","","",""]),[tolerance,setTolerance]=useState("");
  const [pinned,setPinned]=useState<StoredPin[]>([]),nextId=useRef(1),rawInput=useRef<HTMLInputElement>(null);
  const [reference,setReference]=useState(["","","",""]),[quantity,setQuantity]=useState("");
  const [ratio,setRatio]=useState<RatioResult|null>(null);
  const [busy,setBusy]=useState(false),[error,setError]=useState("");
  const [viewMode,setViewMode]=useState<"overlay"|"offset">("overlay"),[offsetStep,setOffsetStep]=useState("0.2");
  const [suggestion,setSuggestion]=useState<Suggestion|null>(null);
  // CL-66: plot selection. `tool` separates selection from zoom/pan; `shapeRev` makes the
  // drawn shapes and the selection box always follow the snapped field values.
  const [tool,setTool]=useState<Tool>("zoom"),[notice,setNotice]=useState({text:"",warn:false}),[shapeRev,setShapeRev]=useState(0);
  function reset(){setTool("zoom");setNotice({text:"",warn:false});setSuggestion(null);setPreview(null);setResult(null);setRatio(null);setRows(["","","",""]);setReference(["","","",""]);setError("");}
  function change(k:keyof Omit<Settings,"layout">,v:string){setCfg(s=>({...s,[k]:v}));reset();}
  function form(){
    if(!file||Object.values(cfg).some(v=>v==="")||!/^\d+$/.test(cfg.header_rows)) throw Error("Choose a file and declare all import settings.");
    return sourceForm(file,cfg);
  }
  function sourceForm(raw:File,settings:Settings){
    const data=new FormData();data.append("file",raw);data.append("settings",JSON.stringify({...settings,header_rows:Number(settings.header_rows)}));return data;
  }
  async function suggest(){
    if(!file)return;reset();setBusy(true);
    try{const data=new FormData();data.append("file",file);setSuggestion(await api<Suggestion>("/ftir/suggest","POST",data));}
    catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  function applySuggestion(){
    if(!suggestion)return;
    const {header_rows,...settings}=suggestion.settings;
    setCfg({...settings,header_rows:String(header_rows),axis_unit:"",signal_type:""});reset();
  }
  async function load(){
    reset();setBusy(true);
    try{setPreview(await api<Preview>("/ftir/preview","POST",form()));}
    catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  const mapped=useMemo(()=>{
    const map=(v:string[],minPoints:number):Selection|Refusal=>{
      try{return selectWavenumberWindow(preview?.axis??[],v[0],v[1],{minPoints});}
      catch{return {ok:false,code:"input_not_a_number",message:"These axis values exceed the supported wavenumber mapping range."};}
    };
    return {anchors:map(rows.slice(0,2),2),band:map(rows.slice(2),3),
      referenceAnchors:map(reference.slice(0,2),2),referenceBand:map(reference.slice(2),3)};
  },[preview,rows,reference]);
  function mappedSpec(anchors:Selection|Refusal,band:Selection|Refusal){
    if(!anchors.ok)throw Error(anchors.message);
    if(!band.ok)throw Error(band.message);
    return {anchors:anchors.rows,band:band.rows};
  }
  async function analyze(){
    setResult(null);setRatio(null);setError("");setBusy(true);
    try{
      if(!preview||!tolerance.trim())throw Error("Choose anchor and band wavenumbers and declare a decimal tolerance.");
      const data=form();
      data.append("selection",JSON.stringify({source_token:preview.source_token,...mappedSpec(mapped.anchors,mapped.band),relative_tolerance:tolerance}));
      setResult(await api<Result>("/ftir/band","POST",data));
    }catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  async function analyzeRatio(){
    setResult(null);setRatio(null);setError("");setBusy(true);
    try{
      if(!preview||!tolerance.trim()||!quantity)
        throw Error("Choose target and reference wavenumbers, tolerance and ratio quantity.");
      const data=form();data.append("selection",JSON.stringify({source_token:preview.source_token,target:mappedSpec(mapped.anchors,mapped.band),
        reference:mappedSpec(mapped.referenceAnchors,mapped.referenceBand),quantity,relative_tolerance:tolerance}));
      setRatio(await api<RatioResult>("/ftir/ratio","POST",data));
    }catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  function pin(){
    setError("");
    if(!preview||!file)return;
    try{
      const item={id:"trace_"+nextId.current,label:safePlotLabel(file.name),settings:{...cfg},preview,file};
      setPinned(pinSpectrum(pinned,item));nextId.current++;
    }catch(e){setError(errorMessage(e));}
  }
  async function save(){
    setBusy(true);setError("");
    try{downloadBlob(await saveSession(pinned),"vitrifit-ftir-session.json","application/json");}catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  async function restore(session:File){
    setBusy(true);setError("");
    try{const restored=await openSession(session,(raw,cfg)=>api<Preview>("/ftir/preview","POST",sourceForm(raw,cfg)));setPinned(restored);nextId.current=restored.length+1;setViewMode("overlay");setOffsetStep("0.2");}catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  function reopen(p:StoredPin){reset();if(rawInput.current)rawInput.current.value="";setFile(p.file);setCfg({...p.settings});setPreview(p.preview);}
  function download(){if(result)downloadBlob(JSON.stringify(result,null,2),"vitrifit-ftir-band.json","application/json");}

  const select=(name:keyof Omit<Settings,"layout">,label:string,values:string[])=><label className="field">{label}<select value={cfg[name]} disabled={busy} onChange={e=>change(name,e.target.value)}><option value="">Choose</option>{choices(values)}</select></label>;
  const display=(v:Exact)=>v.float===null?v.exact:`${v.float.toPrecision(7)} (exact: ${v.exact})`;
  const axisName=cfg.axis_unit==="cm-1"?"Wavenumber":"Wavelength",axisUnit=cfg.axis_unit==="cm-1"?"cm⁻¹":"µm";
  const signalUnit=cfg.signal_type==="absorbance"?"AU":cfg.signal_type==="transmittance_percent"?"%":"fraction";
  const dataset=(id:string,label:string,axis:readonly number[],signal:readonly number[],sourceRows:number[],physicalRows:number[],au=axisUnit,su=signalUnit):PlotDataset=>({id,label,sourceRows,physicalRows,
    variables:[{id:"row",name:"Source row",unit:"row",values:sourceRows},{id:"axis",name:au==="cm⁻¹"?"Wavenumber":"Wavelength",unit:au,values:axis},
      {id:"signal",name:su==="AU"?"Absorbance":"Transmittance",unit:su,values:signal}]});
  const datasets=useMemo(()=>{
  const list:PlotDataset[]=preview?[dataset("measured","Raw spectrum",preview.axis,preview.signal,preview.axis.map((_,i)=>i),preview.physical_lines)]:[];
  function annotation(id:string,label:string,indices:number[],mode:"lines+markers"|"markers"){
    if(preview)list.push({...dataset(id,label,indices.map(i=>preview.axis[i]),indices.map(i=>preview.signal[i]),indices,indices.map(i=>preview.physical_lines[i])),mode,
      markerSize:mode==="markers"?10:4,color:id.startsWith("reference")?"#8653a8":"#b77924"});
  }
  if(result){annotation("baseline","Two-point baseline",result.selection.anchors,"lines+markers");annotation("feature","Observed feature",[result.result.peak_row],"markers");}
  if(ratio)for(const name of ["target","reference"] as const){annotation(name+"-baseline",name+" baseline",ratio.selection[name].anchors,"lines+markers");annotation(name+"-peak",name+" peak",[ratio.result[name].peak_row],"markers");}
  return list;
  },[preview,result,ratio,axisUnit,signalUnit]);
  const plot=usePlotProperties(datasets,initialPlotSettings("axis",["signal"],[],false,cfg.axis_unit==="cm-1"),preview?.source_token??"empty");
  const ratioAvailable=cfg.axis_unit==="cm-1"&&cfg.signal_type==="absorbance";
  // Shapes are drawn in data coordinates, so plot selection needs wavenumber on a linear X axis.
  const plotSelectable=!!preview&&cfg.axis_unit==="cm-1"&&plot.applied.x.variables[0]==="axis"&&plot.applied.x.scale==="linear";
  const {shapes,roles}=useMemo(()=>{
    const out={shapes:[] as any[],roles:[] as ShapeRole[]};
    if(!preview||!plotSelectable)return out;
    const baseline=!result&&!ratio&&plot.applied.y1.scale==="linear"&&plot.applied.y1.variables.includes("signal");
    for(const set of ratioAvailable?["target","reference"] as const:["target"] as const){
      const s=set==="target"?selectionShapes(set,mapped.band,mapped.anchors,preview.axis,preview.signal,baseline):
        selectionShapes(set,mapped.referenceBand,mapped.referenceAnchors,preview.axis,preview.signal,baseline);
      out.shapes.push(...s.shapes);out.roles.push(...s.roles);
    }
    return out;
  },[preview,plotSelectable,mapped,result,ratio,ratioAvailable,plot.applied]);
  function setPair(set:"target"|"reference",kind:"band"|"anchors",values:[string,string]){
    const offset=kind==="anchors"?0:2,update=(r:string[])=>r.map((v,j)=>j===offset?values[0]:j===offset+1?values[1]:v);
    if(set==="target"){setRows(update);setResult(null);}else setReference(update);
    setRatio(null);
  }
  function current(set:"target"|"reference",kind:"band"|"anchors"){
    return mapped[set==="target"?kind:kind==="band"?"referenceBand":"referenceAnchors"];
  }
  function onPlotSelected(event:any){
    const range=event?.range?.x;
    if(tool==="zoom"||!preview||!Array.isArray(range)||range.length!==2)return;
    const set=tool.startsWith("reference")?"reference":"target",kind=tool.endsWith("band")?"band":"anchors";
    const snap=snapDrag(preview.axis,Number(range[0]),Number(range[1]),kind==="band"?3:2);
    setShapeRev(r=>r+1);
    if(!snap.ok){setNotice({text:snap.message,warn:true});return;}
    setPair(set,kind,snap.values);
    const what=set==="reference"?(kind==="band"?"Reference band":"Reference baseline anchors"):(kind==="band"?"Band":"Baseline anchors");
    const next=kind==="band"&&!current(set,"anchors").ok;
    setNotice({text:`${what} set to ${snap.values[0]} → ${snap.values[1]} cm⁻¹ (snapped to measured points).${snap.notice?" "+snap.notice:""}${next?" Now drag across the baseline anchors; they must bracket the band.":""}`,warn:!!snap.notice});
    if(next)setTool(set==="target"?"anchors":"reference-anchors");
  }
  function onPlotRelayout(event:any){
    const edits=shapeEdits(event);
    if(!edits.size||!preview)return;
    setShapeRev(r=>r+1);
    for(const [i,edit] of edits){
      const role=roles[i];
      if(!role||role.part==="baseline")continue;
      const kind=role.part==="band"?"band":"anchors",was=current(role.set,kind);
      if(!was.ok)continue;
      let x0:number,x1:number;
      if(role.part==="band"){x0=edit.x0??was.low.wavenumber;x1=edit.x1??was.high.wavenumber;}
      else{x0=edit.x0??edit.x1!;x1=role.part==="anchor-low"?was.high.wavenumber:was.low.wavenumber;}
      const snap=snapDrag(preview.axis,x0,x1,kind==="band"?3:2);
      if(!snap.ok){setNotice({text:snap.message,warn:true});continue;}
      setPair(role.set,kind,snap.values);
      setNotice({text:`${role.set==="reference"?(kind==="band"?"Reference band":"Reference baseline anchors"):(kind==="band"?"Band":"Baseline anchors")} adjusted to ${snap.values[0]} → ${snap.values[1]} cm⁻¹ (snapped to measured points).${snap.notice?" "+snap.notice:""}`,warn:!!snap.notice});
    }
  }
  const describe=(sel:Selection|Refusal,kind:string,empty:boolean)=>sel.ok?
    <>{kind}: <strong>{sel.low.wavenumber} → {sel.high.wavenumber} cm⁻¹</strong> · {sel.points} measured points · physical lines {preview?.physical_lines[sel.rows[0]]}–{preview?.physical_lines[sel.rows[1]]}</>:
    <>{kind}: {empty?"not selected":<span className="warning-text">{sel.message}</span>}</>;
  function summary(set:"target"|"reference"){
    if(!preview)return null;
    const band=current(set,"band"),anchors=current(set,"anchors"),values=set==="target"?rows:reference;
    const feature=cfg.signal_type==="absorbance"?"a peak above the baseline (absorbance)":"a trough below the baseline (transmittance)";
    const b=anchors.ok?baselinePreview(preview.axis,preview.signal,anchors):null;
    return <div className="ftir-selection-summary" aria-label={set==="target"?"Selected target band":"Selected reference band"}>
      <p>{describe(band,set==="target"?"Band":"Reference band",values.slice(2).every(v=>!v.trim()))}</p>
      <p>{describe(anchors,"Baseline anchors",values.slice(0,2).every(v=>!v.trim()))}</p>
      {band.ok&&anchors.ok&&!anchorsBracketBand(anchors,band)&&<p className="warning">The baseline anchors must bracket the whole band; analysis will refuse this selection.</p>}
      {b&&<p className="hint" aria-label={set==="target"?"Baseline preview":"Reference baseline preview"}>Baseline preview{result||ratio?"":" (before analysis)"}: straight line through the measured points at {b.x0} cm⁻¹ (signal {b.y0}) and {b.x1} cm⁻¹ (signal {b.y1}), drawn as a solid line on the plot. The analysis measures {feature}.</p>}
    </div>;
  }
  const {comparisonView,viewError}=useMemo(()=>{
    try{if(viewMode==="offset"&&!offsetStep.trim())throw Error("Enter a finite vertical offset step.");
      return {comparisonView:overlayView(pinned,viewMode==="offset"?Number(offsetStep):0),viewError:""};
    }catch(e){return {comparisonView:null,viewError:errorMessage(e)};}
  },[pinned,viewMode,offsetStep]);
  const colors=["#1b528e","#c24e37","#238063","#8653a8","#c08518","#427d88","#676767","#a53d75"];
  const comparisonDatasets=useMemo(()=>(comparisonView??[]).map(({pin:p,signal,offset},i)=>{
    const ds=dataset(p.id,p.id+" · "+safePlotLabel(p.label),p.preview.axis,signal,p.preview.axis.map((_,i)=>i),p.preview.physical_lines,p.settings.axis_unit==="cm-1"?"cm⁻¹":"µm",p.settings.signal_type==="absorbance"?"AU":p.settings.signal_type==="transmittance_percent"?"%":"fraction");
    if(viewMode==="offset")ds.variables=ds.variables.map(v=>v.id==="signal"?{...v,displayOffset:offset,unshiftedValues:p.preview.signal}:v);
    return {...ds,color:colors[i]};
  }),[comparisonView,viewMode]);
  const comparisonPlot=usePlotProperties(comparisonDatasets,initialPlotSettings("axis",["signal"],[],false,pinned[0]?.settings.axis_unit==="cm-1"),pinned.map(p=>p.id+":"+p.preview.source_token).join("|")+":"+viewMode);
  return <section className="ftir-studio"><h2>FTIR · Experimental band analysis</h2>
    <p className="hint">Local, read-only preview. No data are saved to the research library yet. Two-column text or an explicitly mapped multi-column export. No automatic conversion or chemical assignment.</p>
    <StudioWorkspace explorer={<details className="source-drawer" open={!preview}><summary>Source spectrum</summary>    <h3>1 · Import spectrum</h3>
    <label className="field">Spectrum file<input ref={rawInput} type="file" accept=".csv,.txt,.tsv,.dat,.dpt,.prn,.asc" disabled={busy} onChange={e=>{setFile(e.target.files?.[0]||null);reset();}}/></label>
    <button className="subtle" disabled={busy||!file} onClick={suggest}>Suggest file settings</button>
    {suggestion&&<div className="panel">
      <strong>Proposed import — {suggestion.point_count} points, physical lines {suggestion.first_line}–{suggestion.last_line}</strong>
      <p className="hint">Observed first and last axis values: {suggestion.first_axis} → {suggestion.last_axis} (source values, units not inferred).</p>
      <p className="hint">{suggestion.settings.encoding} · {suggestion.settings.delimiter==="\t"?"Tab":suggestion.settings.delimiter} separator · decimal {suggestion.settings.decimal_mark} · {suggestion.settings.header_rows} header / {suggestion.settings.layout?.footer_rows??0} footer rows. Review before applying; axis unit and signal remain unset.</p>
      {suggestion.warnings.map((w,i)=><p className="warning" key={i}>{w}</p>)}
      <button disabled={busy} onClick={applySuggestion}>Apply proposed settings</button>
    </div>}
    <div className="controls">{select("encoding","Encoding",["utf-8","utf-8-sig","ascii","windows-1252","utf-16"])}{select("delimiter","Delimiter",[",",";","\t"])}{select("decimal_mark","Decimal mark",[".",","])}
      <label className="field">Header rows<input type="number" min="0" step="1" value={cfg.header_rows} disabled={busy} onChange={e=>change("header_rows",e.target.value)}/></label>
      {select("axis_unit","Axis unit",["cm-1","um"])}{select("signal_type","Signal",["absorbance","transmittance_fraction","transmittance_percent"])}</div>
    <label><input type="checkbox" checked={!!cfg.layout} disabled={busy} onChange={e=>{
      const enabled=e.target.checked;
      setCfg(s=>{const {layout,...base}=s;return enabled?{...base,layout:{footer_rows:0,column_count:2,axis_column:1,signal_column:2}}:base;});reset();
    }}/> Explicit file layout</label><br/>
    {cfg.layout&&<div className="controls">
      {([["footer_rows","Footer rows",0,1000],["column_count","Column count",2,64],["axis_column","Axis column (1-based)",1,64],["signal_column","Signal column (1-based)",1,64]] as const).map(([k,label,min,max])=>
        <label className="field" key={k}>{label}<input type="number" min={min} max={max} step="1" value={Number.isNaN(cfg.layout![k])?"":cfg.layout![k]} disabled={busy} onChange={e=>{
          const value=e.target.valueAsNumber;setCfg(s=>({...s,layout:{...s.layout!,[k]:value}}));reset();
        }}/></label>)}
      <p className="hint">Count footer rows from the last nonblank line. Every data row must have the declared width. Only the selected axis and signal columns are read; other columns are not analyzed.</p>
    </div>}
    {file&&<p className="hint">Active source: {safePlotLabel(file.name)}</p>}
</details>}
      properties={<>{preview?<><button className="subtle" disabled={busy} onClick={pin}>Pin spectrum for comparison</button><details className="ftir-band-properties" open><summary>Band analysis</summary>      {cfg.axis_unit==="cm-1"&&<>
      <h3>3 · Choose band on the plot</h3>
      <p className="hint">Choose <strong>Select band</strong> above the plot and drag across the band, then <strong>Select baseline anchors</strong> and drag across a wider range that brackets it. Drag the shaded band edges or the dashed anchor lines to adjust them. Every selection snaps to measured points; the original spectrum is unchanged.</p>
      {summary("target")}
      <details className="ftir-manual"><summary>Advanced: enter target wavenumbers manually</summary>
      <p className="hint">Enter lower and upper wavenumbers in either order. Bounds select the nearest measured points; midpoint ties select inward. Plot selections fill these fields with the snapped measured wavenumbers.</p>
      <div className="ftir-ranges">{(["anchors","band"] as const).map((kind,i)=><FtirWavenumberRange key={kind}
        title={kind==="anchors"?"Target anchors":"Target band"} values={rows.slice(i*2,i*2+2)} selection={mapped[kind]}
        lines={preview.physical_lines} busy={busy} onChange={(bound,value)=>{setRows(r=>r.map((v,j)=>j===i*2+bound?value:v));setResult(null);setRatio(null);}}/>)}</div>
      </details>
      <label className="field">Relative tie tolerance (0 to &lt;1)<input value={tolerance} disabled={busy} placeholder="e.g. 0.001" onChange={e=>{setTolerance(e.target.value);setResult(null);setRatio(null);}}/></label>
      </>}
      {cfg.axis_unit!=="cm-1"&&<p className="warning">Band analysis requires wavenumber units; no wavelength conversion is performed.</p>}
      {ratioAvailable&&<div className="panel">
        <h3>Internal reference band ratio</h3>
        <p className="hint">The selection above defines the target. Choose a separate, non-overlapping reference band on the same spectrum with <strong>Select reference band</strong> and <strong>Select reference anchors</strong>. Reference stability and Beer–Lambert behavior are experiment assumptions, not automatically verified.</p>
        {summary("reference")}
        <details className="ftir-manual"><summary>Advanced: enter reference wavenumbers manually</summary>
        <div className="ftir-ranges">{(["referenceAnchors","referenceBand"] as const).map((kind,i)=><FtirWavenumberRange key={kind}
          title={kind==="referenceAnchors"?"Reference anchors":"Reference band"} values={reference.slice(i*2,i*2+2)} selection={mapped[kind]}
          lines={preview.physical_lines} busy={busy} onChange={(bound,value)=>{setReference(r=>r.map((v,j)=>j===i*2+bound?value:v));setRatio(null);}}/>)}</div>
        </details>
        <div className="controls">
          <label className="field">Ratio quantity<select value={quantity} disabled={busy} onChange={e=>{setQuantity(e.target.value);setRatio(null);}}><option value="">Choose</option><option value="height">Baseline-corrected height</option><option value="area">Signed band area</option></select></label></div>
        <button disabled={busy} onClick={analyzeRatio}>Calculate target/reference ratio</button>
      </div>}
</details><AxisProperties controller={plot} datasets={datasets} collapsed/></>:<p className="hint">Choose a source and confirm its units before analysis.</p>}</>}
      actions={<>{busy&&<p role="status">Working…</p>}{error&&<p className="warning workspace-error" role="alert">{error}</p>}
        {preview?<button className="primary" disabled={busy||cfg.axis_unit!=="cm-1"} onClick={analyze}>Analyze selected band</button>:
          <button className="primary" disabled={busy||!file} onClick={load}>Confirm units & preview</button>}</>}>
      {preview?<><h3>2 · Review measured spectrum</h3>
        {cfg.axis_unit==="cm-1"&&<div className="ftir-plot-tools" role="radiogroup" aria-label="Plot tool">
          {(["zoom","band","anchors",...(ratioAvailable?["reference-band","reference-anchors"]:[])] as Tool[]).map(t=>
            <label key={t} className={"ftir-tool"+(tool===t?" active":"")}><input type="radio" name="ftir-plot-tool" checked={tool===t} disabled={busy||(t!=="zoom"&&!plotSelectable)}
              onChange={()=>{setTool(t);setShapeRev(r=>r+1);}}/>{toolNames[t]}</label>)}
        </div>}
        {cfg.axis_unit==="cm-1"&&!plotSelectable&&<p className="hint">Plot selection needs Wavenumber on a linear X axis (Axis Properties). Manual entry is available under Advanced.</p>}
        {cfg.axis_unit==="cm-1"&&plotSelectable&&<p className="hint">{tool==="zoom"?"Zoom / pan: drag to zoom, or use the pan tool in the plot toolbar; double-click to reset. Selections are not changed.":
          `${toolNames[tool]}: drag horizontally across the spectrum. Zoom and pan are paused until you choose Zoom / pan.`}</p>}
        {notice.text&&<p className={notice.warn?"warning":"ok-text"} role="status" aria-label="Plot selection">{notice.text}</p>}
        <ScientificPlot controller={plot} filename="vitrifit-ftir-spectrum" interaction={plotSelectable?{dragmode:tool==="zoom"?"zoom":"select",shapes,onSelected:onPlotSelected,onRelayout:onPlotRelayout,revision:(preview?.source_token??"")+":"+shapeRev}:undefined}/>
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
        <p className="hint">{preview.point_count} points · {preview.axis_orientation} file order</p>
        <details><summary>Spectrum provenance</summary><p className="hint">SHA-256 {preview.raw_sha256}</p></details>
        {preview.import_warnings.map((w,i)=><p className="warning" key={i}>{w}</p>)}
</>:<p className="workspace-empty">Import a spectrum to inspect its measured values. Axis settings only affect the display.</p>}
    </StudioWorkspace>
    <div className="panel"><h3>Spectrum comparison ({pinned.length}/8)</h3>
      <p className="hint">Load a spectrum with its own settings, then pin it. Pinned raw traces stay in this session when loading a different file. Only identical declared axis and signal units are allowed. Compare unshifted spectra or add an explicit vertical offset for a publication figure. No resampling, normalization or baseline subtraction. Band analysis always uses unshifted source values.</p>
      <p className="hint">Session files contain original research data. Store them privately. Opening a session replaces pinned traces only after all sources are verified; it restores labels and order, not display offsets or analysis results, and does not write to the library.</p>
      <button disabled={busy||!pinned.length} onClick={save}>Save FTIR session</button>
      <label className="field">Open saved FTIR session (replace pinned traces)<input type="file" accept=".json" disabled={busy} onChange={e=>{const f=e.target.files?.[0];e.target.value="";if(f)void restore(f);}}/></label>
      {pinned.length>0&&<>
        <div className="controls">
          <label className="field">Comparison view<select value={viewMode} onChange={e=>setViewMode(e.target.value as "overlay"|"offset")}><option value="overlay">Unshifted overlay</option><option value="offset">Vertical offset (display only)</option></select></label>
          {viewMode==="offset"&&<label className="field">Offset step per trace (signal units)<input type="number" step="any" value={offsetStep} onChange={e=>setOffsetStep(e.target.value)}/></label>}
        </div>
        <p className="hint">Trace order defines the offset: first trace = 0; each next trace = index × step. Offset is additive and never changes source values or band analysis. Table offsets are rounded for readability; CSV retains full precision.</p>
        <table><thead><tr><th>Trace</th><th>Figure label</th><th>Points</th><th>Offset</th><th>Action</th></tr></thead><tbody>{pinned.map((p,i)=><tr key={p.id}>
          <td style={{color:colors[i]}}>{p.id}</td>
          <td title={p.preview.raw_sha256}><input aria-label={"Label "+p.id} maxLength={100} disabled={busy} value={p.label} onChange={e=>{const label=e.target.value? safePlotLabel(e.target.value):"";setPinned(a=>a.map(x=>x.id===p.id?{...x,label}:x));}} onBlur={()=>setPinned(a=>a.map(x=>x.id===p.id?{...x,label:safePlotLabel(x.label)}:x))}/></td>
          <td>{p.preview.point_count}</td><td title={comparisonView?String(comparisonView[i].offset):undefined}>{comparisonView?Number(comparisonView[i].offset.toPrecision(8)):"—"}</td><td><button disabled={busy||i===0} className="subtle" aria-label={"Move "+p.id+" up"} onClick={()=>setPinned(a=>moveSpectrum(a,p.id,-1))}>↑</button> <button disabled={busy||i===pinned.length-1} className="subtle" aria-label={"Move "+p.id+" down"} onClick={()=>setPinned(a=>moveSpectrum(a,p.id,1))}>↓</button> <button disabled={busy} className="subtle" onClick={()=>setPinned(a=>a.filter(x=>x.id!==p.id))}>Remove {p.id}</button> <button disabled={busy} className="subtle" onClick={()=>reopen(p)}>Use {p.id} for analysis</button></td></tr>)}</tbody></table>
        {viewError&&<p className="warning" role="alert">{viewError}</p>}
        {comparisonView&&<><div className="comparison-plot-workspace"><div><ScientificPlot controller={comparisonPlot} filename={"vitrifit-ftir-"+viewMode}/></div><aside aria-label="Comparison Properties"><AxisProperties controller={comparisonPlot} datasets={comparisonDatasets}/></aside></div>
        <button className="subtle" onClick={()=>downloadBlob(offsetOverlayCsv(comparisonView),"vitrifit-ftir-figure-points.csv","text/csv")}>Export figure points CSV</button>{" "}
        <button className="subtle" onClick={()=>downloadBlob(JSON.stringify({schema:"ftir-figure-display-v1",view_mode:viewMode,offset_step:viewMode==="offset"?Number(offsetStep):0,traces:comparisonView.map(({pin:p,offset},i)=>({id:p.id,label:safePlotLabel(p.label),color:colors[i],vertical_offset:offset,settings:p.settings,raw_sha256:p.preview.raw_sha256,source_token:p.preview.source_token,point_count:p.preview.point_count,axis_orientation:p.preview.axis_orientation,import_warnings:p.preview.import_warnings}))},null,2),"vitrifit-ftir-figure-provenance.json","application/json")}>Export figure provenance JSON</button></>}
        {" "}<button className="subtle" onClick={()=>downloadBlob(overlayCsv(pinned),"vitrifit-ftir-overlay-display.csv","text/csv")}>Export unshifted points CSV</button>
        {" "}<button className="subtle" onClick={()=>downloadBlob(JSON.stringify({schema:"ftir-overlay-display-v1",traces:pinned.map(p=>({id:p.id,label:safePlotLabel(p.label),settings:p.settings,raw_sha256:p.preview.raw_sha256,source_token:p.preview.source_token,point_count:p.preview.point_count,axis_orientation:p.preview.axis_orientation,import_warnings:p.preview.import_warnings}))},null,2),"vitrifit-ftir-overlay-provenance.json","application/json")}>Export unshifted provenance JSON</button>
        <p className="hint">Use the plot camera icon to export SVG.</p>
      </>}
    </div>
  </section>;
}
