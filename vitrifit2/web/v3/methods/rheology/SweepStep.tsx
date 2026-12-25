import {useEffect, useMemo, useRef, useState} from "react";
import type {Data} from "plotly.js";
import {trimRegion} from "../../../src/trimRegion.ts";
import {fmt, same} from "../../common.ts";
import {download, light, post, postJson} from "../../files.ts";
import {Chart, Check, Chip, Field, NumberInput, Select, TextInput} from "../../ui.tsx";
import type {Step as Frame} from "../../method.ts";
import {parseRows, showRows} from "../stress_relaxation/FitStep.tsx";
import "./rheology.css";
import {PLOTS, STATUS, UNITS, checkRequest, currentCheck, currentResult, factor, fileRow, kindName, kindsOf, looks, ordered, resultState, sweepRequest, temperatureText,
  type Analysis, type Conditions, type FigureSettings, type Kind, type LvrCheck, type Plot, type Result, type Screening, type Sweep} from "./model.ts";

type Step = Frame<Analysis, FigureSettings>;
type Points = {rows: number[]; x: (number | null)[]; storage: (number | null)[]; loss: (number | null)[]};
/** What the researcher leaves out of a sweep and the reference. The source file keeps every point. */
type Trim = Pick<Sweep, "id" | "pick" | "excluded_rows" | "reference">;
const trims = (sweeps: Sweep[]): Trim[] => sweeps.map(({id, pick, excluded_rows, reference}) => ({id, pick, excluded_rows, reference}));
type Drag = "zoom" | "remove" | "back";
const FLAGS = ["Noise floor", "Instrument limit", "Slippage", "Damage", "Drift", "Nonmonotonic response"];
const percent = (v: number) => +(v * 100).toPrecision(12);

