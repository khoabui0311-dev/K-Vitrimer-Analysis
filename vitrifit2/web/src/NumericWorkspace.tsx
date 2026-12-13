import {useEffect, useMemo, useRef, useState} from "react";
import AxisProperties, {usePlotProperties} from "./AxisProperties";
import ScientificPlot from "./ScientificPlot";
import {initialPlotSettings, type PlotDataset} from "./axisControls";
import {api, apiBlob, errorMessage} from "./api";
import {createRequestGuard} from "./requestGuard";
import NumericRelaxationFit from "./NumericRelaxationFit";

/** CHP-ASSEMBLY-01 (M1): ONE generic numeric workspace for both entrances.
 * Quick Analysis opens it without context (nothing is written until a project/sample is chosen to save);
 * Research opens it with the selected sample. Same input routes, same server contract, same plot. */
type Column = {id: string; name: string; unit: string};
type Display = {x: string; y1: string; y2: string | null};
export type NumericDataset = {format: string; columns: Column[]; rows: number[][]; display: Display};
type Saved = {id: string; title: string; input_kind: string; source_name: string | null; source_sha256: string;
  dataset_sha256: string; created_at: string; dataset?: NumericDataset};
type Item = {id: string; name: string};
type Kind = "paste" | "manual" | "template";
export type NumericContext = {sampleId: string; label: string} | null;

const newRequestId = () => (crypto.randomUUID?.() ?? String(Date.now()) + Math.random().toString(16).slice(2)).replace(/[^A-Za-z0-9_-]/g, "");
const emptyManual = () => ({names: ["", ""], units: ["", ""], cells: [["", ""], ["", ""]]});

