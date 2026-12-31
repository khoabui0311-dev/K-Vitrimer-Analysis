import {useEffect, useMemo, useRef, useState} from "react";
import type {Data} from "plotly.js";
import {PRONY, multi, uncertaintyNote} from "../../../src/relaxationSeries.ts";
import {trimRegion} from "../../../src/trimRegion.ts";
import {fmt, same} from "../../common.ts";
import {intervalNumber} from "../../intervals.ts";
import {chooseModel, choosePlateau, readable, withZero, fitState, looks, ordered, reasonText, seriesOf, temperatureNames, useInKinetics, type Curve, type Fit, type Method} from "./model.ts";
import {light, post, postJson, download} from "../../files.ts";
import {TrimTools, boxRows, parseRows, showRows, useHistory, type Drag} from "../../trim.tsx";
import {Chart, Check, Chip, Field, NumberInput, Select} from "../../ui.tsx";
import type {Step as Frame} from "../../method.ts";
import type {Analysis, FigureSettings} from "./model.ts";

type Step = Frame<Analysis, FigureSettings>;

export type Points = {rows: number[]; time_s: (number | null)[]; modulus_mpa: (number | null)[]};
type ZeroChoice = "loading" | "first" | "file" | "own";
const MODELS: [string, string][] = [["Single_KWW", "Single KWW (stretched)"], ["Maxwell", "Maxwell (exponential)"], ["Dual_KWW", "Dual KWW (two modes)"], [PRONY, "Two-Maxwell (Prony)"]];

