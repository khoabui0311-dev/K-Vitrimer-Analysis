import {ExploratoryChoice,UnqualifiedNote,unqualifiedReason,unqualifiedRuns} from "./Qualification";
import {PlotProperties,letter,dimensions,fonts,plotStyle,gaps} from "./PlotProperties";
import {canOverlay,transferPlots,type Snapshot,type SourceView,type Trace,type Transfer} from "./figureTransfer";
import {autoSize,chosenSize,grownSize,overlayTraces,sharedNames,transferTraces} from "./figureDraft";
import {UnsavedFigure} from "./UnsavedFigure";
import {exportFileName,sendToDownloads,sha256,type ExportFormat} from "./figureExport";
import {useEffect,useRef,useState} from "react";
import Remembered from "./Remembered";
import StatusLabel from "./StatusLabel";
import {FigureCanvas} from "./FigureCanvas";
import {viewText,withView} from "./sourceView";
import {CalculatedInspector,type Look} from "./CalculatedInspector";
import type {Pick} from "./figurePick";
import {FigureLibrary} from "./FigureLibrary";
import {AnnotationEditor,NumberField} from "./AnnotationEditor";
import {plain,type Annotation,type AnnotationType,type PanelGeometry} from "./figureAnnotations";
import {LayoutFields,Preflight,ExportNotes,PT_PER_MM,SymbolBar,useLastInput,type Check,type StudioOptions} from "./FigureLayout";
import {record,redo,start,undo} from "./figureHistory";
import {api,figureExport,studioPreview,errorMessage} from "./api";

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
  const [preview,setPreview]=useState<{key:string;sources:string[][];url:string;advisory:Advisory|null;notices:string[];caption:string[];geometry?:PanelGeometry[];checks?:Check[]}|null>(null);
  const [busy,setBusy]=useState(false);
  const [previewError,setPreviewError]=useState("");
  const [feedback,setFeedback]=useState("");
  const [error,setError]=useState("");
  const [fmt,setFmt]=useState("tiff");
  const [dpi,setDpi]=useState(600);
  const fingerprint=JSON.stringify(design);
  // Unsaved edits: anything that differs from the last saved, reopened or newly sent figure.
  const state=(d:Design,n:string)=>JSON.stringify([d,n]);
  const [clean,setClean]=useState(()=>state(initial,""));
  const dirty=state(design,name)!==clean;
  const [leaving,setLeaving]=useState<{go:()=>void}|null>(null);
  const guard=(go:()=>void)=>{if(dirty)setLeaving({go});else go();};
  useEffect(()=>{
    if(!dirty)return;
    const stay=(e:BeforeUnloadEvent)=>{e.preventDefault();e.returnValue="";};
    window.addEventListener("beforeunload",stay);
    return ()=>window.removeEventListener("beforeunload",stay);
  },[dirty]);
  const transferred=design.panels[0]?.kind==="snapshot";
  const valid=preview?.key===fingerprint && !previewError;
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
  useEffect(()=>()=>{if(preview)URL.revokeObjectURL(preview.url);},[preview]);
  function style(key:string,value:unknown){setDesign(d=>({...d,style:{...d.style,[key]:value}}));}
  function update(index:number,p:Partial<Panel>){setDesign(d=>({...d,panels:d.panels.map((old,i)=>i===index?{...old,...p}:old)}));}
  function remove(index:number){setDesign(d=>({...d,columns:Math.min(d.columns,d.panels.length-1),panels:d.panels.filter((_,i)=>i!==index)}));}
  function move(index:number,offset:number){setDesign(d=>{const panels=[...d.panels];[panels[index],panels[index+offset]]=[panels[index+offset],panels[index]];return {...d,panels};});}
  const [newPresets,setNewPresets]=useState<Preset[]>([]);
  const styles=[...newPresets.filter(p=>!presets.some(q=>q.id===p.id)),...presets];
  const ready=design.panels.every(p=>sourceIds(p).length>0);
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
  async function render(){await action(async()=>{
    setPreview(null);setLive(true);setPreviewError("");
    setPreview({key:fingerprint,sources:design.panels.map(sourceIds),...await studioPreview(design)});
  });}
  /** "changes" adds a version to the open figure. "new" stores an independent figure. A failed save leaves the draft as it is. */
  async function save(mode:"changes"|"new"){
    const done=await store(mode);
    // The library may hold a version whose confirmation never arrived. The list shows it.
    if(!done)api<Project[]>("/figure-compositions").then(setProjects).catch(()=>{});
    return done;
  }
  async function store(mode:"changes"|"new"){return action(async()=>{
    const same=saved&&name.trim()===saved.name;
    const result=mode==="changes"&&saved?await api<Saved>("/figure-compositions/"+saved.latest_id+"/versions","POST",{...design,name}):
      await api<Saved>("/figure-compositions","POST",{...design,name:same?name.trim().slice(0,193)+" (copy)":name});
    setSaved(result);setName(result.name);
    setProjects(old=>[result,...old.filter(p=>mode==="new"||!result.versions.some(v=>v.id===p.id))]);
    setFeedback(mode==="changes"?"Saved as version "+result.version+". Earlier versions are kept.":"");
    const next=editorDesign(result);
    setHistory(h=>({...h,present:next,path:""}));setClean(state(next,result.name));
  });}
  async function reopen(id:string){
    if(!id){setSaved(null);return;}
    await action(async()=>{const result=await api<Saved>("/figure-compositions/"+id);setSaved(result);
      const next=editorDesign(result);
      openDesign(next);setClean(state(next,result.name));
      setName(result.name);setPreview(null);setLive(false);activate(0);setPending(null);setFeedback("");
      if(result.design.panels[0].snapshot)setFmt("svg");});
  }
  function startNew(){
    openDesign(initial);setSaved(null);setName("");setClean(state(initial,""));setPreview(null);setPreviewError("");setLive(false);activate(0);
    setPending(null);setZoomed(null);setTool(null);setFeedback("");setError("");setFmt("tiff");setTemplateId("");
  }
  const newFigure=<button type="button" className="subtle" title="Start an empty figure. Saved figures stay in the library." onClick={()=>guard(startNew)}>New figure</button>;
  const pristine=!transferred&&!saved&&!dirty&&!preview;
  const nameField=useRef<HTMLInputElement>(null);
  // A saved figure can be changed and have older sources at the same time. Both are said.
  // Only fits can be compared with their source, so other saved figures are not called current.
  const superseded=!!saved?.stale_run_ids.length;
  const compared=!!saved&&saved.provenance.panels.every(p=>isFit(p.kind)&&p.run_ids?.length>0);
  const status=<>{!saved||dirty?<StatusLabel status="draft"/>:compared&&!superseded&&<StatusLabel status="current"/>}{superseded&&<> <StatusLabel status="stale"/></>}</>;
  const saveNew=<button className={saved?"subtle":transferred?"primary":"subtle"} title="Save an independent figure to the Research Library" disabled={(transferred?!valid:!ready)||!name.trim()}
    onClick={()=>void save("new")}>{saved?"Save copy":transferred?"Save new figure":"Save new figure project"}</button>;
  const saveChanges=()=>saved&&!saved.removed&&<button className="primary" title={"Adds version "+(saved.versions.length+1)+". Earlier versions are kept."} disabled={(transferred?!valid:!ready)||!name.trim()||(!dirty&&saved.id===saved.latest_id)}
    onClick={()=>void save("changes")}>Save changes</button>;
  const versions=()=>saved&&saved.versions.length>1&&<label className="field">Version<select aria-label="Version" value={saved.id} onChange={e=>{const id=e.target.value;guard(()=>void reopen(id));}}>
    {[...saved.versions].reverse().map(v=><option key={v.id} value={v.id}>{v.version} · {new Date(v.created_at).toLocaleString()}</option>)}</select></label>;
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
      openDesign(template.design);setSaved(null);setName("");setPreview(null);setLive(false);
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
  const [arrived,setArrived]=useState(0), studio=useRef<HTMLElement>(null);
  // A plot that has just been sent is shown together with its controls, below the page title.
  useEffect(()=>{if(arrived)studio.current?.scrollIntoView({block:"start"});},[arrived]);
  const [live,setLive]=useState(false); // calculated figure: keep the preview up to date after the first rendering
  const [presetName,setPresetName]=useState("");
  const [exported,setExported]=useState<{key:string;artwork:Artwork}|null>(null);
  const index=Math.min(activePanel,design.panels.length-1);
  const current=design.panels[index];
  // What is picked on the preview. Picking never changes the design.
  const [picked,setPicked]=useState<Pick|null>(null);
  const [curve,pickCurve]=useState(0);
  const pick=(p:Pick|null,panel=index)=>{
    if(panel!==index){setActivePanel(panel);pickCurve(0);}
    setPicked(p);
    if(p?.kind==="curve")pickCurve(p.index);
  };
  const selected=picked?.kind==="annotation"&&picked.panel===index?picked.id??null:null;
  const pickNote=(id:string|null)=>setPicked(id?{panel:index,kind:"annotation",id}:null);
  const [tool,setTool]=useState<AnnotationType|null>(null);
  const [options,setOptions]=useState<StudioOptions|null>(null);
  const [unit,setUnit]=useState<"mm"|"pt">("mm");
  const lastInput=useLastInput();
  const activate=(i:number)=>{setActivePanel(i);setPicked(null);pickCurve(0);};
  const annotate=(panel:number,annotations:Annotation[])=>update(panel,{annotations});
  const step=(change:typeof undo)=>{setHistory(h=>change(h));setPicked(null);setTool(null);};
  const shared={value:String(design.style.pub_shared_legend??""),columns:design.style.pub_legend_cols as number|undefined,set:(v:Record<string,unknown>)=>setDesign(d=>({...d,style:{...d.style,...v}}))};
  // The zoom of the source plot stays an offer until a person uses it. The curve source finds its panel again after moves.
  const [zoomed,setZoomed]=useState<{view:SourceView;pin:unknown}|null>(null);
  const zoomPanel=zoomed?design.panels.findIndex(p=>p.snapshot?.traces[0].pin===zoomed.pin):-1;
  const sameSizes=(t:Trace)=>setDesign(d=>({...d,panels:d.panels.map(p=>p.snapshot&&p.snapshot.kind!=="Statistics"?{...p,snapshot:{...p.snapshot,
    traces:p.snapshot.traces.map(o=>o.role==="marker"?o:{...o,width:t.width,size:t.size})}}:p)}));
  const canvas={annotations:design.panels.map(p=>p.annotations??[]),active:index,picked,tool,pick,setTool,annotate,
    place:(panel:number,at:[number,number])=>update(panel,{legend_position:"custom",legend_at:at})};
  const duplicate=()=>{
    const size=design.panels.length+1;
    setDesign(d=>({...d,columns:Math.max(d.columns,Math.min(2,size)),panels:[...d.panels.slice(0,index+1),structuredClone(d.panels[index]),...d.panels.slice(index+1)],
      style:{...d.style,...grownSize(d.style,size)}}));
    activate(index+1);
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
      if(!(e.ctrlKey||e.metaKey)||e.altKey||busy||leaving||(t.tagName==="INPUT"&&(t as HTMLInputElement).type!=="checkbox")||t.tagName==="TEXTAREA")return;
      if(key==="z"||key==="y"){e.preventDefault();step(key==="y"||e.shiftKey?redo:undo);}
    };
    window.addEventListener("keydown",keys);
    return ()=>window.removeEventListener("keydown",keys);
  },[visible,transferred,busy,leaving]);
  const geometry=preview?.geometry?.length===design.panels.length?preview.geometry:undefined;
  const box=geometry?.[index]?.box, sheet=dimensions(design.style);
  const area:[number,number]|undefined=box&&[(box[2]-box[0])*sheet[0],(box[3]-box[1])*sheet[1]];
  const setStyle=(values:Record<string,unknown>)=>setDesign(d=>({...d,style:{...d.style,...values}}));
  const accept=(t:Transfer,append=false)=>{
    // A figure with literal text gets plain titles, so that markup is never printed.
    const literal=append&&design.style.pub_text_mode!=="scientific";
    const titled=(plot:Snapshot):Snapshot=>literal?{...plot,axes:Object.fromEntries(Object.entries(plot.axes).map(([k,a])=>[k,{...a,title:plain(a.title)}])) as Snapshot["axes"]}:plot;
    const added=transferPlots(t).map(plot=>({...fresh("snapshot"),legend:plot.kind!=="Statistics",
      snapshot:{...titled(plot),traces:transferTraces(plot)}}));
    setZoomed(t.view?{view:t.view,pin:added[0].snapshot.traces[0].pin}:null);
    setPicked(null);pickCurve(0);setTool(null);setArrived(n=>n+1);
    setError("");setPending(null);setFeedback((t.notes??[]).join(" "));setPreview(null);
    if(!append)setSaved(null); // a panel added to a saved figure is an edit of that figure
    if(append){
      const size=design.panels.length+added.length, columns=Math.min(2,size);
      setDesign({...design,columns,panels:[...design.panels,...added],style:{...design.style,...grownSize(design.style,size)}});
      setActivePanel(design.panels.length);
    }else{
      const next={columns:Math.min(2,added.length),panels:added,style:{...initial.style,...autoSize(added.length),pub_text_mode:"scientific",pub_dpi:300,pub_transparent:false}};
      const title=t.name.slice(0,200);
      openDesign(next);setClean(state(next,title));setName(title);setFmt("svg");setActivePanel(0);
    }
  };
  useEffect(()=>{
    if(!incoming) return;
    if(transferred) setPending(incoming); else guard(()=>accept(incoming));
    received();
  },[incoming]);
  useEffect(()=>{
    if(!(transferred||live&&ready) || !visible) return;
    setPreviewError("");
    if(preview?.key===fingerprint)return;
    const controller=new AbortController();
    const timer=setTimeout(async()=>{
      try{
        const next=await studioPreview(design,controller.signal);
        if(controller.signal.aborted)URL.revokeObjectURL(next.url);else setPreview({key:fingerprint,sources:design.panels.map(sourceIds),...next});
      }catch(e){if(!controller.signal.aborted)setPreviewError(errorMessage(e));}
    },320);
    return ()=>{clearTimeout(timer);controller.abort();};
  },[fingerprint,visible,transferred,live,ready]);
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
    setDesign(d=>({...d,style:{...d.style,...values},panels:d.panels.map((p,i)=>{
      if(!p.snapshot || i!==index || !Array.isArray(curves)) return p;
      return {...p,snapshot:{...p.snapshot,traces:p.snapshot.traces.map((t,j)=>curves[j]?{...t,...plotStyle(curves[j])}:t)}};
    })}));
  }
  const unsaved=leaving && <UnsavedFigure name={name} saved={Boolean(saved&&!saved.removed)} busy={busy} canSave={ready&&Boolean(name.trim())}
    cancel={()=>setLeaving(null)} discard={()=>{setLeaving(null);leaving.go();}}
    save={async mode=>{const done=await save(mode);setLeaving(null);if(done)leaving.go();}}/>;
  if(transferred && current.snapshot){
    const plot=current.snapshot;
    const [width,height]=dimensions(design.style);
    const journal=options?.journals.find(j=>j.id===design.style.pub_journal);
    const page=(value:string)=>{
      const [id,column]=value.split("|") as [string,"single"|"double"|undefined];
      const chosen=column&&options?.journals.find(j=>j.id===id);
      setStyle(chosen?{...chosenSize,pub_preset:"Custom",pub_w:chosen.suggest[column]/10,pub_h:height/10,pub_journal:id,pub_journal_column:column}:
        {...chosenSize,pub_preset:value,pub_journal:undefined,pub_journal_column:undefined});
    };
    const family=String(design.style.pub_relfont_family), known=options?.fonts.some(f=>f.family===family)??true;
    const describe=(p:Panel)=>{
      const names=[...new Set(p.snapshot!.traces.filter(t=>t.visible).map(t=>String(t.pin.title??t.label)))];
      return names.slice(0,2).join(", ")+(names.length>2?" +"+(names.length-2):"");
    };
    const resolution=Number(design.style.pub_dpi);
    const transparent=Boolean(design.style.pub_transparent);
    const incomingPanels=pending?transferPlots(pending).length:0;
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
    return <section className="card fs-composer" aria-label="Figure Composer" ref={studio} onFocus={lastInput.onFocus}>
      {unsaved}
      <fieldset className="composer-fields" disabled={busy}>
        {pending && <div className="fs-row fs-offer"><strong>{pending.name}</strong>
          {!pending.more?.length && canOverlay(plot,pending.plot) && <button className="subtle" onClick={()=>{
            update(index,{snapshot:{...plot,traces:overlayTraces(plot,pending.plot)}});
            setPending(null);setFeedback("Added curves using the current panel axes and display units.");
          }}>Overlay on {letter(index)}</button>}
          <button className="primary" disabled={design.panels.length+incomingPanels>6} onClick={()=>accept(pending,true)}>{incomingPanels>1?"Add as panels "+letter(design.panels.length)+" to "+letter(design.panels.length+incomingPanels-1):"Add as panel "+letter(design.panels.length)}</button>
          <button className="subtle" onClick={()=>guard(()=>accept(pending))}>Start new figure</button>
          <button className="link-button" onClick={()=>setPending(null)}>Cancel</button></div>}
        <div className="fs-row fs-head">
          {back && <button className="subtle" onClick={back}>← Back to source</button>}
          {newFigure}
          <label className="field fs-grow">Figure name<input maxLength={200} value={name} onChange={e=>setName(e.target.value)}/></label>
          <label className="field">Reopen composition<select aria-label="Reopen composition" value={saved?.id??""} onChange={e=>{const id=e.target.value;if(id)guard(()=>void reopen(id));else void reopen(id);}}>
            <option value="">Choose saved figure</option>{choices.map(p=><option key={p.id} value={p.id}>{p.name}{(p.version??1)>1?" · version "+p.version:""} · {new Date(p.created_at).toLocaleString()}</option>)}
          </select></label>
          <button className="subtle" title="Ctrl+Z" disabled={!history.past.length} onClick={()=>step(undo)}>Undo</button>
          <button className="subtle" title="Ctrl+Shift+Z" disabled={!history.future.length} onClick={()=>step(redo)}>Redo</button>
          {versions()}{saveChanges()}{saveNew}
        </div>
        {saved && <p className="fs-status" role="status">{status} Research Library · {saved.name} · {saved.id.slice(0,8)}{saved.versions.length>1?" · version "+saved.version+" of "+saved.versions.length:""}{saved.stale_run_ids.length?" · Historical revisions retained":""}. {saved.removed?"This figure was deleted from the list. Save a copy to keep your draft, or restore it below.":saved.id!==saved.latest_id?"An earlier version. Saving changes adds a new version and keeps all others.":"Changes stay in this draft until you save."}</p>}
        {!saved && <p className="hint">{status} Temporary figure · Export directly or save a copy to the Research Library.</p>}
        {feedback && <p className="fs-status">{feedback}</p>}
        {error && <p role="alert" className="warning">{error}</p>}
        {library}
        <div className="fs-layout">
          <div className="fs-artwork">
            {zoomed&&zoomPanel>=0&&<div className="fs-row fs-offer"><span>The source plot was zoomed to {viewText(zoomed.view,design.panels[zoomPanel].snapshot!)}. Panel {letter(zoomPanel)} shows all points.</span>
              <button type="button" className="subtle" onClick={()=>{update(zoomPanel,{snapshot:withView(design.panels[zoomPanel].snapshot!,zoomed.view)});setZoomed(null);}}>Use as limits</button>
              <button type="button" className="link-button" onClick={()=>setZoomed(null)}>Keep all</button></div>}
            <div className="fs-row fs-preview-title"><strong>Publication preview</strong>
              <span>{valid?"Rendered · "+width.toFixed(1)+" × "+height.toFixed(1)+" mm":previewError?"Correct settings":"Rendering…"}</span></div>
            <div className={"fs-preview"+(transparent?" transparent":"")}>
              {previewError&&<p className="warning" role="alert">{preview?previewError.replace(/[.\s]*$/,". ")+"The last valid preview is shown. Your draft is kept.":previewError}</p>}
              {preview?<FigureCanvas url={preview.url} alt="Publication rendering" valid={valid} width={width} height={height} geometry={geometry} {...canvas}/>:!previewError&&<span>Preparing the print layout…</span>}
            </div>
            {valid && preview.notices.map(n=><p className="fs-gap" role="status" key={n}>⚠ {n}</p>)}
            {design.panels.map((p,i)=>{
              const {missing,log}=gaps(p.snapshot!);
              return (missing+log)>0?<p className="fs-gap" key={i}>{letter(i)} {log} nonpositive point(s) hidden on log axes · {missing} missing point(s). Original rows remain in JSON.</p>:null;
            })}
            <div className="fs-row fs-export">
              <label className="field">Format<select aria-label="Export format" value={fmt} onChange={e=>setFmt(e.target.value)}>
                {["svg","pdf","png","tiff"].map(v=><option key={v} value={v}>{v.toUpperCase()}</option>)}</select></label>
              <label className="field">Resolution<select aria-label="Resolution" value={resolution} onChange={e=>style("pub_dpi",+e.target.value)}>
                {[300,600,1200].map(v=><option value={v} key={v}>{v} DPI</option>)}</select></label>
              <label className="fs-check"><input type="checkbox" checked={transparent} onChange={e=>style("pub_transparent",e.target.checked)}/> Transparent</label>
              <button className="primary" disabled={!valid||blocked} onClick={sendDraft}>Export figure</button>
              <button className="subtle" onClick={()=>void dataFile()}>Data JSON</button>
            </div>
            <ExportNotes fmt={fmt} checks={valid?preview.checks:undefined} outlines={Boolean(design.style.pub_svg_outlines)}/>
            {valid && preview.notices.length>0 && <p className="fs-gap">⚠ {preview.notices.length} warning(s) above are not printed on the artwork. Data JSON records them with the sources. No save is needed.</p>}
            {exported?.key===fingerprint && <p className="fs-status" role="status">Exported {exported.artwork.file}{exported.artwork.warnings?" with "+exported.artwork.warnings.length+" warning(s), kept in its record":""}.{" "}
              <button className="link-button" onClick={()=>void dataFile(exported.artwork)}>Download its provenance record</button></p>}
            {blocked && <p className="warning">{transparent&&fmt==="tiff"?"TIFF needs an opaque background.":"Reduce the dimensions or DPI to stay below 40 megapixels."}</p>}
          </div>
          <div>
            <div className="fs-row fs-tabs">{design.panels.map((p,i)=><button key={i} className="subtle" aria-pressed={i===index} onClick={()=>activate(i)}>
              {letter(i)} {p.snapshot?.kind}<small aria-hidden="true">{describe(p)}</small></button>)}</div>
            <div className="fs-row fs-order">
              <button className="link-button" disabled={design.panels.length>=6} onClick={duplicate}>Duplicate panel</button>
              {design.panels.length>1 && <>
              <button className="link-button" disabled={!index} onClick={()=>{move(index,-1);setActivePanel(index-1);}}>Move earlier</button>
              <button className="link-button" disabled={index===design.panels.length-1} onClick={()=>{move(index,1);setActivePanel(index+1);}}>Move later</button>
              <button className="link-button" onClick={()=>{remove(index);activate(0);}}>Remove panel</button></>}
            </div>
            <AnnotationEditor panel={letter(index)} geometry={geometry?.[index]} annotations={current.annotations??[]} selected={selected} tool={tool} setTool={setTool} select={pickNote}
              statistics={plot.kind==="Statistics"} change={annotations=>annotate(index,annotations)}/>
            <PlotProperties key={index+"-"+plot.kind} plot={plot} view={geometry?.[index]} change={snapshot=>update(index,{snapshot})}
              legend={current} setLegend={p=>update(index,p)} shared={shared} title={current.title} setTitle={title=>update(index,{title})} sameSizes={sameSizes} picked={picked?.panel===index?picked:null} curve={curve} pickCurve={pickCurve}/>
            {[...sharedNames(plot.traces)].map(n=><p className="fs-gap" key={n}>“{n}” names more than one dataset here. Default labels add part of each dataset ID, listed under Curve source and units.</p>)}
            <h3 className="fs-section">Page</h3>
            <div className="fs-row fs-format">
              <label className="field">Journal size<select aria-label="Journal size" value={journal?journal.id+"|"+design.style.pub_journal_column:String(design.style.pub_preset)} onChange={e=>page(e.target.value)}>
                <option value="Custom">Custom</option><option value={single}>Single column</option><option value={double}>Double column</option>
                {options?.journals.map(j=><optgroup key={j.id} label={j.name+(j.verified?"":" · limits not verified")}>{(["single","double"] as const).map(c=>
                  <option key={c} value={j.id+"|"+c}>{j.name} · {c} · {j.suggest[c]} mm</option>)}</optgroup>)}
              </select></label>
              {mm("w","Width",width)}{mm("h","Height",height)}
              <label className="field">Unit<select aria-label="Size unit" value={unit} onChange={e=>setUnit(e.target.value as "mm"|"pt")}><option>mm</option><option>pt</option></select></label>
              <label className="field">Columns<select aria-label="Columns" value={design.columns} onChange={e=>setDesign({...design,columns:+e.target.value})}>
                {[1,2,3].filter(n=>n<=design.panels.length).map(n=><option key={n}>{n}</option>)}</select></label>
              <label className="field fs-grow">Style preset<select aria-label="Style preset" value="" onChange={e=>applyStyle(e.target.value)}>
                <option value="">Apply style…</option>{styles.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
            </div>
            <LayoutFields style={design.style} set={setStyle} area={area}/>
            <details className="fs-type"><summary>Typography and reusable style</summary>
              <div className="fs-row"><label className="field">Font<select aria-label="Font" value={family} onChange={e=>style("pub_relfont_family",e.target.value)}>
                {Array.from(new Set([...(options?.fonts.map(f=>f.family)??fonts),family])).map(f=><option key={f}>{f}</option>)}</select></label>
                {number("pub_rel_lbl_sz","Axis labels (pt)",4,30)}{number("pub_rel_num_sz","Ticks (pt)",4,30)}{number("pub_rellegfont","Legend (pt)",4,16)}</div>
              <div className="fs-row"><label className="fs-check"><input type="checkbox" checked={design.style.pub_text_mode==="scientific"}
                onChange={e=>style("pub_text_mode",e.target.checked?"scientific":undefined)}/> Scientific text</label>
                <button className="subtle" onClick={()=>{const size=Number(design.style.pub_rel_lbl_sz);setDesign(d=>({...d,style:{...d.style,pub_rel_num_sz:size,pub_rellegfont:Math.min(16,size),pub_panel_sz:size},
                  panels:d.panels.map(p=>p.annotations?{...p,annotations:p.annotations.map(a=>({...a,size}))}:p)}));}}>Use the axis label size for all text</button></div>
              {design.style.pub_text_mode==="scientific"?<><SymbolBar last={lastInput.last}/><p className="hint">Titles, curve labels and annotations accept _{"{sub}"}, ^{"{super}"} and &lt;i&gt;italic&lt;/i&gt;. Click in a text field, then on a symbol.</p></>:
                <p className="hint">Text is printed exactly as typed. This is how older figures were made.</p>}
              {!known&&<p className="warning">{family} is not installed on this computer. Choose another font to draw the figure.</p>}
              {known&&options?.fonts.find(f=>f.family===family)?.source==="system"&&<p className="hint">{family} comes from this computer. Reopening the figure elsewhere needs the same font.</p>}
              <div className="fs-row"><label className="field fs-grow">Preset name<input value={presetName} maxLength={200} onChange={e=>setPresetName(e.target.value)}/></label>
                <button className="subtle" disabled={!presetName.trim()} onClick={saveStyle}>Save style</button></div>
              {styleLibrary}
              <p className="hint">Sizing and type apply to the whole figure. Curve styles apply by order in the active panel.</p>
            </details>
            {valid && preview.checks && <Preflight checks={preview.checks} journal={journal}/>}
            {valid && !journal && <PreviewChecks report={preview.advisory}/>}
            {valid && preview.caption.length>0 && <details className="fs-caption" open><summary>For the caption (not printed on the artwork)</summary>
              {preview.caption.map(n=><p key={n}>{n}</p>)}
              <button className="link-button" onClick={()=>void navigator.clipboard.writeText(preview.caption.join("\n")).then(()=>setFeedback("Caption text copied."),()=>setFeedback("Copying was refused. Select the text instead."))}>Copy caption text</button>
            </details>}
            <p className="hint">The preview uses the print renderer at screen resolution. Export uses the current draft. {["png","tiff"].includes(fmt)?
              Math.round(width/25.4*resolution)+" × "+Math.round(height/25.4*resolution)+" pixels.":"RGB vector output preserves text."}</p>
            <p className="hint">Send another plot to add a panel or overlay matching quantities. Figures use frozen coordinates. No scientific fit runs here.</p>
          </div>
        </div>
      </fieldset>
    </section>;
  }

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
    </section>}
    <section className="card"><div className="card-head"><h2>Figure from saved analyses</h2>{!pristine&&<span className="fs-row">{status}{newFigure}</span>}</div>
      <p className="muted">Compose up to six independent panels from saved DMA/DSC windows, legacy thermal and tensile measurements, fits or advanced relaxation sessions. Source revisions and applied style are frozen when saved. Figures made in Legacy publication figures stay unchanged.</p>
      <fieldset disabled={busy} className="composer-fields">
        <div className="controls"><label className="field">Figure project name<input ref={nameField} maxLength={200} value={name} onChange={e=>setName(e.target.value)} placeholder="Figure 4 — relaxation mechanisms"/></label>
          {!pristine&&<label className="field">Reopen composition<select value={saved?.id||""} onChange={e=>{const id=e.target.value;if(id)guard(()=>void reopen(id));else void reopen(id);}}>
            <option value="">Choose saved composition</option>{choices.map(p=><option key={p.id} value={p.id}>{p.name}{(p.version??1)>1?" · version "+p.version:""} · {new Date(p.created_at).toLocaleString()}</option>)}</select></label>}
          {versions()}
        </div>
        {feedback&&<p className="fs-status" role="status">{feedback}</p>}
        {library}
        <div className="composer-order" style={{gridTemplateColumns:"repeat("+design.columns+", minmax(0,1fr))"}}>
          {design.panels.map((p,i)=><div key={i}><strong>({String.fromCharCode(97+i)})</strong><span>{kinds[p.kind]}</span><small>{sourceIds(p).length} sources</small></div>)}
        </div>
        {design.panels.map((p,i)=><PanelEditor key={i} panel={p} index={i} count={design.panels.length} runs={runs} sessions={sessions} materials={materials}
          regressions={regressions} bind={id=>bind(i,id)} update={v=>update(i,v)} move={offset=>move(i,offset)} remove={()=>remove(i)}/>)}
        <Remembered id="composer-page" title="Figure size, columns and typography">
          <div className="controls"><label className="field">Style preset<select defaultValue="" onChange={e=>{
            const preset=presets.find(p=>p.id===e.target.value);
            if(preset)setDesign(d=>({...d,style:{...d.style,...Object.fromEntries(Object.entries(preset.settings).filter(([k,v])=>styleKeys.includes(k)&&v!=null))}}));
          }}><option value="">Apply compatible style values</option>{presets.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
          <label className="field">Journal dimensions<select value={String(design.style.pub_preset)} onChange={e=>style("pub_preset",e.target.value)}>
            <option>{single}</option><option>{double}</option><option>Custom</option></select></label>
          {design.style.pub_preset==="Custom"&&<>{number("pub_w","Width (cm)",1,40)}{number("pub_h","Height (cm)",1,40)}</>}
          <label className="field">Columns<select value={design.columns} onChange={e=>setDesign(d=>({...d,columns:Number(e.target.value)}))}>
            {[1,2,3].filter(n=>n<=design.panels.length).map(n=><option key={n} value={n}>{n}</option>)}</select></label>
          <label className="field">Font<select value={String(design.style.pub_relfont_family)} onChange={e=>style("pub_relfont_family",e.target.value)}>
            {Array.from(new Set(["DejaVu Sans","Arial","Times New Roman","Courier New",String(design.style.pub_relfont_family)])).map(v=><option key={v}>{v}</option>)}</select></label>
          </div>
          <div className="controls">{number("pub_rel_lbl_sz","Axis labels (pt)",4,30)}{number("pub_rel_num_sz","Ticks (pt)",4,30)}
            {number("pub_rel_ms","Marker (pt)",1,15)}{number("pub_rel_lw","Line (pt)",.5,6)}{number("pub_rellegfont","Legend (pt)",4,16)}
            <label className="field">Color space<select value={String(design.style.pub_colorspace)} onChange={e=>style("pub_colorspace",e.target.value)}>
              <option>RGB</option><option>CMYK (for Print/Publication)</option>{design.style.pub_colorspace==="CMYK"&&<option>CMYK</option>}</select></label></div>
        </Remembered>
        <Remembered id="composer-layouts" title="Reusable layout templates">
          <p className="hint">Save panel types, layout and appearance without sample names, source IDs, data or sample-specific temperature windows. Apply the layout to new source selections.</p>
          <div className="controls"><label className="field">Layout template<select value={templateId} onChange={e=>setTemplateId(e.target.value)}>
            <option value="">Select saved layout</option>{templates.map(t=><option key={t.id} value={t.id}>{t.name} · {new Date(t.created_at).toLocaleString()}</option>)}</select></label>
            <button className="subtle" disabled={!templateId} onClick={applyTemplate}>Apply layout</button>
            {templateId&&<a href={"/api/figure-templates/"+templateId+"/export"} download>Download layout JSON</a>}</div>
          <div className="controls"><label className="field">New template name<input maxLength={200} value={templateName} placeholder="Relaxation + DMA publication layout" onChange={e=>setTemplateName(e.target.value)}/></label>
            <button className="subtle" disabled={!templateName.trim()} onClick={saveTemplate}>Save current layout</button>
            <label className="field">Import layout JSON<input type="file" accept=".json,application/json" onChange={e=>{
              const file=e.target.files?.[0]; e.target.value=""; if(file)void importTemplate(file);
            }}/></label></div>
        <FigureLibrary kind="templates" title="Manage layout templates" items={templates} changed={async id=>{const next=await api<Project[]>("/figure-templates");setTemplates(next);if(!next.some(t=>t.id===templateId))setTemplateId("");}}/>
        </Remembered>
        <div className="controls"><button className="subtle" disabled={design.panels.length>=6}
          onClick={()=>setDesign(d=>({...d,panels:[...d.panels,fresh()]}))}>+ Add panel</button>
          <button className="primary" disabled={!ready} onClick={render}>Preview composition</button>
          {saveChanges()}{saveNew}</div>
      </fieldset>
      {busy&&<p className="loading">Rendering / loading…</p>}
      {error&&<p className="warning" role="alert">{error}</p>}
      {preview&&<div className="saved-figure-preview"><h3>Current draft (RGB)</h3>
        <div className="fs-row"><button className="subtle" title="Ctrl+Z" disabled={!history.past.length} onClick={()=>step(undo)}>Undo</button>
          <button className="subtle" title="Ctrl+Shift+Z" disabled={!history.future.length} onClick={()=>step(redo)}>Redo</button>
          <div className="fs-row fs-tabs">{design.panels.map((p,i)=><button key={i} className="subtle" aria-pressed={i===index} onClick={()=>activate(i)}>{letter(i)} {kinds[p.kind]}</button>)}</div></div>
        {previewError&&<p className="warning" role="alert">{previewError.replace(/[.\s]*$/,". ")}The last valid preview is shown. Your draft is kept.</p>}
        <div className="fs-composer"><div className="fs-layout"><div className="fs-artwork">
          <FigureCanvas url={preview.url} alt="Rendered multi-panel figure preview" valid={valid} width={dimensions(design.style)[0]} height={dimensions(design.style)[1]} geometry={geometry} {...canvas}/>
          {!valid&&!previewError&&<p className="hint">{ready?"Rendering…":"Choose sources for every panel."}</p>}
          {valid&&preview.notices.map(n=><p className="fs-gap" role="status" key={n}>⚠ {n}</p>)}</div>
        <div onFocus={lastInput.onFocus}><AnnotationEditor panel={letter(index)} geometry={geometry?.[index]} annotations={current.annotations??[]} selected={selected} tool={tool} setTool={setTool} select={pickNote}
            statistics={false} change={annotations=>annotate(index,annotations)}/>
          {geometry?.[index]&&<CalculatedInspector key={index+current.kind} panel={current} view={geometry[index]} drawn={preview.sources[index]} change={p=>update(index,p)} shared={shared}
            picked={picked?.panel===index?picked:null} curve={curve} pickCurve={pickCurve}/>}
          <label className="fs-check"><input type="checkbox" checked={design.style.pub_text_mode==="scientific"} onChange={e=>style("pub_text_mode",e.target.checked?"scientific":undefined)}/> Scientific text in typed labels</label>
          {design.style.pub_text_mode==="scientific"&&<SymbolBar last={lastInput.last}/>}
          <LayoutFields style={design.style} set={setStyle} area={area}/>
          {valid&&preview.checks&&<Preflight checks={preview.checks}/>}
          {valid&&<PreviewChecks report={preview.advisory}/>}</div></div></div></div>}
    </section>
    {saved&&<section className="card"><div className="card-head"><h2>Saved publication project</h2><span className="tag">{saved.name}</span></div>
      <p className="hint">Exports below use the frozen saved design, not unsaved draft changes.</p>
      {saved.stale_run_ids.length>0&&<p className="warning">{saved.stale_run_ids.length} historical source revisions. Original observations remain pinned.</p>}
      <div className="saved-figure-preview"><img alt="Saved multi-panel figure" src={"/api/figure-compositions/"+saved.id+"/export?fmt=png&dpi=300&inline=true"}/></div>
      <details><summary>Scientific provenance and limitations</summary>{saved.provenance.panels.map((p,i)=><div key={p.panel}>
        <h4>({p.panel}) {kinds[p.kind]}</h4><p className="hint">{p.run_ids.length} source fits · {p.session_ids.length} advanced sessions · {p.measurement_analysis_ids?.length||0} specimen analyses</p>
        {p.limitations?.map(v=><p key={v} className="hint">{v}</p>)}
        <UnqualifiedNote show={Boolean(p.eligibility?.unqualified?.length||unqualifiedRuns(saved.design.panels[i]?.kinetic_report).length)}/>
        {p.eligibility?.excluded.map(v=><p className="warning" key={v.run_id+v.reason}>Excluded: {v.temperature_c} °C · {v.reason} · {v.run_id}</p>)}
        {p.eligibility?.warnings.map(v=><p className="warning" key={v.run_id+v.reason}>Review: {v.temperature_c} °C · {v.reason} · {v.run_id}</p>)}
      </div>)}</details>
      <fieldset disabled={busy} className="composer-fields"><div className="controls">
        <label className="field">Export format<select value={fmt} onChange={e=>setFmt(e.target.value)}><option value="tiff">TIFF</option><option value="pdf">PDF</option>
          <option value="svg">SVG</option><option value="png">PNG</option><option value="jpeg">JPEG</option></select></label>
        <label className="field">Resolution<select value={dpi} onChange={e=>setDpi(Number(e.target.value))}>{[300,600,1200].map(v=><option key={v} value={v} disabled={rasterTooLarge(saved.design.style,fmt,v)}>{v} DPI{rasterTooLarge(saved.design.style,fmt,v)?" (over 40 MP)":""}</option>)}</select></label>
        <button className="primary" disabled={overLimit||(cmyk&&["svg","png"].includes(fmt))} onClick={exportFile}>Export saved figure</button>
        <button className="subtle" onClick={downloadManifest}>Download provenance JSON</button></div></fieldset>
      {!cmyk&&<ExportNotes fmt={fmt} checks={valid&&!dirty?preview.checks:undefined} outlines={Boolean(saved.design.style.pub_svg_outlines)}/>}
      {savedNotices?.id===saved.id&&savedNotices.notices.map(n=><p className="fs-gap" role="status" key={n}>⚠ {n}</p>)}
      {overLimit&&<p className="warning">The saved dimensions exceed 40 megapixels at this resolution. Choose a lower DPI or RGB vector output.</p>}
      {cmyk&&<p className="hint">CMYK uses TIFF/JPEG/PDF only. The preview is RGB; CMYK PDF is rasterized.</p>}
      <p className="hint">Large raster exports are limited to 40 megapixels. Increase resolution only when dimensions permit it.</p>
    </section>}
  </div>;
}
