import {useEffect, useMemo, useRef, useState} from "react";
import AxisProperties, {usePlotProperties} from "./AxisProperties";
import ScientificPlot from "./ScientificPlot";
import {initialPlotSettings} from "./axisControls";
import {api, apiBlob, errorMessage} from "./api";
import {createRequestGuard} from "./requestGuard";
import NumericRelaxationFit from "./NumericRelaxationFit";
import WorkbookGrid from "./WorkbookGrid";
import WorkbookImport, {type ImportSource} from "./WorkbookImport";
import {type ContractDataset, type WbDataset, type Workbook, checkDataset, columnLabel, contractDataset, datasetFromGrid,
  datasetFromSaved, displayMapping, emptyDataset, manualTable, plotDatasets, setRole} from "./workbookModel";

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
function loadWorkbook(key: string): Workbook {
  try { const raw = sessionStorage.getItem(key); if (raw) { const wb = JSON.parse(raw); if (Array.isArray(wb?.datasets)) return wb; } } catch { /* start empty */ }
  return {datasets: [], active: "", overlay: []};
}
function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob), a = document.createElement("a");
  a.href = url; a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
}
const hasContent = (d: WbDataset) => d.cells.some(r => r.some(c => c.trim())) || d.columns.some(c => c.name.trim());

