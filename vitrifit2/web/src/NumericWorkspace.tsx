import { useEffect, useMemo, useRef, useState } from "react";
// @ts-ignore: the same Plotly bundle ScientificPlot renders with.
import Plotly from "plotly.js/dist/plotly";
import AxisProperties, { usePlotProperties } from "./AxisProperties";
import ScientificPlot from "./ScientificPlot";
import { initialPlotSettings, type PlotDataset } from "./axisControls";
import { api, apiBlob, errorMessage } from "./api";

/** Structural Alpha M1 (CHP-ASSEMBLY-01): ONE generic numeric workspace for both entrances.
 * The server validates every table; the browser never converts, sorts, drops or repairs values.
 * Quick Analysis holds data unsaved until a project/sample is chosen. Nothing here is a scientific method. */
export type Item = { id: string; name: string };
export type WorkspaceContext =
  | { entry: "quick" }
  | { entry: "research"; projectId: string; sampleId: string; sampleName: string; openDatasetId?: string };
type Column = { id: string; name: string; unit: string };
type Dataset = { format: string; row_count: number; columns: (Column & { values: number[] })[] };
type Saved = { id: string; name: string; sample_name: string; project_name: string; source_kind: string;
  source_filename: string; source_sha256: string; payload_sha256: string; created_at: string; dataset: Dataset };
type Source = { kind: "csv_template"; filename: string; csv_text: string }
  | { kind: "paste"; columns: Column[]; text: string }
  | { kind: "manual"; columns: Column[]; cells: string[][] };
type InputMode = "csv_template" | "paste" | "manual";

export const TEMPLATE = "format,vitrifit-numeric-table-v1\ncolumn_id,time,modulus,temperature\nname,Time,Relaxation modulus,Temperature\n" +
  "unit,s,MPa,°C\ndata\n0,1.25,100\n10,1.0,100\n20,0.80,100\n";
const blankColumns = (): Column[] => [{ id: "x", name: "", unit: "" }, { id: "y", name: "", unit: "" }];

function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob), a = document.createElement("a");
  a.href = url; a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function ColumnEditor({ columns, onChange }: { columns: Column[]; onChange: (c: Column[]) => void }) {
  const set = (i: number, patch: Partial<Column>) => onChange(columns.map((c, j) => j === i ? { ...c, ...patch } : c));
  return <fieldset className="numeric-columns"><legend>Columns (explicit ID, name and unit; use 1 for dimensionless)</legend>
    {columns.map((c, i) => <div className="controls" key={i}>
      <label className="field">Column {i + 1} ID<input aria-label={`Column ${i + 1} ID`} value={c.id} onChange={e => set(i, { id: e.target.value })} /></label>
      <label className="field">Name<input aria-label={`Column ${i + 1} name`} value={c.name} onChange={e => set(i, { name: e.target.value })} /></label>
      <label className="field">Unit<input aria-label={`Column ${i + 1} unit`} value={c.unit} onChange={e => set(i, { unit: e.target.value })} /></label>
      {columns.length > 2 && <button className="subtle" onClick={() => onChange(columns.filter((_, j) => j !== i))}>Remove</button>}
    </div>)}
    {columns.length < 12 && <button className="subtle" onClick={() => onChange([...columns, { id: `c${columns.length + 1}`, name: "", unit: "" }])}>+ Add column</button>}
  </fieldset>;
}

function NumericPlot({ dataset, title }: { dataset: Dataset; title: string }) {
  const box = useRef<HTMLDivElement>(null);
  const datasets = useMemo<PlotDataset[]>(() => [{ id: "dataset", label: title, mode: "lines+markers",
    sourceRows: dataset.columns[0].values.map((_, i) => i),
    variables: dataset.columns.map(c => ({ id: c.id, name: c.name, unit: c.unit, values: c.values })) }], [dataset, title]);
  const ids = dataset.columns.map(c => c.id);
  const controller = usePlotProperties(datasets, initialPlotSettings(ids[0], [ids[1]]), JSON.stringify(ids) + title);
  async function svg() {
    const graph = box.current?.querySelector(".js-plotly-plot");
    if (graph) await Plotly.downloadImage(graph, { format: "svg", filename: title.replace(/[^A-Za-z0-9_.-]+/g, "_") || "plot", width: 1200, height: 800 });
  }
  return <div ref={box} className="numeric-plot">
    <AxisProperties controller={controller} datasets={datasets} collapsed={false} />
    <ScientificPlot controller={controller} filename={title} />
    <button className="subtle" disabled={!!controller.view.errors.length} onClick={svg}>Export plot SVG</button>
  </div>;
}