const windowOf = (c: Curve, p?: Points) => {
  const times = (p?.time_s ?? []).filter((t, i): t is number => t !== null && t >= 0 && !c.excluded_rows.includes(p!.rows[i]));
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

function Details({f, name}: {f: Fit; name: string}) {
  const r = f.results, e = r.reliability;
  return <details><summary>Parameters of {name}</summary><table className="plain"><tbody>
    {e.covariance_parameter_names.map((n, i) => <tr key={n}><th scope="row">{n}</th><td>{fmt(r.parameters[i], 5)}</td><td>{e.local_standard_errors[i] == null ? "" : "± " + fmt(e.local_standard_errors[i], 2)}</td></tr>)}
    <tr><th scope="row">Plateau (MPa)</th><td>{fmt(e.plateau_mpa)}</td><td/></tr>
    <tr><th scope="row">First modulus in window (MPa)</th><td>{fmt(r.reference_modulus_mpa)}</td><td/></tr>
    <tr><th scope="row">Measured time to 1/e (s)</th><td>{fmt(r.raw_1e.tau_s)}</td><td/></tr>
    <tr><th scope="row">AICc</th><td>{fmt(r.aicc)}</td><td/></tr>
    <tr><th scope="row">Points used</th><td>{f.selection.count}</td><td/></tr></tbody></table>
    <p>± is one local standard error of the fit. {uncertaintyNote(e.uncertainty)}</p></details>;
}

/** One tick for a whole column. */
const All = ({label, on, set}: {label: string; on: boolean[]; set: (on: boolean) => void}) => <input type="checkbox" aria-label={label} title={label} checked={on.every(Boolean)}
  ref={e => { if (e) e.indeterminate = on.some(Boolean) && !on.every(Boolean); }} onChange={e => set(e.target.checked)}/>;

export default function FitStep({doc, setAnalysis, setFigure, go, fail, grids}: Step) {
  const a = doc.analysis, curves = ordered(a), names = seriesOf(a), look = useMemo(() => looks(doc), [doc]), called = temperatureNames(a);
  const [shownSeries, setShown] = useState(names.length > 1 ? "" : names[0] ?? ""), [selected, setSelected] = useState(""), [normal, setNormal] = useState(false), [log, setLog] = useState(true);
  const [points, setPoints] = useState<Record<string, Points | string>>({}), [busy, setBusy] = useState<{done: number; of: number} | null>(null), [errors, setErrors] = useState<Record<string, string>>({});
  const stop = useRef<AbortController | null>(null), wanted = useRef(new Set<string>());
  const key = (c: Curve) => JSON.stringify(c.pick), ready = curves.filter(c => c.confirmed), visible = curves.filter(c => !shownSeries || c.series.trim() === shownSeries);
  const current = curves.find(c => c.id === selected), [behind, setBehind] = useState(false), top = useRef<HTMLDivElement>(null);
  /** The curves on the plot. A chosen curve stands alone, so nothing done on the plot can reach another one. */
  const plotted = visible.filter(c => look.curves[c.id].visible), shown = !current ? plotted : behind ? [...plotted.filter(c => c !== current), current] : [current];
  /** Opens one curve, or all of them with "". A box for one curve must not turn into a box for all. */
  const choose = (id: string) => { if (!id) setDrag("zoom"); setSelected(id); };
  const showOnPlot = (ids: string[], on: boolean) => { const own = doc.figure.curves; setFigure({curves: {...own, ...Object.fromEntries(ids.map(id => [id, {...own?.[id], visible: on}]))}}); };
  useEffect(() => { for (const c of curves) if (readable(c) && !wanted.current.has(key(c))) {
    wanted.current.add(key(c));
    postJson<Points>("stress_relaxation/points", {source: doc.sources[c.pick.source], pick: c.pick}).then(p => setPoints(o => ({...o, [key(c)]: p})), e => { wanted.current.delete(key(c)); setPoints(o => ({...o, [key(c)]: e.message})); });
  } }, [a.curves]);
  useEffect(() => () => stop.current?.abort(), []);
  const [drag, setDrag] = useState<Drag>("zoom"), [pickZero, setPickZero] = useState(false);
  const pointsOf = (c: Curve) => { const p = points[key(c)]; return typeof p === "object" ? p : undefined; };
  /** Changes what is left out or where time starts, so that it can be undone. */
  const change = (patches: Record<string, Partial<Trim>>) => {
    setErrors(e => Object.fromEntries(Object.entries(e).filter(([id]) => !(id in patches))));
    history.remember();
    setAnalysis(x => ({...x, curves: x.curves.map(c => c.id in patches ? {...c, ...patches[c.id]} : c)}));
  };
  const edit = (ids: string[], patch: Partial<Trim>) => change(Object.fromEntries(ids.map(id => [id, patch])));
  const history = useHistory(() => trims(a.curves), to => {
    setErrors({});
    // An undo that changes another curve than the one on screen shows the curve that it changes.
    const now = new Map(trims(a.curves).map(t => [t.id, t])), moved = to.filter(t => now.has(t.id) && !same(t, now.get(t.id)));
    if (selected && moved.length && !moved.some(t => t.id === selected)) choose(moved.length === 1 ? moved[0].id : "");
    // Row numbers mean nothing after another column or row range was chosen, so such a curve stays as it is.
    setAnalysis(x => ({...x, curves: x.curves.map(c => { const t = to.find(o => o.id === c.id && same({...o.pick, time_zero: 0}, {...c.pick, time_zero: 0})); return t ? {...c, ...t} : c; })}));
  });
  const method = (patch: Partial<Method>) => { setErrors({}); setAnalysis(x => ({...x, method: {...x.method, ...patch}})); };
  const model = (m: string) => { setErrors({}); setAnalysis(x => chooseModel(x, m, multi(m) ? "" : "characteristic")); };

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
    for (const c of shown) {
      const p = pointsOf(c), f = a.fits[c.id], l = look.curves[c.id];
      if (!p) continue;
      const w = windowOf(c, p), used = p.rows.map((r, i) => p.time_s[i] !== null && p.modulus_mpa[i] !== null && !c.excluded_rows.includes(r) && p.time_s[i]! >= w.start && p.time_s[i]! <= w.end);
      const ref = normal ? p.modulus_mpa[used.indexOf(true)] ?? 1 : 1, faded = selected && selected !== c.id;
      const removed = new Set(c.excluded_rows);
      const part = (state: "used" | "outside" | "removed") => { const keep = state === "used", at = p.rows.flatMap((r, i) => used[i] === keep && removed.has(r) === (state === "removed") && p.time_s[i] !== null && p.modulus_mpa[i] !== null ? [i] : []);
        clickable.push({id: c.id, rows: at.map(i => p.rows[i])});
        data.push({type: "scatter", mode: "markers", name: l.label, legendrank: visible.indexOf(c) + 1, showlegend: keep, legendgroup: c.id, opacity: faded ? .25 : state === "outside" ? .45 : 1, x: at.map(i => p.time_s[i]!), y: at.map(i => p.modulus_mpa[i]! / ref),
          customdata: at.map(i => p.rows[i]), ...(faded ? {hoverinfo: "skip" as const} : {}), hovertemplate: faded ? undefined : `${l.label}<br>%{x:.4g} s, %{y:.4g}${normal ? "" : " MPa"}<br>File row %{customdata}${keep ? "" : state === "removed" ? ", removed" : ", outside the fit window"}<extra></extra>`,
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
  }, [a, points, normal, log, selected, behind, shownSeries, look]);
  const cp = current && pointsOf(current), w = current ? windowOf(current, cp) : null;
  const region = useMemo(() => w && w.start < w.end ? trimRegion(w.start, w.end, log) : {trimShapes: [], trimHandles: []}, [w?.start, w?.end, log]);
  // The handles of the fit window step aside while t₀ is picked, because one of them lies on the first point in use.
  const layout = useMemo(() => ({xaxis: {type: log ? "log" as const : "linear" as const, title: {text: "Time (s)"}, exponentformat: "power" as const}, uirevision: `${log}${shownSeries}${normal}${selected}${behind}`, shapes: (drag === "zoom" && !pickZero ? region.trimShapes : region.trimShapes.filter((_, i) => region.trimHandles[i] === null)) as any, showlegend: !selected && plotted.length <= 12, dragmode: drag === "zoom" ? "zoom" as const : "select" as const,
    yaxis: {title: {text: normal ? "Modulus / first modulus in window" : "Relaxation modulus (MPa)"}, rangemode: selected && !behind ? "normal" as const : "tozero" as const}}), [log, normal, region, shownSeries, selected, behind, drag, pickZero, plotted.length]);
  const gaps = cp && current ? cp.rows.filter((r, i) => (cp.time_s[i] === null || cp.modulus_mpa[i] === null || cp.modulus_mpa[i]! <= 0) && !current.excluded_rows.includes(r)) : [];
  const hidden = log ? shown.filter(c => pointsOf(c)?.time_s.some(t => t === 0)).length : 0;
  const boundary = (side: "start_s" | "end_s", v: number | null) => {
    if (!current || !cp || v === null) { if (current) edit([current.id], {[side]: v}); return; }
    // The boundary goes to the nearest measured time, so the number on screen is a time of the file.
    const times = cp.time_s.filter((t): t is number => t !== null), near = times.reduce((x, t) => Math.abs((log && t > 0 && v > 0 ? Math.log(t / v) : t - v)) < Math.abs((log && x > 0 && v > 0 ? Math.log(x / v) : x - v)) ? t : x, times[times.length - 1]);
    edit([current.id], {[side]: near});
  };
  useEffect(() => setPickZero(false), [selected]);
  /** To the next or previous curve of the table, past the end back to all curves. */
  const step = (by: number) => { const ids = ["", ...visible.map(c => c.id)]; choose(ids[(ids.indexOf(selected) + by + ids.length) % ids.length]); };
  const [rowText, setRowText] = useState("");
  useEffect(() => setRowText(showRows(current?.excluded_rows ?? [])), [selected, current?.excluded_rows]);
  const rows = parseRows(rowText), rowsBad = !rows || Boolean(current && rows.some(r => r < current.pick.first_row || r > current.pick.last_row));
  /** Time of a row as the file writes it. */
  const fileTime = (c: Curve, row: number) => intervalNumber(grids[c.pick.source]?.find(s => s.sheet === c.pick.sheet)?.cells[row - 1]?.[c.pick.time_column], c.pick.decimal_comma);
  const zeros = (c: Curve): Record<ZeroChoice, number | undefined> => {
    let first: number | null = null;
    for (let r = c.pick.first_row; r <= c.pick.last_row && first === null; r++) first = fileTime(c, r);
    return {loading: c.loading ?? undefined, first: first ?? undefined, file: undefined, own: c.pick.time_zero};
  };
  const zeroChoice = (c: Curve): ZeroChoice => { const z = zeros(c), now = c.pick.time_zero; return now === undefined ? "file" : now === z.loading ? "loading" : now === z.first ? "first" : "own"; };
  const setZero = (cs: Curve[], v: ZeroChoice) => change(Object.fromEntries(cs.map(c => [c.id, withZero(c, zeros(c)[v])])));
  const toggle = (curve: number, point: number) => {
    const hit = clickable[curve], row = hit?.rows[point];
    if (!hit) return;
    if (!selected) return choose(hit.id);
    if (hit.id !== selected) return;
    if (row && current && pickZero) { setPickZero(false); change({[current.id]: withZero(current, fileTime(current, row) ?? undefined)}); return; }
    if (row && current) edit([current.id], {excluded_rows: current.excluded_rows.includes(row) ? current.excluded_rows.filter(r => r !== row) : [...current.excluded_rows, row].sort((x, y) => x - y)});
  };
  const boxed = (points: {curve: number; point: number}[]) => { const out = boxRows(points, clickable, shown, selected, drag); if (Object.keys(out).length) change(out); };
  const m = a.method, any = curves.some(c => fitState(a, c) === "current"), unconfirmed = curves.length - ready.length, notReady = multi(m.model) && !m.component || m.plateau_mode === "Fixed" && m.fixed_plateau_mpa === null;
  const csv = (table: string, name: string) => post("stress_relaxation/export/" + table, light(doc)).then(async r => download(await r.blob(), name), fail);

  return <main className="split"><section>
    <header className="title"><div><h1>Fit the curves</h1><p>{current ? `${called[current.id]}, ${current.series}. Drag the dashed lines to set the fit window. Click a point to remove it or take it back. The other curves stay as they are.` : "Open one curve to set its fit window or to remove points from it alone."}</p></div></header>
    <div className="toolbar" ref={top}><div className="choice one" role="group" aria-label="Curve on the plot"><button aria-label="Previous curve" disabled={!visible.length} onClick={() => step(-1)}>‹</button>
      <select aria-label="Curve to work on" value={selected} onChange={e => choose(e.target.value)}><option value="">All curves</option>{visible.map(c => <option key={c.id} value={c.id}>{look.curves[c.id].label}</option>)}</select>
      <button aria-label="Next curve" disabled={!visible.length} onClick={() => step(1)}>›</button></div>
      {current && <><button onClick={() => choose("")}>Show all curves</button><Check label="Others in the background" checked={behind} onChange={setBehind}/></>}
      <Check label="Log time" checked={log} onChange={setLog}/><Check label="Normalized" checked={normal} onChange={setNormal}/>
      {hidden > 0 && <small>Points at time 0 are used in the fit but cannot be shown on a log axis.</small>}</div>
    <TrimTools drag={drag} setDrag={setDrag} history={history} one="the selected curve" all={`all ${plotted.length} curves on the plot`} selected={Boolean(current)} many={current ? 1 : plotted.length}/>
    {data.length ? <Chart data={data} layout={layout} label={`Stress relaxation of ${current ? look.curves[current.id].label : plotted.length + " curves"}. The values are in the table below.`} onPoint={toggle} onSelect={boxed}
      onShape={(i, x) => { const side = region.trimHandles[i]; if (side) boundary(side === "start" ? "start_s" : "end_s", x); }}/>
      : <p className="empty">{!curves.some(readable) ? <>Choose the units of time and modulus first. <button className="link" onClick={() => go("Data")}>Check the data</button></> : !shown.length ? "No curve is ticked for the plot." : "Reading the curves…"}</p>}
    <div className="scroll"><table><thead><tr><th>Temperature</th>{names.length > 1 && <th>Series</th>}<th className="n">τ (s)</th><th className="n">β</th><th className="n">R²</th><th>Fit</th>
        <th className="tick"><label><All label="Every curve on the plot" on={visible.map(c => look.curves[c.id].visible)} set={on => showOnPlot(visible.map(c => c.id), on)}/>On the plot</label></th>
        <th className="tick"><label><All label="Every curve in the kinetics" on={visible.map(c => c.in_kinetics)} set={on => setAnalysis(x => useInKinetics(x, visible.map(c => c.id), on))}/>In kinetics</label></th></tr></thead>
      <tbody>{visible.map(c => {
        const f = a.fits[c.id], state = fitState(a, c), problem = errors[c.id] ?? (typeof points[key(c)] === "string" ? points[key(c)] as string : "");
        return <tr key={c.id} className={c.id === selected ? "on" : ""}><td><button className="pickcurve" aria-pressed={c.id === selected} onClick={() => { choose(c.id === selected ? "" : c.id); top.current?.scrollIntoView({block: "nearest"}); }}>
          <i style={{background: look.curves[c.id].color}}/>{called[c.id]}</button>{c.excluded_rows.length > 0 && <small>{c.excluded_rows.length} point{c.excluded_rows.length > 1 ? "s" : ""} removed. <button className="link" aria-label={`Take back all points of ${called[c.id]}, ${c.series}`} onClick={() => edit([c.id], {excluded_rows: []})}>Take back</button></small>}</td>{names.length > 1 && <td>{c.series}</td>}
          <td className="n">{fmt(f?.results.tau_s)}</td><td className="n">{fmt(f?.results.beta, 3)}</td><td className="n">{f ? f.results.r2.toFixed(4) : "—"}</td>
          <td>{state === "current" ? <Chip kind="good">Current</Chip> : state === "stale" ? <Chip kind="warn">Stale, fit again</Chip> : <Chip kind="plain">{c.confirmed ? "Not fitted" : "Not confirmed"}</Chip>}
            {problem && <small className="doubt" role="alert">{problem}</small>}
            {f && <Remarks f={f}/>}</td>
          <td className="tick"><input type="checkbox" aria-label={`Plot ${look.curves[c.id].label}`} checked={look.curves[c.id].visible} onChange={e => showOnPlot([c.id], e.target.checked)}/></td>
          <td className="tick"><input type="checkbox" aria-label={`Kinetics with ${look.curves[c.id].label}`} checked={c.in_kinetics} onChange={e => setAnalysis(x => useInKinetics(x, [c.id], e.target.checked))}/>{!c.in_kinetics && <small>Left out</small>}</td></tr>;
      })}</tbody></table></div>
    <div className="next">{any && <><button onClick={() => csv("fits", "fit results.csv")}>Download results (CSV)</button><button onClick={() => csv("points", "curves and fits.csv")}>Download curves (CSV)</button></>}
      <button disabled={!curves.length || !curves.every(readable)} onClick={() => post("stress_relaxation/export/measured", {...light(doc), sources: doc.sources}).then(async r => download(await r.blob(), "measured data.csv"), fail)}>Download measured data (CSV)</button></div>
  </section><aside>
    {names.length > 1 && <Select label="Series shown" value={shownSeries} options={[["", "All series"], ...names.map((n): [string, string] => [n, n])]} onChange={v => { setShown(v); choose(""); }}/>}
    <Select label="Model" value={m.model} options={MODELS} onChange={model}/>
    {multi(m.model) && <Select label="Relaxation time to report" value={m.component} options={[["", "Choose…"], ["fast", "Fast mode"], ["slow", "Slow mode"]]} onChange={v => method({component: v})}/>}
    <Select label="Long-time plateau" value={m.plateau_mode} disabled={m.model === "Dual_KWW"} hint={m.model === "Dual_KWW" ? "Dual KWW has no plateau." : undefined}
      options={[["Zero", "Zero"], ["Fit", "Fitted"], ["Fixed", "Fixed value"]]} onChange={v => { setErrors({}); setAnalysis(x => choosePlateau(x, v)); }}/>
    {m.plateau_mode === "Fixed" && <Field label="Fixed plateau (MPa)">{id => <NumberInput id={id} min={0} value={m.fixed_plateau_mpa} onChange={v => method({fixed_plateau_mpa: v})}/>}</Field>}
    {busy ? <button className="primary" onClick={() => { stop.current?.abort(); }}>Stop ({busy.done} of {busy.of} fitted)</button>
      : <button className="primary" disabled={!ready.length || notReady} onClick={() => fitAll(todo.length ? todo : ready)}>{!todo.length && ready.length ? "All fits are current. Fit again" : todo.length === ready.length ? `Fit ${ready.length === 1 ? "this curve" : `all ${ready.length} curves`}` : `Fit ${todo.length} changed curve${todo.length > 1 ? "s" : ""}`}</button>}
    {unconfirmed > 0 && <p>{unconfirmed} curve{unconfirmed > 1 ? "s are" : " is"} not confirmed. <button className="link" onClick={() => go("Data")}>Check the data</button></p>}
    {!any && <button disabled={!curves.some(readable)} onClick={() => go("Figure")}>Figure of the measured data</button>}
    <button disabled={!any} onClick={() => go("Kinetics")}>Continue to kinetics</button>
    {current && <div className="panel"><h2>Time zero t₀, {called[current.id]}</h2>
      <Select label="Time counts from" value={zeroChoice(current)} onChange={v => setZero([current], v as ZeroChoice)}
        options={[...(current.loading != null ? [["loading", `Loading, ${current.loading} ${current.pick.time_unit} (suggested)`] as [string, string]] : []), ["first", `First point, ${zeros(current).first ?? "?"} ${current.pick.time_unit}`], ["file", "Zero of the file"], ...(zeroChoice(current) === "own" ? [["own", "Your own value"] as [string, string]] : [])]}/>
      <Field label={`t₀ in the file (${current.pick.time_unit})`} hint="Points before t₀ are not used. Empty means the zero of the file, with every point.">{id => <NumberInput id={id} placeholder="zero of the file" value={current.pick.time_zero ?? null} onChange={v => change({[current.id]: withZero(current, v ?? undefined)})}/>}</Field>
      <button aria-pressed={pickZero} onClick={() => setPickZero(!pickZero)}>{pickZero ? "Click the point that is t₀" : "Pick t₀ on the plot"}</button>
      {curves.some(c => c.id !== current.id && c.series.trim() === current.series.trim()) && <button onClick={() => {
        const v = zeroChoice(current), others = curves.filter(c => c.series.trim() === current.series.trim() && (v !== "loading" || c.loading != null));
        change(Object.fromEntries(others.map(c => [c.id, withZero(c, v === "own" ? current.pick.time_zero : zeros(c)[v])]))); }}>Use this choice for the series</button>}
    </div>}
    {current && cp && w && <div className="panel"><h2>Fit window, {called[current.id]}</h2>
      <div className="two"><Field label="Start (s)">{id => <NumberInput id={id} value={Number.isFinite(w.start) ? w.start : null} onChange={v => edit([current.id], {start_s: v})}/>}</Field>
        <Field label="End (s)">{id => <NumberInput id={id} value={Number.isFinite(w.end) ? w.end : null} onChange={v => edit([current.id], {end_s: v})}/>}</Field></div>
      <Field label="Removed rows" hint={rowsBad ? <span className="bad">Use file rows {current.pick.first_row} to {current.pick.last_row}, such as 12, 20-25.</span> : "Row numbers of the file, such as 12, 20-25."}>{id =>
        <input id={id} value={rowText} aria-invalid={rowsBad} onChange={e => setRowText(e.target.value)} onBlur={() => { if (!rowsBad && showRows(rows!) !== showRows(current.excluded_rows)) edit([current.id], {excluded_rows: rows!}); }}
          onKeyDown={e => { if (e.key === "Enter") e.currentTarget.blur(); }}/>}</Field>
      {gaps.length > 0 && <button onClick={() => edit([current.id], {excluded_rows: [...current.excluded_rows, ...gaps].sort((x, y) => x - y)})}>Remove {gaps.length} row{gaps.length > 1 ? "s" : ""} without a positive value</button>}
      <button disabled={current.start_s === null && current.end_s === null && !current.excluded_rows.length} onClick={() => edit([current.id], {start_s: null, end_s: null, excluded_rows: []})}>Use the whole curve</button>
      <button disabled={current.start_s === null && current.end_s === null} onClick={() => edit(curves.filter(c => c.series.trim() === current.series.trim()).map(c => c.id), {start_s: current.start_s, end_s: current.end_s})}>Use this time window for the series</button>
    </div>}
    {current && a.fits[current.id] && <Details f={a.fits[current.id]} name={called[current.id]}/>}
    <details><summary>Method and source files</summary><p>Fits, relaxation times and quality checks come from the VitriFit 2.1 engine. Times are converted to seconds and moduli to MPa. Nothing is smoothed or averaged.</p>
      <ul>{Object.entries(doc.sources).map(([sha, s]) => <li key={sha}>{s.name}<small>SHA-256 {sha.slice(0, 16)}…</small></li>)}</ul></details>
  </aside></main>;
}
