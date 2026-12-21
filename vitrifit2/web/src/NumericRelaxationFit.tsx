import {useEffect, useMemo, useRef, useState} from "react";
import {usePlotProperties} from "./AxisProperties";
import ScientificPlot from "./ScientificPlot";
import {initialPlotSettings, type PlotDataset} from "./axisControls";
import {api, apiBlob, errorMessage} from "./api";
import {createRequestGuard} from "./requestGuard";
import {cellNumber, columnLetter} from "./workbookModel";
import type {NumericDataset} from "./NumericWorkspace";

/** CHP-ASSEMBLY-02 (M2): the existing stress-relaxation fit, run on explicitly mapped columns of the dataset on
 * screen. Same panel in Quick Analysis and Research. The parent remounts it (key) whenever the dataset changes, so a
 * result never outlives its input. Fitting writes nothing; saving needs a saved dataset and an explicit click. */
type Conversion = {from: string; to: string; factor: number; offset: number; id?: string; value?: number};
type Mapping = {first_row?: number; last_row?: number; source_rows?: number[];
  conversions?: {time: Conversion; modulus: Conversion; temperature: Conversion}; time: string; modulus: string; temperature_c: number; start_s: number; end_s: number; model: string; plateau_mode: string};
type Fit = {grid: {rows: number[]; absolute_mpa: number[]; status: string}; dataset_id?: string; source_sha256?: string; saved: boolean; run_id?: string; revision_id?: string; dataset_sha256?: string; time_s: number[]; modulus_mpa: number[];
  mask: boolean[]; mapping: Mapping; tau_definition: string;
  results: {raw_1e?:{status:string;tau_s:number|null};tau_s: number; beta: number | null; r2: number; aicc: number; bic: number; reference_modulus_mpa: number;
    retained_points: number; fit_time_s: number[]; fit_normalized_prediction: number[]; flags: string[]; warnings: string[]; parameters: number[]};
  config: {scientific_engine: string; engine_identity: unknown};
  selection: {rows: number[]; count: number; start_s: number; end_s: number}};
type Listed = {run_id: string; model: string; mapping: Mapping; tau_s: number; beta: number | null; r2: number};
const MODELS = [["Single_KWW", "Single KWW (stretched exponential)"], ["Maxwell", "Maxwell (single exponential)"]];
const newRequestId = () => (crypto.randomUUID?.() ?? String(Date.now()) + Math.random().toString(16).slice(2)).replace(/[^A-Za-z0-9_-]/g, "");
const fmt = (x: number | null | undefined, d = 5) => x == null || !Number.isFinite(x) ? "—" : Number(x).toPrecision(d);

