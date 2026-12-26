import {ExploratoryChoice,UnqualifiedNote,unqualifiedReason,unqualifiedRuns} from "./Qualification";
import {REASONS} from "./relaxationSeries";
import {useTimeAxis} from "./useTimeAxis";
import {clickedRow} from "./relaxationPick";
import {SendPlot, type Transfer} from "./figureTransfer";
import {useStudioTransfer} from "./studioTransfer";
import {trimRegion} from "./trimRegion";
import { ProvenanceNotice, type Provenance } from "./ProvenanceNotice";
import { useEffect, useMemo, useRef, useState } from "react";
import Plot from "react-plotly.js";
import type { Data, Layout, PlotRelayoutEvent } from "plotly.js";
import SampleProfile from "./SampleProfile";
import type {WorkbookTechnique} from "./ThermalPlot";
import StudioAdvanced from "./StudioAdvanced";
import RelaxationImport from "./RelaxationImport";
import NewMeasurement from "./NewMeasurement";
import MeasurementList from "./MeasurementList";
import SavedRelaxationCurve from "./SavedRelaxationCurve";
import RelaxationFitOverlay from "./RelaxationFitOverlay";
import RelaxationKinetics from "./RelaxationKinetics";
import RelaxationSpecimenLink from "./RelaxationSpecimenLink";
import SampleNotes from "./SampleNotes";
import BackupRestore from "./BackupRestore";
import MaterialExplorer, { type ResearchContext } from "./MaterialExplorer";
import FormulationEditor, { type BatchRef } from "./FormulationEditor";
import FitReliability from "./FitReliability";
import AdvancedRelaxation from "./AdvancedRelaxation";
import FtirWorkspace from "./FtirWorkspace";
import TgaWorkspace from "./TgaWorkspace";
import FigureComposer from "./FigureComposer";
import MaterialMatrix from "./MaterialMatrix";
import DmaComparison from "./DmaComparison";
import NetworkDensity from "./NetworkDensity";
import Actuation from "./Actuation";
import KineticPrediction from "./KineticPrediction";
import MaxwellTvCalculator from "./MaxwellTvCalculator";
import KineticWindows from "./KineticWindows";
import ParameterTrends from "./ParameterTrends";
import RelaxationCrossings from "./RelaxationCrossings";
import ObservedKinetics from "./ObservedKinetics";
import NumericWorkspace from "./NumericWorkspace";
import SaveScopes from "./SaveScopes";
import StatusLabel from "./StatusLabel";
import {WorkbookReturns} from "./workbookReturns";
import {TECHNIQUES,type OlderViewer,type Technique,type WorkbookTool} from "./techniques";
import {APP_VERSION,sourceText} from "./buildInfo";
import { api, apiBlob, errorMessage } from "./api";
import { curveDisplayData, curveDisplayFromSettings, type CurveDisplay } from "./comparisonCurveDisplay";

type Item = { id: string; name: string };
type SavedComparison = Item & { mode: string };
type Experiment = { id: string; original_filename: string; metadata?: {
  curve_quality?: {source_curve_id: string;temperature_c:number;warnings:string[]}[];
  import_warnings?: string[]; import_requires_review?: boolean; }; provenance?: Provenance; };
type CurveSummary = { id: string; temperature_c: number; source_curve_id: string };
type Curve = { curve_id: string; source_curve_id: string; temperature_c: number; time_s: number[];
  modulus_mpa: number[]; mask: boolean[]; active_revision_id: string; can_undo: boolean; can_redo: boolean };
type Run = { id: string; curve_id: string; revision_id: string; project_name: string; sample_name: string; sample_id: string;
  temperature_c: number; original_filename: string; source_curve_id: string; model: string; tau_definition: string; is_current: boolean;
  results: { tau_s?: number; r2?: number; beta?: number; flags?: string[]; flag_codes?: string[] } };
type Eligibility = { unqualified?: {run_id:string}[]; included_run_ids: string[]; excluded: {run_id:string;temperature_c:number;reason:string}[];
  warnings:{run_id:string;temperature_c:number;reason:string}[] };
function EligibilityNotes({data}:{data:Eligibility|null|undefined}) {
  if(!data) return null;
  return <div className="hint"><UnqualifiedNote show={Boolean(data.unqualified?.length)}/><p className={data.included_run_ids.length ? undefined : "warning"}>{data.included_run_ids.length ? `${data.included_run_ids.length} eligible observations.` : "No eligible observations remain. Review the exclusion reasons below."}</p>
    {data.excluded.map(r=><p className="warning" key={r.run_id}>Excluded: {r.temperature_c} °C · {REASONS[r.reason]??r.reason} · {r.run_id}</p>)}
    {data.warnings.map(r=><p className="warning" key={r.run_id+":"+r.reason}>{r.reason === "legacy_flag_conflict" ? "Conflicting legacy/structured tau flags; conservatively excluded" : r.reason === "legacy_tau_eligibility_unverified" ? "Unverified legacy eligibility" : REASONS[r.reason]??r.reason}: {r.temperature_c} °C · {r.run_id}</p>)}
  </div>;
}
type Preset = { id: string; name: string; settings: Record<string, unknown> };
type Tab = "Mechanical Studio" | "Quick Analysis" | "Library" | "Sample Profile" | "Notes" | "Preparation" | "Analysis" | "Reliability" | "Advanced Relaxation" | "FTIR" | "TGA" | "Comparison" | "Material Matrix" | "Network Density" | "LCE Actuation" | "Figure Studio" | "Multi-panel Studio" | "Synthesis formulation" | "New Measurement" | "Relaxation Kinetics" | "Numeric Data" | "Sample Numeric Data";
type Mode = "Quick Analysis" | "Research Workspace" | "Figure Studio";
type ToolLink = {tab:Tab; label:string; description?:string};
const quickTools:ToolLink[] = [
  {tab:"Mechanical Studio",label:"DMA & Tensile",description:"Analyze temperature ramps and tensile specimens, compare replicates and export publication figures"},
  {tab:"Numeric Data",label:"Workbook",description:"Paste from Excel or Origin, open CSV / XLSX, edit and plot right away"},
];
// Not in any menu. The Workbook links to them for what it cannot open yet.
const olderViewers:ToolLink[] = [
  {tab:"FTIR",label:"Older FTIR viewer"},
  {tab:"TGA",label:"Older TGA viewer"},
];
const researchTools:ToolLink[] = [
  {tab:"Library",label:"Overview"},
  {tab:"Sample Numeric Data",label:"Workbook"},
  {tab:"Sample Profile",label:"DMA · DSC · Rheology · Tensile"},
  {tab:"LCE Actuation",label:"LCE Actuation",description:"Thermomechanical length cycles"},
  {tab:"Preparation",label:"Stress relaxation"},
  {tab:"Comparison",label:"Compare"},
];
const advancedTools:ToolLink[] = [
  {tab:"Notes",label:"Notes"},
  {tab:"Reliability",label:"Reliability"},
  {tab:"Advanced Relaxation",label:"Advanced Relaxation"},
  {tab:"Network Density",label:"Network Density"},
  {tab:"Material Matrix",label:"Material Matrix"},
];
const figureTools:ToolLink[] = [
  {tab:"Multi-panel Studio",label:"Figure Composer"},
  {tab:"Figure Studio",label:"Legacy publication figures"},
];
const modes:Mode[]=["Quick Analysis","Research Workspace","Figure Studio"];
const entry:Record<Mode,Tab>={"Quick Analysis":"Quick Analysis","Research Workspace":"Library","Figure Studio":"Multi-panel Studio"};
const modeOf=(t:Tab):Mode=>t==="Quick Analysis"||[...quickTools,...olderViewers].some(x=>x.tab===t)?"Quick Analysis":
  figureTools.some(x=>x.tab===t)?"Figure Studio":"Research Workspace";
