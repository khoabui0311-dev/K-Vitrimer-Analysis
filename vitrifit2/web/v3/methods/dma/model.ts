/** A DMA analysis and what follows from it. Pure functions, no React and no request.
 *
 * `sampleRequest` mirrors `request` in vitrifit3/methods/dma/samples.py: a result is current while its own request equals the one of the settings on screen. */
import {SERIES_COLORS, MARKERS, axisText, baseStyle, fmt, same, type AxisText, type Doc, type Look, type ReadFile, type State, type Style} from "../../common.ts";
import {columnsOf, find, materialOf, newId, rowsOf, type Item} from "./studio.tsx";

export type Pick = {source: string; sheet: string | null; first_row: number; last_row: number; decimal_comma: boolean; temperature_column: number; temperature_unit: string;
  storage_column: number; storage_unit: string; loss_column: number | null; loss_unit: string; tan_column: number | null; time_column: number | null; time_unit: string;
  frequency: number | null; frequency_unit: string; frequency_column: number | null};
export type Peak = {label: string; t_low: number; t_high: number};
export type Modulus = {mode: "point" | "window"; temperature_c: number | null; t_low: number | null; t_high: number | null};
export type Recipe = {segment: number; reversal_threshold_c: number; peaks: Peak[]; loss_peaks: Peak[]; onset: {glassy: [number, number]; transition: [number, number]} | null;
  glassy_modulus: Modulus | null; rubbery_modulus: Modulus | null; density_g_cm3: number | null; peak_shape_baseline: "zero" | "linear"};
export type Sample = {id: string; name: string; material: string; pick: Pick; tan_source: "computed" | "measured"; excluded_rows: number[]; recipe: Recipe; included: boolean;
  doubts: string[]; confirmed: boolean};
export type Segment = {index: number; direction: string; temperature_min_c: number; temperature_max_c: number; row_start: number; row_end: number};
export type Result = {request: unknown; curve: {rows: number[]; temperature_c: number[]; storage_pa: number[]; loss_pa: number[]; tan_delta: number[]}; segment: Segment; segments: Segment[];
  candidates: {temperature_c: number; tan_delta: number; prominence: number; suggested_window_c: [number, number]}[]; items: Item[]; rows: Item[]; errors: string[]; warnings: string[]; loss_origin: string};
export type HoldPick = {source: string; sheet: string | null; first_row: number; last_row: number; decimal_comma: boolean; time_column: number; time_unit: string; temperature_column: number | null; temperature_unit: string;
  storage_column: number | null; storage_unit: string; loss_column: number | null; loss_unit: string; tan_column: number | null};
export type HoldRecipe = {signal: "" | "storage" | "loss" | "tan_delta"; start: number | null; duration: number | null; reference_time: number | null; method: string; max_step: number | null; evaluation_times: number[];
  slope_interval: [number, number] | null; temperature_setpoint: number | null; drift_limit: number | null};
export type Hold = {id: string; name: string; material: string; pick: HoldPick; modulus_kind: "tensile" | "shear"; excluded_rows: number[]; recipe: HoldRecipe; included: boolean; doubts: string[]; confirmed: boolean};
export type HoldResult = {request: unknown; reason: string | null; rows: Item[]; result: {warnings: string[]; signal_symbol: string; signal_unit: string} | null;
  curve: {rows: number[]; units: Record<string, string>; time: (number | null)[]; temperature?: (number | null)[]; storage?: (number | null)[]; loss?: (number | null)[]; tan_delta?: (number | null)[]}};
export type Transition = {kind: "tan_delta_peak" | "loss_peak" | "onset"; label: string; t_low: number | null; t_high: number | null; glassy: [number, number] | null; transition: [number, number] | null};
export type Run = {sample: string; segment: number; first_row: number; last_row: number; reference: boolean};
export type Cycles = {reversal_threshold_c: number; runs: Run[]; temperatures_c: number[]; method: string; max_step_c: number | null; transitions: Transition[]};
export type Analysis = {samples: Sample[]; results: Record<string, Result>; cycles: Cycles; frequency_fit: {definition: string; points: string[]}; holds: Hold[]; hold_results: Record<string, HoldResult>;
  hold_tolerance_c: number | null};
export const newAnalysis = (): Analysis => ({samples: [], results: {}, cycles: {reversal_threshold_c: 2, runs: [], temperatures_c: [], method: "", max_step_c: null, transitions: []}, frequency_fit: {definition: "", points: []},
  holds: [], hold_results: {}, hold_tolerance_c: null});