function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob), a = document.createElement("a");
  a.href = url; a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function NumericWorkspace({context}: {context: NumericContext}) {
  const [kind, setKind] = useState<Kind>("paste");
  const [text, setText] = useState("");
  const [manual, setManual] = useState(emptyManual);
  // Only the file chosen in the CSV picker now on screen: leaving CSV mode drops it, so the remounted empty picker never reuses an old upload.
  const [file, setFile] = useState<File | null>(null);
  // The exact input that was checked; any edit clears it, so a save always matches what is plotted.
  const [checked, setChecked] = useState<{kind: Kind; text?: string; manual?: typeof manual; file?: File; requestId: string} | null>(null);
  const [dataset, setDataset] = useState<NumericDataset | null>(null);
  const [display, setDisplay] = useState<Display | null>(null);
  const [opened, setOpened] = useState<Saved | null>(null);
  const [title, setTitle] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState<Saved[]>([]);
  const [projects, setProjects] = useState<Item[]>([]);
  const [projectId, setProjectId] = useState("");
  const [samples, setSamples] = useState<Item[]>([]);
  const [targetSample, setTargetSample] = useState("");
  const sampleId = context?.sampleId ?? targetSample;

  const refreshSaved = () => context ? api<Saved[]>(`/v2/numeric/samples/${context.sampleId}/datasets`).then(setSaved) : Promise.resolve();
  useEffect(() => { setSaved([]); refreshSaved().catch(e => setError(errorMessage(e))); }, [context?.sampleId]);
  useEffect(() => { if (!context) api<Item[]>("/projects").then(setProjects).catch(e => setError(errorMessage(e))); }, [context]);
  useEffect(() => {
    setSamples([]); setTargetSample("");
    if (!context && projectId) api<Item[]>(`/projects/${projectId}/samples`).then(setSamples).catch(e => setError(errorMessage(e)));
  }, [projectId, context]);

  // CHP-ASSEMBLY-01-R: every input or mode edit invalidates pending requests; only the latest request,
  // made from the input as it was when the request started, may set the plot, save or export state.
  const guard = useRef(createRequestGuard()).current;
  function edited() {
    guard.invalidate();
    setChecked(null); setDataset(null); setDisplay(null); setOpened(null); setNotice(""); setError(""); setBusy(false);
  }
  async function run(task: (isCurrent: () => boolean) => Promise<void>) {
    const isCurrent = guard.begin();
    setBusy(true); setError(""); setNotice("");
    try { await task(isCurrent); } catch (e) { if (isCurrent()) setError(errorMessage(e)); } finally { if (isCurrent()) setBusy(false); }
  }
  function check() {
    // Snapshot the input now: this exact snapshot is what is previewed, and later saved or exported.
    const input = {kind, text, manual: structuredClone(manual), file: file ?? undefined, requestId: newRequestId()};
    return run(async isCurrent => {
      let ds: NumericDataset;
      if (input.kind === "template") {
        if (!input.file) throw new Error("Choose a template file");
        const form = new FormData(); form.append("file", input.file);
        ds = await api<NumericDataset>("/v2/numeric/preview/template", "POST", form);
      } else ds = await api<NumericDataset>("/v2/numeric/preview", "POST",
        input.kind === "paste" ? {kind: "paste", text: input.text, display: null} : {kind: "manual", manual: input.manual, display: null});
      if (!isCurrent()) return;                        // a stale preview never restores the plot, save or export
      setOpened(null); setDataset(ds); setDisplay(ds.display); setChecked(input);
    });
  }
  function save() {
    return run(async isCurrent => {
      if (!checked || !dataset || !display) throw new Error("Check the input first");
      if (!sampleId) throw new Error("Choose a project and sample to save into");
      let rec: Saved;
      if (checked.kind === "template") {
        const form = new FormData();
        form.append("file", checked.file!); form.append("request_id", checked.requestId);
        form.append("title", title); form.append("display", JSON.stringify(display));
        rec = await api<Saved>(`/v2/numeric/samples/${sampleId}/datasets/template`, "POST", form);
      } else rec = await api<Saved>(`/v2/numeric/samples/${sampleId}/datasets`, "POST",
        {...(checked.kind === "paste" ? {kind: "paste", text: checked.text} : {kind: "manual", manual: checked.manual}),
          display, request_id: checked.requestId, title});
      if (!isCurrent()) { await refreshSaved(); return; }   // saved what was checked, but never overwrites newer input
      setOpened(rec); setDataset(rec.dataset!); setDisplay(rec.dataset!.display);
      setNotice(`Saved “${rec.title}” (dataset ${rec.dataset_sha256.slice(0, 12)}…). The original input is kept unchanged.`);
      await refreshSaved();
    });
  }
  function reopen(id: string) {
    return run(async isCurrent => {
      const rec = await api<Saved>(`/v2/numeric/datasets/${id}`);
      if (!isCurrent()) return;
      setChecked(null); setOpened(rec); setDataset(rec.dataset!); setDisplay(rec.dataset!.display);
    });
  }
  function exportCsv() {
    // Exports exactly the checked (or saved) snapshot on screen; an input edit during the request cancels the download.
    return run(async isCurrent => {
      let blob: Blob, name: string;
      if (opened) { blob = await apiBlob(`/v2/numeric/datasets/${opened.id}/export.csv`); name = `dataset_${opened.id.slice(0, 8)}.csv`; }
      else if (checked && checked.kind !== "template") {
        blob = await apiBlob("/v2/numeric/export.csv", "POST",
          checked.kind === "paste" ? {kind: "paste", text: checked.text, display} : {kind: "manual", manual: checked.manual, display});
        name = "dataset.csv";
      } else if (checked?.file) { blob = checked.file; name = checked.file.name; }   // a template is already the documented CSV
      else throw new Error("Check the input first");
      if (isCurrent()) download(blob, name);
    });
  }
  async function templateExample() {
    // Documentation only: not part of the input, so it neither uses nor invalidates the request guard.
    try { const doc = await api<{example: string}>("/v2/numeric/template");
      download(new Blob([doc.example], {type: "text/csv"}), "vitrifit-numeric-template-v1.csv"); }
    catch (e) { setError(errorMessage(e)); }
  }

  const columns = dataset?.columns ?? [];
  const plotData = useMemo<PlotDataset[]>(() => dataset ? [{id: "dataset", label: opened?.title ?? "Dataset", mode: "lines+markers",
    sourceRows: dataset.rows.map((_, i) => i + 1),
    variables: dataset.columns.map((c, j) => ({id: c.id, name: c.name, unit: c.unit, values: dataset.rows.map(r => r[j])}))}] : [], [dataset, opened]);
  const defaults = useMemo(() => display ? initialPlotSettings(display.x, [display.y1], display.y2 ? [display.y2] : []) : initialPlotSettings("", []),
    [display]);
  const plot = usePlotProperties(plotData, defaults, (opened?.id ?? checked?.requestId ?? "none") + ":" + JSON.stringify(display));
  const mappingError = display && new Set([display.x, display.y1, display.y2].filter(Boolean)).size !== [display.x, display.y1, display.y2].filter(Boolean).length
    ? "A column can be shown on only one axis." : "";

  const setManualCell = (r: number, c: number, v: string) => { edited(); setManual(m => ({...m, cells: m.cells.map((row, i) => i === r ? row.map((x, j) => j === c ? v : x) : row)})); };
  const setManualHead = (key: "names" | "units", c: number, v: string) => { edited(); setManual(m => ({...m, [key]: m[key].map((x, j) => j === c ? v : x)})); };

  return <section className="card numeric-workspace" aria-label="Numeric data workspace" data-context={context ? "research" : "quick"}>
    <div className="card-head"><div><h2>Numeric data</h2>
      <p className="muted">{context ? <>Saving into <strong>{context.label}</strong></> : "Quick Analysis — nothing is saved until you choose a project and sample below."}</p></div>
      <span className="tag">Generic numeric data · no scientific interpretation</span></div>
    <p className="hint">Every column needs a name and an explicit unit (use 1 for a dimensionless number). Every cell must be one finite number: blanks, text, NaN or infinity are refused with their row and column — nothing is repaired, sorted or dropped.</p>
    <div className="row compact" role="tablist" aria-label="Input route">
      {(["paste", "manual", "template"] as Kind[]).map(k => <button key={k} role="tab" aria-selected={kind === k} className={"studio-tool" + (kind === k ? " active" : "")}
        onClick={() => { setKind(k); edited(); if (k !== "template") setFile(null); }}>{k === "paste" ? "Paste table" : k === "manual" ? "Enter manually" : "CSV template v1"}</button>)}
    </div>
    {kind === "paste" && <label className="field">Paste from a spreadsheet: line 1 names, line 2 units, then data (tab- or comma-separated)
      <textarea aria-label="Pasted table" rows={8} value={text} onChange={e => { edited(); setText(e.target.value); }}
        placeholder={"Time\tSignal\ns\tmV\n0\t1.5\n1\t1.7"}/></label>}
    {kind === "manual" && <div className="manual-table">
      <table className="data-table"><thead>
        <tr><th>Name</th>{manual.names.map((v, c) => <th key={c}><input aria-label={`Column ${c + 1} name`} value={v} onChange={e => setManualHead("names", c, e.target.value)}/></th>)}</tr>
        <tr><th>Unit</th>{manual.units.map((v, c) => <th key={c}><input aria-label={`Column ${c + 1} unit`} value={v} onChange={e => setManualHead("units", c, e.target.value)}/></th>)}</tr>
      </thead><tbody>{manual.cells.map((row, r) => <tr key={r}><th>{r + 1}</th>{row.map((v, c) =>
        <td key={c}><input aria-label={`Row ${r + 1} column ${c + 1}`} inputMode="decimal" value={v} onChange={e => setManualCell(r, c, e.target.value)}/></td>)}</tr>)}</tbody></table>
      <div className="row compact">
        <button className="subtle" onClick={() => { edited(); setManual(m => ({...m, cells: [...m.cells, m.names.map(() => "")]})); }}>+ Row</button>
        <button className="subtle" disabled={manual.cells.length < 2} onClick={() => { edited(); setManual(m => ({...m, cells: m.cells.slice(0, -1)})); }}>− Last row</button>
        <button className="subtle" onClick={() => { edited(); setManual(m => ({names: [...m.names, ""], units: [...m.units, ""], cells: m.cells.map(r => [...r, ""])})); }}>+ Column</button>
        <button className="subtle" disabled={manual.names.length < 3} onClick={() => { edited(); setManual(m => ({names: m.names.slice(0, -1), units: m.units.slice(0, -1), cells: m.cells.map(r => r.slice(0, -1))})); }}>− Last column</button>
      </div></div>}
    {kind === "template" && <div>
      <p className="hint">UTF-8 CSV. Line 1 <code>#vitrifit-numeric-template,v1</code>, line 2 column names, line 3 units, then one finite number per cell. <button className="link-button" onClick={templateExample}>Download the template example</button></p>
      <label className="field">Template file<input type="file" accept=".csv,text/csv" aria-label="Template file"
        onChange={e => { edited(); setFile(e.target.files?.[0] ?? null); }}/></label></div>}
    <button className="primary" disabled={busy} onClick={check}>Check and plot</button>
    {error && <div className="error" role="alert"><strong>Input refused:</strong> {error}</div>}
    {notice && <p className="success" role="status">{notice}</p>}

    {dataset && display && <>
      <h3>{opened ? `Saved dataset · ${opened.title}` : "Checked input · not saved"}</h3>
      <p className="hint">{dataset.rows.length} rows × {columns.length} columns{opened ? ` · original ${opened.input_kind}${opened.source_name ? " " + opened.source_name : ""} · source SHA-256 ${opened.source_sha256.slice(0, 12)}…` : ""}</p>
      <table className="data-table numeric-columns"><thead><tr><th>ID</th><th>Name</th><th>Unit</th></tr></thead>
        <tbody>{columns.map(c => <tr key={c.id}><td>{c.id}</td><td>{c.name}</td><td>{c.unit}</td></tr>)}</tbody></table>
      <div className="controls" aria-label="Display mapping">
        {(["x", "y1", "y2"] as const).map(k => <label className="field" key={k}>{k.toUpperCase()}<select aria-label={`${k.toUpperCase()} column`}
          value={display[k] ?? ""} onChange={e => setDisplay({...display, [k]: e.target.value || null} as Display)}>
          {k === "y2" && <option value="">Off</option>}
          {columns.map(c => <option key={c.id} value={c.id}>{c.name} ({c.unit})</option>)}</select></label>)}
      </div>
      {mappingError ? <p className="warning" role="alert">{mappingError}</p> : <>
        <AxisProperties controller={plot} datasets={plotData} collapsed/>
        <ScientificPlot controller={plot} filename={opened ? `dataset_${opened.id.slice(0, 8)}` : "vitrifit-numeric-dataset"}/>
        <p className="hint">SVG: use the camera button of the plot (“Download plot as a svg”). CSV: the documented template v1 format, which re-imports to the same dataset.</p>
        <button className="subtle" disabled={busy} onClick={exportCsv}>Export CSV</button>
      </>}
      {!opened && checked && <div className="numeric-save">
        <h3>Save to library</h3>
        {!context && <div className="controls">
          <label className="field">Project<select aria-label="Save project" value={projectId} onChange={e => setProjectId(e.target.value)}>
            <option value="">Choose project</option>{projects.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
          <label className="field">Sample<select aria-label="Save sample" value={targetSample} disabled={!projectId} onChange={e => setTargetSample(e.target.value)}>
            <option value="">Choose sample</option>{samples.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
        </div>}
        <label className="field">Title<input aria-label="Dataset title" value={title} maxLength={200} onChange={e => setTitle(e.target.value)}/></label>
        <button className="primary" disabled={busy || !sampleId || !title.trim() || !!mappingError} onClick={save}>Save dataset</button>
        <p className="hint">A saved dataset is immutable. Its original input (pasted text, template file bytes or the manual table) is stored unchanged with its SHA-256.</p>
      </div>}
      {/* CHP-ASSEMBLY-02: remounted for every new checked or opened dataset, so no fit outlives its input. */}
      <NumericRelaxationFit key={opened?.id ?? checked?.requestId ?? "none"} dataset={dataset} savedDatasetId={opened?.id ?? null}/>
    </>}

    {context && <div className="numeric-saved"><h3>Saved numeric datasets for this sample</h3>
      {saved.length ? <ul>{saved.map(s => <li key={s.id}><button className="link-button" onClick={() => reopen(s.id)}>{s.title}</button>
        <small> · {s.input_kind} · {new Date(s.created_at).toLocaleString()}</small></li>)}</ul> : <p className="muted">None yet.</p>}</div>}
  </section>;
}