export default function NumericWorkspace({ context }: { context: WorkspaceContext }) {
  const [mode, setMode] = useState<InputMode>("csv_template");
  const [csv, setCsv] = useState<{ filename: string; text: string } | null>(null);
  const [columns, setColumns] = useState<Column[]>(blankColumns);
  const [text, setText] = useState("");
  const [cells, setCells] = useState<string[][]>([["", ""], ["", ""]]);
  const [checked, setChecked] = useState<{ source: Source; dataset: Dataset; payload_sha256: string } | null>(null);
  const [saved, setSaved] = useState<Saved | null>(null);
  const [list, setList] = useState<Saved[]>([]);
  const [name, setName] = useState("");
  const [projects, setProjects] = useState<Item[]>([]);
  const [projectId, setProjectId] = useState("");
  const [samples, setSamples] = useState<Item[]>([]);
  const [sampleId, setSampleId] = useState(context.entry === "research" ? context.sampleId : "");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function run(task: () => Promise<void>) {
    setBusy(true); setError("");
    try { await task(); } catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  }
  const refreshList = (sid: string) => sid ? api<Saved[]>(`/generic-datasets/by-sample/${sid}`).then(setList) : Promise.resolve(setList([]));
  useEffect(() => {
    if (context.entry === "quick") api<Item[]>("/projects").then(setProjects).catch(e => setError(errorMessage(e)));
    else { setSampleId(context.sampleId); refreshList(context.sampleId).catch(e => setError(errorMessage(e)));
      if (context.openDatasetId) open(context.openDatasetId); }
  }, [context.entry === "research" ? context.sampleId + ":" + (context.openDatasetId ?? "") : "quick"]);
  useEffect(() => {
    if (context.entry !== "quick") return;
    setSamples([]); setSampleId("");
    if (projectId) api<Item[]>(`/projects/${projectId}/samples`).then(setSamples).catch(e => setError(errorMessage(e)));
  }, [projectId]);

  // Any edit to the input discards the checked table: the plot never shows stale values.
  const edited = <T,>(setter: (v: T) => void) => (v: T) => { setter(v); setChecked(null); setSaved(null); };
  const source = (): Source => mode === "csv_template"
    ? { kind: "csv_template", filename: csv?.filename ?? "", csv_text: csv?.text ?? "" }
    : mode === "paste" ? { kind: "paste", columns, text } : { kind: "manual", columns, cells };

  const check = () => run(async () => {
    if (mode === "csv_template" && !csv) throw new Error("Choose a CSV file in the documented template format");
    const s = source();
    const result = await api<{ dataset: Dataset; payload_sha256: string }>("/generic-datasets/preview", "POST", { source: s });
    setChecked({ source: s, ...result }); setSaved(null);
  });
  const save = () => run(async () => {
    if (!checked) return;
    if (!sampleId) throw new Error("Choose a project and sample to save into");
    const record = await api<Saved>("/generic-datasets", "POST", { sample_id: sampleId, name, source: checked.source });
    setSaved(record); await refreshList(sampleId);
  });
  function open(id: string) {
    run(async () => { const record = await api<Saved>(`/generic-datasets/${id}`); setSaved(record); setChecked(null); });
  }
  const exportCsv = () => run(async () => {
    if (saved) download(await apiBlob(`/generic-datasets/${saved.id}/export.csv`), `${saved.name}.csv`);
    else if (checked) download(await apiBlob("/generic-datasets/export.csv", "POST", { source: checked.source }), "unsaved-numeric-table.csv");
  });

  const shown = saved?.dataset ?? checked?.dataset;
  const title = saved ? saved.name : "Unsaved numeric table";
  return <section className="card numeric-workspace" aria-label="Numeric data workspace" data-entry={context.entry}>
    <div className="card-head"><h2>Numeric data</h2>
      <span className="tag">{context.entry === "quick" ? "Quick Analysis · not saved until you choose a sample" : `Research · ${context.sampleName}`}</span></div>
    <p className="hint">Generic numeric table: plotted and exported as declared. No scientific method or unit conversion is applied; nothing is inferred from names or units.</p>
    {error && <p role="alert" className="warning">{error}</p>}

    {context.entry === "research" && <div className="numeric-saved-list">
      <h3>Saved numeric datasets</h3>
      {list.length ? <ul>{list.map(d => <li key={d.id}><button className="link-button" onClick={() => open(d.id)}>{d.name}</button>
        <span className="muted"> · {d.source_kind} · {new Date(d.created_at).toLocaleString()}</span></li>)}</ul>
        : <p className="muted">None yet for this sample.</p>}
    </div>}

    <h3>Input</h3>
    <div className="studio-toolbar" role="tablist" aria-label="Input route">
      {(["csv_template", "paste", "manual"] as const).map(m => <button key={m} role="tab" aria-selected={mode === m}
        className={"studio-tool" + (mode === m ? " active" : "")} onClick={() => { setMode(m); setChecked(null); setSaved(null); }}>
        {m === "csv_template" ? "CSV template" : m === "paste" ? "Paste" : "Manual entry"}</button>)}
    </div>
    {mode === "csv_template" && <div>
      <p className="hint">Template <code>vitrifit-numeric-table-v1</code>: lines <code>format</code>, <code>column_id</code>, <code>name</code>, <code>unit</code>, then <code>data</code> and one numeric row per line. <button className="link-button" onClick={() => download(new Blob([TEMPLATE], { type: "text/csv" }), "vitrifit-numeric-template.csv")}>Download template</button></p>
      <label className="field">CSV file<input type="file" aria-label="CSV template file" accept=".csv,text/csv"
        onChange={async e => { const f = e.target.files?.[0]; edited(setCsv)(f ? { filename: f.name, text: await f.text() } : null); }} /></label>
    </div>}
    {mode === "paste" && <div>
      <ColumnEditor columns={columns} onChange={edited(setColumns)} />
      <label className="field">Pasted rows (tab- or comma-separated, one row per line, no header)
        <textarea aria-label="Pasted rows" rows={8} value={text} onChange={e => edited(setText)(e.target.value)} /></label>
    </div>}
    {mode === "manual" && <div>
      <ColumnEditor columns={columns} onChange={c => { edited(setColumns)(c); setCells(cells.map(r => c.map((_, i) => r[i] ?? ""))); }} />
      <table className="numeric-grid"><thead><tr><th>Row</th>{columns.map((c, i) => <th key={i}>{c.name || c.id} ({c.unit || "unit?"})</th>)}</tr></thead>
        <tbody>{cells.map((r, ri) => <tr key={ri}><td>{ri + 1}</td>{columns.map((_, ci) => <td key={ci}>
          <input aria-label={`Row ${ri + 1} column ${ci + 1}`} inputMode="decimal" value={r[ci] ?? ""}
            onChange={e => edited(setCells)(cells.map((row, i) => i === ri ? columns.map((_, j) => j === ci ? e.target.value : row[j] ?? "") : row))} /></td>)}</tr>)}</tbody></table>
      <button className="subtle" onClick={() => edited(setCells)([...cells, columns.map(() => "")])}>+ Add row</button>
    </div>}
    <div className="controls"><button className="primary" disabled={busy} onClick={check}>Check and plot</button></div>

    {shown && <>
      <h3>{title}</h3>
      <p className="muted" data-testid="dataset-summary">{shown.row_count} rows · {shown.columns.map(c => `${c.name} (${c.unit})`).join(" · ")}
        {saved ? ` · saved in ${saved.project_name} / ${saved.sample_name} · source ${saved.source_kind} ${saved.source_filename} sha256 ${saved.source_sha256.slice(0, 12)}…` : " · unsaved"}</p>
      <NumericPlot dataset={shown} title={title} />
      <div className="controls">
        <button className="subtle" disabled={busy} onClick={exportCsv}>Export CSV</button>
      </div>
      {checked && !saved && <div className="numeric-save">
        <h3>Save to library</h3>
        {context.entry === "quick" && <div className="controls">
          <label className="field">Project<select aria-label="Save project" value={projectId} onChange={e => setProjectId(e.target.value)}>
            <option value="">Choose project</option>{projects.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
          <label className="field">Sample<select aria-label="Save sample" value={sampleId} disabled={!projectId} onChange={e => setSampleId(e.target.value)}>
            <option value="">Choose sample</option>{samples.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
        </div>}
        <div className="controls">
          <label className="field">Dataset name<input aria-label="Dataset name" value={name} onChange={e => setName(e.target.value)} /></label>
          <button className="primary" disabled={busy || !name.trim() || !sampleId} onClick={save}>Save as new immutable dataset</button>
        </div>
      </div>}
      {saved && <p className="hint" role="status">Saved record {saved.id} · payload sha256 {saved.payload_sha256.slice(0, 12)}… Saved datasets cannot be edited; a change is saved as a new dataset.</p>}
    </>}
  </section>;
}