export default function SweepStep({doc, setAnalysis, setFigure, go, fail}: Step) {
  const a = doc.analysis, kinds = kindsOf(a), look = useMemo(() => looks(doc), [doc]);
  const [wantedKind, setKind] = useState<Kind>(kinds[0]), kind = kinds.includes(wantedKind) ? wantedKind : kinds[0], sweeps = ordered(a, kind), first = sweeps[0]?.pick;
  const [selected, setSelected] = useState(""), [view, setView] = useState<Plot>("moduli"), [units, setUnits] = useState<Record<string, string>>({});
  const xUnit = units[kind] ?? (first?.x_unit || UNITS[kind ?? "frequency"][0]), modulus = units.modulus ?? (first?.modulus_unit || "Pa");
  const [points, setPoints] = useState<Record<string, Points>>({}), [errors, setErrors] = useState<Record<string, string>>({});
  const current = sweeps.find(s => s.id === selected), change = (f: (s: Sweep) => Sweep) => setAnalysis(x => ({...x, sweeps: x.sweeps.map(f)}));
  const edit = (id: string, patch: Partial<Sweep>) => change(s => s.id === id ? {...s, ...patch} : s);

  const [drag, setDrag] = useState<Drag>("zoom"), [past, setPast] = useState<Trim[][]>([]), [future, setFuture] = useState<Trim[][]>([]);
  /** Changes removed points or a reference, so that it can be undone. */
  const trim = (patches: Record<string, Partial<Trim>>) => { setPast(p => [...p.slice(-99), trims(a.sweeps)]); setFuture([]); change(s => s.id in patches ? {...s, ...patches[s.id]} : s); };
  const step = (from: Trim[][], setFrom: typeof setPast, setTo: typeof setPast) => {
    const to = from[from.length - 1];
    if (!to) return;
    setFrom(from.slice(0, -1)); setTo(t => [...t, trims(a.sweeps)]);
    // Row numbers mean nothing after another column or row range was chosen, so such a sweep stays as it is.
    change(s => { const t = to.find(o => o.id === s.id && same(o.pick, s.pick)); return t ? {...s, ...t} : s; });
  };
  const undo = () => step(past, setPast, setFuture), redo = () => step(future, setFuture, setPast), keys = useRef({undo, redo});
  keys.current = {undo, redo};
  useEffect(() => { const k = (e: KeyboardEvent) => {
    const key = e.key.toLowerCase();
    if (!(e.ctrlKey || e.metaKey) || key !== "z" && key !== "y" || (e.target as HTMLElement).matches?.("input:not([type=checkbox]), textarea, select")) return;
    e.preventDefault(); if (key === "y" || e.shiftKey) keys.current.redo(); else keys.current.undo();
  }; window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, []);

  // The results follow the settings on this screen. A saved one with the same request is kept as it is.
  const asked = useRef<Record<string, string>>({}), key = (s: Sweep) => JSON.stringify([s.kind, s.pick]);
  useEffect(() => { for (const s of a.sweeps) if (s.confirmed) {
    const source = doc.sources[s.pick.source], shown = "points " + key(s), request = JSON.stringify(sweepRequest(s, a.screening));
    const failed = (e: any) => setErrors(o => ({...o, [s.id]: e.message}));
    if (!asked.current[shown]) {
      asked.current[shown] = "1";
      postJson<Points>("rheology/points", {source, kind: s.kind, pick: s.pick}).then(p => setPoints(o => ({...o, [key(s)]: p})), e => { delete asked.current[shown]; failed(e); });
    }
    if (resultState(a, s) === "current") delete asked.current[s.id];
    else if (asked.current[s.id] !== request) {
      asked.current[s.id] = request;
      // An answer to settings that changed meanwhile is dropped; the newer request brings its own.
      const mine = () => asked.current[s.id] === request;
      postJson<Result>("rheology/analyse", {source, sweep: s, screening: a.screening}).then(r => { if (!mine()) return;
        setErrors(({[s.id]: _, ...rest}) => rest); setAnalysis(x => x.sweeps.some(o => o.id === s.id) ? {...x, results: {...x.results, [s.id]: r}} : x); }, e => { if (mine()) failed(e); });
    }
    const pair = s.lvr_sweep ? checkRequest(a, s) : null, check = "check " + s.id;
    if (pair && !currentCheck(a, s) && asked.current[check] !== JSON.stringify(pair)) {
      asked.current[check] = JSON.stringify(pair);
      postJson<LvrCheck>("rheology/lvr", {analysis: a, sweep: s.id, sources: doc.sources}).then(r => setAnalysis(x => x.sweeps.some(o => o.id === s.id) ? {...x, checks: {...x.checks, [s.id]: r}} : x), fail);
    } else if (!pair || currentCheck(a, s)) delete asked.current[check];
  } }, [a]);

  const reference = useMemo(() => {
    const p = current && points[key(current)], r = current && currentResult(a, current), rows = current?.kind === "frequency" || !current ? [] : current.reference ? [current.reference] : r?.results.plateau_source_rows?.length
      ? [[fileRow(current, r.results.plateau_source_rows.reduce((x, y) => Math.min(x, y))), fileRow(current, r.results.plateau_source_rows.reduce((x, y) => Math.max(x, y)))]] : [];
    if (!p || !rows.length) return null;
    const x = p.x.filter((v, i): v is number => v !== null && p.rows[i] >= rows[0][0] && p.rows[i] <= rows[0][1] && !current!.excluded_rows.includes(p.rows[i])).map(v => v * factor(current!.pick.x_unit, xUnit));
    return x.length ? {rows: rows[0] as [number, number], from: x.reduce((m, v) => Math.min(m, v)), to: x.reduce((m, v) => Math.max(m, v))} : null;
  }, [a, points, selected, xUnit]);
  const {data, clickable, lines} = useMemo(() => {
    const data: Data[] = [], clickable: {id: string; rows: number[]}[] = [], lines: any[] = [];
    for (const s of sweeps) {
      const l = look[s.id], p = points[key(s)], r = currentResult(a, s)?.results, faded = selected && selected !== s.id ? .25 : 1, symbol = l.marker === "triangle" ? "triangle-up" : l.marker, fx = factor(s.pick.x_unit, xUnit);
      const draw = (name: string, rows: number[], x: (number | null)[], y: (number | null)[], open: boolean, more: object, unit: string) => { clickable.push({id: s.id, rows});
        data.push({type: "scatter", mode: "lines+markers", name: `${l.label}, ${name}`, x, y, customdata: rows, opacity: faded, connectgaps: false, hovertemplate: `${l.label.replace(/</g, "&lt;")}<br>%{x:.4g} ${xUnit}, ${name} %{y:.4g} ${unit}<br>File row %{customdata}<extra></extra>`,
          line: {color: l.color, width: 1.5, dash: open ? "dash" : "solid"}, marker: {color: l.color, size: 7, symbol: (symbol + (open ? "-open" : "")) as any}, ...more} as Data); };
      if (view === "moduli" && p) for (const [name, values, open] of [["G′", p.storage, false], ["G″", p.loss, true]] as const) {
        const x = p.x.map(v => v === null ? null : v * fx), y = values.map(v => v === null ? null : v * factor(open ? s.pick.loss_unit : s.pick.modulus_unit, modulus)), out = p.rows.map(n => s.excluded_rows.includes(n));
        draw(name, p.rows, x, y.map((v, i) => out[i] ? null : v), open, {}, modulus);
        if (out.some(Boolean)) draw(name + " removed", p.rows, x, y.map((v, i) => out[i] ? v : null), open, {mode: "markers", showlegend: false, marker: {color: "#7b8a86", size: 7, symbol: "x-thin-open"}}, modulus);
      } else if (view !== "moduli" && r) {
        const [signal, name, unit, scale] = view === "tan" ? ["tan_delta", "tan δ", "", 1] as const : view === "viscosity" ? ["complex_viscosity_pa_s", "|η*|", "Pa·s", 1] as const : ["complex_modulus_pa", "|G*|", modulus, factor("Pa", modulus)] as const;
        draw(name, r.source_rows.map(n => fileRow(s, n)), r.x.map(v => v * factor(r.x_unit, xUnit)), (r[signal] ?? []).map(v => v * scale), false, {}, unit);
      }
      const at = [...(r?.crossover_angular_frequency_rad_s ?? []), ...(r?.first_departure_amplitude != null ? [r.first_departure_amplitude] : [])];
      if (r) for (const v of at) { const x = v * factor(r.x_unit, xUnit); lines.push({type: "line", xref: "x", yref: "paper", x0: x, x1: x, y0: 0, y1: 1, opacity: faded, editable: false, layer: "below", line: {color: l.color, width: 1.5, dash: "dot"}}); }
    }
    return {data, clickable, lines};
  }, [a, points, view, selected, xUnit, modulus, kind, look]);
  const region = useMemo(() => reference && reference.from < reference.to ? trimRegion(reference.from, reference.to, true) : {trimShapes: [], trimHandles: []}, [reference?.from, reference?.to]);
  const layout = useMemo(() => ({uirevision: `${kind}${view}${xUnit}${modulus}`, shapes: [...region.trimShapes, ...lines] as any, dragmode: drag === "zoom" ? "zoom" as const : "select" as const,
    xaxis: {type: "log" as const, exponentformat: "power" as const, title: {text: `${{frequency: xUnit === "Hz" ? "Frequency" : "Angular frequency", strain: "Strain amplitude", stress: "Stress amplitude"}[kind]} (${xUnit})`}},
    yaxis: {type: view === "tan" ? "linear" as const : "log" as const, exponentformat: "power" as const, title: {text: {moduli: `G′ and G″ (${modulus})`, moduli_tan: "", complex: `|G*| (${modulus})`, tan: "tan δ", viscosity: "|η*| (Pa·s)"}[view]}}}), [kind, view, xUnit, modulus, region, lines, drag]);
  /** The boundary goes to a measured point, and the reference is stored in rows of the file. */
  const boundary = (side: "start" | "end", x: number) => {
    const p = current && points[key(current)];
    if (!p || !reference || !(x > 0)) return;
    const at = p.rows.flatMap((row, i) => p.x[i] !== null && p.x[i]! > 0 && !current.excluded_rows.includes(row) ? [{row, x: p.x[i]! * factor(current.pick.x_unit, xUnit)}] : []);
    const near = at.reduce((m, q) => Math.abs(Math.log(q.x / x)) < Math.abs(Math.log(m.x / x)) ? q : m).x, [low, high] = [side === "start" ? near : reference.from, side === "end" ? near : reference.to].sort((m, n) => m - n);
    const rows = at.filter(q => q.x >= low && q.x <= high).map(q => q.row);
    trim({[current.id]: {reference: [rows.reduce((m, n) => Math.min(m, n)), rows.reduce((m, n) => Math.max(m, n))]}});
  };
  const toggle = (curve: number, point: number) => {
    const hit = clickable[curve], row = hit?.rows[point];
    if (!hit) return;
    if (hit.id !== selected) return setSelected(hit.id);
    if (row && current) trim({[current.id]: {excluded_rows: current.excluded_rows.includes(row) ? current.excluded_rows.filter(r => r !== row) : [...current.excluded_rows, row].sort((x, y) => x - y)}});
  };
  /** Rows inside the box: of the selected sweep, or of every sweep shown when none is selected. */
  const boxed = (points: {curve: number; point: number}[]) => {
    const rows: Record<string, Set<number>> = {}, patches: Record<string, Partial<Trim>> = {};
    for (const {curve, point} of points) { const hit = clickable[curve], row = hit?.rows[point]; if (row !== undefined && (!selected || hit.id === selected)) (rows[hit.id] ??= new Set()).add(row); }
    for (const s of sweeps) if (rows[s.id]) {
      const excluded_rows = drag === "remove" ? [...new Set([...s.excluded_rows, ...rows[s.id]])].sort((x, y) => x - y) : s.excluded_rows.filter(r => !rows[s.id].has(r));
      if (excluded_rows.length !== s.excluded_rows.length) patches[s.id] = {excluded_rows};
    }
    if (Object.keys(patches).length) trim(patches);
  };
  const [rowText, setRowText] = useState("");
  useEffect(() => setRowText(showRows(current?.excluded_rows ?? [])), [selected, current?.excluded_rows]);
  const rows = parseRows(rowText), rowsBad = !rows || Boolean(current && rows.some(r => r < current.pick.first_row || r > current.pick.last_row));
  const cp = current && points[key(current)], gaps = cp && current ? cp.rows.filter((r, i) => !(cp.x[i]! > 0 && cp.storage[i]! > 0 && cp.loss[i] !== null && cp.loss[i]! >= 0) && !current.excluded_rows.includes(r)) : [];
  const condition = (patch: Partial<Conditions>) => current && edit(current.id, {conditions: {...current.conditions, ...patch}});
  const screening = (patch: Partial<Screening>) => setAnalysis(x => ({...x, screening: {...x.screening, ...patch}}));
  const frequency = kind === "frequency", any = sweeps.some(s => currentResult(a, s)), unconfirmed = a.sweeps.filter(s => !s.confirmed).length, amplitude = a.sweeps.filter(s => s.kind !== "frequency");
  const caveats = [...new Set(sweeps.flatMap(s => { const r = currentResult(a, s)?.results; return r && r.status !== "indeterminate" ? [r.warning] : []; }))];
  const csv = (table: string, name: string) => post("rheology/export/" + table, light(doc)).then(async r => download(await r.blob(), name), fail);
  const check = current && currentCheck(a, current), result = current && currentResult(a, current), c = current?.conditions, trend = result?.results.reference_trend;
  const text = (label: string, k: "specimen" | "geometry" | "state") => <Field label={label}>{id => <TextInput id={id} value={c![k]} placeholder="unknown" onChange={v => condition({[k]: v.slice(0, 120)})}/>}</Field>;

  return <main className="split"><section>
    <header className="title"><div><h1>{frequency ? "Frequency sweeps" : kindName(kind) + "s"}</h1><p>{!current ? "Select a sweep in the table to remove points or enter its conditions." : frequency ? `${look[current.id].label}. Click a point to remove it or take it back.`
      : `${look[current.id].label}. Drag the dashed lines to set the reference plateau. Click a point to remove it or take it back.`}</p></div></header>
    <div className="toolbar"><label>Show <select aria-label="Signal shown" className="rheo-pick" value={view} onChange={e => { setView(e.target.value as Plot); if (e.target.value !== "moduli" && drag === "back") setDrag("zoom"); }}>{PLOTS.filter(([p]) => p !== "moduli_tan" && (p !== "viscosity" || frequency)).map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></label>
      <label>{frequency ? "Frequency" : "Amplitude"} <select aria-label="Unit of the X axis" className="rheo-pick" value={xUnit} onChange={e => setUnits({...units, [kind]: e.target.value})}>{UNITS[kind].map(u => <option key={u}>{u}</option>)}</select></label>
      <label>Modulus <select aria-label="Unit of the modulus" className="rheo-pick" value={modulus} onChange={e => setUnits({...units, modulus: e.target.value})}>{UNITS.stress.map(u => <option key={u}>{u}</option>)}</select></label></div>
    <div className="toolbar tools"><div className="choice" role="group" aria-label="Dragging on the plot">{([["zoom", "Zoom"], ["remove", "Remove points"], ["back", "Take points back"]] as const).map(([v, t]) =>
      <button key={v} aria-pressed={drag === v} disabled={v === "back" && view !== "moduli"} onClick={() => setDrag(v)}>{t}</button>)}</div>
      <button disabled={!past.length} onClick={undo}>Undo</button><button disabled={!future.length} onClick={redo}>Redo</button>
      <small>{drag === "zoom" ? "Drag to zoom, double-click to see everything." : `Drag a box over the points to ${drag === "remove" ? "remove them from" : "take them back into"} ${current ? "the selected sweep" : "the sweeps shown"}. The source file keeps every point.`}</small></div>
    {data.length ? <Chart data={data} layout={layout} label={`${kindName(kind)} of ${sweeps.length} data sets. The results are in the table below.`} onPoint={toggle} onSelect={boxed} onShape={(i, x) => { const side = region.trimHandles[i]; if (side) boundary(side, x); }}/>
      : <p className="empty">{sweeps.some(s => s.confirmed) ? "Reading the sweeps…" : "Confirm the data first."}</p>}
    <div className="scroll"><table><thead><tr><th>Sweep</th>{frequency ? <><th className="n">G′ = G″ at ({xUnit})</th><th>Crossover</th></> : <><th className="n">Reference G′ ({modulus})</th><th className="n">Last in range ({xUnit})</th><th className="n">First departure ({xUnit})</th></>}<th>Status</th></tr></thead>
      <tbody>{sweeps.map(s => {
        const state = resultState(a, s), f = a.results[s.id], r = f?.results, shown = (v?: number | null) => fmt(v == null || !r ? null : v * factor(r.x_unit, xUnit)), evidence = f?.unit_evidence.status;
        const old = state === "stale" ? <Chip kind="warn">Stale</Chip> : null;
        return <tr key={s.id} className={s.id === selected ? "on" : ""}><td><button className="pickcurve" aria-pressed={s.id === selected} onClick={() => setSelected(s.id === selected ? "" : s.id)}><i style={{background: look[s.id].color}}/>{look[s.id].label}</button>{s.excluded_rows.length > 0 && <small>{s.excluded_rows.length} point{s.excluded_rows.length > 1 ? "s" : ""} removed. <button className="link" aria-label={`Take back all points of ${look[s.id].label}`} onClick={() => trim({[s.id]: {excluded_rows: []}})}>Take back</button></small>}</td>
          {frequency ? <><td className="n">{r?.crossovers?.map((x, i) => <div key={i}>{shown(x.angular_frequency_rad_s)}</div>)}{!r?.crossovers?.length && "—"}</td>
            <td>{r?.crossovers?.map((x, i) => <div key={i}>{x.kind === "observed" ? "Measured in" : "Between"} row{x.source_rows.length > 1 ? "s" : ""} {x.source_rows.map(n => fileRow(s, n)).join(" and ")}</div>)}{r && !r.crossovers?.length && "None in the measured range"}</td></>
            : <><td className="n">{fmt(r?.plateau_modulus_pa == null ? null : r.plateau_modulus_pa * factor("Pa", modulus))}</td><td className="n">{shown(r?.highest_measured_in_range_amplitude)}</td><td className="n">{shown(r?.first_departure_amplitude)}</td></>}
          <td>{old ?? (state === "none" ? <Chip kind="plain">{!s.confirmed ? "Not confirmed" : errors[s.id] ? "No result" : "Calculating"}</Chip> : <Chip kind={r.status === "indeterminate" ? "warn" : "good"}>{frequency ? "Current" : STATUS[r.status!] ?? r.status}</Chip>)}
            {state !== "current" && errors[s.id] && <small className="doubt" role="alert">{errors[s.id]}</small>}
            {state === "current" && r.status === "indeterminate" && <small className="doubt">{r.warning}</small>}
            {state === "current" && (r.masked_brackets?.length ?? 0) > 0 && <small className="doubt">Nothing is interpolated across the removed rows.</small>}
            {state === "current" && evidence !== "stated" && evidence !== "declared" && <small className="doubt">{f.unit_evidence.message}</small>}</td></tr>;
      })}</tbody></table></div>
    {caveats.map(t => <p key={t}>{t}</p>)}
    {current && frequency && check && <><h2>Linear range of {look[current.id].label}</h2><p>{check.rows.filter(r => r.status === "verified_oscillatory_lvr").length} of {check.rows.length} frequencies are verified. {check.warning}</p>
      <div className="scroll rheo-check"><table><thead><tr><th className="n">File row</th><th className="n">Frequency ({xUnit})</th><th>Linear range</th><th>Reason</th></tr></thead><tbody>{check.rows.map(r => <tr key={r.source_row}><td className="n">{fileRow(current, r.source_row)}</td><td className="n">{fmt(r.frequency_hz * factor("Hz", xUnit))}</td>
        <td><Chip kind={r.status === "verified_oscillatory_lvr" ? "good" : r.status === "outside_measured_lvr" ? "warn" : "plain"}>{STATUS[r.status] ?? r.status}</Chip></td><td>{r.reason}</td></tr>)}</tbody></table></div></>}
    {any && <div className="next"><button onClick={() => csv("results", "rheology results.csv")}>Download results (CSV)</button><button onClick={() => csv("points", "rheology curves.csv")}>Download curves (CSV)</button>
      {a.sweeps.some(s => currentCheck(a, s)) && <button onClick={() => csv("checks", "linear range.csv")}>Download linear range (CSV)</button>}</div>}
  </section><aside>
    {kinds.length > 1 && <Select label="Sweeps shown" value={kind} options={kinds.map(k => [k, kindName(k) + "s"])} onChange={v => { setKind(v as Kind); setSelected(""); if (v !== "frequency" && view === "viscosity") setView("moduli"); }}/>}
    {!frequency && <><Field label="Departure from the reference (%)" hint="The linear range ends where G′ leaves the reference by more than this.">{id => <NumberInput id={id} value={percent(a.screening.departure_fraction)} min={.01} max={99} onChange={v => v && screening({departure_fraction: v / 100})}/>}</Field>
      <Field label="Largest scatter of the reference (%)" hint="Coefficient of variation of G′ in the reference plateau.">{id => <NumberInput id={id} value={percent(a.screening.max_plateau_cv)} min={.01} max={99} onChange={v => v && screening({max_plateau_cv: v / 100})}/>}</Field>
      <Check label="Slope of the reference plateau" checked={a.screening.reference_trend} onChange={v => screening({reference_trend: v})}/></>}
    <button className="primary" disabled={!any} onClick={() => { setFigure({sweep: kind, plot: view, axes: undefined}); go("Figure"); }}>Make a figure</button>
    {unconfirmed > 0 && <p>{unconfirmed} sweep{unconfirmed > 1 ? "s are" : " is"} not confirmed. <button className="link" onClick={() => go("Data")}>Check the data</button></p>}
    {current && c && <div className="panel"><h2>{look[current.id].label}</h2>
      {!frequency && <><p>Reference plateau: {reference ? `rows ${reference.rows[0]} to ${reference.rows[1]}` : "none"}{current.reference ? "" : ", the five lowest amplitudes"}.{trend && ` Slope ${fmt(trend.parameters.slope)} ± ${fmt(trend.parameters.slope_se, 2)} ${trend.slope_unit}. ${trend.warnings.join(" ")}`}</p>
        <button disabled={!current.reference} onClick={() => trim({[current.id]: {reference: null}})}>Use the five lowest amplitudes</button></>}
      <Field label="Removed rows" hint={rowsBad ? <span className="bad">Use file rows {current.pick.first_row} to {current.pick.last_row}, such as 12, 20-25.</span> : "Row numbers of the file, such as 12, 20-25."}>{id =>
        <input id={id} value={rowText} aria-invalid={rowsBad} onChange={e => setRowText(e.target.value)} onBlur={() => { if (!rowsBad && showRows(rows!) !== showRows(current.excluded_rows)) trim({[current.id]: {excluded_rows: rows!}}); }} onKeyDown={e => { if (e.key === "Enter") e.currentTarget.blur(); }}/>}</Field>
      {gaps.length > 0 && <button onClick={() => trim({[current.id]: {excluded_rows: [...current.excluded_rows, ...gaps].sort((x, y) => x - y)}})}>Remove {gaps.length} row{gaps.length > 1 ? "s" : ""} without a usable value</button>}
      {frequency ? <Field label="Strain amplitude (%)">{id => <NumberInput id={id} placeholder="unknown" min={1e-9} value={c.strain_percent} onChange={v => condition({strain_percent: v})}/>}</Field>
        : <div className="two"><Field label="Test frequency">{id => <NumberInput id={id} placeholder="unknown" min={1e-9} value={c.frequency} onChange={v => condition({frequency: v})}/>}</Field>
          <Select label="Unit" value={c.frequency_unit} options={UNITS.frequency.map(u => [u, u])} onChange={v => condition({frequency_unit: v as "Hz"})}/></div>}
      {frequency && amplitude.length > 0 && <Select label="Check the linear range against" value={current.lvr_sweep} options={[["", "No check"], ...amplitude.map((s): [string, string] => [s.id, `${kindName(s.kind)}, ${look[s.id].label}`])]} onChange={v => edit(current.id, {lvr_sweep: v})}
        hint="Both sweeps need the same temperature, frequency, specimen, geometry and state."/>}
      <details open={Boolean(current.lvr_sweep)}><summary>Specimen and geometry</summary>{text("Specimen", "specimen")}{text("Geometry", "geometry")}{text("Material state", "state")}
        {a.sweeps.length > 1 && <button disabled={!c.specimen && !c.geometry && !c.state} onClick={() => change(s => ({...s, conditions: {...s.conditions, specimen: c.specimen, geometry: c.geometry, state: c.state}}))}>Use these for all sweeps</button>}</details>
      {!frequency && <details open={current.flags.length > 0}><summary>Problems seen in the data</summary>{FLAGS.map(f => <Check key={f} label={f} checked={current.flags.includes(f)} onChange={on => edit(current.id, {flags: on ? [...current.flags, f] : current.flags.filter(x => x !== f)})}/>)}
        <p>A marked problem makes the linear range indeterminate.</p></details>}
      {result && <small>{temperatureText(current) || "Temperature unknown"}. {result.results.source_rows.length} points used. {result.unit_evidence.message}</small>}
    </div>}
    <details><summary>Method and source files</summary><p>Crossovers, viscosity and the linear range come from the rheology engine of VitriFit 2.1 (RHEO-01, not independently reviewed yet). A crossover is interpolated on the log frequency between two measured points and never extrapolated.</p>
      <ul>{Object.entries(doc.sources).map(([sha, s]) => <li key={sha}>{s.name}<small>SHA-256 {sha.slice(0, 16)}…</small></li>)}</ul></details>
  </aside></main>;
}
