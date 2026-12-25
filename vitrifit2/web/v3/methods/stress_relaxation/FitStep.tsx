import {useEffect, useMemo, useRef, useState} from "react";
import type {Data} from "plotly.js";
import {PRONY, multi, uncertaintyNote} from "../../../src/relaxationSeries.ts";
import {trimRegion} from "../../../src/trimRegion.ts";
import {fmt, same} from "../../common.ts";
import {fitState, looks, ordered, reasonText, seriesOf, temperatureText, type Curve, type Fit, type Method} from "./model.ts";
import {light, post, postJson, download} from "../../files.ts";
import {Chart, Check, Chip, Field, NumberInput, Select} from "../../ui.tsx";
import type {Step as Frame} from "../../method.ts";
import type {Analysis, FigureSettings} from "./model.ts";

type Step = Frame<Analysis, FigureSettings>;

export type Points = {rows: number[]; time_s: (number | null)[]; modulus_mpa: (number | null)[]};
const MODELS: [string, string][] = [["Single_KWW", "Single KWW (stretched)"], ["Maxwell", "Maxwell (exponential)"], ["Dual_KWW", "Dual KWW (two modes)"], [PRONY, "Two-Maxwell (Prony)"]];

/** Row numbers such as "5, 8-12". Null when the text is something else. */
export function parseRows(text: string): number[] | null {
  const out = new Set<number>();
  for (const part of text.split(/[,;\s]+/).filter(Boolean)) {
    const m = /^(\d+)(?:[-–](\d+))?$/.exec(part);
    if (!m) return null;
    const a = Number(m[1]), b = Number(m[2] ?? m[1]);
    if (b < a || b - a > 100_000) return null;
    for (let i = a; i <= b; i++) out.add(i);
  }
  return [...out].sort((a, b) => a - b);
}
export function showRows(rows: number[]): string {
  const out: string[] = [];
  for (let i = 0; i < rows.length;) { let j = i; while (rows[j + 1] === rows[j] + 1) j++; out.push(j > i ? `${rows[i]}-${rows[j]}` : String(rows[i])); i = j + 1; }
  return out.join(", ");
}
const windowOf = (c: Curve, p?: Points) => {
  const times = (p?.time_s ?? []).filter((t, i): t is number => t !== null && !c.excluded_rows.includes(p!.rows[i]));
  return {start: c.start_s ?? times.reduce((a, b) => Math.min(a, b), Infinity), end: c.end_s ?? times.reduce((a, b) => Math.max(a, b), -Infinity)};
};

/** What the researcher leaves out of a curve. The source file keeps every point. */
type Trim = Pick<Curve, "id" | "pick" | "start_s" | "end_s" | "excluded_rows">;
const trims = (curves: Curve[]): Trim[] => curves.map(({id, pick, start_s, end_s, excluded_rows}) => ({id, pick, start_s, end_s, excluded_rows}));
/** What the engine says about a fit. The reason that keeps it out of the kinetics comes first and once. */
const OUTSIDE = "tau_outside_window";
function remarks(f: Fit): string[] {
  const codes = (f.results as {flag_codes?: string[]}).flag_codes ?? [], outside = codes.includes(OUTSIDE);
  return [...new Set([...(outside ? [reasonText(OUTSIDE)] : []), ...(f.unqualified ? [reasonText(f.unqualified)] : []),
    ...f.results.flags.filter(x => !(outside && x.startsWith("Tau outside measurement window"))), ...f.results.warnings])];
}
function Remarks({f}: {f: Fit}) {
  const [first, ...more] = remarks(f);
  return <>{first && <small className="doubt">{first}</small>}
    {more.length > 0 && <details className="more"><summary>{more.length} more remark{more.length > 1 ? "s" : ""}</summary>{more.map(x => <small key={x} className="doubt">{x}</small>)}</details>}</>;
}
type Drag = "zoom" | "remove" | "back";

