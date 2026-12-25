/** A rheology analysis and what follows from it. Pure functions, no React and no request.
 *
 * `sweepRequest` and `checkRequest` mirror vitrifit3/methods/rheology/sweeps.py: a result is current while its own request equals the one
 * that the settings on screen give now. Rows inside `results` count from the first data row; `fileRow` gives the row of the file. */
import type {RheologyConfig, RheologyResults, UnitEvidence} from "../../../src/rheologyTypes.ts";
import {MARKERS, SERIES_COLORS, axisText, baseStyle, fmt, ramp, same, type AxisText, type Doc, type Look, type State, type Style} from "../../common.ts";

export type Kind = "frequency" | "strain" | "stress";
export type Pick = {source: string; sheet: string | null; first_row: number; last_row: number; x_column: number; storage_column: number; loss_column: number;
  x_unit: string; modulus_unit: string; loss_unit: string; decimal_comma: boolean};
export type Conditions = {temperature: number | null; temperature_unit: "°C" | "K"; frequency: number | null; frequency_unit: "rad/s" | "Hz";
  strain_percent: number | null; specimen: string; geometry: string; state: string};
export type Sweep = {id: string; name: string; kind: Kind; pick: Pick; conditions: Conditions; excluded_rows: number[]; reference: [number, number] | null;
  flags: string[]; lvr_sweep: string; evidence: string; doubts: string[]; confirmed: boolean};
export type Screening = {departure_fraction: number; max_plateau_cv: number; reference_trend: boolean};
export type Result = {request: unknown; config: RheologyConfig; results: RheologyResults; unit_evidence: UnitEvidence; digest: string};
export type LvrCheck = {request: unknown; rows: {source_row: number; frequency_hz: number; status: string; reason: string}[]; warning: string; digest: string};
export type Analysis = {sweeps: Sweep[]; screening: Screening; results: Record<string, Result>; checks: Record<string, LvrCheck>};

export const KINDS: [Kind, string][] = [["frequency", "Frequency sweep"], ["strain", "Strain sweep"], ["stress", "Stress sweep"]];
export const kindName = (k: Kind) => KINDS.find(x => x[0] === k)![1];
export const UNITS: Record<Kind, string[]> = {frequency: ["rad/s", "Hz"], strain: ["%", "fraction"], stress: ["Pa", "kPa", "MPa"]};
/** Size of a unit in the unit that the engine uses: rad/s, % and Pa. */
const SIZE: Record<string, number> = {"rad/s": 1, Hz: 2 * Math.PI, "%": 1, fraction: 100, Pa: 1, kPa: 1e3, MPa: 1e6};
export const factor = (from: string, to: string) => SIZE[from] / SIZE[to];

export const newAnalysis = (): Analysis => ({sweeps: [], results: {}, checks: {}, screening: {departure_fraction: .05, max_plateau_cv: .03, reference_trend: false}});

export function sweepRequest(s: Sweep, screening: Screening) {
  const c = s.conditions, out = {kind: s.kind, pick: s.pick, excluded_rows: [...s.excluded_rows].sort((a, b) => a - b), temperature: c.temperature,
    temperature_unit: c.temperature_unit, specimen: c.specimen.trim(), geometry: c.geometry.trim(), state: c.state.trim()};
  return s.kind === "frequency" ? {...out, strain_percent: c.strain_percent}
    : {...out, frequency: c.frequency, frequency_unit: c.frequency_unit, reference: s.reference, flags: s.flags, screening};
}
export function resultState(a: Analysis, s: Sweep): State {
  const r = a.results[s.id];
  return !r ? "none" : same(r.request, sweepRequest(s, a.screening)) ? "current" : "stale";
}
export const currentResult = (a: Analysis, s?: Sweep) => s && resultState(a, s) === "current" ? a.results[s.id] : null;
/** Null while one of the two sweeps has no current result. */
export function checkRequest(a: Analysis, s: Sweep) {
  const f = currentResult(a, s), other = currentResult(a, a.sweeps.find(o => o.id === s.lvr_sweep));
  return f && other ? {frequency: f.digest, amplitude: other.digest} : null;
}
export function currentCheck(a: Analysis, s: Sweep) {
  const c = a.checks[s.id], request = checkRequest(a, s);
  return c && request && same(c.request, request) ? c : null;
}
/** Drops results without a sweep, and a chosen strain or stress sweep that is gone. */
export function tidy(a: Analysis): Analysis {
  const ids = new Set(a.sweeps.map(s => s.id)), amplitude = new Set(a.sweeps.filter(s => s.kind !== "frequency").map(s => s.id));
  const keep = <T>(o: Record<string, T>, set: Set<string>) => Object.fromEntries(Object.entries(o).filter(([id]) => set.has(id)));
  return {...a, results: keep(a.results, ids), checks: keep(a.checks, ids),
    sweeps: a.sweeps.map(s => s.lvr_sweep && (s.kind !== "frequency" || !amplitude.has(s.lvr_sweep)) ? {...s, lvr_sweep: ""} : s)};
}

