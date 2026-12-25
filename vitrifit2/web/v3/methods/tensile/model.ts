/** Tensile tests and what follows from them. Pure functions, no React and no request.
 *
 * `specimenRequest` mirrors `request` in vitrifit3/methods/tensile/specimens.py: a result is current while its own request equals the one of the settings on screen. */
import {MARKERS, SERIES_COLORS, axisText, baseStyle, fmt, same, type AxisText, type Doc, type Look, type ReadFile, type State, type Style} from "../../common.ts";
import {columnsOf, find, materialOf, newId, rowsOf, type Found, type Item} from "../dma/studio.tsx";

export type StressFrom = "force" | "stress";
export type StrainFrom = "length" | "displacement" | "strain";
export type Pick = {source: string; sheet: string | null; first_row: number; last_row: number; decimal_comma: boolean; stress_from: StressFrom; stress_column: number; stress_unit: string;
  strain_from: StrainFrom; strain_column: number; strain_unit: string; time_column: number | null; time_unit: string};
export type Zero = {value: number; unit: string} | {row_id: string} | null;
export type Mechanics = {corrections: {compliance: {value: number; unit: string; signal: string; already_applied: boolean} | null; strain_zero: Zero; stress_zero: Zero; toe: boolean};
  secant: {strain_a: number; strain_b: number; reference: string} | null; tangent: {strain_center: number; half_width: number} | null;
  offset_yield: {offset: number; choose?: number | null; selection?: unknown} | null; observed_yield: {min_drop: number; unit: string} | null};
export type Specimen = {id: string; name: string; material: string; pick: Pick; width_mm: number | null; thickness_mm: number | null; length_mm: number | null; excluded_rows: number[];
  modulus: {strain_low: number; strain_high: number} | null; break_row: number | null; mechanics: Mechanics; included: boolean; doubts: string[]; confirmed: boolean};
export type Part = {curve: {rows: number[]; strain: number[]; stress_pa: number[]}; items: Item[]; methods: Item[]; history?: {kind: string; formula: string; warnings: string[]}[]};
export type Result = {request: unknown; raw: Part; corrected: Part | null; stress_origin: string; strain_origin: string; errors: string[]; warnings: string[]; notes: string[]};
export type StrainWindow = {strain_low: number; strain_high: number};
export type Measures = {strain: "engineering" | "true"; stress: "engineering" | "true"; window: StrainWindow | null};
/** File rows as text, because the engine names rows so. */
export type CycleRows = {start_row: string; peak_row: string; end_row: string | null};
type Stress = {value: number; unit: string} | null;
export type Recipe = {cycles: CycleRows[] | null; reference_stress: Stress; closure_strain_tolerance: number; closure_stress_tolerance: Stress; matched_strain: number | null; peak_strain_tolerance: number; corrections: Mechanics["corrections"] | null};
export type Cyclic = {specimen: Specimen; recipe: Recipe};
export type Cycle = {cycle: number; status: string; start_row: number; peak_row: number; end_row: number | null; peak_strain: number; peak_stress: number; loading_work: number; net_work: number | null; loss_ratio: number | null; warnings: string[];
  residual_strain: {value?: number | null; reason?: string | null}};
export type CyclicResult = {request: unknown; curve: {rows: number[]; raw: {strain: number[]; stress_pa: number[]}; corrected: {strain: number[]; stress_pa: number[]} | null}; stress_origin: string; strain_origin: string;
  analysis: {basis: "raw" | "corrected"; cycles: Cycle[] | null; errors: string[]; warnings: string[]; series: {cycles: {cycle: number; peak_stress_retention?: number | null; softening?: number | null; matched_stress?: number | null; matched_softening?: number | null; matched_reason?: string | null}[]} | null}};
export type Analysis = {specimens: Specimen[]; measures: Measures; basis: "raw" | "corrected"; representatives: Record<string, string>; results: Record<string, Result>;
  cyclic: Cyclic[]; cyclic_results: Record<string, CyclicResult>; cycle_compare: {cycle: number; target_peak_strain: number | null; peak_tolerance: number}};

export const TIMES = ["s", "min", "h"];
export const STRESS: Record<StressFrom, {name: string; units: string[]}> = {force: {name: "Force", units: ["N", "mN", "kN"]}, stress: {name: "Stress", units: ["Pa", "kPa", "MPa", "GPa"]}};
export const STRAIN: Record<StrainFrom, {name: string; units: string[]}> = {length: {name: "Length", units: ["mm", "µm", "m"]}, displacement: {name: "Displacement", units: ["mm", "µm", "m"]},
  strain: {name: "Strain", units: ["%", "mm/mm"]}};
