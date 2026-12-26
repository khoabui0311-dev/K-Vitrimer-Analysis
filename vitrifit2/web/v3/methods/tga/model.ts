/** TGA analysis: mass curves, the analyses on them and the look of the figure. */
import {MARKERS, SERIES_COLORS, axisText, baseStyle, fmt, ramp, type AxisText, type Doc, type Look, type Style} from "../../common.ts";
import {legendFor, metricOf, proposed, spanOf, stateOf, viewOf, type Analysis as Base, type CurveBase, type Metric, type Result, type Scan, type Span, type TaskBase, type View} from "../../thermal/model.ts";

export const MASS_UNITS = ["mg", "g", "µg", "%", "1"], REFERENCE_UNITS = ["mg", "g", "µg"], TIME_UNITS = ["s", "min", "h"];
export const absolute = (unit: string) => REFERENCE_UNITS.includes(unit);
export type Curve = CurveBase & {gas: string; gas_column: number | null; reference: "" | "first" | "row" | "mass" | "unknown"; reference_row: number | null; reference_mass: number | null; reference_unit: string; percent: boolean};
export type Method = "mass" | "steps" | "dtg" | "supplied" | "tangent" | "maxdtg";
export type Task = TaskBase & {method: Method; a: Span | null; b: Span | null; windows: Span[]; thresholds: number[]; residue_at_c: number[]; picked_row: number | null; excluded_rows: number[]; derivative: "temperature" | "time"; smoothing_c: number | null; sign: "" | "signed" | "loss_positive"; clock: boolean; tolerance: number; legacy_bounds: boolean};
export type Analysis = Base<Curve, Task>;
export type Figure = Style & {plot: "mass" | "dtg" | "both"; marks: Method | "none"; show_values: boolean; axes: {x: AxisText; y: AxisText}; dtg_axis: AxisText; curves: Record<string, Partial<Look>>};
export const KINDS: {key: Method; name: string}[] = [{key: "mass", name: "Mass loss and residue"}, {key: "tangent", name: "Onset, two lines"}, {key: "maxdtg", name: "Onset at the DTG peak"}, {key: "dtg", name: "DTG"}, {key: "supplied", name: "DTG of the instrument"}, {key: "steps", name: "Mass-loss steps"}];
export const newAnalysis = (): Analysis => ({curves: [], tasks: [], results: {}, views: {}});

/** The row where half of the mass loss of the scan has happened. A place to start from, never a result. */
function half(v: View, span: Span) {
  const y = v.curves[0].y, at = (r: number) => y[r - v.first_row], first = at(span[0]), last = at(span[1]);
  if (first !== null && last !== null) for (let r = span[0]; r <= span[1]; r++) { const m = at(r); if (m !== null && m <= (first + last) / 2) return r; }
  return Math.floor((span[0] + span[1]) / 2);
}
export function make(method: string, c: Curve, v: View, scan: Scan): Omit<Task, "id" | "curve"> {
  const span = spanOf(v, scan), size = span[1] - span[0], mid = half(v, span), near = (part: number): Span => { const n = Math.max(3, Math.floor(size * part)); return [Math.max(span[0], mid - n), Math.min(span[1], mid + n)]; };
  const onset = method === "tangent" || method === "maxdtg", b = onset ? near(method === "tangent" ? .03 : .15) : null, a = b ? [span[0], Math.max(span[0] + 3, Math.min(proposed(span).start[1], b[0] - 1))] as Span : null;
  return {method: method as Method, region: span, a, b, windows: method === "steps" ? [near(.2)] : [], thresholds: [5, 10, 50], residue_at_c: [], picked_row: null, excluded_rows: [], derivative: "temperature", smoothing_c: null, sign: "", clock: false, tolerance: 1e-9, legacy_bounds: false};
}
export function main(t: Task, r: Result): Metric[] {
  const all = r.report.metrics, start = (...names: string[]) => all.filter(m => names.some(n => m.name.startsWith(n)));
  return t.method === "mass" ? [...all.filter(m => /^T\d/.test(m.name)), ...start("Residual mass", "Residue")] : t.method === "steps" ? all.filter(m => / \/ reference$/.test(m.name) && !/^(Sum|Total)/.test(m.name)) : t.method === "dtg" || t.method === "supplied" ? start("DTG peak", "Maximum loss rate") : start("Extrapolated onset");
}
export function summary(a: Analysis) {
  for (const [method, name] of [["mass", "T5%"], ["tangent", "Extrapolated onset"], ["maxdtg", "Extrapolated onset"], ["dtg", "DTG peak"], ["supplied", "DTG peak"]]) {
    const t = a.tasks.find(t => t.method === method && stateOf(a, t) === "current"), m = t && metricOf(a.results[t.id], name);
    if (m) return `${name} ${fmt(m.value)} ${m.unit}`; }
  return `${a.curves.length} curve${a.curves.length === 1 ? "" : "s"}`;
}
/** Kinds with a current result, in the order of the buttons. */
export const marked = (a: Analysis) => KINDS.map(k => k.key).filter(k => a.tasks.some(t => t.method === k && stateOf(a, t) === "current"));
export function figureSettings(doc: Doc<Analysis, Figure>, fonts: string[]) {
  const f = doc.figure, a = doc.analysis, list = a.curves.filter(c => viewOf(a, c)), plot = f.plot ?? "mass";
  return {...baseStyle(f, fonts), legend: f.legend ?? (plot === "both" ? "below" : legendFor(list.map(c => f.curves?.[c.id]?.label ?? c.name), f.show_values ?? true)), plot, marks: f.marks ?? marked(a)[0] ?? "none", show_values: f.show_values ?? true, axes: {x: axisText("Temperature", f.axes?.x), y: axisText("Mass", f.axes?.y)}, dtg_axis: axisText("DTG", f.dtg_axis),
    curves: Object.fromEntries(list.map((c, i) => [c.id, {color: list.length > SERIES_COLORS.length ? ramp(i / (list.length - 1)) : SERIES_COLORS[i], marker: MARKERS[i % MARKERS.length], label: c.name, visible: true, ...f.curves?.[c.id]} as Look]))};
}
