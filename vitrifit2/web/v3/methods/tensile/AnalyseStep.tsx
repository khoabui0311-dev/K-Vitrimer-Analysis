import {useMemo, useState, type ReactNode} from "react";
import type {Data} from "plotly.js";
import {download, light, post, postJson} from "../../files.ts";
import {Chart, Check, Chip, Field, NumberInput, Select} from "../../ui.tsx";
import type {Step as Frame} from "../../method.ts";
import {LeftOut, Means, ProblemText, heading, shown, useAnalyses, useSummary, windowShapes, type Mean} from "../dma/studio.tsx";
import {corrects, fromPercent, itemsOf, labelsOf, looks, partOf, specimenRequest, stateOf, toPercent, type Analysis, type FigureSettings, type Measures, type Mechanics, type Specimen} from "./model.ts";
import CyclicAnalyse from "./CyclicAnalyse.tsx";
import MoreMethods from "./MoreMethods.tsx";

const round = (v: number) => Number(v.toPrecision(4));

/** Both ends are needed before there is a window. An end that stands alone is kept here and used for nothing. */
function StrainRange({label, value, onChange}: {label: string; value: Specimen["modulus"]; onChange: (w: Specimen["modulus"]) => void}) {
  const [half, setHalf] = useState<{strain_low: number | null; strain_high: number | null}>({strain_low: null, strain_high: null}), now = value ?? half;
  const set = (side: "strain_low" | "strain_high", v: number | null) => {
    const next = {...now, [side]: v === null ? null : fromPercent(v)};
    setHalf(next); onChange(next.strain_low !== null && next.strain_high !== null ? next as Specimen["modulus"] : null);
  };
  return <fieldset><legend>{label}</legend><div className="two">{([["From", "strain_low"], ["To", "strain_high"]] as const).map(([label, side]) =>
    <Field key={side} label={label}>{id => <NumberInput id={id} value={now[side] === null ? null : toPercent(now[side]!)} onChange={v => set(side, v)}/>}</Field>)}</div>
    {value && <button className="link" onClick={() => { setHalf({strain_low: null, strain_high: null}); onChange(null); }}>Remove the window</button>}</fieldset>;
}

/** Tests to the break, loading cycles, or a choice when the analysis has both. */
export default function AnalyseStep(step: Frame<Analysis, FigureSettings>) {
  const {specimens, cyclic} = step.doc.analysis, broken = specimens.some(s => s.confirmed), cycled = cyclic.some(c => c.specimen.confirmed), [kind, setKind] = useState<"break" | "cyclic">("break");
  const tabs = broken && cycled && <div className="choice" role="group" aria-label="Kind of test">{([["break", "To the break"], ["cyclic", "Loading cycles"]] as const).map(([v, t]) => <button key={v} aria-pressed={kind === v} onClick={() => setKind(v)}>{t}</button>)}</div>;
  return cycled && (!broken || kind === "cyclic") ? <CyclicAnalyse step={step} tabs={tabs}/> : <ToTheBreak step={step} tabs={tabs}/>;
}

