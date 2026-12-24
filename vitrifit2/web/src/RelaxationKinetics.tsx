import StatusLabel from "./StatusLabel";
import { useEffect, useState } from "react";
import Plot from "react-plotly.js";
import type { Data } from "plotly.js";
import { api, errorMessage } from "./api";
import { latestCurrent, type FitRun } from "./RelaxationFitOverlay";
import {ExploratoryChoice,UnqualifiedNote,unqualifiedReason,unqualifiedRuns} from "./Qualification";

// CL-68 Kinetics: the existing Arrhenius/VFT calculation (/api/compare mode "kinetics") on the
// saved fits of the open relaxation run. Including or excluding a temperature only changes which
// saved fits are sent; τ values, policies and the regression are the backend's. Saving creates an
// ordinary saved kinetics comparison, which Compare opens with its advanced tools.
type Curve = { id: string; temperature_c: number; source_curve_id: string };
const POLICY = "equal_temperature_mean_ln_tau_v1";

export function kineticTraces(result: any, model: string) {
  const obs: any[] = (result.samples ?? []).flatMap((s: any) => s.observations ?? []);
  const traces: Data[] = [
    { type: "scatter", mode: "markers", name: unqualifiedRuns(result).length ? "Included τ (unqualified)" : "Included τ", x: obs.map(o => 1000 / (o.temperature_c + 273.15)), y: obs.map(o => Math.log(o.tau_s)),
      marker: { size: 9, color: "#1b528e" }, text: obs.map(o => `${o.temperature_c} °C · ${o.source_curve_id}`) },
    ...(result.samples ?? []).filter((s: any) => s.fitted_curve).map((s: any) => ({ type: "scatter", mode: "lines", name: `${model} fit`,
      x: s.fitted_curve.x_1000_per_k, y: s.fitted_curve.ln_tau, line: { color: "#b77924", width: 2 } } as Data)),
  ];
  return traces;
}

