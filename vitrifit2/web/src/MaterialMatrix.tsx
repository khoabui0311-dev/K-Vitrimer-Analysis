import { useEffect, useMemo, useState } from "react";
import { api, apiBlob, errorMessage } from "./api";

type CatalogSource = {
  analysis_id: string; technique: string; project_name: string; sample_name: string;
  specimen_label: string; measurement_id: string; source_filename: string;
  created_at: string; algorithm_version: string;
  source_kind?: "relaxation"|"specimen"; model?: string; tau_definition?: string;
  temperature_c?: number; is_current?: boolean; config?:Record<string,unknown>; measurement_conditions?:Record<string,unknown>;
};
type Source = CatalogSource & {
  measurement_conditions: Record<string, unknown>; config: Record<string, unknown>;
  specimen_metadata: Record<string, unknown>; source_sha256: string;
  revision_id?: string; run_sha256?: string; revision_sha256?: string; is_current_at_save?: boolean;
  kinetic_eligibility?: {eligible:boolean;reason:string|null}; fit_reliability?: Record<string,unknown>|null;
  fit_flags?: string[]; experiment_metadata?: Record<string,unknown>;
};
type Metric = {
  analysis_id: string; metric: string; label: string; unit: string;
  value: number | null; status: string; target_temperature_c: number | null;
  actual_temperature_c: number | null; temperature_offset_c: number | null;
  observation_index: number | null; detail: string;
};
type Summary = {id: string; name: string; created_at: string};
type KineticGroup = {
  group_id:string; sample_name:string; project_name:string; tau_definition:string; model:string;
  policy:string; config:Record<string,unknown>; measurement_conditions:Record<string,unknown>;
  n_distinct_temperatures:number; temperature_range_c:number[]|null;
  included:{run_id:string;temperature_c:number;tau_s:number}[];
  excluded:{run_id:string;temperature_c:number;reason:string}[];
  status:string; ea_kj_mol:number|null; ea_ci95_kj_mol:number[]|null;
  r2_regression:number|null; r2_observations:number|null; warning:string;
};
type Snapshot = Summary & {
  sources: Source[]; rows: Metric[]; limitations: string[];
  target_temperatures_c: number[]; tolerance_c: number; kinetic_groups?: KineticGroup[]; derive_arrhenius?:boolean;
};
const sourceKey = (s:CatalogSource) => (s.source_kind ?? "specimen") + ":" + s.measurement_id;
const groupingTemperature = (r:Metric) => r.metric.startsWith("relax_") ? r.actual_temperature_c : r.target_temperature_c;
const metricKey = (r: Metric) => JSON.stringify([r.metric, groupingTemperature(r)]);
const statusText: Record<string,string> = {
  outside_tolerance: "Outside tolerance", ambiguous_nearest: "Equally near observations",
  not_captured: "Not captured", not_determined: "Not determined", ambiguous_peak: "Tied maximum",
  kinetic_excluded:"Excluded from kinetics"
};
function displayNumber(value: number) {
  return Number(value.toPrecision(7)).toString();
}

