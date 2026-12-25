/** Tensile tests and what follows from them. Pure functions, no React and no request.
 *
 * `specimenRequest` mirrors `request` in vitrifit3/methods/tensile/specimens.py: a result is current while its own request equals the one of the settings on screen. */
import {MARKERS, SERIES_COLORS, axisText, baseStyle, fmt, same, type AxisText, type Doc, type Look, type ReadFile, type State, type Style} from "../../common.ts";
import {columnsOf, find, materialOf, newId, rowsOf, type Found, type Item} from "../dma/studio.tsx";

export type StressFrom = "force" | "stress";
export type StrainFrom = "length" | "displacement" | "strain";
export type Pick = {source: string; sheet: string | null; first_row: number; last_row: number; decimal_comma: boolean; stress_from: StressFrom; stress_column: number; stress_unit: string;
  strain_from: StrainFrom; strain_column: number; strain_unit: string};
export type Zero = {value: number; unit: string} | {row_id: string} | null;
export type Mechanics = {corrections: {compliance: {value: number; unit: string; signal: string; already_applied: boolean} | null; strain_zero: Zero; stress_zero: Zero; toe: boolean};
  secant: {strain_a: number; strain_b: number; reference: string} | null; tangent: {strain_center: number; half_width: number} | null;
  offset_yield: {offset: number; choose?: number | null; selection?: unknown} | null; observed_yield: {min_drop: number; unit: string} | null};
export type Specimen = {id: string; name: string; material: string; pick: Pick; width_mm: number | null; thickness_mm: number | null; length_mm: number | null; excluded_rows: number[];
  modulus: {strain_low: number; strain_high: number} | null; break_row: number | null; mechanics: Mechanics; included: boolean; doubts: string[]; confirmed: boolean};
export type Part = {curve: {rows: number[]; strain: number[]; stress_pa: number[]}; items: Item[]; methods: Item[]; history?: {kind: string; formula: string; warnings: string[]}[]};
export type Result = {request: unknown; raw: Part; corrected: Part | null; stress_origin: string; strain_origin: string; errors: string[]; warnings: string[]; notes: string[]};
export type Measures = {strain: "engineering" | "true"; stress: "engineering" | "true"};
export type Analysis = {specimens: Specimen[]; measures: Measures; basis: "raw" | "corrected"; representatives: Record<string, string>; results: Record<string, Result>};

export const STRESS: Record<StressFrom, {name: string; units: string[]}> = {force: {name: "Force", units: ["N", "mN", "kN"]}, stress: {name: "Stress", units: ["Pa", "kPa", "MPa", "GPa"]}};
export const STRAIN: Record<StrainFrom, {name: string; units: string[]}> = {length: {name: "Length", units: ["mm", "µm", "m"]}, displacement: {name: "Displacement", units: ["mm", "µm", "m"]},
  strain: {name: "Strain", units: ["%", "mm/mm"]}};
let plain: Mechanics;
export const setPlain = (m: Mechanics) => { plain = m; };
export const newAnalysis = (): Analysis => ({specimens: [], measures: {strain: "engineering", stress: "engineering"}, basis: "raw", representatives: {}, results: {}});
/** A percentage that was typed, as strain. Rounding keeps 0.7 % at 0.007. */
export const fromPercent = (v: number) => Number((v / 100).toPrecision(12));
export const toPercent = (v: number) => Number((v * 100).toPrecision(12));

export const specimenRequest = (s: Specimen, measures: Measures) => ({pick: s.pick, width_mm: s.width_mm, thickness_mm: s.thickness_mm, length_mm: s.length_mm,
  excluded_rows: [...s.excluded_rows].sort((a, b) => a - b), modulus: s.modulus, break_row: s.break_row, mechanics: s.mechanics, measures});
export function stateOf(a: Analysis, s: Specimen): State {
  const r = a.results[s.id];
  return !r ? "none" : same(r.request, specimenRequest(s, a.measures)) ? "current" : "stale";
}
export const partOf = (a: Analysis, s: Specimen): Part | null => a.results[s.id]?.[a.basis] ?? null;
export const itemsOf = (a: Analysis, s: Specimen): Item[] => { const p = partOf(a, s); return p ? [...p.items, ...p.methods] : []; };
export const labelsOf = (a: Analysis): [string, string][] => [...new Map(a.specimens.flatMap(s => itemsOf(a, s)).map(i => [i.label, i.unit] as [string, string]))];
export const drawable = (a: Analysis) => a.specimens.some(s => s.included && stateOf(a, s) === "current" && partOf(a, s));
export const corrects = (s: Specimen) => { const c = s.mechanics.corrections; return Boolean(c.compliance || c.strain_zero || c.stress_zero || c.toe); };

