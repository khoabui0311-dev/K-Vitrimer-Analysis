import {useEffect, useMemo, useState} from "react";
import {columnLetter} from "../../../src/workbookModel.ts";
import {Axes, FigureFrame, Looks} from "../../FigureFrame.tsx";
import type {Step} from "../../method.ts";
import {AnalyseStep, ListInput, type Interval, type OptionProps, type Spec} from "../../thermal/AnalyseStep.tsx";
import {DataStep, type Cell} from "../../thermal/DataStep.tsx";
import {useViews} from "../../thermal/useViews.ts";
import {readable, stateOf, viewOf, type Span} from "../../thermal/model.ts";
import {Check, Field, NumberInput, Select, TextInput} from "../../ui.tsx";
import {parseRows, showRows} from "../../trim.tsx";
import {KINDS, MASS_UNITS, REFERENCE_UNITS, TIME_UNITS, absolute, figureSettings, main, make, marked, type Analysis, type Curve, type Figure, type Task} from "./model.ts";

type Props = Step<Analysis, Figure>;
const DTG_UNITS: string[] = [];
export const setDtgUnits = (units: string[]) => { DTG_UNITS.splice(0, DTG_UNITS.length, ...units); };
const cells: Cell<Curve>[] = [
  {title: "Atmosphere", view: (c, set) => c.gas_column !== null ? <small>Row by row from column {columnLetter(c.gas_column)}</small> : <TextInput aria-label={`Atmosphere of ${c.name}`} className={c.gas.trim() ? "" : "empty"} placeholder="such as Nitrogen" value={c.gas} onChange={v => set({gas: v.trim().slice(0, 80)})}/>},
  {title: "100 % is", view: (c, set) => { const mass = absolute(c.pick.columns.mass.unit); return <><select aria-label={`What 100 % is for ${c.name}`} className={c.reference ? "" : "empty"} value={c.reference} onChange={e => set({reference: e.target.value as "first"})}>
      <option value="" disabled>Choose…</option>{mass && <><option value="first">The first row</option><option value="row">Another row</option></>}<option value="mass">A mass I enter</option>{!mass && <option value="unknown">Initial mass not known</option>}</select>
    {c.reference === "row" && <NumberInput aria-label={`File row that is 100 % for ${c.name}`} placeholder="File row" min={c.pick.first_row} max={c.pick.last_row} value={c.reference_row} onChange={v => set({reference_row: v === null ? null : Math.round(v)})}/>}
    {c.reference === "mass" && <div className="pair"><NumberInput className="number" aria-label={`Mass that is 100 % for ${c.name}`} min={0} value={c.reference_mass} onChange={reference_mass => set({reference_mass})}/><select className="unit" aria-label={`Unit of the 100 % mass of ${c.name}`} value={c.reference_unit} onChange={e => set({reference_unit: e.target.value})}>{REFERENCE_UNITS.map(u => <option key={u}>{u}</option>)}</select></div>}
    {c.reference === "unknown" && <small>Results are in % only.</small>}{mass && <Check label="Show as %" checked={c.percent} onChange={percent => set({percent})}/>}</>; }},
];
const missing = (c: Curve) => [...(c.gas_column === null && !c.gas.trim() ? ["the atmosphere"] : []), ...(!c.reference || !absolute(c.pick.columns.mass.unit) && ["first", "row"].includes(c.reference) || absolute(c.pick.columns.mass.unit) && c.reference === "unknown" ? ["what 100 % is"] : []),
  ...(c.reference === "row" && c.reference_row === null ? ["the row of 100 %"] : []), ...(c.reference === "mass" && !c.reference_mass ? ["the mass of 100 %"] : []), ...(c.gas_column !== null && Object.values(c.pick.columns).some(v => v.at === c.gas_column) ? ["another atmosphere column"] : [])];
export const DataPage = (step: Props) => <DataStep step={step} next="Analyse" cells={cells} missing={missing} hint="DTG and time columns are optional. Open Rows to change them."
  columns={[{key: "t", title: "Temperature", units: ["°C", "K"]}, {key: "mass", title: "Mass", units: MASS_UNITS}]} optional={[{key: "dtg", title: "DTG", units: DTG_UNITS}, {key: "time", title: "Time", units: TIME_UNITS}]}
  extra={(c, rows, set) => <div><Check label="Atmosphere column" checked={c.gas_column !== null} onChange={on => { const used = Object.values(c.pick.columns).map(v => v.at), free = (rows[0] ?? []).findIndex((_, i) => !used.includes(i)); set({gas_column: on ? Math.max(0, free) : null, ...(on ? {gas: ""} : {})}); }}/>
    {c.gas_column !== null && <select aria-label={`Atmosphere column of ${c.name}`} value={c.gas_column} onChange={e => set({gas_column: Number(e.target.value)})}>{(rows[0] ?? []).map((_, i) => <option key={i} value={i}>{columnLetter(i)} · {(rows[Math.max(0, c.pick.first_row - 2)]?.[i] || rows[c.pick.first_row - 1]?.[i] || "").slice(0, 30)}</option>)}</select>}</div>}/>;

