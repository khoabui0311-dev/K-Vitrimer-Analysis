import {useMemo} from "react";
import {Axes, FigureFrame, Looks} from "../../FigureFrame.tsx";
import type {Step} from "../../method.ts";
import {AnalyseStep, type Interval, type OptionProps, type Spec} from "../../thermal/AnalyseStep.tsx";
import {DataStep, type Cell} from "../../thermal/DataStep.tsx";
import {useViews} from "../../thermal/useViews.ts";
import {proposed, readable, viewOf, type Span} from "../../thermal/model.ts";
import {Check, Field, NumberInput, Select} from "../../ui.tsx";
import {HEAT_UNITS, KINDS, MASS_UNITS, RATE_UNITS, figureSettings, main, make, total, traces, type Analysis, type Curve, type Figure, type Task} from "./model.ts";

type Props = Step<Analysis, Figure>;
const cells: Cell<Curve>[] = [
  {title: "Endothermic", view: (c, set) => <select aria-label={`Endothermic direction of ${c.name}`} className={c.sign ? "" : "empty"} value={c.sign} onChange={e => set({sign: e.target.value as "endo-up"})}><option value="" disabled>Direction?</option><option value="endo-up">Up</option><option value="endo-down">Down (exo up)</option></select>},
  {title: "Sample mass and scan rate", view: (c, set) => <><div className="pair"><NumberInput className="number" aria-label={`Sample mass of ${c.name}`} min={0} placeholder="optional" value={c.mass} onChange={mass => set({mass, ...(mass === null ? {per_gram: false} : {})})}/>
    <select className="unit" aria-label={`Mass unit of ${c.name}`} value={c.mass_unit} onChange={e => set({mass_unit: e.target.value})}>{MASS_UNITS.map(u => <option key={u}>{u}</option>)}</select></div>
    {total(c.pick.columns.heat.unit) && c.mass !== null && <Check label="Show per gram" checked={c.per_gram} onChange={per_gram => set({per_gram})}/>}
    <div className="pair"><NumberInput className="number" aria-label={`Scan rate of ${c.name}`} min={0} placeholder="optional" value={c.rate} onChange={rate => set({rate})}/>
    <select className="unit" aria-label={`Scan rate unit of ${c.name}`} value={c.rate_unit} onChange={e => set({rate_unit: e.target.value})}>{RATE_UNITS.map(u => <option key={u}>{u}</option>)}</select></div></>},
];
export const DataPage = (step: Props) => <DataStep step={step} next="Analyse" cells={cells} columns={[{key: "t", title: "Temperature", units: ["°C", "K"]}, {key: "heat", title: "Heat flow", units: HEAT_UNITS}]}
  missing={c => c.sign ? [] : ["the endothermic direction"]} hint="Mass and scan rate are needed only for ΔCp and ΔH."/>;

const COLORS = {region: "#51605d", a: "#2563eb", b: "#b45309", c: "#7c3a9e"};
const intervals = (t: Task): Interval[] => t.method === "cycles" ? [] : t.method === "step" ? [...(t.a ? [{key: "a", label: "Baseline before the step", span: t.a, color: COLORS.a}] : []),
  ...(t.b ? [{key: "b", label: "Baseline after the step", span: t.b, color: COLORS.b}] : []), ...(t.c ? [{key: "c", label: "Tangent in the step", span: t.c, color: COLORS.c}] : []), {key: "region", label: "Range used", span: t.region, color: COLORS.region, quiet: true}] : [{key: "region", label: "From the start to the end of the peak", span: t.region, color: COLORS.a}];