export function missing(s: Specimen): string[] {
  const p = s.pick, out = [];
  if (!p.stress_unit) out.push(`${STRESS[p.stress_from].name.toLowerCase()} unit`);
  if (!p.strain_unit) out.push(`${STRAIN[p.strain_from].name.toLowerCase()} unit`);
  if (p.stress_column === p.strain_column) out.push("two different columns");
  if (p.stress_from === "force" && !s.width_mm) out.push("width");
  if (p.stress_from === "force" && !s.thickness_mm) out.push("thickness");
  if (p.strain_from !== "strain" && !s.length_mm) out.push("initial length");
  return out;
}

const NAMES: Record<StressFrom | StrainFrom, RegExp> = {force: /^((axial |standard )?force|load)\b/i, stress: /^((tensile |engineering |standard )?stress)\b/i, length: /^(length|sample length|grip separation)\b/i,
  displacement: /^(displacement|extension|elongation|crosshead|stroke)\b/i, strain: /^((tensile |engineering )?strain)\b/i};
/** The size in mm that the file states in a row such as "Width | 4.43 mm" or "Width (mm) | 4.43". */
function sizeIn(file: ReadFile, name: RegExp): number | null {
  for (const {cells} of file.sheets) for (const r of cells.slice(0, 400)) {
    const label = (r[0] ?? "").trim(), value = (r[1] ?? "").trim(), m = /^([\d.]+(?:e[+-]?\d+)?)\s*(mm)?$/i.exec(value);
    if (m && name.test(label) && (m[2] || /\(mm\)|\[mm\]/i.test(label)) && Number(m[1]) > 0) return Number(m[1]);
  }
  return null;
}
/** The tests of a file. Every column, unit and size is a proposal that the researcher confirms. */
export function propose(file: ReadFile): {specimens: Specimen[]; notes: string[]} {
  const stem = file.name.replace(/\.[^.]+$/, ""), specimens: Specimen[] = [], notes: string[] = [], data = file.sheets.filter(s => s.sheet !== "Details" && s.cells.length >= 4 && s.cells[0].length >= 2), unread = [];
  const size = {width_mm: sizeIn(file, /^width\b/i), thickness_mm: sizeIn(file, /^thickness\b/i), length_mm: sizeIn(file, /^(initial |gauge |sample )?length\b/i)};
  const trueInFile = file.sheets.some(s => s.cells.slice(0, 400).some(r => /constant volume/i.test(r[0] ?? "") && /^enabled$/i.test((r[1] ?? "").trim())));
  const add = (sheet: typeof data[number], pick: Pick, doubts: string[], cells: string[][], layout: Parameters<typeof materialOf>[2]) => specimens.push({id: newId(), name: (data.length > 1 ? `${stem} · ${sheet.sheet}` : stem).slice(0, 200),
    material: materialOf(stem, cells, layout), pick, ...size, excluded_rows: [], modulus: null, break_row: null, mechanics: structuredClone(plain), included: true, doubts, confirmed: false});
  for (const sheet of data) {
    const {layout, columns} = columnsOf(sheet.cells), at = Object.fromEntries((Object.keys(NAMES) as (StressFrom | StrainFrom)[]).map(k => [k, find(columns, NAMES[k], k in STRESS ? STRESS[k as StressFrom].units : STRAIN[k as StrainFrom].units)])) as Record<string, Found | null>;
    // The columns that the test machine measured come first. Stress and strain of the file are its own calculation.
    const stress = (["force", "stress"] as const).find(k => at[k]), strain = (["length", "displacement", "strain"] as const).find(k => at[k]), both = at.stress && at.strain, own = both && !(at.force && size.width_mm && size.thickness_mm && size.length_mm && (at.length || at.displacement));
    const use = own ? ["stress", "strain"] as const : [stress, strain] as const;
    if (!use[0] || !use[1]) { unread.push(sheet); continue; }
    const doubts = [];
    if (both) doubts.push(own ? "Stress and strain are taken from the file and read as engineering values. To calculate them, choose force and length." : "Stress and strain are calculated from force and length with the size of the specimen. The file also has its own stress and strain.");
    if (own && trueInFile) doubts.push("TRIOS calculated true stress and strain in this file (“Use constant volume” is on). They are not engineering values. Choose force and length instead.");
    add(sheet, {...rowsOf(file, sheet, layout), stress_from: use[0], stress_column: at[use[0]]!.at, stress_unit: at[use[0]]!.unit, strain_from: use[1], strain_column: at[use[1]]!.at, strain_unit: at[use[1]]!.unit}, doubts, sheet.cells, layout);
    for (const n of sheet.notes) if (!notes.includes(n)) notes.push(n);
  }
  if (!specimens.length && unread[0]) {
    const {layout} = columnsOf(unread[0].cells);
    add(unread[0], {...rowsOf(file, unread[0], layout), stress_from: "force", stress_column: 0, stress_unit: "", strain_from: "displacement", strain_column: 0, strain_unit: ""}, ["The columns were not recognised. Choose force or stress, and length, displacement or strain."], unread[0].cells, layout);
  } else if (specimens.length) for (const s of unread) notes.push(`Sheet ${s.sheet} of ${file.name} was not used: no force or stress, and length, displacement or strain columns were found.`);
  return {specimens, notes};
}

