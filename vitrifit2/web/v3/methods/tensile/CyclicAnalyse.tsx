/** Tests with loading cycles: what each cycle keeps and loses, and one cycle compared between specimens. */
import {useMemo, useState, type ReactNode} from "react";
import type {Data} from "plotly.js";
import {download, light, post, postJson} from "../../files.ts";
import {Chart, Check, Chip, Field, NumberInput, Select, TextInput} from "../../ui.tsx";
import type {Step as Frame} from "../../method.ts";
import {LeftOut, Means, ProblemText, heading, shown, useAnalyses, useSummary, type Mean} from "../dma/studio.tsx";
import {cyclicDone, cyclicRequest, cyclicState, fromPercent, looks, toPercent, type Analysis, type CycleRows, type Cyclic, type FigureSettings, type Mechanics, type Recipe, type Specimen} from "./model.ts";
import {Zeros} from "./MoreMethods.tsx";

type Proposal = {id: string; cycles: (CycleRows & {end_is_last_row: boolean})[]; notes: string[]};
type Compared = {cyclic: {rows: {specimen_id: string; name: string; label: string; unit: string; valid: boolean; value: number | null; reason: string | null}[]; excluded: {name: string; reason: string}[]; means: Mean[]}};
const NONE: Mechanics["corrections"] = {compliance: null, strain_zero: null, stress_zero: null, toe: false};
const RESULTS: [string, string][] = [["Peak strain", "1"], ["σ peak", "Pa"], ["W load", "J/m³"], ["W net", "J/m³"], ["W net / W load", "1"], ["ε res", "1"], ["σ peak / σ peak,1", "1"]];