// CL-68: Prepare Data, Fit & Overlay and Kinetics are three views of one Stress Relaxation Analysis workspace.
const relaxationViews:{tab:Tab;label:string}[]=[{tab:"Preparation",label:"1 · Prepare Data"},{tab:"Analysis",label:"2 · Fit & Overlay"},{tab:"Relaxation Kinetics",label:"3 · Kinetics"}];
const isWorkbook=(t:Tab)=>t==="Numeric Data"||t==="Sample Numeric Data";
const isRelaxation=(t:Tab)=>relaxationViews.some(v=>v.tab===t);
const pageLabel=(t:Tab)=>isRelaxation(t)?"Stress Relaxation Analysis":t==="New Measurement"?"New measurement":[...quickTools,...olderViewers,...researchTools,...advancedTools,...figureTools].find(x=>x.tab===t)?.label??t;
/** Run/curve context is meaningful only on the two individual relaxation pages. */
const usesCurveSelectors=(t:Tab)=>isRelaxation(t);
const initialStyle: Record<string, unknown> = {
  pub_preset: "ACS/RSC Single-Column (85 x 75 mm)", pub_w: 8.5, pub_h: 7.5,
  pub_relfont_family: "Arial", pub_rel_lbl_sz: 12, pub_rel_num_sz: 10,
  pub_rel_lw: 1.5, pub_rel_ms: 4, pub_xscale: "Log", pub_yscale: "Linear",
  pub_colorspace: "RGB", pub_relleg: true,
  // These are the exact persisted widget keys of v1 Publication Figures 3/4.
  eyr_lw: 1.5, eyr_ms: 6, eyr_ff: "Arial", eyr_lsz: 12,
  eyr_lwt: "normal", eyr_lst: "normal", eyr_nf: "Same as Label",
  eyr_nsz: 10, eyr_nwt: "normal", eyr_nst: "normal", eyr_mir: false,
  eyr_clim: false, eyr_leg: true, eyr_legpos: "Best (Auto)",
  eyr_legfont: 8, eyr_legncol: 1, eyr_legbox: false,
  vh_lw: 1.5, vh_ms: 6, vh_ff: "Arial", vh_lsz: 12,
  vh_lwt: "normal", vh_lst: "normal", vh_nf: "Same as Label",
  vh_nsz: 10, vh_nwt: "normal", vh_nst: "normal", vh_mir: false,
  vh_clim: false, vh_leg: true, vh_legpos: "Best (Auto)",
  vh_legfont: 8, vh_legncol: 1, vh_legbox: false, vh_yscale: "Linear",
  pl_3: "c", plx_3: -0.12, ply_3: 1.02,
  pl_4: "d", plx_4: -0.12, ply_4: 1.02
};
// CHP-ASSEMBLY-01: the Structural Alpha shows only what its server profile serves (see api.py ALPHA_ROUTES).
const alphaQuick:Tab[]=["Numeric Data"],alphaResearch:Tab[]=["Library","Sample Numeric Data"];
export default function App({alpha=false}:{alpha?:boolean}) {
  const shownQuick=alpha?quickTools.filter(t=>alphaQuick.includes(t.tab)):quickTools;
  const shownResearch=alpha?researchTools.filter(t=>alphaResearch.includes(t.tab)):researchTools;
  const shownModes=alpha?modes.filter(m=>m!=="Figure Studio"):modes;
  const [tab, setTab] = useState<Tab>("Quick Analysis");
  const [revision,setRevision]=useState<{id:string;technique:WorkbookTechnique}>();
  const [explorerOpen,setExplorerOpen]=useState(()=>typeof window==="undefined"||window.innerWidth>=1100);
  const mode=modeOf(tab);
  const [incoming,setIncoming]=useState<Transfer|null>(null);
  const [figureSource,setFigureSource]=useState<Tab|null>(null);
  const studioOpen=tab==="Multi-panel Studio";
  const [composerVisited,setComposerVisited]=useState(false);
  // The last workbook and the DMA & Tensile Studio stay open, hidden, while another page is shown. Their settings are kept.
  const [keptWorkbook,setKeptWorkbook]=useState<Tab|null>(null);
  const workbookTab=alpha ? tab : keptWorkbook;
  const [workbookReturns,setWorkbookReturns]=useState(0);
  const [request,setRequest]=useState<WorkbookTool|null>(null);
  const [revisionOpened,setRevisionOpened]=useState(0);
  const [mechanicalPage,setMechanicalPage]=useState<string|null>(null);
  function sendPlot(plot:Transfer){
    setIncoming(plot);
    setFigureSource(tab);
    openTab("Multi-panel Studio");
    window.scrollTo(0,0);
  }
  // Plots sent by the embedded DMA & Tensile Studio, from its Figure tab or its Tensile methods tab.
  const mechanicalFrame=useRef<HTMLIFrameElement>(null);
  useStudioTransfer(mechanicalFrame, alpha?null:sendPlot);
  const [formulationBatch,setFormulationBatch]=useState<BatchRef|null>(null);
  const [formulationDirty,setFormulationDirty]=useState(false);
  // Unsaved formulation edits are never discarded silently by in-app navigation (CL-60).
  const leaveFormulationOk=()=>!formulationDirty||window.confirm("Discard unsaved formulation changes?");
  function openTab(next:Tab){
    if(tab==="Synthesis formulation"&&next!==tab&&!leaveFormulationOk())return;
    if(next==="Multi-panel Studio")setComposerVisited(true);
    // Fits saved in a workbook since the last visit are offered as figure sources.
    if(!alpha&&modeOf(next)==="Figure Studio"&&next!==tab)refreshRuns().catch(e=>setError(errorMessage(e)));
    if(next==="Mechanical Studio")setMechanicalPage(p=>p??"");
    if(isWorkbook(next)){
      setKeptWorkbook(next);
      if(next===keptWorkbook&&next!==tab){
        setWorkbookReturns(n=>n+1);
        requestAnimationFrame(()=>window.dispatchEvent(new Event("resize"))); // plots drawn while hidden take their size again
      }
    }
    setTab(next);setError("");if(isRelaxation(next))setLastRelaxationView(next);
    if(modeOf(next)==="Research Workspace"&&!sampleId) setExplorerOpen(true);
  }
  // The chosen card is removed with its page. Keyboard and screen-reader users continue at the title of the new page.
  const title=useRef<HTMLHeadingElement>(null);
  const showTitle=()=>requestAnimationFrame(()=>title.current?.focus());
  function openWorkbook(tool:WorkbookTool,page:"Numeric Data"|"Sample Numeric Data"="Numeric Data"){setRequest(tool);openTab(page);showTitle();}
  const openOlder=(viewer:OlderViewer)=>{openTab(viewer);showTitle();};
  function openTechnique(to:Technique["open"]){
    if("workbook" in to){openWorkbook(to.workbook);return;}
    // The address only names the tab to show. The open studio project is not touched.
    if(mechanicalPage===null)setMechanicalPage("#"+to.mechanical);
    else{const at=mechanicalFrame.current?.contentWindow?.location;at?.replace(at.pathname+"#"+to.mechanical);}
    openTab("Mechanical Studio");showTitle();
  }
  const [projects, setProjects] = useState<Item[]>([]);
  const [projectId, setProjectId] = useState("");
  const [samples, setSamples] = useState<Item[]>([]);
  const [sampleId, setSampleId] = useState("");
  const [researchContext, setResearchContext] = useState<ResearchContext>(null);
  // CL-67: a measurement chosen in the Overview list or created by New measurement opens here.
  const [profileTarget, setProfileTarget] = useState<{specimenId:string;measurementId:string;nonce:number}|null>(null);
  const [listRefresh, setListRefresh] = useState(0);
  function openMeasurement(specimenId:string, measurementId:string){
    setProfileTarget({specimenId,measurementId,nonce:Date.now()});setListRefresh(n=>n+1);openTab("Sample Profile");
  }
  function openRelaxation(id:string){setExperimentId(id);openTab("Preparation");}
  const [lastRelaxationView,setLastRelaxationView]=useState<Tab>("Preparation");
  const [kineticsPreset,setKineticsPreset]=useState<string[]>([]);
  const pendingFit=useRef<any>(null);
  const [experiments, setExperiments] = useState<Experiment[]>([]);
  const [experimentRefresh, setExperimentRefresh] = useState(0);
  const [experimentId, setExperimentId] = useState("");
  const [curves, setCurves] = useState<CurveSummary[]>([]);
  const [curveId, setCurveId] = useState("");
  const [curve, setCurve] = useState<Curve | null>(null);
  const [runs, setRuns] = useState<Run[]>([]);
  const [presets, setPresets] = useState<Preset[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [trimMode, setTrimMode] = useState("keep");
  const [start, setStart] = useState(0);
  const [end, setEnd] = useState(100);
  const [clickAnchor, setClickAnchor] = useState<number | null>(null);
  const [normalized, setNormalized] = useState(false);
  const clock=useTimeAxis();
  const [timeLog, setTimeLog] = useState(true);
  const [model, setModel] = useState("Single_KWW");
  const [component, setComponent] = useState("characteristic");
  const [plateau, setPlateau] = useState("Zero");
  const [fixedPlateau, setFixedPlateau] = useState(0);
  const [fit, setFit] = useState<any>(null);
  const [reliabilityRun, setReliabilityRun] = useState("");
  const [batchFits, setBatchFits] = useState<{curve: CurveSummary; id?: string; error?: string}[]>([]);
  const [selectedRuns, setSelectedRuns] = useState<string[]>([]);
  const [compareMode, setCompareMode] = useState("kinetics");
  const [comparisonTechnique,setComparisonTechnique]=useState("relaxation");
  const [curveDisplay, setCurveDisplay] = useState<CurveDisplay>("absolute_mpa");
  const [figureKind, setFigureKind] = useState("curves");
  const [kineticModel, setKineticModel] = useState("Arrhenius");
  const [arrheniusPolicy, setArrheniusPolicy] = useState("equal_temperature_mean_ln_tau_v1");
  const [fitWindows, setFitWindows] = useState<Record<string, [number, number]>>({});
  const [savedComparisons, setSavedComparisons] = useState<SavedComparison[]>([]);
  const [ruleNotes,setRuleNotes]=useState<{id:string;notes:string[]}|null>(null);
  const [selectionOnly,setSelectionOnly] = useState(false);
  const [regressionSource,setRegressionSource]=useState<{key:string;comparison_id?:string;source_figure_id?:string}|null>(null);
  const [activeComparisonId, setActiveComparisonId] = useState("");
  const [savedFigures, setSavedFigures] = useState<Item[]>([]);
  const [temperature, setTemperature] = useState(100);
  const [showExcluded, setShowExcluded] = useState(false);
  const [comparison, setComparison] = useState<any>(null);
  const [style, setStyle] = useState<Record<string, unknown>>({ ...initialStyle });
  const [activeFigureId, setActiveFigureId] = useState("");
  const [draftFigure, setDraftFigure] = useState<{url:string; key:string; eligibility:Eligibility|null} | null>(null);
  const [savedEligibility, setSavedEligibility] = useState<Eligibility|null>(null);
  const [exportFormat, setExportFormat] = useState("tiff");
  const [exportDpi, setExportDpi] = useState(1200);

  useEffect(()=>()=>{
    if (draftFigure) URL.revokeObjectURL(draftFigure.url);
  },[draftFigure]);

  const refreshProjects = () => api<Item[]>("/projects").then(setProjects);
  const refreshRuns = () => api<Run[]>("/analyses").then(setRuns);
  const refreshPresets = () => api<Preset[]>("/figures/presets").then(setPresets);
  const refreshComparisons = () => api<SavedComparison[]>("/comparisons").then(setSavedComparisons);
  const refreshFigures = () => api<Item[]>("/figures").then(setSavedFigures);
  useEffect(() => { Promise.all(alpha?[refreshProjects()]:[refreshProjects(), refreshRuns(), refreshPresets(), refreshComparisons(), refreshFigures()]).catch(e => setError(errorMessage(e))); }, []);
  useEffect(() => {
    setSamples([]); setSampleId("");
    if (projectId) api<Item[]>("/projects/" + projectId + "/samples").then(setSamples).catch(e => setError(errorMessage(e)));
  }, [projectId]);
  useEffect(() => {
    setExperiments([]); setExperimentId("");
  }, [sampleId]);
  useEffect(() => {
    if (!sampleId || alpha) return;
    let current = true;
    api<Experiment[]>("/samples/" + sampleId + "/experiments").then(items=>{
      if (current) setExperiments(items);
    }).catch(e=>{ if (current) setError(errorMessage(e)); });
    return ()=>{ current = false; };
  }, [sampleId, experimentRefresh]);
  useEffect(() => {
    setCurves([]); setCurveId(""); setBatchFits([]);
    if (!experimentId) return;
    let current = true;
    api<CurveSummary[]>("/experiments/" + experimentId + "/curves").then(items=>{
      if (current) setCurves(items);
    }).catch(e=>{ if (current) setError(errorMessage(e)); });
    return ()=>{ current = false; };
  }, [experimentId]);
  useEffect(() => {
    setCurve(null); setFit(null); setClickAnchor(null);
    if (!curveId) return;
    let current = true;
    api<Curve>("/curves/" + curveId).then(data=>{
      if (current) { loadCurve(data); setTimeLog(!data.time_s.includes(0));
        if (pendingFit.current?.curve_id===curveId) { setFit(pendingFit.current); pendingFit.current=null; } }
    }).catch(e=>{ if (current) setError(errorMessage(e)); });
    return ()=>{ current = false; };
  }, [curveId]);

  function loadCurve(c: Curve) {
    setCurve(c);
    const [low, high] = c.time_s.reduce(
      ([min, max], time)=>[Math.min(min,time),Math.max(max,time)], [Infinity,-Infinity]);
    setStart(low);
    setEnd(high);
    setClickAnchor(null);
  }
  async function run(task: () => Promise<void>) {
    setError(""); setBusy(true);
    try { await task(); } catch(e) { setError(errorMessage(e)); }
    finally { setBusy(false); }
  }
  async function addProject() {
    const name = window.prompt("Project name"); if (!name?.trim()) return;
    await run(async () => {
      const added = await api<{id:string}>("/projects", "POST", {name});
      await refreshProjects(); setProjectId(added.id);
    });
  }
  async function addSample() {
    if (!projectId) return;
    const name = window.prompt("Sample name"); if (!name?.trim()) return;
    await run(async () => {
      const added = await api<{id:string}>("/projects/" + projectId + "/samples", "POST", {name});
      setSamples(await api<Item[]>("/projects/" + projectId + "/samples")); setSampleId(added.id);
    });
  }
  function graph(data: any[], xLabel: string, yLabel: string, xScale = "linear", yScale = "linear",
                 onSelect?: (event:any) => void, onClick?: (event:any) => void,
                 shapes?: Layout["shapes"], onRelayout?: (event:PlotRelayoutEvent)=>void) {
    return <Plot key={onSelect ? curveId+":"+xScale+":"+clock.unit : undefined} data={data as any} layout={{
      autosize: true, height: 395, paper_bgcolor: "#fff", plot_bgcolor: "#fff",
      font: {family: "Arial, sans-serif", color: "#1e293b", size: 12},
      xaxis: {title: {text: xLabel}, type: xScale as any, gridcolor: "#e8eef5"},
      yaxis: {title: {text: yLabel}, type: yScale as any, gridcolor: "#e8eef5"},
      margin: {l: 76, r: 24, t: 25, b: 64}, dragmode: onSelect?"select":"zoom",
      selectdirection: "h", shapes, uirevision:onSelect?curveId+":"+xScale+":"+clock.unit:undefined,
      legend: {orientation:"h", y:1.18, x:0}
    }} config={{responsive:true, displaylogo:false, scrollZoom:true}}
    style={{width:"100%"}} useResizeHandler onSelected={onSelect} onClick={onClick} onRelayout={onRelayout}/>;
  }
  const {trimShapes, trimHandles} = trimRegion(clock.display(start), clock.display(end), timeLog, trimMode);
  function moveTrimHandle(event: PlotRelayoutEvent) {
    const changes = event as Record<string, unknown>;
    trimHandles.forEach((boundary,index)=>{
      if (!boundary) return;
      const coordinate = changes[`shapes[${index}].x0`] ?? changes[`shapes[${index}].x1`];
      if (typeof coordinate !== "number" || !Number.isFinite(coordinate)) return;
      const time=clock.seconds(coordinate,curve?.time_s);
      setClickAnchor(null);
      if (boundary==="start") setStart(Math.min(end,Math.max(0,time)));
      else setEnd(Math.max(start,time));
    });
  }
  function selectedInterval(event:any) {
    let xs: number[] = event?.range?.x || [];
    if (xs.length < 2 && event?.points?.length) xs = event.points.map((p:any) => Number(p.x));
    if (xs.length >= 2) {setStart(clock.seconds(Math.min(...xs),curve?.time_s)); setEnd(clock.seconds(Math.max(...xs),curve?.time_s)); setClickAnchor(null);}
  }
  function pointClicked(event:any) {
    const row = clickedRow(event);
    // Keep Plotly's measured vertex for events without live axis geometry.
    const x = row==null ? clock.seconds(event?.points?.[0]?.x,curve?.time_s) : curve?.time_s[row-1];
    if (typeof x!=="number" || !Number.isFinite(x)) return;
    if (clickAnchor === null) {setClickAnchor(x); setStart(x); setEnd(x);}
    else {setStart(Math.min(clickAnchor, x)); setEnd(Math.max(clickAnchor, x)); setClickAnchor(null);}
  }
  const displayed = useMemo(() => {
    if (!curve) return [];
    const refIndex = curve.mask.findIndex(Boolean);
    const ref = curve.modulus_mpa[Math.max(0,refIndex)] || 1;
    const data = curve.modulus_mpa.map(v => normalized ? v / ref : v);
    const ids = curve.time_s.map((_,i)=>i+1);
    return [
      {x:clock.values(curve.time_s), y:data, customdata:ids, type:"scattergl", mode:"lines", name:"Original", line:{color:"#cbd5e1",width:1}},
      {x:clock.values(curve.time_s), customdata:ids, y:data.map((v,i) => curve.mask[i] ? v : null),
        type:"scattergl", mode:"lines+markers", name:"Included", line:{color:"#2563eb",width:2}, marker:{size:3}},
      {x:clock.values(curve.time_s.filter((_,i)=>!curve.mask[i])), customdata:ids.filter((_,i)=>!curve.mask[i]),
        y:data.filter((_,i)=>!curve.mask[i]), type:"scattergl", mode:"markers",
        name:"Excluded", marker:{color:"#da713f",size:6}}
    ];
  }, [curve,normalized,clock.unit]);

  async function editCurve(mode: "region"|"undo"|"redo") {
    if (!curveId) return;
    await run(async () => {
      const data:any = await api("/curves/" + curveId + "/" + mode, "POST",
        mode === "region" ? {mode:trimMode,start_s:start,end_s:end} : undefined);
      loadCurve(mode === "region" ? data.curve : data);
      setBatchFits([]);
      setFit(null);
      setComparison(null);
      await refreshRuns();
    });
  }
  async function suggestTrim() {
    if (!curveId) return;
    await run(async () => {
      const proposal = await api<{start_s:number,end_s:number}>("/curves/" + curveId + "/suggest-trim");
      setStart(proposal.start_s); setEnd(proposal.end_s); setTrimMode("keep");
    });
  }
  const fitSettings = {model,plateau_mode:plateau,fixed_plateau_mpa:fixedPlateau,component};
  const [exploratory,setExploratory]=useState<string[]>([]);
  const regressionKey=(ids:string[],settings:any)=>JSON.stringify([ids,settings.kinetic_model??"Arrhenius",
    settings.windows??{},settings.arrhenius_policy??"equal_temperature_mean_ln_tau_v1",settings.exploratory_run_ids??[]]);
  const exploratoryIds=exploratory.filter(id=>selectedRuns.includes(id));
  const currentRegression=regressionKey(selectedRuns,{kinetic_model:kineticModel,windows:fitWindows,arrhenius_policy:arrheniusPolicy,exploratory_run_ids:exploratoryIds});
  const comparisonKey = JSON.stringify([selectedRuns,compareMode,temperature,kineticModel,fitWindows,arrheniusPolicy,exploratoryIds]);
  const [shownComparisonKey, setShownComparisonKey] = useState("");
  const comparisonIsCurrent = Boolean(comparison && shownComparisonKey===comparisonKey);

  async function fitExperiment(selected:CurveSummary[]=curves) {
    setBatchFits([]);
    await run(async ()=>{
      for (const item of selected) {
        try {
          const result = await api<{run_id:string}>("/curves/"+item.id+"/fit","POST",fitSettings);
          setBatchFits(previous=>[...previous,{curve:item,id:result.run_id}]);
        } catch (error) {
          setBatchFits(previous=>[...previous,{curve:item,error:errorMessage(error)}]);
        }
      }
      await refreshRuns();
    });
  }
  async function fitCurve() {
    if (!curveId) return;
    await run(async () => {
      const result = await api<any>("/curves/" + curveId + "/fit", "POST",
        fitSettings);
      setFit(result); await refreshRuns();
    });
  }
  async function doComparison() {
    if (selectedRuns.length < 2) return;
    await run(async () => {
      setComparison(await api("/compare","POST",
        {run_ids:selectedRuns, mode:compareMode, capture:compareMode==="kinetics", temperature_c:temperature, kinetic_model:kineticModel, windows:fitWindows, arrhenius_policy:arrheniusPolicy, exploratory_run_ids:exploratoryIds}));
      setActiveComparisonId("");
      setRegressionSource(null);
      setShownComparisonKey(comparisonKey);
      setSelectionOnly(false);
    });
  }
  async function saveComparison() {
    if (!comparisonIsCurrent) return;
    const name=window.prompt("Name this comparison","Cross-sample comparison"); if(!name?.trim()) return;
    await run(async () => {const saved = await api<{id:string}>("/comparisons","POST",
      {name,run_ids:selectedRuns,mode:compareMode,pin_kinetics:compareMode==="kinetics",
        ...(compareMode==="kinetics"?(activeComparisonId?{source_comparison_id:activeComparisonId}:{preview_id:comparison.preview_id}):{}),
        settings:{temperature_c:temperature,kinetic_model:kineticModel,windows:fitWindows,arrhenius_policy:arrheniusPolicy,exploratory_run_ids:exploratoryIds,
        ...(compareMode==="curves"?{curve_display:curveDisplay}:{})}});
      setSelectionOnly(false);
      setActiveComparisonId(saved.id);
      if(compareMode==="kinetics") setRegressionSource({key:currentRegression,comparison_id:saved.id});
      await refreshComparisons();});
  }
  async function downloadComparisonPlot(id: string, kind: "points" | "kinetics") {
    await run(async () => {
      const blob = await apiBlob("/comparisons/" + encodeURIComponent(id) + "/" + kind + ".csv");
      const url = URL.createObjectURL(blob);
      try {
        const link = document.createElement("a");
        link.href = url;
        link.download = kind==="points" ? "vitrifit-comparison-points.csv" : "vitrifit-kinetics-plot.csv";
        document.body.appendChild(link);
        try { link.click(); } finally { link.remove(); }
      } finally {
        // Allow the browser to begin the download before releasing its URL.
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      }
    });
  }
  async function savePreset() {
    const name=window.prompt("Name this figure style","ACS/RSC style"); if(!name?.trim()) return;
    await run(async () => {await api("/figures/presets","POST",{name,settings:style}); await refreshPresets();});
  }
  const boundSource=figureKind==="kinetics" && regressionSource?.key===currentRegression ? regressionSource : null;
  const figureSettings = {
    run_ids:selectedRuns,
    composition:{plot_type:figureKind,kinetic_model:kineticModel,
      comparison_id:boundSource?.comparison_id,source_figure_id:boundSource?.source_figure_id,
      temperature_c:temperature,windows:fitWindows,arrhenius_policy:arrheniusPolicy,exploratory_run_ids:exploratoryIds},
    overrides:style,
  };
  const figureKey = JSON.stringify(figureSettings);

  async function previewFigure() {
    await run(async()=>{
      const eligibility = await api<Eligibility|null>("/figures/eligibility","POST",figureSettings);
      const blob = await apiBlob("/figures/preview","POST",figureSettings);
      setDraftFigure({url:URL.createObjectURL(blob),key:figureKey,eligibility});
    });
  }

  async function saveFigure() {
    if (!selectedRuns.length) return;
    const name = window.prompt("Name this figure project","Publication figure");
    if (!name?.trim()) return;
    await run(async()=>{
      const created = await api<{id:string}>("/figures","POST",{name,...figureSettings});
      setDraftFigure(null);
      setActiveFigureId(created.id);
      if(figureKind==="kinetics") setRegressionSource({key:currentRegression,source_figure_id:created.id});
      setSavedEligibility(await api<Eligibility|null>("/figures/"+created.id+"/eligibility"));
      await refreshFigures();
    });
  }
  async function reopenComparison(id:string) {
    if (!id) return;
    await run(async () => {
      const saved:any = await api("/comparisons/" + id);
      setActiveComparisonId(id);
      setRuleNotes({id,notes:saved.rule_notes??[]});
      setSelectedRuns(saved.run_ids); setCompareMode(saved.mode);
      setCurveDisplay(curveDisplayFromSettings(saved.settings.curve_display));
      setTemperature(Number(saved.settings.temperature_c ?? 100));
      setKineticModel(saved.settings.kinetic_model || "Arrhenius");
      setFitWindows(saved.settings.windows || {});
      const policy = saved.settings.arrhenius_policy || "equal_temperature_mean_ln_tau_v1";
      setArrheniusPolicy(policy);
      setComparison(null);
      const report=saved.settings.workbook_report ?? saved.settings.project_report;
      const chosen:string[]=report?unqualifiedRuns(report):saved.settings.exploratory_run_ids??[];
      setExploratory(chosen);
      setShownComparisonKey(JSON.stringify([
        saved.run_ids,saved.mode,Number(saved.settings.temperature_c ?? 100),
        saved.settings.kinetic_model || "Arrhenius",saved.settings.windows || {},policy,chosen,
      ]));
      const historical=saved.mode==="kinetics" && !report;
      setSelectionOnly(historical);
      setRegressionSource(report ? {key:regressionKey(saved.run_ids,{...saved.settings,exploratory_run_ids:chosen}),comparison_id:id} : null);
      // A historical recipe contains no fitted regression to display.
      if(historical) {
        if(figureKind==="kinetics"&&tab==="Figure Studio")
          throw new Error("This selection has no saved regression. Calculate and save it in Comparison first.");
        return;
      }
      if(saved.settings.project_report && saved.run_ids.some((key:string)=>!runs.some(r=>r.id===key && r.is_current)))
        throw new Error("A saved fit is stale or unavailable. Restore its revision to reopen this regression.");
      setComparison(report ?? await api("/compare","POST",{
        run_ids:saved.run_ids,mode:saved.mode,temperature_c:saved.settings.temperature_c,
        kinetic_model:saved.settings.kinetic_model || "Arrhenius",
        windows:saved.settings.windows || {}, arrhenius_policy:policy, exploratory_run_ids:chosen
      }));
    });
  }
  async function reopenFigure(id:string) {
    if (!id) return;
    await run(async () => {
      const saved:any = await api("/figures/" + id);
      setSelectedRuns(saved.run_ids);
      const eligibility=await api<Eligibility|null>("/figures/"+id+"/eligibility");
      const chosen:string[]=saved.composition.kinetic_report?unqualifiedRuns(saved.composition.kinetic_report):
        saved.composition.exploratory_run_ids??eligibility?.unqualified?.map(r=>r.run_id)??[];
      setExploratory(chosen);
      setRegressionSource(saved.composition.kinetic_report ?
        {key:regressionKey(saved.run_ids,{...saved.composition,exploratory_run_ids:chosen}),source_figure_id:id} : null);
      setStyle({...initialStyle,...saved.overrides});
      setFigureKind(saved.composition.plot_type || "curves");
      setTemperature(Number(saved.composition.temperature_c ?? 100));
      setKineticModel(saved.composition.kinetic_model || "Arrhenius");
      setFitWindows(saved.composition.windows || {});
      setArrheniusPolicy(saved.composition.arrhenius_policy || "equal_temperature_mean_ln_tau_v1");
      setDraftFigure(null);
      setActiveFigureId(id);
      setSavedEligibility(eligibility);
    });
  }
  async function exportFigure() {
    if (!activeFigureId) return;
    await run(async () => {
      const query = new URLSearchParams({fmt:exportFormat,dpi:String(exportDpi)});
      const response = await fetch("/api/figures/"+activeFigureId+"/export?"+query);
      if(!response.ok) {
        const detail = await response.json();
        throw new Error(detail.detail || "Publication export failed");
      }
      const blob = await response.blob();
      const objectUrl = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = objectUrl;
      link.download = "VitriFit_Figure_"+activeFigureId.slice(0,8)+
                      "."+(exportFormat==="jpeg"?"jpg":exportFormat);
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(()=>URL.revokeObjectURL(objectUrl),1000);
    });
  }
  function exploratoryChoice() {
    return <ExploratoryChoice disabled={busy} chosen={exploratoryIds} onChange={setExploratory}
      items={runs.filter(r=>selectedRuns.includes(r.id)).map(r=>({id:r.id,reason:unqualifiedReason(r.model,r.results),
        label:`${r.sample_name} ${r.temperature_c} °C ${r.model} ${r.id.slice(0,6)}`}))}/>;
  }
  function comparisonGraph() {
    if (!comparisonIsCurrent) return <p className="muted">Select at least two saved analyses and run the comparison.</p>;
    if (comparison.mode==="curves") {
      const colors = ["#2563eb","#b45309","#0f766e","#7c3aed","#be185d","#475569"];
      const traces = comparison.curves.flatMap((row:any,index:number)=>{
        const name = `${row.sample} · ${row.original_filename} · ${row.source_curve_id} · ${row.temperature_c} °C`;
        const color = colors[index % colors.length];
        const shared = {type:"scattergl" as const,legendgroup:row.run_id};
        const values = curveDisplayData(row,curveDisplay);
        const series: Data[] = [{...shared,name:name+" · Retained",x:clock.values(row.time_s),y:values.retained,
          mode:"markers",marker:{color,size:5}}];
        if (row.fit_time_s?.length && values.fit.length===row.fit_time_s.length) series.push({
          ...shared,name:name+" · Fit",x:clock.values(row.fit_time_s),y:values.fit,
          mode:"lines",line:{color,width:2},showlegend:false,
        });
        if (showExcluded&&row.excluded_time_s.length&&values.excluded.length===row.excluded_time_s.length) series.push({
          ...shared,name:name+" · Excluded",x:clock.values(row.excluded_time_s),y:values.excluded,
          mode:"markers",marker:{color,size:6,symbol:"x",opacity:.55},showlegend:false,
        });
        return series;
      });
      const hasZero = comparison.curves.some((row:any)=>row.time_s.includes(0)||
        (showExcluded&&row.excluded_time_s.includes(0)));
      return <>{clock.selector}{graph(traces,clock.label("Instrument time"),curveDisplay==="absolute_mpa"?"Modulus (MPa)":"G/G(ref)",hasZero?"linear":"log")}
        {comparison.curves.filter((row:any)=>row.fit_absolute_status==="available" &&
          row.fit_sampled_points<row.retained_points).map((row:any)=>
          <p className="hint" key={"sampling-"+row.run_id}>{row.sample} · {row.temperature_c} °C: saved fit sampled {row.fit_sampled_points} of {row.retained_points} retained observations. All retained measurements are plotted; predictions exist only at saved fit times, with no added model values.</p>)}
        {curveDisplay==="absolute_mpa"&&comparison.curves.filter((row:any)=>curveDisplayData(row,curveDisplay).absoluteFitUnavailable).map((row:any)=>
          <p className="warning" key={row.run_id}>Absolute fit not shown for {row.sample} · {row.temperature_c} °C: {row.fit_absolute_status||"missing_reference_pin"}. Observations are still displayed.</p>)}</>;
    }
    if (comparison.mode === "fixed_temperature") return <>{clock.selector}{graph([{
      x:comparison.rows.map((r:any)=>r.sample+(r.unqualified_reason?" (unqualified)":"")), y:comparison.rows.map((r:any)=>clock.display(r.tau_s)),
      type:"bar",marker:{color:"#2563eb"}
    }],"Sample",clock.label("Relaxation time τ"),"linear","log")}</>;
    const traces:any[]=[];
    const unqualified=unqualifiedRuns(comparison);
    comparison.samples.forEach((r:any)=>{
      const mark=r.observations.some((o:any)=>unqualified.includes(o.run_id))?" (unqualified)":"";
      const x=r.observations.map((a:any)=>1000/(a.temperature_c+273.15));
      const y=r.observations.map((a:any)=>Math.log(a.tau_s));
      traces.push({x,y,type:"scatter",mode:"markers",name:r.sample+mark});
      if (r.arrhenius_policy==="equal_temperature_mean_ln_tau_v1" && r.temperature_means?.some((m:any)=>m.n_replicates>1)) {
        traces.push({x:r.temperature_means.map((m:any)=>1000/(m.temperature_c+273.15)),
          y:r.temperature_means.map((m:any)=>m.mean_ln_tau),type:"scatter",mode:"markers",
          marker:{symbol:"diamond-open",size:10},name:r.sample+" · mean ln(τ)"});
      }
      if (r.fitted_curve?.x_1000_per_k?.length && r.fitted_curve?.ln_tau?.length) {
        traces.push({x:r.fitted_curve.x_1000_per_k,y:r.fitted_curve.ln_tau,
          type:"scatter",mode:"lines",showlegend:false,name:r.sample+" fit"});
      }
    });
    return graph(traces,"1000/T (K⁻¹)","ln(τ / s)");
  }
  function advancedStyleNumber(key:string,label:string,defaultValue:number,step=0.5) {
    return <label className="field">{label}
      <input type="number" step={step} value={Number(style[key] ?? defaultValue)}
        onChange={e=>setStyle(s=>({...s,[key]:Number(e.target.value)}))}/>
    </label>;
  }
  function advancedStyleSelect(key:string,label:string,values:string[],defaultValue:string) {
    return <label className="field">{label}
      <select aria-label={label} value={String(style[key] ?? defaultValue)}
        onChange={e=>setStyle(s=>({...s,[key]:e.target.value}))}>
        {values.map(v=><option value={v} key={v}>{v}</option>)}
      </select>
    </label>;
  }
  function advancedStyleToggle(key:string,label:string,defaultValue=false) {
    return <label className="figure-check"><input type="checkbox"
      checked={Boolean(style[key] ?? defaultValue)}
      onChange={e=>setStyle(s=>({...s,[key]:e.target.checked}))}/>
      {label}</label>;
  }
  function kineticWindowEditor() {
    return <div className="window-editor">
      <p className="small-heading">Independent temperature windows (°C)</p>
      {Array.from(new Map<string,Run>(runs.filter(r=>selectedRuns.includes(r.id))
          .map(r=>[r.sample_id,r] as [string,Run])).values()).map(r=>{
        const grouped=runs.filter(x=>x.sample_id===r.sample_id&&selectedRuns.includes(x.id));
        const low=Math.min(...grouped.map(x=>x.temperature_c));
        const high=Math.max(...grouped.map(x=>x.temperature_c));
        const bounds=fitWindows[r.sample_id]||[low,high];
        return <div className="window-row" key={r.sample_id}>
          <span>{r.sample_name}</span>
          <input type="number" value={bounds[0]} aria-label={r.sample_name+" minimum"}
            onChange={e=>setFitWindows(s=>({...s,[r.sample_id]:[Number(e.target.value),bounds[1]]}))}/>
          <span>to</span>
          <input type="number" value={bounds[1]} aria-label={r.sample_name+" maximum"}
            onChange={e=>setFitWindows(s=>({...s,[r.sample_id]:[bounds[0],Number(e.target.value)]}))}/>
          <button className="subtle" onClick={()=>setFitWindows(s=>{
            const next={...s};delete next[r.sample_id];return next;
          })}>Reset</button>
        </div>;
      })}
    </div>;
  }
  function numberStyle(key:string,label:string,step=0.5) {
    return <label className="field">{label}<input type="number" step={step} min="0"
      value={Number(style[key]||0)} onChange={e=>setStyle(s=>({...s,[key]:Number(e.target.value)}))}/></label>;
  }

  const navButton=({tab:t,label}:ToolLink)=>{
    const active=t==="Preparation"?isRelaxation(tab):tab===t;
    return <button key={t} className={"studio-tool "+(active?"active":"")}
      onClick={()=>openTab(t==="Preparation"?lastRelaxationView:t)} aria-current={active?"page":undefined}>{label}</button>;
  };
  return <div className="app studio-app" id="vitrifit-studio" data-workspace={mode}>
    <header className="topbar studio-topbar">
      <div className="brand"><span className="brand-icon" aria-hidden="true">V</span>
        <div className="studio-brand-name"><small>VITRIFIT</small><strong>Studio</strong></div></div>
      <nav className="studio-modes" aria-label="Workspace">
        {shownModes.map(m=><button key={m} className={mode===m?"active":""}
          data-workspace-entry={m} aria-current={mode===m?"page":undefined} onClick={()=>openTab(entry[m])}>{m}</button>)}
      </nav>
      <SaveScopes alpha={alpha}/>
    </header>
    <div className={"shell studio-shell "+(mode==="Research Workspace"&&explorerOpen?"with-explorer":"without-explorer")}>
      {mode==="Research Workspace"&&explorerOpen&&<aside className="sidebar studio-explorer" id="data-explorer" aria-label="Data Explorer">
        <p className="section-label">PROJECT EXPLORER</p>
        <label className="field">Project<select aria-label="Project" value={projectId} disabled={busy} onChange={e=>{if(tab==="Synthesis formulation"&&!leaveFormulationOk())return;if(tab==="Synthesis formulation")setTab("Library");setFormulationBatch(null);setProjectId(e.target.value);}}>
          <option value="">Choose project</option>{projects.map(p=><option value={p.id} key={p.id}>{p.name}</option>)}
        </select></label>
        <button className="subtle" disabled={busy} onClick={addProject}>+ Create project</button>
        {alpha?<><label className="field">Sample<select aria-label="Sample" value={sampleId} disabled={busy||!projectId} onChange={e=>setSampleId(e.target.value)}>
          <option value="">Choose sample</option>{samples.map(x=><option value={x.id} key={x.id}>{x.name}</option>)}</select></label>
          <button className="subtle" disabled={busy||!projectId} onClick={addSample}>+ New sample</button></>:
        <MaterialExplorer projectId={projectId} sampleId={sampleId} samplesVersion={samples} onNewSample={busy?undefined:addSample}
          onSelectSample={setSampleId} onContext={setResearchContext} openBatchId={tab==="Synthesis formulation"?formulationBatch?.batch_id:undefined}
          onOpenBatch={b=>{if(tab==="Synthesis formulation"&&b.batch_id!==formulationBatch?.batch_id&&!leaveFormulationOk())return;
            setFormulationBatch(b);openTab("Synthesis formulation");}}/>}
        <p className="sidebar-hint">Original files and saved analyses stay in your local library. Samples are only placed in a batch when you assign them.</p>
        <a className="studio-backup" href="/api/backup" download>Download library backup</a>
        {!alpha&&<p className="sidebar-hint">The backup does not contain .vdma files or unsaved work.</p>}
      </aside>}
      <main className="main studio-main">
        {mode==="Research Workspace"&&<nav className="studio-toolbar" aria-label="Research tools">
          <button className="studio-tool explorer-toggle" aria-expanded={explorerOpen} aria-controls={explorerOpen?"data-explorer":undefined}
            onClick={()=>setExplorerOpen(v=>!v)}>{explorerOpen?"Hide Data Explorer":"Show Data Explorer"}</button>
          {!alpha&&<button className={"studio-tool studio-new-measurement"+(tab==="New Measurement"?" active":"")} aria-current={tab==="New Measurement"?"page":undefined}
            onClick={()=>openTab("New Measurement")}>+ New measurement</button>}
          {shownResearch.map(navButton)}
          {!alpha&&<StudioAdvanced tools={advancedTools} activeTab={tab} onSelect={openTab}/>}
        </nav>}
        {mode==="Figure Studio"&&<nav className="studio-toolbar" aria-label="Figure tools">{figureTools.map(navButton)}</nav>}
        {mode==="Quick Analysis"&&(!alpha||tab!=="Quick Analysis")&&<nav className="studio-toolbar" aria-label="Quick analysis tools">{shownQuick.map(navButton)}</nav>}
        {mode==="Research Workspace"&&<div className="studio-context-line" aria-label="Research context"><p className="studio-breadcrumb">{projects.find(p=>p.id===projectId)?.name??"No project selected"}{sampleId&&researchContext?.material?" / "+researchContext.material+" / "+researchContext.batch:""}{sampleId?" / "+(samples.find(s=>s.id===sampleId)?.name??"Sample"):""}</p>{sampleId&&researchContext?.unassigned&&<span className="tag">Unassigned (legacy sample)</span>}</div>}
        <p className="eyebrow">{mode.toUpperCase()}</p><h1 ref={title} tabIndex={-1}>{pageLabel(tab)}</h1>
        <p className="lead">{tab==="New Measurement"?"Choose what you measured, the physical specimen, then import the original file":tab==="Quick Analysis"?"Start from a file on this computer. No project is needed.":tab==="Library"?(sampleId?"Saved measurements for the selected sample":"Choose a sample in the explorer, then add measurements"):
          tab==="Mechanical Studio"?"Analyze DMA and tensile directly. The studio project is only in memory until you save its .vdma file.":
          tab==="Sample Profile"?"Project-linked specimen records; for multi-specimen DMA and tensile use Quick Analysis → DMA & Tensile.":
          tab==="Notes"?"Record specimen history and analysis decisions":
          isRelaxation(tab)?"Prepare data, fit and overlay curves, and run kinetics for one relaxation run. Raw measurements and every saved revision are kept.":
          tab==="Reliability"?"Inspect optimizer evidence, residuals, uncertainty and controlled window sensitivity":
          tab==="Advanced Relaxation"?"Explore TTS master curve candidates and regularized relaxation spectra":
          tab==="Multi-panel Studio"?"Make a figure from a plot you send here, or from saved analyses":
          tab==="FTIR"?"For saved FTIR session files and formats the Workbook cannot open yet. Results are not saved to the library. To save them, use FTIR in the Workbook.":
          tab==="TGA"?"For files with a gas column and the legacy onset rule. Results are not saved to the library. To save them, use TGA in the Workbook.":
          tab==="Comparison"?"Compare samples at matching temperatures and across kinetic windows":
          tab==="Material Matrix"?"Compare material properties across saved specimen analyses":
          tab==="LCE Actuation"?"Review thermomechanical length cycles and thermal stability":
          tab==="Network Density"?"Estimate apparent elastic network strand concentration from a confirmed rubbery window":
          tab==="Numeric Data"||tab==="Sample Numeric Data"?"Datasets with explicit column names, physical quantities and units. Plot raw data immediately; nothing is interpreted for you.":
          tab==="Synthesis formulation"?"Record planned and as-made synthesis quantities for a batch as immutable revisions":
          "Figures and styles made with the original v1 publication settings. For new figures, use Figure Composer."}</p>
        {error&&<div className="error"><strong>Action failed:</strong> {error}<button onClick={()=>setError("")}>×</button></div>}
        {busy&&<p className="loading">Processing…</p>}
        {tab==="Quick Analysis"&&(alpha?<section className="card studio-entry">
          <div className="card-head"><h2>Choose a technique</h2></div>
          <p className="muted">These tools can start from a local file, without a project.</p>
          <div className="studio-techniques">
            {shownQuick.map(tool=><button key={tool.tab} className="studio-technique" aria-label={tool.label} onClick={()=>openTab(tool.tab)}>
              <strong>{tool.label}</strong><span>{tool.description}</span><small>Open tool →</small>
            </button>)}
          </div>
          <div className="studio-research-bridge">
            <h2>Research Workbook</h2>
            <p className="muted">Open Workbook in a project to save, reopen and back up sample datasets. The Structural Alpha includes single KWW and Maxwell fits on synthetic data.</p>
            <button className="primary" onClick={()=>openTab("Library")}>Open Research Workspace</button>
          </div>
        </section>:<section className="card studio-entry">
          <h2>What did you measure?</h2>
          <div className="studio-techniques">
            {TECHNIQUES.map(t=>{const {other}=t;return <div key={t.id} className="studio-technique-card" data-technique={t.id}>
              <button className="studio-technique" onClick={()=>openTechnique(t.open)}>
                <strong>{t.label}</strong><span>{t.description}</span><small>Opens in {t.opens} →</small></button>
              {other&&<button className="link-button" onClick={()=>openWorkbook(other.workbook)}>{other.label}</button>}
            </div>;})}
          </div>
          <div className="studio-scopes">
            <div><h3>Quick: temporary</h3>
              <p className="muted">Import, analyze, plot, then send the plot to Figure Studio. Workbook data and results stay in this window until you save them to a project and sample. DMA &amp; Tensile opens the dedicated studio without a saved sample. It saves its own .vdma file.</p></div>
            <div><h3>Research Workspace: project-linked</h3>
              <p className="muted">Records are kept with a project, sample and specimen, and are part of the library backup. LCE actuation also needs a specimen.</p>
              <button className="subtle" onClick={()=>openTab("Library")}>Open Research Workspace</button></div>
          </div>
        </section>)}
        {!alpha&&mechanicalPage!==null&&<section className="card" hidden={tab!=="Mechanical Studio"} style={{padding:0,overflow:"hidden"}}>
          <iframe ref={mechanicalFrame} title="DMA and Tensile Studio" src={"/api/mechanical-studio/"+mechanicalPage} style={{display:"block",width:"100%",height:"max(680px, 75vh)",border:0}}/>
        </section>}
        <SendPlot.Provider value={alpha?null:sendPlot}>
        <WorkbookReturns.Provider value={workbookReturns}>
        <div hidden={!isWorkbook(tab)}>
        {workbookTab==="Numeric Data"&&<NumericWorkspace alpha={alpha} context={null} request={request} opened={()=>setRequest(null)} openOlder={openOlder}/>}
        {workbookTab==="Sample Numeric Data"&&(sampleId?<NumericWorkspace alpha={alpha} key={sampleId+"/"+revisionOpened} revision={revision}
          request={request} opened={()=>setRequest(null)} openOlder={openOlder}
          consumed={()=>setRevision(undefined)} context={{sampleId,label:(projects.find(p=>p.id===projectId)?.name??"Project")+" / "+(samples.find(x=>x.id===sampleId)?.name??"Sample")}}/>
          :<section className="card"><p className="muted">Choose a project and sample in Data Explorer to open its workbook.</p></section>)}
        </div>
        </WorkbookReturns.Provider>
        </SendPlot.Provider>
        {isRelaxation(tab)&&<nav className="relaxation-views" aria-label="Stress relaxation views">{relaxationViews.map(v=>
          <button key={v.tab} className={"studio-tool"+(tab===v.tab?" active":"")} aria-current={tab===v.tab?"page":undefined} onClick={()=>openTab(v.tab)}>{v.label}</button>)}
          <span className="hint">Cross-sample and cross-material comparisons: <button className="link-button" onClick={()=>openTab("Comparison")}>open Compare</button></span></nav>}
        {usesCurveSelectors(tab)&&<section className="card studio-context" aria-label="Relaxation source">
          <h2>Relaxation source</h2>
          {!sampleId&&<p className="hint">Choose a project and sample in Data Explorer to open a relaxation run.</p>}
          <div className="controls">
            <label className="field">Relaxation run<select aria-label="Relaxation run" value={experimentId} disabled={busy||!sampleId} onChange={e=>setExperimentId(e.target.value)}>
              <option value="">Choose relaxation run</option>{experiments.map(e=><option value={e.id} key={e.id}>{e.original_filename}</option>)}
            </select></label>
            <label className="field">Curve<select aria-label="Curve" value={curveId} disabled={busy||!experimentId} onChange={e=>setCurveId(e.target.value)}>
              <option value="">Choose curve</option>{curves.map(c=><option value={c.id} key={c.id}>{c.temperature_c} °C · {c.source_curve_id}</option>)}
            </select></label>
          </div>
          {experimentId&&<RelaxationSpecimenLink experimentId={experimentId} curveId={curveId}/>}
        </section>}
        {tab==="Sample Profile"&&<SampleProfile key={sampleId} sampleId={sampleId} open={profileTarget}
          openRevision={(id,technique)=>{setRevision({id,technique});setRevisionOpened(n=>n+1);openTab("Sample Numeric Data");}}/>}
        {tab==="New Measurement"&&<NewMeasurement sample={sampleId?{id:sampleId,name:samples.find(s=>s.id===sampleId)?.name??"Sample"}:null}
          context={researchContext?.material?`${researchContext.material} › ${researchContext.batch}`:researchContext?.unassigned?"Unassigned (legacy sample)":""}
          samples={samples} onOpenMeasurement={openMeasurement} onOpenTool={openTab} onOpenWorkbook={tool=>openWorkbook(tool,"Sample Numeric Data")}
          onRelaxationSaved={()=>{setExperimentRefresh(n=>n+1);setListRefresh(n=>n+1);}}/>}
        {tab==="Synthesis formulation"&&(formulationBatch?<FormulationEditor key={formulationBatch.batch_id} batch={formulationBatch} onDirtyChange={setFormulationDirty}/>
          :<section className="card"><p className="muted">Choose a synthesis batch in Data Explorer › Materials and batches, then “Open formulation”.</p></section>)}
        <div hidden={tab!=="Notes"}><SampleNotes sampleId={sampleId}/></div>
        <section hidden={tab!=="Library"} className="card overview-sample" aria-label="Sample overview">
          {sampleId?<>
            <div className="card-head"><div><h2>{samples.find(s=>s.id===sampleId)?.name??"Sample"}</h2>
              <p className="muted">{researchContext?.material?`${researchContext.material} › batch ${researchContext.batch}`:researchContext?.unassigned?"Unassigned (legacy sample) — not linked to a material or batch":""}</p></div>
              {alpha?<button className="primary" onClick={()=>openTab("Sample Numeric Data")}>Open Workbook</button>:<button className="primary" onClick={()=>openTab("New Measurement")}>+ New measurement</button>}</div>
            {!alpha&&<h3>Saved measurements</h3>}
            {tab==="Library"&&!alpha&&<MeasurementList sampleId={sampleId} experiments={experiments} refresh={listRefresh}
              onOpenMeasurement={openMeasurement} onOpenRelaxation={openRelaxation}/>}
          </>:<>
            <h2>Start here</h2>
            <ol className="getting-started">
              <li><strong>Choose or create a project</strong> at the top of the explorer.</li>
              {alpha?<li><strong>Choose or create a sample</strong> in the explorer, then open <strong>Workbook</strong>.</li>:<>
              <li><strong>Choose a sample</strong> in the explorer tree. Samples without a material or batch are listed under “Unassigned (legacy sample)”. Use “+ New sample” to add one.</li>
              <li><strong>New measurement</strong>: choose the technique, the specimen, then import the original file.</li></>}
            </ol>
            {!alpha&&<button className="primary" onClick={()=>openTab("New Measurement")}>+ New measurement</button>}
          </>}
          {!alpha&&<details className="overview-more"><summary>Import stress-relaxation runs for several samples</summary>
            <RelaxationImport key={projectId} samples={samples} defaultSampleId={sampleId}
              onSaved={()=>{setExperimentRefresh(count=>count+1);setListRefresh(n=>n+1);}}/>
          </details>}
          <details className="overview-more"><summary>Library summary</summary>
            <div className="stats"><div><strong>{projects.length}</strong><small>Projects</small></div>
              <div><strong>{samples.length}</strong><small>Samples in this project</small></div>
              <div><strong>{experiments.length}</strong><small>Relaxation runs for this sample</small></div>
              <div><strong>{runs.length}</strong><small>Saved fits</small></div></div>
          </details>
          <p className="hint"><a id="library-backup-download" href="/api/backup" download>Download complete local-library backup (SQLite + original uploads)</a></p>
        </section>
        {tab==="Library"&&<BackupRestore/>}
        {tab==="Preparation"&&sampleId&&<details className="card relaxation-import" open={!experiments.length}><summary>Import relaxation runs for this sample</summary>
          <RelaxationImport key={sampleId} samples={samples} defaultSampleId={sampleId} onSaved={()=>{setExperimentRefresh(n=>n+1);setListRefresh(n=>n+1);}}/></details>}
        {tab==="Preparation"&&<section className="card"><div className="card-head"><h2>Individual curve editor</h2><span className="tag">Non-destructive</span></div>
          {!curve?<p className="muted">Choose a relaxation run and curve in Relaxation source above.</p>:<>
            {(()=>{
              const imported=experiments.find(e=>e.id===experimentId);
              const quality=imported?.metadata?.curve_quality?.find(q=>q.source_curve_id===curve.source_curve_id);
              return <><ProvenanceNotice provenance={imported?.provenance}/>{quality?.warnings?.length?<div className="import-warnings">
                <strong>Original-file data-quality warnings for this curve</strong>
                <ul>{quality.warnings.map((w,i)=><li key={i}>{w}</li>)}</ul>
                <p className="hint">These are historical import observations. Trimming or excluding points does not overwrite the original instrument record.</p>
              </div>:null}</>;
            })()}
            <div className="row compact"><label><input type="checkbox" checked={normalized} onChange={e=>setNormalized(e.target.checked)}/> Normalized modulus</label>
              <label><input type="checkbox" checked={timeLog} onChange={e=>setTimeLog(e.target.checked)}/> Log time</label></div>
            {clock.selector}
            {graph(displayed,clock.label("Instrument time"),normalized?"G/G(ref)":"Modulus (MPa)",timeLog?"log":"linear","linear",selectedInterval,pointClicked,trimShapes,moveTrimHandle)}
            <p className="hint">Brush across the graph or click two points to select a time interval. Click a dashed boundary to activate it, then drag it to refine the interval before applying.</p>
            <div className="controls"><label className="field">Action<select value={trimMode} onChange={e=>setTrimMode(e.target.value)}>
              <option value="keep">Keep region</option><option value="exclude">Exclude region</option></select></label>
              <label className="field">Start (s)<input type="number" step="any" value={start} onChange={e=>setStart(Number(e.target.value))}/></label>
              <label className="field">End (s)<input type="number" step="any" value={end} onChange={e=>setEnd(Number(e.target.value))}/></label>
              <button className="subtle" disabled={busy} onClick={suggestTrim}>Suggest auto trim</button>
              <button className="primary" disabled={busy||end<start||clickAnchor!==null} onClick={()=>editCurve("region")}>Apply</button>
              <button className="subtle" disabled={!curve.can_undo||busy} onClick={()=>editCurve("undo")}>↶ Undo</button>
              <button className="subtle" disabled={!curve.can_redo||busy} onClick={()=>editCurve("redo")}>↷ Redo</button>
            </div>
            <div className="bottom-note"><span>{curve.mask.filter(Boolean).length} / {curve.mask.length} points retained</span>
              <span>Proposed edit retains {curve.time_s.filter((time,index)=>{
                const inside = time>=start&&time<=end;
                return curve.mask[index]&&(trimMode==="keep"?inside:!inside);
              }).length} points</span>
              <span>Revision {curve.active_revision_id.slice(0,9)}</span></div>
          </>}
        </section>}
        {tab==="Analysis"&&<section className="card"><h2>Relaxation fitting</h2>
          {!experimentId?<p className="muted">Choose a relaxation run in Relaxation source above.</p>:<>
            <div className="controls"><label className="field">Model<select value={model} onChange={e=>{
              setModel(e.target.value);setComponent(["Maxwell","Single_KWW"].includes(e.target.value)?"characteristic":"slow");
            }}>{["Single_KWW","Maxwell","Dual_KWW","Two-Maxwell (Prony)"].map(m=><option key={m}>{m}</option>)}</select></label>
              {["Dual_KWW","Two-Maxwell (Prony)"].includes(model)&&<label className="field">τ component<select value={component} onChange={e=>setComponent(e.target.value)}>
                <option value="fast">Fast</option><option value="slow">Slow</option></select></label>}
              <label className="field">Long-time plateau<select value={plateau} onChange={e=>setPlateau(e.target.value)}>
                <option>Zero</option><option>Fit</option><option>Fixed</option></select></label>
              {plateau==="Fixed"&&<label className="field">G∞ (MPa)<input type="number" step="any" value={fixedPlateau}
                onChange={e=>setFixedPlateau(Number(e.target.value))}/></label>}
              <button className="primary" disabled={busy||!curve} onClick={fitCurve}>Fit this curve</button>
              <button className="subtle" disabled={busy||curves.length<2} onClick={()=>fitExperiment()}>Fit all {curves.length} curves in experiment</button>
            </div>
            {batchFits.length>0&&<div>
              <p role="status">{batchFits.filter(item=>!item.error).length} fits saved · {batchFits.filter(item=>item.error).length} failed</p>
              {batchFits.filter(item=>item.error).map(item=><p className="warning" key={item.curve.id}>
                {item.curve.temperature_c} °C · {item.curve.source_curve_id} — {item.error}
              </p>)}
              <button className="subtle" disabled={busy||batchFits.every(item=>!item.id)} onClick={()=>{
                setSelectedRuns(batchFits.flatMap(item=>item.id?[item.id]:[]));
                setComparison(null);
                setActiveComparisonId("");
                setTab("Comparison");
              }}>Select these fits in Comparison</button>{" "}
              <button className="primary" disabled={busy||batchFits.every(item=>!item.id)} onClick={()=>{
                setKineticsPreset(batchFits.flatMap(item=>item.id?[item.id]:[]));openTab("Relaxation Kinetics");
              }}>Use these fits in Kinetics</button>
            </div>}
            {curve&&<label className="field" style={{maxWidth:380}}>Reopen saved analysis for this curve
              <select key={curve.active_revision_id} defaultValue="" onChange={e=>{
                const existing=runs.find(r=>r.id===e.target.value);
                setFit(existing ?? null);
              }}><option value="">Select saved fit</option>
                {runs.filter(r=>r.curve_id===curveId).map(r=>
                  <option key={r.id} value={r.id}>{r.model} · τ {r.results.tau_s?.toPrecision(4)} s {r.is_current?"":"(stale)"}</option>)}
              </select>
            </label>}
            <p className="hint">The manually selected points go directly to the existing fitting engine; the old automatic trimming routine is not run again.</p>
            {fit?.results&&<>{fit.is_current===false&&<p className="warning">Historical fit from an earlier trim revision.</p>}
              <div className="stats"><div><strong>{Number(fit.results.tau_s).toPrecision(5)} s</strong><small>τ</small></div>
              <div><strong>{Number(fit.results.r2).toFixed(4)}</strong><small>R²</small></div>
              <div><strong>{fit.results.beta==null?"—":Number(fit.results.beta).toFixed(3)}</strong><small>β</small></div></div>
              {fit.results.raw_1e&&<p>Observed 1/e · {fit.results.raw_1e.status==="observed"?
                Number(fit.results.raw_1e.tau_s).toPrecision(5)+" s from reference":
                fit.results.raw_1e.status==="masked_bracket"?"Unavailable · excluded rows span the threshold":fit.results.raw_1e.status}</p>}
              <SavedRelaxationCurve key={fit.run_id||fit.id} runId={fit.run_id||fit.id}
                results={fit.results} graph={graph}/>
              {(fit.results.flags||[]).map((f:string,i:number)=><p className="warning" key={i}>{f}</p>)}
              <button className="subtle" disabled={busy} onClick={()=>{setReliabilityRun(fit.run_id||fit.id);setTab("Reliability");}}>Inspect fit reliability</button>
            </>}
          </>}
        </section>}
        {tab==="Analysis"&&experimentId&&<RelaxationFitOverlay curves={curves} runs={runs} busy={busy}
          onFitCurves={ids=>void fitExperiment(curves.filter(c=>ids.includes(c.id)))}
          onShowFit={r=>{if(r.curve_id===curveId)setFit(r);else{pendingFit.current=r;setCurveId(r.curve_id);}window.scrollTo({top:0,behavior:"smooth"});}}
          onUseInKinetics={ids=>{setKineticsPreset(ids);openTab("Relaxation Kinetics");}}
          onReliability={id=>{setReliabilityRun(id);openTab("Reliability");}}/>}
        {tab==="Relaxation Kinetics"&&(experimentId?<RelaxationKinetics curves={curves} runs={runs} preset={kineticsPreset} busy={busy}
          onOpenCompare={id=>{setComparisonTechnique("relaxation");void refreshComparisons().then(()=>reopenComparison(id));openTab("Comparison");}}/>
          :<section className="card"><p className="muted">Choose a relaxation run in Relaxation source above.</p></section>)}
        {tab==="Reliability"&&<FitReliability runs={runs} selected={reliabilityRun} onSelect={setReliabilityRun}/>}
        {tab==="Advanced Relaxation"&&<><AdvancedRelaxation runs={runs}/><MaxwellTvCalculator/></>}
        {tab==="FTIR"&&<FtirWorkspace/>}
        {tab==="TGA"&&<TgaWorkspace/>}
        {tab==="Comparison"&&<div className="controls"><label className="field">Comparison workspace<select aria-label="Comparison workspace" value={comparisonTechnique} onChange={e=>{setComparisonTechnique(e.target.value);if(e.target.value==="dma")setExplorerOpen(false);}}><option value="relaxation">Stress relaxation</option><option value="dma">DMA measured curves</option></select></label></div>}
        {tab==="Comparison"&&comparisonTechnique==="dma"&&<DmaComparison/>}
        {tab==="Comparison"&&comparisonTechnique==="relaxation"&&<section className="card"><h2>Cross-sample analysis</h2>
          <p className="muted">Select analyses from different experiments. Definitions of τ must agree. Stale fits are blocked.</p>
          <label className="field" style={{maxWidth:360}}>Reopen saved comparison
            <select value={activeComparisonId} onChange={e=>reopenComparison(e.target.value)}>
              <option value="">Choose comparison</option>
              {savedComparisons.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </label>
          {ruleNotes?.id===activeComparisonId && ruleNotes.notes.map(note=><p className="warning" key={note}>{note}</p>)}
          {activeComparisonId && <p><a href={"/api/comparisons/" + encodeURIComponent(activeComparisonId) + "/export.csv"} download="vitrifit-comparison.csv">Download saved comparison CSV (includes revision provenance)</a></p>}
          {savedComparisons.find(s=>s.id===activeComparisonId)?.mode==="curves" && <div className="hint">
            <button disabled={busy} onClick={()=>downloadComparisonPlot(activeComparisonId,"points")}>Download saved curve points CSV</button>
            <p>Exports the saved session (not unsaved selection edits), with every measured point in s/MPa, normalized values and trim mask. Verified predictions appear only at the saved fit sample rows; unsampled or excluded rows have blank predictions. Historical revisions remain pinned.</p>
          </div>}
          {savedComparisons.find(s=>s.id===activeComparisonId)?.mode==="kinetics" && <div className="hint">
            <button disabled={busy||selectionOnly} onClick={()=>downloadComparisonPlot(activeComparisonId,"kinetics")}>Download saved kinetics plot CSV</button>
            <p>Exports the saved regression with exclusions, temperature means where applicable, model lines and diagnostics.</p>
            {selectionOnly && <p>This comparison contains only a selection. Choose Compare and save the result before exporting a regression.</p>}
          </div>}
          {savedComparisons.find(s=>s.id===activeComparisonId)?.mode==="kinetics"&&!selectionOnly&&<KineticPrediction key={activeComparisonId} comparisonId={activeComparisonId}/>}
          {savedComparisons.find(s=>s.id===activeComparisonId)?.mode==="kinetics"&&!selectionOnly&&<KineticWindows key={activeComparisonId} comparisonId={activeComparisonId}/>}
          {savedComparisons.find(s=>s.id===activeComparisonId)?.mode==="kinetics"&&<ParameterTrends key={activeComparisonId} comparisonId={activeComparisonId}/>}
          {savedComparisons.find(s=>s.id===activeComparisonId)?.mode==="kinetics"&&<RelaxationCrossings key={activeComparisonId} comparisonId={activeComparisonId}/>}
          {savedComparisons.find(s=>s.id===activeComparisonId)?.mode==="kinetics"&&<ObservedKinetics key={activeComparisonId} comparisonId={activeComparisonId}/>}
          <div className="run-list">{runs.map(r=><label key={r.id} className={"run-item "+(r.is_current?"":"stale")}>
            <input type="checkbox" checked={selectedRuns.includes(r.id)} onChange={e=>{
              setComparison(null);setSelectedRuns(a=>e.target.checked?[...a,r.id]:a.filter(x=>x!==r.id));}}/>
            <span><strong>{r.sample_name}</strong><small>{r.project_name} · {r.original_filename} · {r.source_curve_id} · {r.temperature_c}°C · {r.model}</small></span>
            <span className="run-tau">{r.results.tau_s?.toPrecision(4)} s {!r.is_current&&<StatusLabel status="stale"/>}</span>
          </label>)}{!runs.length&&<p className="muted">No saved analyses yet.</p>}</div>
          <div className="controls"><label className="field">Comparison<select aria-label="Comparison" value={compareMode} onChange={e=>{setCompareMode(e.target.value);setComparison(null);}}>
            <option value="kinetics">Kinetics (Arrhenius / VFT)</option><option value="fixed_temperature">τ at measured temperature</option><option value="curves">Relaxation overlay</option>
          </select></label>
            {compareMode==="kinetics"&&<label className="field">Kinetics<select value={kineticModel} onChange={e=>setKineticModel(e.target.value)}>
              <option>Arrhenius</option><option>VFT</option></select></label>}
            {compareMode==="fixed_temperature"&&<label className="field">Temperature (°C)<input type="number" value={temperature}
              onChange={e=>setTemperature(Number(e.target.value))}/></label>}
            <button className="primary" disabled={busy||selectedRuns.length<2} onClick={doComparison}>Compare</button>
            <button className="subtle" disabled={busy||!comparisonIsCurrent} onClick={saveComparison}>Save comparison</button>
          </div>
          {compareMode==="kinetics"&&kineticModel==="Arrhenius"&&<p className="hint">
            {arrheniusPolicy==="legacy_all_observations_v0"?
              <>Historical all-observation fit; confidence interval provisional. <button className="subtle" onClick={()=>setArrheniusPolicy("equal_temperature_mean_ln_tau_v1")}>Use current policy</button></>:
              "Equal-weight mean ln(τ) per exact stored temperature (no rounding or tolerance). All replicates remain visible. CI is conditional on fitted τ; fit uncertainty and unequal variances are not propagated. R² on individual observations describes scatter around the same fitted line, not a separate fit."}
          </p>}
          {compareMode==="kinetics"&&exploratoryChoice()}
          {compareMode==="kinetics"&&selectedRuns.length>0&&kineticWindowEditor()}
          {compareMode==="curves"&&<><label className="field" style={{maxWidth:360}}>Curve display
            <select value={curveDisplay} onChange={e=>setCurveDisplay(curveDisplayFromSettings(e.target.value))}>
              <option value="normalized">Normalized G/G(ref)</option>
              <option value="absolute_mpa">Absolute modulus (MPa)</option>
            </select></label>
            {curveDisplay==="absolute_mpa"&&<p className="muted">Original retained modulus values in MPa. Check acquisition mode, strain and geometry before comparing materials; no modulus conversion is inferred.</p>}</>}
          {comparisonIsCurrent&&comparison?.mode==="curves"&&<label>
            <input type="checkbox" checked={showExcluded} onChange={e=>setShowExcluded(e.target.checked)}/>
            Show excluded observations
          </label>}
          {comparisonIsCurrent&&<UnqualifiedNote show={comparison.mode==="kinetics"?!comparison.eligibility?.unqualified&&unqualifiedRuns(comparison).length>0:
            comparison.mode==="fixed_temperature"&&comparison.rows.some((r:any)=>r.unqualified_reason)}/>}
          {comparisonGraph()}
          {comparisonIsCurrent&&<EligibilityNotes data={comparison?.eligibility}/>}
          {comparisonIsCurrent&&comparison?.samples&&<table className="results"><thead>
            <tr><th>Sample</th><th>Temperatures</th><th>Points</th>
              {kineticModel==="Arrhenius"&&<th>CI df</th>}
              {kineticModel==="VFT"?<><th>A</th><th>B (K)</th><th>T₀ (K)</th></>:
                <><th>Ea (kJ/mol)</th><th>Ea 95% CI (kJ/mol)</th></>}
              <th>{kineticModel==="Arrhenius"&&arrheniusPolicy==="equal_temperature_mean_ln_tau_v1"?"R² (means)":"R²"}</th>
              {kineticModel==="Arrhenius"&&arrheniusPolicy==="equal_temperature_mean_ln_tau_v1"&&<th>R² (individual observations)</th>}
              <th>Notes</th></tr></thead>
            <tbody>{comparison.samples.map((s:any)=><tr key={s.sample_id}>
              <td>{s.sample}</td><td>{s.n_distinct_temperatures}</td><td>{s.observations.length}</td>
              {kineticModel==="Arrhenius"&&<td>{s.ci_df??"—"}</td>}
              {kineticModel==="VFT"?["A","B","T0"].map(parameter=>
                <td key={parameter}>{s.parameters?.[parameter]?.toPrecision(4)??"—"}</td>):
                <><td>{s.Ea_kj_mol?.toFixed(2)??"—"}</td>
                  <td>{s.Ea_ci95_kj_mol?.map((value:number)=>value.toFixed(2)).join(" to ")??"—"}</td></>}
              <td>{s.r2?.toFixed(4)??"—"}</td>
              {kineticModel==="Arrhenius"&&arrheniusPolicy==="equal_temperature_mean_ln_tau_v1"&&<td>{s.r2_observations?.toFixed(4)??"—"}</td>}
              <td>{s.warning||"Fit available"}</td></tr>)}</tbody>
          </table>}
        </section>}
        {tab==="Material Matrix"&&<MaterialMatrix/>}
        {tab==="Network Density"&&<NetworkDensity/>}
        {tab==="LCE Actuation"&&<Actuation/>}
        {(studioOpen || composerVisited) && <div hidden={!studioOpen}>
          <FigureComposer visible={studioOpen} runs={runs} presets={presets} reloadPresets={refreshPresets} incoming={incoming} received={()=>setIncoming(null)}
            plotData={()=>openWorkbook("plot")} analyses={()=>{openTab("Quick Analysis");showTitle();}} legacy={()=>{openTab("Figure Studio");showTitle();}}
            back={figureSource?()=>{openTab(figureSource);requestAnimationFrame(()=>window.dispatchEvent(new Event("resize")));}:undefined}/>
        </div>}
        {tab==="Figure Studio"&&<section className="card"><div className="card-head"><h2>Publication settings</h2><span className="tag">v1 standards protected</span></div>
          <p className="muted">Select saved analyses, preview your settings, and save a figure to export with its source revisions.</p>
          {figureKind==="kinetics"&&<div className="controls">
            <label className="field">Regression source<select value={boundSource?.comparison_id??(boundSource?"figure":"")}
              onChange={e=>{if(e.target.value) void reopenComparison(e.target.value);else setRegressionSource(null);}}>
              <option value="">Calculate from selected revisions</option>
              {boundSource?.source_figure_id&&<option value="figure">Saved figure regression</option>}
              {savedComparisons.filter(s=>s.mode==="kinetics").map(s=><option key={s.id} value={s.id}>{s.name}</option>)}
            </select></label>
            <span className="hint">{boundSource?"Using the pinned line and observations.":"Preview and save calculate a new regression."}</span>
          </div>}
          {figureKind==="kinetics"&&kineticModel==="Arrhenius"&&<p className="hint">
            {arrheniusPolicy==="legacy_all_observations_v0"?
              <>Historical all-observation regression. <button className="subtle" onClick={()=>setArrheniusPolicy("equal_temperature_mean_ln_tau_v1")}>Use current policy for new preview</button></>:
              "Arrhenius: equal-weight mean ln(τ) per temperature; individual replicates remain plotted."}
          </p>}
          <label className="field" style={{maxWidth:360}}>Reopen figure project
            <select aria-label="Reopen figure project" value={activeFigureId} onChange={e=>{
              if (e.target.value) void reopenFigure(e.target.value);
              else setActiveFigureId("");
            }}><option value="">Choose saved figure</option>
              {savedFigures.map(f=><option key={f.id} value={f.id}>{f.name}</option>)}
            </select>
          </label>
          <div className="controls"><label className="field">Saved preset<select defaultValue="" onChange={e=>{
            const preset=presets.find(p=>p.id===e.target.value);
            if(preset)setStyle({...initialStyle,...preset.settings});
          }}><option value="">Choose a saved style</option>{presets.map(p=><option value={p.id} key={p.id}>{p.name}</option>)}</select></label>
            <label className="field">Journal size<select value={String(style.pub_preset)} onChange={e=>{
              const p=e.target.value;setStyle(s=>({...s,pub_preset:p,pub_w:p.includes("Single")?8.5:p.includes("Double")?17:12.7,
                pub_h:p.includes("Single")?7.5:p.includes("Double")?14:10}));
            }}><option>ACS/RSC Single-Column (85 x 75 mm)</option><option>ACS/RSC Double-Column (170 x 140 mm)</option>
              <option>Custom</option></select></label>
            {numberStyle("pub_w","Width (cm)",0.1)}{numberStyle("pub_h","Height (cm)",0.1)}
            <label className="field">Font<select value={String(style.pub_relfont_family)} onChange={e=>setStyle(s=>({...s,pub_relfont_family:e.target.value}))}>
              {["Arial","Times New Roman","Courier New","DejaVu Sans"].map(s=><option key={s}>{s}</option>)}</select></label>
            {numberStyle("pub_rel_lbl_sz","Labels (pt)",1)}{numberStyle("pub_rel_num_sz","Ticks (pt)",1)}
            {numberStyle("pub_rel_lw","Line width (pt)")}
            <label className="field">Color space<select value={String(style.pub_colorspace)} onChange={e=>setStyle(s=>({...s,pub_colorspace:e.target.value}))}>
              <option>RGB</option><option>CMYK (for Print/Publication)</option></select></label>
          </div>
          <div className="controls"><label className="field">Figure content
            <select aria-label="Figure content" value={figureKind} onChange={e=>setFigureKind(e.target.value)}>
              <option value="curves">Relaxation curves</option>
              <option value="kinetics">Arrhenius / VFT kinetics</option>
              <option value="eyring">Eyring activation kinetics (Fig. 3)</option>
              <option value="van_t_hoff">Observed G₀ — empirical Van 't Hoff (Fig. 4)</option>
              <option value="fixed_temperature">τ at measured temperature</option>
            </select></label>
            {figureKind==="kinetics"&&<label className="field">Kinetic model
              <select value={kineticModel} onChange={e=>setKineticModel(e.target.value)}>
                <option>Arrhenius</option><option>VFT</option>
              </select></label>}
            {figureKind==="fixed_temperature"&&<label className="field">Measured temperature (°C)
              <input type="number" value={temperature} onChange={e=>setTemperature(Number(e.target.value))}/>
              </label>}
          </div>

          {(figureKind==="curves"||figureKind==="fixed_temperature")&&
            advancedStyleSelect("pub_xunit","Display time",["Seconds (s)","Minutes (min)","Hours (h)"],"Seconds (s)")}
          {figureKind==="curves"&&<div className="controls">
            {advancedStyleSelect("pub_xscale","Time axis",["Linear","Log"],"Log")}
            {advancedStyleSelect("pub_yscale","Modulus axis",["Linear","Log"],"Linear")}
            {advancedStyleToggle("pub_relleg","Show legend",true)}
          </div>}
          {(figureKind==="kinetics"||figureKind==="eyring"||figureKind==="van_t_hoff")&&selectedRuns.length>0&&
            <>{figureKind!=="van_t_hoff"&&exploratoryChoice()}{kineticWindowEditor()}</>}
          {(figureKind==="eyring"||figureKind==="van_t_hoff")&&(()=>{
            const p=figureKind==="eyring"?"eyr":"vh";
            const panel=figureKind==="eyring"?3:4;
            return <div className="advanced-figure-controls">
              <h3>{figureKind==="eyring"?"Eyring (Figure 3)":"Empirical Van 't Hoff (Figure 4)"} — v1 publication formatting</h3>
              <p className="hint">{figureKind==="eyring"?
                "ln(τ·T) versus 1000/T. Apparent activation parameters assume that τ is proportional to an inverse rate.":
                "Observed reference modulus G₀ versus 1000/T. This is an empirical trend, not independent evidence of equilibrium network dissociation."}</p>
              <div className="controls">
                {advancedStyleNumber(p+"_lw","Fit line width (pt)",1.5)}
                {advancedStyleNumber(p+"_ms","Marker size (pt)",6,1)}
                {advancedStyleSelect(p+"_ff","Font family",
                  ["Arial","Times New Roman","Courier New","DejaVu Sans"],"Arial")}
                {advancedStyleNumber(p+"_lsz","Label size (pt)",12,1)}
                {advancedStyleSelect(p+"_lwt","Label weight",["normal","bold"],"normal")}
                {advancedStyleSelect(p+"_lst","Label style",["normal","italic"],"normal")}
                {advancedStyleSelect(p+"_nf","Tick font",
                  ["Same as Label","Arial","Times New Roman"],"Same as Label")}
                {advancedStyleNumber(p+"_nsz","Tick size (pt)",10,1)}
                {advancedStyleSelect(p+"_nwt","Tick weight",["normal","bold"],"normal")}
                {advancedStyleSelect(p+"_nst","Tick style",["normal","italic"],"normal")}
                {advancedStyleToggle(p+"_mir","Mirror ticks")}
                {figureKind==="van_t_hoff"&&advancedStyleSelect("vh_yscale","Modulus scale",
                  ["Linear","Log"],"Linear")}
              </div>
              <div className="controls">
                {advancedStyleToggle(p+"_leg","Show legend",true)}
                {Boolean(style[p+"_leg"]??true)&&<>
                  {advancedStyleSelect(p+"_legpos","Legend position",
                    ["Best (Auto)","Upper Right","Upper Left","Lower Left",
                     "Lower Right","Right (Outside)"],"Best (Auto)")}
                  {advancedStyleNumber(p+"_legfont","Legend font (pt)",8,1)}
                  {advancedStyleNumber(p+"_legncol","Legend columns",1,1)}
                  {advancedStyleToggle(p+"_legbox","Legend box")}
                </>}
                {advancedStyleToggle(p+"_clim","Manual axis limits")}
                {Boolean(style[p+"_clim"])&&<>
                  {advancedStyleNumber(p+"_xmin","X min",0,.1)}
                  {advancedStyleNumber(p+"_xmax","X max",5,.1)}
                  {advancedStyleNumber(p+"_ymin","Y min",0,.1)}
                  {advancedStyleNumber(p+"_ymax","Y max",1,.1)}
                </>}
              </div>
              <div className="controls">
                <label className="field">Panel letter<input type="text" maxLength={3}
                  value={String(style["pl_"+panel]??(panel===3?"c":"d"))}
                  onChange={e=>setStyle(s=>({...s,["pl_"+panel]:e.target.value}))}/></label>
                {advancedStyleNumber("plx_"+panel,"Panel letter X",-0.12,.01)}
                {advancedStyleNumber("ply_"+panel,"Panel letter Y",1.02,.01)}
              </div>
            </div>;
          })()}
          <div className="row">
            <button className="primary" disabled={!selectedRuns.length||busy} onClick={previewFigure}>Preview current settings</button>
            <button className="subtle" disabled={busy} onClick={savePreset}>Save style preset</button>
            <button className="subtle" disabled={!selectedRuns.length||busy} onClick={saveFigure}>Save figure project ({selectedRuns.length} analyses)</button>
          </div>
          {draftFigure&&<div className="saved-figure-preview">
            <h3>Draft figure preview</h3>
            {draftFigure.key===figureKey&&<EligibilityNotes data={draftFigure.eligibility}/>}
            {draftFigure.key===figureKey?<img alt="Draft publication figure" src={draftFigure.url}/>:
              <p className="hint">Settings changed. Preview again to see the updated figure.</p>}
            {String(style.pub_colorspace).startsWith("CMYK")&&<p className="hint">
              The browser preview uses RGB. TIFF, JPEG, and PDF exports use the saved CMYK setting.
            </p>}
          </div>}
          {activeFigureId&&<div className="saved-figure-preview">
            <h3>Saved-figure preview</h3>
            <EligibilityNotes data={savedEligibility}/>
            <p className="hint">This preview comes from the saved source-analysis revisions and stored figure settings. To use new controls, save a new figure project.</p>
            <img alt="Saved publication figure" loading="lazy"
              src={"/api/figures/"+activeFigureId+"/export?fmt=svg&dpi=300&inline=true"}/>
          </div>}
          <div className="export-panel">
            <h3>Export saved figure</h3>
            <p className="hint">Saved figures use the exact processing revision of each analysis, even if you later trim the source data. Journal dimensions, typefaces and export conversion follow the existing Publication implementation.</p>
            <div className="controls">
              <label className="field">Format<select aria-label="Format" value={exportFormat} onChange={e=>{setExportFormat(e.target.value);setExportDpi(e.target.value==="tiff"?1200:e.target.value==="jpeg"?600:300);}}>
                <option value="tiff">TIFF (publication)</option>
                <option value="jpeg">JPEG</option>
                <option value="pdf">PDF</option>
                <option value="svg">SVG</option>
                <option value="png">PNG</option>
              </select></label>
              <label className="field">Resolution<select value={exportDpi} onChange={e=>setExportDpi(Number(e.target.value))}>
                <option value={300}>300 DPI</option>
                <option value={600}>600 DPI</option>
                <option value={1200}>1200 DPI</option>
              </select></label>
              <button className="primary" disabled={!activeFigureId||busy} onClick={exportFigure}>
                Download figure
              </button>
            </div>
            {!activeFigureId&&<p className="muted">Save or reopen a figure project to enable export.</p>}
            <p className="hint">Default TIFF resolution is 1200 DPI and JPEG is 600 DPI, matching v1. The existing 40-megapixel limit still applies. CMYK is supported for TIFF/JPEG/PDF, RGB for PNG/SVG. Eyring and Van 't Hoff now export from saved analyses; visual parity and advanced controls still require further qualification.</p>
          </div>
          <p className="hint">Saving a style does not alter current v1 exports. Figure snapshots and presets are stored separately.</p>
        </section>}
        <footer>VitriFit {APP_VERSION} · source {sourceText} · Local-first · Original data preserved</footer>
      </main>
    </div>
  </div>;
}