function Details({f, c}: {f: Fit; c: Curve}) {
  const r = f.results, e = r.reliability;
  return <details><summary>Parameters of {temperatureText(c)}</summary><table className="plain"><tbody>
    {e.covariance_parameter_names.map((n, i) => <tr key={n}><th scope="row">{n}</th><td>{fmt(r.parameters[i], 5)}</td><td>{e.local_standard_errors[i] == null ? "" : "± " + fmt(e.local_standard_errors[i], 2)}</td></tr>)}
    <tr><th scope="row">Plateau (MPa)</th><td>{fmt(e.plateau_mpa)}</td><td/></tr>
    <tr><th scope="row">First modulus in window (MPa)</th><td>{fmt(r.reference_modulus_mpa)}</td><td/></tr>
    <tr><th scope="row">Measured time to 1/e (s)</th><td>{fmt(r.raw_1e.tau_s)}</td><td/></tr>
    <tr><th scope="row">AICc</th><td>{fmt(r.aicc)}</td><td/></tr>
    <tr><th scope="row">Points used</th><td>{f.selection.count}</td><td/></tr></tbody></table>
    <p>± is one local standard error of the fit. {uncertaintyNote(e.uncertainty)}</p></details>;
}

export default function FitStep({doc, setAnalysis, go, fail}: Step) {
  const a = doc.analysis, curves = ordered(a), names = seriesOf(a), look = useMemo(() => looks(doc), [doc]);
  const [shownSeries, setShown] = useState(names.length > 1 ? "" : names[0] ?? ""), [selected, setSelected] = useState(""), [normal, setNormal] = useState(false), [log, setLog] = useState(true);
  const [points, setPoints] = useState<Record<string, Points | string>>({}), [busy, setBusy] = useState<{done: number; of: number} | null>(null), [errors, setErrors] = useState<Record<string, string>>({});
  const stop = useRef<AbortController | null>(null), wanted = useRef(new Set<string>());
  const key = (c: Curve) => JSON.stringify(c.pick), ready = curves.filter(c => c.confirmed), visible = curves.filter(c => !shownSeries || c.series.trim() === shownSeries);
  const current = curves.find(c => c.id === selected);
  useEffect(() => { for (const c of ready) if (!wanted.current.has(key(c))) {
    wanted.current.add(key(c));
    postJson<Points>("stress_relaxation/points", {source: doc.sources[c.pick.source], pick: c.pick}).then(p => setPoints(o => ({...o, [key(c)]: p})), e => { wanted.current.delete(key(c)); setPoints(o => ({...o, [key(c)]: e.message})); });
  } }, [a.curves]);
  useEffect(() => () => stop.current?.abort(), []);
  const [drag, setDrag] = useState<Drag>("zoom"), [past, setPast] = useState<Trim[][]>([]), [future, setFuture] = useState<Trim[][]>([]);
  const pointsOf = (c: Curve) => { const p = points[key(c)]; return typeof p === "object" ? p : undefined; };
  /** Changes what is left out, so that it can be undone. */
  const change = (patches: Record<string, Partial<Trim>>) => {
    setErrors(e => Object.fromEntries(Object.entries(e).filter(([id]) => !(id in patches))));
    setPast(p => [...p.slice(-99), trims(a.curves)]); setFuture([]);
    setAnalysis(x => ({...x, curves: x.curves.map(c => c.id in patches ? {...c, ...patches[c.id]} : c)}));
  };
  const edit = (ids: string[], patch: Partial<Trim>) => change(Object.fromEntries(ids.map(id => [id, patch])));
  const step = (from: Trim[][], setFrom: typeof setPast, setTo: typeof setPast) => {
    const to = from[from.length - 1];
    if (!to) return;
    setErrors({}); setFrom(from.slice(0, -1)); setTo(t => [...t, trims(a.curves)]);
    // Row numbers mean nothing after another column or row range was chosen, so such a curve stays as it is.
    setAnalysis(x => ({...x, curves: x.curves.map(c => { const t = to.find(o => o.id === c.id && same(o.pick, c.pick)); return t ? {...c, ...t} : c; })}));
  };
  const undo = () => step(past, setPast, setFuture), redo = () => step(future, setFuture, setPast), keys = useRef({undo, redo});
  keys.current = {undo, redo};
  useEffect(() => { const k = (e: KeyboardEvent) => {
    const key = e.key.toLowerCase();
    if (!(e.ctrlKey || e.metaKey) || key !== "z" && key !== "y" || (e.target as HTMLElement).matches?.("input:not([type=checkbox]), textarea, select")) return;
    e.preventDefault(); if (key === "y" || e.shiftKey) keys.current.redo(); else keys.current.undo();
  }; window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, []);
  const method = (patch: Partial<Method>) => { setErrors({}); setAnalysis(x => ({...x, method: {...x.method, ...patch}})); };
  const model = (m: string) => method({model: m, component: multi(m) ? "" : "characteristic", ...(m === "Dual_KWW" ? {plateau_mode: "Zero", fixed_plateau_mpa: null} : {})});

  const todo = ready.filter(c => fitState(a, c) !== "current");
  const fitAll = async (list: Curve[]) => {
    const control = stop.current = new AbortController(), found: Record<string, string> = {};
    setErrors({}); setBusy({done: 0, of: list.length});
    for (const [i, c] of list.entries()) {
      try {
        const f = await postJson<Fit>("stress_relaxation/fit", {source: doc.sources[c.pick.source], curve: c, method: a.method}, control.signal);
        // The fit carries its own request, so a setting changed meanwhile shows it as stale.
        setAnalysis(x => x.curves.some(o => o.id === c.id) ? {...x, fits: {...x.fits, [c.id]: f}} : x);
      } catch (e: any) { if (e.name === "AbortError") break; found[c.id] = e.message; }
      setBusy({done: i + 1, of: list.length});
    }
    if (stop.current === control) { setBusy(null); setErrors(found); }
  };

  const {data, clickable} = useMemo(() => {
    const data: Data[] = [], clickable: {id: string; rows: number[]}[] = [];
    for (const c of visible) {
      const p = pointsOf(c), f = a.fits[c.id], l = look.curves[c.id];
      if (!p) continue;
      const w = windowOf(c, p), used = p.rows.map((r, i) => p.time_s[i] !== null && p.modulus_mpa[i] !== null && !c.excluded_rows.includes(r) && p.time_s[i]! >= w.start && p.time_s[i]! <= w.end);
      const ref = normal ? p.modulus_mpa[used.indexOf(true)] ?? 1 : 1, faded = selected && selected !== c.id;
      const removed = new Set(c.excluded_rows);
      const part = (state: "used" | "outside" | "removed") => { const keep = state === "used", at = p.rows.flatMap((r, i) => used[i] === keep && removed.has(r) === (state === "removed") && p.time_s[i] !== null && p.modulus_mpa[i] !== null ? [i] : []);
        clickable.push({id: c.id, rows: at.map(i => p.rows[i])});
        data.push({type: "scatter", mode: "markers", name: l.label, showlegend: keep, legendgroup: c.id, opacity: faded ? .25 : state === "outside" ? .45 : 1, x: at.map(i => p.time_s[i]!), y: at.map(i => p.modulus_mpa[i]! / ref),
          customdata: at.map(i => p.rows[i]), hovertemplate: `${l.label}<br>%{x:.4g} s, %{y:.4g}${normal ? "" : " MPa"}<br>File row %{customdata}${keep ? "" : state === "removed" ? ", removed" : ", outside the fit window"}<extra></extra>`,
          marker: {color: keep ? l.color : state === "removed" ? "#9c2f0c" : "#7b8a86", size: keep ? 6 : state === "removed" ? 7 : 5, symbol: keep ? (l.marker === "triangle" ? "triangle-up" : l.marker) + "-open" as any : "x-thin-open"}}); };
      part("used"); part("outside"); part("removed");
      if (f && f.grid.status === "available") {
        const at = new Map(f.mapping.source_rows.map((r, i) => [r, f.time_s[i]])), stale = fitState(a, c) === "stale", r = normal ? f.results.reference_modulus_mpa : 1;
        // Plotly would draw a line from time 0 to the edge of a log axis, where nothing was evaluated.
        const drawn = f.grid.rows.map((i, k) => [at.get(i)!, f.grid.absolute_mpa[k] / r]).filter(([t]) => !log || t > 0);
        clickable.push({id: c.id, rows: []});
        data.push({type: "scatter", mode: "lines", name: l.label + " fit", showlegend: false, legendgroup: c.id, opacity: faded ? .25 : 1, x: drawn.map(d => d[0]), y: drawn.map(d => d[1]), hoverinfo: "skip",
          line: {color: stale ? "#7b8a86" : l.color, width: 2, dash: stale ? "dot" : "solid"}});
      }
    }
    return {data, clickable};
  }, [a, points, normal, log, selected, shownSeries, look]);
  const cp = current && pointsOf(current), w = current ? windowOf(current, cp) : null;
  const region = useMemo(() => w && w.start < w.end ? trimRegion(w.start, w.end, log) : {trimShapes: [], trimHandles: []}, [w?.start, w?.end, log]);
  const layout = useMemo(() => ({xaxis: {type: log ? "log" as const : "linear" as const, title: {text: "Time (s)"}, exponentformat: "power" as const}, uirevision: `${log}${shownSeries}${normal}`, shapes: region.trimShapes as any, showlegend: visible.length <= 12, dragmode: drag === "zoom" ? "zoom" as const : "select" as const,
    yaxis: {title: {text: normal ? "Modulus / first modulus in window" : "Relaxation modulus (MPa)"}, rangemode: "tozero" as const}}), [log, normal, region, shownSeries, drag, visible.length]);
  const gaps = cp && current ? cp.rows.filter((r, i) => (cp.time_s[i] === null || cp.modulus_mpa[i] === null || cp.modulus_mpa[i]! <= 0) && !current.excluded_rows.includes(r)) : [];
  const hidden = log ? visible.filter(c => pointsOf(c)?.time_s.some(t => t !== null && t <= 0)).length : 0;
  const boundary = (side: "start_s" | "end_s", v: number | null) => {
    if (!current || !cp || v === null) { if (current) edit([current.id], {[side]: v}); return; }
    // The boundary goes to the nearest measured time, so the number on screen is a time of the file.
    const times = cp.time_s.filter((t): t is number => t !== null), near = times.reduce((x, t) => Math.abs((log && t > 0 && v > 0 ? Math.log(t / v) : t - v)) < Math.abs((log && x > 0 && v > 0 ? Math.log(x / v) : x - v)) ? t : x, times[times.length - 1]);
    edit([current.id], {[side]: near});
  };
  const [rowText, setRowText] = useState("");
  useEffect(() => setRowText(showRows(current?.excluded_rows ?? [])), [selected, current?.excluded_rows]);
  const rows = parseRows(rowText), rowsBad = !rows || Boolean(current && rows.some(r => r < current.pick.first_row || r > current.pick.last_row));
  const toggle = (curve: number, point: number) => {
    const hit = clickable[curve], row = hit?.rows[point];
    if (!hit) return;
    if (hit.id !== selected) return setSelected(hit.id);
    if (row && current) edit([current.id], {excluded_rows: current.excluded_rows.includes(row) ? current.excluded_rows.filter(r => r !== row) : [...current.excluded_rows, row].sort((x, y) => x - y)});
  };
  /** Rows inside the box: of the selected curve, or of every curve shown when none is selected. */
  const boxed = (points: {curve: number; point: number}[]) => {
    const rows: Record<string, Set<number>> = {}, patches: Record<string, Partial<Trim>> = {};
    for (const {curve, point} of points) { const hit = clickable[curve], row = hit?.rows[point]; if (row !== undefined && (!selected || hit.id === selected)) (rows[hit.id] ??= new Set()).add(row); }
    for (const c of visible) if (rows[c.id]) {
      const excluded_rows = drag === "remove" ? [...new Set([...c.excluded_rows, ...rows[c.id]])].sort((x, y) => x - y) : c.excluded_rows.filter(r => !rows[c.id].has(r));
      if (excluded_rows.length !== c.excluded_rows.length) patches[c.id] = {excluded_rows};
    }
    if (Object.keys(patches).length) change(patches);
  };
  const m = a.method, any = curves.some(c => fitState(a, c) === "current"), unconfirmed = curves.length - ready.length, notReady = multi(m.model) && !m.component || m.plateau_mode === "Fixed" && m.fixed_plateau_mpa === null;
  const csv = (table: string, name: string) => post("stress_relaxation/export/" + table, light(doc)).then(async r => download(await r.blob(), name), fail);

  return <main className="split"><section>
    <header className="title"><div><h1>Fit the curves</h1><p>{current ? `${temperatureText(current)}, ${current.series}. Drag the dashed lines to set the fit window. Click a point to remove it or take it back.` : "Select a curve to set its fit window or to remove single points."}</p></div></header>
    <div className="toolbar"><Check label="Log time" checked={log} onChange={setLog}/><Check label="Normalized" checked={normal} onChange={setNormal}/>
      {hidden > 0 && <small>Points at time 0 are used in the fit but cannot be shown on a log axis.</small>}</div>
    <div className="toolbar tools"><div className="choice" role="group" aria-label="Dragging on the plot">{([["zoom", "Zoom"], ["remove", "Remove points"], ["back", "Take points back"]] as const).map(([v, t]) =>
      <button key={v} aria-pressed={drag === v} onClick={() => setDrag(v)}>{t}</button>)}</div>
      <button disabled={!past.length} onClick={undo}>Undo</button><button disabled={!future.length} onClick={redo}>Redo</button>
      <small>{drag === "zoom" ? "Drag to zoom, double-click to see everything." : `Drag a box over the points to ${drag === "remove" ? "remove them from" : "take them back into"} ${current ? "the selected curve" : "the curves shown"}. The source file keeps every point.`}</small></div>
    {data.length ? <Chart data={data} layout={layout} label={`Stress relaxation of ${visible.length} curves. The values are in the table below.`} onPoint={toggle} onSelect={boxed}
      onShape={(i, x) => { const side = region.trimHandles[i]; if (side) boundary(side === "start" ? "start_s" : "end_s", x); }}/>
      : <p className="empty">{ready.length ? "Reading the curves…" : "Confirm the data first."}</p>}
    <div className="scroll"><table><thead><tr><th>Temperature</th>{names.length > 1 && <th>Series</th>}<th className="n">τ (s)</th><th className="n">β</th><th className="n">R²</th><th>Fit</th></tr></thead>
      <tbody>{visible.map(c => {
        const f = a.fits[c.id], state = fitState(a, c), problem = errors[c.id] ?? (typeof points[key(c)] === "string" ? points[key(c)] as string : "");
        return <tr key={c.id} className={c.id === selected ? "on" : ""}><td><button className="pickcurve" aria-pressed={c.id === selected} onClick={() => setSelected(c.id === selected ? "" : c.id)}>
          <i style={{background: look.curves[c.id].color}}/>{temperatureText(c)}</button>{c.excluded_rows.length > 0 && <small>{c.excluded_rows.length} point{c.excluded_rows.length > 1 ? "s" : ""} removed. <button className="link" aria-label={`Take back all points of ${temperatureText(c)}, ${c.series}`} onClick={() => edit([c.id], {excluded_rows: []})}>Take back</button></small>}</td>{names.length > 1 && <td>{c.series}</td>}
          <td className="n">{fmt(f?.results.tau_s)}</td><td className="n">{fmt(f?.results.beta, 3)}</td><td className="n">{f ? f.results.r2.toFixed(4) : "—"}</td>
          <td>{state === "current" ? <Chip kind="good">Current</Chip> : state === "stale" ? <Chip kind="warn">Stale, fit again</Chip> : <Chip kind="plain">{c.confirmed ? "Not fitted" : "Not confirmed"}</Chip>}
            {problem && <small className="doubt" role="alert">{problem}</small>}
            {f && <Remarks f={f}/>}</td></tr>;
      })}</tbody></table></div>
    {any && <div className="next"><button onClick={() => csv("fits", "fit results.csv")}>Download results (CSV)</button><button onClick={() => csv("points", "curves and fits.csv")}>Download curves (CSV)</button></div>}
  </section><aside>
    {names.length > 1 && <Select label="Series shown" value={shownSeries} options={[["", "All series"], ...names.map((n): [string, string] => [n, n])]} onChange={v => { setShown(v); setSelected(""); }}/>}
    <Select label="Model" value={m.model} options={MODELS} onChange={model}/>
    {multi(m.model) && <Select label="Relaxation time to report" value={m.component} options={[["", "Choose…"], ["fast", "Fast mode"], ["slow", "Slow mode"]]} onChange={v => method({component: v})}/>}
    <Select label="Long-time plateau" value={m.plateau_mode} disabled={m.model === "Dual_KWW"} hint={m.model === "Dual_KWW" ? "Dual KWW has no plateau." : undefined}
      options={[["Zero", "Zero"], ["Fit", "Fitted"], ["Fixed", "Fixed value"]]} onChange={v => method({plateau_mode: v, fixed_plateau_mpa: null})}/>
    {m.plateau_mode === "Fixed" && <Field label="Fixed plateau (MPa)">{id => <NumberInput id={id} min={0} value={m.fixed_plateau_mpa} onChange={v => method({fixed_plateau_mpa: v})}/>}</Field>}
    {busy ? <button className="primary" onClick={() => { stop.current?.abort(); }}>Stop ({busy.done} of {busy.of} fitted)</button>
      : <button className="primary" disabled={!ready.length || notReady} onClick={() => fitAll(todo.length ? todo : ready)}>{!todo.length && ready.length ? "All fits are current. Fit again" : todo.length === ready.length ? `Fit ${ready.length === 1 ? "this curve" : `all ${ready.length} curves`}` : `Fit ${todo.length} changed curve${todo.length > 1 ? "s" : ""}`}</button>}
    {unconfirmed > 0 && <p>{unconfirmed} curve{unconfirmed > 1 ? "s are" : " is"} not confirmed. <button className="link" onClick={() => go("Data")}>Check the data</button></p>}
    <button disabled={!any} onClick={() => go("Kinetics")}>Continue to kinetics</button>
    {current && cp && w && <div className="panel"><h2>Fit window, {temperatureText(current)}</h2>
      <div className="two"><Field label="Start (s)">{id => <NumberInput id={id} value={Number.isFinite(w.start) ? w.start : null} onChange={v => edit([current.id], {start_s: v})}/>}</Field>
        <Field label="End (s)">{id => <NumberInput id={id} value={Number.isFinite(w.end) ? w.end : null} onChange={v => edit([current.id], {end_s: v})}/>}</Field></div>
      <Field label="Removed rows" hint={rowsBad ? <span className="bad">Use file rows {current.pick.first_row} to {current.pick.last_row}, such as 12, 20-25.</span> : "Row numbers of the file, such as 12, 20-25."}>{id =>
        <input id={id} value={rowText} aria-invalid={rowsBad} onChange={e => setRowText(e.target.value)} onBlur={() => { if (!rowsBad && showRows(rows!) !== showRows(current.excluded_rows)) edit([current.id], {excluded_rows: rows!}); }}
          onKeyDown={e => { if (e.key === "Enter") e.currentTarget.blur(); }}/>}</Field>
      {gaps.length > 0 && <button onClick={() => edit([current.id], {excluded_rows: [...current.excluded_rows, ...gaps].sort((x, y) => x - y)})}>Remove {gaps.length} row{gaps.length > 1 ? "s" : ""} without a positive value</button>}
      <button disabled={current.start_s === null && current.end_s === null && !current.excluded_rows.length} onClick={() => edit([current.id], {start_s: null, end_s: null, excluded_rows: []})}>Use the whole curve</button>
      <button disabled={current.start_s === null && current.end_s === null} onClick={() => edit(curves.filter(c => c.series.trim() === current.series.trim()).map(c => c.id), {start_s: current.start_s, end_s: current.end_s})}>Use this time window for the series</button>
    </div>}
    {current && a.fits[current.id] && <Details f={a.fits[current.id]} c={current}/>}
    <details><summary>Method and source files</summary><p>Fits, relaxation times and quality checks come from the VitriFit 2.1 engine. Times are converted to seconds and moduli to MPa. Nothing is smoothed or averaged.</p>
      <ul>{Object.entries(doc.sources).map(([sha, s]) => <li key={sha}>{s.name}<small>SHA-256 {sha.slice(0, 16)}…</small></li>)}</ul></details>
  </aside></main>;
}