export default function CyclicAnalyse({step, tabs}: {step: Frame<Analysis, FigureSettings>; tabs: ReactNode}) {
  const {doc, setAnalysis, setFigure, go, fail} = step, a = doc.analysis, look = useMemo(() => looks(doc, "cyclic"), [doc]), [selected, setSelected] = useState(""), [compare, setCompare] = useState(false), [proposal, setProposal] = useState<Proposal | null>(null), [smallest, setSmallest] = useState<number | null>(null);
  const ready = a.cyclic.filter(c => c.specimen.confirmed), c = ready.find(x => x.specimen.id === selected) ?? ready[0], s = c.specimen, r = c.recipe, result = a.cyclic_results[s.id], state = cyclicState(a, c), an = result?.analysis;
  const edit = (id: string, patch: Partial<Cyclic>) => setAnalysis(x => ({...x, cyclic: x.cyclic.map(o => o.specimen.id === id ? {...o, ...patch} : o)})), recipe = (patch: Partial<Recipe>) => edit(s.id, {recipe: {...r, ...patch}});
  const specimen = (x: Cyclic, patch: Partial<Specimen>) => edit(x.specimen.id, {specimen: {...x.specimen, ...patch}, 
    // A cycle that starts, peaks or ends on a row that is left out has to be found again.
    ...(patch.excluded_rows && x.recipe.cycles?.some(q => [q.start_row, q.peak_row, q.end_row].some(v => patch.excluded_rows!.includes(Number(v)))) ? {recipe: {...x.recipe, cycles: null}} : {})});
  const tasks = ready.map(x => ({id: x.specimen.id, current: cyclicState(a, x) === "current", request: cyclicRequest(x), body: () => ({source: doc.sources[x.specimen.pick.source], test: x})}));
  const {problem, retry} = useAnalyses("tensile/cyclic", tasks, (id, v) => setAnalysis(x => x.cyclic.some(o => o.specimen.id === id) ? {...x, cyclic_results: {...x.cyclic_results, [id]: v}} : x));
  const done = ready.some(x => cyclicDone(a, x)), found = useSummary<Compared>(doc, compare && done), proposed = proposal?.id === s.id ? proposal : null, marks = proposed?.cycles ?? r.cycles ?? [];

  const {data, ids} = useMemo(() => {
    const data: Data[] = [], ids: string[] = [];
    for (const x of ready) {
      const v = a.cyclic_results[x.specimen.id], l = look[x.specimen.id], on = x.specimen.id === s.id, curve = v?.curve[v.analysis.basis];
      if (!curve) continue;
      ids.push(x.specimen.id);
      data.push({type: "scatter", mode: "lines", name: l.label, x: curve.strain.map(e => e * 100), y: curve.stress_pa.map(p => p / 1e6), customdata: v.curve.rows, opacity: on ? 1 : .35, line: {color: l.color, width: on ? 2 : 1.4}, hovertemplate: `${l.label}<br>%{x:.4g} %, %{y:.4g} MPa<br>File row %{customdata}<extra></extra>`} as Data);
      if (!on) continue;
      const at = new Map(v.curve.rows.map((row, i) => [String(row), i])), peaks = marks.flatMap((m, k) => at.has(m.peak_row) ? [[at.get(m.peak_row)!, k + 1]] : []);
      ids.push(x.specimen.id);
      data.push({type: "scatter", mode: "text+markers", showlegend: false, x: peaks.map(([i]) => curve.strain[i] * 100), y: peaks.map(([i]) => curve.stress_pa[i] / 1e6), text: peaks.map(([, k]) => String(k)), textposition: "top center", marker: {size: 8, color: l.color, symbol: proposed ? "circle-open" : "circle"},
        hovertemplate: "Peak of cycle %{text}<extra></extra>"} as Data);
    }
    return {data, ids};
  }, [a.cyclic, a.cyclic_results, look, s.id, proposed]);
  const layout = useMemo(() => ({uirevision: "cyclic", xaxis: {title: {text: "Engineering strain (%)"}}, yaxis: {title: {text: "Engineering stress (MPa)"}}}), []);

  const strains = result?.curve.raw.strain ?? [], usual = strains.length ? Number(((strains.reduce((x, y) => Math.max(x, y)) - strains.reduce((x, y) => Math.min(x, y))) * 10).toPrecision(1)) : null, least = smallest ?? usual;
  const search = () => postJson<Omit<Proposal, "id">>("tensile/cyclic/propose", {source: doc.sources[s.pick.source], test: c, min_amplitude: fromPercent(least!)}).then(v => setProposal({...v, id: s.id}), fail);
  const use = () => { recipe({cycles: proposed!.cycles.map(({start_row, peak_row, end_row}) => ({start_row, peak_row, end_row}))}); setProposal(null); };
  const row = (k: number, patch: Partial<CycleRows>) => recipe({cycles: r.cycles!.map((o, i) => i === k ? {...o, ...patch} : o)});
  const last = result?.curve.rows, stress = (label: string, key: "reference_stress" | "closure_stress_tolerance", hint?: string) => <Field label={`${label} (${r[key]?.unit ?? "MPa"})`} hint={hint}>{id => <NumberInput id={id} value={r[key]?.value ?? null} onChange={v => recipe({[key]: v === null ? null : {value: v, unit: r[key]?.unit ?? "MPa"}})}/>}</Field>;
  const strain = (label: string, key: "matched_strain" | "closure_strain_tolerance" | "peak_strain_tolerance", hint?: string) => <Field label={label} hint={hint}>{id => <NumberInput id={id} value={r[key] === null ? null : toPercent(r[key]!)} onChange={v => recipe({[key]: v === null ? key === "matched_strain" ? null : 0 : fromPercent(v)})}/>}</Field>;
  const csv = (table: string, name: string) => post("tensile/export/" + table, light(doc)).then(async v => download(await v.blob(), name), fail);
  const terms = a.cycle_compare, term = (patch: Partial<Analysis["cycle_compare"]>) => setAnalysis(x => ({...x, cycle_compare: {...x.cycle_compare, ...patch}})), labels = [...new Map((found?.cyclic.rows ?? []).map(q => [q.label, q.unit]))];
  const corrected = r.corrections ?? NONE, correct = (patch: Partial<Mechanics["corrections"]>) => { const next = {...corrected, ...patch}; recipe({corrections: next.compliance || next.strain_zero || next.stress_zero ? next : null}); };
  return <main className="split"><section>
    <header className="title"><div><h1>Analyse the loading cycles</h1><p>Find the cycles, check them on the curve, then use them. Results follow the settings.</p></div>{tabs}</header>
    {data.length ? <Chart data={data} layout={layout} label="Stress against strain with the peak of each cycle. The results are in the table below." onPoint={curve => setSelected(ids[curve] ?? s.id)}/>
      : <p className="empty">{problem(tasks.find(t => t.id === s.id)!) ? "This test cannot be drawn yet. See below." : "Reading the curves…"}</p>}
    <div className="scroll"><table><thead><tr><th>Specimen</th><th>Material</th><th className="n">Cycles</th><th>Result</th></tr></thead>
      <tbody>{ready.map((x, i) => { const p = problem(tasks[i]), now = cyclicState(a, x) === "current", v = a.cyclic_results[x.specimen.id]?.analysis;
        return <tr key={x.specimen.id} className={x === c ? "on" : ""}><td><button className="pickcurve" aria-pressed={x === c} onClick={() => setSelected(x.specimen.id)}><i style={{background: look[x.specimen.id].color}}/>{x.specimen.name}</button>
            {x.specimen.excluded_rows.length > 0 && <small>{x.specimen.excluded_rows.length} row{x.specimen.excluded_rows.length > 1 ? "s" : ""} left out</small>}</td><td>{x.specimen.material}</td><td className="n">{x.recipe.cycles?.length ?? "—"}</td>
          <td>{p ? <><Chip kind="warn">Not possible</Chip><ProblemText p={p} retry={() => retry(x.specimen.id)} leaveOut={rows => specimen(x, {excluded_rows: [...new Set([...x.specimen.excluded_rows, ...rows])].sort((m, n) => m - n)})}/></> : !now ? <Chip kind="plain">Calculating…</Chip>
            : v.cycles ? <Chip kind="good">Current</Chip> : <Chip kind="warn">Set the cycles</Chip>}{!x.specimen.included && <small>Not in figures and means</small>}
            {now && v.cycles && v.warnings.map(w => <small key={w} className="doubt">{w}</small>)}</td></tr>; })}</tbody></table></div>
    {state === "current" && an.cycles && <div className="scroll"><table><caption>Cycles of {s.name}</caption><thead><tr><th>Cycle</th>{RESULTS.map(([l, u]) => <th key={l} className="n">{heading(l, u, "%")}</th>)}{r.matched_strain !== null && <><th className="n">σ at {toPercent(r.matched_strain)} % (MPa)</th><th className="n">Softening there (%)</th></>}</tr></thead>
      <tbody>{an.cycles.map(q => { const more = an.series?.cycles.find(o => o.cycle === q.cycle);
        return <tr key={q.cycle}><td>{q.cycle}{q.status !== "closed" && <small>{q.status === "open" ? "loop not closed" : q.status}</small>}</td>
          {[q.peak_strain, q.peak_stress, q.loading_work, q.net_work, q.loss_ratio, q.residual_strain.value, more?.peak_stress_retention].map((v, k) => <td key={k} className="n">{shown(v, RESULTS[k][1], "%")}</td>)}
          {r.matched_strain !== null && <><td className="n">{shown(more?.matched_stress, "Pa")}{more?.matched_reason && <small className="doubt">{more.matched_reason}</small>}</td><td className="n">{shown(more?.matched_softening, "1", "%")}</td></>}</tr>; })}</tbody></table>
      {an.cycles.flatMap(q => q.warnings.map(w => <small key={q.cycle + w} className="doubt wide">Cycle {q.cycle}: {w}</small>))}
      {[...new Set(an.cycles.map(q => q.residual_strain.reason).filter(Boolean))].map(w => <small key={w}>ε res: {w}</small>)}</div>}
    {done && <Check label="Compare one cycle of all specimens" checked={compare} onChange={setCompare}/>}
    {compare && done && <><div className="toolbar"><Field label="Cycle">{id => <NumberInput id={id} min={1} value={terms.cycle} onChange={v => v && term({cycle: Math.round(v)})}/>}</Field>
      <Field label="Peak strain (%)">{id => <NumberInput id={id} value={terms.target_peak_strain === null ? null : toPercent(terms.target_peak_strain)} onChange={v => term({target_peak_strain: v === null ? null : fromPercent(v)})}/>}</Field>
      <Field label="Peak strains may differ by (%)">{id => <NumberInput id={id} min={0} value={toPercent(terms.peak_tolerance)} onChange={v => term({peak_tolerance: fromPercent(v ?? 0)})}/>}</Field></div>
      {labels.length > 0 && <div className="scroll"><table><caption>Cycle {terms.cycle}</caption><thead><tr><th>Specimen</th>{labels.map(([l, u]) => <th key={l} className="n">{heading(l, u, "%")}</th>)}</tr></thead>
        <tbody>{[...new Set(found!.cyclic.rows.map(q => q.specimen_id))].map(id => <tr key={id}><td>{found!.cyclic.rows.find(q => q.specimen_id === id)!.name}</td>{labels.map(([l]) => { const q = found!.cyclic.rows.find(o => o.specimen_id === id && o.label === l);
          return <td key={l} className="n" title={q?.reason ?? undefined}>{shown(q?.value, q?.unit ?? "", "%")}</td>; })}</tr>)}</tbody></table></div>}
      {found?.cyclic.excluded.map(x => <small key={x.name} className="doubt">{x.name}: {x.reason}</small>)}
      {found && found.cyclic.means.length > 0 && <Means means={found.cyclic.means} ratio="%" things="specimens"/>}</>}
    {done && <div className="next"><button onClick={() => csv("cycles", "tensile cycles.csv")}>Download cycles (CSV)</button>{compare && (found?.cyclic.means.length ?? 0) > 0 && <button onClick={() => csv("cycle_means", "tensile cycle means.csv")}>Download means (CSV)</button>}</div>}
  </section><aside>
    <h2 className="dma-name"><i className="dot" style={{background: look[s.id].color}}/>{s.name}</h2>
    <fieldset><legend>Cycles</legend><Field label="Smallest turn of the strain that counts (%)">{id => <NumberInput id={id} min={1e-6} value={least} onChange={setSmallest}/>}</Field>
      <button disabled={!least || !result} onClick={search}>Find the cycles</button>
      {proposed && (proposed.cycles.length ? <><p>{proposed.cycles.length} cycle{proposed.cycles.length === 1 ? "" : "s"} found. The peaks are marked on the curve.</p><button className="primary" onClick={use}>Use {proposed.cycles.length === 1 ? "this cycle" : `these ${proposed.cycles.length} cycles`}</button></> : <p>No cycle was found. Try a smaller turn.</p>)}
      {proposed?.notes.map(n => <small key={n}>{n}</small>)}</fieldset>
    <details><summary>Rows of the cycles</summary>{(r.cycles ?? []).map((q, k) => <fieldset key={k}><legend>Cycle {k + 1}</legend><div className="two">{([["Start", "start_row"], ["Peak", "peak_row"], ["End", "end_row"]] as const).map(([label, key]) =>
        <Field key={key} label={label}>{id => <TextInput id={id} aria-label={`${label} row of cycle ${k + 1}`} value={q[key] ?? ""} onChange={v => (key === "end_row" || v.trim()) && row(k, {[key]: v.trim() || null})}/>}</Field>)}</div>
        <button className="link" onClick={() => recipe({cycles: r.cycles!.length > 1 ? r.cycles!.filter((_, i) => i !== k) : null})}>Remove cycle {k + 1}</button></fieldset>)}
      <button disabled={!last} onClick={() => recipe({cycles: [...r.cycles ?? [], {start_row: r.cycles?.at(-1)?.end_row ?? String(last![0]), peak_row: String(last![last!.length - 1]), end_row: null}]})}>Add a cycle</button></details>
    {stress("Residual strain at a stress of", "reference_stress", "Where the unloading curve reaches this stress. Often 0.")}
    {strain("Compare the stress at a strain of (%)", "matched_strain")}
    <details open={Boolean(r.closure_strain_tolerance || r.closure_stress_tolerance || r.peak_strain_tolerance) || undefined}><summary>What counts as equal</summary>
      {strain("Peak strains (%)", "peak_strain_tolerance")}{strain("Closed loop, strain (%)", "closure_strain_tolerance")}{stress("Closed loop, stress", "closure_stress_tolerance")}</details>
    <details open={Boolean(r.corrections) || undefined}><summary>Corrections</summary><p>They make a second curve, and the cycles are then measured on it. The measured data stay as they are.</p><Zeros key={s.id} c={corrected} displacement={s.pick.strain_from !== "strain"} correct={correct}/></details>
    {ready.length > 1 && <button onClick={() => setAnalysis(x => ({...x, cyclic: x.cyclic.map(o => o.specimen.confirmed ? {...o, recipe: {...r, cycles: o.recipe.cycles}} : o)}))}>Use these settings for all cyclic tests</button>}
    <details><summary>Rows and use</summary><LeftOut rows={s.excluded_rows} first={s.pick.first_row} last={s.pick.last_row} onChange={excluded_rows => specimen(c, {excluded_rows})}/>
      <Check label="Use in figures and means" checked={s.included} onChange={included => specimen(c, {included})}/></details>
    <button className="primary" disabled={!done} onClick={() => { setFigure({plot: "cyclic"}); go("Figure"); }}>Continue to figure</button>
    <details><summary>Method</summary><p>All values come from the cyclic engine of VitriFit 2.1, on engineering stress and strain. Work is the area under the measured points. The loss ratio is the net work of a cycle over its loading work. {result && `Stress: ${result.stress_origin}. Strain: ${result.strain_origin}.`}</p></details>
  </aside></main>;
}