const COLORS = ["#2563eb", "#b45309", "#7c3a9e", "#408345", "#ae3c74", "#0f5c63"];
const intervals = (t: Task): Interval[] => [...(t.a ? [{key: "a", label: "Baseline before the loss", span: t.a, color: COLORS[0]}] : []),
  ...(t.b ? [{key: "b", label: t.method === "tangent" ? "Steep part of the loss" : "Interval of the DTG peak", span: t.b, color: COLORS[1]}] : []), ...t.windows.map((w, i) => ({key: `w${i}`, label: `Step ${i + 1}`, span: w, color: COLORS[i % COLORS.length]})), {key: "region", label: "Range used", span: t.region, color: "#51605d", quiet: true}];
function setInterval(t: Task, key: string, span: Span): Partial<Task> {
  const windows = key[0] === "w" ? t.windows.map((w, i) => `w${i}` === key ? span : w) : t.windows, next = {a: t.a, b: t.b, ...(key === "a" || key === "b" ? {[key]: span} : {})};
  const inner = [next.a, next.b, ...windows].filter((s): s is Span => Boolean(s)), base = key === "region" ? span : t.region;
  return {...next, windows, region: [Math.min(base[0], ...inner.map(s => s[0])), Math.max(base[1], ...inner.map(s => s[1]))]};
}
function Rows({task: t, curve: c, set}: {task: Task; curve: Curve; set: (p: Partial<Task>) => void}) {
  const [text, setText] = useState(showRows(t.excluded_rows)); useEffect(() => setText(showRows(t.excluded_rows)), [t.excluded_rows]);
  const rows = parseRows(text), bad = !rows || rows.some(r => r <= t.region[0] || r >= t.region[1]);
  return <Field label="Rows left out" hint={bad ? <span className="bad">Use file rows between {t.region[0]} and {t.region[1]}, such as 12, 20-25.</span> : "File rows, such as 12, 20-25. The file keeps them."}>{id => <input id={id} value={text} aria-invalid={bad} onChange={e => setText(e.target.value)} onKeyDown={e => { if (e.key === "Enter") e.currentTarget.blur(); }}
    onBlur={() => { if (!bad && showRows(rows!) !== showRows(t.excluded_rows)) set({excluded_rows: rows!}); }}/>}</Field>;
}
function Options({task: t, curve: c, set}: OptionProps<Curve, Task>) {
  const onset = t.method === "tangent" || t.method === "maxdtg", peak = t.method === "dtg" || t.method === "supplied" || t.method === "maxdtg";
  return <>{t.method === "mass" && <><ListInput label="Mass loss to look for (%)" hint="Temperature at each loss, such as 5, 10, 50." min={0.001} max={99.999} value={t.thresholds} onChange={thresholds => set({thresholds})}/>
      <ListInput label="Residue at (°C)" hint="Optional, such as 600, 800." min={-273} max={3000} value={t.residue_at_c} onChange={residue_at_c => set({residue_at_c})}/></>}
    {t.method === "steps" && <><div className="actions"><button onClick={() => { const last = Math.max(...t.windows.map(w => w[1]), t.region[0]), room = t.region[1] - last; set({windows: room > 8 ? [...t.windows, [last + 1, last + Math.floor(room / 2)]] : [...t.windows, [t.region[1] - 4, t.region[1]]]}); }}>Add a step</button>
      {t.windows.length > 1 && <button onClick={() => set({windows: t.windows.slice(0, -1)})}>Remove the last step</button>}</div></>}
    {t.method === "supplied" && <Select label="A mass loss is written as" value={t.sign} options={[["", "Choose…"], ["signed", "Negative values"], ["loss_positive", "Positive values"]]} onChange={v => set({sign: v as "signed"})}/>}
    {t.method === "dtg" && <><Select label="Derivative over" value={t.derivative} options={[["temperature", "Temperature"], ["time", "Time"]]} onChange={v => set({derivative: v as "time", ...(v === "time" ? {smoothing_c: null} : {})})} hint={t.derivative === "time" && !c.pick.columns.time ? "Choose the time column on the Data page first." : undefined}/>
      {t.derivative === "temperature" && <Check label="Smooth the curve first" checked={t.smoothing_c !== null} onChange={on => set({smoothing_c: on ? 5 : null, ...(on ? {} : {excluded_rows: []})})}/>}
      {t.smoothing_c !== null && <Field label="Smoothing window (°C)" hint="Local quadratic fit. The mass curve stays as measured.">{id => <NumberInput id={id} min={.01} max={50} value={t.smoothing_c} onChange={x => x && set({smoothing_c: x})}/>}</Field>}</>}
    {(t.method === "mass" || t.method === "steps" || t.method === "dtg" && t.smoothing_c !== null) && <Rows task={t} curve={c} set={set}/>}
    {peak && c.pick.columns.time && <Check label="Time at the peak" checked={t.clock} onChange={clock => set({clock})}/>}
    {onset && <Check label="Accept an onset inside the baseline interval (rule of older versions)" checked={t.legacy_bounds} onChange={legacy_bounds => set({legacy_bounds})}/>}</>;
}
const spec: Spec<Curve, Task> = {kinds: KINDS.map(k => k.key === "supplied" ? {...k, offer: c => Boolean(c.pick.columns.dtg)} : k), make, intervals, setInterval, options: Options, main,
  note: (_, v) => (v.gases?.length ?? 0) > 1 ? <p className="notes">The atmosphere changes: {v.gases!.map(g => `${g.gas || "not stated"} from file row ${g.first}`).join(", ")}. An analysis needs an interval under one atmosphere.</p> : null,
  about: "Mass losses are read from the measured curve between neighbouring rows. DTG is the three-point slope of the measured mass, or of a local quadratic fit when you smooth. Calculations come from the VitriFit 2.1 engine, in °C and mg or %."};
