/** A DMA analysis and what follows from it. Pure functions, no React and no request.
 *
 * `sampleRequest` mirrors `request` in vitrifit3/methods/dma/samples.py: a result is current while its own request equals the one of the settings on screen. */
import {SERIES_COLORS, MARKERS, axisText, baseStyle, fmt, same, type AxisText, type Doc, type Look, type ReadFile, type State, type Style} from "../../common.ts";
import {columnsOf, find, materialOf, newId, rowsOf, type Item} from "./studio.tsx";

export type Pick = {source: string; sheet: string | null; first_row: number; last_row: number; decimal_comma: boolean; temperature_column: number; temperature_unit: string;
  storage_column: number; storage_unit: string; loss_column: number | null; loss_unit: string; tan_column: number | null; time_column: number | null; time_unit: string};
export type Peak = {label: string; t_low: number; t_high: number};
export type Modulus = {mode: "point" | "window"; temperature_c: number | null; t_low: number | null; t_high: number | null};
export type Recipe = {segment: number; reversal_threshold_c: number; peaks: Peak[]; loss_peaks: Peak[]; onset: {glassy: [number, number]; transition: [number, number]} | null;
  glassy_modulus: Modulus | null; rubbery_modulus: Modulus | null; density_g_cm3: number | null; peak_shape_baseline: "zero" | "linear"};
export type Sample = {id: string; name: string; material: string; pick: Pick; tan_source: "computed" | "measured"; excluded_rows: number[]; recipe: Recipe; included: boolean;
  doubts: string[]; confirmed: boolean};
export type Segment = {index: number; direction: string; temperature_min_c: number; temperature_max_c: number; row_start: number; row_end: number};
export type Result = {request: unknown; curve: {rows: number[]; temperature_c: number[]; storage_pa: number[]; loss_pa: number[]; tan_delta: number[]}; segment: Segment; segments: Segment[];
  candidates: {temperature_c: number; tan_delta: number; prominence: number; suggested_window_c: [number, number]}[]; items: Item[]; rows: Item[]; errors: string[]; warnings: string[]; loss_origin: string};
export type Analysis = {samples: Sample[]; results: Record<string, Result>};

export const TEMPERATURE = ["°C", "K"], MODULI = ["Pa", "kPa", "MPa", "GPa"], TIMES = ["s", "min", "h"];
export const noRecipe = (): Recipe => ({segment: 0, reversal_threshold_c: 2, peaks: [], loss_peaks: [], onset: null, glassy_modulus: null, rubbery_modulus: null, density_g_cm3: null, peak_shape_baseline: "zero"});

export const sampleRequest = (s: Sample) => ({pick: s.pick, tan_source: s.tan_source, excluded_rows: [...s.excluded_rows].sort((a, b) => a - b), recipe: s.recipe});
export function stateOf(a: Analysis, s: Sample): State {
  const r = a.results[s.id];
  return !r ? "none" : same(r.request, sampleRequest(s)) ? "current" : "stale";
}
export const drawable = (a: Analysis) => a.samples.some(s => s.included && stateOf(a, s) === "current");
export function missing(s: Sample): string[] {
  const p = s.pick, used = [p.temperature_column, p.storage_column, p.loss_column, p.tan_column, p.time_column].filter(c => c !== null), out = [];
  if (!p.temperature_unit) out.push("temperature unit");
  if (!p.storage_unit) out.push("E′ unit");
  if (p.loss_column !== null && !p.loss_unit) out.push("E″ unit");
  if (p.time_column !== null && !p.time_unit) out.push("time unit");
  if (p.loss_column === null && p.tan_column === null) out.push("E″ or tan δ column");
  if (new Set(used).size !== used.length) out.push("a column of its own for each quantity");
  return out;
}

