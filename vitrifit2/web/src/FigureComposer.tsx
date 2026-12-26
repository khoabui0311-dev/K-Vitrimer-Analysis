import {ExploratoryChoice,UnqualifiedNote,unqualifiedReason,unqualifiedRuns} from "./Qualification";
import {PlotProperties,curveName,letter,dimensions,fonts,plotStyle,gaps} from "./PlotProperties";
import {canOverlay,transferPlots,type Snapshot,type SourceView,type Trace,type Transfer} from "./figureTransfer";
import {autoSize,chosenSize,overlayTraces,sharedNames,transferTraces} from "./figureDraft";
import {UnsavedFigure} from "./UnsavedFigure";
import {exportFileName,sendToDownloads,sha256,type ExportFormat} from "./figureExport";
import {Fragment,useEffect,useMemo,useRef,useState,type KeyboardEvent as Keys} from "react";
import Remembered from "./Remembered";
import StatusLabel from "./StatusLabel";
import {FigureCanvas} from "./FigureCanvas";
import {viewText,withView} from "./sourceView";
import {CalculatedInspector,type Look} from "./CalculatedInspector";
import type {Pick} from "./figurePick";
import {FigureLibrary} from "./FigureLibrary";
import {AnnotationEditor,AnnotationList,AnnotationTools,NumberField} from "./AnnotationEditor";
import {FigureParts,type PartRow} from "./FigureParts";
import {FigureWorkspace,useLowWindow} from "./FigureWorkspace";
import {sideNames,usedSides} from "./genericPlot";
import {dropDraft,forgetStyle,grownFrom,keepDraft,keepLeaving,readDrafts,remember,remembered,styleFor,windowId,type Draft} from "./figureMemory";
import {usePreview} from "./usePreview";
import {plain,type Annotation,type AnnotationType,type PanelGeometry} from "./figureAnnotations";
import {LayoutFields,Preflight,ExportNotes,PT_PER_MM,SymbolBar,useLastInput,type Check,type StudioOptions} from "./FigureLayout";
import {record,redo,start,undo} from "./figureHistory";
import {api,figureExport,errorMessage,errorStatus} from "./api";
import {LinkNote,linkText,type Link} from "./FigureLink";

type Artwork={file:string;format:string;dpi?:number;sha256?:string;warnings?:string[]};
type Advisory = {column:string; checks:{rule:string;status:string;detail:string}[]};

function PreviewChecks({report}:{report:Advisory|null}) {
  if(!report) return null;
  return <details className="hint">
    <summary>Artwork checks · ACS AMI {report.column} column (experimental)</summary>
    <p>Illustrative manuscript profile based on width (single up to 85 mm). Review the exported file and your journal’s current instructions.</p>
    <ul>{report.checks.map(c=><li key={c.rule}><strong>{c.status}</strong> · {c.rule.replaceAll("_"," ")} · {c.detail}</li>)}</ul>
  </details>;
}

type Run = {id:string;curve_id:string;sample_id:string;sample_name:string;project_name:string;temperature_c:number;
  model:string;tau_definition:string;original_filename:string;source_curve_id:string;is_current:boolean;results?:{flag_codes?:string[]}};
type Preset = {id:string;name:string;settings:Record<string,unknown>};
type Source = {id:string;name:string;kind:"tts"|"spectrum";created_at:string};
type MaterialSource={analysis_id:string;measurement_id:string;technique:"DMA"|"DSC"|"Tensile";
  sample_id:string;sample_name:string;project_name:string;specimen_label:string;source_filename:string;algorithm_version:string;
  workspace_analysis_id?:string;label?:string|null;sheet?:string|null;window?:{row_start:number;row_end:number;direction:string}};
type Kind = "snapshot"|"relaxation"|"kinetics"|"tts"|"shift_factors"|"spectrum"|"reconstruction"|
  "dma_storage"|"dma_loss"|"dma_tan_delta"|"dsc_heat_flow"|"tensile_engineering"|"tensile_true";
type Regression = {id:string;name:string;mode:string};
type Panel = {kind:Kind;comparison_id?:string;source_figure_id?:string;source_panel?:number;kinetic_report?:Parameters<typeof unqualifiedRuns>[0];time_unit?:string;snapshot?:Snapshot;run_ids:string[];session_ids:string[];measurement_analysis_ids?:string[];material_yscale?:string;xscale:"auto"|"linear"|"log";
  modulus:"observed"|"absolute";annotations?:Annotation[];kinetic_model:"Arrhenius"|"VFT";arrhenius_policy:string;
  windows:Record<string,number[]>;exploratory_run_ids?:string[]}&Look;
type Design = {columns:number;panels:Panel[];style:Record<string,unknown>};
type Project = {id:string;name:string;created_at:string;version?:number};
type Template = Project & {design:Design};
type Saved = Project & {version:number;versions:{id:string;version:number;created_at:string}[];latest_id:string;removed:boolean;design:Design;stale_run_ids:string[];provenance:{panels:{panel:string;kind:Kind;run_ids:string[];
  session_ids:string[];measurement_analysis_ids?:string[];limitations?:string[];eligibility?:{excluded:{run_id:string;reason:string;temperature_c:number}[];
  warnings:{run_id:string;reason:string;temperature_c:number}[];unqualified?:{run_id:string}[]}}[]}};
const single="ACS/RSC Single-Column (85 x 75 mm)", double="ACS/RSC Double-Column (170 x 140 mm)";
const kinds:Record<Kind,string>={snapshot:"Transferred plot",relaxation:"Relaxation observations",kinetics:"Arrhenius / VFT kinetics",
  tts:"TTS master curve candidate",shift_factors:"TTS shift factors",spectrum:"Relaxation spectrum",
  reconstruction:"Spectrum reconstruction",dma_storage:"DMA storage modulus E′",
  dma_loss:"DMA loss modulus E″",dma_tan_delta:"DMA tan δ",dsc_heat_flow:"DSC heat flow",
  tensile_engineering:"Engineering stress–strain",tensile_true:"Estimated true stress–strain"};
const isFit=(kind:Kind)=>kind==="relaxation"||kind==="kinetics";
const isMaterial=(kind:Kind)=>kind.startsWith("dma_")||kind.startsWith("dsc_")||kind.startsWith("tensile_");
const materialTechnique=(kind:Kind)=>kind.startsWith("dma_")?"DMA":kind.startsWith("dsc_")?"DSC":"Tensile";
const sourceIds=(p:Panel)=>p.snapshot?[p.snapshot.kind]:isFit(p.kind)?p.run_ids:isMaterial(p.kind)?p.measurement_analysis_ids||[]:p.session_ids;
const fresh=(kind:Kind="relaxation"):Panel=>({kind,comparison_id:undefined,source_figure_id:undefined,source_panel:undefined,time_unit:"s",run_ids:[],session_ids:[],measurement_analysis_ids:[],material_yscale:"auto",xscale:"auto",modulus:"observed",
  legend:true,legend_position:"best",kinetic_model:"Arrhenius",arrhenius_policy:"equal_temperature_mean_ln_tau_v1",windows:{}});
export const initial:Design={columns:2,panels:[fresh(),fresh("kinetics")],style:{
  pub_preset:double,pub_w:17,pub_h:14,pub_relfont_family:"DejaVu Sans",
  pub_rel_lbl_sz:9,pub_rel_num_sz:8,pub_rel_ms:3,pub_rel_lw:1.2,pub_rellegfont:7,pub_colorspace:"RGB"}};
const styleKeys=Object.keys(initial.style).concat("pub_rel_mirror","pub_dpi","pub_transparent","pub_text_mode","pub_panel_label","pub_panel_sz","pub_panel_bold","pub_axis_lw","pub_margin_mm","pub_gap_x_mm","pub_gap_y_mm",
  "pub_shared_legend","pub_legend_cols","pub_tick_dir","pub_tick_len","pub_minor_ticks","pub_plot_w_mm","pub_plot_h_mm","pub_all_vertices","pub_svg_outlines");
function rasterTooLarge(style:Record<string,unknown>,fmt:string,dpi:number) {
  const cmyk=String(style.pub_colorspace||"RGB").startsWith("CMYK");
  if(!cmyk&&["pdf","svg"].includes(fmt))return false;
  const [w,h]=style.pub_preset===single?[8.5,7.5]:style.pub_preset===double?[17,14]:[Number(style.pub_w),Number(style.pub_h)];
  return w/2.54*h/2.54*dpi*dpi>40_000_000;
}
const label=(r:Run)=>r.project_name+" / "+r.sample_name+" · "+r.temperature_c+" °C · "+r.source_curve_id+" · "+r.model+" · "+r.id.slice(0,6)+(r.is_current?"":" (historical)");