function ToTheBreak({step: {doc, setAnalysis, go, fail}, tabs}: {step: Frame<Analysis, FigureSettings>; tabs: ReactNode}) {
  const a = doc.analysis, look = useMemo(() => looks(doc), [doc]), [selected, setSelected] = useState(""), [mode, setMode] = useState<"look" | "window" | "break">("look"), [alone, setAlone] = useState(false), [means, setMeans] = useState(false);
  const ready = a.specimens.filter(s => s.confirmed), s = ready.find(x => x.id === selected) ?? ready[0], part = s && partOf(a, s);
  const edit = (id: string, patch: Partial<Specimen>) => setAnalysis(x => ({...x, specimens: x.specimens.map(o => o.id === id ? {...o, ...patch} : o)}));
  const tasks = ready.map(x => ({id: x.id, current: stateOf(a, x) === "current", request: specimenRequest(x, a.measures), body: () => ({source: doc.sources[x.pick.source], specimen: x, measures: a.measures})}));
  const {problem, retry} = useAnalyses("tensile", tasks, (id, r) => setAnalysis(x => x.specimens.some(o => o.id === id) ? {...x, results: {...x.results, [id]: r}} : x));
  const current = ready.some(x => stateOf(a, x) === "current"), summary = useSummary<{means: Mean[]}>(doc, means && current);

  const {data, points} = useMemo(() => {
    const data: Data[] = [], points: {id: string; rows: number[]}[] = [];
    for (const x of ready) {
      const r = a.results[x.id], l = look[x.id], on = x.id === s?.id;
      if (!r || alone && !on) continue;
      for (const basis of ["raw", "corrected"] as const) {
        const p = r[basis], main = basis === a.basis || a.basis === "corrected" && !r.corrected;
        if (!p || !main && !on) continue;
        points.push({id: x.id, rows: p.curve.rows});
        data.push({type: "scatter", mode: main && on && mode === "window" ? "lines+markers" : "lines", marker: {size: 4, color: l.color}, name: l.label + (main ? "" : basis === "raw" ? ", as measured" : ", corrected"), legendgroup: x.id, x: p.curve.strain.map(v => v * 100), y: p.curve.stress_pa.map(v => v / 1e6), opacity: on ? 1 : .4,
          line: {color: l.color, width: main && on ? 2.2 : 1.4, dash: main ? "solid" : "dot"}, customdata: p.curve.rows, hovertemplate: `${l.label}<br>%{x:.4g} %, %{y:.4g} MPa<br>File row %{customdata}<extra></extra>`});
        const b = main && p.items.find(i => i.quantity === "strain_at_break" && i.valid);
        if (b) { points.push({id: x.id, rows: [Number(b.row_id)]});
          data.push({type: "scatter", mode: "markers", showlegend: false, x: [p.curve.strain[b.row_index] * 100], y: [p.curve.stress_pa[b.row_index] / 1e6], opacity: on ? 1 : .5, marker: {symbol: "x", size: 10, color: l.color}, hovertemplate: `${l.label}, break<br>%{x:.4g} %, %{y:.4g} MPa<extra></extra>`}); }
        const e = main && on && p.items.find(i => i.quantity === "young_modulus" && i.valid);
        if (e) { const top = Math.max(...p.curve.stress_pa), to = Math.min((top - e.intercept_pa) / e.value!, Math.max(e.window.strain_high * 1.5, e.window.strain_low)), from = e.window.strain_low; points.push({id: x.id, rows: []});
          data.push({type: "scatter", mode: "lines", name: "E", showlegend: false, x: [from * 100, to * 100], y: [from, to].map(v => (e.intercept_pa + e.value! * v) / 1e6), hoverinfo: "skip", line: {color: "#16211f", width: 1.4, dash: "dash"}}); }
      }
    }
    return {data, points};
  }, [a, look, s?.id, alone, mode === "window"]);

  const window = (side: "strain_low" | "strain_high", percent: number) => s?.modulus && edit(s.id, {modulus: {...s.modulus, [side]: fromPercent(percent)}});
  // Plotly finds only points, not lines, inside a box, so the measured points are shown while the window is set.
  /** A box over the straight part: the window goes from its first to its last measured point of the selected curve. */
  const boxed = (hits: {curve: number; point: number}[]) => {
    const curve = part?.curve, rows = new Set(hits.flatMap(h => points[h.curve]?.id === s?.id ? points[h.curve].rows[h.point] ?? [] : []));
    const strain = curve ? curve.strain.filter((_, i) => rows.has(curve.rows[i])) : [];
    if (s && strain.length > 1) { edit(s.id, {modulus: {strain_low: fromPercent(round(Math.min(...strain) * 100)), strain_high: fromPercent(round(Math.max(...strain) * 100))}}); setMode("look"); }
  };
  const region = windowShapes(s?.modulus ? [{name: "E", low: toPercent(s.modulus.strain_low), high: toPercent(s.modulus.strain_high), color: "#5556a8", set: (side, v) => window(side === "low" ? "strain_low" : "strain_high", round(v))}] : []);
  const shapes = JSON.stringify(region.shapes), say = (m: string, name: string) => `${m === "true" ? "True" : "Engineering"} ${name}`;
  const layout = useMemo(() => ({shapes: JSON.parse(shapes), uirevision: `${alone}${alone ? s?.id : ""}${a.measures.strain}${a.measures.stress}`, xaxis: {title: {text: `${say(a.measures.strain, "strain")} (%)`}}, yaxis: {title: {text: `${say(a.measures.stress, "stress")} (MPa)`}}, dragmode: mode === "window" ? "select" as const : "zoom" as const}), [shapes, a.measures, alone, s?.id, mode]);
  const click = (curve: number, point: number) => {
    const hit = points[curve];
    if (!hit) return;
    if (mode !== "break" || hit.id !== s?.id) return setSelected(hit.id);
    if (hit.rows[point]) { edit(hit.id, {break_row: hit.rows[point]}); setMode("look"); }
  };
  if (!s) return <main><p className="empty">Confirm the data first. <button className="link" onClick={() => go("Data")}>Check the data</button></p></main>;

  const mechanics = (m: Mechanics) => edit(s.id, {mechanics: m});
  const choose = (k: number) => postJson<{mechanics: Mechanics}>("tensile/crossing", {source: doc.sources[s.pick.source], specimen: {...s, mechanics: {...s.mechanics, offset_yield: {offset: s.mechanics.offset_yield!.offset, choose: k}}}, measures: a.measures, stored: s.mechanics})
    .then(r => mechanics(r.mechanics), fail);
  const labels = labelsOf(a), measure = (patch: Partial<Measures>) => setAnalysis(x => ({...x, measures: {...x.measures, ...patch}})), corrected = ready.some(corrects);
  const csv = (table: string, name: string) => post("tensile/export/" + table, light(doc)).then(async r => download(await r.blob(), name), fail);
  return <main className="split"><section>
    <header className="title"><div><h1>Analyse the curves</h1><p>Set the strain window for the modulus E and mark the break point of each specimen. VitriFit proposes neither.</p></div>{tabs}</header>
    <div className="toolbar tools"><div className="choice" role="group" aria-label="On the plot">{([["look", "Select and zoom"], ["window", "Set the E window"], ["break", "Mark the break point"]] as const).map(([v, t]) => <button key={v} aria-pressed={mode === v} onClick={() => setMode(v)}>{t}</button>)}</div>
      {ready.length > 1 && <Check label={`Only ${s.name}`} checked={alone} onChange={setAlone}/>}
      <small role="status">{mode === "break" ? `Click the last point of ${s.name} before it broke.` : mode === "window" ? `Drag a box over the straight part of ${s.name}.` : "Click a curve to select it. Drag to zoom, double-click to see everything."}</small></div>
    {data.length ? <Chart data={data} layout={layout} label="Stress against strain. The results are in the table below." onShape={(i, x) => region.move[i]?.(x)} onPoint={click} onSelect={boxed}/>
      : <p className="empty">{problem(tasks.find(t => t.id === s.id)!) ? "This specimen cannot be drawn yet. See below." : "Reading the curves…"}</p>}
    <div className="scroll"><table><thead><tr><th>Specimen</th><th>Material</th>{labels.map(([l, u]) => <th key={l} className="n">{heading(l, u, "%")}</th>)}<th>Result</th></tr></thead>
      <tbody>{ready.map((x, i) => { const state = stateOf(a, x), items = itemsOf(a, x), p = problem(tasks[i]), r = a.results[x.id], open = [!x.modulus && "E window", !x.break_row && "break point"].filter(Boolean);
        const notes = state !== "current" ? [] : items.flatMap(q => [...(!q.valid && !(!x.break_row && /break/i.test(q.reason ?? "")) ? [[q.label, q.reason!]] : []), ...(q.warnings ?? []).filter(w => x.break_row || !/No break point/.test(w)).map(w => [q.label, w])]);
        // A note that several results share is written once, with their names.
        const said = state !== "current" ? [] : [...[...new Set(notes.map(n => n[1]))].map(w => `${[...new Set(notes.filter(n => n[1] === w).map(n => n[0]))].join(", ")}: ${w}`), ...r.errors, ...r.warnings];
        return <tr key={x.id} className={x.id === s.id ? "on" : ""}><td><button className="pickcurve" aria-pressed={x.id === s.id} onClick={() => setSelected(x.id)}><i style={{background: look[x.id].color}}/>{x.name}</button>
            {x.excluded_rows.length > 0 && <small>{x.excluded_rows.length} row{x.excluded_rows.length > 1 ? "s" : ""} left out</small>}</td><td>{x.material}</td>
          {labels.map(([l]) => { const q = items.find(o => o.label === l); return <td key={l} className="n">{q ? shown(q.value, q.unit, "%") : "—"}</td>; })}
          <td>{state === "current" ? open.length ? <Chip kind="warn">Set {open.join(" and ")}</Chip> : <Chip kind="good">Current</Chip> : p ? <Chip kind="warn">Not possible</Chip> : <Chip kind="plain">Calculating…</Chip>}
            {!x.included && <small>Not in figures and means</small>}{state === "current" && a.basis === "corrected" && !r.corrected && <small>No corrected curve</small>}
            {p && <ProblemText p={p} retry={() => retry(x.id)} leaveOut={rows => edit(x.id, {excluded_rows: [...new Set([...x.excluded_rows, ...rows])].sort((m, n) => m - n)})}/>}
            {[...new Set(said)].map(w => <small key={w} className="doubt">{w}</small>)}</td></tr>; })}</tbody></table></div>
    {labels.length > 0 && <Check label="Show mean ± SD per material" checked={means} onChange={setMeans}/>}
    {means && summary && <Means means={summary.means} ratio="%" things="specimens"/>}
    {current && <div className="next"><button onClick={() => csv("results", "tensile results.csv")}>Download results (CSV)</button>{means && (summary?.means.length ?? 0) > 0 && <button onClick={() => csv("means", "tensile means.csv")}>Download means (CSV)</button>}<button onClick={() => csv("curves", "tensile curves.csv")}>Download curves (CSV)</button></div>}
  </section><aside>
    <h2 className="dma-name"><i className="dot" style={{background: look[s.id].color}}/>{s.name}</h2>
    <StrainRange key={"window-" + s.id} label="Strain window for E (%)" value={s.modulus} onChange={modulus => edit(s.id, {modulus})}/>
    <Field label="Break point (file row)" hint={s.break_row ? undefined : "Mark it on the curve, or type the row."}>{id => <NumberInput id={id} value={s.break_row} min={s.pick.first_row} max={s.pick.last_row} onChange={v => edit(s.id, {break_row: v === null ? null : Math.round(v)})}/>}</Field>
    {ready.length > 1 && <button disabled={!s.modulus} onClick={() => setAnalysis(x => ({...x, specimens: x.specimens.map(o => o.confirmed ? {...o, modulus: s.modulus} : o)}))}>Use this E window for all specimens</button>}
    <MoreMethods key={"more-" + s.id} s={s} a={a} items={itemsOf(a, s)} set={mechanics} choose={choose}/>
    {ready.length > 1 && <button disabled={same(s, ready)} onClick={() => setAnalysis(x => ({...x, specimens: x.specimens.map(o => !o.confirmed || o.id === s.id ? o : {...o, mechanics: {...s.mechanics,
      // A chosen crossing belongs to one curve, so it is never copied.
      offset_yield: s.mechanics.offset_yield && (o.mechanics.offset_yield?.offset === s.mechanics.offset_yield.offset ? o.mechanics.offset_yield : {offset: s.mechanics.offset_yield.offset})}})}))}>Use these methods and corrections for all specimens</button>}
    <details open={corrected || a.basis === "corrected" || a.measures.strain === "true" || a.measures.stress === "true" || Boolean(a.measures.window) || undefined}><summary>For all specimens</summary>
      <Select label="Strain" value={a.measures.strain} options={[["engineering", "Engineering, ΔL / L₀"], ["true", "True, ln(1 + ε)"]]} onChange={v => measure({strain: v as "true"})}/>
      <Select label="Stress" value={a.measures.stress} options={[["engineering", "Engineering, F / A₀"], ["true", "True, σ(1 + ε), constant volume"]]} onChange={v => measure({stress: v as "true"})}/>
      <StrainRange label="Compare between two strains (%)" value={a.measures.window} onChange={window => measure({window})}/><small>Work and mean stress of every specimen over the same strain window.</small>
      {(corrected || a.basis === "corrected") && <Select label="Curve for results and figures" value={a.basis} options={[["raw", "As measured"], ["corrected", "With the corrections"]]} onChange={v => setAnalysis(x => ({...x, basis: v as "raw"}))}/>}</details>
    <details><summary>Rows and use</summary><LeftOut rows={s.excluded_rows} first={s.pick.first_row} last={s.pick.last_row} onChange={excluded_rows => edit(s.id, {excluded_rows})}/>
      <Check label="Use in figures and means" checked={s.included} onChange={included => edit(s.id, {included})}/></details>
    <button className="primary" disabled={!current} onClick={() => go("Figure")}>Continue to figure</button>
    <details><summary>Method and source files</summary><p>All values come from the tensile engine of VitriFit 2.1. Nothing is smoothed. E is the slope of a straight line through the measured points in the window. Toughness is the area under the curve up to the break.</p>
      {a.results[s.id] && <p>Stress: {a.results[s.id].stress_origin}. Strain: {a.results[s.id].strain_origin}.</p>}
      <ul>{Object.entries(doc.sources).map(([sha, f]) => <li key={sha}>{f.name}<small>SHA-256 {sha.slice(0, 16)}…</small></li>)}</ul></details>
  </aside></main>;
}
/** Every other specimen has the same methods and corrections already. */
const same = (s: Specimen, all: Specimen[]) => all.every(o => o.id === s.id || JSON.stringify({...o.mechanics, offset_yield: o.mechanics.offset_yield?.offset}) === JSON.stringify({...s.mechanics, offset_yield: s.mechanics.offset_yield?.offset}));
