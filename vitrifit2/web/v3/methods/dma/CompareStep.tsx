/** Heating and cooling runs side by side, and the shift of a transition with frequency. */
import {useEffect, useMemo, useState} from "react";
import type {Data} from "plotly.js";
import {fmt} from "../../common.ts";
import {download, light, post, postJson} from "../../files.ts";
import {Chart, Check, Chip, Field, NumberInput, Select, TextInput} from "../../ui.tsx";
import type {Step as Frame} from "../../method.ts";
import {LOOKUP, Numbers} from "./HoldAnalyse.tsx";
import {figureSettings, runKey, runName, sampleRequest, stateOf, type Analysis, type Cycles, type FigureSettings, type Run, type Transition} from "./model.ts";
import {Range, heading, shown, useAnalyses} from "./studio.tsx";

type Row = {sample_id: string; segment_index: number; quantity: string; value: number | null; unit: string | null; difference: number | null; valid: boolean; reason: string | null};
type Found = {cycles: {runs: Record<string, {segment: number; name: string | null; direction: string; low_c: number; high_c: number; first_row: number; last_row: number}[]>; result: {warnings: string[]; limits: string} | null; table: Row[]; reason: string | null};
  frequencies: {labels: string[]; points: {id: string; material: string; frequency_hz: number; used: boolean; value: number | null; valid: boolean | null; reason: string | null}[];
    fits: {material: string; warnings: string[]; fit: {valid: boolean; reason: string | null; n?: number; ea_kj_mol?: number; ea_ci95_j_mol?: [number, number]; r_squared?: number; x_inverse_k?: number[]; fitted_ln_hz?: number[]}}[]; limits: string}};
const KIND = {tan_delta_peak: "tan δ peak", loss_peak: "E″ peak", onset: "Onset of the E′ drop"};
/** "storage@120" is the name that the engine gives E′ at 120 °C. */
const say = (q: string) => q === "temperature_rate" ? "Rate" : q.replace(/^(storage|loss|tan_delta)@(.+)$/, (_, s, t) => `${{storage: "E′", loss: "E″", tan_delta: "tan δ"}[s as "loss"]} at ${t} °C`);