function PanelEditor({panel,index,count,runs,sessions,materials,update,move,remove,regressions,bind}:{panel:Panel;
  regressions:Regression[];bind:(id:string)=>void;index:number;count:number;
  runs:Run[];sessions:Source[];materials:MaterialSource[];update:(p:Partial<Panel>)=>void;move:(offset:number)=>void;remove:()=>void}) {
  const [filter,setFilter]=useState("");
  const kind=panel.kind,fit=isFit(kind),material=isMaterial(kind),sessionKind=kind==="tts"||kind==="shift_factors"?"tts":"spectrum";
  const matchingMaterials=materials.filter(m=>m.technique===materialTechnique(kind));
  const sampleOptions=Array.from(new Map((material?matchingMaterials:runs).map(r=>[r.sample_id,r])).values());
  const shown=runs.filter(r=>!filter||r.sample_id===filter);
  function toggle(id:string,checked:boolean){
    const key=fit?"run_ids":material?"measurement_analysis_ids":"session_ids";
    const ids=sourceIds(panel);
    update({[key]:checked?[...ids,id]:ids.filter(v=>v!==id),
      ...(kind==="kinetics"?{exploratory_run_ids:(panel.exploratory_run_ids??[]).filter(v=>checked||v!==id)}:{})});
  }
  const bound=kind==="kinetics" && Boolean(panel.comparison_id||panel.source_figure_id);
  const selected=sourceIds(panel);
  const selectedSamples=Array.from(new Map(runs.filter(r=>panel.run_ids.includes(r.id)).map(r=>[r.sample_id,r])).values());
  return <div className="composer-panel">
    <div className="card-head"><h3>({String.fromCharCode(97+index)}) {kinds[kind]}</h3>
      <div className="controls">
        <button className="subtle" aria-label={"Move panel "+(index+1)+" earlier"} disabled={index===0} onClick={()=>move(-1)}>↑</button>
        <button className="subtle" aria-label={"Move panel "+(index+1)+" later"} disabled={index===count-1} onClick={()=>move(1)}>↓</button>
        <button className="subtle" disabled={count===1} onClick={remove}>Remove</button></div></div>
    <div className="controls"><label className="field">Panel content<select value={kind} onChange={e=>{update(fresh(e.target.value as Kind));setFilter("");}}>
      {Object.entries(kinds).filter(([id])=>id!=="snapshot").map(([v,k])=><option value={v} key={v}>{k}</option>)}</select></label>
      {(fit||material)&&<label className="field">Filter samples<select value={filter} onChange={e=>setFilter(e.target.value)}>
        <option value="">All samples</option>{sampleOptions.map(r=><option value={r.sample_id} key={r.sample_id}>{r.project_name} · {r.sample_name}</option>)}</select></label>}
      {["relaxation","tts","reconstruction"].includes(kind)&&<label className="field">Time scale<select value={panel.xscale} onChange={e=>update({xscale:e.target.value as Panel["xscale"]})}>
        <option value="auto">Auto (preserve zero)</option><option value="log">Log</option><option value="linear">Linear</option></select></label>}
      {["relaxation","tts","spectrum","reconstruction"].includes(kind)&&<label className="field">Display time
        <select value={panel.time_unit??"s"} onChange={e=>update({time_unit:e.target.value})}>
          <option value="s">Seconds (s)</option><option value="min">Minutes (min)</option><option value="h">Hours (h)</option>
        </select></label>}
      {kind==="relaxation"&&<label className="field">Modulus<select value={panel.modulus} onChange={e=>update({modulus:e.target.value as Panel["modulus"]})}>
        <option value="observed">G / first retained G</option><option value="absolute">Absolute (MPa)</option></select></label>}
      {material&&<label className="field">Y scale<select value={panel.material_yscale||"auto"} onChange={e=>update({material_yscale:e.target.value})}>
        <option value="auto">Auto (preserve zero)</option><option value="linear">Linear</option><option value="log">Log (positive values only)</option></select></label>}
      {kind==="kinetics"&&<label className="field">Regression source
        <select value={panel.comparison_id??(panel.source_figure_id?"figure":"")} onChange={e=>bind(e.target.value)}>
          <option value="">Calculate from selected revisions</option>
          {panel.source_figure_id&&<option value="figure">Saved panel regression</option>}
          {regressions.map(r=><option key={r.id} value={r.id}>{r.name}</option>)}
        </select></label>}
      {kind==="kinetics"&&<label className="field">Kinetic fit<select disabled={bound} value={panel.kinetic_model} onChange={e=>update({kinetic_model:e.target.value as Panel["kinetic_model"]})}><option>Arrhenius</option><option>VFT</option></select></label>}
      <label className="figure-check"><input type="checkbox" checked={panel.legend} onChange={e=>update({legend:e.target.checked})}/>Legend</label>
      {panel.legend&&<label className="field">Legend position<select value={panel.legend_position||"best"} onChange={e=>update({legend_position:e.target.value})}>
        {["best","upper left","upper right","lower left","lower right","below"].map(v=><option key={v}>{v}</option>)}</select></label>}
    </div>
    {bound&&<p className="hint">Pinned regression and observations. Choose a new calculation to change the selection.</p>}
    <fieldset disabled={bound} style={{padding:0,border:0,minWidth:0}}>
    <p className="hint">{selected.length} selected. {fit?"Select saved fit revisions. Filter does not discard hidden selections.":material?"Choose one saved analysis per measurement in each panel. Guided windows preserve their selected rows and scan direction; use separate panels for additional windows from the same measurement. Filtering keeps selections.":"Choose saved Advanced Relaxation sessions. Incompatible overlays will be rejected; use separate panels instead."}</p>
    <div className="composer-source">
      {fit?shown.map(r=><label className="profile-analysis-row" key={r.id}><input type="checkbox" checked={selected.includes(r.id)}
        disabled={!selected.includes(r.id)&&selected.length>=40} onChange={e=>toggle(r.id,e.target.checked)}/>{label(r)}</label>):material?
        matchingMaterials.filter(m=>!filter||m.sample_id===filter).map(m=><label className="profile-analysis-row" key={m.analysis_id}>
          <input type="checkbox" checked={selected.includes(m.analysis_id)} disabled={!selected.includes(m.analysis_id)&&(selected.length>=20||
            matchingMaterials.some(other=>other.measurement_id===m.measurement_id&&selected.includes(other.analysis_id)))}
            onChange={e=>toggle(m.analysis_id,e.target.checked)}/>{m.project_name} / {m.sample_name} · {m.specimen_label} · {m.source_filename}
          {m.workspace_analysis_id&&m.window?<> · Guided {m.window.direction} · observations {m.window.row_start}–{m.window.row_end} (0-based)
            {m.sheet?" · sheet "+m.sheet:""}{m.label?" · "+m.label:""} · {m.workspace_analysis_id.slice(0,6)}</>:
            <> · Legacy · {m.analysis_id.slice(0,6)}</>}</label>):
        sessions.filter(s=>s.kind===sessionKind).map(s=><label className="profile-analysis-row" key={s.id}><input type="checkbox" checked={selected.includes(s.id)}
          disabled={!selected.includes(s.id)&&selected.length>=6} onChange={e=>toggle(s.id,e.target.checked)}/>{s.name} · {new Date(s.created_at).toLocaleString()} · {s.id.slice(0,6)}</label>)}
      {fit&&!shown.length&&<p className="hint">No saved fits in this selection.</p>}
      {material&&!matchingMaterials.length&&<p className="hint">Import and analyze a {materialTechnique(kind)} measurement in DMA · DSC · Rheology · Tensile first.</p>}
      {!fit&&!material&&!sessions.some(s=>s.kind===sessionKind)&&<p className="hint">Create a {sessionKind} session in Advanced Relaxation first.</p>}
    </div>
    {kind==="kinetics"&&<>
      {!bound&&<ExploratoryChoice chosen={panel.exploratory_run_ids??[]} onChange={exploratory_run_ids=>update({exploratory_run_ids})}
        items={runs.filter(r=>panel.run_ids.includes(r.id)).map(r=>({id:r.id,label:label(r),reason:unqualifiedReason(r.model,r.results??{})}))}/>}
      {panel.kinetic_model==="Arrhenius"&&<label className="field">Replicate regression policy
        <select value={panel.arrhenius_policy} onChange={e=>update({arrhenius_policy:e.target.value})}>
          <option value="equal_temperature_mean_ln_tau_v1">Equal weight per temperature (current)</option>
          <option value="legacy_all_observations_v0">All observations (legacy)</option></select></label>}
      <p className="hint">{panel.arrhenius_policy==="equal_temperature_mean_ln_tau_v1"?"Equal-weight mean ln(τ) at each distinct temperature; individual replicates remain visible.":"Historical all-observation policy."}</p>
      {selectedSamples.map(r=>{
        const values=runs.filter(v=>v.sample_id===r.sample_id&&panel.run_ids.includes(v.id)).map(v=>v.temperature_c);
        const current=panel.windows[r.sample_id];
        return <div key={r.sample_id} className="window-row"><span>{r.sample_name}</span>
          <label className="figure-check"><input type="checkbox" checked={Boolean(current)} onChange={e=>{
            const windows={...panel.windows}; if(e.target.checked)windows[r.sample_id]=[Math.min(...values),Math.max(...values)];else delete windows[r.sample_id];update({windows});
          }}/>Set window (°C)</label>{current&&<>
            <input aria-label={r.sample_name+" minimum temperature"} type="number" value={current[0]} onChange={e=>update({windows:{...panel.windows,[r.sample_id]:[Number(e.target.value),current[1]]}})}/>
            <input aria-label={r.sample_name+" maximum temperature"} type="number" value={current[1]} onChange={e=>update({windows:{...panel.windows,[r.sample_id]:[current[0],Number(e.target.value)]}})}/>
          </>}</div>;})}
    </>}
    </fieldset>
  </div>;
}

