/** An LCE actuation analysis and what follows from it. Pure functions, no React and no request.
 *
 * The request functions mirror cycles.py, blocking.py and stability.py in vitrifit3/methods/actuation: a result is current while its own
 * request equals the one that the settings on screen give now. */
import {MARKERS, SERIES_COLORS, axisText, baseStyle, fmt, ramp, same, type AxisText, type Doc, type Look, type State, type Style} from "../../common.ts";

export type SheetRows = {sheet: string | null; first_row: number; last_row: number};
export type Pick = {source: string; sheets: SheetRows[]; time_column: number; temperature_column: number; length_column: number;
  time_unit: string; temperature_unit: string; length_unit: string; decimal_comma: boolean};
export type Cycle = {number: number; start: number; hot: number; end: number; included: boolean; reason: string;
  force_n: number | null; cold_area_mm2: number | null; stress_mpa: number | null};
export type LoadMode = "none" | "constant_force_cold_area" | "constant_nominal_stress_cold_area";
export type Measurement = {id: string; name: string; specimen: string; pick: Pick; cold_c: number | null; hot_c: number | null; cycles: Cycle[];
  load: {mode: LoadMode; confirmed: boolean}; evidence: string; doubts: string[]; confirmed: boolean};
export type ForcePick = {source: string; sheet: string | null; first_row: number; last_row: number; temperature_column: number; force_column: number;
  temperature_unit: string; force_unit: string; decimal_comma: boolean};
export type Blocking = {id: string; name: string; specimen: string; pick: ForcePick; width_mm: number | null; thickness_mm: number | null;
  evidence: string; doubts: string[]; confirmed: boolean};
export type Points = {trace_digest: string; rows: number[]; time_s: number[]; temperature_c: number[]; length_mm: number[];
  sheets: {sheet: string; first_index: number; last_index: number}[]; blank_rows?: number};
export type End = {index: number; source_row: number; source_sheet?: string; time_s: number; temperature_c: number; length_mm: number};
export type Work = {force_n: number | null; stress_mpa: number | null; heating_work_mj: number | null; heating_density_kj_m3: number | null;
  cooling_density_kj_m3: number | null; net_density_kj_m3: number | null};
export type CycleResult = {number: number; start: number; hot: number; end: number; included: boolean; cold_start: End; hot_endpoint: End; cold_end: End;
  cold_reference_contraction_pct: number; hot_reference_amplitude_pct: number; cold_end_drift_pct: number; retention_pct: number | null; work: Work};
export type Result = {request: unknown; engine: string; points: Points; cycles: CycleResult[]; warnings: string[]; digest: string;
  summary: {included_count: number; mean_cold_reference_contraction_pct: number}};
export type ForcePoint = {source_row: number; temperature_c: number; force_n: number};
export type BlockingResult = {request: unknown; points: {rows: number[]; temperature_c: number[]; force_n: number[]}; start: ForcePoint; peak: ForcePoint;
  area_mm2: number; blocking_force_n: number; blocking_stress_mpa: number; warnings: string[]; digest: string};
export type Entry = {measurement: string; cycle: number; hold_value: number | null; included: boolean; reason: string};
export type StabilitySettings = {exposure_kind: "incremental" | "cumulative"; exposure_unit: "s" | "min" | "h"; entries: Entry[]; confirmed: boolean};
export type StabilityEntry = {position: number; measurement: string; source_cycle_number: number; cumulative_hold_h: number; included: boolean;
  cold_reference_contraction_pct: number; retention_pct: number | null; cold_start_length_change_pct: number};
export type Stability = {request: unknown; specimen: string; warnings: string[]; entries: StabilityEntry[]};
export type Analysis = {measurements: Measurement[]; results: Record<string, Result>; blocking: Blocking[]; blocking_results: Record<string, BlockingResult>;
  stability_settings: StabilitySettings; stability: Stability | null};

export const FORCE = "constant_force_cold_area", STRESS = "constant_nominal_stress_cold_area";
export const TIME_UNITS = ["s", "min", "h"], TEMPERATURE_UNITS = ["°C", "K"], LENGTH_UNITS = ["mm", "cm", "µm"], FORCE_UNITS = ["N", "mN"];
export const newAnalysis = (): Analysis => ({measurements: [], results: {}, blocking: [], blocking_results: {}, stability: null,
  stability_settings: {exposure_kind: "incremental", exposure_unit: "min", entries: [], confirmed: false}});
export const newCycle = (c: {number: number; start: number; hot: number; end: number}): Cycle =>
  ({number: c.number, start: c.start, hot: c.hot, end: c.end, included: true, reason: "", force_n: null, cold_area_mm2: null, stress_mpa: null});

