import {unitFactor} from "./axisControls.ts";
import {cellNumber, columnLetter, contractDataset, type WbDataset} from "./workbookModel.ts";

export const PRONY = "Two-Maxwell (Prony)";
export const models = ["Single_KWW", "Maxwell", "Dual_KWW", PRONY];
export const multi = (model: string) => model === "Dual_KWW" || model === PRONY;
export const modelLabel = (model: string) => model.replace("_", " ");
export const fmt = (n?: number | null, digits = 5) => n == null || !Number.isFinite(n) ? "—" : String(+n.toPrecision(digits));
export const MEANS = "equal_temperature_mean_ln_tau_v1";
export type Uncertainty = {method: string; assumptions: string; status: string;
  noise_sd_normalized: number | null; parameters_at_bounds: number[]};
/** Historical fits keep their recorded errors, but those omitted the reference point. */
export const uncertaintyNote = (u?: Uncertainty | null) => u
  ? (u.status === "available" ? "" : "Standard errors are unavailable: these data do not determine all parameters. ")
    + u.assumptions + (u.parameters_at_bounds.length ? " At least one parameter is at a fit bound." : "")
  : "Historical standard errors omit noise in the reference point and are likely too small. Do not use them as uncertainties. Fit again for a corrected estimate.";
export const REASONS: Record<string, string> = {
  modes_unresolved: "Unresolved two-mode fit",
  legacy_mode_resolution_unverified: "Saved without the current mode checks; two modes not verified",
};
export const LEGACY = "legacy_all_observations_v0";
export type Method = {model: string; component: string; plateau_mode: string; fixed: string};
export type Prep = {time: string; modulus: string; temp: string; unit: string; first: string; last: string;
  start: string; end: string; excluded: string};
type Rule = {value?: number; from: string; to: string; factor: number; offset: number; name?: string};
export type Mapping = {model: string; plateau_mode: string; component?: string; fixed_plateau_mpa?: number;
  first_row?: number; last_row?: number; start_s: number; end_s: number; excluded_rows?: number[];
  time: string; modulus: string; temperature_c: number; conversions?: Record<string, Rule>};
export type Fit = {
  saved: boolean; run_id?: string; revision_id?: string; dataset_id?: string; title?: string; sample_id?: string;
  dataset_sha256?: string; source_sha256?: string; workbook_id: string; is_current?: boolean;
  fit_digest?: string; csv?: string; mapping: Mapping; tau_definition: string;
  time_s: number[]; modulus_mpa: number[]; mask: boolean[]; selection: {rows: number[]; count: number};
  grid: {rows: number[]; absolute_mpa: number[]; status: string};
  results: {tau_s: number; beta?: number; r2: number; aicc: number; bic: number; parameters: number[];
    flags: string[]; warnings: string[]; flag_codes: string[];
    mode_resolution?: {status: string; reasons: string[]} | null;
    raw_1e: {status: string; tau_s: number | null; crossing_s: number | null};
    reference_modulus_mpa: number; reference_time_s: number; retained_points: number;
    fit_time_s: number[]; fit_normalized_prediction: number[];
    reliability: {covariance_parameter_names: string[]; local_standard_errors: (number|null)[];
      plateau_mpa: number; plateau_local_se_mpa: number | null; mode_moduli_mpa: number[] | null;
      uncertainty?: Uncertainty | null; optimizer_method: string; optimizer?: {attempted_starts: number; converged_starts: number; near_best_tau_spread_percent: number[]};
      residual_diagnostics: {rmse_normalized: number; lag1_correlation: number|null}; limitations: string}};
};

export function initialPrep(d: WbDataset): Prep {
  const role = (q: string) => {
    const cols = d.columns.filter(c => c.quantity.trim().toLowerCase() === q);
    return cols.length === 1 ? cols[0].key : "";
  };
  return {time: role("time"), modulus: role("relaxation modulus"), temp: "", unit: "°C",
    first: "", last: "", start: "", end: "", excluded: ""};
}

/** Typed settings with what they refer to: the row numbering, the time and modulus measurements and the time unit at that moment. */
export type StoredPrep = Prep & {rowsRev: number; timeUnit: string; pasted: string; /** why settings were cleared, until the next change */ cleared: string};
const timeUnitOf = (d: WbDataset, key: string) => d.columns.find(c => c.key === key)?.unit.trim() ?? "";
const pastedOf = (d: WbDataset, p: {time: string; modulus: string}) => `${d.pasted?.[p.time] ?? 0}/${d.pasted?.[p.modulus] ?? 0}`;
export const storePrep = (d: WbDataset, prep: Prep, cleared = ""): StoredPrep =>
  ({...prep, rowsRev: d.rowsRev ?? 0, timeUnit: timeUnitOf(d, prep.time), pasted: pastedOf(d, prep), cleared});