export default function FigureComposer({runs,presets,reloadPresets,incoming,received,back,visible,plotData,analyses,legacy}:{
  runs:Run[];presets:Preset[];reloadPresets:()=>Promise<unknown>;incoming:Transfer|null;received:()=>void;back?:()=>void;visible:boolean;
  plotData:()=>void;analyses:()=>void;legacy:()=>void}) {
  const [history,setHistory]=useState(()=>start<Design>(initial));
  const design=history.present;
  const setDesign=(next:Design|((d:Design)=>Design))=>setHistory(h=>record(h,typeof next==="function"?next(h.present):next,Date.now()));
  // A new or reopened figure starts its own history. Undo never crosses into another figure.
  const openDesign=(next:Design)=>setHistory(start(next));
  const [name,setName]=useState("");
  const [regressions,setRegressions]=useState<Regression[]>([]);
  const [sessions,setSessions]=useState<Source[]>([]);
  const [materials,setMaterials]=useState<MaterialSource[]>([]);
  const [projects,setProjects]=useState<Project[]>([]);
  const [templates,setTemplates]=useState<Project[]>([]);
  const [templateId,setTemplateId]=useState("");
  const [templateName,setTemplateName]=useState("");
  const [saved,setSaved]=useState<Saved|null>(null);
  // The saved figure an unsaved one belongs to, until its record was read. Only a person detaches the two.
  const [link,setLink]=useState<Link|null>(null);
  const wanted=useRef<Link|null>(null);
  const relink=(next:Link|null)=>{wanted.current=next;setLink(next);};
  const [busy,setBusy]=useState(false);
  const [feedback,setFeedback]=useState("");
  const [error,setError]=useState("");
  const [fmt,setFmt]=useState("tiff");
  const [dpi,setDpi]=useState(600);
  const fingerprint=useMemo(()=>JSON.stringify(design),[design]);
  // Unsaved edits: anything that differs from the last saved, reopened or newly sent figure.
  const state=(d:Design,n:string)=>JSON.stringify([d,n]);
  const [clean,setClean]=useState(()=>state(initial,""));
  const dirty="["+fingerprint+","+JSON.stringify(name)+"]"!==clean;
  const [leaving,setLeaving]=useState<{go:()=>void}|null>(null);
  const guard=(go:()=>void)=>{if(dirty)setLeaving({go});else go();};
  useEffect(()=>{
    if(!dirty)return;
    const stay=(e:BeforeUnloadEvent)=>{e.preventDefault();e.returnValue="";};
    window.addEventListener("beforeunload",stay);
    return ()=>window.removeEventListener("beforeunload",stay);
  },[dirty]);
  const transferred=design.panels[0]?.kind==="snapshot";
  const ready=design.panels.every(p=>sourceIds(p).length>0);
  const [live,setLive]=useState(false); // calculated figure: drawn from the first request on
  const [view,setView]=useState<"sources"|"figure"|"saved">("sources"); // calculated figure: what the middle shows
  const drawing=usePreview(design,fingerprint,visible&&(transferred||live&&ready));
  const preview=useMemo(()=>drawing.seen&&{sources:drawing.seen.design.panels.map(sourceIds),
    ...drawing.seen.preview as {url:string;advisory:Advisory|null;notices:string[];caption:string[];geometry?:PanelGeometry[];checks?:Check[]}},[drawing.seen]);
  const {valid,error:previewError}=drawing;
  useEffect(()=>{
    if(!visible)return;
    let live=true;
    if(incoming || transferred){
      api<Project[]>("/figure-compositions").then(items=>{if(live)setProjects(items);})
        .catch(e=>{if(live)setError(errorMessage(e));});
      return ()=>{live=false;};
    }
    api<Regression[]>("/comparisons").then(items=>{if(live)setRegressions(items.filter(r=>r.mode==="kinetics"));})
      .catch(e=>{if(live)setError(errorMessage(e));});
    Promise.all([api<Source[]>("/advanced-relaxation"),api<Project[]>("/figure-compositions"),
        api<MaterialSource[]>("/figure-compositions/material-sources"),api<Project[]>("/figure-templates")])
    .then(([sessions,projects,materials,templates])=>{if(live){setSessions(sessions);setProjects(projects);setMaterials(materials);setTemplates(templates);}})
    .catch(e=>{if(live)setError(errorMessage(e));});return()=>{live=false;};},[visible,transferred]);
  // Fits may be superseded on another page while this figure stays open. Only that list is read again.
  useEffect(()=>{
    if(!visible||!saved)return;
    let live=true;
    api<Saved>("/figure-compositions/"+saved.id).then(now=>{if(live)setSaved(old=>old?.id===now.id?{...old,stale_run_ids:now.stale_run_ids}:old);})
      .catch(e=>{if(live)setError(errorMessage(e));});
    return ()=>{live=false;};
  },[visible]);
  // Page size and type chosen by hand are used for the next new figure too.
  const setStyle=(values:Record<string,unknown>)=>{
    setDesign(d=>({...d,style:{...d.style,...values}}));
    remember(values,{...design.style,...values},design.panels.length);
  };
  const style=(key:string,value:unknown)=>setStyle({[key]:value});
  function update(index:number,p:Partial<Panel>){setDesign(d=>({...d,panels:d.panels.map((old,i)=>i===index?{...old,...p}:old)}));}
  function remove(index:number){setDesign(d=>({...d,columns:Math.min(d.columns,d.panels.length-1),panels:d.panels.filter((_,i)=>i!==index)}));}
  function move(index:number,offset:number){setDesign(d=>{const panels=[...d.panels];[panels[index],panels[index+offset]]=[panels[index+offset],panels[index]];return {...d,panels};});}
  const [newPresets,setNewPresets]=useState<Preset[]>([]);
  const styles=[...newPresets.filter(p=>!presets.some(q=>q.id===p.id)),...presets];
  async function action(task:()=>Promise<void>){setBusy(true);setError("");try{await task();return true;}catch(e){setError(errorMessage(e));return false;}finally{setBusy(false);}}
  function bind(index:number,id:string) {
    if(!id){update(index,{comparison_id:undefined,source_figure_id:undefined,source_panel:undefined});return;}
    void action(async()=>{
      const session=await api<{run_ids:string[];settings:any}>("/comparisons/"+id);
      const report=session.settings.project_report??session.settings.workbook_report;
      if(!report)throw Error("This historical selection has no saved regression. Calculate and save one in Compare first.");
      update(index,{comparison_id:id,source_figure_id:undefined,source_panel:undefined,exploratory_run_ids:undefined,
        run_ids:session.run_ids,kinetic_model:report.kinetic_model,windows:report.windows_c,
        arrhenius_policy:report.arrhenius_policy??"equal_temperature_mean_ln_tau_v1"});
    });
  }
  function editorDesign(result:Saved):Design {
    return {...result.design,panels:result.design.panels.map((panel,i)=>{
      const {kinetic_report,...settings}=panel;
      return kinetic_report && !settings.comparison_id ? {...settings,source_figure_id:result.id,source_panel:i} : settings;
    })};
  }
  /** "changes" adds a version to the open figure. "new" stores an independent figure. A failed save leaves the draft as it is. */
  async function save(mode:"changes"|"new"){
    const done=await store(mode);
    // The library may hold a version whose confirmation never arrived. The list shows it.
    if(!done)api<Project[]>("/figure-compositions").then(setProjects).catch(()=>{});
    return done;
  }
  async function store(mode:"changes"|"new"){return action(async()=>{
    const same=saved&&name.trim()===saved.name;
    const result=mode==="changes"&&saved?await api<Saved>("/figure-compositions/"+saved.latest_id+"/versions","POST",{...design,name,opened_name:saved.name}):
      await api<Saved>("/figure-compositions","POST",{...design,name:same?name.trim().slice(0,193)+" (copy)":name});
    setSaved(result);setName(result.name);
    setProjects(old=>[result,...old.filter(p=>mode==="new"||!result.versions.some(v=>v.id===p.id))]);
    setFeedback(mode==="changes"?"Saved as version "+result.version+". Earlier versions are kept.":"");
    const next=editorDesign(result);
    setHistory(h=>({...h,present:next,path:""}));setClean(state(next,result.name));setRestored(false);
  });}
  async function reopen(id:string){
    if(!id)return;
    await action(async()=>{const result=await api<Saved>("/figure-compositions/"+id);relink(null);setSaved(result);
      const next=editorDesign(result);
      openDesign(next);setClean(state(next,result.name));
      setName(result.name);drawing.reset();activate(0);setPending(null);setFeedback("");setRestored(false);setFollowed(false);
      if(result.design.panels[0].snapshot)setFmt("svg");else{setLive(true);setView("figure");}});
  }
  function startNew(){
    setFocus(false);
    openDesign(initial);relink(null);setSaved(null);setName("");setClean(state(initial,""));drawing.reset();setLive(false);setView("sources");setRestored(false);setFollowed(false);activate(0);
    setPending(null);setZoomed(null);setTool(null);setFeedback("");setError("");setFmt("tiff");setTemplateId("");
  }
  const newFigure=<button type="button" className="subtle" title="Start an empty figure. Saved figures stay in the library." onClick={()=>guard(startNew)}>New figure</button>;
  const pristine=!link&&!transferred&&!saved&&!dirty&&!preview;
  const nameField=useRef<HTMLInputElement>(null);
  // A saved figure can be changed and have older sources at the same time. Both are said.
  // Only fits can be compared with their source, so other saved figures are not called current.
  const superseded=!!saved?.stale_run_ids.length;
  const compared=!!saved&&saved.provenance.panels.every(p=>isFit(p.kind)&&p.run_ids?.length>0);
  const status=<>{!saved||dirty?<StatusLabel status="draft"/>:compared&&!superseded&&<StatusLabel status="current"/>}{superseded&&<> <StatusLabel status="stale"/></>}</>;
  const canSave=!link&&(transferred?valid:ready)&&Boolean(name.trim());
  const saveNew=!link&&<button className={saved?"subtle":transferred?"primary":"subtle"} title="Save an independent figure to the Research Library" disabled={!canSave}
    onClick={()=>void save("new")}>{saved?"Save copy":transferred?"Save new figure":"Save new figure project"}</button>;
  // One button from the wait for the saved figure to its reply: a press at that moment can never become "Save copy".
  const saveChanges=()=>(link||saved&&!saved.removed)&&<button key="changes" className="primary" title={!saved?"Saving waits until the saved figure was read. Your changes are kept.":"Adds version "+(saved.versions.length+1)+". Earlier versions are kept. (Ctrl+S)"} disabled={!canSave||!saved||(!dirty&&saved.id===saved.latest_id)}
    onClick={()=>void save("changes")}>Save changes</button>;
  const versions=()=>saved&&saved.versions.length>1&&<select title="Version" aria-label="Version" value={saved.id} onChange={e=>{const id=e.target.value;guard(()=>void reopen(id));}}>
    {[...saved.versions].reverse().map(v=><option key={v.id} value={v.id}>{v.version} · {new Date(v.created_at).toLocaleString()}</option>)}</select>;
  const choices=saved&&!projects.some(p=>p.id===saved.id)?[saved,...projects]:projects;
  const library=<FigureLibrary kind="figures" title="Manage saved figures" items={projects} current={saved?.latest_id} changed={async(id,what,newName)=>{
    setProjects(await api<Project[]>("/figure-compositions"));
    if(!saved||!saved.versions.some(v=>v.id===id))return;
    if(what==="renamed"){
      // The draft keeps its edits. Only its name follows, unless another name was typed.
      const follow=name===saved.name;
      if(follow){setName(newName!);setClean(c=>{const [d]=JSON.parse(c) as [Design,string];return state(d,newName!);});}
      setSaved({...saved,name:newName!});
    }else setSaved({...saved,removed:what==="deleted"});
  }}/>;
  const styleLibrary=<FigureLibrary kind="styles" title="Manage saved styles" items={styles} changed={async()=>{setNewPresets([]);await reloadPresets();}}/>;
  async function saveTemplate(){
    await action(async()=>{
      const result=await api<Template>("/figure-templates","POST",{...design,name:templateName});
      setTemplates(old=>[result,...old]);setTemplateId(result.id);setTemplateName("");
    });
  }
  async function applyTemplate(){
    if(!templateId)return;
    if(design.panels.some(p=>sourceIds(p).length)&&!window.confirm("Apply layout and clear current draft source selections? Saved figures are unchanged."))return;
    await action(async()=>{
      const template=await api<Template>("/figure-templates/"+templateId);
      openDesign(template.design);relink(null);setSaved(null);setName("");drawing.reset();setLive(false);setView("sources");setRestored(false);activate(0);
    });
  }
  async function importTemplate(file:File){
    await action(async()=>{
      if(file.size>128*1024)throw new Error("Layout JSON must be under 128 KB.");
      const payload=JSON.parse(await file.text());
      const result=await api<Template>("/figure-templates/import","POST",payload);
      setTemplates(old=>[result,...old]);setTemplateId(result.id);
    });
  }
  function downloadManifest(){
    if(!saved)return;
    const url=URL.createObjectURL(new Blob([JSON.stringify(saved,null,2)],{type:"application/json"}));
    const a=document.createElement("a");a.href=url;a.download="vitrifit-composition-"+saved.id+".json";a.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  const [savedNotices,setSavedNotices]=useState<{id:string;notices:string[]}|null>(null);
  async function exportFile(){
    if(!saved)return;
    await action(async()=>{const {blob,notices}=await figureExport("/figure-compositions/"+saved.id+"/export?fmt="+fmt+"&dpi="+dpi);
      setSavedNotices({id:saved.id,notices});
      const url=URL.createObjectURL(blob);const link=document.createElement("a");
      link.href=url;link.download="VitriFit_Composition_"+saved.id.slice(0,8)+"."+fmt;link.click();
      setTimeout(()=>URL.revokeObjectURL(url),1000);
    });
  }
  const number=(key:string,text:string,min:number,max:number)=><NumberField label={text} min={min} max={max} value={Number(design.style[key])} change={v=>style(key,v)}/>;
  const cmyk=String(saved?.design.style.pub_colorspace||"RGB").startsWith("CMYK");
  const overLimit=Boolean(saved&&rasterTooLarge(saved.design.style,fmt,dpi));
  // Transfers stay in the same composer and use the same persistence and render endpoints.
  const [pending,setPending]=useState<Transfer|null>(null);
  const [activePanel,setActivePanel]=useState(0);
  const [presetName,setPresetName]=useState("");
  const [exported,setExported]=useState<{key:string;artwork:Artwork;copied?:boolean}|null>(null);
  const index=Math.min(activePanel,design.panels.length-1);
  const current=design.panels[index];
  // What is picked on the preview. Picking never changes the design.
  const [picked,setPicked]=useState<Pick|null>(null);
  const [hover,setHover]=useState<Pick|null>(null);
  const pick=(p:Pick|null,panel=index)=>{if(panel!==index)setActivePanel(panel);setPicked(p);};
  const pickNote=(id:string|null)=>setPicked(id?{panel:index,kind:"annotation",id}:null);
  const [tool,setTool]=useState<AnnotationType|null>(null);
  const [options,setOptions]=useState<StudioOptions|null>(null);
  const [unit,setUnit]=useState<"mm"|"pt">("mm");
  const lastInput=useLastInput();
  const activate=(i:number)=>{setActivePanel(i);setPicked(null);setHover(null);};
  const annotate=(panel:number,annotations:Annotation[])=>update(panel,{annotations});
  const step=(change:typeof undo)=>{setHistory(h=>change(h));setHover(null);setTool(null);};
  const shared={value:String(design.style.pub_shared_legend??""),columns:design.style.pub_legend_cols as number|undefined,set:(v:Record<string,unknown>)=>setDesign(d=>({...d,style:{...d.style,...v}}))};
  // The zoom of the source plot stays an offer until a person uses it. The curve source finds its panel again after moves.
  const [zoomed,setZoomed]=useState<{view:SourceView;pin:unknown}|null>(null);
  const zoomPanel=zoomed?design.panels.findIndex(p=>p.snapshot?.traces[0].pin===zoomed.pin):-1;
  const sameSizes=(t:Trace)=>setDesign(d=>({...d,panels:d.panels.map(p=>p.snapshot&&p.snapshot.kind!=="Statistics"?{...p,snapshot:{...p.snapshot,
    traces:p.snapshot.traces.map(o=>o.role==="marker"?o:{...o,width:t.width,size:t.size})}}:p)}));
  const canvas={annotations:design.panels.map(p=>p.annotations??[]),active:index,picked,hover,setHover,tool,pick,setTool,annotate,
    place:(panel:number,at:[number,number])=>update(panel,{legend_position:"custom",legend_at:at})};
  const duplicate=()=>{
    const size=design.panels.length+1;
    setDesign(d=>({...d,columns:Math.max(d.columns,Math.min(2,size)),panels:[...d.panels.slice(0,index+1),structuredClone(d.panels[index]),...d.panels.slice(index+1)],
      style:{...d.style,...grownFrom(d.style,d.panels.length,size,remembered())}}));
    activate(index+1);setPicked({panel:index+1,kind:"panel"});
  };
  useEffect(()=>{
    if(!visible||!transferred||options)return;
    api<StudioOptions>("/figure-studio/options").then(setOptions).catch(e=>setError(errorMessage(e)));
  },[visible,transferred]);
  useEffect(()=>{
    if(!visible)return;
    // Text fields keep the browser's own undo.
    const keys=(e:KeyboardEvent)=>{
      const t=e.target as HTMLElement, key=e.key.toLowerCase();
      if((e.ctrlKey||e.metaKey)&&!e.altKey&&!e.shiftKey&&key==="s"){
        e.preventDefault();
        if(!busy&&!leaving&&!pending&&canSave&&(dirty||!saved))void save(saved&&!saved.removed?"changes":"new");
        return;
      }
      if(!(e.ctrlKey||e.metaKey)||e.altKey||busy||leaving||(t.tagName==="INPUT"&&(t as HTMLInputElement).type!=="checkbox")||t.tagName==="TEXTAREA")return;
      if(key==="z"||key==="y"){e.preventDefault();step(key==="y"||e.shiftKey?redo:undo);}
    };
    window.addEventListener("keydown",keys);
    return ()=>window.removeEventListener("keydown",keys);
  });
  const geometry=preview?.geometry?.length===design.panels.length?preview.geometry:undefined;
  const box=geometry?.[index]?.box, sheet=dimensions(design.style);
  const area:[number,number]|undefined=box&&[(box[2]-box[0])*sheet[0],(box[3]-box[1])*sheet[1]];
  const accept=(t:Transfer,append=false)=>{
    // A figure with literal text gets plain titles, so that markup is never printed.
    const literal=append&&design.style.pub_text_mode!=="scientific";
    const titled=(plot:Snapshot):Snapshot=>literal?{...plot,axes:Object.fromEntries(Object.entries(plot.axes).map(([k,a])=>[k,{...a,title:plain(a.title)}])) as Snapshot["axes"]}:plot;
    const added=transferPlots(t).map(plot=>({...fresh("snapshot"),legend:plot.kind!=="Statistics",
      snapshot:{...titled(plot),traces:transferTraces(plot)}}));
    setZoomed(t.view?{view:t.view,pin:added[0].snapshot.traces[0].pin}:null);
    setPicked(null);setHover(null);setTool(null);
    setError("");setPending(null);setFeedback((t.notes??[]).join(" "));drawing.reset();setRestored(false);
    if(!append){relink(null);setSaved(null);} // a panel added to a saved figure is an edit of that figure
    if(append){
      const size=design.panels.length+added.length, columns=Math.min(2,size);
      setDesign({...design,columns,panels:[...design.panels,...added],style:{...design.style,...grownFrom(design.style,design.panels.length,size,remembered())}});
      setActivePanel(design.panels.length);
    }else{
      const next={columns:Math.min(2,added.length),panels:added,style:{...initial.style,...autoSize(added.length),pub_text_mode:"scientific",pub_dpi:300,pub_transparent:false,...styleFor(added.length,remembered())}};
      setFollowed(remembered()!==null);
      const title=t.name.slice(0,200);
      openDesign(next);setClean(state(next,title));setName(title);setFmt("svg");setActivePanel(0);
    }
  };
  // An unsaved figure outlives a reload of this window. Figures left by other windows are offered on the start page.
  const [restoring,setRestoring]=useState(true);
  const [restored,setRestored]=useState(false);
  const [unkept,setUnkept]=useState(false);
  const [others,setOthers]=useState<Draft[]>([]);
  const [followed,setFollowed]=useState(false); // size and type came from an earlier figure
  // Low windows show the number of warnings and unfold them on request. Focus view leaves the window to the figure.
  const low=useLowWindow();
  const [notesOpen,setNotesOpen]=useState<boolean|null>(null);
  const notesShown=notesOpen??!low;
  const [focus,setFocus]=useState(false);
  const focusButton=<button type="button" className="fs-focus-toggle" aria-pressed={focus} title={focus?"Show the page, the part list and the settings again":"Fold the part list and the settings and give the window to the figure"}
    onClick={()=>setFocus(!focus)}>{focus?"Exit focus":"Focus figure"}</button>;
  const [found,setFound]=useState<Draft|null>(null); // the draft of this window, found when another figure was already open
  const untouched=useRef(true);
  untouched.current=!saved&&!link&&!dirty&&!transferred&&!busy;
  const titleOf=(d:Draft)=>d.name||"Without a name";
  const draftNow=():Draft=>({window:windowId(),at:Date.now(),name,design,saved:saved?.id??link?.id,savedName:saved?.name??link?.name});
  const laterKey=()=>windowId()+"-"+Date.now().toString(36);
  /** Reads the saved figure of the open draft. A reply counts only while that draft is still open and waiting for it,
   * and it never touches the draft itself. */
  function readRecord(id:string,savedName?:string){
    const mine:Link={id,name:savedName,state:"reading"};
    relink(mine);
    api<Saved>("/figure-compositions/"+id).then(base=>{
      if(wanted.current!==mine)return;
      relink(null);setSaved(base);setClean(state(editorDesign(base),base.name));
    },e=>{
      if(wanted.current===mine)relink({...mine,state:errorStatus(e)===404?"missing":"failed",text:errorMessage(e)});
    });
  }
  /** Opens a draft at once. Its saved figure is read afterwards. */
  function recover(d:Draft){
    const next=d.design as Design;
    if(!Array.isArray(next?.panels)||!next.panels.length)return false;
    setSaved(null);setClean("");drawing.reset();setPending(null);setZoomed(null);setTool(null);setError("");
    if(d.saved)readRecord(d.saved,d.savedName);else relink(null);
    openDesign(next);setName(d.name);activate(0);setFeedback("");setRestored(true);setFollowed(false);
    if(next.panels[0].kind==="snapshot")setFmt("svg");
    else if(next.panels.every(p=>sourceIds(p).length>0)){setLive(true);setView("figure");}
    else{setLive(false);setView("sources");}
    return true;
  }
  /** A listed draft becomes the figure of this window. Its old entry goes only after the new one is stored. */
  function openDraft(d:Draft){
    if(!recover(d)){setError("The unsaved figure “"+titleOf(d)+"” cannot be read.");return;}
    setFound(null);setOthers(o=>o.filter(v=>v!==d));
    keepDraft({...d,window:windowId()}).then(()=>dropDraft(d.window)).catch(()=>setUnkept(true));
  }
  async function keepForLater(){
    const later={...draftNow(),window:laterKey()};
    try{await keepDraft(later);}catch{setError("This browser could not keep the figure. Nothing was closed.");return false;}
    setOthers(o=>[later,...o]);
    return true;
  }
  useEffect(()=>{
    let here=true;
    void readDrafts().then(async list=>{
      const own=list.find(d=>d.window===windowId());
      if(!here)return;
      const rest=list.filter(d=>d!==own).sort((a,b)=>b.at-a.at);
      setOthers(rest);
      if(!own)return;
      if(untouched.current){recover(own);return;}
      // Another figure was opened first. It stays, and the found one is offered under a name of its own.
      const later={...own,window:laterKey()};
      await keepDraft(later);
      if(here){setOthers([later,...rest]);setFound(later);}
    }).catch(()=>{}).finally(()=>{if(here)setRestoring(false);});
    return ()=>{here=false;};
  },[]);
  useEffect(()=>{
    if(!incoming||restoring||busy) return; // a restored draft, or a figure that is just being opened, is never replaced without a question
    if(transferred) setPending(incoming); else guard(()=>accept(incoming));
    received();
  },[incoming,restoring,busy]);
  const unsavedWork=dirty||transferred&&!saved;
  useEffect(()=>{
    if(restoring)return;
    if(!unsavedWork){dropDraft(windowId()).catch(()=>{});setUnkept(false);return;}
    const write=()=>{keepDraft(draftNow()).then(()=>setUnkept(false),()=>setUnkept(true));};
    const timer=setTimeout(write,400), leave=()=>{clearTimeout(timer);keepLeaving(draftNow());};
    window.addEventListener("pagehide",leave);
    return ()=>{clearTimeout(timer);window.removeEventListener("pagehide",leave);};
  },[restoring,unsavedWork,design,name,saved?.id,link?.id]);
  function saveStyle(){
    void action(async()=>{
      const {pub_size_mode,...look}=design.style;
      const settings={...look,pub_curve_styles:current.snapshot!.traces.map(plotStyle)};
      const item=await api<{id:string}>("/figures/presets","POST",{name:presetName.trim(),settings});
      setNewPresets(old=>[{...item,name:presetName.trim(),settings},...old]);
      setPresetName("");setFeedback("Style saved without data or source labels.");
    });
  }
  function applyStyle(id:string){
    const settings=styles.find(p=>p.id===id)?.settings;
    if(!settings)return;
    const values=Object.fromEntries(Object.entries(settings).filter(([k,v])=>styleKeys.includes(k)&&k!=="pub_colorspace"&&v!=null));
    const curves=settings.pub_curve_styles;
    if(["pub_preset","pub_w","pub_h"].some(k=>k in values))Object.assign(values,chosenSize);
    remember(values,{...design.style,...values},design.panels.length);
    setDesign(d=>({...d,style:{...d.style,...values},panels:d.panels.map((p,i)=>{
      if(!p.snapshot || i!==index || !Array.isArray(curves)) return p;
      return {...p,snapshot:{...p.snapshot,traces:p.snapshot.traces.map((t,j)=>curves[j]?{...t,...plotStyle(curves[j])}:t)}};
    })}));
  }
  const unsaved=leaving && <UnsavedFigure name={name} saved={Boolean(saved&&!saved.removed)} busy={busy} canSave={!link&&ready&&Boolean(name.trim())}
    keep={link?()=>{void keepForLater().then(done=>{setLeaving(null);if(done)leaving.go();});}:undefined}
    cancel={()=>setLeaving(null)} discard={()=>{setLeaving(null);leaving.go();}}
    save={async mode=>{const done=await save(mode);setLeaving(null);if(done)leaving.go();}}/>;

  // ---------------------------------------------------------------- what is selected, by name
  const plot=transferred?current.snapshot:undefined;
  const drawn=transferred?undefined:geometry?.[index];
  const lookOf=(p:Panel,at:number,c:{index:number;name?:string;text?:string})=>{
    const s=p.curve_styles, own=preview&&s&&s.sources.join("\n")===(preview.sources[at]??[]).join("\n")?s.items.find(v=>v.index===c.index&&v.name===c.name):undefined;
    return own?.label??c.text??"Curve "+(c.index+1);
  };
  const exists=(p:Pick)=>p.panel===index&&(p.kind==="page"||p.kind==="panel"||p.kind==="annotation"&&(current.annotations??[]).some(a=>a.id===p.id)||
    (plot?p.kind==="legend"||p.kind==="curve"&&p.index<plot.traces.length||p.kind==="axis"&&usedSides(plot).includes(p.side):
      Boolean(drawn)&&(p.kind==="legend"||p.kind==="curve"&&Boolean(drawn!.curves?.some(c=>c.index===p.index))||p.kind==="axis"&&(p.side==="x"||p.side==="y1"))));
  // A selection survives edits, undo and other pages as long as its part exists.
  const first=drawn?.curves?.[0]?.index;
  const target:Pick=picked&&exists(picked)?picked:plot?{panel:index,kind:"curve",index:0}:first!==undefined&&view==="figure"?{panel:index,kind:"curve",index:first}:{panel:index,kind:"page"};
  const selected=target.kind==="annotation"?target.id??null:null;
  const settings=useRef<HTMLDivElement>(null);
  const choose=(p:Pick,byKey:boolean)=>{
    pick(p,p.panel);
    if(byKey)requestAnimationFrame(()=>{const title=settings.current?.querySelector("h3");if(title){title.tabIndex=-1;title.focus();}});
  };
  const axisText=(p:Panel,i:number,side:"x"|"y1"|"y2"|"y3")=>{
    const a=p.snapshot?.axes[side], g=geometry?.[i];
    const title=a?plain(a.title):p.axis_settings?.[side as "x"|"y1"]?.title??g?.titles?.[side]??"", unit=a?.unit??g?.[side]?.unit??"";
    return title+(["","1","unit not set"].includes(unit)||title.includes("("+unit+")")?"":" ("+unit+")");
  };
  const curveText=(p:Panel,i:number,n:number)=>{
    if(p.snapshot){const t=p.snapshot.traces[n], name=t&&curveName(t);return name?{text:name.text,detail:name.source}:{text:"Curve",detail:""};}
    const c=geometry?.[i]?.curves?.find(v=>v.index===n);
    return {text:c?lookOf(p,i,c):"Curve",detail:c?(c.line?"line":"points"):""};
  };
  const describePick=(p:Pick)=>{
    const panel=design.panels[p.panel];
    if(!panel)return "";
    if(p.kind==="curve"){const c=curveText(panel,p.panel,p.index);return c.text+(c.detail?" · "+c.detail:"");}
    if(p.kind==="axis")return sideNames[p.side]+" axis · "+axisText(panel,p.panel,p.side);
    return p.kind==="legend"?"Legend · click to select, drag to move":p.kind==="panel"?"Panel "+letter(p.panel):p.kind==="annotation"?"Annotation":"Page";
  };
  const curveRows=(p:Panel,i:number):PartRow[]=>p.snapshot?p.snapshot.traces.map((t,n)=>{
    const {text,source}=curveName(t);
    return {pick:{panel:i,kind:"curve",index:n},name:"Edit curve "+(n+1),text,detail:[t.axis==="y3"?"Third Y":t.axis==="y2"?"Right Y":"",source,["raw","data"].includes(t.role)?"":t.role].filter(Boolean).join(" · "),color:t.color,
      shown:t.visible,show:v=>update(i,{snapshot:{...p.snapshot!,traces:p.snapshot!.traces.map((o,j)=>j===n?{...o,visible:v}:o)}})};
  }):(geometry?.[i]?.curves??[]).map(c=>({pick:{panel:i,kind:"curve",index:c.index},name:"Edit curve "+(c.index+1),...curveText(p,i,c.index),color:c.color}));
  const otherRows=(p:Panel,i:number):PartRow[]=>p.snapshot||geometry?[
    ...(p.snapshot?usedSides(p.snapshot):["x","y1"] as const).map((side):PartRow=>({pick:{panel:i,kind:"axis",side},name:"Edit "+sideNames[side]+" axis",text:sideNames[side],detail:axisText(p,i,side)})),
    {pick:{panel:i,kind:"legend"},name:"Edit legend",text:"Legend",detail:design.style.pub_shared_legend?"one for the figure":p.legend?p.legend_position==="custom"?"free position":p.legend_position:"off",
      showName:"Show the legend",shown:p.legend,show:legend=>update(i,{legend})}]:[];
  const about=(p:Panel)=>{
    if(!p.snapshot)return sourceIds(p).length+" source"+(sourceIds(p).length===1?"":"s");
    const names=[...new Set(p.snapshot.traces.filter(t=>t.visible).map(t=>String(t.pin.title??t.label)))];
    return names.slice(0,2).join(", ")+(names.length>2?" +"+(names.length-2):"");
  };
  const [width,height]=dimensions(design.style);
  const journal=options?.journals.find(j=>j.id===design.style.pub_journal);
  const notes={panel:letter(index),geometry:geometry?.[index],annotations:current.annotations??[],selected,select:pickNote,change:(annotations:Annotation[])=>annotate(index,annotations)};
  const showFigure=Boolean(plot)||view==="figure";
  const toFix=preview?.checks&&valid?preview.checks.filter(c=>c.status==="FAIL").length:0;
  const incomingPanels=pending?transferPlots(pending).length:0;
  const moveTo=(offset:number)=>{move(index,offset);setActivePanel(index+offset);setPicked({panel:index+offset,kind:"panel"});};
  const order=<div className="fs-row fs-order">
    <button className="link-button" disabled={design.panels.length>=6} onClick={duplicate}>Duplicate panel</button>
    {design.panels.length>1 && <>
    <button className="link-button" disabled={!index} onClick={()=>moveTo(-1)}>Move earlier</button>
    <button className="link-button" disabled={index===design.panels.length-1} onClick={()=>moveTo(1)}>Move later</button>
    <button className="link-button" onClick={()=>{remove(index);activate(0);}}>Remove panel</button></>}
  </div>;
  // Copy and export use the same rendering. The clipboard gets the picture only, so its warnings are said here and kept in the record.
  const resolution=Number(design.style.pub_dpi);
  const transparent=Boolean(design.style.pub_transparent);
  const [copied,setCopied]=useState<{id:string;text:string}|null>(null);
  const copyFigure=()=>action(async()=>{
    if(!navigator.clipboard?.write||typeof ClipboardItem==="undefined")throw Error("This window cannot copy pictures. Export a PNG file instead.");
    const from=transferred?null:saved, used=from?dpi:resolution;
    let made:{blob:Blob;notices:string[]}|undefined, failed:unknown;
    // The picture is promised at once, because a browser only accepts a copy right after a key or a click.
    const picture=(from?figureExport("/figure-compositions/"+from.id+"/export?fmt=png&dpi="+used):figureExport("/figure-compositions/export?fmt=png&dpi="+used,"POST",design))
      .then(v=>{made=v;return v.blob;},e=>{failed=e;throw e;});
    picture.catch(()=>{});
    try{await navigator.clipboard.write([new ClipboardItem({"image/png":picture})]);}
    catch{throw failed??Error("Copying was refused by this window. Export a PNG file instead.");}
    const {blob,notices}=made!;
    if(from){setSavedNotices({id:from.id,notices});setCopied({id:from.id,text:"Copied the saved version as PNG, "+used+" DPI"});return;}
    setExported({key:fingerprint,copied:true,artwork:{file:"(copied to the clipboard)",format:"png",dpi:used,sha256:await sha256(blob),...(notices.length?{warnings:notices}:{})}});
  });

  // ---------------------------------------------------------------- the bar, the same for both kinds of figure
  const nameText=transferred?"Figure name":"Figure project name";
  const bar=(actions:React.ReactNode)=><>
    {back && <button className="subtle" title="Return to where this plot was made. This figure stays here." onClick={back}>← Back to source</button>}
    {newFigure}
    {!pristine&&<select className="fs-open" title="Open a saved figure" aria-label="Reopen composition" value={saved?.id??""} onChange={e=>{const id=e.target.value;if(id)guard(()=>void reopen(id));}}>
      <option value="">Open saved…</option>{choices.map(p=><option key={p.id} value={p.id}>{p.name}{(p.version??1)>1?" · version "+p.version:""} · {new Date(p.created_at).toLocaleString()}</option>)}</select>}
    <input ref={nameField} className="fs-name" aria-label={nameText} title={nameText} placeholder={transferred?"Name this figure":"Name this figure project"} maxLength={200} value={name} onChange={e=>setName(e.target.value)}/>
    <button className="subtle fs-icon" title="Undo (Ctrl+Z)" aria-label="Undo" disabled={!history.past.length} onClick={()=>step(undo)}>↶</button>
    <button className="subtle fs-icon" title="Redo (Ctrl+Shift+Z)" aria-label="Redo" disabled={!history.future.length} onClick={()=>step(redo)}>↷</button>
    {versions()}{saveChanges()}{saveNew&&<Fragment key="new">{saveNew}</Fragment>}
    <span className="fs-bar-gap"/>{actions}</>;
  const parts=<FigureParts active={index} target={target} select={choose} setHover={setHover} page={width.toFixed(0)+" × "+height.toFixed(0)+" mm"+(journal?" · "+journal.name:"")}
    panels={design.panels.map((p,i)=>({name:letter(i)+" "+(p.snapshot?p.snapshot.kind:kinds[p.kind]),detail:about(p),curves:i===index?curveRows(p,i):[],others:i===index?otherRows(p,i):[]}))}
    footer={<div className="fs-left-foot">{!transferred&&<button className="link-button" disabled={design.panels.length>=6} onClick={()=>{setDesign(d=>({...d,panels:[...d.panels,fresh()]}));activate(design.panels.length);setView("sources");}}>+ Add panel</button>}{library}</div>}>
    <AnnotationList {...notes}/>
  </FigureParts>;
  const back2list=(e:Keys)=>{
    // Escape leads from the settings back to the list of parts.
    if(e.key==="Escape"&&!tool&&!leaving)document.querySelector<HTMLElement>(".fs-composer [data-selected]")?.focus();
  };
  const messages=<>
    {error && <p role="alert" className="warning">{error}</p>}
    {link&&<LinkNote link={link} retry={()=>readRecord(link.id,link.name)} detach={()=>{relink(null);setFeedback("This is a new figure now. Save it to keep it in the Research Library.");}}/>}
    {found&&<p className="fs-gap" role="status">An unsaved figure from before the reload was found: “{titleOf(found)}”. The open figure was not changed.{" "}
      <button className="link-button" onClick={()=>guard(()=>openDraft(found))}>Open it</button> <button className="link-button" onClick={()=>setFound(null)}>Later</button></p>}
    {restored&&<p className="fs-status" role="status">Your unsaved figure is open again as you left it. <button className="link-button" onClick={()=>setRestored(false)}>OK</button></p>}
    {unkept&&<p className="fs-gap" role="status">This browser does not keep unsaved figures. Save the figure before you close or reload the page.</p>}
    {feedback && <p className="fs-status" role="status">{feedback}</p>}
  </>;
  const typed=<>{design.style.pub_text_mode==="scientific"?<><SymbolBar last={lastInput.last}/><p className="hint">Titles, curve labels and annotations accept _{"{sub}"}, ^{"{super}"} and &lt;i&gt;italic&lt;/i&gt;. Click in a text field, then on a symbol.</p></>:
    <p className="hint">Text is printed exactly as typed. This is how older figures were made.</p>}</>;
  const symbols=design.style.pub_text_mode==="scientific"&&target.kind!=="page"&&<Remembered id="figure-symbols" className="fs-type" title="Symbols, subscripts and italics">{typed}</Remembered>;

  if(transferred && plot){
    const page=(value:string)=>{
      const [id,column]=value.split("|") as [string,"single"|"double"|undefined];
      const chosen=column&&options?.journals.find(j=>j.id===id);
      setStyle(chosen?{...chosenSize,pub_preset:"Custom",pub_w:chosen.suggest[column]/10,pub_h:height/10,pub_journal:id,pub_journal_column:column}:
        {...chosenSize,pub_preset:value,pub_journal:undefined,pub_journal_column:undefined});
    };
    const family=String(design.style.pub_relfont_family), known=options?.fonts.some(f=>f.family===family)??true;
    const blocked=rasterTooLarge(design.style,fmt,resolution)||(transparent&&fmt==="tiff");
    const printDims=(side:"w"|"h",value:number)=>{setStyle({...chosenSize,pub_preset:"Custom",pub_w:width/10,pub_h:height/10,["pub_"+side]:value/10});};
    const k=unit==="pt"?PT_PER_MM:1;
    const mm=(side:"w"|"h",label:string,value:number)=><label className="field">{label} ({unit})
      <input type="number" step=".1" min={+(10*k).toFixed(1)} max={+(400*k).toFixed(1)} value={+(value*k).toFixed(unit==="pt"?2:5)} onChange={e=>printDims(side,+e.target.value/k)}/></label>;
    const sendDraft=()=>action(async()=>{
      const {blob,notices}=await figureExport("/figure-compositions/export?fmt="+fmt+"&dpi="+resolution,"POST",design);
      const file=exportFileName(name,fmt as ExportFormat);
      sendToDownloads(blob,file);
      setExported({key:fingerprint,artwork:{file,format:fmt,...(["png","tiff"].includes(fmt)?{dpi:resolution}:{}),sha256:await sha256(blob),...(notices.length?{warnings:notices}:{})}});
    });
    // The record always describes the current draft. It is still written, without a check, if the draft cannot be rendered.
    const dataFile=async(artwork?:Artwork)=>{
      const unchanged=saved&&JSON.stringify(saved.design)===fingerprint?saved:null;
      const now=await api<{provenance:unknown;warnings:string[]}>("/figure-compositions/provenance","POST",design)
        .catch(e=>({provenance:null,warnings:["Sources were not checked: "+errorMessage(e)]}));
      const content={schema:"vitrifit-figure-record-1",name,design,state:unchanged?"saved":"draft",
        ...(unchanged?{id:unchanged.id,provenance:unchanged.provenance,current_provenance:now.provenance}:{provenance:now.provenance}),
        warnings:now.warnings,...(artwork?{artwork}:{})};
      sendToDownloads(new Blob([JSON.stringify(content,null,2)],{type:"application/json"}),exportFileName(name,"svg").slice(0,-4)+".json");
    };
    const pageSettings=<section className="fs-inspector" aria-label="Page settings">
      <h3>Page and style</h3>
      <div className="fs-row fs-format">
        <label className="field fs-grow">Journal size<select aria-label="Journal size" value={journal?journal.id+"|"+design.style.pub_journal_column:String(design.style.pub_preset)} onChange={e=>page(e.target.value)}>
          <option value="Custom">Custom</option><option value={single}>Single column</option><option value={double}>Double column</option>
          {options?.journals.map(j=><optgroup key={j.id} label={j.name+(j.verified?"":" · limits not verified")}>{(["single","double"] as const).map(c=>
            <option key={c} value={j.id+"|"+c}>{j.name} · {c} · {j.suggest[c]} mm</option>)}</optgroup>)}
        </select></label></div>
      <div className="fs-row">
        {mm("w","Width",width)}{mm("h","Height",height)}
        <label className="field">Unit<select aria-label="Size unit" value={unit} onChange={e=>setUnit(e.target.value as "mm"|"pt")}><option>mm</option><option>pt</option></select></label>
        <label className="field">Columns<select aria-label="Columns" value={design.columns} onChange={e=>setDesign({...design,columns:+e.target.value})}>
          {[1,2,3].filter(n=>n<=design.panels.length).map(n=><option key={n}>{n}</option>)}</select></label></div>
      <p className="hint">Size, font and type sizes are used again for your next new figure.{followed&&<> They now follow your last one. <button className="link-button" onClick={()=>{
        forgetStyle();setFollowed(false);
        setDesign(d=>({...d,style:{...initial.style,...autoSize(d.panels.length),...Object.fromEntries(Object.entries(d.style).filter(([key])=>["pub_text_mode","pub_dpi","pub_transparent"].includes(key)))}}));
      }}>Use the standard look</button></>}</p>
      <div className="fs-row"><label className="field fs-grow">Style preset<select aria-label="Style preset" value="" onChange={e=>applyStyle(e.target.value)}>
        <option value="">Apply style…</option>{styles.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></label></div>
      <LayoutFields style={design.style} set={setStyle} area={area}/>
      <Remembered id="figure-type" className="fs-type" title="Typography and reusable style">
        <div className="fs-row"><label className="field">Font<select aria-label="Font" value={family} onChange={e=>style("pub_relfont_family",e.target.value)}>
          {Array.from(new Set([...(options?.fonts.map(f=>f.family)??fonts),family])).map(f=><option key={f}>{f}</option>)}</select></label>
          {number("pub_rel_lbl_sz","Axis labels (pt)",4,30)}{number("pub_rel_num_sz","Ticks (pt)",4,30)}{number("pub_rellegfont","Legend (pt)",4,16)}</div>
        <div className="fs-row"><label className="fs-check"><input type="checkbox" checked={design.style.pub_text_mode==="scientific"}
          onChange={e=>style("pub_text_mode",e.target.checked?"scientific":undefined)}/> Scientific text</label>
          <button className="subtle" onClick={()=>{const size=Number(design.style.pub_rel_lbl_sz);setDesign(d=>({...d,style:{...d.style,pub_rel_num_sz:size,pub_rellegfont:Math.min(16,size),pub_panel_sz:size},
            panels:d.panels.map(p=>p.annotations?{...p,annotations:p.annotations.map(a=>({...a,size}))}:p)}));}}>Use the axis label size for all text</button></div>
        {typed}
        {!known&&<p className="warning">{family} is not installed on this computer. Choose another font to draw the figure.</p>}
        {known&&options?.fonts.find(f=>f.family===family)?.source==="system"&&<p className="hint">{family} comes from this computer. Reopening the figure elsewhere needs the same font.</p>}
        <div className="fs-row"><label className="field fs-grow">Preset name<input value={presetName} maxLength={200} onChange={e=>setPresetName(e.target.value)}/></label>
          <button className="subtle" disabled={!presetName.trim()} onClick={saveStyle}>Save style</button></div>
        {styleLibrary}
        <p className="hint">Sizing and type apply to the whole figure. Curve styles apply by order in the active panel.</p>
      </Remembered>
      {valid && preview?.checks && <Preflight checks={preview.checks} journal={journal}/>}
      {valid && !journal && <PreviewChecks report={preview?.advisory??null}/>}
      <p className="hint">The preview uses the print renderer at screen resolution. Export uses the current draft. {["png","tiff"].includes(fmt)?
        Math.round(width/25.4*resolution)+" × "+Math.round(height/25.4*resolution)+" pixels.":"RGB vector output preserves text."}</p>
      <p className="hint">Send another plot to add a panel or overlay matching quantities. Figures use frozen coordinates. No scientific fit runs here.</p>
    </section>;
    const warnings=[...(valid?preview!.notices:[]),...design.panels.flatMap((p,i)=>{
      const {missing,log}=gaps(p.snapshot!);
      return missing+log>0?[letter(i)+" "+log+" nonpositive point(s) hidden on log axes · "+missing+" missing point(s). Original rows remain in JSON."]:[];
    }),...[...sharedNames(plot.traces)].map(n=>"“"+n+"” names more than one dataset here. Default labels add part of each dataset ID, listed under Curve source and units.")];
    return <section className={"card fs-composer"+(focus&&visible?" focus":"")} aria-label="Figure Composer" onFocus={lastInput.onFocus}>
      {unsaved}
      <fieldset className="composer-fields" disabled={busy}>
        <FigureWorkspace full focus={focus} visible={visible} left={parts} bar={bar(<>
          <select aria-label="Export format" title="File format" value={fmt} onChange={e=>setFmt(e.target.value)}>
            {["svg","pdf","png","tiff"].map(v=><option key={v} value={v}>{v.toUpperCase()}</option>)}</select>
          <select aria-label="Resolution" title="Resolution of copies, PNG and TIFF" value={resolution} onChange={e=>style("pub_dpi",+e.target.value)}>
            {[300,600,1200].map(v=><option value={v} key={v}>{v} DPI</option>)}</select>
          <button className="subtle" title={"Copy a PNG at "+resolution+" DPI for a document or slide"} disabled={!valid||rasterTooLarge(design.style,"png",resolution)} onClick={copyFigure}>Copy figure</button>
          <button className="primary" disabled={!valid||blocked} onClick={sendDraft}>Export figure</button></>)}
          right={<div ref={settings} onKeyDown={back2list}>{target.kind==="page"?pageSettings:target.kind==="annotation"?<AnnotationEditor {...notes} statistics={plot.kind==="Statistics"}/>:
            <PlotProperties key={index+"-"+plot.kind+(target.kind==="axis"?target.side:"")} name={letter(index)} plot={plot} view={geometry?.[index]} change={snapshot=>update(index,{snapshot})}
              legend={current} setLegend={p=>update(index,p)} shared={shared} title={current.title} setTitle={title=>update(index,{title})} sameSizes={sameSizes} part={target} picked={picked}>{order}</PlotProperties>}{symbols}</div>}
          foot={<><p className={saved?"fs-status":"hint"} role="status">{status} {saved?<>Research Library · {saved.name} · {saved.id.slice(0,8)}{saved.versions.length>1?" · version "+saved.version+" of "+saved.versions.length:""}{saved.stale_run_ids.length?" · Historical revisions retained":""}. {saved.removed?"This figure was deleted from the list. Save a copy to keep your draft, or restore it below.":saved.id!==saved.latest_id?"An earlier version. Saving changes adds a new version and keeps all others.":"Changes stay in this draft until you save."}</>:
              link?linkText(link):"Temporary figure · Export directly or save a copy to the Research Library."}</p>
            {toFix>0&&<button className="link-button fs-fix" onClick={()=>pick({panel:index,kind:"page"})}>Preflight · {toFix} to fix</button>}
            <label className="fs-check"><input type="checkbox" checked={transparent} onChange={e=>style("pub_transparent",e.target.checked)}/> Transparent</label>
            <button className="link-button" title="Values, sources, settings and warnings of this figure" onClick={()=>void dataFile()}>Data JSON</button></>}>
          {pending && <div className="fs-row fs-offer"><strong>{pending.name}</strong>
            {!pending.more?.length && canOverlay(plot,pending.plot) && <button className="subtle" onClick={()=>{
              update(index,{snapshot:{...plot,traces:overlayTraces(plot,pending.plot)}});
              setPending(null);setFeedback("Added curves using the current panel axes and display units.");
            }}>Overlay on {letter(index)}</button>}
            <button className="primary" disabled={design.panels.length+incomingPanels>6} onClick={()=>accept(pending,true)}>{incomingPanels>1?"Add as panels "+letter(design.panels.length)+" to "+letter(design.panels.length+incomingPanels-1):"Add as panel "+letter(design.panels.length)}</button>
            <button className="subtle" onClick={()=>guard(()=>accept(pending))}>Start new figure</button>
            <button className="link-button" onClick={()=>setPending(null)}>Cancel</button></div>}
          {zoomed&&zoomPanel>=0&&<div className="fs-row fs-offer"><span>The source plot was zoomed to {viewText(zoomed.view,design.panels[zoomPanel].snapshot!)}. Panel {letter(zoomPanel)} shows all points.</span>
            <button type="button" className="subtle" onClick={()=>{update(zoomPanel,{snapshot:withView(design.panels[zoomPanel].snapshot!,zoomed.view)});setZoomed(null);}}>Use as limits</button>
            <button type="button" className="link-button" onClick={()=>setZoomed(null)}>Keep all</button></div>}
          <div className="fs-strip"><AnnotationTools {...notes} tool={tool} setTool={setTool}/>
            <span className="fs-strip-state">{valid?"Rendered · "+width.toFixed(1)+" × "+height.toFixed(1)+" mm":previewError?"Correct settings":"Rendering…"}</span>
            <button type="button" className={"fs-notes-toggle"+(warnings.length?" some":"")} aria-expanded={notesShown} aria-controls="fs-notes" title={(notesShown?"Hide":"Show")+" warnings and caption notes"}
              onClick={()=>setNotesOpen(!notesShown)}>{warnings.length?"⚠ "+warnings.length+(warnings.length===1?" warning":" warnings"):"Notes"} {notesShown?"▾":"▸"}</button>
            {focusButton}</div>
          <div className={"fs-preview"+(transparent?" transparent":"")}>
            {preview?<FigureCanvas url={preview.url} alt="Publication rendering" valid={valid} width={width} height={height} geometry={geometry} describe={describePick} {...canvas}/>:!previewError&&<span>Preparing the print layout…</span>}
            {previewError&&<p className="warning" role="alert">{preview?previewError.replace(/[.\s]*$/,". ")+"The last valid preview is shown. Your draft is kept.":previewError}</p>}
          </div>
          <div className="fs-messages">
            {messages}
            {blocked && <p className="warning">{transparent&&fmt==="tiff"?"TIFF needs an opaque background.":"Reduce the dimensions or DPI to stay below 40 megapixels."}</p>}
            {exported?.key===fingerprint && <p className="fs-status" role="status">{exported.copied?"Copied as PNG, "+exported.artwork.dpi+" DPI":"Exported "+exported.artwork.file}{exported.artwork.warnings?" with "+exported.artwork.warnings.length+" warning(s), kept in its record":""}.{" "}
              {exported.copied&&"The picture carries no source information. "}<button className="link-button" onClick={()=>void dataFile(exported.artwork)}>Download its provenance record</button></p>}
            {notesShown&&<div id="fs-notes">
              {warnings.map(n=><p className="fs-gap" role="status" key={n}>⚠ {n}</p>)}
              {valid && preview!.notices.length>0 && <p className="fs-gap">⚠ {preview!.notices.length} warning(s) above are not printed on the artwork. Data JSON records them with the sources. No save is needed.</p>}
              {valid && preview!.caption.length>0 && <details className="fs-caption" open><summary>For the caption (not printed on the artwork)</summary>
                {preview!.caption.map(n=><p key={n}>{n}</p>)}
                <button className="link-button" onClick={()=>void navigator.clipboard.writeText(preview!.caption.join("\n")).then(()=>setFeedback("Caption text copied."),()=>setFeedback("Copying was refused. Select the text instead."))}>Copy caption text</button>
              </details>}
              <ExportNotes fmt={fmt} checks={valid?preview!.checks:undefined} outlines={Boolean(design.style.pub_svg_outlines)}/>
            </div>}
          </div>
        </FigureWorkspace>
      </fieldset>
    </section>;
  }

  const drawNow=()=>{setLive(true);drawing.reset();setView("figure");};
  const pageSettings=<section className="fs-inspector" aria-label="Page settings">
    <h3>Page and style</h3>
    <Remembered id="composer-page" title="Figure size, columns and typography">
      <div className="fs-row"><label className="field fs-grow">Style preset<select defaultValue="" onChange={e=>{
        const preset=presets.find(p=>p.id===e.target.value);
        if(preset)setDesign(d=>({...d,style:{...d.style,...Object.fromEntries(Object.entries(preset.settings).filter(([k,v])=>styleKeys.includes(k)&&v!=null))}}));
      }}><option value="">Apply compatible style values</option>{presets.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></label></div>
      <div className="fs-row"><label className="field fs-grow">Journal dimensions<select value={String(design.style.pub_preset)} onChange={e=>style("pub_preset",e.target.value)}>
        <option>{single}</option><option>{double}</option><option>Custom</option></select></label></div>
      <div className="fs-row">{design.style.pub_preset==="Custom"&&<>{number("pub_w","Width (cm)",1,40)}{number("pub_h","Height (cm)",1,40)}</>}
      <label className="field">Columns<select value={design.columns} onChange={e=>setDesign(d=>({...d,columns:Number(e.target.value)}))}>
        {[1,2,3].filter(n=>n<=design.panels.length).map(n=><option key={n} value={n}>{n}</option>)}</select></label>
      <label className="field">Font<select value={String(design.style.pub_relfont_family)} onChange={e=>style("pub_relfont_family",e.target.value)}>
        {Array.from(new Set(["DejaVu Sans","Arial","Times New Roman","Courier New",String(design.style.pub_relfont_family)])).map(v=><option key={v}>{v}</option>)}</select></label>
      </div>
      <div className="fs-row">{number("pub_rel_lbl_sz","Axis labels (pt)",4,30)}{number("pub_rel_num_sz","Ticks (pt)",4,30)}
        {number("pub_rel_ms","Marker (pt)",1,15)}{number("pub_rel_lw","Line (pt)",.5,6)}{number("pub_rellegfont","Legend (pt)",4,16)}
        <label className="field">Color space<select value={String(design.style.pub_colorspace)} onChange={e=>style("pub_colorspace",e.target.value)}>
          <option>RGB</option><option>CMYK (for Print/Publication)</option>{design.style.pub_colorspace==="CMYK"&&<option>CMYK</option>}</select></label></div>
    </Remembered>
    <label className="fs-check"><input type="checkbox" checked={design.style.pub_text_mode==="scientific"} onChange={e=>style("pub_text_mode",e.target.checked?"scientific":undefined)}/> Scientific text in typed labels</label>
    <LayoutFields style={design.style} set={setStyle} area={area}/>
    <Remembered id="composer-layouts" title="Reusable layout templates">
      <p className="hint">Save panel types, layout and appearance without sample names, source IDs, data or sample-specific temperature windows. Apply the layout to new source selections.</p>
      <div className="fs-row"><label className="field fs-grow">Layout template<select value={templateId} onChange={e=>setTemplateId(e.target.value)}>
        <option value="">Select saved layout</option>{templates.map(t=><option key={t.id} value={t.id}>{t.name} · {new Date(t.created_at).toLocaleString()}</option>)}</select></label>
        <button className="subtle" disabled={!templateId} onClick={applyTemplate}>Apply layout</button>
        {templateId&&<a href={"/api/figure-templates/"+templateId+"/export"} download>Download layout JSON</a>}</div>
      <div className="fs-row"><label className="field fs-grow">New template name<input maxLength={200} value={templateName} placeholder="Relaxation + DMA publication layout" onChange={e=>setTemplateName(e.target.value)}/></label>
        <button className="subtle" disabled={!templateName.trim()} onClick={saveTemplate}>Save current layout</button></div>
      <label className="field">Import layout JSON<input type="file" accept=".json,application/json" onChange={e=>{
        const file=e.target.files?.[0]; e.target.value=""; if(file)void importTemplate(file);
      }}/></label>
      <FigureLibrary kind="templates" title="Manage layout templates" items={templates} changed={async id=>{const next=await api<Project[]>("/figure-templates");setTemplates(next);if(!next.some(t=>t.id===templateId))setTemplateId("");}}/>
    </Remembered>
    {valid&&preview?.checks&&<Preflight checks={preview.checks}/>}
    {valid&&<PreviewChecks report={preview?.advisory??null}/>}
  </section>;
  return <div className="profile-stack">
    {unsaved}
    {pristine&&<section className="card composer-start" aria-label="Start a figure">
      <h2>Start a figure</h2>
      <div className="studio-techniques">
        <button className="studio-technique" onClick={plotData}><strong>Plot from Workbook</strong><span>Import or paste columns, plot them, then choose Send to Figure Studio.</span></button>
        <button className="studio-technique" onClick={analyses}><strong>Send from an analysis</strong><span>Open a technique, analyze, then choose Send to Figure Studio beside the result plot.</span></button>
        <button className="studio-technique" onClick={()=>nameField.current?.focus()}><strong>New figure from saved analyses</strong><span>Combine up to six panels from saved fits, scans and sessions in the form below.</span></button>
        <button className="studio-technique" onClick={legacy}><strong>Legacy publication figures</strong><span>Reopen figures and styles made with the original publication settings.</span></button>
      </div>
      <div className="controls"><label className="field">Open a saved figure<select aria-label="Open a saved figure" value="" disabled={busy||!choices.length} onChange={e=>{if(e.target.value)void reopen(e.target.value);}}>
        <option value="">{choices.length?"Choose saved composition":"No saved figures yet"}</option>{choices.map(p=><option key={p.id} value={p.id}>{p.name}{(p.version??1)>1?" · version "+p.version:""} · {new Date(p.created_at).toLocaleString()}</option>)}</select></label></div>
      {others.length>0&&<div className="fs-drafts"><strong>Unsaved figures from other windows or kept for later</strong>{others.map(d=><div className="fs-row" key={d.window}><span>{titleOf(d)} · {new Date(d.at).toLocaleString()}</span>
        <button type="button" className="subtle" disabled={busy} onClick={()=>openDraft(d)}>Open</button>
        <button type="button" className="link-button" onClick={()=>{if(window.confirm("Delete the unsaved figure “"+titleOf(d)+"”? It cannot be restored."))void dropDraft(d.window).then(()=>{setOthers(o=>o.filter(v=>v!==d));setFound(f=>f===d?null:f);});}}>Delete…</button></div>)}</div>}
    </section>}
    <section className={"card fs-composer"+(focus&&visible?" focus":"")} aria-label="Figure from saved analyses" onFocus={lastInput.onFocus}>
      <fieldset disabled={busy} className="composer-fields">
      <FigureWorkspace full={!pristine} focus={focus} visible={visible} left={parts} bar={bar(saved?<>
          <select aria-label="Export format" title="File format" value={fmt} onChange={e=>setFmt(e.target.value)}><option value="tiff">TIFF</option><option value="pdf">PDF</option>
            <option value="svg">SVG</option><option value="png">PNG</option><option value="jpeg">JPEG</option></select>
          <select aria-label="Resolution" title="Resolution" value={dpi} onChange={e=>setDpi(Number(e.target.value))}>{[300,600,1200].map(v=><option key={v} value={v} disabled={rasterTooLarge(saved.design.style,fmt,v)}>{v} DPI{rasterTooLarge(saved.design.style,fmt,v)?" (over 40 MP)":""}</option>)}</select>
          <button className="subtle" title={"Copy a PNG of the saved version at "+dpi+" DPI"} disabled={cmyk||rasterTooLarge(saved.design.style,"png",dpi)} onClick={copyFigure}>Copy saved figure</button>
          <button className="primary" disabled={overLimit||(cmyk&&["svg","png"].includes(fmt))} onClick={exportFile}>Export saved figure</button></>:null)}
        right={<div ref={settings} onKeyDown={back2list}>{target.kind==="page"?pageSettings:target.kind==="annotation"?<AnnotationEditor {...notes} statistics={false}/>:
          geometry?.[index]&&preview?<CalculatedInspector key={index+current.kind+(target.kind==="axis"?target.side:"")} panel={current} view={geometry[index]} drawn={preview.sources[index]} change={p=>update(index,p)} shared={shared}
            name={letter(index)} part={target} picked={picked}>{order}</CalculatedInspector>:
          <section className="fs-inspector" aria-label="Panel properties"><h3>Panel {letter(index)}</h3>{order}<p className="hint">Choose its sources, then preview the figure to edit curves, axes and legend.</p></section>}{symbols}</div>}
        foot={<><p className="hint" role="status">{status} {saved?<><strong>Saved publication project</strong> · {saved.name}. Exports use the frozen saved design, not unsaved draft changes.</>:link?linkText(link):"Not saved. Save the figure project to export it."}</p>
          {toFix>0&&<button className="link-button fs-fix" onClick={()=>pick({panel:index,kind:"page"})}>Preflight · {toFix} to fix</button>}
          {saved&&<button className="link-button" onClick={downloadManifest}>Download provenance JSON</button>}</>}>
        <div className="fs-strip"><div className="fs-views" role="group" aria-label="Show">
            <button type="button" className="subtle" aria-pressed={view==="sources"} onClick={()=>setView("sources")}>Sources</button>
            <button type="button" className="subtle" aria-pressed={view==="figure"} disabled={!ready} onClick={()=>live?setView("figure"):drawNow()}>Figure</button>
            {saved&&<button type="button" className="subtle" aria-pressed={view==="saved"} onClick={()=>setView("saved")}>Saved version</button>}</div>
          {view==="figure"&&<AnnotationTools {...notes} tool={tool} setTool={setTool}/>}
          {view==="sources"&&<button className="primary" disabled={!ready} title={ready?undefined:"Choose sources for every panel"} onClick={drawNow}>Preview composition</button>}
          {view==="figure"&&<span className="fs-strip-state">{valid?"Rendered · "+width.toFixed(1)+" × "+height.toFixed(1)+" mm":!ready?"Choose sources for every panel.":previewError?"Correct settings":"Rendering…"}</span>}
          {(focus||view!=="sources")&&focusButton}</div>
        <div className="fs-sources" hidden={view!=="sources"}>
          <p className="muted">Compose up to six independent panels from saved DMA/DSC windows, legacy thermal and tensile measurements, fits or advanced relaxation sessions. Source revisions and applied style are frozen when saved. Figures made in Legacy publication figures stay unchanged.</p>
          {design.panels.map((p,i)=><PanelEditor key={i} panel={p} index={i} count={design.panels.length} runs={runs} sessions={sessions} materials={materials}
            regressions={regressions} bind={id=>bind(i,id)} update={v=>update(i,v)} move={offset=>move(i,offset)} remove={()=>remove(i)}/>)}
        </div>
        {view==="figure"&&<div className="fs-preview saved-figure-preview">
          {preview?<FigureCanvas url={preview.url} alt="Rendered multi-panel figure preview" valid={valid} width={width} height={height} geometry={geometry} describe={describePick} {...canvas}/>:!previewError&&<span>Preparing the print layout…</span>}
          {previewError&&<p className="warning" role="alert">{preview?previewError.replace(/[.\s]*$/,". ")+"The last valid preview is shown. Your draft is kept.":previewError}</p>}
        </div>}
        {view==="saved"&&saved&&<div className="fs-sources">
          <div className="saved-figure-preview"><img alt="Saved multi-panel figure" src={"/api/figure-compositions/"+saved.id+"/export?fmt=png&dpi=300&inline=true"}/></div>
          <details open><summary>Scientific provenance and limitations</summary>{saved.provenance.panels.map((p,i)=><div key={p.panel}>
            <h4>({p.panel}) {kinds[p.kind]}</h4><p className="hint">{p.run_ids.length} source fits · {p.session_ids.length} advanced sessions · {p.measurement_analysis_ids?.length||0} specimen analyses</p>
            {p.limitations?.map(v=><p key={v} className="hint">{v}</p>)}
            <UnqualifiedNote show={Boolean(p.eligibility?.unqualified?.length||unqualifiedRuns(saved.design.panels[i]?.kinetic_report).length)}/>
            {p.eligibility?.excluded.map(v=><p className="warning" key={v.run_id+v.reason}>Excluded: {v.temperature_c} °C · {v.reason} · {v.run_id}</p>)}
            {p.eligibility?.warnings.map(v=><p className="warning" key={v.run_id+v.reason}>Review: {v.temperature_c} °C · {v.reason} · {v.run_id}</p>)}
          </div>)}</details></div>}
        <div className="fs-messages">
          {busy&&<p className="loading">Rendering / loading…</p>}
          {messages}
          {saved&&saved.stale_run_ids.length>0&&<p className="warning">{saved.stale_run_ids.length} historical source revisions. Original observations remain pinned.</p>}
          {copied&&copied.id===saved?.id&&<p className="fs-status" role="status">{copied.text}{savedNotices?.id===saved.id&&savedNotices.notices.length?" with "+savedNotices.notices.length+" warning(s), listed below":""}. The picture carries no source information. <button className="link-button" onClick={downloadManifest}>Download its provenance record</button></p>}
          {view==="figure"&&valid&&preview!.notices.map(n=><p className="fs-gap" role="status" key={n}>⚠ {n}</p>)}
          {savedNotices&&savedNotices.id===saved?.id&&savedNotices.notices.length>0&&<div className="fs-file-notes" role="group" aria-label="Warnings of the saved file"><p className="hint">Warnings of the saved file, not printed on the artwork:</p>
            {savedNotices.notices.map(n=><p className="fs-gap" role="status" key={n}>⚠ {n}</p>)}</div>}
          {overLimit&&<p className="warning">The saved dimensions exceed 40 megapixels at this resolution. Choose a lower DPI or RGB vector output.</p>}
          {saved&&cmyk&&<p className="hint">CMYK uses TIFF/JPEG/PDF only. The preview is RGB; CMYK PDF is rasterized.</p>}
          {saved&&!cmyk&&<ExportNotes fmt={fmt} checks={valid&&!dirty?preview!.checks:undefined} outlines={Boolean(saved.design.style.pub_svg_outlines)}/>}
        </div>
      </FigureWorkspace>
      </fieldset>
    </section>
  </div>;
}