function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob), a = document.createElement("a");
  a.href = url; a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function NumericRelaxationFit({dataset, savedDatasetId}: {dataset: NumericDataset; savedDatasetId: string | null}) {
  const single = (quantity: string) => {
    const choices = dataset.columns.filter(c => c.quantity?.toLowerCase() === quantity);
    return choices.length === 1 ? choices[0].id : "";
  };
  const [form, setForm] = useState(() => ({time: single("time"), modulus: single("relaxation modulus"),
    temperature: "", temperatureUnit: "°C", first:"1", last:String(dataset.rows.length), start: "", end: "", model: "Single_KWW"}));
  const [fit, setFit] = useState<Fit | null>(null);
  const [requestId, setRequestId] = useState("");
  const [list, setList] = useState<Listed[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const guard = useRef(createRequestGuard()).current;
  const time = dataset.columns.find(c => c.id === form.time);
  const modulus = dataset.columns.find(c => c.id === form.modulus);
  function checkColumn(c: typeof time, expected: string, units: string[]) {
    if (!c) return "";
    const label = c.name || c.id;
    if (c.quantity?.toLowerCase() !== expected.toLowerCase())
      return `${label} is marked “${c.quantity || "not set"}”. Select a ${expected} column or correct its quantity in the workbook.`;
    if (!units.includes(c.unit)) return `${label} needs one of these units — ${units.join(", ")}. Correct the unit in the workbook.`;
    return "";
  }
  const problem = checkColumn(time, "Time", ["s","min","h"]) ||
    checkColumn(modulus, "Relaxation modulus", ["Pa","kPa","MPa","GPa"]);
  const options = dataset.columns.map((c,i) => <option key={c.id} value={c.id}>
    {columnLetter(i)} · {c.name || c.quantity || "Unnamed"} ({c.unit || "no unit"})</option>);
  const refresh = () => savedDatasetId ? api<Listed[]>(`/v2/numeric/datasets/${savedDatasetId}/relaxation-fits`).then(setList) : Promise.resolve();
  useEffect(() => { refresh().catch(e => setError(errorMessage(e))); }, [savedDatasetId]);

  function change(patch: Partial<typeof form>) {
    guard.invalidate(); setForm(f => ({...f, ...patch})); setFit(null); setNotice(""); setError(""); setBusy(false);
  }
  function mapping() {
    const num = (v: string, label: string) => { const x = cellNumber(v); if (x === null) throw new Error(`${label} must be a number`); return x; };
    if (!form.time || !form.modulus) throw new Error("Choose the time and the modulus column");
    return {time: form.time, modulus: form.modulus, temperature: num(form.temperature, "Temperature"),
      temperature_unit: form.temperatureUnit, first_row: num(form.first, "First row"), last_row: num(form.last, "Last row"),
      start_s: num(form.start, "Window start (s)"), end_s: num(form.end, "Window end (s)"), model: form.model, plateau_mode: "Zero"};
  }
  async function run(task: (isCurrent: () => boolean) => Promise<void>) {
    const isCurrent = guard.begin();
    setBusy(true); setError(""); setNotice("");
    try { await task(isCurrent); } catch (e) { if (isCurrent()) setError(errorMessage(e)); } finally { if (isCurrent()) setBusy(false); }
  }
  const preview = () => run(async isCurrent => {
    const m = mapping();
    const r = await api<Fit>("/v2/numeric/relaxation/preview", "POST", {dataset, mapping: m});
    if (isCurrent()) { setFit(r); setRequestId(newRequestId()); }
  });
  const save = () => run(async isCurrent => {
    if (!fit || fit.saved || !savedDatasetId) throw new Error("Fit a saved dataset first");
    const r = await api<Fit>(`/v2/numeric/datasets/${savedDatasetId}/relaxation-fits`, "POST", {request_id: requestId, mapping: mapping()});
    await refresh();
    if (isCurrent()) { setFit(r); setNotice(`Saved fit ${r.run_id!.slice(0, 8)}…, pinned to processing revision ${r.revision_id!.slice(0, 8)}… and dataset ${r.dataset_sha256!.slice(0, 12)}…`); }
  });
  const reopen = (id: string) => run(async isCurrent => {
    const r = await api<Fit>(`/v2/numeric/relaxation-fits/${id}`);
    if (isCurrent()) {
      const m = r.mapping, temp = m.conversions?.temperature;
      setForm({time: m.time, modulus: m.modulus, temperature: String(temp?.value ?? m.temperature_c),
        temperatureUnit: temp?.from ?? "°C", model: m.model, start: String(m.start_s), end: String(m.end_s),
        first: String(m.first_row ?? 1), last: String(m.last_row ?? dataset.rows.length)});
      setFit(r);
    }
  });
  const exportCsv = () => run(async isCurrent => {
    if (!fit) throw new Error("Fit first");
    const blob = fit.saved ? await apiBlob(`/v2/numeric/relaxation-fits/${fit.run_id}/export.csv`)
      : await apiBlob("/v2/numeric/relaxation/export.csv", "POST", {dataset, mapping: mapping()});
    if (isCurrent()) download(blob, fit.saved ? `relaxation_fit_${fit.run_id!.slice(0, 8)}.csv` : "relaxation_fit.csv");
  });

  const plotData = useMemo<PlotDataset[]>(() => {
    if (!fit) return [];
    const rows = fit.time_s.map((_, i) => i + 1);
    const sel = rows.filter((_, i) => fit.mask[i]);
    const v = (t: readonly number[], g: readonly number[]) => [{id: "t", name: "Elapsed time", unit: "s", values: t}, {id: "g", name: "Relaxation modulus", unit: "MPa", values: g}];
    const series: PlotDataset[] = [
      {id: "all", label: "Measured (all rows)", mode: "markers", color: "#94a3b8", sourceRows: rows, variables: v(fit.time_s, fit.modulus_mpa)},
      {id: "sel", label: `Selected (${fit.selection.count} rows)`, mode: "markers", color: "#2563eb", sourceRows: fit.selection.rows,
        variables: v(sel.map(r => fit.time_s[r - 1]), sel.map(r => fit.modulus_mpa[r - 1]))},
      {id: "fit", label: `${fit.mapping.model} fit`, mode: "lines", color: "#b45309", sourceRows: fit.grid.rows,
        variables: v(fit.grid.status==="available"?fit.results.fit_time_s:[], fit.grid.absolute_mpa)}];
    return fit.mapping.source_rows ? series.slice(1) : series;
  }, [fit]);
  const plot = usePlotProperties(plotData, useMemo(() => initialPlotSettings("t", ["g"]), []), fit ? (fit.run_id ?? requestId) : "none");
  const r = fit?.results;

  return <div className="numeric-relaxation" aria-label="Stress relaxation fit">
    <p className="hint">Select Time and Relaxation modulus independently of the plot. The fit uses both the row range and the time window, including their endpoints. Zero plateau.</p>
    <div className="wb-fit-fields">
        <label className="field">Elapsed time<select aria-label="Relaxation time column" value={form.time} onChange={e => change({time: e.target.value})}>
          <option value="">Choose column</option>{options}</select></label>
        <label className="field">Relaxation modulus<select aria-label="Relaxation modulus column" value={form.modulus} onChange={e => change({modulus: e.target.value})}>
          <option value="">Choose column</option>{options}</select></label>
        <label className="field">Temperature<input aria-label="Relaxation temperature" inputMode="decimal" value={form.temperature} onChange={e => change({temperature: e.target.value})}/></label>
        <label className="field">Unit<select aria-label="Temperature unit" value={form.temperatureUnit} onChange={e => change({temperatureUnit:e.target.value})}>
          <option>°C</option><option>K</option></select></label>
        <label className="field">First row<input aria-label="First row" inputMode="numeric" value={form.first} onChange={e => change({first:e.target.value})}/></label>
        <label className="field">Last row<input aria-label="Last row" inputMode="numeric" value={form.last} onChange={e => change({last:e.target.value})}/></label>
        <label className="field">Window start (s)<input aria-label="Fit window start" inputMode="decimal" value={form.start} onChange={e => change({start: e.target.value})}/></label>
        <label className="field">Window end (s)<input aria-label="Fit window end" inputMode="decimal" value={form.end} onChange={e => change({end: e.target.value})}/></label>
        <label className="field">Model<select aria-label="Relaxation model" value={form.model} onChange={e => change({model: e.target.value})}>
          {MODELS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
      </div>
    <div className="wb-fit-action">
      <button className="primary" disabled={busy || !!problem || !time || !modulus} onClick={preview}>Fit (not saved)</button>
      {problem ? <span className="warning" role="alert">{problem}</span>
        : time && modulus ? <span className="wb-fit-units">Engine inputs · {time.unit} → s &nbsp; / &nbsp; {modulus.unit} → MPa &nbsp; / &nbsp; {form.temperatureUnit} → °C</span>
        : <span className="hint">Choose two columns and set their quantities and units in the table.</span>}
    </div>
    {error && <div className="error" role="alert"><strong>Fit refused:</strong> {error}</div>}
    {notice && <p className="success" role="status">{notice}</p>}
    {fit && r && <div className="relaxation-result" data-saved={fit.saved ? "yes" : "no"}>
      <h4>{fit.saved ? `Saved fit · ${fit.run_id!.slice(0, 8)}` : "Fit result · not saved"}</h4>
      <table className="results" aria-label="Relaxation fit result"><tbody>
        <tr><th>Model</th><td>{fit.mapping.model} · {fit.tau_definition}</td></tr>
        <tr><th>τ (s)</th><td data-key="tau">{fmt(r.tau_s, 6)}</td></tr>
        {r.raw_1e&&<tr><th>Observed 1/e (s)</th><td>{r.raw_1e.status==="observed"?fmt(r.raw_1e.tau_s,6):
          r.raw_1e.status==="masked_bracket"?"Unavailable · excluded rows span the threshold":r.raw_1e.status}</td></tr>}
        <tr><th>β</th><td data-key="beta">{fmt(r.beta, 6)}</td></tr>
        <tr><th>R²</th><td data-key="r2">{fmt(r.r2, 8)}</td></tr>
        <tr><th>AICc / BIC</th><td>{fmt(r.aicc)} / {fmt(r.bic)}</td></tr>
        <tr><th>Selected rows</th><td data-key="rows">{fit.selection.count} of {dataset.rows.length} · {fit.selection.start_s}–{fit.selection.end_s} s · {fit.mapping.temperature_c} °C</td></tr>
        <tr><th>Reference modulus G(t₀)</th><td>{fmt(r.reference_modulus_mpa)} MPa</td></tr>
        <tr><th>Engine</th><td>{fit.config.scientific_engine}</td></tr>
        {fit.mapping.conversions && <tr><th>Conversions</th><td className="wb-conversions">
          {Object.entries(fit.mapping.conversions).map(([role,c])=><span key={role}>
            {role === "temperature" ? c.value : dataset.columns.find(col=>col.id === c.id)?.name} {c.from} → {c.to}
            {c.offset ? ` (${c.offset})` : c.factor !== 1 ? ` (× ${c.factor})` : ""}</span>)}</td></tr>}
        <tr><th>Workbook rows</th><td className="wb-row-list">{fit.selection.rows.length <= 18 ? fit.selection.rows.join(", ") :
          <details><summary>{fit.selection.count} selected · show row numbers</summary>{fit.selection.rows.join(", ")}</details>}</td></tr>
        {fit.saved && <tr><th>Saved identity</th><td><details className="wb-pins"><summary>Dataset {fit.dataset_id?.slice(0,12)} · revision {fit.revision_id?.slice(0,12)}</summary>
          <div>Dataset {fit.dataset_id}</div><div>Dataset SHA-256 {fit.dataset_sha256}</div><div>Source SHA-256 {fit.source_sha256}</div>
          <div>Analysis {fit.run_id}</div><div>Processing revision {fit.revision_id}</div>
          </details></td></tr>}
      </tbody></table>
      {[...new Set([...r.flags, ...r.warnings])].map((w, i) => <p key={i} className="warning">{w}</p>)}
      <ScientificPlot controller={plot} filename={fit.saved ? `relaxation_fit_${fit.run_id!.slice(0, 8)}` : "relaxation_fit"}/>
      <p className="hint">Use the camera icon for SVG. Fit CSV includes the method, result, workbook row numbers and fitted values.</p>
      <div className="row compact">
        <button className="subtle" disabled={busy} onClick={exportCsv}>Export fit CSV</button>
        <button className="subtle" onClick={()=>download(new Blob([JSON.stringify(fit,null,2)], {type:"application/json"}), "relaxation_fit.json")}>Export fit JSON</button>
        {!fit.saved && (savedDatasetId ? <button className="primary" disabled={busy} onClick={save}>Save fit</button>
          : <span className="muted">Save the dataset first to save this fit.</span>)}
      </div>
    </div>}
    {savedDatasetId && <div className="relaxation-saved"><h4>Saved fits of this dataset</h4>
      {list.length ? <ul>{list.map(f => <li key={f.run_id}><button className="link-button" onClick={() => reopen(f.run_id)}>{f.model} · τ {fmt(f.tau_s)} s</button>
        <small> · {f.mapping.temperature_c} °C · {f.mapping.start_s}–{f.mapping.end_s} s</small></li>)}</ul> : <p className="muted">None yet.</p>}</div>}
  </div>;
}
