/** Analyses on curves over temperature: choose intervals on the plot, calculate, read the values. A method gives its kinds, intervals and options. */
import {useEffect, useMemo, useRef, useState, type ComponentType, type ReactNode} from "react";
import type {Data} from "plotly.js";
import {SERIES_COLORS, fmt, same} from "../common.ts";
import {download, light, post, postJson} from "../files.ts";
import type {Step} from "../method.ts";
import {Chart, Chip, Field, NumberInput, Select} from "../ui.tsx";
import {conditions, longest, moved, newId, offered, requestOf, rowNear, scanName, scanOf, spanOf, stateOf, tasksOf, temperatureAt, valueText, viewOf,
  type Analysis, type CurveBase, type Metric, type Result, type Scan, type Span, type TaskBase, type View} from "./model.ts";
import "./thermal.css";

export type Interval = {key: string; label: string; span: Span; color: string; /** Only its ends are drawn. */ quiet?: boolean};
export type OptionProps<C, T> = {task: T; curve: C; view: View; set: (patch: Partial<T>) => void; setCurve: (patch: Partial<C>) => void};
export type Spec<C extends CurveBase, T extends TaskBase> = {
  /** Every kind of analysis with its name. `offer` hides one that this curve cannot have. */
  kinds: {key: string; name: string; offer?: (c: C, v: View) => boolean}[];
  /** Settings of a new analysis on a scan. The intervals are places to start from. */
  make: (method: string, c: C, v: View, scan: Scan) => Omit<T, "id" | "curve">;
  intervals: (t: T) => Interval[]; setInterval: (t: T, key: string, span: Span) => Partial<T>;
  options: ComponentType<OptionProps<C, T>>;
  /** What is shown for a curve before an analysis is chosen, such as a change of the atmosphere. */
  note?: (c: C, v: View, setCurve: (patch: Partial<C>) => void, range: Span) => ReactNode;
  main: (t: T, r: Result) => Metric[];
  about: string;
};
type Snapshot = {tasks: TaskBase[]; results: Record<string, Result>};
/** A fitted line is drawn from the first to the last interval it belongs to, not over the whole range. */
function between(s: {x: number[]; y: number[]}, intervals: Interval[], v: View) {
  const t = intervals.filter(i => i.key !== "region").flatMap(i => i.span.map(r => temperatureAt(v, r))).filter((x): x is number => x !== null);
  if (t.length < 4 || s.x.length !== 2 || s.x[0] === s.x[1]) return s;
  const low = Math.min(...t), high = Math.max(...t), slope = (s.y[1] - s.y[0]) / (s.x[1] - s.x[0]), x = s.x.map(x => Math.min(high, Math.max(low, x)));
  return {x, y: x.map(x => s.y[0] + slope * (x - s.x[0]))};
}

function Values({r}: {r: Result}) {
  const s = r.report.sensitivity, names = [...new Set((s?.windows ?? []).flatMap(w => Object.keys(w)))].filter(k => k !== "window_c" && k !== "status");
  return <><table className="plain"><tbody>{r.report.metrics.map(m => <tr key={m.name}><th scope="row">{m.name}</th><td className="n">{valueText(m)}</td></tr>)}</tbody></table>
    <p>{r.report.definition.replace(/\b\w+_v\d+ · (\w)/g, (_, x: string) => x.toUpperCase())}</p>
    {r.warnings.length > 0 && <ul>{r.warnings.map(w => <li key={w}>{w}</li>)}</ul>}
    {s && <><h2>With other smoothing windows</h2><table className="plain"><thead><tr><th>Window (°C)</th>{names.map(n => <th key={n}>{n}</th>)}</tr></thead><tbody>{s.windows.map(w => <tr key={w.window_c}><th scope="row">{w.window_c}</th>
      {names.some(n => w[n] != null) ? names.map(n => <td key={n}>{fmt(w[n] as number, 5)}</td>) : <td colSpan={names.length || 1}>{w.status}</td>}</tr>)}</tbody></table></>}</>;
}