let plain: Mechanics, blank: Recipe;
export const setPlain = (m: Mechanics, r: Recipe) => { plain = m; blank = r; };
export const newAnalysis = (): Analysis => ({specimens: [], measures: {strain: "engineering", stress: "engineering", window: null}, basis: "raw", representatives: {}, results: {},
  cyclic: [], cyclic_results: {}, cycle_compare: {cycle: 1, target_peak_strain: null, peak_tolerance: 0}});
export const asCyclic = (s: Specimen): Cyclic => ({specimen: {...s, modulus: null, break_row: null, mechanics: structuredClone(plain), confirmed: false}, recipe: structuredClone(blank)});
export const asBreak = (c: Cyclic): Specimen => ({...c.specimen, pick: {...c.specimen.pick, time_column: null, time_unit: ""}, confirmed: false});
/** A percentage that was typed, as strain. Rounding keeps 0.7 % at 0.007. */
export const fromPercent = (v: number) => Number((v / 100).toPrecision(12));
export const toPercent = (v: number) => Number((v * 100).toPrecision(12));

export const specimenRequest = (s: Specimen, measures: Measures) => ({pick: s.pick, width_mm: s.width_mm, thickness_mm: s.thickness_mm, length_mm: s.length_mm,
  excluded_rows: [...s.excluded_rows].sort((a, b) => a - b), modulus: s.modulus, break_row: s.break_row, mechanics: s.mechanics, measures});
export function stateOf(a: Analysis, s: Specimen): State {
  const r = a.results[s.id];
  return !r ? "none" : same(r.request, specimenRequest(s, a.measures)) ? "current" : "stale";
}
/** Mirrors `request` in vitrifit3/methods/tensile/cyclic.py. Loading cycles are always measured on the engineering curve. */
export const cyclicRequest = ({specimen: s, recipe}: Cyclic) => ({pick: s.pick, width_mm: s.width_mm, thickness_mm: s.thickness_mm, length_mm: s.length_mm, excluded_rows: [...s.excluded_rows].sort((a, b) => a - b), recipe,
  measures: {strain: "engineering", stress: "engineering"}});
export function cyclicState(a: Analysis, c: Cyclic): State {
  const r = a.cyclic_results[c.specimen.id];
  return !r ? "none" : same(r.request, cyclicRequest(c)) ? "current" : "stale";
}
export const cyclicDone = (a: Analysis, c: Cyclic) => cyclicState(a, c) === "current" && a.cyclic_results[c.specimen.id].analysis.cycles !== null;
export const partOf = (a: Analysis, s: Specimen): Part | null => a.results[s.id]?.[a.basis] ?? null;
export const itemsOf = (a: Analysis, s: Specimen): Item[] => { const p = partOf(a, s); return p ? [...p.items, ...p.methods] : []; };
export const labelsOf = (a: Analysis): [string, string][] => [...new Map(a.specimens.flatMap(s => itemsOf(a, s)).map(i => [i.label, i.unit] as [string, string]))];
export const drawable = (a: Analysis) => a.specimens.some(s => s.included && stateOf(a, s) === "current" && partOf(a, s));
export const corrects = (s: Specimen) => { const c = s.mechanics.corrections; return Boolean(c.compliance || c.strain_zero || c.stress_zero || c.toe); };

export function missing(s: Specimen): string[] {
  const p = s.pick, out = [];
  if (!p.stress_unit) out.push(`${STRESS[p.stress_from].name.toLowerCase()} unit`);
  if (!p.strain_unit) out.push(`${STRAIN[p.strain_from].name.toLowerCase()} unit`);
  if (new Set([p.stress_column, p.strain_column, p.time_column]).size !== 3) out.push("a column of its own for each quantity");
  if (p.time_column !== null && !p.time_unit) out.push("time unit");
  if (p.stress_from === "force" && !s.width_mm) out.push("width");
  if (p.stress_from === "force" && !s.thickness_mm) out.push("thickness");
  if (p.strain_from !== "strain" && !s.length_mm) out.push("initial length");
  return out;
}

const NAMES: Record<StressFrom | StrainFrom, RegExp> = {force: /^((axial |standard )?force|load)\b/i, stress: /^((tensile |engineering |standard )?stress)\b/i, length: /^(length|sample length|grip separation)\b/i,
  displacement: /^(displacement|extension|elongation|crosshead|stroke)\b/i, strain: /^((tensile |engineering )?strain)\b/i};