export default function MaterialMatrix() {
  const [catalog, setCatalog] = useState<CatalogSource[]>([]);
  const [saved, setSaved] = useState<Summary[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [name, setName] = useState("Material property comparison");
  const [temperatures, setTemperatures] = useState("25");
  const [tolerance, setTolerance] = useState("1");
  const [query, setQuery] = useState("");
  const [technique, setTechnique] = useState("All");
  const [deriveArrhenius,setDeriveArrhenius] = useState(false);
  const [snapshot, setSnapshot] = useState<Snapshot|null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  useEffect(() => {
    let current = true;
    Promise.all([
      api<CatalogSource[]>("/material-matrices/sources"),
      api<Summary[]>("/material-matrices")
    ]).then(([sources, matrices]) => {
      if (current) { setCatalog(sources); setSaved(matrices); }
    }).catch(e => { if (current) setError(errorMessage(e)); })
      .finally(() => { if (current) setBusy(false); });
    return () => { current = false; };
  }, []);
  const visible = catalog.filter(source =>
    (technique === "All" || source.technique === technique) &&
    [source.project_name, source.sample_name, source.specimen_label, source.source_filename]
      .join(" ").toLowerCase().includes(query.trim().toLowerCase()));
  const selection = catalog.filter(s => selected.includes(s.analysis_id));
  const selectedMeasurements = new Set(selection.map(sourceKey));
  const hasRelaxation = selection.some(s => s.source_kind==="relaxation");

  const groups = useMemo(() => {
    const byMetric = new Map<string, {row: Metric; values: Map<string, Metric>}>();
    snapshot?.rows.forEach(row => {
      const key = metricKey(row);
      if (!byMetric.has(key)) byMetric.set(key, {row, values: new Map()});
      byMetric.get(key)!.values.set(row.analysis_id, row);
    });
    // A stable semantic order, independent of source selection order.
    const order = ["dma_storage", "dma_loss", "dma_tan_delta", "dma_alpha_candidate",
      "dsc_slope_temperature", "dsc_tg_onset", "dsc_enthalpy",
      "tensile_modulus", "tensile_max_stress", "tensile_strain_at_max", "tensile_last_strain",
      "relax_fit_tau", "relax_beta", "relax_r2", "relax_fit_plateau", "relax_raw_1e",
      "relax_reference_modulus", "relax_final_modulus", "relax_retained_duration"];
    return Array.from(byMetric.values()).sort((a,b) =>
      order.indexOf(a.row.metric.split(":")[0]) - order.indexOf(b.row.metric.split(":")[0]) ||
      a.row.metric.localeCompare(b.row.metric) ||
      (groupingTemperature(a.row) ?? 0) - (groupingTemperature(b.row) ?? 0));
  }, [snapshot]);

  async function run(action: () => Promise<void>) {
    setBusy(true); setError("");
    try { await action(); } catch (e) { setError(errorMessage(e)); }
    finally { setBusy(false); }
  }
  function create() {
    void run(async () => {
      const parts = temperatures.split(",").map(x => x.trim());
      const targets = parts.map(Number);
      const tol = Number(tolerance);
      if (!name.trim() || !selected.length || parts.some(x => !x) ||
          targets.length > 4 || targets.some(t => !Number.isFinite(t) || t <= -273.15 || t > 2000)
          || new Set(targets).size !== targets.length || !tolerance.trim() ||
          !Number.isFinite(tol) || tol < 0 || tol > 5)
        throw new Error("Select sources, enter a name, 1–4 distinct target temperatures, and a tolerance of 0–5 °C.");
      const result = await api<Snapshot>("/material-matrices", "POST", {
        name: name.trim(),
        analysis_ids: selection.filter(s=>s.source_kind!=="relaxation").map(s=>s.analysis_id),
        relaxation_run_ids: selection.filter(s=>s.source_kind==="relaxation").map(s=>s.analysis_id),
        derive_arrhenius: hasRelaxation && deriveArrhenius,
        target_temperatures_c: targets, tolerance_c: tol
      });
      setSnapshot(result);
      setSaved(old => [{id: result.id, name: result.name, created_at: result.created_at}, ...old.filter(s => s.id !== result.id)]);
    });
  }
  function reopen(id: string) {
    if (!id) { setSnapshot(null); return; }
    void run(async () => { setSnapshot(await api<Snapshot>("/material-matrices/" + encodeURIComponent(id))); });
  }
  function download(format: "csv"|"json") {
    if (!snapshot) return;
    const id = snapshot.id;
    void run(async () => {
      const blob = await apiBlob("/material-matrices/" + encodeURIComponent(id) + "/export." + format);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url; a.download = "VitriFit_Matrix_" + id.slice(0,8) + "." + format;
      a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
  }
  return <section className="card">
    <h2>Material property matrix</h2>
    <p className="muted">Compare pinned specimen analyses side by side. Keep individual measurements and
      experimental conditions separate. Optional Arrhenius groups use explicitly confirmed compatible relaxation fits.</p>
    {error && <p role="alert" className="warning">{error}</p>}
    <fieldset disabled={busy} className="matrix-fieldset">
      <legend>Build a new immutable snapshot</legend>
      <div className="controls">
        <label className="field">Snapshot name<input value={name} maxLength={200} onChange={e=>setName(e.target.value)}/></label>
        <label className="field">DMA target temperatures (°C)<input value={temperatures} onChange={e=>setTemperatures(e.target.value)} placeholder="25, 100"/></label>
        <label className="field">DMA tolerance (± °C)<input type="number" min={0} max={5} step="any" value={tolerance} onChange={e=>setTolerance(e.target.value)}/></label>
      </div>
      <p className="hint">Up to four comma-separated temperatures. DMA uses the uniquely nearest measured row
        within tolerance; unmatched or tied rows remain blank. Other techniques ignore these targets.</p>
      <div className="controls">
        <label className="field">Filter sources<input value={query} placeholder="Sample, project or filename" onChange={e=>setQuery(e.target.value)}/></label>
        <label className="field">Technique<select value={technique} onChange={e=>setTechnique(e.target.value)}>
          {["All", "DMA", "DSC", "Tensile", "Stress relaxation"].map(t=><option key={t}>{t}</option>)}
        </select></label>
        <button onClick={()=>{setSelected([]);setDeriveArrhenius(false);}} disabled={!selected.length}>Clear selection</button>
        <span className="muted">{selected.length} / 40 selected</span>
      </div>
      <div className="matrix-catalog">
        {!visible.length && <p className="muted">No matching supported saved analyses. Import and analyze specimens or fit relaxation curves first.</p>}
        {visible.map(source => {
          const checked = selected.includes(source.analysis_id);
          return <label key={source.analysis_id} className="matrix-source">
            <input type="checkbox" checked={checked}
              disabled={!checked && (selected.length >= 40 || selectedMeasurements.has(sourceKey(source)))}
              onChange={e=>{setSelected(old=>e.target.checked?[...old,source.analysis_id]:old.filter(a=>a!==source.analysis_id));setDeriveArrhenius(false);}}/>
            <span><strong>{source.sample_name} · {source.specimen_label} · {source.technique}</strong>
              <small>{source.project_name} / {source.source_filename} · {source.created_at} · {source.analysis_id.slice(0,8)}</small>
              {source.source_kind==="relaxation" && <><small>{source.temperature_c} °C · {source.tau_definition} · {source.is_current?"Current fit":"Historical / stale revision"} · Plateau {String(source.config?.plateau_mode ?? "unknown")}</small>
                <small>Recorded conditions: {Object.keys(source.measurement_conditions??{}).length?JSON.stringify(source.measurement_conditions):"Not recorded"}</small></>}</span>
          </label>;
        })}
      </div>
      <p className="hint">One analysis per measurement or relaxation curve. Specimen catalog includes reviewed legacy DMA/DSC and tensile analyses only.</p>
      {hasRelaxation && <label className="matrix-source"><input type="checkbox" checked={deriveArrhenius} onChange={e=>setDeriveArrhenius(e.target.checked)}/>
        <span><strong>Compute apparent Arrhenius Ea from selected relaxation fits</strong>
          <small>I confirm that selected relaxation experiments with matching sample, fit settings and recorded conditions are compatible for kinetics. Select only the intended temperature window. Stale or unresolved fits are excluded; at least three distinct eligible temperatures required.</small></span></label>}
      <button className="primary" disabled={!selected.length || !name.trim()} onClick={create}>Save property matrix</button>
    </fieldset>
    <div className="controls">
      <label className="field">Open saved snapshot<select disabled={busy} value={snapshot?.id ?? ""} onChange={e=>reopen(e.target.value)}>
        <option value="">Select saved matrix</option>
        {saved.map(s=><option key={s.id} value={s.id}>{s.name} · {s.created_at}</option>)}
      </select></label>
      {busy && <span role="status" className="muted">Working…</span>}
    </div>
    {snapshot && <div className="matrix-result">
      <h3>{snapshot.name}</h3>
      <p className="muted">Frozen snapshot {snapshot.id.slice(0,8)} · {snapshot.sources.length} analyses ·
        DMA targets {snapshot.target_temperatures_c.join(", ")} °C ± {snapshot.tolerance_c} °C.
        Changes above do not change this report.</p>
      <div className="row">
        <button disabled={busy} onClick={()=>download("csv")}>Export CSV (long format)</button>
        <button disabled={busy} onClick={()=>download("json")}>Export full JSON</button>
      </div>
      <div className="matrix-scroll" tabIndex={0} aria-label="Property matrix, scroll to compare specimens">
        <table className="results matrix-table">
          <thead><tr><th scope="col">Property / unit</th>{snapshot.sources.map(s=>
            <th scope="col" key={s.analysis_id}>{s.sample_name}<small>{s.project_name} · {s.specimen_label} · {s.technique}</small>
              <small>{s.source_filename} · {s.analysis_id.slice(0,8)}</small>{s.source_kind==="relaxation"&&<small>{s.temperature_c} °C · {s.tau_definition} · {s.is_current_at_save?"Current at save":"Stale at save"}</small>}</th>)}</tr></thead>
          <tbody>{groups.map(({row, values})=><tr key={metricKey(row)}>
            <th scope="row">{row.label}<small>{row.unit}{groupingTemperature(row)!==null ? (row.metric.startsWith("relax_") ? " · measured " : " · target ")+groupingTemperature(row)+" °C":""}</small></th>
            {snapshot.sources.map(s=>{
              const v=values.get(s.analysis_id);
              return <td key={s.analysis_id}>{!v ? <span className="muted">Not applicable</span> :
                <><strong>{v.value===null ? "—" : displayNumber(v.value)}</strong>
                  {v.status!=="available" && <small className="warning">{statusText[v.status] ?? v.status}</small>}
                  {v.actual_temperature_c!==null && <small>Measured {displayNumber(v.actual_temperature_c)} °C
                    {v.temperature_offset_c!==null && !v.metric.startsWith("relax_") ? " (Δ "+displayNumber(v.temperature_offset_c)+" °C)" : ""}</small>}
                  <details><summary>Details</summary><small>{v.detail}</small>
                    {v.observation_index!==null && <small>Observation index (0-based): {v.observation_index}</small>}
                  </details></>}
              </td>;
            })}
          </tr>)}</tbody>
        </table>
      </div>
      {snapshot.derive_arrhenius && <><h3>Apparent Arrhenius kinetics</h3>
        <p className="muted">Separate groups by sample, exact fitting configuration and recorded conditions. Each exact measured temperature has equal weight after averaging log τ of its replicates. Confidence intervals are conditional.</p>
        <div className="matrix-scroll" tabIndex={0} aria-label="Apparent Arrhenius kinetic groups">
          <table className="results"><thead><tr>
            <th>Sample / definition</th><th>Eligible temperatures</th><th>Ea (kJ/mol)</th><th>Conditional 95% CI</th><th>R² (means / observations)</th><th>Evidence</th>
          </tr></thead><tbody>{snapshot.kinetic_groups?.map(g=><tr key={g.group_id}>
            <td><strong>{g.sample_name}</strong><small style={{display:"block"}}>{g.project_name} · {g.tau_definition} · {String(g.config.plateau_mode??"unknown")} plateau · group {g.group_id.slice(0,8)}</small></td>
            <td>{g.n_distinct_temperatures} · {g.temperature_range_c?.join("–") ?? "—"} °C</td>
            <td>{g.ea_kj_mol===null?"—":displayNumber(g.ea_kj_mol)}</td>
            <td>{g.ea_ci95_kj_mol?.map(displayNumber).join(" to ") ?? "—"}</td>
            <td>{g.r2_regression===null?"—":displayNumber(g.r2_regression)} / {g.r2_observations===null?"—":displayNumber(g.r2_observations)}</td>
            <td><details><summary>{g.included.length} included · {g.excluded.length} excluded</summary>
              <p className="hint">{g.status==="available"?"Regression available":g.status.replace(/_/g," ")} · {g.warning}</p><p className="hint">{g.policy}</p>
              {g.included.map(x=><p key={x.run_id} className="hint">{x.temperature_c} °C · τ {displayNumber(x.tau_s)} s · {x.run_id}</p>)}
              {g.excluded.map(x=><p key={x.run_id} className="warning">{x.temperature_c} °C · {x.reason} · {x.run_id}</p>)}
              <pre>{JSON.stringify({fit:g.config,conditions:g.measurement_conditions},null,2)}</pre>
            </details></td>
          </tr>)}</tbody></table>
        </div></>}
      <h3>Measurement conditions and provenance</h3>
      {snapshot.sources.map(s=><details key={s.analysis_id} className="matrix-provenance">
        <summary>{s.sample_name} / {s.specimen_label} / {s.technique} · {s.source_filename}</summary>
        <p className="hint">Analysis {s.analysis_id} · {s.algorithm_version} · {s.created_at}</p>
        <p className="hint">Raw SHA-256: {s.source_sha256}</p>
        <strong>Measurement conditions</strong><pre>{JSON.stringify(s.measurement_conditions,null,2)}</pre>
        <strong>Analysis configuration</strong><pre>{JSON.stringify(s.config,null,2)}</pre>
        <strong>Specimen metadata</strong><pre>{JSON.stringify(s.specimen_metadata,null,2)}</pre>
        {s.source_kind==="relaxation"&&<>
          <p className="hint">Pinned revision: {s.revision_id} · {s.is_current_at_save?"Current at save":"Stale at save"}</p>
          <p className="hint">Run SHA-256: {s.run_sha256} · Revision SHA-256: {s.revision_sha256}</p>
          <strong>Kinetic eligibility and fit flags</strong><pre>{JSON.stringify({eligibility:s.kinetic_eligibility,flags:s.fit_flags},null,2)}</pre>
          <strong>Saved fit evidence</strong><pre>{JSON.stringify(s.fit_reliability,null,2)}</pre>
          <strong>Original import metadata</strong><pre>{JSON.stringify(s.experiment_metadata,null,2)}</pre>
        </>}
      </details>)}
      <h3>Interpretation limits</h3>
      <ul className="muted">{snapshot.limitations.map(l=><li key={l}>{l}</li>)}</ul>
    </div>}
  </section>;
}
