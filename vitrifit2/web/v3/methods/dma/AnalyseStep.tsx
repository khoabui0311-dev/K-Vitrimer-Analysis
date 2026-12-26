import {useMemo, useState, type ReactNode} from "react";
import type {Data} from "plotly.js";
import {download, light, post} from "../../files.ts";
import {Chart, Check, Chip, Field, NumberInput, Select, TextInput} from "../../ui.tsx";
import type {Step as Frame} from "../../method.ts";
import {itemsOf, labelsOf, looks, sampleRequest, stateOf, type Analysis, type FigureSettings, type Modulus, type Peak, type Recipe, type Sample} from "./model.ts";
import HoldAnalyse from "./HoldAnalyse.tsx";
import {LeftOut, Means, ProblemText, Range, heading, shown, useAnalyses, useSummary, windowShapes, type Mean, type Window} from "./studio.tsx";

const COLORS = {tan: "#5556a8", loss: "#ae3c74", glassy: "#0f5c63", rubbery: "#b4501b", onset: "#8a6a00"};
const round = (v: number) => Number(v.toPrecision(5));

/** Nothing, E′ at one temperature, or its mean between two. */
function ModulusField({label, value, onChange, span}: {label: string; value: Modulus | null; onChange: (m: Modulus | null) => void; span: [number, number]}) {
  const set = (patch: Partial<Modulus>) => onChange({...value!, ...patch});
  return <><Select label={label} value={value?.mode ?? ""} options={[["", "Not measured"], ["point", "At one temperature"], ["window", "Mean between two temperatures"]]} onChange={mode =>
    onChange(!mode ? null : mode === "point" ? {mode, temperature_c: round(value ? (value.t_low! + value.t_high!) / 2 : (span[0] + span[1]) / 2), t_low: null, t_high: null}
      : {mode: "window", temperature_c: null, t_low: round(value ? value.temperature_c! - 5 : span[0]), t_high: round(value ? value.temperature_c! + 5 : span[1])})}/>
    {value?.mode === "point" && <Field label="Temperature (°C)">{id => <NumberInput id={id} value={value.temperature_c} onChange={v => v !== null && set({temperature_c: v})}/>}</Field>}
    {value?.mode === "window" && <Range label={`${label}, °C`} low={value.t_low} high={value.t_high} onChange={(side, v) => v !== null && set(side === "low" ? {t_low: v} : {t_high: v})}/>}</>;
}

/** The ramps, the holds, or a choice when the analysis has both. */
export default function AnalyseStep(step: Frame<Analysis, FigureSettings>) {
  const {samples, holds} = step.doc.analysis, ramps = samples.some(s => s.confirmed), held = holds.some(h => h.confirmed), [kind, setKind] = useState<"ramps" | "holds">("ramps");
  const tabs = ramps && held && <div className="choice" role="group" aria-label="Kind of test">{([["ramps", "Ramps"], ["holds", "Holds"]] as const).map(([v, t]) => <button key={v} aria-pressed={kind === v} onClick={() => setKind(v)}>{t}</button>)}</div>;
  return held && (!ramps || kind === "holds") ? <HoldAnalyse step={step} tabs={tabs}/> : <Ramps step={step} tabs={tabs}/>;
}