/** What still has to be entered before the sweep can be confirmed. */
export function missing(s: Sweep): string[] {
  const p = s.pick, out = [];
  if (new Set([p.x_column, p.storage_column, p.loss_column]).size !== 3) out.push("three different columns");
  if (!UNITS[s.kind].includes(p.x_unit)) out.push(`${s.kind} unit`);
  if (!p.modulus_unit || !p.loss_unit) out.push("modulus unit");
  if (!s.name.trim()) out.push("name");
  return out;
}
export const fileRow = (s: Sweep, row: number) => s.pick.first_row + row - 1;
export const celsius = (s: Sweep) => { const c = s.conditions; return c.temperature === null ? null : c.temperature_unit === "K" ? c.temperature - 273.15 : c.temperature; };
export const temperatureText = (s: Sweep) => s.conditions.temperature === null ? "" : `${s.conditions.temperature} ${s.conditions.temperature_unit}`;
export const kindsOf = (a: Analysis) => KINDS.map(k => k[0]).filter(k => a.sweeps.some(s => s.kind === k));
/** Sweeps by name and cold to hot. */
export const ordered = (a: Analysis, kind?: Kind) => {
  const names = [...new Set(a.sweeps.map(s => s.name.trim()))];
  return a.sweeps.map((s, i) => ({s, i})).filter(o => !kind || o.s.kind === kind).sort((p, q) => names.indexOf(p.s.name.trim()) - names.indexOf(q.s.name.trim())
    || (celsius(p.s) ?? Infinity) - (celsius(q.s) ?? Infinity) || p.i - q.i).map(o => o.s);
};
export const STATUS: Record<string, string> = {departure_detected: "Departure found", no_departure_in_measured_range: "No departure measured", indeterminate: "Indeterminate",
  verified_oscillatory_lvr: "In the linear range", outside_measured_lvr: "Outside the linear range", not_directly_verified: "Not verified"};

// ------------------------------------------------------------------ look
export type Plot = "moduli" | "moduli_tan" | "complex" | "tan" | "viscosity";
export const PLOTS: [Plot, string][] = [["moduli", "G′ and G″"], ["moduli_tan", "G′, G″ and tan δ"], ["tan", "Loss factor tan δ"], ["complex", "Complex modulus |G*|"], ["viscosity", "Complex viscosity |η*|"]];
export type FigureSettings = Style & {plot: Plot; sweep: Kind; x_unit: string; modulus_unit: string; viscosity_unit: string; log_x: boolean; log_y: boolean;
  log_tan: boolean; lines: boolean; axes?: {x: AxisText; y: AxisText}; tan_axis?: AxisText; sweeps: Record<string, Partial<Look>>};
export type Rheology = Doc<Analysis, FigureSettings>;

/** With several temperatures the colour tells the temperature and the marker the name. Otherwise each sweep has its own colour. */
export function looks(doc: Rheology): Record<string, Look> {
  const out: Record<string, Look> = {};
  for (const kind of kindsOf(doc.analysis)) {
    const list = ordered(doc.analysis, kind), names = [...new Set(list.map(s => s.name.trim()))], seen = new Map<string, number>();
    const temperatures = [...new Set(list.map(celsius).filter((t): t is number => t !== null))].sort((x, y) => x - y);
    const byTemperature = temperatures.length > 1 && list.every(s => celsius(s) !== null);
    list.forEach((s, i) => {
      const t = temperatureText(s), text = s.name.trim() + (t ? ", " + t : ""), n = (seen.get(text) ?? 0) + 1;
      seen.set(text, n);
      out[s.id] = {color: byTemperature ? ramp(temperatures.indexOf(celsius(s)!) / (temperatures.length - 1)) : SERIES_COLORS[i % SERIES_COLORS.length],
        marker: MARKERS[names.indexOf(s.name.trim()) % MARKERS.length], label: n > 1 ? `${text} (${n})` : text, visible: true, ...doc.figure.sweeps?.[s.id]};
    });
  }
  return out;
}
const X_TITLE: Record<string, string> = {"rad/s": "Angular frequency", Hz: "Frequency", "%": "Strain amplitude", fraction: "Strain amplitude"};
const Y_TITLE: Record<Plot, string> = {moduli: "G′ and G″", moduli_tan: "G′ and G″", complex: "|G*|", tan: "tan δ", viscosity: "|η*|"};
/** Every setting of the figure. The document stores only what the researcher changed. */
export function figureSettings(doc: Rheology, fonts: string[]) {
  const f = doc.figure, kinds = kindsOf(doc.analysis), sweep = f.sweep && kinds.includes(f.sweep) ? f.sweep : kinds[0] ?? "frequency", first = ordered(doc.analysis, sweep)[0]?.pick;
  const plot: Plot = f.plot === "viscosity" && sweep !== "frequency" ? "moduli" : f.plot ?? "moduli";
  const x_unit = f.x_unit && UNITS[sweep].includes(f.x_unit) ? f.x_unit : first?.x_unit || UNITS[sweep][0];
  return {...baseStyle(f, fonts), plot, sweep, x_unit, modulus_unit: f.modulus_unit ?? (first?.modulus_unit || "Pa"), viscosity_unit: f.viscosity_unit ?? "Pa·s", log_x: f.log_x ?? true,
    log_y: f.log_y ?? true, log_tan: f.log_tan ?? false, lines: f.lines ?? true, tan_axis: axisText("tan δ", f.tan_axis),
    axes: {x: axisText(X_TITLE[x_unit] ?? "Stress amplitude", f.axes?.x), y: axisText(Y_TITLE[plot], f.axes?.y)}, sweeps: looks(doc)};
}
export function summary(a: Analysis) {
  const now = a.sweeps.flatMap(s => currentResult(a, s) ?? []), cross = now.flatMap(r => r.results.crossover_angular_frequency_rad_s ?? []);
  if (cross.length) return `Crossover ${cross.slice(0, 3).map(w => fmt(w, 3)).join(", ")} rad/s`;
  const end = now.find(r => r.results.status === "departure_detected")?.results;
  return end ? `Linear up to ${fmt(end.highest_measured_in_range_amplitude, 3)} ${end.x_unit}` : `${a.sweeps.length} sweep${a.sweeps.length === 1 ? "" : "s"}`;
}