/** A strain that falls back by more than a fifth of its range before it rises again. */
function turns(values: number[]): boolean {
  const range = values.reduce((a, b) => Math.max(a, b), -Infinity) - values.reduce((a, b) => Math.min(a, b), Infinity);
  let top = -Infinity, low = Infinity;
  for (const v of values) {
    if (low < top && v - low > range / 5 && top - low > range / 5) return true;
    if (v > top) { top = v; low = Infinity; } else low = Math.min(low, v);
  }
  return false;
}
/** The size in mm that the file states in a row such as "Width | 4.43 mm" or "Width (mm) | 4.43". */
function sizeIn(file: ReadFile, name: RegExp): number | null {
  for (const {cells} of file.sheets) for (const r of cells.slice(0, 400)) {
    const label = (r[0] ?? "").trim(), value = (r[1] ?? "").trim(), m = /^([\d.]+(?:e[+-]?\d+)?)\s*(mm)?$/i.exec(value);
    if (m && name.test(label) && (m[2] || /\(mm\)|\[mm\]/i.test(label)) && Number(m[1]) > 0) return Number(m[1]);
  }
  return null;
}
/** The tests of a file. Every column, unit and size is a proposal that the researcher confirms. */
export function propose(file: ReadFile): {specimens: Specimen[]; cyclic: Cyclic[]; notes: string[]} {
  const stem = file.name.replace(/\.[^.]+$/, ""), specimens: Specimen[] = [], cyclic: Cyclic[] = [], notes: string[] = [], data = file.sheets.filter(s => s.sheet !== "Details" && s.cells.length >= 4 && s.cells[0].length >= 2), unread = [];
  const size = {width_mm: sizeIn(file, /^width\b/i), thickness_mm: sizeIn(file, /^thickness\b/i), length_mm: sizeIn(file, /^(initial |gauge |sample )?length\b/i)};
  const trueInFile = file.sheets.some(s => s.cells.slice(0, 400).some(r => /constant volume/i.test(r[0] ?? "") && /^enabled$/i.test((r[1] ?? "").trim())));
  const add = (sheet: typeof data[number], pick: Omit<Pick, "time_column" | "time_unit">, doubts: string[], cells: string[][], layout: Parameters<typeof materialOf>[2], time: Found | null = null) => {
    const s: Specimen = {id: newId(), name: (data.length > 1 ? `${stem} · ${sheet.sheet}` : stem).slice(0, 200),
    material: materialOf(stem, cells, layout), pick: {...pick, time_column: null, time_unit: ""}, ...size, excluded_rows: [], modulus: null, break_row: null, mechanics: structuredClone(plain), included: true, doubts, confirmed: false};
    const strain = cells.slice(layout.dataRow, layout.endRow).map(r => Number(layout.decimalComma ? r[pick.strain_column]?.replace(",", ".") : r[pick.strain_column])).filter(Number.isFinite);
    if (pick.strain_column === pick.stress_column || !turns(strain)) { specimens.push(s); return; }
    cyclic.push(asCyclic({...s, pick: {...pick, time_column: time?.at ?? null, time_unit: time?.unit ?? ""}, doubts: [...doubts, "The strain goes up and down, so this is read as a test with loading cycles."]}));
  };
  for (const sheet of data) {
    const {layout, columns} = columnsOf(sheet.cells), at = Object.fromEntries((Object.keys(NAMES) as (StressFrom | StrainFrom)[]).map(k => [k, find(columns, NAMES[k], k in STRESS ? STRESS[k as StressFrom].units : STRAIN[k as StrainFrom].units)])) as Record<string, Found | null>;
    // The columns that the test machine measured come first. Stress and strain of the file are its own calculation.
    const stress = (["force", "stress"] as const).find(k => at[k]), strain = (["length", "displacement", "strain"] as const).find(k => at[k]), both = at.stress && at.strain, own = both && !(at.force && size.width_mm && size.thickness_mm && size.length_mm && (at.length || at.displacement));
    const use = own ? ["stress", "strain"] as const : [stress, strain] as const;
    if (!use[0] || !use[1]) { unread.push(sheet); continue; }
    const doubts = [];
    if (both) doubts.push(own ? "Stress and strain are taken from the file and read as engineering values. To calculate them, choose force and length." : "Stress and strain are calculated from force and length with the size of the specimen. The file also has its own stress and strain.");
    if (own && trueInFile) doubts.push("TRIOS calculated true stress and strain in this file (“Use constant volume” is on). They are not engineering values. Choose force and length instead.");
    add(sheet, {...rowsOf(file, sheet, layout), stress_from: use[0], stress_column: at[use[0]]!.at, stress_unit: at[use[0]]!.unit, strain_from: use[1], strain_column: at[use[1]]!.at, strain_unit: at[use[1]]!.unit}, doubts, sheet.cells, layout, find(columns, /^(step |test |elapsed )?time\b/i, TIMES));
    for (const n of sheet.notes) if (!notes.includes(n)) notes.push(n);
  }
  if (!specimens.length && !cyclic.length && unread[0]) {
    const {layout} = columnsOf(unread[0].cells);
    add(unread[0], {...rowsOf(file, unread[0], layout), stress_from: "force", stress_column: 0, stress_unit: "", strain_from: "displacement", strain_column: 0, strain_unit: ""}, ["The columns were not recognised. Choose force or stress, and length, displacement or strain."], unread[0].cells, layout);
  } else if (specimens.length || cyclic.length) for (const s of unread) notes.push(`Sheet ${s.sheet} of ${file.name} was not used: no force or stress, and length, displacement or strain columns were found.`);
  return {specimens, cyclic, notes};
}