export default function RelaxationKinetics({ curves, runs, preset, busy, onOpenCompare }: {
  curves: Curve[]; runs: FitRun[]; preset: string[]; busy: boolean; onOpenCompare: (comparisonId: string) => void;
}) {
  const fits = runs.filter(r => curves.some(c => c.id === r.curve_id));
  const [chosen, setChosen] = useState<string[]>([]);
  const [exploratory, setExploratory] = useState<string[]>([]);
  const [model, setModel] = useState("Arrhenius");
  const [result, setResult] = useState<any>(null);
  const [resultKey, setResultKey] = useState("");
  const [saved, setSaved] = useState<{ id: string; name: string } | null>(null);
  const [error, setError] = useState("");
  const [working, setWorking] = useState(false);
  const curveKey = curves.map(c => c.id).join("|");
  // Default: the newest current fit per temperature, or the fits handed over from Fit & Overlay.
  useEffect(() => {
    const valid = preset.filter(id => fits.some(r => r.id === id && r.is_current));
    setChosen(valid.length ? valid : curves.flatMap(c => { const r = latestCurrent(runs, c.id); return r ? [r.id] : []; }));
    setExploratory([]); setResult(null); setSaved(null); setError("");
  }, [curveKey, preset.join("|")]);
  const exploratory_run_ids = exploratory.filter(id => chosen.includes(id));
  const key = model + ":" + chosen.join("|") + ":" + exploratory_run_ids.join("|");
  const current = result && resultKey === key;

  async function calculate() {
    setWorking(true); setError(""); setSaved(null);
    try { setResult(await api("/compare", "POST", { run_ids: chosen, mode: "kinetics", capture: true, temperature_c: 0, kinetic_model: model, windows: {}, arrhenius_policy: POLICY, exploratory_run_ids })); setResultKey(key); }
    catch (e) { setResult(null); setError(errorMessage(e)); } finally { setWorking(false); }
  }
  async function save() {
    const name = window.prompt("Name this kinetic analysis", `${model} kinetics`);
    if (!name?.trim()) return;
    setWorking(true); setError("");
    try {
      const s = await api<{ id: string }>("/comparisons", "POST", { name, run_ids: chosen, mode: "kinetics", pin_kinetics: true, preview_id: result.preview_id,
        settings: { temperature_c: 0, kinetic_model: model, windows: {}, arrhenius_policy: POLICY, exploratory_run_ids } });
      setSaved({ id: s.id, name });
    } catch (e) { setError(errorMessage(e)); } finally { setWorking(false); }
  }

  const sample = current ? result.samples?.[0] : null;
  const included = new Set<string>(current ? result.eligibility?.included_run_ids ?? chosen : []);
  const traces = current ? kineticTraces(result,model) : [];
  const byTemperature = [...new Set(fits.map(r => r.temperature_c))].sort((a, b) => a - b);

  return <section className="card" aria-label="Kinetics">
    <h2>Kinetics (Arrhenius / VFT)</h2>
    <p className="hint">Choose which saved fits enter the analysis. Unticking a temperature excludes it; nothing is deleted. Fits must share one τ definition; stale fits cannot be used.</p>
    <div className="kinetics-fits" role="group" aria-label="Saved fits for kinetics">
      {byTemperature.map(t => <fieldset key={t} className="kinetics-temperature"><legend>{t} °C</legend>
        {fits.filter(r => r.temperature_c === t).map(r => <label key={r.id} className={"axis-trace" + (r.is_current ? "" : " stale")}>
          <input type="checkbox" aria-label={`Include ${t} °C ${r.model} ${r.id.slice(0, 6)}`} disabled={!r.is_current || busy || working}
            checked={chosen.includes(r.id)} onChange={e => setChosen(s => e.target.checked ? [...s, r.id] : s.filter(x => x !== r.id))} />
          {r.model} · τ {r.results.tau_s?.toPrecision(4)} s{!r.is_current && <> <StatusLabel status="stale"/></>}</label>)}
      </fieldset>)}
      {!fits.length && <p className="muted">No saved fits for this run yet. Fit curves in Fit &amp; Overlay first.</p>}
    </div>
    <ExploratoryChoice disabled={busy || working} chosen={exploratory_run_ids} onChange={setExploratory}
      items={fits.filter(r => chosen.includes(r.id)).map(r => ({ id: r.id, reason: unqualifiedReason(r.model, r.results), label: `${r.temperature_c} °C ${r.model} ${r.id.slice(0, 6)}` }))} />
    <div className="controls">
      <label className="field">Kinetic model<select aria-label="Kinetic model" value={model} onChange={e => setModel(e.target.value)}><option>Arrhenius</option><option>VFT</option></select></label>
      <button className="primary" disabled={busy || working || chosen.length < 2} onClick={calculate}>Calculate {model}</button>
      <button className="subtle" disabled={busy || working || !current} onClick={save}>Save kinetic analysis</button>
    </div>
    {model === "Arrhenius" && <p className="hint">Equal-weight mean ln(τ) per exact stored temperature; all replicates remain visible. The confidence interval is conditional on fitted τ.</p>}
    {error && <p className="error" role="alert">{error}</p>}
    {result && !current && <p className="hint">The selection or model changed. Calculate again to update the result.</p>}
    {current && <UnqualifiedNote show={unqualifiedRuns(result).length > 0} />}
    {current && sample && <>
      <table className="results" aria-label="Kinetic result"><thead><tr><th>Temperatures</th><th>Fits</th>
        {model === "VFT" ? <><th>A</th><th>B (K)</th><th>T₀ (K)</th></> : <><th>Ea (kJ/mol)</th><th>Ea 95% CI (kJ/mol)</th></>}
        <th>R²</th><th>Notes</th></tr></thead>
        <tbody><tr><td>{sample.n_distinct_temperatures}</td><td>{sample.n_observations}</td>
          {model === "VFT" ? ["A", "B", "T0"].map(p => <td key={p}>{sample.parameters?.[p]?.toPrecision(4) ?? "—"}</td>)
            : <><td>{sample.Ea_kj_mol?.toFixed(2) ?? "—"}</td><td>{sample.Ea_ci95_kj_mol?.map((v: number) => v.toFixed(2)).join(" to ") ?? "—"}</td></>}
          <td>{sample.r2?.toFixed(4) ?? "—"}</td><td>{sample.warning || "Fit available"}</td></tr></tbody></table>
      {(result.eligibility?.excluded ?? []).map((x: any) => <p className="warning" key={x.run_id}>{x.temperature_c} °C excluded: {x.reason}</p>)}
      {(result.eligibility?.warnings ?? []).map((x: any) => <p className="hint" key={x.run_id + x.reason}>{x.temperature_c} °C: {x.reason}</p>)}
      <div aria-label="Kinetics plot"><Plot data={traces} layout={{ autosize: true, margin: { l: 60, r: 20, t: 20, b: 50 },
        xaxis: { title: { text: "1000 / T (1/K)" } }, yaxis: { title: { text: "ln τ (τ in s)" } }, legend: { orientation: "h", y: -0.25 },
        paper_bgcolor: "#fff", plot_bgcolor: "#fff" }} useResizeHandler style={{ width: "100%", height: 340 }} config={{ displaylogo: false, responsive: true }} /></div>
      <p className="hint">{included.size} fit{included.size === 1 ? "" : "s"} included by the calculation.</p>
    </>}
    {saved && <p className="ok-text" role="status">Saved “{saved.name}”. <button className="subtle" onClick={() => onOpenCompare(saved.id)}>Open in Compare for predictions, windows and trends</button></p>}
  </section>;
}
