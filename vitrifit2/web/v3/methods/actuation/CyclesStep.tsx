import {useEffect, useMemo, useRef, useState} from "react";
import type {Data} from "plotly.js";
import {fmt} from "../../common.ts";
import {FORCE, STRESS, cycleRequest, cycleState, looks, names, newCycle, readable, type Analysis, type Cycle, type FigureSettings, type LoadMode, type Measurement, type Points, type Result} from "./model.ts";
import {forceAt, size} from "./propose.ts";
import {download, light, post, postJson} from "../../files.ts";
import {Chart, Check, Chip, Field, NumberInput, Select} from "../../ui.tsx";
import type {Step as Frame} from "../../method.ts";

type Step = Frame<Analysis, FigureSettings>;
type End = "start" | "hot" | "end";
const ENDS: [End, string][] = [["start", "Cold start"], ["hot", "Hot end"], ["end", "Cold end"]];
const SHOWN = 6000;
let definitions: string[] = [];
export const setDefinitions = (d: string[]) => { definitions = d; };

/** Calculates what has no current result. The arithmetic takes no choice, so nobody has to press a button. A refusal is shown until the settings change. */
function useCycles(doc: Step["doc"], setAnalysis: Step["setAnalysis"]) {
  const [errors, setErrors] = useState<Record<string, {key: string; text: string}>>({}), asked = useRef<Record<string, string>>({});
  useEffect(() => {
    for (const m of doc.analysis.measurements) {
      const key = JSON.stringify(cycleRequest(m));
      if (!m.confirmed || !m.cycles.length || cycleState(doc.analysis, m) === "current" || asked.current[m.id] === key) continue;
      asked.current[m.id] = key;
      postJson<Result>("actuation/cycles", {source: doc.sources[m.pick.source], measurement: m})
        // The result carries its own request, so a setting changed meanwhile shows it as stale.
        .then(r => { if (asked.current[m.id] === key) setAnalysis(x => x.measurements.some(o => o.id === m.id) ? {...x, results: {...x.results, [m.id]: r}} : x); },
          e => setErrors(o => ({...o, [m.id]: {key, text: e.message}})));
    }
  }, [doc.analysis.measurements]);
  // A result that became current by undoing a change may be asked for again later.
  useEffect(() => { for (const m of doc.analysis.measurements) if (cycleState(doc.analysis, m) === "current") delete asked.current[m.id]; }, [doc.analysis]);
  return (m: Measurement) => { const e = errors[m.id]; return e && cycleState(doc.analysis, m) !== "current" && e.key === JSON.stringify(cycleRequest(m)) ? e.text : ""; };
}

/** Where a point is in the file, and the reverse. */
const placeOf = (p: Points, index: number) => { const s = p.sheets.find(o => index >= o.first_index && index <= o.last_index); return `${s ? s.sheet + ", " : ""}row ${p.rows[index - 1]}`; };
function EndField({p, value, name, onChange}: {p: Points; value: number; name: string; onChange: (index: number) => void}) {
  const at = Math.max(0, p.sheets.findIndex(o => value >= o.first_index && value <= o.last_index)), part = p.sheets[at] ?? {first_index: 1, last_index: p.rows.length}, [error, setError] = useState("");
  useEffect(() => setError(""), [value]);
  const row = (v: number | null) => { let i = part.first_index; while (i <= part.last_index && p.rows[i - 1] !== v) i++; if (i > part.last_index) setError("No measured point in this row"); else { setError(""); onChange(i); } };
  return <div className="field ends"><b>{name}</b><small>{fmt(p.temperature_c[value - 1])} °C, {fmt(p.length_mm[value - 1])} mm</small><div className="pair">
    {p.sheets.length > 1 && <select aria-label={`${name}, sheet`} value={at} onChange={e => { const s = p.sheets[Number(e.target.value)]; onChange(name === "Cold start" ? s.first_index : s.last_index); }}>{p.sheets.map((s, i) => <option key={s.sheet} value={i}>{s.sheet}</option>)}</select>}
    <NumberInput aria-label={`${name}, file row`} value={p.rows[value - 1] ?? null} onChange={row}/></div>{error && <small className="bad">{error}</small>}</div>;
}