export const TEMPERATURE = ["°C", "K"], MODULI = ["Pa", "kPa", "MPa", "GPa"], TIMES = ["s", "min", "h"], FREQUENCIES = ["Hz", "rad/s"];
export const noRecipe = (): Recipe => ({segment: 0, reversal_threshold_c: 2, peaks: [], loss_peaks: [], onset: null, glassy_modulus: null, rubbery_modulus: null, density_g_cm3: null, peak_shape_baseline: "zero"});

export const sampleRequest = (s: Sample) => ({pick: s.pick, tan_source: s.tan_source, excluded_rows: [...s.excluded_rows].sort((a, b) => a - b), recipe: s.recipe});
export function stateOf(a: Analysis, s: Sample): State {
  const r = a.results[s.id];
  return !r ? "none" : same(r.request, sampleRequest(s)) ? "current" : "stale";
}
export const drawable = (a: Analysis) => a.samples.some(s => s.included && stateOf(a, s) === "current");
export function missing(s: Sample): string[] {
  const p = s.pick, used = [p.temperature_column, p.storage_column, p.loss_column, p.tan_column, p.time_column, p.frequency_column].filter(c => c !== null), out = [];
  if (!p.temperature_unit) out.push("temperature unit");
  if (!p.storage_unit) out.push("E′ unit");
  if (p.loss_column !== null && !p.loss_unit) out.push("E″ unit");
  if (p.time_column !== null && !p.time_unit) out.push("time unit");
  if (p.frequency !== null && !p.frequency_unit) out.push("frequency unit");
  if (p.frequency_column !== null && p.frequency === null) out.push("frequency");
  if (p.loss_column === null && p.tan_column === null) out.push("E″ or tan δ column");
  if (new Set(used).size !== used.length) out.push("a column of its own for each quantity");
  return out;
}