const ROW_FIELDS = ["first", "last", "excluded"] as const, INTERVAL = ["start", "end"] as const;
const AGAIN = " Set them again if you need them.";
const empty = (p: Prep, fields: readonly (keyof Prep)[]): Prep => ({...p, ...Object.fromEntries(fields.map(f => [f, ""]))});
/** Another time or modulus column. Row limits, exclusions and the interval were chosen on the earlier measurements, so they go. */
export function mapColumns(p: Prep, next: {time?: string; modulus?: string}): {prep: Prep; cleared: string} {
  const moved = (["time", "modulus"] as const).filter(f => p[f] && next[f] !== undefined && next[f] !== p[f]);
  const all = [...ROW_FIELDS, ...INTERVAL], prep = {...p, ...next};
  if (!moved.length || !all.some(f => p[f])) return {prep, cleared: ""};
  return {prep: empty(prep, all), cleared: `The ${moved.join(" and ")} column changed, so the row limits, excluded rows and time interval were cleared.` + AGAIN};
}

/** The settings that still apply after the sheet was edited. The temperature belongs to the test, not to the cells, so it always
 * stays. Settings that point at measurements stay only while these are the same: another column or pasted values clear all of them,
 * moved rows clear the row numbers, and another time unit clears the interval. `cleared` says so.
 * A fit is never kept this way: it belongs to one revision of the sheet. */
export function currentPrep(d: WbDataset, stored?: StoredPrep): {prep: Prep; cleared: string} {
  const base = initialPrep(d);
  if (!stored) return {prep: base, cleared: ""};
  const {rowsRev, timeUnit, pasted, cleared, ...kept} = stored;
  const column = (key: string, quantity: string, other: string) => {
    const c = d.columns.find(x => x.key === key), q = c?.quantity.trim().toLowerCase();
    return c && (!q || q === quantity) ? key : other;
  };
  const mapped = mapColumns(kept, {time: column(kept.time, "time", base.time), modulus: column(kept.modulus, "relaxation modulus", base.modulus)});
  let prep = mapped.prep;
  if (mapped.cleared) return mapped;
  const lost: string[] = [], clear = (fields: readonly (keyof Prep)[], why: string) => {
    if (fields.some(f => prep[f])) { prep = empty(prep, fields); lost.push(why); }
  };
  if (pasted !== pastedOf(d, kept)) clear([...ROW_FIELDS, ...INTERVAL], "Pasted values replaced measurements, so the row limits, excluded rows and time interval were cleared.");
  if (rowsRev !== (d.rowsRev ?? 0)) clear(ROW_FIELDS, "Rows were inserted or deleted, so the row limits and excluded rows were cleared.");
  if (timeUnit !== timeUnitOf(d, prep.time)) clear(INTERVAL, "The unit of the time column changed, so the time interval was cleared.");
  return {prep, cleared: lost.length ? lost.join(" ") + AGAIN : cleared ?? ""};
}

export type Missing = {field: "time" | "modulus" | "temperature"; text: string; fix?: "quantity" | "unit"};
/** What a fit still needs from the researcher, one sentence per control. Empty when nothing is missing. */
export function missingFields(d: WbDataset, p: Prep): Missing[] {
  const out: Missing[] = [];
  for (const [field, quantity, target] of [["time", "Time", "s"], ["modulus", "Relaxation modulus", "MPa"]] as const) {
    const i = d.columns.findIndex(c => c.key === p[field]), c = d.columns[i], name = "Column " + columnLetter(i);
    if (!c) { out.push({field, text: "Choose the " + (field === "time" ? "time" : "modulus") + " column."}); continue; }
    const q = c.quantity.trim();
    if (!q) out.push({field, fix: "quantity", text: name + " has no quantity."});
    else if (q.toLowerCase() !== quantity.toLowerCase()) out.push({field, text: name + " is declared as " + q + ", not as " + quantity + ". Choose another column or edit the workbook."});
    if (!c.unit.trim()) out.push({field, fix: "unit", text: name + " has no unit."});
    else try { unitFactor(c.unit.trim(), target); } catch { out.push({field, text: name + " has the unit " + c.unit.trim() + ", which is not a " + (field === "time" ? "time" : "modulus") + " unit."}); }
  }
  if (!p.temp.trim()) out.push({field: "temperature", text: "Enter the temperature."});
  else if (cellNumber(p.temp) === null) out.push({field: "temperature", text: "“" + p.temp.trim() + "” is not a number."});
  return out;
}