const STORAGE = /^(storage mod|e['′’`](?!['′’`])|e_?prime$|e1$)/i, LOSS = /^(loss mod|e(''|″|′′|"|’’)|e_?double)/i, TAN = /^(tan|loss factor|damping)/i, HEAT = /^(sample |furnace |oven )?temp|^t$/i, TIME = /^(step |test |elapsed |segment )?time/i;
/** The ramps of a file. Every column and unit is a proposal that the researcher confirms. */
export function propose(file: ReadFile): {samples: Sample[]; notes: string[]} {
  const stem = file.name.replace(/\.[^.]+$/, ""), samples: Sample[] = [], notes: string[] = [], several = file.sheets.length > 1, unread = [];
  for (const sheet of file.sheets) {
    if (sheet.cells.length < 4 || sheet.cells[0].length < 2) continue;
    const {layout, columns} = columnsOf(sheet.cells);
    const temperature = find(columns, HEAT, TEMPERATURE), storage = find(columns, STORAGE, MODULI), loss = find(columns, LOSS, MODULI), tan = find(columns, TAN, []), time = find(columns, TIME, TIMES);
    if (!temperature || !storage || !loss && !tan) { unread.push(sheet); continue; }
    const doubts = [], values = sheet.cells.slice(layout.dataRow, layout.endRow).map(r => Number(r[temperature.at])).filter(Number.isFinite);
    if (values.length && values.reduce((a, b) => Math.max(a, b)) - values.reduce((a, b) => Math.min(a, b)) < 5) doubts.push("The temperature changes by less than 5 °C, so this may not be a temperature ramp.");
    samples.push({id: newId(), name: (several && file.sheets.filter(s => s.sheet !== "Details").length > 1 ? `${stem} · ${sheet.sheet}` : stem).slice(0, 200), material: materialOf(stem, sheet.cells, layout),
      pick: {...rowsOf(file, sheet, layout), temperature_column: temperature.at, temperature_unit: temperature.unit, storage_column: storage.at, storage_unit: storage.unit, loss_column: loss?.at ?? null, loss_unit: loss?.unit ?? "",
        tan_column: tan?.at ?? null, time_column: time?.at ?? null, time_unit: time?.unit ?? ""},
      tan_source: loss ? "computed" : "measured", excluded_rows: [], recipe: noRecipe(), included: true, doubts, confirmed: false});
    for (const n of sheet.notes) if (!notes.includes(n)) notes.push(n);
  }
  const first = unread.find(s => s.sheet !== "Details");
  if (!samples.length && first) {
    const {layout} = columnsOf(first.cells);
    samples.push({id: newId(), name: stem.slice(0, 200), material: materialOf(stem, first.cells, layout), pick: {...rowsOf(file, first, layout), temperature_column: 0, temperature_unit: "", storage_column: 0, storage_unit: "",
      loss_column: null, loss_unit: "", tan_column: null, time_column: null, time_unit: ""}, tan_source: "computed", excluded_rows: [], recipe: noRecipe(), included: true, confirmed: false,
      doubts: ["The columns were not recognised. Choose temperature, E′, and E″ or tan δ."]});
  } else if (samples.length) for (const s of unread) if (s.sheet !== "Details") notes.push(`Sheet ${s.sheet} of ${file.name} was not used: no temperature, E′, and E″ or tan δ columns were found.`);
  return {samples, notes};
}

// ------------------------------------------------------------------ results and look
/** The flat rows of the engine, with the width of a peak and Mc as rows of their own, and the warnings of the result they belong to. */
export const itemsOf = (a: Analysis, s: Sample): Item[] => { const r = a.results[s.id]; return (r?.rows ?? []).map(q => ({...q, warnings: r.items.find(i => i.label === q.label && i.quantity === q.quantity)?.warnings ?? []})); };
/** Every result that some sample has, in the order they first appear: [label, unit]. */
export const labelsOf = (a: Analysis): [string, string][] => [...new Map(a.samples.flatMap(s => itemsOf(a, s)).map(i => [i.label, i.unit] as [string, string]))];
export type FigureSettings = Style & {plot: "panels" | "combined" | "storage" | "tan" | "bars"; show_loss: boolean; log_modulus: boolean; modulus_unit: string; show_peaks: boolean; markers: boolean;
  bar: string; bar_color: string; bar_points: boolean; modulus_axes: {x: AxisText; y: AxisText}; tan_axes: {x: AxisText; y: AxisText}; bar_axes: {x: AxisText; y: AxisText}; samples: Record<string, Partial<Look>>};
export type Dma = Doc<Analysis, FigureSettings>;
export const looks = (doc: Dma): Record<string, Look> => Object.fromEntries(doc.analysis.samples.map((s, i) => [s.id, {color: SERIES_COLORS[i % SERIES_COLORS.length], marker: MARKERS[Math.floor(i / SERIES_COLORS.length) % MARKERS.length],
  label: s.name || `Sample ${i + 1}`, visible: true, ...doc.figure.samples?.[s.id]}]));
export function figureSettings(doc: Dma, fonts: string[]): FigureSettings & {samples: Record<string, Look>} {
  const f = doc.figure, plot = f.plot ?? "panels", labels = labelsOf(doc.analysis).map(l => l[0]), bar = f.bar && labels.includes(f.bar) ? f.bar : labels[0] ?? "";
  return {...baseStyle(f, fonts, plot === "panels" ? 2 : 1), plot, show_loss: f.show_loss ?? false, log_modulus: f.log_modulus ?? true, modulus_unit: f.modulus_unit ?? "MPa", show_peaks: f.show_peaks ?? true, markers: f.markers ?? false,
    bar, bar_color: f.bar_color ?? "#9cc3c4", bar_points: f.bar_points ?? true,
    modulus_axes: {x: axisText("Temperature", f.modulus_axes?.x), y: axisText((f.show_loss ?? false) ? "E′, E″" : "E′", f.modulus_axes?.y)},
    tan_axes: {x: axisText("Temperature", f.tan_axes?.x), y: axisText("tan δ", f.tan_axes?.y)}, bar_axes: {x: axisText("", f.bar_axes?.x), y: axisText(bar, f.bar_axes?.y)}, samples: looks(doc)};
}
export function summary(a: Analysis) {
  const found = a.samples.flatMap(s => stateOf(a, s) === "current" ? itemsOf(a, s).filter(i => i.quantity === "tan_delta_peak_temperature" && i.valid).slice(0, 1) : []).map(i => fmt(i.value));
  return found.length ? `Tα ${found.slice(0, 4).join(", ")}${found.length > 4 ? "…" : ""} °C` : `${a.samples.length} sample${a.samples.length === 1 ? "" : "s"}`;
}