export const AnalysePage = (step: Props) => <AnalyseStep step={step as Step<any, any>} spec={spec}/>;

export function FigurePage(step: Props) {
  const failed = useViews(step as Step<any, any>);
  const {doc, fonts, setFigure, go} = step, f = useMemo(() => figureSettings(doc, fonts), [doc, fonts]), a = doc.analysis, list = a.curves.filter(c => viewOf(a, c));
  const rate = a.tasks.some(t => ["dtg", "supplied", "maxdtg"].includes(t.method) && stateOf(a, t) === "current"), own = doc.figure.dtg_axis;
  const missing = !list.length ? <>{Object.values(failed)[0] ?? (a.curves.some(readable) ? "Reading the curves…" : "Choose the units first.")} <button className="link" onClick={() => go("Data")}>Check the data</button></> : f.plot !== "mass" && !rate ? <>There is no current DTG. <button className="link" onClick={() => go("Analyse")}>Add a DTG</button></> : null;
  return <FigureFrame step={step} settings={f} title={f.plot === "both" ? "TGA and DTG" : f.plot === "dtg" ? "DTG" : "TGA"} missing={missing} plot={<Select label="Plot" value={f.plot} options={[["mass", "Mass"], ["dtg", "DTG"], ["both", "Mass and DTG"]]} onChange={v => setFigure({plot: v as "both"})}/>}>
    <details open><summary>Curves</summary><Select label="Mark on the curves" value={f.marks} options={[["none", "Nothing"], ...KINDS.filter(k => k.key === f.marks || marked(a).includes(k.key)).map((k): [string, string] => [k.key, k.name])]} onChange={v => setFigure({marks: v as "none"})}/><Check label="Write the value in the legend" checked={f.show_values} onChange={show_values => setFigure({show_values})}/>
      <Axes step={step} name="axes" value={f.axes}/>{f.plot !== "mass" && <fieldset><legend>DTG axis</legend><Field label="Title">{id => <TextInput id={id} value={f.dtg_axis.title} onChange={title => setFigure({dtg_axis: {...f.dtg_axis, ...own, title}})}/>}</Field>
        <div className="two"><Field label="From">{id => <NumberInput id={id} placeholder="auto" value={f.dtg_axis.min} onChange={min => setFigure({dtg_axis: {...f.dtg_axis, min}})}/>}</Field><Field label="To">{id => <NumberInput id={id} placeholder="auto" value={f.dtg_axis.max} onChange={max => setFigure({dtg_axis: {...f.dtg_axis, max}})}/>}</Field></div></fieldset>}
      <Looks step={step} name="curves" ids={list.map(c => c.id)} value={f.curves}/></details></FigureFrame>;
}