export function AnalyseStep<C extends CurveBase, T extends TaskBase>({step, spec}: {step: Step<Analysis<C, T>, any>; spec: Spec<C, T>}) {
  const {doc, setAnalysis, go, fail} = step, a = doc.analysis, ready = a.curves.filter(c => c.confirmed);
  const [shown, setShown] = useState(ready[0]?.id ?? ""), [chosen, setChosen] = useState(a.tasks.find(t => t.curve === ready[0]?.id)?.id ?? ""), [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<{done: number; of: number} | null>(null), stop = useRef<AbortController | null>(null), [failed, setFailed] = useState<Record<string, string>>({}), asked = useRef(new Set<string>());
  const [past, setPast] = useState<Snapshot[]>([]), [future, setFuture] = useState<Snapshot[]>([]), [said, setSaid] = useState("");
  const c = ready.find(c => c.id === shown) ?? ready[0], v = viewOf(a, c), task = a.tasks.find(t => t.id === chosen && t.curve === c?.id), result = task && a.results[task.id];
  const color = (id: string) => SERIES_COLORS[a.curves.findIndex(c => c.id === id) % SERIES_COLORS.length], kindName = (m: string) => spec.kinds.find(k => k.key === m)?.name ?? m;

  // The measured curves as the engine reads them, one request at a time.
  useEffect(() => { let live = true; (async () => { for (const c of [...ready].sort((p, q) => Number(q.id === shown) - Number(p.id === shown))) {
    const key = c.id + JSON.stringify(conditions(c));
    if (viewOf(a, c) || asked.current.has(key)) continue;
    asked.current.add(key);
    try { const v = await postJson<View>(`${doc.kind}/view`, {source: doc.sources[c.pick.source], curve: c}); setFailed(({[c.id]: _, ...f}) => f); setAnalysis(x => x.curves.some(o => o.id === c.id) ? {...x, views: {...x.views, [c.id]: v}} : x); }
    catch (e: any) { asked.current.delete(key); setFailed(f => ({...f, [c.id]: e.message})); }
    if (!live) return;
  } })(); return () => { live = false; }; }, [a.curves]);
  useEffect(() => () => stop.current?.abort(), []);

  const snapshot = (): Snapshot => ({tasks: a.tasks, results: a.results});
  const change = (tasks: (all: T[]) => T[], gone: string[] = []) => { setPast(p => [...p.slice(-99), snapshot()]); setFuture([]); setSaid("");
    setAnalysis(x => ({...x, tasks: tasks(x.tasks), results: Object.fromEntries(Object.entries(x.results).filter(([k]) => !gone.includes(k)))})); };
  const travel = (from: Snapshot[], setFrom: typeof setPast, setTo: typeof setPast) => {
    const to = from[from.length - 1]; if (!to) return;
    setFrom(from.slice(0, -1)); setTo(t => [...t, snapshot()]); setErrors({}); setSaid("");
    setAnalysis(x => { const curves = new Set(x.curves.map(c => c.id)), tasks = to.tasks.filter(t => curves.has(t.curve)) as T[];
      // Of two results the one that answers the settings is kept.
      return {...x, tasks, results: Object.fromEntries(tasks.flatMap(t => { const c = x.curves.find(c => c.id === t.curve)!, both = [x.results[t.id], to.results[t.id]].filter(Boolean), r = both.find(r => same(r.request, requestOf(c, t))) ?? both[0]; return r ? [[t.id, r]] : []; }))}; });
  };
  const undo = () => travel(past, setPast, setFuture), redo = () => travel(future, setFuture, setPast), keys = useRef({undo, redo}); keys.current = {undo, redo};
  useEffect(() => { const k = (e: KeyboardEvent) => { const key = e.key.toLowerCase();
    if (!(e.ctrlKey || e.metaKey) || key !== "z" && key !== "y" || (e.target as HTMLElement).matches?.("input:not([type=checkbox]), textarea, select")) return;
    e.preventDefault(); if (key === "y" || e.shiftKey) keys.current.redo(); else keys.current.undo(); };
    window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, []);
  const set = (patch: Partial<T>) => { if (!task) return; setErrors(({[task.id]: _, ...e}) => e); change(all => all.map(t => t.id === task.id ? {...t, ...patch} : t)); };
  const setCurve = (patch: Partial<C>) => setAnalysis(x => ({...x, curves: x.curves.map(o => o.id === c!.id ? {...o, ...patch} : o)}));
  const pick = (id: string, taskId?: string) => { setShown(id); setChosen(taskId ?? a.tasks.find(t => t.curve === id)?.id ?? ""); setSaid(""); };
  const addTask = (method: string) => { if (!c || !v) return; const scan = task ? scanOf(v, task.region) : longest(v.scans) ?? {first: v.first_row, last: v.first_row + v.t.length - 1, direction: "heating"};
    const t = {...spec.make(method, c, v, scan), id: newId("t"), curve: c.id} as T; change(all => [...all, t]); setChosen(t.id); };
  const spread = () => { if (!task || !v) return; const made: T[] = [], not: string[] = [];
    for (const o of ready) if (o.id !== c!.id && !a.tasks.some(t => t.curve === o.id && t.method === task.method)) { const to = viewOf(a, o), patch = to && moved(task, v, to); if (patch) made.push({...task, ...patch, id: newId("t"), curve: o.id}); else not.push(o.name); }
    if (made.length) change(all => [...all, ...made]);
    setSaid([made.length ? `${kindName(task.method)} was added to ${made.length} other curve${made.length > 1 ? "s" : ""} with the same temperatures. Check them, then calculate.` : "Every curve that fits already has this analysis.", not.length ? `Not added to ${not.join(", ")}: no scan in this direction.` : ""].filter(Boolean).join(" ")); };

  const todo = a.tasks.filter(t => stateOf(a, t) !== "current" && ready.some(c => c.id === t.curve));
  const calculate = async (list: T[]) => {
    const control = stop.current = new AbortController(), found: Record<string, string> = {}; setBusy({done: 0, of: list.length}); setErrors(e => Object.fromEntries(Object.entries(e).filter(([k]) => !list.some(t => t.id === k))));
    for (const [i, t] of list.entries()) { const c = ready.find(c => c.id === t.curve)!;
      try { const r = await postJson<Result>(`${doc.kind}/run`, {source: doc.sources[c.pick.source], curve: c, task: t}, control.signal);
        // The result carries its own request, so a setting changed meanwhile shows it as stale.
        setAnalysis(x => x.tasks.some(o => o.id === t.id) ? {...x, results: {...x.results, [t.id]: r}} : x); }
      catch (e: any) { if (e.name === "AbortError") break; found[t.id] = e.message; }
      setBusy({done: i + 1, of: list.length}); }
    if (stop.current === control) { setBusy(null); setErrors(e => ({...e, ...found})); }
  };

  const intervals = task ? spec.intervals(task) : [], scan = v && (task ? scanOf(v, task.region) : longest(v.scans));
  const state = task ? stateOf(a, task) : "none";
  const {data, second} = useMemo(() => {
    const data: Data[] = []; let second = "";
    if (!v || !c) return {data, second};
    const main = v.curves[0], y2 = v.curves[1];
    const line = (from: number, to: number, faded: boolean) => { const i = from - v.first_row, j = to - v.first_row + 1;
      data.push({type: "scatter", mode: "lines", x: v.t.slice(i, j), y: main.y.slice(i, j), name: main.name, showlegend: false, connectgaps: false, customdata: Array.from({length: j - i}, (_, k) => from + k), line: {color: faded ? "#b9c4c1" : color(c.id), width: faded ? 1.2 : 2},
        hovertemplate: `%{x:.2f} °C, %{y:.5g} ${main.unit}<br>File row %{customdata}<extra></extra>`}); };
    line(v.first_row, v.first_row + v.t.length - 1, true);
    if (scan) line(scan.first, scan.last, false);
    const old = state !== "current";
    for (const s of result?.report.series ?? []) {
      if (s.role === "signal" && s.unit === main.unit && !/smooth/i.test(s.name)) continue;
      const drawn = s.role === "baseline" && task ? between(s, spec.intervals(task), v) : s;
      const other = s.unit !== main.unit, paint = old ? "#7b8a86" : s.role === "signal" ? "#8a6a00" : "#ae3c74";
      if (other) second = s.unit;
      data.push({type: "scatter", mode: s.role === "marker" ? "markers" : "lines", x: drawn.x, y: drawn.y, name: s.name, showlegend: s.role === "signal", yaxis: other ? "y2" : "y", hovertemplate: `${s.name}<br>%{x:.2f} °C, %{y:.5g} ${s.unit}<extra></extra>`,
        line: {color: paint, width: 1.6, dash: s.role === "signal" ? "solid" : "dash"}, marker: {color: paint, size: 10, symbol: "circle-open", line: {width: 2.5}} as any}); }
    if (y2 && task?.method !== "supplied" && (!second || second === y2.unit)) { second = y2.unit; data.push({type: "scatter", mode: "lines", x: v.t, y: y2.y, name: "DTG of the instrument", yaxis: "y2", line: {color: "#8a94c4", width: 1}, hovertemplate: `%{x:.2f} °C, %{y:.5g} ${y2.unit}<extra></extra>`}); }
    return {data, second};
  }, [v, c?.id, scan?.first, scan?.last, result, state]);
  const {shapes, handles} = useMemo(() => { const shapes: any[] = [], handles: ({key: string; side: 0 | 1} | null)[] = [];
    if (v) for (const i of intervals) { const x = i.span.map(r => temperatureAt(v, r)); if (x[0] === null || x[1] === null) continue;
      if (!i.quiet) { shapes.push({type: "rect", xref: "x", yref: "paper", x0: x[0], x1: x[1], y0: 0, y1: 1, fillcolor: i.color, opacity: .13, line: {width: 0}, layer: "below", editable: false}); handles.push(null); }
      for (const side of [0, 1] as const) { shapes.push({type: "line", xref: "x", yref: "paper", x0: x[side], x1: x[side], y0: 0, y1: 1, line: {color: i.color, width: i.quiet ? 1.5 : 2.5, dash: "dash"}, editable: true}); handles.push({key: i.key, side}); } }
    for (const g of (v?.gases ?? []).slice(1)) { const x = temperatureAt(v!, g.first); if (x !== null) { shapes.push({type: "line", xref: "x", yref: "paper", x0: x, x1: x, y0: 0, y1: 1, line: {color: "#9c2f0c", width: 1, dash: "dot"}, editable: false}); handles.push(null); } }
    return {shapes, handles}; }, [v, task]);
  const layout = useMemo(() => ({xaxis: {title: {text: "Temperature (°C)"}}, yaxis: {title: {text: v ? `${v.curves[0].name} (${v.curves[0].unit})` : ""}}, ...(second ? {yaxis2: {title: {text: `DTG (${second})`}, overlaying: "y" as const, side: "right" as const, showgrid: false, zeroline: false, automargin: true}} : {}), shapes, uirevision: c?.id ?? ""}), [shapes, second, v, c?.id]);
  /** Sets one end of an interval to the nearest measured row of the scan. */
  const place = (key: string, side: 0 | 1, temperature: number | null) => { const i = intervals.find(i => i.key === key); if (!i || !v || !scan || !task || temperature === null) return;
    const at = rowNear(v, scan, temperature), span: Span = side ? [Math.min(i.span[0], at), Math.max(i.span[0], at)] : [Math.min(i.span[1], at), Math.max(i.span[1], at)];
    if (!same(span, i.span)) set(spec.setInterval(task, key, span)); };
  const csv = (table: string, name: string) => post(`${doc.kind}/export/${table}`, light(doc)).then(async r => download(await r.blob(), name), fail);
  const scans = v ? offered(v) : [], Options = spec.options, any = a.tasks.some(t => stateOf(a, t) === "current"), number = (r: number) => { const t = temperatureAt(v!, r); return t === null ? null : +t.toFixed(2); };

  if (!c) return <main><p className="empty">Confirm the data first. <button className="link" onClick={() => go("Data")}>Check the data</button></p></main>;
  return <main className="split thermal"><section>
    <header className="title"><div><h1>Analyse</h1><p>{task ? "Drag the dashed lines to set the intervals, then calculate." : "Choose what to determine for this curve."}</p></div></header>
    <div className="toolbar tools"><div className="add" role="group" aria-label="Add an analysis">{v && spec.kinds.filter(k => !k.offer || k.offer(c, v)).map(k => <button key={k.key} onClick={() => addTask(k.key)}>+ {k.name}</button>)}</div>
      <button disabled={!past.length} onClick={undo}>Undo</button><button disabled={!future.length} onClick={redo}>Redo</button></div>
    {said && <p className="notes" role="status">{said}</p>}{v && spec.note?.(c, v, setCurve, task?.region ?? (scan ? spanOf(v, scan) : [v.first_row, v.first_row + v.t.length - 1]))}
    {v ? <Chart data={data} layout={layout} label={`${c.name} over temperature. The results are in the table below.`} onShape={(i, x) => { const h = handles[i]; if (h) place(h.key, h.side, x); }}/> : <p className="empty">{failed[c.id] ? <span className="bad" role="alert">{failed[c.id]} <button className="link" onClick={() => go("Data")}>Check the data</button></span> : "Reading the curve…"}</p>}
    <div className="scroll"><table><thead><tr><th>Curve</th><th>Analysis</th><th>Result</th><th>State</th><th><span className="sr">Actions</span></th></tr></thead><tbody>{ready.flatMap(o => { const list = tasksOf(a, o) as T[];
      const name = <button className="pickcurve" aria-pressed={o.id === c.id} onClick={() => pick(o.id)}><i style={{background: color(o.id)}}/>{o.name}</button>;
      if (!list.length) return [<tr key={o.id} className={o.id === c.id ? "on" : ""}><td>{name}</td><td colSpan={4}><small>No analysis yet</small></td></tr>];
      return list.map((t, i) => { const r = a.results[t.id], s = stateOf(a, t); return <tr key={t.id} className={t.id === task?.id ? "on" : ""}><td>{i === 0 && name}</td><td><button className="link" aria-pressed={t.id === task?.id} onClick={() => pick(o.id, t.id)}>{kindName(t.method)}</button></td>
        <td>{r ? <dl className="values">{spec.main(t, r).map(m => <div key={m.name}><dt>{m.name}</dt><dd>{valueText(m)}</dd></div>)}</dl> : "—"}{errors[t.id] && <small className="doubt" role="alert">{errors[t.id]}</small>}</td>
        <td>{s === "current" ? <Chip kind="good">Current</Chip> : s === "stale" ? <Chip kind="warn">Stale, calculate again</Chip> : <Chip kind="plain">Not calculated</Chip>}</td>
        <td className="actions"><button className="link" aria-label={`Remove ${kindName(t.method)} of ${o.name}`} onClick={() => change(all => all.filter(x => x.id !== t.id), [t.id])}>Remove</button></td></tr>; }); })}</tbody></table></div>
    {ready.length > 0 && <div className="next"><button disabled={!any} onClick={() => csv("results", "results.csv")}>Download results (CSV)</button><button disabled={!v} onClick={() => csv("curves", "curves.csv")}>Download curves (CSV)</button></div>}
  </section><aside>
    <Select label="Curve" value={c.id} options={ready.map(o => [o.id, o.name])} onChange={v => pick(v)}/>
    {busy ? <button className="primary" onClick={() => stop.current?.abort()}>Stop ({busy.done} of {busy.of})</button>
      : <button className="primary" disabled={!a.tasks.length || !todo.length} onClick={() => calculate(todo)}>{!a.tasks.length ? "Calculate" : !todo.length ? "All results are current" : todo.length === 1 ? "Calculate" : `Calculate ${todo.length} analyses`}</button>}
    <button disabled={!v} onClick={() => go("Figure")}>Continue to the figure</button>
    {a.curves.length > ready.length && <p>{a.curves.length - ready.length} not confirmed. <button className="link" onClick={() => go("Data")}>Check the data</button></p>}
    {task && v && <div className="panel"><h2>{kindName(task.method)}</h2>
      {scans.length > 1 && !task.passes?.length && <Select label="Scan" value={String(scans.findIndex(s => s.first === scan?.first))} options={[...(scans.some(s => s.first === scan?.first) ? [] : [["-1", "Whole range"] as [string, string]]), ...scans.map((s, i): [string, string] => [String(i), scanName(v, s)])]} onChange={i => { const s = scans[Number(i)]; if (s) { const {method: _, ...rest} = spec.make(task.method, c, v, s); set(rest as unknown as Partial<T>); } }}/>}
      {intervals.map(i => <fieldset key={i.key} className="interval"><legend><span className="key" style={{background: i.color}}/>{i.label}</legend><div className="two">{([0, 1] as const).map(side => <Field key={side} label={side ? "To (°C)" : "From (°C)"}>{id => <NumberInput id={id} aria-label={`${i.label}, ${side ? "to" : "from"} (°C)`} value={number(i.span[side])} onChange={x => place(i.key, side, x)}/>}</Field>)}</div></fieldset>)}
      <Options task={task} curve={c} view={v} set={set} setCurve={setCurve}/>
      {ready.length > 1 && <button disabled={ready.some(o => !viewOf(a, o) && !failed[o.id])} onClick={spread}>Same analysis for the other curves</button>}</div>}
    {result && <details open className="result"><summary>{state === "current" ? "All values" : "Values before the last change"}</summary><Values r={result}/></details>}
    <details><summary>Method and source files</summary><p>{spec.about}</p><ul>{Object.entries(doc.sources).map(([sha, s]) => <li key={sha}>{s.name}<small>SHA-256 {sha.slice(0, 16)}…</small></li>)}</ul></details>
  </aside></main>;
}
/** Numbers in a list such as "5, 10, 50". */
export function ListInput({label, hint, value, min, max, onChange}: {label: string; hint?: string; value: number[]; min: number; max: number; onChange: (v: number[]) => void}) {
  const [text, setText] = useState(value.join(", ")); useEffect(() => setText(value.join(", ")), [value.join()]);
  const all = text.split(/[,;\s]+/).filter(Boolean).map(Number), bad = all.some(n => !Number.isFinite(n) || n < min || n > max);
  const done = () => { if (!bad && !same(all, value)) onChange([...new Set(all)]); };
  return <Field label={label} hint={bad ? <span className="bad">Use numbers from {min} to {max}, such as 5, 10, 50.</span> : hint}>{id => <input id={id} type="text" value={text} aria-invalid={bad} onChange={e => setText(e.target.value)} onBlur={done} onKeyDown={e => { if (e.key === "Enter") done(); }}/>}</Field>;
}