// ------------------------------------------------------------------ look
export type FigureSettings = Style & {plot: "curves" | "representative" | "bars"; stress_unit: string; show_break: boolean; markers: boolean; bar: string; bar_color: string; bar_points: boolean;
  curve_axes: {x: AxisText; y: AxisText}; bar_axes: {x: AxisText; y: AxisText}; specimens: Record<string, Partial<Look>>};
export type TensileDoc = Doc<Analysis, FigureSettings>;
/** One colour per material when there are several, otherwise one per specimen. */
export function looks(doc: TensileDoc): Record<string, Look> {
  const all = doc.analysis.specimens, materials = [...new Set(all.map(s => s.material.trim()))], many = materials.length > 1;
  return Object.fromEntries(all.map((s, i) => { const k = many ? materials.indexOf(s.material.trim()) : i;
    return [s.id, {color: SERIES_COLORS[k % SERIES_COLORS.length], marker: MARKERS[(many ? all.slice(0, i).filter(o => o.material.trim() === s.material.trim()).length : Math.floor(i / SERIES_COLORS.length)) % MARKERS.length],
      label: s.name || `Specimen ${i + 1}`, visible: true, ...doc.figure.specimens?.[s.id]}]; }));
}
export function figureSettings(doc: TensileDoc, fonts: string[]): FigureSettings & {specimens: Record<string, Look>} {
  const f = doc.figure, a = doc.analysis, labels = labelsOf(a).map(l => l[0]), bar = f.bar && labels.includes(f.bar) ? f.bar : labels[0] ?? "", say = (m: string, name: string) => m === "true" ? `True ${name}` : name[0].toUpperCase() + name.slice(1);
  return {...baseStyle(f, fonts, 1), plot: f.plot ?? "curves", stress_unit: f.stress_unit ?? "MPa", show_break: f.show_break ?? true, markers: f.markers ?? false, bar, bar_color: f.bar_color ?? "#9cc3c4", bar_points: f.bar_points ?? true,
    curve_axes: {x: axisText(say(a.measures.strain, "strain"), f.curve_axes?.x), y: axisText(say(a.measures.stress, "stress"), f.curve_axes?.y)},
    bar_axes: {x: axisText("", f.bar_axes?.x), y: axisText(bar, f.bar_axes?.y)}, specimens: looks(doc)};
}
export function summary(a: Analysis) {
  const found = a.specimens.flatMap(s => stateOf(a, s) === "current" ? itemsOf(a, s).filter(i => i.quantity === "young_modulus" && i.valid).slice(0, 1) : []).map(i => fmt(i.value! / 1e6, 3));
  return found.length ? `E ${found.slice(0, 4).join(", ")}${found.length > 4 ? "…" : ""} MPa` : `${a.specimens.length} specimen${a.specimens.length === 1 ? "" : "s"}`;
}