const STORAGE = /^(storage mod|e['′’`](?!['′’`])|e_?prime$|e1$)/i, LOSS = /^(loss mod|e(''|″|′′|"|’’)|e_?double)/i, TAN = /^(tan|loss factor|damping)/i, HEAT = /^(sample |furnace |oven )?temp|^t$/i, TIME = /^(step |test |elapsed |segment )?time/i, FREQUENCY = /^(angular |oscillation )?freq/i, SHEAR = /^g['′]|shear/i;
export const noHold = (): HoldRecipe => ({signal: "", start: null, duration: null, reference_time: null, method: "", max_step: null, evaluation_times: [], slope_interval: null, temperature_setpoint: null, drift_limit: null});
export const holdRequest = (h: Hold) => ({pick: h.pick, modulus_kind: h.modulus_kind, excluded_rows: [...h.excluded_rows].sort((a, b) => a - b), recipe: h.recipe});
export function holdState(a: Analysis, h: Hold): State {
  const r = a.hold_results[h.id];
  return !r ? "none" : same(r.request, holdRequest(h)) ? "current" : "stale";
}
export const holdDone = (a: Analysis, h: Hold) => holdState(a, h) === "current" && a.hold_results[h.id].result !== null;
export function holdMissing(h: Hold): string[] {
  const p = h.pick, used = [p.time_column, p.temperature_column, p.storage_column, p.loss_column, p.tan_column].filter(c => c !== null), out = [];
  if (!p.time_unit) out.push("time unit");
  if (p.temperature_column !== null && !p.temperature_unit) out.push("temperature unit");
  if (p.storage_column !== null && !p.storage_unit) out.push("storage modulus unit");
  if (p.loss_column !== null && !p.loss_unit) out.push("loss modulus unit");
  if (p.storage_column === null && p.loss_column === null && p.tan_column === null) out.push("a modulus or tan δ column");
  if (new Set(used).size !== used.length) out.push("a column of its own for each quantity");
  return out;
}
/** The same data read as the other kind of test. The researcher decides which one it is. */
export function asHold(s: Sample): Hold {
  const {source, sheet, first_row, last_row, decimal_comma, temperature_column, temperature_unit, storage_column, storage_unit, loss_column, loss_unit, tan_column, time_column, time_unit} = s.pick;
  return {id: s.id, name: s.name, material: s.material, modulus_kind: "tensile", excluded_rows: [], recipe: noHold(), included: true, doubts: time_column === null ? ["Choose the time column."] : [], confirmed: false,
    pick: {source, sheet, first_row, last_row, decimal_comma, time_column: time_column ?? 0, time_unit, temperature_column, temperature_unit, storage_column, storage_unit, loss_column, loss_unit, tan_column}};
}
export function asRamp(h: Hold): Sample {
  const {source, sheet, first_row, last_row, decimal_comma, temperature_column, temperature_unit, storage_column, storage_unit, loss_column, loss_unit, tan_column, time_column, time_unit} = h.pick;
  return {id: h.id, name: h.name, material: h.material, tan_source: loss_column === null ? "measured" : "computed", excluded_rows: [], recipe: noRecipe(), included: true, doubts: [], confirmed: false,
    pick: {source, sheet, first_row, last_row, decimal_comma, temperature_column: temperature_column ?? 0, temperature_unit, storage_column: storage_column ?? 0, storage_unit, loss_column, loss_unit, tan_column, time_column, time_unit,
      frequency: null, frequency_unit: "", frequency_column: null}};
}
/** The ramps and holds of a file. Every column and unit is a proposal that the researcher confirms. */
export function propose(file: ReadFile): {samples: Sample[]; holds: Hold[]; notes: string[]} {
  const stem = file.name.replace(/\.[^.]+$/, ""), samples: Sample[] = [], holds: Hold[] = [], notes: string[] = [], several = file.sheets.length > 1, unread = [];
  for (const sheet of file.sheets) {
    if (sheet.cells.length < 4 || sheet.cells[0].length < 2) continue;
    const {layout, columns} = columnsOf(sheet.cells);
    const temperature = find(columns, HEAT, TEMPERATURE), storage = find(columns, STORAGE, MODULI), loss = find(columns, LOSS, MODULI), tan = find(columns, TAN, []), time = find(columns, TIME, TIMES);
    const body = sheet.cells.slice(layout.dataRow, layout.endRow), column = (at: number) => body.map(r => Number(layout.decimalComma ? r[at]?.replace(",", ".") : r[at])).filter(Number.isFinite);
    const name = (several && file.sheets.filter(s => s.sheet !== "Details").length > 1 ? `${stem} · ${sheet.sheet}` : stem).slice(0, 200), material = materialOf(stem, sheet.cells, layout);
    const values = temperature ? column(temperature.at) : [], still = values.length ? values.reduce((a, b) => Math.max(a, b)) - values.reduce((a, b) => Math.min(a, b)) < 5 : !temperature;
    if (time && still && (storage || loss || tan)) {
      holds.push({id: newId(), name, material, modulus_kind: SHEAR.test((storage ?? loss)?.name ?? "") ? "shear" : "tensile", excluded_rows: [], recipe: noHold(), included: true, confirmed: false,
        doubts: [temperature ? "The temperature changes by less than 5 °C, so this is read as an isothermal hold." : "There is no temperature column, so this is read as an isothermal hold and drift is not checked."],
        pick: {...rowsOf(file, sheet, layout), time_column: time.at, time_unit: time.unit, temperature_column: temperature?.at ?? null, temperature_unit: temperature?.unit ?? "", storage_column: storage?.at ?? null, storage_unit: storage?.unit ?? "",
          loss_column: loss?.at ?? null, loss_unit: loss?.unit ?? "", tan_column: tan?.at ?? null}});
      for (const n of sheet.notes) if (!notes.includes(n)) notes.push(n);
      continue;
    }
    if (!temperature || !storage || !loss && !tan) { unread.push(sheet); continue; }
    const doubts: string[] = [], frequency = find(columns, FREQUENCY, FREQUENCIES), counts = new Map<number, number>();
    if (still) doubts.push("The temperature changes by less than 5 °C, so this may not be a temperature ramp.");
    // Instruments round the last digit: 6.283185 and 6.2831855 rad/s are one frequency, here and in samples.py.
    if (frequency) for (const v of column(frequency.at)) { const known = counts.has(v) ? v : [...counts.keys()].find(k => Math.abs(k - v) <= 1e-6 * Math.max(Math.abs(k), Math.abs(v))) ?? v; counts.set(known, (counts.get(known) ?? 0) + 1); }
    // One frequency is a property of the ramp. A few that repeat are ramps that were measured together.
    const split = counts.size > 1 && counts.size <= 20 && [...counts].every(([v, n]) => v > 0 && n >= 5), alone = counts.size === 1 && [...counts.keys()][0] > 0 ? [...counts.keys()][0] : null;
    if (counts.size > 1 && !split) doubts.push("The frequency changes in this file. Choose the frequency column and its value under More.");
    if (split) notes.push(`${file.name} holds ${counts.size} frequencies. Each one is a sample of its own.`);
    for (const f of split ? [...counts.keys()].sort((a, b) => a - b) : [alone]) samples.push({id: newId(), name: split ? `${name} · ${f} ${frequency!.unit}`.trim() : name, material,
      pick: {...rowsOf(file, sheet, layout), temperature_column: temperature.at, temperature_unit: temperature.unit, storage_column: storage.at, storage_unit: storage.unit, loss_column: loss?.at ?? null, loss_unit: loss?.unit ?? "",
        tan_column: tan?.at ?? null, time_column: time?.at ?? null, time_unit: time?.unit ?? "",
        frequency: f, frequency_unit: f === null ? "" : frequency!.unit, frequency_column: split ? frequency!.at : null},
      tan_source: loss ? "computed" : "measured", excluded_rows: [], recipe: noRecipe(), included: true, doubts: [...doubts], confirmed: false});
    for (const n of sheet.notes) if (!notes.includes(n)) notes.push(n);
  }
  const first = unread.find(s => s.sheet !== "Details");
  if (!samples.length && !holds.length && first) {
    const {layout} = columnsOf(first.cells);
    samples.push({id: newId(), name: stem.slice(0, 200), material: materialOf(stem, first.cells, layout), pick: {...rowsOf(file, first, layout), temperature_column: 0, temperature_unit: "", storage_column: 0, storage_unit: "",
      loss_column: null, loss_unit: "", tan_column: null, time_column: null, time_unit: "", frequency: null, frequency_unit: "", frequency_column: null}, tan_source: "computed", excluded_rows: [], recipe: noRecipe(), included: true, confirmed: false,
      doubts: ["The columns were not recognised. Choose temperature, E′, and E″ or tan δ."]});
  } else if (samples.length || holds.length) for (const s of unread) if (s.sheet !== "Details") notes.push(`Sheet ${s.sheet} of ${file.name} was not used: no temperature, E′, and E″ or tan δ columns were found.`);
  return {samples, holds, notes};
}

// ------------------------------------------------------------------ results and look
/** The flat rows of the engine, with the width of a peak and Mc as rows of their own, and the warnings of the result they belong to. */
export const itemsOf = (a: Analysis, s: Sample): Item[] => { const r = a.results[s.id]; return (r?.rows ?? []).map(q => ({...q, warnings: r.items.find(i => i.label === q.label && i.quantity === q.quantity)?.warnings ?? []})); };
/** Every result that some sample has, in the order they first appear: [label, unit]. */
export const labelsOf = (a: Analysis): [string, string][] => [...new Map(a.samples.flatMap(s => itemsOf(a, s)).map(i => [i.label, i.unit] as [string, string]))];
export type FigureSettings = Style & {plot: "panels" | "combined" | "storage" | "tan" | "bars" | "runs" | "frequencies" | "holds"; show_loss: boolean; log_modulus: boolean; modulus_unit: string; show_peaks: boolean; markers: boolean;
  bar: string; bar_color: string; bar_points: boolean; modulus_axes: {x: AxisText; y: AxisText}; tan_axes: {x: AxisText; y: AxisText}; bar_axes: {x: AxisText; y: AxisText}; samples: Record<string, Partial<Look>>;
  run_quantity: "storage" | "loss" | "tan_delta"; hold_value: "value" | "retention_percent"; hold_time_unit: string; run_axes: {x: AxisText; y: AxisText}; frequency_axes: {x: AxisText; y: AxisText}; hold_axes: {x: AxisText; y: AxisText};
  runs: Record<string, Partial<Look>>; materials: Record<string, Partial<Look>>; holds: Record<string, Partial<Look>>};
export type Dma = Doc<Analysis, FigureSettings>;
export const looks = (doc: Dma): Record<string, Look> => Object.fromEntries(doc.analysis.samples.map((s, i) => [s.id, {color: SERIES_COLORS[i % SERIES_COLORS.length], marker: MARKERS[Math.floor(i / SERIES_COLORS.length) % MARKERS.length],
  label: s.name || `Sample ${i + 1}`, visible: true, ...doc.figure.samples?.[s.id]}]));
const look = (i: number, label: string, own?: Partial<Look>): Look => ({color: SERIES_COLORS[i % SERIES_COLORS.length], marker: MARKERS[i % MARKERS.length], label, visible: true, ...own});
export const runKey = (r: Run) => `${r.sample}:${r.segment}`;
/** The name of a run in the order it was measured, as the engine counts: H1, C1, H2. */
export function runName(a: Analysis, r: Run): string {
  const segments = a.results[r.sample]?.segments ?? [], d = segments[r.segment]?.direction;
  return d ? (d === "heating" ? "H" : "C") + segments.slice(0, r.segment + 1).filter(s => s.direction === d).length : String(r.segment + 1);
}
export const materials = (a: Analysis) => [...new Set(a.samples.filter(s => s.pick.frequency !== null).map(s => s.material.trim()))];
const named = <T,>(all: T[], key: (x: T) => string, label: (x: T) => string, own?: Record<string, Partial<Look>>) => Object.fromEntries(all.map((x, i) => [key(x), look(i, label(x), own?.[key(x)])]));
const HOLD_NAMES = {storage: {tensile: "E′", shear: "G′"}, loss: {tensile: "E″", shear: "G″"}, tan_delta: {tensile: "tan δ", shear: "tan δ"}};
export const signalName = (h: Hold, signal: "storage" | "loss" | "tan_delta") => HOLD_NAMES[signal][h.modulus_kind];
/** The first plot that has something to draw. */
export const firstPlot = (a: Analysis): FigureSettings["plot"] => !a.samples.length && a.holds.length ? "holds" : "panels";

export function figureSettings(doc: Dma, fonts: string[]): FigureSettings & {samples: Record<string, Look>} {
  const f = doc.figure, a = doc.analysis, plot = f.plot ?? firstPlot(a), quantity = f.run_quantity ?? "storage", kept = (f.hold_value ?? "retention_percent") === "retention_percent", held = a.holds.find(h => h.included && h.recipe.signal), labels = labelsOf(doc.analysis).map(l => l[0]), bar = f.bar && labels.includes(f.bar) ? f.bar : labels[0] ?? "";
  return {...baseStyle(f, fonts, plot === "panels" ? 2 : 1), plot, show_loss: f.show_loss ?? false, log_modulus: f.log_modulus ?? true, modulus_unit: f.modulus_unit ?? "MPa", show_peaks: f.show_peaks ?? true, markers: f.markers ?? false,
    bar, bar_color: f.bar_color ?? "#9cc3c4", bar_points: f.bar_points ?? true,
    modulus_axes: {x: axisText("Temperature", f.modulus_axes?.x), y: axisText((f.show_loss ?? false) ? "E′, E″" : "E′", f.modulus_axes?.y)},
    tan_axes: {x: axisText("Temperature", f.tan_axes?.x), y: axisText("tan δ", f.tan_axes?.y)}, bar_axes: {x: axisText("", f.bar_axes?.x), y: axisText(bar, f.bar_axes?.y)}, samples: looks(doc),
    run_quantity: quantity, hold_value: f.hold_value ?? "retention_percent", hold_time_unit: f.hold_time_unit ?? "min",
    run_axes: {x: axisText("Temperature", f.run_axes?.x), y: axisText({storage: "E′", loss: "E″", tan_delta: "tan δ"}[quantity], f.run_axes?.y)}, frequency_axes: {x: axisText("1000 / T", f.frequency_axes?.x), y: axisText("ln(f / Hz)", f.frequency_axes?.y)},
    hold_axes: {x: axisText("Time", f.hold_axes?.x), y: axisText(kept ? "Retention" : held ? signalName(held, held.recipe.signal as "storage") : "", f.hold_axes?.y)},
    runs: named(a.cycles.runs, runKey, r => `${a.samples.find(s => s.id === r.sample)?.name ?? "?"} ${runName(a, r)}`, f.runs), materials: named(materials(a), m => m, m => m || "Samples", f.materials), holds: named(a.holds, h => h.id, h => h.name, f.holds)};
}
export function summary(a: Analysis) {
  const found = a.samples.flatMap(s => stateOf(a, s) === "current" ? itemsOf(a, s).filter(i => i.quantity === "tan_delta_peak_temperature" && i.valid).slice(0, 1) : []).map(i => fmt(i.value));
  if (!a.samples.length && a.holds.length) return `${a.holds.length} hold${a.holds.length === 1 ? "" : "s"}`;
  return found.length ? `Tα ${found.slice(0, 4).join(", ")}${found.length > 4 ? "…" : ""} °C` : `${a.samples.length} sample${a.samples.length === 1 ? "" : "s"}`;
}