function Ramps({step: {doc, setAnalysis, go, fail}, tabs}: {step: Frame<Analysis, FigureSettings>; tabs: ReactNode}) {
  const a = doc.analysis, look = useMemo(() => looks(doc), [doc]), [selected, setSelected] = useState(""), [loss, setLoss] = useState(false), [log, setLog] = useState(true), [alone, setAlone] = useState(false), [means, setMeans] = useState(false);
  const ready = a.samples.filter(s => s.confirmed), s = ready.find(x => x.id === selected) ?? ready[0], result = s && a.results[s.id];
  const edit = (id: string, patch: Partial<Sample>) => setAnalysis(x => ({...x, samples: x.samples.map(o => o.id === id ? {...o, ...patch} : o)}));
  const recipe = (patch: Partial<Recipe>) => s && setAnalysis(x => ({...x, samples: x.samples.map(o => o.id === s.id ? {...o, recipe: {...o.recipe, ...patch}} : o)}));
  const tasks = ready.map(x => ({id: x.id, current: stateOf(a, x) === "current", request: sampleRequest(x), body: () => ({source: doc.sources[x.pick.source], sample: x})}));
  const {problem, retry} = useAnalyses("dma", tasks, (id, r) => setAnalysis(x => x.samples.some(o => o.id === id) ? {...x, results: {...x.results, [id]: r}} : x));
  const summary = useSummary<{means: Mean[]}>(doc, means && ready.some(x => stateOf(a, x) === "current"));

  const {data, owners} = useMemo(() => {
    const data: Data[] = [], owners: string[] = [];
    for (const x of ready) {
      const r = a.results[x.id], l = look[x.id];
      if (!r || alone && x.id !== s?.id) continue;
      const from = r.segment.row_start, to = r.segment.row_end + 1, t = r.curve.temperature_c.slice(from, to), faded = x.id !== s?.id;
      const line = (y: number[], name: string, yaxis: "y" | "y2", dash: "solid" | "dot") => { owners.push(x.id);
        data.push({type: "scatter", mode: "lines", name: l.label, legendgroup: x.id, showlegend: yaxis === "y" && dash === "solid", x: t, y: y.slice(from, to), yaxis, opacity: faded ? .4 : 1, line: {color: l.color, width: faded ? 1.5 : 2.2, dash},
          customdata: r.curve.rows.slice(from, to), hovertemplate: `${l.label}<br>%{x:.4g} °C, ${name} %{y:.4g}${yaxis === "y" ? " MPa" : ""}<br>File row %{customdata}<extra></extra>`}); };
      line(r.curve.storage_pa.map(v => v / 1e6), "E′", "y", "solid");
      if (loss) line(r.curve.loss_pa.map(v => v / 1e6), "E″", "y", "dot");
      line(r.curve.tan_delta, "tan δ", "y2", "solid");
      if (!faded) for (const p of r.items) if (p.quantity === "tan_delta_peak_temperature" && p.valid) { owners.push(x.id);
        data.push({type: "scatter", mode: "markers", name: p.label, showlegend: false, x: [p.value!], y: [p.peak_value], yaxis: "y2", marker: {color: l.color, size: 10, symbol: "diamond-open"}, hovertemplate: `${p.label} %{x:.2f} °C<extra></extra>`}); }
    }
    return {data, owners};
  }, [a, look, s?.id, loss, alone]);

  const rec = s?.recipe, set = (key: "peaks" | "loss_peaks", i: number, patch: Partial<Peak>) => recipe({[key]: rec![key].map((p, k) => k === i ? {...p, ...patch} : p)});
  const windows: Window[] = [];
  if (rec) {
    for (const [key, color] of [["peaks", COLORS.tan], ["loss_peaks", COLORS.loss]] as const) rec[key].forEach((p, i) => windows.push({name: p.label, low: p.t_low, high: p.t_high, color, set: (side, v) => set(key, i, side === "low" ? {t_low: round(v)} : {t_high: round(v)})}));
    for (const [key, name, color] of [["glassy_modulus", "E′ glassy", COLORS.glassy], ["rubbery_modulus", "E′ rubbery", COLORS.rubbery]] as const) { const m = rec[key];
      if (m) windows.push(m.mode === "point" ? {name, low: m.temperature_c, high: null, color, set: (_, v) => recipe({[key]: {...m, temperature_c: round(v)}})}
        : {name, low: m.t_low, high: m.t_high, color, set: (side, v) => recipe({[key]: {...m, [side === "low" ? "t_low" : "t_high"]: round(v)}})}); }
    if (rec.onset) for (const key of ["glassy", "transition"] as const) windows.push({name: `onset, ${key}`, low: rec.onset[key][0], high: rec.onset[key][1], color: COLORS.onset,
      set: (side, v) => recipe({onset: {...rec.onset!, [key]: side === "low" ? [round(v), rec.onset![key][1]] : [rec.onset![key][0], round(v)]}})});
  }
  const region = windowShapes(windows), shapes = JSON.stringify(region.shapes);
  const layout = useMemo(() => ({shapes: JSON.parse(shapes), uirevision: `${log}${alone}${s?.id}`, grid: undefined, xaxis: {title: {text: "Temperature (°C)"}, anchor: "y2" as const}, yaxis: {type: log ? "log" as const : "linear" as const, exponentformat: "power" as const, domain: [.44, 1], title: {text: loss ? "E′, E″ (MPa)" : "E′ (MPa)"}},
    yaxis2: {domain: [0, .4], title: {text: "tan δ"}, gridcolor: "#e3e9e7", linecolor: "#aebab6", zeroline: false, ticks: "outside" as const, tickcolor: "#aebab6", automargin: true}}), [shapes, log, loss, alone, s?.id]);

  const seg = result?.segment, low = seg?.temperature_min_c ?? 0, high = seg?.temperature_max_c ?? 100, part = (x: number) => round(low + (high - low) * x);
  const peaks = [...(result?.candidates ?? [])].sort((x, y) => y.prominence - x.prominence).filter(c => !rec?.peaks.some(p => p.t_low <= c.temperature_c && c.temperature_c <= p.t_high)).slice(0, 3);
  const addPeak = (t_low: number, t_high: number) => { const used = rec!.peaks.map(p => p.label), label = ["Tα", "Tβ", "Tγ"].find(l => !used.includes(l)) ?? `Peak ${used.length + 1}`; recipe({peaks: [...rec!.peaks, {label, t_low, t_high}]}); };
  const labels = labelsOf(a), current = ready.some(x => stateOf(a, x) === "current");
  const csv = (table: string, name: string) => post("dma/export/" + table, light(doc)).then(async r => download(await r.blob(), name), fail);
  const names = (key: "peaks" | "loss_peaks", p: Peak, i: number) => <fieldset key={i}><legend>{key === "peaks" ? "tan δ peak" : "E″ peak"}</legend>
    <Field label="Name">{id => <TextInput id={id} value={p.label} onChange={v => v.trim() && set(key, i, {label: v.trim().slice(0, 40)})}/>}</Field>
    <div className="two"><Field label="From (°C)">{id => <NumberInput id={id} value={p.t_low} onChange={v => v !== null && set(key, i, {t_low: v})}/>}</Field><Field label="To (°C)">{id => <NumberInput id={id} value={p.t_high} onChange={v => v !== null && set(key, i, {t_high: v})}/>}</Field></div>
    <button className="link" onClick={() => recipe({[key]: rec![key].filter((_, k) => k !== i)})}>Remove {p.label}</button></fieldset>;

  if (!s || !rec) return <main><p className="empty">Confirm the data first. <button className="link" onClick={() => go("Data")}>Check the data</button></p></main>;
  return <main className="split"><section>
    <header className="title"><div><h1>Analyse the ramps</h1><p>Choose what to measure at the right. The dashed lines on the plot can be dragged. Results follow the settings.</p></div>{tabs}</header>
    <div className="toolbar"><Check label="Log modulus" checked={log} onChange={setLog}/><Check label="Show E″" checked={loss} onChange={setLoss}/>{ready.length > 1 && <Check label={`Only ${s.name}`} checked={alone} onChange={setAlone}/>}</div>
    {data.length ? <Chart data={data} layout={layout} label="Storage modulus and tan δ against temperature. The results are in the table below." onShape={(i, x) => region.move[i]?.(x)} onPoint={curve => owners[curve] && setSelected(owners[curve])}/>
      : <p className="empty">{problem(tasks.find(t => t.id === s.id)!) ? "This sample cannot be drawn yet. See below." : "Reading the curves…"}</p>}
    <div className="scroll"><table><thead><tr><th>Sample</th><th>Material</th>{labels.map(([l, u]) => <th key={l} className="n">{heading(l, u)}</th>)}<th>Result</th></tr></thead>
      <tbody>{ready.map((x, i) => { const state = stateOf(a, x), items = itemsOf(a, x), p = problem(tasks[i]), r = a.results[x.id];
        return <tr key={x.id} className={x.id === s.id ? "on" : ""}><td><button className="pickcurve" aria-pressed={x.id === s.id} onClick={() => setSelected(x.id)}><i style={{background: look[x.id].color}}/>{x.name}</button>
            {x.excluded_rows.length > 0 && <small>{x.excluded_rows.length} row{x.excluded_rows.length > 1 ? "s" : ""} left out</small>}</td><td>{x.material}</td>
          {labels.map(([l]) => { const q = items.find(o => o.label === l); return <td key={l} className="n">{q ? shown(q.value, q.unit) : "—"}</td>; })}
          <td>{state === "current" ? <Chip kind="good">Current</Chip> : p ? <Chip kind="warn">Not possible</Chip> : <Chip kind="plain">Calculating…</Chip>}
            {!x.included && <small>Not in figures and means</small>}
            {p && <ProblemText p={p} retry={() => retry(x.id)} leaveOut={rows => edit(x.id, {excluded_rows: [...new Set([...x.excluded_rows, ...rows])].sort((m, n) => m - n)})}/>}
            {state === "current" && [...new Set([...items.filter(q => !q.valid).map(q => `${q.label}: ${q.reason}`), ...items.flatMap(q => (q.warnings ?? []).map(w => `${q.label}: ${w}`)), ...r.errors, ...r.warnings])].map(w => <small key={w} className="doubt">{w}</small>)}</td></tr>; })}</tbody></table></div>
    {!labels.length && current && <p>Nothing is measured yet. Start with a tan δ peak at the right.</p>}
    {labels.length > 0 && <Check label="Show mean ± SD per material" checked={means} onChange={setMeans}/>}
    {means && summary && <Means means={summary.means} things="samples"/>}
    {current && <div className="next">{labels.length > 0 && <button onClick={() => csv("results", "DMA results.csv")}>Download results (CSV)</button>}{means && (summary?.means.length ?? 0) > 0 && <button onClick={() => csv("means", "DMA means.csv")}>Download means (CSV)</button>}<button onClick={() => csv("curves", "DMA curves.csv")}>Download curves (CSV)</button></div>}
  </section><aside>
    <h2 className="dma-name"><i className="dot" style={{background: look[s.id].color}}/>{s.name}</h2>
    {(result?.segments.length ?? 0) > 1 && <Select label="Part of the run" value={String(rec.segment)} options={result!.segments.map((g, i) => [String(i), `${i + 1}. ${g.direction}, ${Math.round(g.temperature_min_c)} to ${Math.round(g.temperature_max_c)} °C`])} onChange={v => recipe({segment: Number(v)})}/>}
    {rec.peaks.map((p, i) => names("peaks", p, i))}
    {peaks.map(c => <button key={c.temperature_c} onClick={() => addPeak(...c.suggested_window_c)}>Measure the tan δ peak at {c.temperature_c.toFixed(1)} °C</button>)}
    <button className="link" onClick={() => addPeak(part(.4), part(.6))}>Set a tan δ peak window myself</button>
    <ModulusField label="E′ glassy" value={rec.glassy_modulus} span={[part(.02), part(.1)]} onChange={glassy_modulus => recipe({glassy_modulus})}/>
    <ModulusField label="E′ rubbery" value={rec.rubbery_modulus} span={[part(.88), part(.96)]} onChange={rubbery_modulus => recipe({rubbery_modulus})}/>
    {rec.rubbery_modulus && <Field label="Density (g/cm³), for Mc" hint="Without it only the crosslink density ν is given.">{id => <NumberInput id={id} min={0} value={rec.density_g_cm3} onChange={density_g_cm3 => recipe({density_g_cm3: density_g_cm3 || null})}/>}</Field>}
    <details open={Boolean(rec.onset || rec.loss_peaks.length) || undefined}><summary>More to measure</summary>
      {rec.loss_peaks.map((p, i) => names("loss_peaks", p, i))}
      <button onClick={() => recipe({loss_peaks: [...rec.loss_peaks, {label: rec.loss_peaks.length ? `E″ peak ${rec.loss_peaks.length + 1}` : "E″ peak", t_low: part(.4), t_high: part(.6)}]})}>Add an E″ peak</button>
      <Check label="Onset of the E′ drop" checked={Boolean(rec.onset)} onChange={on => recipe({onset: on ? {glassy: [part(.05), part(.25)], transition: [part(.4), part(.5)]} : null})}/>
      {rec.onset && (["glassy", "transition"] as const).map(k => <Range key={k} label={k === "glassy" ? "Line through the glassy part, °C" : "Line through the drop, °C"} low={rec.onset![k][0]} high={rec.onset![k][1]}
        onChange={(side, v) => v !== null && recipe({onset: {...rec.onset!, [k]: side === "low" ? [v, rec.onset![k][1]] : [rec.onset![k][0], v]}})}/>)}
      {rec.peaks.length > 0 && <Select label="Baseline for the peak width" value={rec.peak_shape_baseline} options={[["zero", "Zero"], ["linear", "Line between the window ends"]]} onChange={v => recipe({peak_shape_baseline: v as "zero"})}/>}</details>
    {ready.length > 1 && <button disabled={!labels.length} onClick={() => setAnalysis(x => ({...x, samples: x.samples.map(o => o.confirmed && o.id !== s.id ? {...o, recipe: {...rec, segment: o.recipe.segment}} : o)}))}>Use these settings for all samples</button>}
    <details><summary>Rows and use</summary><LeftOut rows={s.excluded_rows} first={s.pick.first_row} last={s.pick.last_row} onChange={excluded_rows => edit(s.id, {excluded_rows})}/>
      <Check label="Use in figures and means" checked={s.included} onChange={included => edit(s.id, {included})}/></details>
    <button className="primary" disabled={!current} onClick={() => go("Figure")}>Continue to figure</button>
    {current && ((result?.segments.length ?? 0) > 1 || ready.some(x => x.pick.frequency !== null)) && <button onClick={() => go("Compare")}>Compare runs or frequencies</button>}
    <details><summary>Method and source files</summary><p>All values come from the DMA engine of VitriFit 2.1. Nothing is smoothed. E′ at a temperature is read between the two neighbouring rows.</p>
      <ul>{Object.entries(doc.sources).map(([sha, f]) => <li key={sha}>{f.name}<small>SHA-256 {sha.slice(0, 16)}…</small></li>)}</ul></details>
  </aside></main>;
}