export default function CyclesStep({doc, setAnalysis, grids, go, fail}: Step) {
  const a = doc.analysis, problem = useCycles(doc, setAnalysis), label = names(a), look = useMemo(() => looks(doc), [doc]);
  const [chosen, setChosen] = useState(""), m = a.measurements.find(o => o.id === chosen) ?? a.measurements[0];
  const [points, setPoints] = useState<Record<string, Points | string>>({}), wanted = useRef(new Set<string>()), key = m ? JSON.stringify(m.pick) : "";
  const [selected, setSelected] = useState<number | null>(null), [moving, setMoving] = useState<"" | End>(""), [view, setView] = useState<"time" | "temperature">("time"), [found, setFound] = useState(""), [first, setFirst] = useState(1);
  useEffect(() => { if (!m || !readable(m) || wanted.current.has(key)) return;
    wanted.current.add(key);
    postJson<Points>("actuation/points", {source: doc.sources[m.pick.source], pick: m.pick}).then(p => setPoints(o => ({...o, [key]: p})), e => { wanted.current.delete(key); setPoints(o => ({...o, [key]: e.message})); });
  }, [key]);
  useEffect(() => { setSelected(null); setMoving(""); setFound(""); setView("time"); }, [m?.id]);
  const p = m && typeof points[key] === "object" ? points[key] as Points : undefined, result = m && a.results[m.id], state = m ? cycleState(a, m) : "none", current = state === "current";
  const edit = (patch: Partial<Measurement>) => setAnalysis(x => ({...x, measurements: x.measurements.map(o => o.id === m!.id ? {...o, ...patch} : o)}));
  const cycle = (i: number, patch: Partial<Cycle>) => edit({cycles: m!.cycles.map((c, k) => k === i ? {...c, ...patch} : c)});
  const on = selected !== null ? m?.cycles[selected] : undefined;

  const {data, clickable} = useMemo(() => {
    const data: Data[] = [], clickable: number[][] = [];
    if (!p || !m) return {data, clickable};
    const every = Math.max(1, Math.ceil(p.rows.length / SHOWN)), ends = new Set(m.cycles.flatMap(c => [c.start, c.hot, c.end]));
    const some = (from: number, to: number) => { const out = []; for (let i = from; i <= to; i++) if ((i - from) % every === 0 || i === to || ends.has(i)) out.push(i); return out; };
    const line = (at: number[], more: object) => { clickable.push(at); data.push({type: "scatter", mode: "lines", text: at.map(i => placeOf(p, i)), ...more} as Data); };
    if (view === "temperature" && result) {
      for (const c of result.cycles) if (c.included) {
        const l = look.curves[`${m.id}:${c.number}`], faded = on && on.number !== c.number;
        for (const [from, to, dash] of [[c.start, c.hot, "solid"], [c.hot, c.end, "dash"]] as const) { const at = some(from, to);
          line(at, {name: `Cycle ${c.number}`, showlegend: dash === "solid", legendgroup: String(c.number), opacity: faded ? .2 : 1, line: {color: l?.color ?? "#0f5c63", width: 2, dash},
            x: at.map(i => p.temperature_c[i - 1]), y: at.map(i => 100 * (c.cold_start.length_mm - p.length_mm[i - 1]) / c.cold_start.length_mm), hovertemplate: "%{x:.1f} °C, %{y:.2f} %<br>%{text}<extra></extra>"}); }
      }
      return {data, clickable};
    }
    const at = some(1, p.rows.length), x = (i: number) => p.time_s[i - 1] / 60;
    line(at, {name: "Temperature", yaxis: "y2", line: {color: "#d9a27a", width: 1.5}, x: at.map(x), y: at.map(i => p.temperature_c[i - 1]), hovertemplate: "%{x:.2f} min, %{y:.1f} °C<br>%{text}<extra></extra>"});
    line(at, {name: "Length", line: {color: "#0f5c63", width: 2}, x: at.map(x), y: at.map(i => p.length_mm[i - 1]), hovertemplate: "%{x:.2f} min, %{y:.4g} mm<br>%{text}<extra></extra>"});
    for (const [end, name] of ENDS) { const own = m.cycles.map(c => c[end]).filter(i => i <= p.rows.length);
      line(own, {name, mode: "markers", x: own.map(x), y: own.map(i => p.length_mm[i - 1]), hovertemplate: `${name}<br>%{y:.4g} mm<br>%{text}<extra></extra>`,
        marker: {size: m.cycles.filter(c => c[end] <= p.rows.length).map(c => c === on ? 15 : 10), color: end === "hot" ? "#b4501b" : "#0f5c63", symbol: end === "hot" ? "triangle-up" : end === "start" ? "circle" : "circle-open", line: {width: 2, color: end === "hot" ? "#b4501b" : "#0f5c63"}}}); }
    return {data, clickable};
  }, [p, m, result, view, selected, look]);
  const layout = useMemo(() => view === "temperature" && result ? {xaxis: {title: {text: "Temperature (°C)"}}, yaxis: {title: {text: "Contraction (%)"}}, uirevision: "t" + m?.id}
    : {xaxis: {title: {text: "Time (min)"}}, yaxis: {title: {text: "Length (mm)"}}, yaxis2: {title: {text: "Temperature (°C)"}, overlaying: "y" as const, side: "right" as const, showgrid: false}, margin: {l: 70, r: 70, t: 16, b: 56}, uirevision: "l" + m?.id}, [view, Boolean(result), m?.id]);
  const click = (curve: number, point: number) => {
    const index = clickable[curve]?.[point];
    if (!m || !index) return;
    if (moving && selected !== null && view === "time") return cycle(selected, {[moving]: index});
    const i = m.cycles.findIndex(c => index >= c.start && index <= c.end);
    if (i >= 0) setSelected(i);
  };
  if (!m) return <main><h1>Cycles</h1><p className="empty">This analysis has no length run. <button className="link" onClick={() => go("Data")}>Check the data</button></p></main>;

  const take = (list: {cycles: {number: number; start: number; hot: number; end: number}[]; unfinished: boolean}, more: Partial<Measurement> = {}) => {
    setSelected(null);
    if (!list.cycles.length) { setFound("No complete cycle was found. A cycle goes from cold to hot and back to cold."); return; }
    edit({cycles: list.cycles.map(newCycle), ...more});
    setFound(`${list.cycles.length} cycle${list.cycles.length === 1 ? "" : "s"} found.${list.unfinished ? " The last heating has no return to cold, so it is not a cycle." : ""} Check the marked points.`);
  };
  const ask = (path: string, body: object, more?: Partial<Measurement>) => postJson<Parameters<typeof take>[0]>("actuation/" + path, {source: doc.sources[m.pick.source], pick: m.pick, ...body}).then(r => take(r, more), e => setFound(e.message));
  const addCycle = () => { const last = m.cycles[m.cycles.length - 1], start = last?.end ?? 1, left = (p?.rows.length ?? 0) - start;
    if (!p || left < 2) { setFound("There are no points left after the last cycle."); return; }
    let hot = start + 1; for (let i = start + 1; i < p.rows.length; i++) if (p.temperature_c[i - 1] > p.temperature_c[hot - 1]) hot = i;
    edit({cycles: [...m.cycles, newCycle({number: (last?.number ?? 0) + 1, start, hot, end: p.rows.length})]}); setSelected(m.cycles.length); setFound("The new cycle uses all points that were left. Set its three points."); };
  const load = m.load.mode, columns: [keyof Cycle & ("force_n" | "cold_area_mm2" | "stress_mpa"), string][] = load === FORCE ? [["force_n", "Force (N)"], ["cold_area_mm2", "Cold area (mm²)"]] : load === STRESS ? [["stress_mpa", "Stress (MPa)"]] : [];
  const error = typeof points[key] === "string" ? points[key] as string : problem(m), range = p && p.temperature_c.reduce(([l, h], t) => [Math.min(l, t), Math.max(h, t)], [Infinity, -Infinity]);
  const sheets = grids[m.pick.source] ?? [], width = size(sheets, "width"), thickness = size(sheets, "thickness");
  // A proposal: the value that the file states at the cold start. It counts only after the load is confirmed.
  const forces = () => { const at = (c: Cycle) => { const s = p!.sheets.find(o => c.start >= o.first_index && c.start <= o.last_index); return forceAt(sheets.find(o => o.sheet === (s?.sheet ?? m.pick.sheets[0].sheet)), p!.rows[c.start - 1]); };
    const cycles = m.cycles.map(c => ({...c, force_n: at(c) ?? c.force_n}));
    if (cycles.every((c, i) => c.force_n === m.cycles[i].force_n)) setFound("No force column was found in the file."); else edit({cycles, load: {...m.load, confirmed: false}}); };
  const any = a.measurements.some(o => cycleState(a, o) === "current"), csv = (table: string, name: string) => post("actuation/export/" + table, light(doc)).then(async r => download(await r.blob(), name), fail);
  return <main className="split"><section>
    <header className="title"><div><h1>Cycles of {label[m.id]}</h1><p>{moving && on ? `Click the plot to place the ${ENDS.find(e => e[0] === moving)![1].toLowerCase()} of cycle ${on.number}.` : "Each cycle goes from a cold start to a hot end and back to a cold end. Select a cycle to move its points."}</p></div>
      <div className="choice" role="group" aria-label="Plot against">{([["time", "Time"], ["temperature", "Temperature"]] as const).map(([v, t]) => <button key={v} aria-pressed={view === v} disabled={v === "temperature" && !result} onClick={() => setView(v)}>{t}</button>)}</div></header>
    {error && <p className="notes bad" role="alert">{error}</p>}
    {p ? <Chart data={data} layout={layout} label={`Length and temperature of ${label[m.id]}. The values are in the table below.`} onPoint={click}/> : !error && <p className="empty">{readable(m) ? "Reading the run…" : <>Choose the units first. <button className="link" onClick={() => go("Data")}>Check the data</button></>}</p>}
    {found && <p className="notes" role="status">{found}</p>}
    {m.cycles.length > 0 && <div className="scroll"><table className="cycles"><thead><tr><th>Cycle</th><th>Use</th><th className="n">Cold start</th><th className="n">Hot end</th><th className="n">Cold end</th><th className="n">Contraction (%)</th><th className="n">Kept (%)</th><th className="n">Change after cycle (%)</th>
      {columns.map(([k, t]) => <th key={k}>{t}</th>)}{columns.length > 0 && <th className="n">Work density (kJ/m³)</th>}<th><span className="sr">Actions</span></th></tr></thead>
      <tbody>{m.cycles.map((c, i) => { const r = current ? result!.cycles[i] : undefined;
        return <tr key={i} className={i === selected ? "on" : ""}><td><button className="pickcurve" aria-pressed={i === selected} onClick={() => { setSelected(i === selected ? null : i); setMoving(""); }}><i style={{background: look.curves[`${m.id}:${c.number}`]?.color ?? "#aebab6"}}/>{c.number}</button></td>
          <td><input type="checkbox" aria-label={`Use cycle ${c.number}`} checked={c.included} onChange={e => cycle(i, {included: e.target.checked})}/>
            {!c.included && <input type="text" aria-label={`Why cycle ${c.number} is left out`} className={c.reason.trim() ? "reason" : "reason empty"} placeholder="Reason" maxLength={500} defaultValue={c.reason} onBlur={e => e.target.value !== c.reason && cycle(i, {reason: e.target.value})} onKeyDown={e => { if (e.key === "Enter") e.currentTarget.blur(); }}/>}</td>
          {ENDS.map(([k]) => <td key={k} className="n" title={p && c[k] <= p.rows.length ? placeOf(p, c[k]) : undefined}>{p ? <>{fmt(p.length_mm[c[k] - 1])} mm<small>{fmt(p.temperature_c[c[k] - 1])} °C</small></> : "—"}</td>)}
          <td className="n"><b>{fmt(r?.cold_reference_contraction_pct)}</b></td><td className="n">{fmt(r?.retention_pct)}</td><td className="n">{fmt(r?.cold_end_drift_pct, 3)}</td>
          {columns.map(([k, t]) => <td key={k}><NumberInput aria-label={`${t} of cycle ${c.number}`} className="number" min={0} value={c[k]} onChange={v => cycle(i, {[k]: v})}/></td>)}{columns.length > 0 && <td className="n"><b>{fmt(r?.work.heating_density_kj_m3)}</b></td>}
          <td><button className="link" aria-label={`Remove cycle ${c.number}`} onClick={() => { edit({cycles: m.cycles.filter((_, k) => k !== i)}); setSelected(null); setMoving(""); }}>Remove</button></td></tr>; })}</tbody></table></div>}
    {!m.confirmed && p && <p role="status">This is the measured run. Nothing is calculated until the data is confirmed. <button className="link" onClick={() => go("Data")}>Check the data</button></p>}
    {m.confirmed && m.cycles.length > 0 && !error && !current && <p role="status">Calculating…</p>}
    {current && result!.warnings.length > 0 && <><h2>Please check</h2><ul className="caption">{result!.warnings.map(w => <li key={w}>{w}</li>)}</ul></>}
    {!any && <div className="next"><button disabled={!a.measurements.every(readable)} onClick={() => post("actuation/export/measured", {...light(doc), sources: doc.sources}).then(async r => download(await r.blob(), "measured data.csv"), fail)}>Download measured data (CSV)</button>
      <button disabled={!p} onClick={() => go("Figure")}>Figure of the measured data</button></div>}
    {any && <div className="next"><button onClick={() => csv("cycles", "cycles.csv")}>Download cycles (CSV)</button><button onClick={() => csv("curves", "cycle curves.csv")}>Download curves (CSV)</button><button className="primary" onClick={() => go("Figure")}>Make a figure</button></div>}
  </section><aside>
    {a.measurements.length > 1 && <div className="field"><b>Run</b><div className="runs">{a.measurements.map(o => <button key={o.id} aria-pressed={o === m} onClick={() => setChosen(o.id)}><span>{label[o.id]}</span>{cycleState(a, o) === "current" ? <Chip kind="good">{o.cycles.length}</Chip> : <Chip kind="plain">To do</Chip>}</button>)}</div></div>}
    {on && p ? <div className="panel"><h2>Cycle {on.number}</h2>
      <Field label="Cycle number">{id => <NumberInput id={id} value={on.number} min={1} max={1_000_000} onChange={v => v && cycle(selected!, {number: Math.round(v)})}/>}</Field>
      {ENDS.map(([k, name]) => <div key={k}><EndField p={p} value={on[k]} name={name} onChange={v => cycle(selected!, {[k]: v})}/><button className="link" aria-pressed={moving === k} onClick={() => { setMoving(moving === k ? "" : k); setView("time"); }}>{moving === k ? "Stop placing" : "Place on the plot"}</button></div>)}
      <button onClick={() => { setSelected(null); setMoving(""); }}>Done</button></div>
    : <div className="panel"><h2>Find cycles</h2>
      {p && p.sheets.length > 1 && <><p>Heating and cooling are in sheets of their own:</p>
        <Field label="Number of the first cycle">{id => <NumberInput id={id} value={first} min={1} onChange={v => v && setFirst(Math.round(v))}/>}</Field>
        <button className={m.cycles.length ? "" : "primary"} disabled={p.sheets.length % 2 > 0} onClick={() => ask("pairs", {first_cycle_number: first})}>One cycle per two sheets</button>
        {p.sheets.length % 2 > 0 && <small>This run has {p.sheets.length} sheets, so they do not form pairs. Change the first or last sheet in Data, or: <button className="link" onClick={() => { edit({pick: {...m.pick, sheets: m.pick.sheets.slice(0, -1)}, cycles: []}); setFound(""); }}>Leave out {p.sheets[p.sheets.length - 1].sheet}</button></small>}<p>Or by temperature:</p></>}
      <div className="two"><Field label="Cold below (°C)">{id => <NumberInput id={id} value={m.cold_c} onChange={v => edit({cold_c: v})}/>}</Field><Field label="Hot above (°C)">{id => <NumberInput id={id} value={m.hot_c} onChange={v => edit({hot_c: v})}/>}</Field></div>
      {range && <small>Measured from {fmt(range[0])} to {fmt(range[1])} °C. The last cold point before heating, the last hot point, and the first cold point after it are taken.</small>}
      <button className={m.cycles.length || p && p.sheets.length > 1 ? "" : "primary"} disabled={!p || m.cold_c === null || m.hot_c === null} onClick={() => ask("find", {cold_c: m.cold_c, hot_c: m.hot_c})}>{m.cycles.length ? "Find again" : "Find cycles"}</button>
      <button disabled={!p} onClick={addCycle}>Add a cycle by hand</button></div>}
    {m.cycles.length > 0 && <div className="panel"><h2>Work</h2>
      <Select label="Load" value={load} options={[["none", "No work calculation"], [FORCE, "Constant force"], [STRESS, "Constant nominal stress"]]} onChange={v => edit({load: {mode: v as LoadMode, confirmed: false}})}/>
      {columns.length > 0 && <><p>Enter the values in the table{load === FORCE ? ". The area is the cross-section at the cold start of the cycle." : ". The stress refers to the cross-section at the cold start of the cycle."}</p>
        {load === FORCE && <button disabled={!p} onClick={forces}>Read the forces at cold start from the file</button>}
        {load === FORCE && width !== null && thickness !== null && <small>The file states {fmt(width)} × {fmt(thickness)} mm at the start of the test, {fmt(width * thickness)} mm². The cold area of a later cycle can differ.</small>}
        {m.cycles.length > 1 && <button disabled={columns.some(([k]) => m.cycles[0][k] === null)} onClick={() => edit({cycles: m.cycles.map(c => ({...c, ...Object.fromEntries(columns.map(([k]) => [k, m.cycles[0][k]]))}))})}>Use the first row for all</button>}
        <Check label="The tensile load stayed constant during heating and cooling" checked={m.load.confirmed} onChange={v => edit({load: {...m.load, confirmed: v}})}/></>}</div>}
    <details><summary>Definitions and source files</summary><ul>{definitions.map(d => <li key={d}>{d}</li>)}</ul>
      <ul>{Object.entries(doc.sources).map(([sha, s]) => <li key={sha}>{s.name}<small>SHA-256 {sha.slice(0, 16)}…</small></li>)}</ul></details>
  </aside></main>;
}
