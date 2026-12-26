import WorkbookThermal from "./WorkbookThermal";
import WorkbookFtir from "./WorkbookFtir";
import type {WorkbookTechnique} from "./ThermalPlot";
import {TOOL_GUIDE,type OlderViewer,type WorkbookTool} from "./techniques";
import StatusLabel from "./StatusLabel";
import {SendToStudio,workbookTransfer} from "./figureTransfer";
import {useContext, useEffect, useMemo, useRef, useState} from "react";
import {WorkbookReturns} from "./workbookReturns";
import AxisProperties, {usePlotProperties} from "./AxisProperties";
import ScientificPlot from "./ScientificPlot";
import {initialPlotSettings} from "./axisControls";
import {api, apiBlob, errorMessage} from "./api";
import {createRequestGuard} from "./requestGuard";
import WorkbookRelaxation from "./WorkbookRelaxation";
import NumericRelaxationFit from "./NumericRelaxationFit";
import WorkbookRheology from "./WorkbookRheology";
import WorkbookGrid from "./WorkbookGrid";
import PlotBuilder from "./PlotBuilder";
import WorkbookImport, {type ImportSource} from "./WorkbookImport";
import WorkbookBatchImport, {type QueueItem, localStorageOrNone, queueItem, readItem, reviewItem} from "./WorkbookBatchImport";
import type {Proposal} from "./ProposalFields";
import {remember, withChoices} from "./importProposals";
import {initialPrep, storePrep, type StoredPrep} from "./relaxationSeries";
import {type ContractDataset, type WbDataset, type Workbook, checkDataset, columnLabel, contractDataset, type HeaderLayout, appendSheets, datasetFromGrid,
  datasetFromSaved, emptyDataset, hasTable, manualTable, plotDatasets, setRole} from "./workbookModel";

/** WB-01: the Workbook Workspace. ONE implementation for both entrances (it grew out of the CHP-ASSEMBLY-01
 * numeric workspace and keeps its server contract, save/reopen routes, plot and relaxation fit panel).
 * Quick Analysis (context = null): work stays in this browser tab only until it is saved explicitly.
 * Research (context = sample): saves go to that sample in the existing research library. */
export type NumericDataset = ContractDataset;
export type NumericContext = {sampleId: string; label: string} | null;
type Item = {id: string; name: string};
type SavedMeta = {id: string; sample_id: string; title: string; input_kind: string; dataset_sha256: string; created_at: string};
type SavedRecord = SavedMeta & {dataset: ContractDataset};

const newRequestId = () => (crypto.randomUUID?.() ?? String(Date.now()) + Math.random().toString(16).slice(2)).replace(/[^A-Za-z0-9_-]/g, "");
const storageKey = (context: NumericContext) => context ? `vitrifit.workbook.sample.${context.sampleId}` : "vitrifit.workbook.quick";
// Keep oversized sheets available on tool switches even if the browser refuses session storage.
const memoryDrafts = new Map<string, Workbook>();
function loadWorkbook(key: string): Workbook {
  const draft = memoryDrafts.get(key);
  if (draft) return draft;
  try { const raw = sessionStorage.getItem(key); if (raw) { const wb = JSON.parse(raw); if (Array.isArray(wb?.datasets)) return wb; } } catch { /* start empty */ }
  return {datasets: [], active: ""};
}
function storeWorkbook(key: string, wb: Workbook) {
  try {
    sessionStorage.setItem(key, JSON.stringify(wb));
    memoryDrafts.delete(key);
  } catch {
    memoryDrafts.set(key, wb);
    try { sessionStorage.removeItem(key); } catch { /* storage disabled */ }
  }
}
function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob), a = document.createElement("a");
  a.href = url; a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
}
// Keep unsaved uploads in the same tab as their grid. The API checks the read-time digest on save.
function originalFile(file: File) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1]);
    reader.onerror = () => reject(new Error("Could not retain the original file. Reopen it before saving."));
    reader.readAsDataURL(file);
  });
}
const hasContent = (d: WbDataset) => d.cells.some(r => r.some(c => c.trim())) || d.columns.some(c => c.name.trim() || c.unit.trim() || c.quantity.trim());