export default function CompareStep(step: Frame<Analysis, FigureSettings>) {
  const {doc, setAnalysis, setFigure, go, fail} = step, a = doc.analysis, ready = a.samples.filter(s => s.included && stateOf(a, s) === "current"), several = ready.filter(s => a.results[s.id].segments.length > 1).length > 0;
  const [mode, setMode] = useState<"runs" | "frequencies">(a.frequency_fit.points.length || !several && ready.some(s => s.pick.frequency !== null) ? "frequencies" : "runs"), [found, setFound] = useState<Found | null>(null), [quantity, setQuantity] = useState<"storage" | "loss" | "tan_delta">("tan_delta");
  // Settings may have changed just before this step was opened, so what is missing is calculated here as well.
  const open = a.samples.filter(s => s.confirmed && s.included && stateOf(a, s) !== "current"), tasks = a.samples.filter(s => s.confirmed).map(s => ({id: s.id, current: stateOf(a, s) === "current", request: sampleRequest(s), body: () => ({source: doc.sources[s.pick.source], sample: s})}));
  const {problem} = useAnalyses("dma", tasks, (id, r) => setAnalysis(x => x.samples.some(o => o.id === id) ? {...x, results: {...x.results, [id]: r}} : x));
  const analysis = useMemo(() => ({...a, holds: [], hold_results: {}}), [a.samples, a.results, a.cycles, a.frequency_fit]), some = ready.length > 0;
  useEffect(() => {
    if (!some) { setFound(null); return; }
    const control = new AbortController(), timer = setTimeout(() => postJson<Found>("dma/compare", {analysis}, control.signal).then(setFound, e => { if (e.name !== "AbortError") fail(e); }), 200);
    return () => { clearTimeout(timer); control.abort(); };
  }, [analysis, some]);
  const looks = useMemo(() => figureSettings(doc, step.fonts), [doc]), c = a.cycles, cycles = (patch: Partial<Cycles>) => setAnalysis(x => ({...x, cycles: {...x.cycles, ...patch}})), nameOf = (id: string) => a.samples.find(s => s.id === id)?.name ?? "?";
  const direction = (r: Run) => a.results[r.sample]?.segments[r.segment]?.direction;
  const csv = (table: string, name: string) => post("dma/export/" + table, light(doc)).then(async r => download(await r.blob(), name), fail);

  const runData = useMemo((): Data[] => c.runs.flatMap((r): Data[] => {
    const result = a.results[r.sample], g = result?.segments[r.segment], look = looks.runs[runKey(r)];
    if (!g) return [];
    const cut = <T,>(v: T[]) => v.slice(g.row_start, g.row_end + 1), y = cut(quantity === "tan_delta" ? result.curve.tan_delta : result.curve[`${quantity}_pa`].map(v => v / 1e6));
    return [{type: "scatter", mode: "lines", name: look.label, x: cut(result.curve.temperature_c), y, customdata: cut(result.curve.rows), line: {color: look.color, width: 2, dash: g.direction === "heating" ? "solid" : "dash"}, hovertemplate: `${look.label}<br>%{x:.4g} °C, %{y:.4g}<br>File row %{customdata}<extra></extra>`} as Data];
  }), [a.results, c.runs, looks, quantity]);
  const runLayout = useMemo(() => ({uirevision: quantity, xaxis: {title: {text: "Temperature (°C)"}}, yaxis: {type: quantity === "tan_delta" ? "linear" as const : "log" as const, exponentformat: "power" as const, title: {text: {storage: "E′ (MPa)", loss: "E″ (MPa)", tan_delta: "tan δ"}[quantity]}}}), [quantity]);

  const f = found?.frequencies, fitData = useMemo((): Data[] => (f?.fits ?? []).flatMap((m): Data[] => {
    const look = looks.materials[m.material], points = f!.points.filter(p => p.material === m.material && p.value !== null && p.valid), x = (t: number) => 1000 / (t + 273.15), line = m.fit.valid ? m.fit.x_inverse_k!.map((v, i) => [1000 * v, m.fit.fitted_ln_hz![i]]).sort((p, q) => p[0] - q[0]) : [];
    return look ? [{type: "scatter", mode: "markers", name: look.label, x: points.map(p => x(p.value!)), y: points.map(p => Math.log(p.frequency_hz)), text: points.map(p => nameOf(p.id)), marker: {color: look.color, size: 9, symbol: points.map(p => p.used ? "circle" : "circle-open")}, hovertemplate: "%{text}<br>%{x:.4f} K⁻¹, ln f %{y:.4g}<extra></extra>"} as Data,
      {type: "scatter", mode: "lines", showlegend: false, x: line.map(p => p[0]), y: line.map(p => p[1]), line: {color: look.color, width: 2}, hoverinfo: "skip"} as Data] : [];
  }), [f, looks]);
  const fitLayout = useMemo(() => ({uirevision: "f", xaxis: {title: {text: "1000 / T (K⁻¹)"}}, yaxis: {title: {text: "ln(f / Hz)"}}}), []);

  const quantities = [...new Map((found?.cycles.table ?? []).filter(r => r.quantity !== "cycle").map(r => [r.quantity, r.unit ?? ""]))];
  const toggle = (id: string, g: Found["cycles"]["runs"][string][number], on: boolean) => cycles({runs: on ? [...c.runs, {sample: id, segment: g.segment, first_row: g.first_row, last_row: g.last_row, reference: false}] : c.runs.filter(r => !(r.sample === id && r.segment === g.segment))});
  // One reference for heating and one for cooling.
  const reference = (r: Run, on: boolean) => cycles({runs: c.runs.map(o => runKey(o) === runKey(r) ? {...o, reference: on} : on && direction(o) === direction(r) ? {...o, reference: false} : o)});
  const transition = (i: number, patch: Partial<Transition>) => cycles({transitions: c.transitions.map((t, k) => k === i ? {...t, ...patch} : t)});
  const taken: Transition[] = (() => {
    const s = ready.find(x => x.id === c.runs[0]?.sample && (x.recipe.peaks.length || x.recipe.loss_peaks.length || x.recipe.onset)) ?? ready.find(x => x.recipe.peaks.length || x.recipe.loss_peaks.length || x.recipe.onset), none = {glassy: null, transition: null};
    return s ? [...s.recipe.peaks.map(p => ({kind: "tan_delta_peak" as const, ...p, ...none})), ...s.recipe.loss_peaks.map(p => ({kind: "loss_peak" as const, ...p, ...none})),
      ...(s.recipe.onset ? [{kind: "onset" as const, label: "E′ onset", t_low: null, t_high: null, ...s.recipe.onset}] : [])] : [];
  })();
  const waiting = open.length > 0 && <p className="notes" role="status">{open.map(s => s.name).join(", ")}: {open.some(s => problem(tasks.find(t => t.id === s.id)!)) ? <>no result, so not compared. <button className="link" onClick={() => go("Analyse")}>Open the analysis</button></> : "calculating…"}</p>;
  if (!some) return <main>{waiting}<p className="empty">Analyse at least one ramp first. <button className="link" onClick={() => go("Analyse")}>Open the analysis</button></p></main>;
  const tabs = <div className="choice" role="group" aria-label="What to compare">{([["runs", "Heating and cooling"], ["frequencies", "Frequencies"]] as const).map(([v, t]) => <button key={v} aria-pressed={mode === v} onClick={() => setMode(v)}>{t}</button>)}</div>;

  if (mode === "frequencies") return <main className="split"><section>
    <header className="title"><div><h1>Compare frequencies</h1><p>A straight line of ln f against 1/T gives the apparent activation energy of a transition. Choose the result and the points.</p></div>{tabs}</header>{waiting}
    {!f?.points.length ? <p className="empty">No sample has a frequency yet. <button className="link" onClick={() => go("Data")}>Enter it in Data, under More</button></p> : <>
      {fitData.length > 0 && a.frequency_fit.definition && <Chart data={fitData} layout={fitLayout} label="ln f against 1000 / T. The results are in the table below."/>}
      <div className="scroll"><table><thead><tr><th>Material</th><th className="n">Ea (kJ/mol)</th><th className="n">95 % interval</th><th className="n">R²</th><th className="n">n</th><th>Result</th></tr></thead>
        <tbody>{f.fits.map(m => <tr key={m.material}><td>{m.material || "—"}</td><td className="n">{fmt(m.fit.ea_kj_mol)}</td><td className="n">{m.fit.valid ? m.fit.ea_ci95_j_mol!.map(v => fmt(v / 1000)).join(" to ") : "—"}</td><td className="n">{fmt(m.fit.r_squared)}</td><td className="n">{m.fit.n ?? "—"}</td>
          <td>{m.fit.valid ? <><Chip kind="good">Current</Chip>{m.warnings.map(w => <small key={w} className="doubt">{w}</small>)}</> : <><Chip kind="warn">No line</Chip><small>{m.fit.reason}</small></>}</td></tr>)}</tbody></table></div>
      <div className="scroll"><table><caption>Points</caption><thead><tr><th>In the fit</th><th>Material</th><th className="n">Frequency (Hz)</th><th className="n">{a.frequency_fit.definition || "Temperature"} (°C)</th></tr></thead>
        <tbody>{f.points.map(p => <tr key={p.id}><td><Check label={nameOf(p.id)} checked={p.used} onChange={on => setAnalysis(x => ({...x, frequency_fit: {...x.frequency_fit, points: on ? [...x.frequency_fit.points, p.id] : x.frequency_fit.points.filter(i => i !== p.id)}}))}/></td>
          <td>{p.material}</td><td className="n">{fmt(p.frequency_hz)}</td><td className="n">{p.valid ? shown(p.value, "°C") : "—"}{p.reason && <small className="doubt">{p.reason}</small>}</td></tr>)}</tbody></table></div>
      <div className="next"><button onClick={() => csv("frequencies", "DMA frequencies.csv")}>Download results (CSV)</button></div></>}
  </section><aside>
    <Select label="Temperature of" value={a.frequency_fit.definition} options={[["", "Choose…"], ...(f?.labels ?? []).map((l): [string, string] => [l, l])]} hint={f?.points.length && !f.labels.length ? "Measure a peak or the onset on the ramps first." : undefined}
      onChange={definition => setAnalysis(x => ({...x, frequency_fit: {...x.frequency_fit, definition}}))}/>
    <button disabled={!f?.points.length} onClick={() => setAnalysis(x => ({...x, frequency_fit: {...x.frequency_fit, points: f!.points.map(p => p.id)}}))}>Use all points</button>
    <button className="primary" disabled={!f?.fits.some(m => m.fit.valid)} onClick={() => { setFigure({plot: "frequencies"}); go("Figure"); }}>Continue to figure</button>
    <details><summary>Method</summary><p>{f?.limits}</p></details></aside></main>;

  return <main className="split"><section>
    <header className="title"><div><h1>Compare heating and cooling</h1><p>Every run is measured in the same way. Differences are given to the reference run of the same direction.</p></div>{tabs}</header>{waiting}
    {runData.length ? <><div className="toolbar"><Select label="Show" value={quantity} options={[["tan_delta", "tan δ"], ["storage", "E′"], ["loss", "E″"]]} onChange={v => setQuantity(v as "loss")}/></div>
      <Chart data={runData} layout={runLayout} label="The chosen runs against temperature. The results are in the table below."/></> : <p className="empty">Choose runs at the right.</p>}
    {found?.cycles.reason && <p className="notes" role="status">{found.cycles.reason}</p>}
    {quantities.length > 0 && <div className="scroll"><table><thead><tr><th>Run</th>{quantities.map(([q, u]) => <th key={q} className="n">{heading(say(q), u)}</th>)}</tr></thead>
      <tbody>{c.runs.map(r => { const own = found!.cycles.table.filter(q => q.sample_id === r.sample && q.segment_index === r.segment), refused = own.find(q => q.quantity === "cycle");
        return <tr key={runKey(r)}><td>{nameOf(r.sample)}<small>{runName(a, r)}, {direction(r)}{r.reference ? ", reference" : ""}</small>{refused && <small className="doubt">{refused.reason}</small>}</td>
          {quantities.map(([q]) => { const v = own.find(o => o.quantity === q); return <td key={q} className="n">{v?.valid ? shown(v.value, v.unit ?? "") : "—"}{v?.difference != null && <small>{v.difference > 0 ? "+" : ""}{shown(v.difference, v.unit ?? "")}</small>}{v?.reason && <small className="doubt">{v.reason}</small>}</td>; })}</tr>; })}</tbody></table></div>}
    {found?.cycles.result?.warnings.map(w => <small key={w} className="doubt">{w}</small>)}
    {quantities.length > 0 && <div className="next"><button onClick={() => csv("cycles", "DMA runs.csv")}>Download results (CSV)</button></div>}
  </section><aside>
    <fieldset><legend>Runs</legend>{ready.map(s => <div key={s.id}><small>{s.name}</small>{(found?.cycles.runs[s.id] ?? []).filter(g => g.name).map(g => { const r = c.runs.find(o => o.sample === s.id && o.segment === g.segment);
      return <div key={g.segment}><Check label={`${g.name}, ${g.direction} ${Math.round(g.low_c)} to ${Math.round(g.high_c)} °C`} checked={Boolean(r)} onChange={on => toggle(s.id, g, on)}/>{r && <Check label={`${g.name} is the reference`} checked={r.reference} onChange={on => reference(r, on)}/>}</div>; })}</div>)}</fieldset>
    {c.transitions.map((t, i) => <fieldset key={i}><legend>{KIND[t.kind]}</legend><Field label="Name">{id => <TextInput id={id} value={t.label} onChange={v => v.trim() && transition(i, {label: v.trim().slice(0, 40)})}/>}</Field>
      {t.kind === "onset" ? (["glassy", "transition"] as const).map(k => <Range key={k} label={k === "glassy" ? "Glassy part, °C" : "Drop, °C"} low={t[k]![0]} high={t[k]![1]} onChange={(side, v) => v !== null && transition(i, {[k]: side === "low" ? [v, t[k]![1]] : [t[k]![0], v]})}/>)
        : <Range label="Window, °C" low={t.t_low} high={t.t_high} onChange={(side, v) => v !== null && transition(i, side === "low" ? {t_low: v} : {t_high: v})}/>}
      <button className="link" onClick={() => cycles({transitions: c.transitions.filter((_, k) => k !== i)})}>Remove {t.label}</button></fieldset>)}
    {!c.transitions.length && (taken.length ? <button onClick={() => cycles({transitions: taken})}>Measure what was measured on the ramps: {taken.map(t => t.label).join(", ")}</button> : <small>Measure a peak in Analyse to compare it here, or enter a temperature below.</small>)}
    <Numbers label="E′, E″ and tan δ at (°C)" hint="Such as 25 150" value={c.temperatures_c} onChange={temperatures_c => cycles({temperatures_c})}/>
    {c.temperatures_c.length > 0 && <><Select label="Value at a temperature" value={c.method} options={LOOKUP} onChange={method => cycles({method: method as "exact_row", ...(method === "exact_row" ? {max_step_c: null} : {})})}/>
      {c.method === "linear_consecutive" && <Field label="Largest step between the rows (°C)">{id => <NumberInput id={id} min={0} value={c.max_step_c} onChange={v => cycles({max_step_c: v || null})}/>}</Field>}</>}
    <details><summary>How runs are found</summary><Field label="Smallest change of direction (°C)" hint="A smaller turn of the temperature does not start a new run.">{id => <NumberInput id={id} min={.01} value={c.reversal_threshold_c} onChange={v => v && cycles({reversal_threshold_c: v, runs: []})}/>}</Field></details>
    <button className="primary" disabled={!runData.length || !found?.cycles.result} onClick={() => { setFigure({plot: "runs", run_quantity: quantity}); go("Figure"); }}>Continue to figure</button>
    <details><summary>Method</summary><p>{found?.cycles.result?.limits ?? "Heating is never compared with cooling. Nothing is read across a missing row or a step that is larger than you allow."}</p></details>
  </aside></main>;
}
