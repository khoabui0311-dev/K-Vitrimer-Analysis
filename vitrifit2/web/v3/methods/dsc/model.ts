/** DSC analysis: curves of heat flow, the analyses on them and the look of the figure. */
import {MARKERS, SERIES_COLORS, axisText, baseStyle, fmt, type AxisText, type Doc, type Look, type Style} from "../../common.ts";
import {legendFor, stateOf, viewOf, metricOf, rowNear, temperatureAt, proposed, spanOf, longest, type Analysis as Base, type CurveBase, type Metric, type Result, type Scan, type Span, type TaskBase, type View} from "../../thermal/model.ts";

export const HEAT_UNITS = ["W/g", "mW/mg", "mW/g", "W/kg", "mW", "W"], RATE_UNITS = ["°C/min", "K/min", "°C/s", "K/s"], MASS_UNITS = ["mg", "g", "µg"];
export const total = (unit: string) => unit === "W" || unit === "mW";
export type Curve = CurveBase & {sign: "" | "endo-up" | "endo-down"; mass: number | null; mass_unit: string; per_gram: boolean; advancing_only: boolean; rate: number | null; rate_unit: string; min_span_c: number; reversal_c: number};
export type Method = "step" | "melting" | "crystallization" | "cold_crystallization" | "cycles";
export type Task = TaskBase & {method: Method; direction: "heating" | "cooling"; a: Span | null; b: Span | null; c: Span | null; inflection_c: number | null; energy: boolean; rate: number | null; rate_unit: string; baseline: boolean; passes: Span[]; passes_confirmed: boolean};
export type Analysis = Base<Curve, Task>;
export type Figure = Style & {plot?: string; offset: number; show_constructions: boolean; show_values: boolean; axes: {x: AxisText; y: AxisText}; curves: Record<string, Partial<Look>>};
export const KINDS: {key: Method; name: string}[] = [{key: "step", name: "Glass transition"}, {key: "melting", name: "Melting"}, {key: "crystallization", name: "Crystallization"}, {key: "cold_crystallization", name: "Cold crystallization"}, {key: "cycles", name: "Heating and cooling passes"}];
export const newAnalysis = (): Analysis => ({curves: [], tasks: [], results: {}, views: {}});

/** Rows around the largest departure from the straight line through the ends of the scan. A place to start from, never a result. */
function around(v: View, span: Span, sign: 1 | -1 | 0): Span {
  const y = v.curves[0].y, at = (r: number) => y[r - v.first_row], t = (r: number) => temperatureAt(v, r), t0 = t(span[0]), t1 = t(span[1]), y0 = at(span[0]), y1 = at(span[1]);
  if (t0 === null || t1 === null || y0 === null || y1 === null || t0 === t1) return proposed(span).middle;
  let best = span[0], most = -Infinity; const n = Math.max(3, Math.floor((span[1] - span[0]) * .08));
  for (let r = span[0] + n; r <= span[1] - n; r++) { const q = at(r), x = t(r); if (q === null || x === null) continue;
    const d = q - y0 - (y1 - y0) * (x - t0) / (t1 - t0), score = sign ? d * sign : Math.abs(d); if (score > most) { most = score; best = r; } }
  return [best - n, best + n];
}
export function make(method: string, c: Curve, v: View, scan: Scan): Omit<Task, "id" | "curve"> {
  const span = spanOf(v, scan), w = proposed(span), endo = c.sign === "endo-up" ? 1 : c.sign === "endo-down" ? -1 : 0, step = method === "step", peak = !step && method !== "cycles";
  const energy = c.rate !== null && method !== "cycles" && (!total(c.pick.columns.heat.unit) || c.mass !== null) && c.sign !== "";
  return {method: method as Method, direction: scan.direction === "cooling" ? "cooling" : "heating", region: peak ? around(v, span, (method === "melting" ? endo : -endo) as 0) : method === "cycles" ? [v.first_row, v.first_row + v.t.length - 1] : span,
    a: step ? w.start : null, b: step ? w.end : null, c: null, inflection_c: null, energy, rate: c.rate, rate_unit: c.rate_unit, baseline: peak, passes: method === "cycles" ? v.passes.slice(0, 6).map(p => [p.first, p.last]) : [], passes_confirmed: false};
}
export function main(t: Task, r: Result): Metric[] {
  const names = {step: ["Tg midpoint", "Onset", "Endset", "Apparent ΔCp"], melting: ["Melting peak", "Window ΔH"], crystallization: ["Crystallization peak", "Window ΔH"], cold_crystallization: ["Cold crystallization peak", "Window ΔH"], cycles: []}[t.method];
  return names.flatMap(n => metricOf(r, n) ?? []);
}
export function summary(a: Analysis) {
  const t = a.tasks.find(t => t.method === "step" && stateOf(a, t) === "current") ?? a.tasks.find(t => t.method !== "cycles" && stateOf(a, t) === "current"), m = t && main(t, a.results[t.id])[0];
  return m ? `${m.name} ${fmt(m.value)} ${m.unit}` : `${a.curves.length} curve${a.curves.length === 1 ? "" : "s"}`;
}
/** Traces of the figure: every pass of every curve, or the whole curve, as `passes` in the service. */
export const traces = (a: Analysis) => a.curves.flatMap(c => { const v = viewOf(a, c); return !v ? [] : (v.passes.length ? v.passes : [{first: v.first_row, last: v.first_row + v.t.length - 1, direction: "", label: ""} as Scan]).map((p, i, all) => ({id: `${c.id}:${i}`, label: all.length > 1 && p.label ? `${c.name}, ${p.label.toLowerCase()}` : c.name, pass: p})); });
export function figureSettings(doc: Doc<Analysis, Figure>, fonts: string[]) {
  const f = doc.figure, all = traces(doc.analysis), analysed = new Set(all.filter(t => doc.analysis.tasks.some(k => k.curve === t.id.split(":")[0] && k.region[0] >= t.pass.first && k.region[1] <= t.pass.last)).map(t => t.id));
  // Endothermic direction in the title, because a DSC curve cannot be read without it.
  const signs = new Set(doc.analysis.curves.map(c => c.sign)), endo = signs.size === 1 ? {"endo-up": "Heat flow, endo up", "endo-down": "Heat flow, exo up", "": "Heat flow"}[[...signs][0]] : "Heat flow";
  return {...baseStyle(f, fonts), legend: f.legend ?? legendFor(all.filter(t => f.curves?.[t.id]?.visible ?? (!analysed.size || analysed.has(t.id))).map(t => f.curves?.[t.id]?.label ?? t.label), f.show_values ?? true), offset: f.offset ?? 0, show_constructions: f.show_constructions ?? true, show_values: f.show_values ?? true, axes: {x: axisText("Temperature", f.axes?.x), y: axisText(endo, f.axes?.y)},
    curves: Object.fromEntries([...all.filter(t => analysed.has(t.id)), ...all.filter(t => !analysed.has(t.id))].map((t, i) => [t.id, {color: SERIES_COLORS[i % SERIES_COLORS.length], marker: MARKERS[i % MARKERS.length], label: t.label, visible: !analysed.size || analysed.has(t.id), ...f.curves?.[t.id]} as Look]))};
}