export default function NumericWorkspace({context}: {context: NumericContext}) {
  const key = storageKey(context);
  const [wb, setWb] = useState<Workbook>(() => loadWorkbook(key));
  const [importing, setImporting] = useState<ImportSource | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [showLibrary, setShowLibrary] = useState(false);
  const [projects, setProjects] = useState<Item[]>([]);
  const [projectId, setProjectId] = useState("");
  const [samples, setSamples] = useState<Item[]>([]);
  const [targetSample, setTargetSample] = useState("");
  const [saved, setSaved] = useState<SavedMeta[]>([]);
  const fileInput = useRef<HTMLInputElement>(null);
  const guard = useRef(createRequestGuard()).current;
  const sampleId = context?.sampleId ?? targetSample;
  const sampleLabel = context?.label ?? [projects.find(p => p.id === projectId)?.name, samples.find(s => s.id === targetSample)?.name].filter(Boolean).join(" / ");

  // Temporary work survives switching tools and datasets (browser-tab session storage, never the library).
  useEffect(() => { const t = setTimeout(() => { try { sessionStorage.setItem(key, JSON.stringify(wb)); } catch { /* too large: kept in memory */ } }, 300); return () => clearTimeout(t); }, [wb, key]);
  useEffect(() => {
    if (context) return;
    const warn = (e: BeforeUnloadEvent) => { if (wb.datasets.some(d => hasContent(d) && (!d.saved || d.dirty))) { e.preventDefault(); e.returnValue = ""; } };
    window.addEventListener("beforeunload", warn); return () => window.removeEventListener("beforeunload", warn);
  }, [wb, context]);
  useEffect(() => { if (!context) api<Item[]>("/projects").then(setProjects).catch(e => setError(errorMessage(e))); }, [context]);
  useEffect(() => {
    setSamples([]); setTargetSample("");
    if (!context && projectId) api<Item[]>(`/projects/${projectId}/samples`).then(setSamples).catch(e => setError(errorMessage(e)));
  }, [projectId, context]);
  const refreshSaved = (id = sampleId) => id ? api<SavedMeta[]>(`/v2/numeric/samples/${id}/datasets`).then(setSaved) : Promise.resolve(setSaved([]));
  useEffect(() => { refreshSaved().catch(e => setError(errorMessage(e))); }, [sampleId]);

  const active = wb.datasets.find(d => d.key === wb.active) ?? wb.datasets[0] ?? null;
  const update = (d: WbDataset) => setWb(w => ({...w, datasets: w.datasets.map(x => x.key === d.key ? d : x)}));
  const add = (d: WbDataset, replace?: string) => setWb(w => ({...w, active: d.key,
    datasets: replace && w.datasets.some(x => x.key === replace) ? w.datasets.map(x => x.key === replace ? d : x) : [...w.datasets, d]}));
  const nextTitle = (base: string) => { let n = wb.datasets.length + 1, t = `${base} ${n}`; while (wb.datasets.some(d => d.title === t)) t = `${base} ${++n}`; return t; };
  function closeDataset(d: WbDataset) {
    if (hasContent(d) && (!d.saved || d.dirty) && !window.confirm(`Close “${d.title}”? Its unsaved data will be discarded.`)) return;
    setWb(w => { const datasets = w.datasets.filter(x => x.key !== d.key);
      return {datasets, active: w.active === d.key ? datasets[0]?.key ?? "" : w.active, overlay: w.overlay.filter(k => k !== d.key)}; });
  }
  async function run(task: (isCurrent: () => boolean) => Promise<void>) {
    const isCurrent = guard.begin();
    setBusy(true); setError(""); setNotice("");
    try { await task(isCurrent); } catch (e) { if (isCurrent()) setError(errorMessage(e)); } finally { if (isCurrent()) setBusy(false); }
  }

  // ---------------------------------------------------------------- import
  function openFile(file: File, sheet?: string, replace?: string) {
    return run(async isCurrent => {
      const form = new FormData(); form.append("file", file); if (sheet) form.append("sheet", sheet);
      const r = await api<{sheets: string[]; sheet: string | null; cells: string[][]; notes: string[]}>("/v2/numeric/workbook/read", "POST", form);
      if (!isCurrent()) return;
      if (!r.cells.length) throw new Error(`${sheet ? `Sheet “${sheet}”` : "The file"} contains no cells.`);
      setImporting({grid: r.cells, title: file.name.replace(/\.[^.]+$/, "") + (r.sheets.length > 1 && r.sheet ? ` · ${r.sheet}` : ""),
        source: file.name + (r.sheet ? ` · ${r.sheet}` : ""), file, sheets: r.sheets, sheet: r.sheet, notes: r.notes, replace});
    });
  }
  const pasteIntoEmpty = (d: WbDataset, grid: string[][]) =>
    setImporting({grid, title: d.title, source: "Pasted data", sheets: [], sheet: null, notes: [], replace: d.key});

  // ---------------------------------------------------------------- library
  function save(d: WbDataset) {
    const check = checkDataset(d);
    if (check.blocking.length) { setError("This dataset cannot be saved yet: " + check.blocking.map(i => i.text).join(" ")); return; }
    if (!sampleId) { setShowLibrary(true); setError("Choose the project and sample to save into (Library panel)."); return; }
    const display = displayMapping(d);
    const target = {sampleId, label: sampleLabel};
    return run(async isCurrent => {
      const rec = await api<SavedRecord>(`/v2/numeric/samples/${target.sampleId}/datasets`, "POST",
        {kind: "manual", manual: manualTable(d), display, request_id: newRequestId(), title: d.title.trim() || "Untitled dataset"});
      await refreshSaved(target.sampleId);
      if (!isCurrent()) return;
      setWb(w => ({...w, datasets: w.datasets.map(x => x.key === d.key && x.rev === d.rev
        ? {...x, title: rec.title, dirty: false, saved: {id: rec.id, title: rec.title, sampleId: target.sampleId, dataset_sha256: rec.dataset_sha256, created_at: rec.created_at}} : x)}));
      setNotice(`Saved “${rec.title}” to ${target.label || "the research library"}${check.trailingEmpty ? ` (${check.trailingEmpty} empty row${check.trailingEmpty > 1 ? "s" : ""} at the end not included)` : ""}. A saved dataset is never changed; later edits are saved as a new dataset.`);
    });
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
    if (!ds) { setError("Export needs every column named with a unit and every cell a number: " + checkDataset(d).blocking.map(i => i.text).join(" ")); return; }
    return run(async isCurrent => {
      const blob = await apiBlob("/v2/numeric/export.csv", "POST", {kind: "manual", manual: manualTable(d), display: ds.display});
      if (isCurrent()) download(blob, (d.title.trim() || "dataset").replace(/[^\w.-]+/g, "_") + ".csv");
    });
  }

  // ---------------------------------------------------------------- plot
  const overlays = wb.datasets.filter(d => active && d.key !== active.key && wb.overlay.includes(d.key));
  const plotReady = !!active && !!active.plot.x && active.plot.y.length + active.plot.y2.length > 0;
  const overlayKey = overlays.map(o => `${o.key}:${o.rev}:${o.title}:${JSON.stringify(o.columns)}`).join("|");
  const built = useMemo(() => active && plotReady ? plotDatasets(active, overlays) : {datasets: [], skipped: []},
    [active, plotReady, overlayKey]);
  const defaults = useMemo(() => active && plotReady ? initialPlotSettings(active.plot.x!, active.plot.y, active.plot.y2) : initialPlotSettings("", []),
    [active?.key, JSON.stringify(active?.plot)]);
  const plot = usePlotProperties(built.datasets, defaults, (active?.key ?? "none") + JSON.stringify(active?.plot) + overlays.map(o => o.key).join(","));
  const check = active ? checkDataset(active) : null;
  const contract = active ? contractDataset(active) : null;
  const status = !active ? "" : active.saved ? (active.dirty ? "Edited since saved · save as a new dataset" : "Saved in research library") : context ? "Not saved yet" : "Temporary · not saved";

  const empty = !wb.datasets.length;
  return <section className="card numeric-workspace workbook" aria-label="Workbook" data-context={context ? "research" : "quick"}>
    <div className="wb-toolbar" role="toolbar" aria-label="Workbook actions">
      <button className="subtle" onClick={() => add(emptyDataset(nextTitle("Dataset")))}>+ New dataset</button>
      <button className="subtle" onClick={() => setImporting({grid: [], title: nextTitle("Pasted data"), source: "Pasted data", sheets: [], sheet: null, notes: []})}>Paste data…</button>
      <button className="subtle" onClick={() => fileInput.current?.click()}>Open CSV / Excel…</button>
      <input ref={fileInput} type="file" hidden aria-label="Open data file" accept=".csv,.tsv,.txt,.xlsx,.xls"
        onChange={e => { const f = e.target.files?.[0]; e.target.value = ""; if (f) openFile(f); }}/>
      <button className={"subtle" + (showLibrary ? " active" : "")} aria-expanded={showLibrary} onClick={() => setShowLibrary(v => !v)}>Library</button>
      <span className="wb-context">{context ? <>Research · <strong>{context.label}</strong></> : <>Quick Analysis · temporary until saved</>}</span>
    </div>
    {error && <div className="error" role="alert">{error}<button aria-label="Dismiss" onClick={() => setError("")}>×</button></div>}
    {notice && <p className="success" role="status">{notice}</p>}
    {busy && <p className="loading">Working…</p>}

    {showLibrary && <div className="wb-library" aria-label="Research library">
      {!context && <div className="controls">
        <label className="field">Project<select aria-label="Library project" value={projectId} onChange={e => setProjectId(e.target.value)}>
          <option value="">Choose project</option>{projects.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
        <label className="field">Sample<select aria-label="Library sample" value={targetSample} disabled={!projectId} onChange={e => setTargetSample(e.target.value)}>
          <option value="">Choose sample</option>{samples.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
        <p className="hint">Saving needs a project and a sample. Create them in Research Workspace → Data Explorer.</p>
      </div>}
      {sampleId ? <>
        <h3>Saved datasets in {sampleLabel || "this sample"}</h3>
        {saved.length ? <ul className="wb-saved">{saved.map(s => <li key={s.id}><button className="link-button" onClick={() => reopen(s.id)}>{s.title}</button>
          <small> · {new Date(s.created_at).toLocaleString()}</small></li>)}</ul> : <p className="muted">No saved datasets yet.</p>}
      </> : null}
    </div>}

    {importing && <WorkbookImport source={importing} onCancel={() => setImporting(null)}
      onSheet={sheet => importing.file && openFile(importing.file, sheet, importing.replace)}
      onCreate={(grid, layout, title) => { add(datasetFromGrid(grid, layout, title, importing.source), importing.replace); setImporting(null); setNotice(""); }}/>}

    {empty && !importing && <div className="wb-start">
      <h2>Start a workbook</h2>
      <p className="muted">Bring in numeric data, then plot it straight away. Each column has a name, a physical quantity and a unit that you define; nothing is guessed.</p>
      <div className="studio-techniques">
        <button className="studio-technique" onClick={() => setImporting({grid: [], title: nextTitle("Pasted data"), source: "Pasted data", sheets: [], sheet: null, notes: []})}><strong>Paste from Excel or Origin</strong><span>Copy cells, then paste them here</span></button>
        <button className="studio-technique" onClick={() => fileInput.current?.click()}><strong>Open CSV or Excel file</strong><span>.csv, .txt, .xlsx, .xls · choose the sheet</span></button>
        <button className="studio-technique" onClick={() => add(emptyDataset(nextTitle("Dataset")))}><strong>Empty dataset</strong><span>Type values into a new table</span></button>
        <button className="studio-technique" onClick={() => setShowLibrary(true)}><strong>Open from library</strong><span>Reopen a saved dataset</span></button>
      </div>
    </div>}

    {!empty && <nav className="wb-tabs" aria-label="Datasets" role="tablist">
      {wb.datasets.map(d => <span key={d.key} className={"wb-tab" + (active?.key === d.key ? " active" : "")}>
        <button role="tab" aria-selected={active?.key === d.key} onClick={() => setWb(w => ({...w, active: d.key}))}>
          {d.title || "Untitled"}{(!d.saved || d.dirty) && hasContent(d) ? <span className="wb-dot" title="Not saved">•</span> : null}</button>
        <button className="wb-close" aria-label={`Close ${d.title}`} onClick={() => closeDataset(d)}>×</button></span>)}
    </nav>}

    {active && <>
      <div className="wb-head">
        <label className="field wb-title">Dataset name<input aria-label="Dataset name" value={active.title} maxLength={200}
          onChange={e => update({...active, title: e.target.value, dirty: active.saved ? true : active.dirty})}/></label>
        <span className="wb-meta">{active.cells.length} rows × {active.columns.length} columns · {active.source}<br/><span className={active.saved && !active.dirty ? "ok-text" : "warn-text"}>{status}</span></span>
        <div className="wb-actions">
          <button className="primary" disabled={busy || (!!active.saved && !active.dirty)} onClick={() => save(active)}
            title={sampleId ? `Save into ${sampleLabel}` : "Choose a project and sample first"}>{active.saved && !active.dirty ? "Saved" : "Save to library"}</button>
          <button className="subtle" disabled={busy} onClick={() => exportCsv(active)}>Export CSV</button>
        </div>
      </div>
      {!context && !sampleId && (!active.saved || active.dirty) && <p className="hint">To save, open <button className="link-button" onClick={() => setShowLibrary(true)}>Library</button> and choose a project and sample.</p>}

      <div className="wb-body">
        <div className="wb-data">
          <WorkbookGrid dataset={active} onChange={update} onPasteIntoEmpty={grid => pasteIntoEmpty(active, grid)}/>
          {check && <div className="wb-checks" aria-label="Dataset check">
            {check.info.length > 0 && <p className="hint">Physical quantity not defined for {check.info.map(i => "“" + i.text + "”").join(", ")}. Plotting works without it; define it before scientific analysis.</p>}
            {check.blocking.length > 0 && <ul className="wb-issues">{check.blocking.map(i => <li key={i.text}>{i.text}</li>)}</ul>}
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
              <input type="checkbox" aria-label={`Overlay ${d.title}`} checked={wb.overlay.includes(d.key)}
                onChange={e => setWb(w => ({...w, overlay: e.target.checked ? [...w.overlay, d.key] : w.overlay.filter(k => k !== d.key)}))}/>{d.title}</label>)}
            <p className="hint">Columns are matched by their physical quantity, otherwise by name. Units of the same kind (e.g. MPa and GPa) are converted for display only.</p>
          </details>}
          {built.skipped.map(s => <p className="warning" key={s}>Not overlaid · {s}</p>)}
          {plotReady ? <>
            <div className="wb-quick-scale">{(["x", "y1"] as const).map(k => <label key={k} className="axis-trace">
              <input type="checkbox" aria-label={`Log ${k === "x" ? "X" : "Y"}`} checked={plot.applied[k].scale === "log"}
                onChange={e => plot.apply({...plot.draft, [k]: {...plot.draft[k], scale: e.target.checked ? "log" : "linear", rangeMode: "auto", min: "", max: ""}})}/>
              Log {k === "x" ? "X" : "Y"}</label>)}</div>
            <ScientificPlot controller={plot} filename={(active.title || "dataset").replace(/[^\w.-]+/g, "_")}/>
            <AxisProperties controller={plot} datasets={built.datasets} collapsed/>
          </> : <p className="muted wb-plot-empty">Choose an X column and at least one Y column to plot.</p>}
          <p className="hint">Hover over the plot to read values and their source row. Right axis, log scales, ranges and units: Axis Properties. SVG: camera button.</p>
        </div>
      </div>

      <details className="wb-analysis">
        <summary>Analysis · Stress relaxation fit (KWW / Maxwell)</summary>
        {contract ? <NumericRelaxationFit key={active.key + ":" + active.rev} dataset={contract} savedDatasetId={active.saved && !active.dirty ? active.saved.id : null}/>
          : <p className="hint">Analysis needs every column named with an explicit unit and every cell a number. See the checks under the table.</p>}
      </details>
    </>}
  </section>;
}
