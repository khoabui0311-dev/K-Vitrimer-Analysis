/** The open analysis and what follows from it. Pure functions, no React and no request.
 *
 * `curveRequest` and `kineticRequest` mirror vitrifit3/curves.py and document.py: a result is current while its own request
 * equals the one that the settings on screen give now. */
import type {Fit as Fit2} from "../src/relaxationSeries.ts";

export type Pick = {source: string; sheet: string | null; first_row: number; last_row: number; time_column: number; modulus_column: number;
  time_unit: string; modulus_unit: string; decimal_comma: boolean};
export type Curve = {id: string; name: string; series: string; pick: Pick; temperature: number | null; temperature_unit: "°C" | "K";
  start_s: number | null; end_s: number | null; excluded_rows: number[]; in_kinetics: boolean; evidence: string; doubts: string[]; confirmed: boolean};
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
export type Source = {name: string; base64: string};
export type Doc = {kind: "stress_relaxation"; sources: Record<string, Source>; analysis: Analysis; figure: Partial<FigureSettings>};
export type Sheet = {sheet: string | null; cells: string[][]; notes: string[]};

export const MEAN_POLICY = "equal_temperature_mean_ln_tau_v1", ALL_POLICY = "legacy_all_observations_v0";
export const TIME_UNITS = ["s", "min", "h"], MODULUS_UNITS = ["Pa", "kPa", "MPa", "GPa"];
export const newDoc = (): Doc => ({kind: "stress_relaxation", sources: {}, figure: {}, analysis: {curves: [], fits: {}, kinetics: null,
  method: {model: "Single_KWW", component: "characteristic", plateau_mode: "Zero", fixed_plateau_mpa: null},
  kinetic_settings: {model: "Arrhenius", policy: MEAN_POLICY, exploratory: []}}});

const stable = (v: unknown): string => JSON.stringify(v, (_, x) => x && typeof x === "object" && !Array.isArray(x)
  ? Object.fromEntries(Object.keys(x).sort().map(k => [k, x[k]])) : x);
export const same = (a: unknown, b: unknown) => stable(a) === stable(b);

export const curveRequest = (c: Curve, method: Method) => ({pick: c.pick, temperature: c.temperature, temperature_unit: c.temperature_unit,
  start_s: c.start_s, end_s: c.end_s, excluded_rows: [...c.excluded_rows].sort((a, b) => a - b), method});
export type State = "none" | "current" | "stale";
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
/** Cold to hot. The same temperature has the same colour in every series, and the marker tells the series. */
const RAMP = [[15, 92, 99], [63, 143, 123], [184, 134, 11], [180, 80, 27]];
export const SERIES_COLORS = ["#0f5c63", "#b4501b", "#5556a8", "#8a6a00", "#ae3c74", "#408345"];
export const MARKERS = ["circle", "square", "diamond", "triangle", "cross"];
const hex = (rgb: number[]) => "#" + rgb.map(v => Math.round(v).toString(16).padStart(2, "0")).join("");
function ramp(at: number) {
  const x = at * (RAMP.length - 1), i = Math.min(Math.floor(x), RAMP.length - 2);
  return hex(RAMP[i].map((v, k) => v + (RAMP[i + 1][k] - v) * (x - i)));
}
export type Look = {color: string; marker: string; label: string; visible: boolean};
export type AxisText = {title: string; min: number | null; max: number | null};
export type FigureSettings = {plot: "curves" | "kinetics" | "both"; modulus: "absolute" | "normalized"; time_unit: string; log_time: boolean;
  log_modulus: boolean; show_fit: boolean; show_ea: boolean; width_mm: number; height_mm: number; font: string; label_size: number; tick_size: number;
  legend_size: number; line_width: number; marker_size: number; open_markers: boolean; legend: string; letters: boolean; transparent: boolean;
  curve_axes: {x: AxisText; y: AxisText}; kinetic_axes: {x: AxisText; y: AxisText};
  curves: Record<string, Partial<Look>>; series: Record<string, Partial<Look>>};

export function looks(doc: Doc): {curves: Record<string, Look>; series: Record<string, Look>} {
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
export function figureSettings(doc: Doc, fonts: string[]): FigureSettings & {curves: Record<string, Look>; series: Record<string, Look>} {
  const f = doc.figure, normalized = (f.modulus ?? "normalized") === "normalized", {curves: _c, series: _s, curve_axes, kinetic_axes, ...rest} = f;
  const plot = f.plot ?? "curves";
  const font = ["Arial", "Helvetica", "Liberation Sans", "DejaVu Sans"].find(x => fonts.includes(x)) ?? fonts[0];
  const axis = (title: string, set?: Partial<AxisText>): AxisText => ({title, min: null, max: null, ...set});
  return {plot, modulus: "normalized", time_unit: "s", log_time: true, log_modulus: false, show_fit: true, show_ea: true,
    width_mm: plot === "both" ? 174 : 84, height_mm: 70, label_size: 8, tick_size: 7, legend_size: 6.5, line_width: 1.2, marker_size: 3,
    open_markers: true, legend: "best", letters: true, transparent: false, ...rest, font: f.font && fonts.includes(f.font) ? f.font : font,
    curve_axes: {x: axis("Time", curve_axes?.x), y: axis(normalized ? "Normalized modulus" : "Relaxation modulus", curve_axes?.y)},
    kinetic_axes: {x: axis("1000 / T", kinetic_axes?.x), y: axis("ln(τ / s)", kinetic_axes?.y)}, ...looks(doc)};
}
/** Reason codes of the engine in words, as the service gives them. An unknown code is shown as it is. */
let reasons: Record<string, string> = {};
export const setReasons = (r: Record<string, string>) => { reasons = r; };
export const reasonText = (code: string) => reasons[code] ?? code;
export const fmt = (n?: number | null, digits = 4) => n == null || !Number.isFinite(n) ? "—"
  : Math.abs(n) >= 1e7 || n !== 0 && Math.abs(n) < 1e-3 ? n.toExponential(digits - 1) : (+n.toPrecision(digits)).toLocaleString("en-US", {maximumFractionDigits: 12});
/** Half width of the 95 % interval. */
export const halfWidth = (ci?: [number, number] | null) => ci ? (ci[1] - ci[0]) / 2 : null;
export function summary(a: Analysis) {
  if (kineticsCurrent(a) && a.kinetics!.report.kinetic_model === "Arrhenius") {
    const eas = a.kinetics!.report.samples.filter(s => s.Ea_kj_mol != null).map(s => fmt(s.Ea_kj_mol));
    if (eas.length) return `Ea ${eas.join(", ")} kJ/mol`;
  }
  return `${a.curves.length} curve${a.curves.length === 1 ? "" : "s"}`;
}
