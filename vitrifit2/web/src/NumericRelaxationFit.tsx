import {useEffect, useMemo, useRef, useState} from "react";
import {usePlotProperties} from "./AxisProperties";
import ScientificPlot from "./ScientificPlot";
import {initialPlotSettings, type PlotDataset} from "./axisControls";
import {api, apiBlob, errorMessage} from "./api";
import {createRequestGuard} from "./requestGuard";
import type {NumericDataset} from "./NumericWorkspace";

/** CHP-ASSEMBLY-02 (M2): the existing stress-relaxation fit, run on explicitly mapped columns of the dataset on
 * screen. Same panel in Quick Analysis and Research. The parent remounts it (key) whenever the dataset changes, so a
 * result never outlives its input. Fitting writes nothing; saving needs a saved dataset and an explicit click. */
type Mapping = {time: string; modulus: string; temperature_c: number; start_s: number; end_s: number; model: string; plateau_mode: string};
type Fit = {saved: boolean; run_id?: string; revision_id?: string; dataset_sha256?: string; time_s: number[]; modulus_mpa: number[];
  mask: boolean[]; mapping: Mapping; tau_definition: string;
  results: {tau_s: number; beta: number | null; r2: number; aicc: number; bic: number; reference_modulus_mpa: number;
    retained_points: number; fit_time_s: number[]; fit_normalized_prediction: number[]; flags: string[]; warnings: string[]; parameters: number[]};
  config: {scientific_engine: string; engine_identity: unknown};
  selection: {count: number; start_s: number; end_s: number}};
type Listed = {run_id: string; model: string; mapping: Mapping; tau_s: number; beta: number | null; r2: number};
const MODELS = [["Single_KWW", "Single KWW (stretched exponential)"], ["Maxwell", "Maxwell (single exponential)"]];
const newRequestId = () => (crypto.randomUUID?.() ?? String(Date.now()) + Math.random().toString(16).slice(2)).replace(/[^A-Za-z0-9_-]/g, "");
const fmt = (x: number | null | undefined, d = 5) => x == null || !Number.isFinite(x) ? "—" : Number(x).toPrecision(d);

