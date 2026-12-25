/** A stress-relaxation analysis and what follows from it. Pure functions, no React and no request.
 *
 * `curveRequest` and `kineticRequest` mirror curves.py and kinetics.py in vitrifit3/methods/stress_relaxation: a result is current while its own request
 * equals the one that the settings on screen give now. */
import type {Fit as Fit2} from "../../../src/relaxationSeries.ts";
import {MARKERS, SERIES_COLORS, axisText, baseStyle, fmt, ramp, same, type AxisText, type Doc, type Look, type State, type Style} from "../../common.ts";

export type Pick = {source: string; sheet: string | null; first_row: number; last_row: number; time_column: number; modulus_column: number;
  time_unit: string; modulus_unit: string; decimal_comma: boolean;
  /** Time of loading as the file counts it. Left out when the file counts from loading. */ time_zero?: number};
export type Curve = {id: string; name: string; series: string; pick: Pick; temperature: number | null; temperature_unit: "°C" | "K";
  start_s: number | null; end_s: number | null; excluded_rows: number[]; in_kinetics: boolean; evidence: string; doubts: string[]; confirmed: boolean;
  /** Where the file itself shows the start of the loading, in its own time and unit. Only a suggestion for t₀. */ loading?: number | null};
export type Method = {model: string; component: string; plateau_mode: string; fixed_plateau_mpa: number | null};
export type Fit = Omit<Fit2, "saved" | "csv" | "mapping"> & {request: unknown; unqualified: string | null; fit_digest: string;
  mapping: Fit2["mapping"] & {source_rows: number[]}};
export type Sample = {sample_id: string; observations: {run_id: string; temperature_c: number; tau_s: number}[]; fit_available: boolean;
  Ea_kj_mol?: number | null; Ea_ci95_kj_mol?: [number, number] | null; r2_regression?: number | null; r2?: number | null;
  parameters?: {A: number; B: number; T0: number} | null; n_distinct_temperatures: number; warning?: string | null;
  uncertainty_limitations?: string | null; fitted_curve?: {x_1000_per_k: number[]; ln_tau: number[]} | null};
export type Kinetics = {request: unknown; records: unknown[]; engine_identity: unknown; report: {kinetic_model: string; samples: Sample[];
  eligibility: {excluded: {run_id: string; reason: string}[]; warnings: {run_id: string; reason: string}[]; unqualified: {run_id: string; reason: string}[]}}};
export type KineticSettings = {model: "Arrhenius" | "VFT"; policy: string; exploratory: string[]};
export type Analysis = {curves: Curve[]; method: Method; fits: Record<string, Fit>; kinetic_settings: KineticSettings; kinetics: Kinetics | null};

export const MEAN_POLICY = "equal_temperature_mean_ln_tau_v1", ALL_POLICY = "legacy_all_observations_v0";
export const TIME_UNITS = ["s", "min", "h"], MODULUS_UNITS = ["Pa", "kPa", "MPa", "GPa"];
export const newAnalysis = (): Analysis => ({curves: [], fits: {}, kinetics: null,
  method: {model: "Single_KWW", component: "characteristic", plateau_mode: "Zero", fixed_plateau_mpa: null},
  kinetic_settings: {model: "Arrhenius", policy: MEAN_POLICY, exploratory: []}});

export const curveRequest = (c: Curve, method: Method) => ({pick: c.pick, temperature: c.temperature, temperature_unit: c.temperature_unit,
  start_s: c.start_s, end_s: c.end_s, excluded_rows: [...c.excluded_rows].sort((a, b) => a - b), method});
const SECONDS: Record<string, number> = {s: 1, min: 60, h: 3600};
/** The curve with time counted from `zero` of the file. A chosen window stays on the same points, and removed rows stay removed. */
export function withZero(c: Curve, zero: number | undefined): {pick: Pick; start_s: number | null; end_s: number | null} {
  const by = ((c.pick.time_zero ?? 0) - (zero ?? 0)) * (SECONDS[c.pick.time_unit] ?? 1), {time_zero: _, ...pick} = c.pick;
  const move = (t: number | null) => t === null ? null : Number((t + by).toPrecision(12)), start = move(c.start_s), end = move(c.end_s);
  return {pick: zero === undefined ? pick : {...pick, time_zero: zero}, start_s: start !== null && start < 0 ? null : start, end_s: end !== null && end <= 0 ? null : end};
}
export function fitState(a: Analysis, c: Curve): State {
  const f = a.fits[c.id];
  return !f ? "none" : same(f.request, curveRequest(c, a.method)) ? "current" : "stale";
}
/** Null while an included curve has no current fit. */
export function kineticRequest(a: Analysis) {
  const used = a.curves.filter(c => c.in_kinetics);
  if (used.length < 2 || used.some(c => fitState(a, c) !== "current")) return null;
  const inputs = used.map(c => ({curve: c.id, series: c.series.trim(), name: c.name, fit_digest: a.fits[c.id].fit_digest}));
  return {model: a.kinetic_settings.model, policy: a.kinetic_settings.policy, inputs,
    exploratory: [...new Set(a.kinetic_settings.exploratory)].filter(id => inputs.some(i => i.curve === id)).sort()};
}
export const kineticsCurrent = (a: Analysis) => Boolean(a.kinetics) && same(a.kinetics!.request, kineticRequest(a));