export default function NumericWorkspace({context, alpha = false,revision,consumed,request,opened,openOlder}: {context: NumericContext; alpha?: boolean;
  revision?:{id:string;technique:WorkbookTechnique};consumed?:()=>void;request?:WorkbookTool|null;opened?:()=>void;openOlder?:(viewer:OlderViewer)=>void}) {
  const [thermal,setThermal]=useState<WorkbookTechnique|null>(revision?.technique??null);
  const [relaxation, setRelaxation] = useState(false);
  const [rheology, setRheology] = useState(false);
  const [plotting, setPlotting] = useState(false);
  // A tool chosen before its data: the sheet view says what the tool needs and leads to it.
  const [guide, setGuide] = useState<WorkbookTool|null>(null);
  // DMA, DSC or TGA settings are kept while the sheets are only looked at. Any edit or other sheet starts them again.
  const [held, setHeld] = useState<{technique:WorkbookTechnique;datasets:WbDataset[];active:string}|null>(null);
  const [seriesBusy, setSeriesBusy] = useState(false);
  const key = storageKey(context);
  const [wb, setWb] = useState<Workbook>(() => loadWorkbook(key));
  const [memoryOnly, setMemoryOnly] = useState(() => memoryDrafts.has(key));
  const pending = useRef<Workbook | null>(null);
  const [importing, setImporting] = useState<ImportSource | null>(null);
  const [queue, setQueue] = useState<QueueItem[]>([]);
  const [queued, setQueued] = useState(0);
  const reviewing = !!importing || queue.length > 0;
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [showLibrary, setShowLibrary] = useState(false);
  const [projects, setProjects] = useState<Item[]>([]);
  const [projectId, setProjectId] = useState("");
  const [samples, setSamples] = useState<Item[]>([]);
  const [targetSample, setTargetSample] = useState("");
  const [saved, setSaved] = useState<SavedMeta[]>([]);
  const [listed, setListed] = useState(0);
  const fileInput = useRef<HTMLInputElement>(null);
  const guard = useRef(createRequestGuard()).current;
  const listing = useRef(createRequestGuard()).current;
  const sampleId = context?.sampleId ?? targetSample;
  const sampleLabel = context?.label ?? [projects.find(p => p.id === projectId)?.name, samples.find(s => s.id === targetSample)?.name].filter(Boolean).join(" / ");

  // Debounce large grids, but flush the latest edit before a tool or sample switch.
  useEffect(() => {
    pending.current = wb;
    const timer = setTimeout(() => {
      storeWorkbook(key, wb);
      pending.current = null;
      setMemoryOnly(memoryDrafts.has(key));
    }, 300);
    return () => clearTimeout(timer);
  }, [wb, key]);
  useEffect(() => {
    const flush = () => { if (pending.current) storeWorkbook(key, pending.current); };
    window.addEventListener("pagehide", flush);
    return () => { flush(); window.removeEventListener("pagehide", flush); };
  }, [key]);
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => { if (queue.length || wb.datasets.some(d => hasContent(d) && (!d.saved || d.dirty))) { e.preventDefault(); e.returnValue = ""; } };
    window.addEventListener("beforeunload", warn); return () => window.removeEventListener("beforeunload", warn);
  }, [wb, queue.length]);
  useEffect(() => { if (!context) api<Item[]>("/projects").then(setProjects).catch(e => setError(errorMessage(e))); }, [context]);
  // Another page may have added projects, samples or datasets. Read the lists again; the selection stays.
  const returned = useContext(WorkbookReturns);
  useEffect(() => {
    if (!returned) return;
    let live = true;
    const read = <T,>(path: string, set: (items: T[]) => void) => api<T[]>(path).then(items => { if (live) set(items); }).catch(e => { if (live) setError(errorMessage(e)); });
    if (!context) void read<Item>("/projects", setProjects);
    if (!context && projectId) void read<Item>(`/projects/${projectId}/samples`, setSamples);
    if (sampleId) setListed(n => n + 1);
    return () => { live = false; };
  }, [returned]);
  useEffect(() => {
    setSamples([]); setTargetSample("");
    let current = true;
    if (!context && projectId) api<Item[]>(`/projects/${projectId}/samples`)
      .then(items => { if (current) setSamples(items); }).catch(e => { if (current) setError(errorMessage(e)); });
    return () => { current = false; };
  }, [projectId, context]);
  useEffect(() => {
    setSaved([]);
    if (!sampleId) return;
    const current = listing.begin();
    api<SavedMeta[]>(`/v2/numeric/samples/${sampleId}/datasets`)
      .then(items => { if (current()) setSaved(items); }).catch(e => { if (current()) setError(errorMessage(e)); });
    return () => listing.invalidate();
  }, [sampleId, listing, listed]);

  const tool: WorkbookTool|null = plotting ? "plot" : rheology ? "rheology" : relaxation ? "relaxation" : thermal;
  function closeTool() {
    if (thermal) setHeld({technique:thermal, datasets:wb.datasets, active:wb.active});
    setThermal(null); setRelaxation(false); setRheology(false); setPlotting(false);
  }
  function openTool(next: WorkbookTool) {
    setRelaxation(next === "relaxation"); setRheology(next === "rheology"); setPlotting(next === "plot");
    setThermal(next === "relaxation" || next === "rheology" || next === "plot" ? null : next);
    setGuide(null); setNotice(""); setError("");
  }
  // Why the last task failed. It is still said when another tool opens right after it.
  const failure = useRef(""), waited = useRef(false);
  function toolBusy(on: boolean, why?: string) {
    if (on) failure.current = ""; else if (why) failure.current = why;
    setSeriesBusy(on);
  }
  useEffect(() => {
    // A running calculation, save or import finishes in its own tool first. Its result never lands under another technique.
    if (!request || alpha) return;
    if (seriesBusy || busy) { waited.current = true; return; }
    const failed = waited.current ? failure.current : "";
    waited.current = false;
    opened?.();
    if (request === tool) return;
    if (wb.datasets.length && !reviewing) openTool(request);
    else { closeTool(); setGuide(request); }
    if (failed) setError(`${tool ? TOOL_GUIDE[tool].label : "Workbook"} did not finish: ${failed}`);
  }, [request, seriesBusy, busy]);
  const technique = thermal ?? (held && held.datasets === wb.datasets && held.active === wb.active ? held.technique : null);

  const chosen = tool ?? guide, older = chosen === "FTIR" || chosen === "TGA" ? chosen : null;
  const active = wb.datasets.find(d => d.key === wb.active) ?? wb.datasets[0] ?? null;
  const update = (d: WbDataset) => setWb(w => ({...w, datasets: w.datasets.map(x => x.key === d.key ? d : x)}));
  const add = (d: WbDataset, replace?: string) => setWb(w => ({...w, active: d.key,
    datasets: replace && w.datasets.some(x => x.key === replace) ? w.datasets.map(x => x.key === replace ? d : x) : [...w.datasets, d]}));
  const nextTitle = (base: string) => { let n = wb.datasets.length + 1, t = `${base} ${n}`; while (wb.datasets.some(d => d.title === t)) t = `${base} ${++n}`; return t; };
  function closeDataset(d: WbDataset) {
    if (hasContent(d) && (!d.saved || d.dirty) && !window.confirm(`Close “${d.title}”? Its unsaved data will be discarded.`)) return;
    setWb(w => { const datasets = w.datasets.filter(x => x.key !== d.key);
      const relaxation = Object.fromEntries(Object.entries(w.relaxation ?? {}).filter(([k]) => k !== d.key));
      return {relaxation, datasets: datasets.map(x => x.overlays?.includes(d.key) ? {...x, overlays: x.overlays.filter(k => k !== d.key)} : x),
        active: w.active === d.key ? datasets[0]?.key ?? "" : w.active}; });
  }
  async function run(task: (isCurrent: () => boolean) => Promise<void>) {
    const isCurrent = guard.begin();
    setBusy(true); setError(""); setNotice(""); failure.current = "";
    try { await task(isCurrent); } catch (e) { if (isCurrent()) { setError(errorMessage(e)); failure.current = errorMessage(e); } } finally { if (isCurrent()) setBusy(false); }
  }

  // ---------------------------------------------------------------- import
  type SheetRead = {sheets: string[]; sheet: string | null; cells: string[][]; notes: string[]; sha256: string};
  function readSheet(file: File, sheet?: string | null) {
    const form = new FormData(); form.append("file", file); if (sheet) form.append("sheet", sheet);
    return api<SheetRead>("/v2/numeric/workbook/read", "POST", form);
  }
  async function readFile(file: File, sheet?: string): Promise<ImportSource> {
    let r = await readSheet(file, sheet);
    // Instrument files often start with a details sheet. Open the first sheet that holds a table.
    if (!sheet && !hasTable(r.cells)) for (const name of r.sheets.slice(1, 6)) {
      const next = await readSheet(file, name);
      if (hasTable(next.cells)) { r = {...next, notes: [...next.notes, `Opened “${name}”. Earlier sheets hold no data table.`]}; break; }
    }
    if (!r.cells.length && r.sheets.length < 2) throw new Error("The file contains no cells.");
    return {grid: r.cells, title: file.name.replace(/\.[^.]+$/, "") + (r.sheets.length > 1 && r.sheet ? ` · ${r.sheet}` : ""),
      source: file.name + (r.sheet ? ` · ${r.sheet}` : ""), file, sha256: r.sha256, sheets: r.sheets, sheet: r.sheet, notes: r.notes};
  }
  function openFile(file: File, sheet?: string, replace?: string) {
    return run(async isCurrent => {
      const source = await readFile(file, sheet);
      if (isCurrent()) setImporting({...source, replace});
    });
  }
  async function appendedSheets(from: ImportSource, layout: HeaderLayout, title: string): Promise<ImportSource> {
    const file = from.file!, sheet = from.sheet!;
    const parts = [{sheet, grid: from.grid}];
    for (const name of from.sheets.slice(from.sheets.indexOf(sheet) + 1)) parts.push({sheet: name, grid: (await readSheet(file, name)).cells});
    const all = appendSheets(parts, layout);
    if (all.count < 2) throw new Error("No later sheet has the same column names and units.");
    if (all.label.length > 255) throw new Error("Too many sheets to append. Import them separately.");
    return {...from, grid: all.grid, layout, title, appended: all.label};
  }
  function appendLater(from: ImportSource, layout: HeaderLayout, title: string) {
    if (!from.file || !from.sheet) return;
    return run(async isCurrent => {
      const source = await appendedSheets(from, layout, title);
      if (isCurrent()) setImporting(source);
    });
  }

  // ---------------------------------------------------------------- several files, each with its own decision
  const changeItem = (id: string, next: (i: QueueItem) => QueueItem) => setQueue(all => all.map(i => i.id === id ? next(i) : i));
  /** One unreadable file keeps its own reason and never stops the others. */
  function readQueue(items: QueueItem[], sheet?: string) {
    return run(async isCurrent => {
      for (const item of items) {
        let next: (i: QueueItem) => QueueItem;
        try { const source = {...await readFile(item.file, sheet), batch: true}; next = i => readItem(i, source); }
        catch (e) { const text = errorMessage(e); next = i => ({...i, source: sheet ? i.source : null, error: text, decision: ""}); }
        if (!isCurrent()) return;
        changeItem(item.id, next);
      }
    });
  }
  function openFiles(files: File[]) {
    if (files.length === 1 && !queue.length) return openFile(files[0]);
    const items = files.map(queueItem);
    if (!queue.length) setQueued(0);
    setQueue(all => [...all, ...items]);
    return readQueue(items);
  }
  const openSheets = wb.datasets.map(d => ({title: d.title, sha256: d.file?.sha256, sheet: d.file?.sheet}));
  /** The sheet as imported before, plus the settings the researcher accepted. Values and header cells come from the file alone. */
  async function importedSheet(source: ImportSource, grid: string[][], layout: HeaderLayout, title: string, accepted: Proposal | null) {
    let d = datasetFromGrid(grid, accepted ? {...layout, splitUnits: false} : layout, title, source.source);
    if (source.file && source.sha256) {
      d.file = {name: source.file.name, sheet: source.appended ?? source.sheet, sha256: source.sha256};
      d.sourceBase64 = await originalFile(source.file);
    }
    if (!accepted) return {d};
    d = {...withChoices(d, accepted.columns), ...(accepted.sample.value.trim() ? {sampleName: accepted.sample.value.trim()} : {})};
    const t = accepted.temperature;
    return {d, prep: t.value.trim() ? storePrep(d, {...initialPrep(d), temp: t.value.trim(), unit: t.unit}) : undefined};
  }
  const savePreps = (preps: Record<string, StoredPrep>) => setWb(w => ({...w, relaxation: {...w.relaxation, ...preps}}));
  /** The review closes, so the keyboard continues at the open sheet, or at the first control without one. */
  const focusSheet = () => setTimeout(() => (document.querySelector<HTMLElement>('.wb-tabs [aria-selected="true"]') ?? document.querySelector<HTMLElement>(".wb-start button"))?.focus(), 50);
  function importQueue() {
    return run(async isCurrent => {
      const done: QueueItem[] = [], sheets: WbDataset[] = [], preps: Record<string, StoredPrep> = {}, failed: Record<string, string> = {};
      for (const item of queue.filter(i => i.decision === "accepted" && !reviewItem(i, queue, openSheets).stop)) try {
        const {d, prep} = await importedSheet(item.source!, item.source!.grid, item.layout!, item.title.trim() || item.source!.title, item.proposal);
        sheets.push(d); done.push(item);
        if (prep) preps[d.key] = prep;
      } catch (e) { failed[item.id] = errorMessage(e); }
      if (!isCurrent()) return;
      if (sheets.length) setWb(w => ({...w, active: sheets[0].key, datasets: [...w.datasets, ...sheets], relaxation: {...w.relaxation, ...preps}}));
      for (const i of done) remember(localStorageOrNone(), i.source!.grid, i.layout!, i.proposal!.columns, new Date().toISOString());
      const rest = queue.filter(i => !done.includes(i)).map(i => failed[i.id] ? {...i, error: failed[i.id], decision: "" as const} : i);
      const total = queued + done.length, out = rest.filter(i => i.decision === "left out").map(i => i.file.name);
      // Files without a decision, or that cannot be read, stay on the screen until the researcher has dealt with them.
      const open = rest.length > out.length;
      setQueue(open ? rest : []); setQueued(open ? total : 0);
      if (!open) focusSheet();
      if (!open) setNotice(`Imported ${total} file${total === 1 ? "" : "s"}.${out.length ? ` Left out by you: ${out.join(", ")}.` : ""}`);
    });
  }
  const pasteIntoEmpty = (d: WbDataset, grid: string[][]) =>
    setImporting({grid, title: d.title, source: "Pasted data", sheets: [], sheet: null, notes: [], replace: d.key});

  // ---------------------------------------------------------------- library
  function createDestination(kind:"project"|"sample") {
    // The accepted sample name is offered when all open sheets agree on it.
    const known=[...new Set(wb.datasets.map(d=>d.sampleName??""))];
    const name=window.prompt(kind==="project"?"Project name":"Sample name",kind==="sample"&&known.length===1?known[0]:"")?.trim();
    if(!name) return;
    return run(async current=>{
      const path=kind==="project"?"/projects":"/projects/"+projectId+"/samples";
      const item=await api<Item>(path,"POST",{name});
      if(!current()) return;
      if(kind==="project") {setProjects(items=>[...items,{id:item.id,name}]);setProjectId(item.id);}
      else {setSamples(items=>[...items,{id:item.id,name}]);setTargetSample(item.id);}
    });
  }
  async function saveSheet(d: WbDataset, request_id = newRequestId()) {
    if (d.saved && !d.dirty) return d.saved.id;
    const dataset = contractDataset(d, undefined, "workbook");
    if (!dataset) throw new Error(checkDataset(d).limits.map(i => i.text).join(" "));
    if (!sampleId) { setShowLibrary(true); throw new Error("Choose a project and sample in Library to save."); }
    const rec = await api<SavedRecord>(`/v2/numeric/samples/${sampleId}/datasets`, "POST",
      {kind: "workbook", dataset, source_base64: d.sourceBase64, source_dataset_id: d.file ? d.saved?.id : undefined,
        request_id, title: d.title.trim() || "Untitled dataset"});
    setSaved(items => [...items.filter(x => x.id !== rec.id), rec]);
    setWb(w => ({...w, datasets: w.datasets.map(x => x.key === d.key && x.rev === d.rev
      ? {...x, title: rec.title, dirty: false, sourceBase64: undefined, saved: {id: rec.id, title: rec.title,
          sampleId: rec.sample_id, dataset_sha256: rec.dataset_sha256, created_at: rec.created_at}} : x)}));
    return rec.id;
  }
  function save(d: WbDataset) {
    return run(async isCurrent => {
      const check = checkDataset(d);
      await saveSheet(d);
      if (!isCurrent()) return;
      setNotice(`Saved “${d.title.trim() || "Untitled dataset"}” to ${sampleLabel || "the research library"}${check.trailingEmpty ? ` (${check.trailingEmpty} empty row${check.trailingEmpty > 1 ? "s" : ""} at the end not included)` : ""}. A saved dataset is never changed; later edits are saved as a new dataset.`);
    });
  }
  async function loadSheets(ids: string[]) {
    const sheets = await Promise.all(ids.map(async id => wb.datasets.find(d => d.saved?.id === id && !d.dirty)
      ?? datasetFromSaved(await api<SavedRecord>(`/v2/numeric/datasets/${id}`))));
    setWb(w => ({active: sheets[0].key, relaxation: w.relaxation, datasets: [...w.datasets, ...sheets.filter(s => !w.datasets.some(d => d.key === s.key))]}));
    return sheets;
  }
  function reopen(id: string) {
    const open = wb.datasets.find(d => d.saved?.id === id && !d.dirty);
    if (open) { setWb(w => ({...w, active: open.key})); return; }
    return run(async isCurrent => {
      const rec = await api<SavedRecord>(`/v2/numeric/datasets/${id}`);
      if (isCurrent()) add(datasetFromSaved(rec));
    });
  }
  function exportCsv(d: WbDataset) {
    const ds = contractDataset(d);
    if (!ds) { setError("Use Export JSON to retain incomplete columns and gaps. CSV v1 requires a complete numeric table with names and units."); return; }
    return run(async isCurrent => {
      const blob = await apiBlob("/v2/numeric/export.csv", "POST", {kind: "manual", manual: manualTable(d), display: ds.display});
      if (isCurrent()) download(blob, (d.title.trim() || "dataset").replace(/[^\w.-]+/g, "_") + ".csv");
    });
  }
  function exportJson(d: WbDataset, dataset: ContractDataset) {
    return run(async current => {
      const snapshot = d.saved && !d.dirty
        ? await api<SavedRecord>(`/v2/numeric/datasets/${d.saved.id}`)
        : {title: d.title, dataset};
      if (current()) download(new Blob([JSON.stringify(snapshot, null, 2)], {type: "application/json"}),
        (d.title.trim() || "dataset").replace(/[^\w.-]+/g, "_") + ".json");
    });
  }

  // ---------------------------------------------------------------- plot
  const overlays = wb.datasets.filter(d => active?.overlays?.includes(d.key));
  const plotReady = !!active && !!active.plot.x && active.plot.y.length > 0;
  const overlayKey = overlays.map(o => `${o.key}:${o.rev}:${o.title}:${JSON.stringify(o.columns)}`).join("|");
  const built = useMemo(() => active && plotReady ? plotDatasets(active, overlays) : {datasets: [], skipped: []},
    [active, plotReady, overlayKey]);
  const defaults = active && plotReady ? initialPlotSettings(active.plot.x!, active.plot.y, active.plot.y2, active.logY) : initialPlotSettings("", []);
  if (active?.logX) defaults.x.scale = "log";
  const plot = usePlotProperties(built.datasets, defaults, (active?.key ?? "none") + JSON.stringify(active?.plot), applied => {
    if (active) update({...active, logX: applied.x.scale === "log", logY: applied.y1.scale === "log"});
  });
  const check = useMemo(() => active ? checkDataset(active) : null, [active?.cells, active?.columns]);
  const contract = useMemo(() => active && check ? contractDataset(active, check, "workbook") : null, [check, active?.plot]);
  const status = !active ? "" : active.saved ? (active.dirty ? "Edited since saved · save as a new dataset" : "Saved in research library") : context ? "Not saved yet" : "Temporary · not saved";

  const empty = !wb.datasets.length;
  return <section className="card numeric-workspace workbook" aria-label="Workbook" data-context={context ? "research" : "quick"}>
    <fieldset className="sr-toolbar" disabled={seriesBusy}>
    <div className="wb-toolbar" role="toolbar" aria-label="Workbook actions">
      {tool && <><button className="subtle" onClick={closeTool}>← Back to workbook</button>
        <button className="subtle" title={"Import, paste or type data, then return to " + TOOL_GUIDE[tool].label} onClick={() => {closeTool();setGuide(tool);}}>+ Add data</button></>}
      {!tool && <>
      <button className="subtle" disabled={busy || reviewing} onClick={() => add(emptyDataset(nextTitle("Dataset")))}>+ New dataset</button>
      <button className="subtle" disabled={busy || reviewing} onClick={() => setImporting({grid: [], title: nextTitle("Pasted data"), source: "Pasted data", sheets: [], sheet: null, notes: []})}>Paste data…</button>
      <button className="subtle" disabled={busy || reviewing} onClick={() => fileInput.current?.click()}>Open CSV / Excel…</button>
      {!alpha && <>
        <span className="wb-group" aria-hidden="true">Analyse</span>
        <button className="subtle" disabled={busy || reviewing} onClick={() => openTool("relaxation")}>Stress relaxation</button>
        {(["DMA","DSC","TGA","FTIR"] as const).map(name => <button key={name} className="subtle" disabled={busy || reviewing} onClick={() => openTool(name)}>{name}</button>)}
        <button className="subtle" disabled={busy || reviewing} onClick={() => openTool("rheology")}>Rheology</button>
        <span className="wb-group" aria-hidden="true">Plot</span>
        <button className="subtle" disabled={busy || reviewing || !wb.datasets.length} title="Plot any columns: curves, bars, histograms, error bars and up to three Y axes"
          onClick={() => openTool("plot")}>Plot columns</button>
      </>}
      </>}
      <input ref={fileInput} type="file" multiple hidden aria-label="Open data file" accept=".csv,.tsv,.txt,.xlsx,.xls"
        onChange={e => { const f = Array.from(e.target.files ?? []); e.target.value = ""; if (f.length) openFiles(f); }}/>
      <button className={"subtle" + (showLibrary ? " active" : "")} aria-expanded={showLibrary} onClick={() => setShowLibrary(v => !v)}>Library</button>
      <span className="wb-context">{context ? <>Research · <strong>{context.label}</strong></> : sampleId ? <>Save to <strong>{sampleLabel}</strong></> : "Quick Analysis · temporary until saved"}</span>
    </div>
    {error && <div className="error" role="alert">{error}<button aria-label="Dismiss" onClick={() => setError("")}>×</button></div>}
    {notice && <p className="success" role="status">{notice}</p>}
    {busy && <p className="loading">Working…</p>}
    {request && request !== tool && (busy || seriesBusy) && <p className="loading" role="status">Opens {TOOL_GUIDE[request].label} when the running calculation is finished…</p>}
    {memoryOnly && <p className="warning" role="alert">Browser storage is full or unavailable. Save your data before refreshing or closing this tab.</p>}

    {showLibrary && <div className="wb-library" aria-label="Research library">
      {!context && <div className="controls">
        <label className="field">Project<select aria-label="Library project" value={projectId} disabled={busy} onChange={e => setProjectId(e.target.value)}>
          <option value="">Choose project</option>{projects.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
        <label className="field">Sample<select aria-label="Library sample" value={targetSample} disabled={busy || !projectId} onChange={e => setTargetSample(e.target.value)}>
          <option value="">Choose sample</option>{samples.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
        <button className="subtle" disabled={busy} onClick={()=>createDestination("project")}>New project</button>
        <button className="subtle" disabled={busy||!projectId} onClick={()=>createDestination("sample")}>New sample</button>
        <p className="hint">Saving needs a project and a sample. The same ones appear in Research Workspace.</p>
      </div>}
      {sampleId ? <>
        <h3>Saved datasets in {sampleLabel || "this sample"}</h3>
        {saved.length ? <ul className="wb-saved">{saved.map(s => <li key={s.id}><button className="link-button" disabled={busy || reviewing} onClick={() => reopen(s.id)}>{s.title}</button>
          <small> · {new Date(s.created_at).toLocaleString()}</small></li>)}</ul> : <p className="muted">No saved datasets yet.</p>}
      </> : null}
    </div>}

    </fieldset>
    {!alpha && <WorkbookThermal visible={!!thermal&&thermal!=="FTIR"} technique={technique==="FTIR"?null:technique} datasets={wb.datasets} active={wb.active} sampleId={sampleId}
      initialId={revision?.technique==="FTIR"?undefined:revision?.id} consumed={consumed}
      setBusy={toolBusy} updateSheet={update} saveSheet={saveSheet} loadSheets={loadSheets}
      chooseLibrary={()=>setShowLibrary(true)} edit={key=>{closeTool();setHeld(h=>h&&{...h,active:key});setWb(w=>({...w,active:key}));}}/>}
    {!alpha && <WorkbookFtir visible={thermal==="FTIR"} datasets={wb.datasets} active={wb.active} sampleId={sampleId}
      initialId={revision?.technique==="FTIR"?revision.id:undefined} consumed={consumed} setBusy={toolBusy} updateSheet={update}
      saveSheet={saveSheet} loadSheets={loadSheets} chooseLibrary={()=>setShowLibrary(true)} edit={key=>{setWb(w=>({...w,active:key}));setThermal(null);}}/>}
    {!alpha && <WorkbookRelaxation visible={relaxation} datasets={wb.datasets} active={wb.active}
      preps={wb.relaxation ?? {}} savePreps={savePreps}
      sampleId={sampleId} updateSheet={update} saveSheet={saveSheet} loadSheets={loadSheets} setBusy={toolBusy}
      chooseLibrary={() => setShowLibrary(true)} edit={key => {setWb(w => ({...w, active:key})); setRelaxation(false);}}/>}
    {!alpha && <WorkbookRheology visible={rheology} datasets={wb.datasets} active={wb.active} sampleId={sampleId}
      setBusy={toolBusy} updateSheet={update} saveSheet={saveSheet} loadSheets={loadSheets}
      chooseLibrary={()=>setShowLibrary(true)} edit={key=>{setWb(w=>({...w,active:key}));setRheology(false);}}/>}
    {plotting && <PlotBuilder datasets={wb.datasets} active={wb.active} draft={wb.plotDraft} setDraft={plotDraft=>setWb(w=>({...w,plotDraft}))}/>}
    {older && openOlder && <p className="hint">{older === "FTIR" ? "A saved FTIR session, a .dpt, .dat, .prn or .asc file, or a spectrum in µm?" : "A file with a gas column, or the legacy onset rule?"}{" "}
      <button className="link-button" disabled={busy || seriesBusy} onClick={() => openOlder(older)}>Open the older {older} viewer</button></p>}
    {!tool && <>
    {guide && <div className="wb-guide" role="note" aria-label="Next step">
      <p><strong>{TOOL_GUIDE[guide].label}</strong> · {empty ? "add your data first. " : ""}{TOOL_GUIDE[guide].needs} Check names and units before you continue.</p>
      <button className="primary" disabled={empty || busy || reviewing} onClick={() => openTool(guide)}>Continue to {TOOL_GUIDE[guide].label} →</button>
      {guide !== "plot" && <button className="link-button" disabled={busy || reviewing} onClick={() => {openTool(guide); setShowLibrary(true);}}>Open a saved result</button>}
      <button className="link-button" onClick={() => setGuide(null)}>Hide</button>
    </div>}
    {importing && <WorkbookImport source={importing} busy={busy} onCancel={() => { guard.invalidate(); setBusy(false); setImporting(null); setError(""); }}
      onSheet={sheet => importing.file && openFile(importing.file, sheet, importing.replace)}
      onAppend={(layout, title) => appendLater(importing, layout, title)}
      onCreate={(grid, layout, title, accepted) => run(async current => {
        const {d, prep} = await importedSheet(importing, grid, layout, title, accepted);
        if (!current()) return;
        add(d, importing.replace); setImporting(null);
        if (prep) savePreps({[d.key]: prep});
        if (accepted) remember(localStorageOrNone(), grid, layout, accepted.columns, new Date().toISOString());
      })}/>}
    {queue.length > 0 && <WorkbookBatchImport items={queue} setItems={setQueue} open={openSheets} busy={busy} imported={queued}
      onRead={(id, sheet) => { const item = queue.find(i => i.id === id); if (item) readQueue([item], sheet); }}
      onAppend={(id, layout, title) => { const from = queue.find(i => i.id === id)?.source; if (from) run(async current => {
        const source = await appendedSheets(from, layout, title); if (current()) changeItem(id, i => readItem(i, source)); }); }}
      onAdd={() => fileInput.current?.click()} onImport={importQueue}
      onClose={() => { guard.invalidate(); setBusy(false); setQueue([]); setQueued(0); setError(""); focusSheet(); }}/>}

    {empty && !reviewing && !busy && <div className="wb-start">
      <h2>Start a workbook</h2>
      <p className="muted">Bring in numeric data, then plot it straight away. Each column has a name, a physical quantity and a unit that you define; nothing is guessed.</p>
      <div className="studio-techniques">
        <button className="studio-technique" onClick={() => setImporting({grid: [], title: nextTitle("Pasted data"), source: "Pasted data", sheets: [], sheet: null, notes: []})}><strong>Paste from Excel or Origin</strong><span>Copy cells, then paste them here</span></button>
        <button className="studio-technique" onClick={() => fileInput.current?.click()}><strong>Open CSV or Excel files</strong><span>.csv, .txt, .xlsx, .xls · one or several at once</span></button>
        <button className="studio-technique" onClick={() => add(emptyDataset(nextTitle("Dataset")))}><strong>Empty dataset</strong><span>Type values into a new table</span></button>
        <button className="studio-technique" onClick={() => setShowLibrary(true)}><strong>Open from library</strong><span>Reopen a saved dataset</span></button>
      </div>
    </div>}

    {!empty && !reviewing && <nav className="wb-tabs" aria-label="Datasets" role="tablist">
      {wb.datasets.map(d => <span key={d.key} className={"wb-tab" + (active?.key === d.key ? " active" : "")}>
        <button role="tab" aria-selected={active?.key === d.key} onClick={() => setWb(w => ({...w, active: d.key}))}>
          {d.title || "Untitled"}{(!d.saved || d.dirty) && hasContent(d) ? <span className="wb-dot" title="Not saved">•</span> : null}</button>
        <button className="wb-close" disabled={busy} aria-label={`Close ${d.title}`} onClick={() => closeDataset(d)}>×</button></span>)}
    </nav>}

    {active && !reviewing && <>
      <div className="wb-head">
        <label className="field wb-title">Dataset name<input aria-label="Dataset name" value={active.title} maxLength={200}
          onChange={e => update({...active, title: e.target.value, rev: active.rev + 1, dirty: true})}/></label>
        <span className="wb-meta">{active.cells.length} rows × {active.columns.length} columns · {active.source}
          {active.saved && active.file && <> · <a title={active.file.sha256} download={active.file.name}
            href={`/api/v2/numeric/datasets/${active.saved.id}/source`}>Original file</a></>}
          <br/><StatusLabel status={active.saved && !active.dirty ? "current" : "draft"}/> <span className={active.saved && !active.dirty ? "ok-text" : "warn-text"}>{status}</span></span>
        <div className="wb-actions">
          <button className="primary" disabled={busy || (!!active.saved && !active.dirty)} onClick={() => save(active)}
            title={sampleId ? `Save into ${sampleLabel}` : "Choose a project and sample first"}>{active.saved && !active.dirty ? "Saved" : "Save to library"}</button>
          <button className="subtle" disabled={busy} title="CSV template v1 includes names, units and values. Save to the library to keep physical quantities." onClick={() => exportCsv(active)}>Export CSV</button>
          <button className="subtle" disabled={busy || !contract} title="Include stable IDs, units, quantities, original values and gaps" onClick={() => contract && exportJson(active, contract)}>Export JSON</button>
        </div>
      </div>

      <div className="wb-body">
        <div className="wb-data">
          <WorkbookGrid key={active.key} dataset={active} onChange={update} onPasteIntoEmpty={grid => pasteIntoEmpty(active, grid)}/>
          {check && <div className="wb-checks" aria-label="Dataset check">
            {check.info.length > 0 && <p className="hint">Set quantities and units only for the columns you want to analyse.</p>}
            {check.bad > 0 && <p className="hint">{check.bad} missing or nonnumeric cells. Save or export JSON to keep gaps.</p>}
            {check.limits.map(i => <p className="warning" key={i.text}>{i.text}</p>)}
          </div>}
        </div>
        <div className="wb-plot" aria-label="Plot preview">
          <div className="wb-plot-picks">
            <label className="field">X<select aria-label="X column" value={active.plot.x ?? ""} onChange={e => update(setRole(active, e.target.value, "x"))}>
              {!active.plot.x && <option value="">Choose X</option>}
              {active.columns.map((c, j) => <option key={c.key} value={c.key}>{columnLabel(c, j)}{c.unit ? ` (${c.unit})` : ""}</option>)}</select></label>
            <fieldset className="wb-ys"><legend>Y (left axis)</legend>
              {active.columns.map((c, j) => c.key === active.plot.x ? null : <label key={c.key} className="axis-trace">
                <input type="checkbox" aria-label={`Y ${columnLabel(c, j)}`} checked={active.plot.y.includes(c.key)}
                  onChange={e => update(setRole(active, c.key, e.target.checked ? "y" : ""))}/>{columnLabel(c, j)}</label>)}
            </fieldset>
          </div>
          {wb.datasets.length > 1 && <details className="wb-overlay"><summary>Overlay other datasets ({overlays.length})</summary>
            {wb.datasets.filter(d => d.key !== active.key).map(d => <label key={d.key} className="axis-trace">
              <input type="checkbox" aria-label={`Overlay ${d.title}`} checked={!!active.overlays?.includes(d.key)}
                onChange={e => update({...active, overlays: e.target.checked ? [...(active.overlays ?? []), d.key] : active.overlays?.filter(k => k !== d.key)})}/>{d.title}</label>)}
            <p className="hint">Match by quantity, then name. Compatible units convert for display only.</p>
          </details>}
          {built.skipped.map(s => <p className="warning" key={s}>Not overlaid · {s}</p>)}
          {plotReady ? <>
            <div className="wb-quick-scale">{(["x", "y1"] as const).map(k => <label key={k} className="axis-trace">
              <input type="checkbox" aria-label={`Log ${k === "x" ? "X" : "Y"}`} checked={plot.applied[k].scale === "log"}
                onChange={e => plot.apply({...plot.draft, [k]: {...plot.draft[k], scale: e.target.checked ? "log" : "linear", rangeMode: "auto", min: "", max: ""}})}/>
              Log {k === "x" ? "X" : "Y"}</label>)}</div>
            {plot.view.errors.length ? <div className="warning" role="alert">{plot.view.errors.join(" ")} Check the column units or assign a different quantity to Y right.</div>
              : <ScientificPlot controller={plot} filename={(active.title || "dataset").replace(/[^\w.-]+/g, "_")}/>}
            {!plot.view.errors.length && <SendToStudio capture={()=>workbookTransfer(wb.datasets,built.datasets,plot)}/>}
            <AxisProperties controller={plot} datasets={built.datasets} collapsed fixedVariables/>
          </> : <p className="muted wb-plot-empty">Choose an X column and at least one left Y column. Assign additional signals to Y right in the table.</p>}
          <p className="hint">Hover for values and source rows. Use the camera icon to download SVG.</p>
        </div>
      </div>

      {alpha && <details className="wb-analysis">
        <summary>Analysis · Stress relaxation fit (KWW / Maxwell)</summary>
        {contract ? <NumericRelaxationFit key={active.key + ":" + active.rev} dataset={contract} savedDatasetId={active.saved && !active.dirty ? active.saved.id : null}/>
          : <p className="hint">See the workbook size limits under the table.</p>}
      </details>}
    </>}
    </>}
  </section>;
}
