/** Isothermal holds: how much of a modulus or tan δ is kept, and how fast it changes. */
import {useEffect, useMemo, useState, type ReactNode} from "react";
import type {Data} from "plotly.js";
import {fmt} from "../../common.ts";
import {download, light, post} from "../../files.ts";
import {Chart, Check, Chip, Field, NumberInput, Select} from "../../ui.tsx";
import type {Step as Frame} from "../../method.ts";
import {figureSettings, holdDone, holdRequest, holdState, signalName, type Analysis, type FigureSettings, type Hold, type HoldRecipe} from "./model.ts";
import {LeftOut, Means, ProblemText, heading, shown, useAnalyses, useSummary, type Mean} from "./studio.tsx";

const SIGNALS = ["storage", "loss", "tan_delta"] as const;
/** Several numbers in one field, such as "10, 20". */
export function Numbers({label, hint, value, onChange}: {label: string; hint: string; value: number[]; onChange: (v: number[]) => void}) {
  const text = value.join(", "), [typed, setTyped] = useState(text), parts = typed.split(/[;\s]+|,(?=\s|$)/).filter(Boolean).map(Number), bad = parts.some(v => !Number.isFinite(v));
  useEffect(() => setTyped(text), [text]);
  const done = () => { if (!bad && parts.join() !== value.join()) onChange([...new Set(parts)]); };
  return <Field label={label} hint={bad ? <span className="bad">Write numbers with a space between them.</span> : hint}>{id => <input id={id} value={typed} aria-invalid={bad} onChange={e => setTyped(e.target.value)} onBlur={done} onKeyDown={e => { if (e.key === "Enter") done(); }}/>}</Field>;
}
export const LOOKUP: [string, string][] = [["", "Choose…"], ["exact_row", "Only a measured row"], ["linear_consecutive", "Between two neighbouring rows"]];