/** The range grows with an interval that leaves it, and an interval stays inside a range that is made smaller. */
function setInterval(t: Task, key: string, span: Span): Partial<Task> {
  if (key !== "region") return {[key]: span, region: [Math.min(t.region[0], span[0]), Math.max(t.region[1], span[1])]};
  const inner = [t.a, t.b, t.c].filter((s): s is Span => Boolean(s));
  return {region: [Math.min(span[0], ...inner.map(s => s[0])), Math.max(span[1], ...inner.map(s => s[1]))]};
}
function Options({task: t, curve: c, view: v, set}: OptionProps<Curve, Task>) {
  if (t.method === "cycles") return <><p>Names the scans in the order in which they were measured.</p>{v.passes.map((p, i) => { const on = t.passes.some(s => s[0] === p.first); return <Check key={i} label={p.label ?? `Pass ${i + 1}`} checked={on}
      onChange={() => set({passes: on ? t.passes.filter(s => s[0] !== p.first) : [...t.passes, [p.first, p.last] as Span].sort((x, y) => x[0] - y[0])})}/>; })}
    <Check label="These passes match the instrument program" checked={t.passes_confirmed} onChange={passes_confirmed => set({passes_confirmed})}/></>;
  const step = t.method === "step", mass = total(c.pick.columns.heat.unit) && c.mass === null;
  return <>{!step && <p>The baseline is the straight line between both ends.</p>}
    {step && <><Check label="Onset and endset from the steepest point" checked={t.inflection_c !== null} onChange={on => set({inflection_c: on ? 1 : null})}/>
      {t.inflection_c !== null && <Field label="Smoothing window (°C)" hint="Used only to find the steepest point.">{id => <NumberInput id={id} min={.01} max={10} value={t.inflection_c} onChange={x => x && set({inflection_c: x})}/>}</Field>}
      <Check label="Onset and endset from a tangent I set" checked={t.c !== null} onChange={on => set({c: on ? proposed(t.a && t.b ? t.a[0] < t.b[0] ? [t.a[1], t.b[0]] : [t.b[1], t.a[0]] : t.region).middle : null})}/></>}
    <Check label={step ? "ΔCp" : "ΔH of the peak"} checked={t.energy} onChange={energy => set({energy, ...(energy && t.rate === null ? {rate: c.rate, rate_unit: c.rate_unit} : {})})}/>
    {t.energy && <><div className="two"><Field label="Constant scan rate">{id => <NumberInput id={id} min={0} value={t.rate} onChange={rate => set({rate})}/>}</Field><Select label="Unit" value={t.rate_unit} options={RATE_UNITS.map(u => [u, u])} onChange={rate_unit => set({rate_unit})}/></div>
      {mass && <p>Enter the sample mass on the Data page.</p>}</>}</>;
}
const spec: Spec<Curve, Task> = {kinds: KINDS.map(k => k.key === "cycles" ? {...k, offer: (_, v) => v.passes.length > 1} : k), make, intervals, setInterval, options: Options, main,
  note: (c, v, setCurve, range) => { const n = v.scans.reduce((s, x) => s + (x.repeats ?? []).filter(r => r > range[0] && r <= range[1]).length, 0); return n || c.advancing_only ? <p className="notes ask"><span>{c.advancing_only ? "Rows where the temperature repeats or turns back are left out of the calculation. The file keeps them."
    : `The temperature repeats or turns back in ${n.toLocaleString("en-US")} rows, as in an export with rounded values. The calculation needs a temperature that moves on in every row.`}</span><button onClick={() => setCurve({advancing_only: !c.advancing_only})}>{c.advancing_only ? "Use every row" : "Leave these rows out"}</button></p> : null; },
  about: "The glass transition is the half step between two baselines. Peaks are measured against the straight line between the ends of the interval. Calculations come from the VitriFit 2.1 engine, in °C and W/g or mW. Nothing is smoothed except the slope for the steepest point."};
export const AnalysePage = (step: Props) => <AnalyseStep step={step as Step<any, any>} spec={spec}/>;

export function FigurePage(step: Props) {
  const failed = useViews(step as Step<any, any>);
  const {doc, fonts, setFigure, go} = step, f = useMemo(() => figureSettings(doc, fonts), [doc, fonts]), a = doc.analysis, list = traces(a);
  return <FigureFrame step={step} settings={f} title="DSC" missing={!a.curves.some(c => viewOf(a, c)) ? <>{Object.values(failed)[0] ?? (a.curves.some(readable) ? "Reading the curves…" : "Choose the units first.")} <button className="link" onClick={() => go("Data")}>Check the data</button></> : null}>
    <details open><summary>Curves</summary><Check label="Show baselines and points" checked={f.show_constructions} onChange={show_constructions => setFigure({show_constructions})}/><Check label="Write the values in the legend" checked={f.show_values} onChange={show_values => setFigure({show_values})}/>
      <Field label="Shift between curves" hint="In the unit of the heat flow. The caption notes say it.">{id => <NumberInput id={id} value={f.offset} onChange={x => setFigure({offset: x ?? 0})}/>}</Field>
      <Axes step={step} name="axes" value={f.axes}/><Looks step={step} name="curves" ids={list.map(t => t.id)} value={f.curves}/></details></FigureFrame>;
}