function loadOf(m: Measurement, c: Cycle) {
  const values = m.load.mode === FORCE ? {force_n: c.force_n, cold_area_mm2: c.cold_area_mm2} : m.load.mode === STRESS ? {stress_mpa: c.stress_mpa} : null;
  return !values || !m.load.confirmed || !c.included || Object.values(values).includes(null) ? {mode: "none"} : {mode: m.load.mode, confirmed: true, ...values};
}
export const cycleRequest = (m: Measurement) => ({pick: m.pick, cycles: m.cycles.map(c =>
  ({number: c.number, start: c.start, hot: c.hot, end: c.end, included: c.included, reason: c.reason, load: loadOf(m, c)}))});
export const blockingRequest = (b: Blocking) => ({pick: b.pick, width_mm: b.width_mm, thickness_mm: b.thickness_mm});
const state = (r: {request: unknown} | undefined, wanted: unknown): State => !r ? "none" : same(r.request, wanted) ? "current" : "stale";
export const cycleState = (a: Analysis, m: Measurement) => state(a.results[m.id], cycleRequest(m));
export const blockingState = (a: Analysis, b: Blocking) => state(a.blocking_results[b.id], blockingRequest(b));
/** Null while something is missing. */
export function stabilityRequest(a: Analysis) {
  const s = a.stability_settings, of = (e: Entry) => a.measurements.find(m => m.id === e.measurement);
  if (s.entries.length < 2 || !s.confirmed || s.entries.some(e => { const m = of(e); return e.hold_value === null || !m || cycleState(a, m) !== "current"; })) return null;
  return {exposure_kind: s.exposure_kind, exposure_unit: s.exposure_unit,
    entries: s.entries.map(e => ({...e, specimen: of(e)!.specimen.trim(), digest: a.results[e.measurement].digest}))};
}
export const stabilityCurrent = (a: Analysis) => { const wanted = stabilityRequest(a); return Boolean(a.stability && wanted) && same(a.stability!.request, wanted); };

/** Whether the measured points can be read. The specimen, its size and the confirmation matter only for a result. */
export const readable = ({pick: p}: Measurement) => Boolean(p.time_unit && p.temperature_unit && p.length_unit) && new Set([p.time_column, p.temperature_column, p.length_column]).size === 3;
export const readableForce = ({pick: p}: Blocking) => Boolean(p.temperature_unit && p.force_unit) && p.temperature_column !== p.force_column;
/** What still has to be entered before the data can be confirmed. */
export function missing(m: Measurement): string[] {
  const p = m.pick, out = [];
  if (!p.time_unit) out.push("time unit");
  if (!p.temperature_unit) out.push("temperature unit");
  if (!p.length_unit) out.push("length unit");
  if (new Set([p.time_column, p.temperature_column, p.length_column]).size < 3) out.push("three different columns");
  if (!m.specimen.trim()) out.push("specimen name");
  return out;
}
export function missingForce(b: Blocking): string[] {
  const out = [];
  if (!b.pick.temperature_unit) out.push("temperature unit");
  if (!b.pick.force_unit) out.push("force unit");
  if (b.pick.temperature_column === b.pick.force_column) out.push("two different columns");
  if (b.width_mm === null) out.push("width");
  if (b.thickness_mm === null) out.push("thickness");
  if (!b.specimen.trim()) out.push("specimen name");
  return out;
}
/** Runs by their specimen name. The run name is added when one specimen has several. */
export function names(a: Analysis): Record<string, string> {
  const label = (all: {id: string; name: string; specimen: string}[]) => all.map(m =>
    [m.id, all.filter(o => o.specimen.trim() === m.specimen.trim()).length > 1 ? `${m.specimen.trim()}, ${m.name}` : m.specimen.trim() || m.name]);
  return Object.fromEntries([...label(a.measurements), ...label(a.blocking)]);
}

// ------------------------------------------------------------------ look
export type Plot = "raw" | "raw_force" | "curves" | "cycles" | "both" | "work" | "blocking" | "stability";
type AxisPair = {x: AxisText; y: AxisText};
export type FigureSettings = Style & {plot: Plot; curve_value: "contraction" | "length"; show_points: boolean; cycle_value: string; stability_value: string;
  blocking_value: "stress" | "force"; time_unit: string; raw_axes: AxisPair; raw_temperature_axis: AxisText; raw_force_axes: AxisPair; curve_axes: AxisPair; cycle_axes: AxisPair; work_axes: AxisPair; blocking_axes: AxisPair; stability_axes: AxisPair;
  curves: Record<string, Partial<Look>>; series: Record<string, Partial<Look>>};
export type Actuation = Doc<Analysis, FigureSettings>;
export const CYCLE_VALUES: [string, string][] = [["cold_reference_contraction_pct", "Contraction"], ["retention_pct", "Contraction kept"],
  ["cold_end_drift_pct", "Length change after the cycle"], ["hot_reference_amplitude_pct", "Actuation strain, hot length"]];