export default function HoldAnalyse({step, tabs}: {step: Frame<Analysis, FigureSettings>; tabs: ReactNode}) {
  const {doc, setAnalysis, go, fail} = step, a = doc.analysis, looks = useMemo(() => figureSettings(doc, step.fonts).holds, [doc]), [selected, setSelected] = useState(""), [means, setMeans] = useState(false);
  const ready = a.holds.filter(h => h.confirmed), h = ready.find(x => x.id === selected) ?? ready[0], result = a.hold_results[h.id], state = holdState(a, h), r = h.recipe;
  const edit = (id: string, patch: Partial<Hold>) => setAnalysis(x => ({...x, holds: x.holds.map(o => o.id === id ? {...o, ...patch} : o)})), recipe = (patch: Partial<HoldRecipe>) => edit(h.id, {recipe: {...r, ...patch}});
  const tasks = ready.map(x => ({id: x.id, current: holdState(a, x) === "current", request: holdRequest(x), body: () => ({source: doc.sources[x.pick.source], hold: x})}));
  const {problem, retry} = useAnalyses("dma/holds", tasks, (id, v) => setAnalysis(x => x.holds.some(o => o.id === id) ? {...x, hold_results: {...x.hold_results, [id]: v}} : x));
  const done = ready.some(x => holdDone(a, x)), summary = useSummary<{hold_means: Mean[]}>(doc, means && done);
  const has = SIGNALS.filter(k => h.pick[({storage: "storage_column", loss: "loss_column", tan_delta: "tan_column"} as const)[k]] !== null), signal = r.signal || has[0], unit = h.pick.time_unit;

  const data = useMemo(() => {
    const out: Data[] = [];
    for (const x of ready) {
      const c = a.hold_results[x.id]?.curve, y = c?.[(x.recipe.signal || signal)];
      if (!c || !y) continue;
      const on = x.id === h.id, name = looks[x.id].label as string, scale = {s: 1, min: 60, h: 3600}, to = scale[c.units.time as "s"] / scale[unit as "s"];
      out.push({type: "scatter", mode: "lines+markers", name, x: c.time.map(t => t === null ? null : t * to), y, customdata: c.rows, opacity: on ? 1 : .4, line: {color: looks[x.id].color, width: on ? 2 : 1.4}, marker: {size: 4, color: looks[x.id].color}, connectgaps: false,
        hovertemplate: `${name}<br>%{x:.5g} ${unit}, %{y:.5g} ${c.units[x.recipe.signal || signal].replace("1", "")}<br>File row %{customdata}<extra></extra>`} as Data);
      if (on && c.temperature) out.push({type: "scatter", mode: "lines", name: "Temperature", showlegend: false, x: c.time, y: c.temperature, yaxis: "y2", line: {color: "#b4501b", width: 1.4}, hovertemplate: `%{y:.5g} ${c.units.temperature}<extra></extra>`} as Data);
    }
    return out;
  }, [a.holds, a.hold_results, looks, h.id, signal, unit]);
  const units = result?.curve.units ?? {}, lines = [r.start, r.start !== null && r.duration !== null ? r.start + r.duration : null].filter((v): v is number => v !== null), shapes = JSON.stringify(lines);
  const layout = useMemo(() => ({uirevision: h.id + signal, xaxis: {title: {text: `Time (${unit})`}, anchor: "y2" as const}, yaxis: {domain: units.temperature ? [.34, 1] : [0, 1], title: {text: signalName(h, signal) + (signal === "tan_delta" ? "" : ` (${units[signal] ?? ""})`)}},
    yaxis2: {domain: [0, .24], title: {text: `T (${units.temperature ?? ""})`}, gridcolor: "#e3e9e7", linecolor: "#aebab6", zeroline: false, automargin: true}, shapes: (JSON.parse(shapes) as number[]).map(x => ({type: "line" as const, xref: "x" as const, yref: "paper" as const, x0: x, x1: x, y0: 0, y1: 1, line: {color: "#0f5c63", width: 1.5, dash: "dash" as const}, editable: false}))}), [h.id, signal, unit, shapes, units.temperature, h.modulus_kind, units[signal]]);

  const times = (result?.curve.time ?? []).filter((t): t is number => t !== null), number = (label: string, key: "start" | "duration" | "reference_time" | "max_step" | "temperature_setpoint" | "drift_limit", hint?: string) =>
    <Field label={label} hint={hint}>{id => <NumberInput id={id} value={r[key]} onChange={v => recipe({[key]: v})}/>}</Field>;
  const csv = (table: string, name: string) => post("dma/export/" + table, light(doc)).then(async x => download(await x.blob(), name), fail);
  const at = (x: Hold, quantity: string, label: RegExp) => holdState(a, x) === "current" ? a.hold_results[x.id].rows.find(q => q.quantity === quantity && label.test(q.label)) : undefined;
  return <main className="split"><section>
    <header className="title"><div><h1>Analyse the holds</h1><p>Choose the signal, the hold and the reference at the right. Results follow the settings.</p></div>{tabs}</header>
    {data.length ? <Chart data={data} layout={layout} label="Signal and temperature against time. The results are in the table below."/> : <p className="empty">{problem(tasks.find(t => t.id === h.id)!) ? "This hold cannot be drawn yet. See below." : "Reading the curves…"}</p>}
    <div className="scroll"><table><thead><tr><th>Sample</th><th>Material</th><th className="n">Retention at the end (%)</th><th className="n">Change (%/h)</th><th className="n">Mean temperature (°C)</th><th>Result</th></tr></thead>
      <tbody>{ready.map((x, i) => { const p = problem(tasks[i]), found = a.hold_results[x.id], now = holdState(a, x) === "current";
        return <tr key={x.id} className={x.id === h.id ? "on" : ""}><td><button className="pickcurve" aria-pressed={x.id === h.id} onClick={() => setSelected(x.id)}><i style={{background: looks[x.id].color}}/>{x.name}</button>{x.excluded_rows.length > 0 && <small>{x.excluded_rows.length} row{x.excluded_rows.length > 1 ? "s" : ""} left out</small>}</td><td>{x.material}</td>
          <td className="n">{fmt(at(x, "retention_percent", /end of hold/)?.value)}</td><td className="n">{fmt(at(x, "observed_slope_relative", /./)?.value)}</td><td className="n">{fmt(at(x, "measured_temperature_mean", /./)?.value)}</td>
          <td>{p ? <><Chip kind="warn">Not possible</Chip><ProblemText p={p} retry={() => retry(x.id)} leaveOut={rows => edit(x.id, {excluded_rows: [...new Set([...x.excluded_rows, ...rows])].sort((m, n) => m - n)})}/></> : !now ? <Chip kind="plain">Calculating…</Chip>
            : found.result ? <Chip kind="good">Current</Chip> : <><Chip kind="warn">Settings open</Chip><small>{found.reason}</small></>}{!x.included && <small>Not in figures and means</small>}
            {now && found.result?.warnings.map(w => <small key={w} className="doubt">{w}</small>)}</td></tr>; })}</tbody></table></div>
    {state === "current" && result.result && <details><summary>All results of {h.name}</summary><div className="scroll"><table><thead><tr><th>Result</th><th className="n">Value</th><th>Rows of the file</th></tr></thead>
      <tbody>{result.rows.map((q, i) => <tr key={i}><td>{heading(q.label, q.unit)}</td><td className="n">{shown(q.value, q.unit)}{!q.valid && <small className="doubt">{q.reason}</small>}</td><td>{q.source_rows}</td></tr>)}</tbody></table></div></details>}
    {done && <Check label="Show mean ± SD per material" checked={means} onChange={setMeans}/>}
    {means && done && <><div className="toolbar"><Field label="Measured temperatures may differ by (°C)" hint="Without a number, holds are averaged only when their measured temperatures are equal.">{id => <NumberInput id={id} min={0} value={a.hold_tolerance_c} onChange={hold_tolerance_c => setAnalysis(x => ({...x, hold_tolerance_c}))}/>}</Field></div>
      {summary && <Means means={summary.hold_means} things="holds"/>}</>}
    {done && <div className="next"><button onClick={() => csv("holds", "DMA holds.csv")}>Download results (CSV)</button>{means && (summary?.hold_means.length ?? 0) > 0 && <button onClick={() => csv("hold_means", "DMA hold means.csv")}>Download means (CSV)</button>}</div>}
  </section><aside>
    <h2 className="dma-name"><i className="dot" style={{background: looks[h.id].color}}/>{h.name}</h2>
    <Select label="Signal" value={r.signal} options={[["", "Choose…"], ...has.map((k): [string, string] => [k, signalName(h, k)])]} onChange={v => recipe({signal: v as "loss"})}/>
    <div className="two">{number(`Start (${unit})`, "start")}{number(`Duration (${unit})`, "duration")}</div>
    {number(`Reference time (${unit})`, "reference_time", "The value at this time is 100 %.")}
    <button disabled={times.length < 2} onClick={() => recipe({start: times[0], duration: Number((times[times.length - 1] - times[0]).toPrecision(12)), reference_time: times[0]})}>Use the whole measurement, from its first row</button>
    <Select label="Value at a time" value={r.method} options={LOOKUP} onChange={method => recipe({method, ...(method === "exact_row" ? {max_step: null} : {})})}/>
    {r.method === "linear_consecutive" && number(`Largest step between the rows (${unit})`, "max_step")}
    <details open={Boolean(r.evaluation_times.length || r.slope_interval) || undefined}><summary>More to measure</summary>
      <Numbers label={`Also at these times (${unit})`} hint="Such as 600 1800" value={r.evaluation_times} onChange={evaluation_times => recipe({evaluation_times})}/>
      <Check label="Rate of change" checked={Boolean(r.slope_interval)} onChange={on => recipe({slope_interval: on ? [r.start ?? 0, (r.start ?? 0) + (r.duration ?? 0)] : null})}/>
      {r.slope_interval && <div className="two">{([["From", 0], ["To", 1]] as const).map(([label, k]) => <Field key={label} label={`${label} (${unit})`}>{id => <NumberInput id={id} value={r.slope_interval![k]} onChange={v => v !== null && recipe({slope_interval: k ? [r.slope_interval![0], v] : [v, r.slope_interval![1]]})}/>}</Field>)}</div>}</details>
    {h.pick.temperature_column !== null && <details open={Boolean(r.temperature_setpoint !== null || r.drift_limit) || undefined}><summary>Temperature drift</summary><div className="two">{number(`Set point (${h.pick.temperature_unit})`, "temperature_setpoint")}{number("Largest drift (°C)", "drift_limit")}</div></details>}
    {ready.length > 1 && <button disabled={!r.signal} onClick={() => setAnalysis(x => ({...x, holds: x.holds.map(o => o.confirmed && o.pick.time_unit === unit ? {...o, recipe: r} : o)}))}>Use these settings for all holds</button>}
    {ready.some(x => x.pick.time_unit !== unit) && <small>Holds with another time unit keep their own settings.</small>}
    <details><summary>Rows and use</summary><LeftOut rows={h.excluded_rows} first={h.pick.first_row} last={h.pick.last_row} onChange={excluded_rows => edit(h.id, {excluded_rows})}/>
      <Check label="Use in figures and means" checked={h.included} onChange={included => edit(h.id, {included})}/></details>
    <button className="primary" disabled={!done} onClick={() => { step.setFigure({plot: "holds"}); go("Figure"); }}>Continue to figure</button>
    <details><summary>Method</summary><p>All values come from the protocol engine of VitriFit 2.1. Nothing is read across a missing row or a step that is larger than you allow. The rate of change is the slope of a straight line. It is an observation and no kinetic model.</p></details>
  </aside></main>;
}