// ------------------------------------------------------------------ look
export type FigureSettings = Style & {plot: "curves" | "representative" | "bars" | "cyclic"; stress_unit: string; show_break: boolean; markers: boolean; bar: string; bar_color: string; bar_points: boolean;
  curve_axes: {x: AxisText; y: AxisText}; bar_axes: {x: AxisText; y: AxisText}; specimens: Record<string, Partial<Look>>; cyclic: Record<string, Partial<Look>>; only_cycle: number | null};
export type TensileDoc = Doc<Analysis, FigureSettings>;
/** One colour per material when there are several, otherwise one per specimen. */
export function looks(doc: TensileDoc, kind: "specimens" | "cyclic" = "specimens"): Record<string, Look> {
  const all = kind === "cyclic" ? doc.analysis.cyclic.map(c => c.specimen) : doc.analysis.specimens, materials = [...new Set(all.map(s => s.material.trim()))], many = materials.length > 1;
  return Object.fromEntries(all.map((s, i) => { const k = many ? materials.indexOf(s.material.trim()) : i;
    return [s.id, {color: SERIES_COLORS[k % SERIES_COLORS.length], marker: MARKERS[(many ? all.slice(0, i).filter(o => o.material.trim() === s.material.trim()).length : Math.floor(i / SERIES_COLORS.length)) % MARKERS.length],
      label: s.name || `Specimen ${i + 1}`, visible: true, ...doc.figure[kind]?.[s.id]}]; }));
}
export function figureSettings(doc: TensileDoc, fonts: string[]): FigureSettings & {specimens: Record<string, Look>; cyclic: Record<string, Look>} {
  const f = doc.figure, a = doc.analysis, labels = labelsOf(a).map(l => l[0]), bar = f.bar && labels.includes(f.bar) ? f.bar : labels[0] ?? "", plot = f.plot ?? (!a.specimens.length && a.cyclic.length ? "cyclic" : "curves"), say = (m: string, name: string) => m === "true" && plot !== "cyclic" ? `True ${name}` : name[0].toUpperCase() + name.slice(1);
  return {...baseStyle(f, fonts, 1), plot, stress_unit: f.stress_unit ?? "MPa", show_break: f.show_break ?? true, markers: f.markers ?? false, bar, bar_color: f.bar_color ?? "#9cc3c4", bar_points: f.bar_points ?? true,
    curve_axes: {x: axisText(say(a.measures.strain, "strain"), f.curve_axes?.x), y: axisText(say(a.measures.stress, "stress"), f.curve_axes?.y)},
    bar_axes: {x: axisText("", f.bar_axes?.x), y: axisText(bar, f.bar_axes?.y)}, specimens: looks(doc), cyclic: looks(doc, "cyclic"), only_cycle: f.only_cycle ?? null};
}
export function summary(a: Analysis) {
  if (!a.specimens.length && a.cyclic.length) return `${a.cyclic.length} cyclic test${a.cyclic.length === 1 ? "" : "s"}`;
  const found = a.specimens.flatMap(s => stateOf(a, s) === "current" ? itemsOf(a, s).filter(i => i.quantity === "young_modulus" && i.valid).slice(0, 1) : []).map(i => fmt(i.value! / 1e6, 3));
  return found.length ? `E ${found.slice(0, 4).join(", ")}${found.length > 4 ? "…" : ""} MPa` : `${a.specimens.length} specimen${a.specimens.length === 1 ? "" : "s"}`;
}
