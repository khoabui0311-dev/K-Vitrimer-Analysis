import {useTimeAxis} from "./useTimeAxis";
import { useEffect, useMemo, useState } from "react";
import Plot from "react-plotly.js";
import type { Data } from "plotly.js";
import { api, errorMessage } from "./api";
import { curveDisplayData, type CurveDisplay } from "./comparisonCurveDisplay";

// CL-68 Fit & Overlay: one table of the saved fits for the curves of the open relaxation run,
// fitting of selected curves (through the caller's existing fit call), and a measured-vs-fitted
// overlay drawn from the existing /api/compare "curves" response (pinned revisions, no refits).
export type FitRun = { id: string; curve_id: string; temperature_c: number; source_curve_id: string; model: string;
  tau_definition: string; is_current: boolean; results: { tau_s?: number; r2?: number; beta?: number; flags?: string[]; flag_codes?: string[] } };
type Curve = { id: string; temperature_c: number; source_curve_id: string };

/** Newest current fit per curve (the API lists runs in creation order). */
export function latestCurrent(runs: FitRun[], curveId: string) {
  return runs.filter(r => r.curve_id === curveId && r.is_current).at(-1) ?? null;
}

export default function RelaxationFitOverlay({ curves, runs, busy, onFitCurves, onShowFit, onUseInKinetics, onReliability }: {
  curves: Curve[]; runs: FitRun[]; busy: boolean;
  onFitCurves: (curveIds: string[]) => void; onShowFit: (run: FitRun) => void;
  onUseInKinetics: (runIds: string[]) => void; onReliability: (runId: string) => void;
}) {
  const clock=useTimeAxis();
  const [toFit, setToFit] = useState<string[]>([]);
  const [overlay, setOverlay] = useState<string[]>([]);
  const [display, setDisplay] = useState<CurveDisplay>("absolute_mpa");
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  const curveIds = curves.map(c => c.id).join("|");
  useEffect(() => { setToFit([]); setOverlay([]); setData(null); setError(""); }, [curveIds]);
  // Keep the overlay selection on the newest current fits after a refit.
  const latest = useMemo(() => Object.fromEntries(curves.map(c => [c.id, latestCurrent(runs, c.id)])), [curves, runs]);
  useEffect(() => { setOverlay(o => o.filter(id => runs.some(r => r.id === id && r.is_current))); }, [runs]);

  useEffect(() => {
    setError(""); setData(null);
    if (overlay.length < 2) return;
    const controller = new AbortController();
    api("/compare", "POST", { run_ids: overlay, mode: "curves", temperature_c: 0,
      kinetic_model: "Arrhenius", windows: {} }, controller.signal)
      .then(series => { if (!controller.signal.aborted) setData(series); })
      .catch(e => { if (!controller.signal.aborted) setError(errorMessage(e)); });
    return () => controller.abort();
  }, [overlay.join("|")]);

  const colors = ["#2563eb", "#b45309", "#0f766e", "#7c3aed", "#be185d", "#475569", "#15803d", "#9a3412"];
  const traces: Data[] = (data?.curves ?? []).flatMap((row: any, i: number) => {
    const v = curveDisplayData(row, display), color = colors[i % colors.length], name = `${row.temperature_c} °C · ${row.model}`;
    const out: Data[] = [{ type: "scatter", mode: "markers", name: name + " measured", x: clock.values(row.time_s), y: v.retained, marker: { color, size: 5 }, legendgroup: row.run_id }];
    if (row.fit_time_s?.length && v.fit.length === row.fit_time_s.length)
      out.push({ type: "scatter", mode: "lines", name: name + " fit", x: clock.values(row.fit_time_s), y: v.fit, line: { color, width: 2 }, legendgroup: row.run_id });
    return out;
  });
  const fmt = (x: number | undefined, d = 4) => x == null || !Number.isFinite(x) ? "—" : Number(x).toPrecision(d);

  return <section className="card" aria-label="Fit results and overlay">
    <h2>Fit results for this run</h2>
    <p className="hint">One row per curve. Fits are saved revisions; refitting adds a new one and never overwrites. Stale fits belong to an earlier trim revision.</p>
    <div className="measurement-table-wrap"><table className="results fit-results" aria-label="Fit results">
      <thead><tr><th>Fit</th><th>Curve</th><th>Latest current fit</th><th>τ (s)</th><th>β</th><th>R²</th><th>Saved fits</th><th>Overlay</th><th></th></tr></thead>
      <tbody>{curves.map(c => {
        const r = latest[c.id], all = runs.filter(x => x.curve_id === c.id), stale = all.filter(x => !x.is_current).length;
        return <tr key={c.id}>
          <td><input type="checkbox" aria-label={`Fit ${c.temperature_c} °C`} checked={toFit.includes(c.id)} disabled={busy}
            onChange={e => setToFit(s => e.target.checked ? [...s, c.id] : s.filter(x => x !== c.id))} /></td>
          <td>{c.temperature_c} °C · {c.source_curve_id}</td>
          <td>{r ? r.model : <span className="muted">Not fitted</span>}{r?.results.flags?.length ? <span className="warning-text"> · {r.results.flags.length} flag{r.results.flags.length === 1 ? "" : "s"}</span> : null}</td>
          <td>{fmt(r?.results.tau_s, 5)}</td><td>{r?.results.beta == null ? "—" : Number(r.results.beta).toFixed(3)}</td>
          <td>{r?.results.r2 == null ? "—" : Number(r.results.r2).toFixed(4)}</td>
          <td>{all.length}{stale ? ` (${stale} stale)` : ""}</td>
          <td><input type="checkbox" aria-label={`Overlay ${c.temperature_c} °C`} disabled={!r || busy} checked={!!r && overlay.includes(r.id)}
            onChange={e => r && setOverlay(s => e.target.checked ? [...s, r.id] : s.filter(x => x !== r.id))} /></td>
          <td>{r && <><button className="subtle" onClick={() => onShowFit(r)} aria-label={`Show fit ${c.temperature_c} °C`}>Show</button>{" "}
            <button className="subtle" onClick={() => onReliability(r.id)} aria-label={`Reliability ${c.temperature_c} °C`}>Reliability</button></>}</td>
        </tr>;
      })}</tbody></table></div>
    <div className="controls">
      <button className="subtle" disabled={busy} onClick={() => setToFit(toFit.length === curves.length ? [] : curves.map(c => c.id))}>
        {toFit.length === curves.length ? "Clear fit selection" : "Select all curves to fit"}</button>
      <button className="primary" disabled={busy || !toFit.length} onClick={() => { onFitCurves(toFit); setToFit([]); }}>
        {toFit.length ? `Fit ${toFit.length} selected curve${toFit.length === 1 ? "" : "s"}` : "Fit selected curves"}</button>
      <button className="subtle" disabled={busy || curves.every(c => !latest[c.id])}
        onClick={() => setOverlay(curves.flatMap(c => latest[c.id] ? [latest[c.id]!.id] : []))}>Overlay all latest fits</button>
      <button className="subtle" disabled={busy || overlay.length < 2} onClick={() => onUseInKinetics(overlay)}>Use overlaid fits in Kinetics</button>
    </div>
    <h3>Measured and fitted curves</h3>
    <label className="field" style={{ maxWidth: 320 }}>Curve display<select value={display} onChange={e => setDisplay(e.target.value as CurveDisplay)}>
      <option value="normalized">Normalized G/G(ref)</option><option value="absolute_mpa">Absolute modulus (MPa)</option></select></label>
    {overlay.length < 2 ? <p className="muted">Tick “Overlay” for two or more fitted curves (or “Overlay all latest fits”) to compare measured points and fits. A single fit is shown above with “Show”.</p>
      : error ? <p className="error" role="alert">{error}</p>
      : !data ? <p className="muted">Loading overlay…</p>
      : <div aria-label="Measured and fitted overlay">
          {data.curves.filter((row:any)=>curveDisplayData(row,display).absoluteFitUnavailable).map((row:any)=>
            <p className="warning" key={row.run_id}>Absolute fit unavailable at {row.temperature_c} °C ({row.fit_absolute_status}). Showing measured points.</p>)}
          {clock.selector}
          <Plot data={traces} layout={{ autosize: true, margin: { l: 60, r: 20, t: 20, b: 50 },
          xaxis: { title: { text: clock.label("Instrument time") }, type: "log" }, yaxis: { title: { text: data.curves?.[0] ? curveDisplayData(data.curves[0], display).yLabel : "" } },
          legend: { orientation: "h", y: -0.25 }, paper_bgcolor: "#fff", plot_bgcolor: "#fff" }}
          useResizeHandler style={{ width: "100%", height: 380 }} config={{ displaylogo: false, responsive: true }} /></div>}
  </section>;
}