function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob), a = document.createElement("a");
  a.href = url; a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function NumericRelaxationFit({dataset, savedDatasetId}: {dataset: NumericDataset; savedDatasetId: string | null}) {
  const [form, setForm] = useState({time: "", modulus: "", temperature: "", start: "", end: "", model: "Single_KWW"});
  const [fit, setFit] = useState<Fit | null>(null);
  const [requestId, setRequestId] = useState("");
  const [list, setList] = useState<Listed[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const guard = useRef(createRequestGuard()).current;
  const timeCols = dataset.columns.filter(c => c.unit === "s"), modCols = dataset.columns.filter(c => c.unit === "MPa");
  const refresh = () => savedDatasetId ? api<Listed[]>(`/v2/numeric/datasets/${savedDatasetId}/relaxation-fits`).then(setList) : Promise.resolve();
  useEffect(() => { refresh().catch(e => setError(errorMessage(e))); }, [savedDatasetId]);

  function change(patch: Partial<typeof form>) {
    guard.invalidate(); setForm(f => ({...f, ...patch})); setFit(null); setNotice(""); setError(""); setBusy(false);
  }
  function mapping(): Mapping {
    const num = (v: string, label: string) => { const x = Number(v); if (v.trim() === "" || !Number.isFinite(x)) throw new Error(`${label} must be a number`); return x; };
    if (!form.time || !form.modulus) throw new Error("Choose the time and the modulus column");
    return {time: form.time, modulus: form.modulus, temperature_c: num(form.temperature, "Temperature (°C)"),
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
    const r = await api<Fit>(`/v2/numeric/datasets/${savedDatasetId}/relaxation-fits`, "POST", {request_id: requestId, mapping: fit.mapping});
    await refresh();
    if (isCurrent()) { setFit(r); setNotice(`Saved fit ${r.run_id!.slice(0, 8)}…, pinned to processing revision ${r.revision_id!.slice(0, 8)}… and dataset ${r.dataset_sha256!.slice(0, 12)}…`); }
  });
  const reopen = (id: string) => run(async isCurrent => {
    const r = await api<Fit>(`/v2/numeric/relaxation-fits/${id}`);
    if (isCurrent()) setFit(r);
  });
  const exportCsv = () => run(async isCurrent => {
    if (!fit) throw new Error("Fit first");
    const blob = fit.saved ? await apiBlob(`/v2/numeric/relaxation-fits/${fit.run_id}/export.csv`)
      : await apiBlob("/v2/numeric/relaxation/export.csv", "POST", {dataset, mapping: fit.mapping});
    if (isCurrent()) download(blob, fit.saved ? `relaxation_fit_${fit.run_id!.slice(0, 8)}.csv` : "relaxation_fit.csv");
  });

  const plotData = useMemo<PlotDataset[]>(() => {
    if (!fit) return [];
    const g0 = fit.results.reference_modulus_mpa, rows = fit.time_s.map((_, i) => i + 1);
    const sel = rows.filter((_, i) => fit.mask[i]);
    const v = (t: readonly number[], g: readonly number[]) => [{id: "t", name: "Elapsed time", unit: "s", values: t}, {id: "g", name: "Relaxation modulus", unit: "MPa", values: g}];
    return [
      {id: "all", label: "Measured (all rows)", mode: "markers", color: "#94a3b8", sourceRows: rows, variables: v(fit.time_s, fit.modulus_mpa)},
      {id: "sel", label: `Selected (${fit.selection.count} rows)`, mode: "markers", color: "#2563eb", sourceRows: sel,
        variables: v(sel.map(r => fit.time_s[r - 1]), sel.map(r => fit.modulus_mpa[r - 1]))},
      {id: "fit", label: `${fit.mapping.model} fit`, mode: "lines", color: "#b45309", sourceRows: fit.results.fit_time_s.map((_, i) => i + 1),
        variables: v(fit.results.fit_time_s, fit.results.fit_normalized_prediction.map(p => p * g0))}];
  }, [fit]);
  const plot = usePlotProperties(plotData, useMemo(() => initialPlotSettings("t", ["g"]), []), fit ? (fit.run_id ?? requestId) : "none");
  const r = fit?.results;

  return <div className="numeric-relaxation" aria-label="Stress relaxation fit">
    <h3>Stress relaxation fit</h3>
    <p className="hint">Map the columns explicitly. Time must be elapsed time in <code>s</code>; modulus must be the absolute relaxation modulus in <code>MPa</code>. Nothing is converted, normalized at the source or inferred from column names. Plateau: zero.</p>
    {!timeCols.length || !modCols.length ? <p className="warning" role="status">This dataset needs a column in unit <code>s</code> and a column in unit <code>MPa</code> for a relaxation fit.</p> : <>
      <div className="controls">
        <label className="field">Time column (s)<select aria-label="Relaxation time column" value={form.time} onChange={e => change({time: e.target.value})}>
          <option value="">Choose column</option>{timeCols.map(c => <option key={c.id} value={c.id}>{c.name} ({c.unit})</option>)}</select></label>
        <label className="field">Modulus column (MPa)<select aria-label="Relaxation modulus column" value={form.modulus} onChange={e => change({modulus: e.target.value})}>
          <option value="">Choose column</option>{modCols.map(c => <option key={c.id} value={c.id}>{c.name} ({c.unit})</option>)}</select></label>
        <label className="field">Temperature (°C)<input aria-label="Relaxation temperature" inputMode="decimal" value={form.temperature} onChange={e => change({temperature: e.target.value})}/></label>
        <label className="field">Window start (s)<input aria-label="Fit window start" inputMode="decimal" value={form.start} onChange={e => change({start: e.target.value})}/></label>
        <label className="field">Window end (s)<input aria-label="Fit window end" inputMode="decimal" value={form.end} onChange={e => change({end: e.target.value})}/></label>
        <label className="field">Model<select aria-label="Relaxation model" value={form.model} onChange={e => change({model: e.target.value})}>
          {MODELS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
      </div>
      <button className="primary" disabled={busy} onClick={preview}>Fit (not saved)</button>
    </>}
    {error && <div className="error" role="alert"><strong>Fit refused:</strong> {error}</div>}
    {notice && <p className="success" role="status">{notice}</p>}
    {fit && r && <div className="relaxation-result" data-saved={fit.saved ? "yes" : "no"}>
      <h4>{fit.saved ? `Saved fit · ${fit.run_id!.slice(0, 8)}` : "Fit result · not saved"}</h4>
      <table className="results" aria-label="Relaxation fit result"><tbody>
        <tr><th>Model</th><td>{fit.mapping.model} · {fit.tau_definition}</td></tr>
        <tr><th>τ (s)</th><td data-key="tau">{fmt(r.tau_s, 6)}</td></tr>
        <tr><th>β</th><td data-key="beta">{fmt(r.beta, 6)}</td></tr>
        <tr><th>R²</th><td data-key="r2">{fmt(r.r2, 8)}</td></tr>
        <tr><th>AICc / BIC</th><td>{fmt(r.aicc)} / {fmt(r.bic)}</td></tr>
        <tr><th>Selected rows</th><td data-key="rows">{fit.selection.count} of {fit.time_s.length} · {fit.selection.start_s}–{fit.selection.end_s} s · {fit.mapping.temperature_c} °C</td></tr>
        <tr><th>Reference modulus G(t₀)</th><td>{fmt(r.reference_modulus_mpa)} MPa</td></tr>
        <tr><th>Engine</th><td>{fit.config.scientific_engine}</td></tr>
        {fit.saved && <tr><th>Pinned</th><td>run {fit.run_id} · revision {fit.revision_id} · dataset {fit.dataset_sha256?.slice(0, 16)}…</td></tr>}
      </tbody></table>
      {[...new Set([...r.flags, ...r.warnings])].map((w, i) => <p key={i} className="warning">{w}</p>)}
      <ScientificPlot controller={plot} filename={fit.saved ? `relaxation_fit_${fit.run_id!.slice(0, 8)}` : "relaxation_fit"}/>
      <p className="hint">SVG: the camera button of the plot. CSV: method, result and every source row with its selection and fitted modulus.</p>
      <div className="row compact">
        <button className="subtle" disabled={busy} onClick={exportCsv}>Export fit CSV</button>
        {!fit.saved && (savedDatasetId ? <button className="primary" disabled={busy} onClick={save}>Save fit</button>
          : <span className="muted">Save the dataset first to save this fit.</span>)}
      </div>
    </div>}
    {savedDatasetId && <div className="relaxation-saved"><h4>Saved fits of this dataset</h4>
      {list.length ? <ul>{list.map(f => <li key={f.run_id}><button className="link-button" onClick={() => reopen(f.run_id)}>{f.model} · τ {fmt(f.tau_s)} s</button>
        <small> · {f.mapping.temperature_c} °C · {f.mapping.start_s}–{f.mapping.end_s} s</small></li>)}</ul> : <p className="muted">None yet.</p>}</div>}
  </div>;
}