export const STABILITY_VALUES: [string, string][] = [["retention_pct", "Contraction kept"], ["cold_reference_contraction_pct", "Contraction"],
  ["cold_start_length_change_pct", "Change of the cold length"]];

/** With one run the colour goes from the first to the last cycle. With several runs it tells the run. First and last cycle are shown until the researcher chooses. */
export function looks(doc: Actuation): {curves: Record<string, Look>; series: Record<string, Look>} {
  const {analysis: a, figure} = doc, label = names(a), several = a.measurements.length > 1, curves: Record<string, Look> = {};
  const series = Object.fromEntries([...a.measurements, ...a.blocking].map((m, i) => [m.id, {color: SERIES_COLORS[i % SERIES_COLORS.length], marker: MARKERS[i % MARKERS.length],
    label: label[m.id], visible: true, ...figure.series?.[m.id]}]));
  a.measurements.forEach((m, i) => {
    const used = m.cycles.filter(c => c.included);
    used.forEach((c, k) => { const key = `${m.id}:${c.number}`;
      curves[key] = {color: several ? SERIES_COLORS[(i + k) % SERIES_COLORS.length] : ramp(used.length < 2 ? 0 : k / (used.length - 1)), marker: MARKERS[i % MARKERS.length],
        label: several ? `${label[m.id]}, cycle ${c.number}` : `Cycle ${c.number}`, visible: k === 0 || !several && k === used.length - 1, ...figure.curves?.[key]}; });
  });
  return {curves, series};
}
export const possible = (a: Analysis): Record<Plot, boolean> => {
  const current = a.measurements.filter(m => cycleState(a, m) === "current"), cycles = current.length > 0;
  return {raw: a.measurements.some(readable), raw_force: a.blocking.some(readableForce), curves: cycles, cycles, both: cycles, work: current.some(m => a.results[m.id].cycles.some(c => c.work.heating_density_kj_m3 !== null)),
    blocking: a.blocking.some(b => blockingState(a, b) === "current"), stability: stabilityCurrent(a)};
};
/** Every setting of the figure. The document stores only what the researcher changed. */
export function figureSettings(doc: Actuation, fonts: string[]): FigureSettings & {curves: Record<string, Look>; series: Record<string, Look>} {
  const f = doc.figure, {analysis: a} = doc, plot = f.plot ?? (!a.measurements.length && a.blocking.length ? Object.keys(a.blocking_results).length ? "blocking" : "raw_force" : Object.keys(a.results).length ? "curves" : "raw");
  const curve = f.curve_value ?? "contraction", cycle = f.cycle_value ?? CYCLE_VALUES[0][0], stability = f.stability_value ?? STABILITY_VALUES[0][0], blocking = f.blocking_value ?? "stress";
  const pair = (x: string, y: string, own?: AxisPair): AxisPair => ({x: axisText(x, own?.x), y: axisText(y, own?.y)}), title = (all: [string, string][], v: string) => all.find(o => o[0] === v)![1];
  return {...baseStyle(f, fonts, plot === "both" ? 2 : 1), plot, curve_value: curve, show_points: f.show_points ?? false, cycle_value: cycle, stability_value: stability,
    blocking_value: blocking, time_unit: f.time_unit ?? "h",
    raw_axes: pair("Time", "Length", f.raw_axes), raw_temperature_axis: axisText("Temperature", f.raw_temperature_axis), raw_force_axes: pair("Temperature", "Force", f.raw_force_axes),
    curve_axes: pair("Temperature", curve === "contraction" ? "Contraction" : "Length", f.curve_axes), cycle_axes: pair("Cycle", title(CYCLE_VALUES, cycle), f.cycle_axes),
    work_axes: pair("Nominal stress", "Work density", f.work_axes), blocking_axes: pair("Temperature", blocking === "stress" ? "Blocking stress" : "Blocking force", f.blocking_axes),
    stability_axes: pair("Time at high temperature", title(STABILITY_VALUES, stability), f.stability_axes), ...looks(doc)};
}
export function summary(a: Analysis) {
  const out = [], current = a.measurements.filter(m => cycleState(a, m) === "current");
  if (current.length) out.push(`Contraction ${current.slice(0, 3).map(m => fmt(a.results[m.id].summary.mean_cold_reference_contraction_pct, 3) + " %").join(", ")}`);
  const force = a.blocking.filter(b => blockingState(a, b) === "current");
  if (force.length) out.push(`Blocking stress ${force.slice(0, 3).map(b => fmt(a.blocking_results[b.id].blocking_stress_mpa, 3) + " MPa").join(", ")}`);
  const n = a.measurements.length + a.blocking.length;
  return out.join("; ") || `${n} run${n === 1 ? "" : "s"}`;
}