/** What still has to be entered before the curve can be confirmed. */
export function missing(c: Curve): string[] {
  const out = [];
  if (!c.pick.time_unit) out.push("time unit");
  if (!c.pick.modulus_unit) out.push("modulus unit");
  if (c.temperature === null) out.push("temperature");
  if (!c.series.trim()) out.push("series name");
  if (c.pick.time_column === c.pick.modulus_column) out.push("two different columns");
  return out;
}
export const celsius = (c: Curve) => c.temperature === null ? null : c.temperature_unit === "K" ? c.temperature - 273.15 : c.temperature;
export const seriesOf = (a: Analysis) => [...new Set(a.curves.map(c => c.series.trim()))];
export const temperatureText = (c: Curve) => c.temperature === null ? "No temperature" : `${c.temperature} ${c.temperature_unit}`;
/** Curves as people read them: series by series, cold to hot. */
export const ordered = (a: Analysis) => {
  const names = seriesOf(a);
  return a.curves.map((c, i) => ({c, i})).sort((p, q) => names.indexOf(p.c.series.trim()) - names.indexOf(q.c.series.trim())
    || (celsius(p.c) ?? Infinity) - (celsius(q.c) ?? Infinity) || p.i - q.i).map(o => o.c);
};

// ------------------------------------------------------------------ look
export type FigureSettings = Style & {plot: "curves" | "kinetics" | "both"; modulus: "absolute" | "normalized"; time_unit: string; log_time: boolean;
  log_modulus: boolean; show_fit: boolean; show_ea: boolean;
  curve_axes: {x: AxisText; y: AxisText}; kinetic_axes: {x: AxisText; y: AxisText};
  curves: Record<string, Partial<Look>>; series: Record<string, Partial<Look>>};
export type Relaxation = Doc<Analysis, FigureSettings>;

/** Colour tells the temperature, the same in every series, and the marker tells the series. */
export function looks(doc: Relaxation): {curves: Record<string, Look>; series: Record<string, Look>} {
  const {analysis: a, figure} = doc, names = seriesOf(a);
  const temperatures = [...new Set(a.curves.map(celsius).filter((t): t is number => t !== null))].sort((x, y) => x - y);
  const seen = new Map<string, number>();
  const curves = Object.fromEntries(ordered(a).map(c => {
    const rank = temperatures.indexOf(celsius(c) ?? NaN), text = (names.length > 1 ? c.series.trim() + ", " : "") + temperatureText(c);
    const n = (seen.get(text) ?? 0) + 1; seen.set(text, n);
    return [c.id, {color: ramp(rank < 1 ? 0 : rank / (temperatures.length - 1)), marker: MARKERS[names.indexOf(c.series.trim()) % MARKERS.length],
      label: n > 1 ? `${text} (${n})` : text, visible: true, ...figure.curves?.[c.id]}];
  }));
  const series = Object.fromEntries(names.map((s, i) => [s, {color: SERIES_COLORS[i % SERIES_COLORS.length], marker: MARKERS[i % MARKERS.length],
    label: s, visible: true, ...figure.series?.[s]}]));
  return {curves, series};
}
/** Every setting of the figure. The document stores only what the researcher changed. */
export function figureSettings(doc: Relaxation, fonts: string[]): FigureSettings & {curves: Record<string, Look>; series: Record<string, Look>} {
  const f = doc.figure, normalized = (f.modulus ?? "normalized") === "normalized", plot = f.plot ?? "curves";
  return {...baseStyle(f, fonts, plot === "both" ? 2 : 1), plot, modulus: f.modulus ?? "normalized", time_unit: f.time_unit ?? "s", log_time: f.log_time ?? true,
    log_modulus: f.log_modulus ?? false, show_fit: f.show_fit ?? true, show_ea: f.show_ea ?? true,
    curve_axes: {x: axisText("Time", f.curve_axes?.x), y: axisText(normalized ? "Normalized modulus" : "Relaxation modulus", f.curve_axes?.y)},
    kinetic_axes: {x: axisText("1000 / T", f.kinetic_axes?.x), y: axisText("ln(τ / s)", f.kinetic_axes?.y)}, ...looks(doc)};
}
/** Reason codes of the engine in words, as the service gives them. An unknown code is shown as it is. */
let reasons: Record<string, string> = {};
export const setReasons = (r: Record<string, string>) => { reasons = r; };
export const reasonText = (code: string) => reasons[code] ?? code;
/** Half width of the 95 % interval. */
export const halfWidth = (ci?: [number, number] | null) => ci ? (ci[1] - ci[0]) / 2 : null;
export function summary(a: Analysis) {
  if (kineticsCurrent(a) && a.kinetics!.report.kinetic_model === "Arrhenius") {
    const eas = a.kinetics!.report.samples.filter(s => s.Ea_kj_mol != null).map(s => fmt(s.Ea_kj_mol));
    if (eas.length) return `Ea ${eas.join(", ")} kJ/mol`;
  }
  return `${a.curves.length} curve${a.curves.length === 1 ? "" : "s"}`;
}