export function fromFit(fit: Fit): Prep {
  const m = fit.mapping, t = m.conversions?.temperature;
  return {time: m.time, modulus: m.modulus, temp: String(t?.value ?? m.temperature_c), unit: t?.from ?? "°C",
    first: String(m.first_row ?? 1), last: String(m.last_row ?? fit.mask.length),
    start: String(m.start_s), end: String(m.end_s), excluded: (m.excluded_rows ?? []).join(", ")};
}

export function columnTitle(d: WbDataset, i: number) {
  const c = d.columns[i];
  return columnLetter(i) + " · " + (c.name || c.quantity || "Unnamed") + " (" + (c.unit || "no unit") + ")";
}

function number(value: string, label: string) {
  const v = cellNumber(value);
  if (v == null) throw new Error(label + " must be a number.");
  return v;
}

export function excludedRows(text: string) {
  return text.trim() ? text.trim().split(/[,\s]+/).map(x => number(x, "Excluded row")) : [];
}

// Display-only projection. The original workbook contract is always validated and converted on the server.
export function prepare(d: WbDataset, p: Prep) {
  const ds = contractDataset(d, undefined, "workbook");
  if (!ds) throw new Error("Review workbook limits before fitting.");
  function col(id: string, quantity: string, unit: string) {
    const i = d.columns.findIndex(c => c.key === id), c = d.columns[i];
    if (!c || c.quantity.trim().toLowerCase() !== quantity.toLowerCase())
      throw new Error("Declare " + quantity + " in the workbook or select a compatible column.");
    return {i, factor: unitFactor(c.unit.trim(), unit)};
  }
  const time = col(p.time, "Time", "s"), modulus = col(p.modulus, "Relaxation modulus", "MPa");
  const points = ds.rows.map((row, i) => {
    const t = row[time.i], g = row[modulus.i];
    return {row: i + 1, t: typeof t === "number" ? t * time.factor : null, g: typeof g === "number" ? g * modulus.factor : null};
  });
  const first = number(p.first || "1", "First row"), last = number(p.last || String(points.length), "Last row");
  const excluded = excludedRows(p.excluded);
  if (!Number.isInteger(first) || !Number.isInteger(last) || first < 1 || last > points.length || first > last)
    throw new Error("Choose row bounds within this dataset.");
  const omit = new Set(excluded);
  if (omit.size !== excluded.length || excluded.some(r => !Number.isInteger(r) || r < first || r > last))
    throw new Error("Each exclusion must be a unique row within the row bounds.");
  const inside = (r: number) => r >= first && r <= last && !omit.has(r);
  const validTimes = points.filter(o => inside(o.row) && o.t != null).map(o => o.t!);
  if (!validTimes.length) throw new Error("No numeric times in these rows.");
  const start = number(p.start || String(validTimes.reduce((a,b) => Math.min(a,b))), "Start");
  const end = number(p.end || String(validTimes.reduce((a,b) => Math.max(a,b))), "End");
  const selected: number[] = [];
  let problem = start > end ? "Start must precede end." : "";
  for (const o of points) {
    if (!inside(o.row)) continue;
    if (o.t == null) { problem ||= "Missing time at row " + o.row + ". Correct or exclude it."; continue; }
    const source = ds.rows[o.row-1][time.i];
    if (o.t < start && source === start/time.factor) o.t = start;
    if (o.t > end && source === end/time.factor) o.t = end;
    if (o.t < start || o.t > end) continue;
    if (o.g == null || o.g <= 0) problem ||= "Check modulus at row " + o.row + " or explicitly exclude it.";
    selected.push(o.row);
  }
  const ref = points[selected[0] - 1];
  if (selected.length < 8) problem ||= "Select at least eight observations.";
  return {ds, points, selected, omit, ref, problem, bounds: {first_row:first, last_row:last, start_s:start, end_s:end, excluded_rows:excluded}};
}

export function fitRequest(d: WbDataset, p: Prep, method: Method) {
  const q = prepare(d,p);
  if (q.problem) throw new Error(q.problem);
  return {dataset:q.ds, mapping:{...q.bounds, time:p.time, modulus:p.modulus, temperature:number(p.temp, "Temperature"),
    temperature_unit:p.unit, model:method.model, component:method.component, plateau_mode:method.plateau_mode,
    ...(method.plateau_mode === "Fixed" ? {fixed_plateau_mpa:number(method.fixed,"Fixed plateau")} : {})}};
}
