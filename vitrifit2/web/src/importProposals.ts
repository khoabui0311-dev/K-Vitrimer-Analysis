/** Proposals for an import, read from what the file and its name state. Pure functions, no React.
 *
 * A proposal always carries its evidence, and nothing is applied before the researcher accepts it. A name that fits more than one
 * quantity, two units that disagree or two temperatures give a question instead of a value. Units come only from text that states
 * a unit; a column without one stays "not set". Values, rows and header cells are never changed here. */
import {type HeaderLayout, type WbDataset, cellNumber, cellState, columnLetter, commaToPoint} from "./workbookModel.ts";

export type Question = {field: "quantity" | "unit"; text: string};
export type ColumnChoice = {name: string; quantity: string; unit: string; evidence: string[]; questions: Question[];
  /** What the file itself says, kept beside a correction. */ stated: string};
export type TemperatureChoice = {value: string; unit: string; evidence: string; question: string};
export type SampleChoice = {value: string; evidence: string};

// ------------------------------------------------------------------ units
const UNITS = ["s", "min", "h", "°C", "K", "Pa", "kPa", "MPa", "GPa", "Pa·s", "%", "Hz", "rad/s", "N", "mm", "µm", "mg", "µg", "g", "mW", "W",
  "W/g", "mW/mg", "mW/g", "W/kg", "cm⁻¹", "m⁻¹", "AU", "a.u."];
/** Other spellings of the same unit. Case matters for symbols: mPa is not MPa, and S is not s. */
const SPELLINGS: Record<string, string> = {sec: "s", secs: "s", second: "s", seconds: "s", mins: "min", minute: "min", minutes: "min",
  hr: "h", hrs: "h", hour: "h", hours: "h", degC: "°C", "deg C": "°C", "℃": "°C", "ºC": "°C", "cm-1": "cm⁻¹", "cm^-1": "cm⁻¹", "1/cm": "cm⁻¹", um: "µm", "μm": "µm", "μg": "µg"};
const WORDS = new Set(["sec", "secs", "second", "seconds", "mins", "minute", "minutes", "hr", "hrs", "hour", "hours"]);
export function knownUnit(text: string): string | null {
  const t = text.trim().replace(/^[([]\s*(.*?)\s*[)\]]$/, "$1");
  if (UNITS.includes(t)) return t;
  if (Object.hasOwn(SPELLINGS, t)) return SPELLINGS[t];
  return WORDS.has(t.toLowerCase()) ? SPELLINGS[t.toLowerCase()] : null;
}
/** The unit written in a name: "Time (s)", "E [MPa]" or "time_s". Anything else in brackets stays part of the name. */
export function unitInName(header: string): {name: string; unit: string; text: string} | null {
  const m = /^(.+?)\s*(?:\(([^()]+)\)|\[([^[\]]+)\])$/.exec(header.trim()) ?? /^(.+)_([^_\s]+)$/.exec(header.trim());
  const text = m?.[2] ?? m?.[3], unit = text ? knownUnit(text) : null;
  return m && text && unit ? {name: m[1].trim(), unit, text: text.trim()} : null;
}

// ------------------------------------------------------------------ quantities
const TIME = ["s", "min", "h"], STRESS = ["Pa", "kPa", "MPa", "GPa"], RATIO = ["1", "%"];
type Rule = {quantity: string; units: string[]; names: string[]; /** the name counts only together with one of the units */ needsUnit?: boolean};
/** Each name here means one quantity in this app. A general word belongs in UNCLEAR. */
const RULES: Rule[] = [
  {quantity: "Time", units: TIME, names: ["time", "elapsed time", "test time", "step time"]},
  {quantity: "Time", units: TIME, names: ["elapsed"], needsUnit: true},
  {quantity: "Temperature", units: ["°C", "K"], names: ["temperature", "sample temperature"]},
  {quantity: "Relaxation modulus", units: STRESS, names: ["relaxation modulus", "stress relaxation modulus", "g(t)", "e(t)"]},
  {quantity: "Normalized modulus", units: RATIO, names: ["normalized modulus", "normalised modulus"]},
  {quantity: "Storage modulus", units: STRESS, names: ["storage modulus"]},
  {quantity: "Loss modulus", units: STRESS, names: ["loss modulus"]},
  {quantity: "Shear modulus", units: STRESS, names: ["shear modulus"]},
  {quantity: "Tensile modulus", units: STRESS, names: ["tensile modulus"]},
  {quantity: "Loss factor (tan δ)", units: RATIO, names: ["loss factor", "tan δ", "tan delta", "tan(delta)", "tan(δ)"]},
  {quantity: "Angular frequency", units: ["rad/s"], names: ["angular frequency"]},
  {quantity: "Frequency", units: ["Hz"], names: ["frequency"]},
  {quantity: "Wavenumber", units: ["cm⁻¹", "m⁻¹"], names: ["wavenumber", "wavenumbers"]},
  {quantity: "Absorbance", units: ["AU", "a.u.", "1"], names: ["absorbance"]},
  {quantity: "Transmittance", units: ["%", "1"], names: ["transmittance"]},
];
const UNCLEAR: Record<string, string> = {
  modulus: "can be a relaxation, storage, shear or tensile modulus",
  "e": "can be a relaxation, storage or tensile modulus", "g": "can be a relaxation or shear modulus",
  t: "can be time or temperature", temp: "can be a sample, set or furnace temperature",
  stress: "is not a modulus. Relaxation fits need the relaxation modulus",
};
const plain = (name: string) => name.trim().replace(/\s+/g, " ").toLowerCase();
const row = (i: number) => `row ${i + 1}`;

/** One proposal per column, from the names row and the units row that are chosen in the layout. */
export function readColumns(grid: string[][], layout: HeaderLayout): ColumnChoice[] {
  const width = grid.reduce((w, r) => Math.max(w, r.length), 0);
  const cell = (r: number | null, i: number) => r === null ? "" : (grid[r]?.[i] ?? "").trim();
  const out = Array.from({length: width}, (_, i): ColumnChoice => {
    const header = cell(layout.namesRow, i), stated = cell(layout.unitsRow, i), inName = unitInName(header);
    const c: ColumnChoice = {name: header, quantity: "", unit: "", evidence: [], questions: [], stated: ""};
    if (stated) {
      const known = knownUnit(stated);
      if (inName && inName.unit !== known) c.questions.push({field: "unit", text: `The name states ${inName.text}, ${row(layout.unitsRow!)} states ${stated}. Set the unit.`});
      else {
        c.unit = known ?? stated;
        c.evidence.push(`${row(layout.unitsRow!)} states “${stated}”` + (known === stated ? "" : known ? `, written ${known} here` : ", kept as written"));
      }
    } else if (inName) { c.unit = inName.unit; c.evidence.push(`the name states “${inName.text}”` + (inName.text === inName.unit ? "" : `, written ${inName.unit} here`)); }
    if (inName) c.name = inName.name;
    const word = plain(c.name), rule = RULES.find(r => r.names.includes(word) && (!r.needsUnit || r.units.includes(c.unit)));
    if (rule && c.unit && !rule.units.includes(c.unit))
      c.questions.push({field: "quantity", text: `“${c.name}” with the unit ${c.unit} is unclear. ${rule.quantity} uses ${rule.units.join(", ")}.`});
    else if (rule) { c.quantity = rule.quantity; c.evidence.unshift(`the name is “${c.name}”`); }
    else if (Object.hasOwn(UNCLEAR, word)) c.questions.push({field: "quantity", text: `“${c.name}” ${UNCLEAR[word]}. Choose the quantity.`});
    return c;
  });
  // Two columns for one quantity: the file does not say which one is meant.
  for (const quantity of new Set(out.map(c => c.quantity).filter(Boolean))) {
    const same = out.filter(c => c.quantity === quantity);
    if (same.length < 2) continue;
    const letters = same.map(c => columnLetter(out.indexOf(c))).join(" and ");
    for (const c of same) { c.quantity = ""; c.questions.push({field: "quantity", text: `Columns ${letters} could both be ${quantity}. Choose the quantities.`}); }
  }
  for (const c of out) c.stated = c.evidence.join("; ");
  return out;
}
/** A value set by a person or copied from another file, with what this file states still beside it. */
export const changed = (c: ColumnChoice, patch: Partial<ColumnChoice>, reason: string): ColumnChoice => ({...c, ...patch, evidence: [reason, ...(c.stated ? ["in the file: " + c.stated] : [])]});
export const openQuestions = (c: ColumnChoice) => c.questions.filter(q => !c[q.field].trim());

// ------------------------------------------------------------------ temperature and sample
// "160C", "160 °C" or "433K" as its own part of the filename. "5C-min" is a rate, and "A160C" may be a sample code.
const IN_NAME = /(?<![\p{L}\d.,–)\]])([+\-−]?\d+(?:\.\d+)?)(?:\s?(°C|℃|degC)|(C|K))(?![\p{L}\d]|[\s_\-./]*(?:per[\s_-]*)?(?:min|s|sec|h)(?![\p{L}]))/gu;
type Found = {value: string; unit: string; text: string; at: number; end: number; note: string};
export function temperaturesInName(stem: string): Found[] {
  return [...stem.matchAll(IN_NAME)].flatMap(m => {
    // A hyphen that joins a word to a number is a separator, as in "Arrhenius-160C". The note says how it was read.
    const joined = stem[m.index - 1] === "-", before = joined ? stem.slice(0, m.index - 1) : "";
    if (/(?:^|[^\p{L}\d.])\d+(?:\.\d+)?$/u.test(before)) return [];   // "140-160C" may be a range
    const value = m[1].replace(/^\+/, "").replace("−", "-");
    return {value, unit: (m[2] ?? m[3]) === "K" ? "K" : "°C", text: m[0], at: m.index, end: m.index + m[0].length,
      note: joined ? ". The hyphen is read as a separator, not as a minus sign" : ""};
  });
}
const above = (grid: string[][], layout: HeaderLayout) => grid.slice(0, Math.min(layout.namesRow ?? layout.dataRow, layout.unitsRow ?? layout.dataRow, layout.dataRow))
  .map((cells, i) => ({i, cells: cells.map(c => c.trim())}));

/** The temperature that the filename or a line above the table states. A file with a temperature column has no single one. */
export function readTemperature(stem: string, grid: string[][], layout: HeaderLayout, columns: ColumnChoice[]): TemperatureChoice {
  const none = {value: "", unit: "°C", evidence: "", question: ""};
  if (columns.some(c => c.quantity === "Temperature" || /^temp/i.test(c.name))) return none;
  const found = temperaturesInName(stem).map(f => ({value: f.value, unit: f.unit, evidence: `“${f.text}” in the filename${f.note}`}));
  for (const {i, cells} of above(grid, layout)) {
    const key = /^(?:test |set |isothermal )?temperature\s*(?:[([]\s*(.+?)\s*[)\]])?\s*:?$/i.exec(cells[0] ?? "");
    if (!key) continue;
    const joined = /^([+-]?\d+(?:[.,]\d+)?)\s*(\D+)$/.exec(cells[1] ?? ""), text = commaToPoint(joined?.[1] ?? cells[1] ?? "");
    const unit = knownUnit(joined?.[2] ?? key[1] ?? cells[2] ?? "");
    if (cellNumber(text) !== null && (unit === "°C" || unit === "K")) found.push({value: text.trim(), unit, evidence: `${row(i)} states ${text.trim()} ${unit}`});
  }
  if (!found.length) return none;
  const kinds = new Set(found.map(f => Number(f.value) + f.unit));
  if (kinds.size > 1) return {...none, question: `Several temperatures are stated: ${found.map(f => f.evidence).join("; ")}. Enter the test temperature.`};
  return {value: found[0].value, unit: found[0].unit, evidence: found.map(f => f.evidence).join("; "), question: ""};
}
/** The sample a line above the table names, or the filename without its temperature when nothing else has to be left out. */
export function readSample(stem: string, grid: string[][], layout: HeaderLayout): SampleChoice {
  for (const {i, cells} of above(grid, layout))
    if (/^(?:sample|specimen)(?: name| id)?\s*:?$/i.test(cells[0] ?? "") && cells[1] && cells.slice(2).every(c => !c)) return {value: cells[1], evidence: `${row(i)} names it`};
  const found = temperaturesInName(stem);
  if (found.length !== 1) return {value: "", evidence: ""};
  const trim = (s: string) => s.replace(/^[\s_\-–.,]+|[\s_\-–.,]+$/g, ""), before = trim(stem.slice(0, found[0].at)), after = trim(stem.slice(found[0].end));
  const value = before && after ? "" : before || after;
  return /\p{L}/u.test(value) ? {value, evidence: "the filename without its temperature"} : {value: "", evidence: ""};
}

// ------------------------------------------------------------------ what an import keeps and leaves out
export type Facts = {rows: number; data: number; header: number; blank: number; notes: string[]; stop: string};
const cache = new WeakMap<HeaderLayout, {grid: string[][]; facts: Facts}>();
/** Accounts for every row of the file. `notes` need a look at this file; `stop` prevents the import. */
export function importFacts(grid: string[][], layout: HeaderLayout): Facts {
  const old = cache.get(layout);
  if (old?.grid === grid) return old.facts;
  const end = Math.min(layout.endRow ?? grid.length, grid.length), filled = (r: string[]) => r.some(c => c.trim());
  const width = grid.reduce((w, r) => Math.max(w, r.length), 0), point = (c: string) => layout.decimalComma ? commaToPoint(c) : c;
  const skipped: number[] = [], tail: number[] = [];
  let data = 0, header = 0, blank = 0, text = 0, first = "";
  grid.forEach((cells, i) => {
    if (!filled(cells)) blank++;
    else if (i === layout.namesRow || i === layout.unitsRow) header++;
    else if (i < layout.dataRow) skipped.push(i + 1);
    else if (i >= end) tail.push(i + 1);
    else {
      data++;
      cells.forEach((c, j) => { if (cellState(point(c)) === "invalid") { text++; first ||= `row ${i + 1}, column ${columnLetter(j)}: “${c.trim().slice(0, 30)}”`; } });
    }
  });
  const list = (rows: number[]) => (rows.length > 1 ? "Rows " : "Row ") + (rows.length > 4 ? `${rows[0]}–${rows[rows.length - 1]} (${rows.length} rows)` : rows.join(", "));
  const notes: string[] = [];
  if (skipped.length) notes.push(`${list(skipped)} above the data ${skipped.length > 1 ? "are" : "is"} not imported as values. Check that ${skipped.length > 1 ? "they hold" : "it holds"} no measurement.`);
  if (tail.length) notes.push(`${list(tail)} after the table ${tail.length > 1 ? "are" : "is"} not imported.`);
  if (text) notes.push(`${text} cell${text > 1 ? "s are" : " is"} not a number (${first}). Kept as written and shown as a gap.`);
  const at = [layout.namesRow, layout.unitsRow].filter((r): r is number => r !== null);
  const stop = !grid.some(filled) ? "This sheet is empty. Choose another sheet or file." :
    at.length === 2 && at[0] === at[1] ? "Choose different rows for names and units." :
    at.some(r => r >= layout.dataRow) ? "The first data row must follow the names and units rows." :
    !data ? "No data rows were found. Check “Data starts at” and the decimal mark, or export the file again." :
    width < 2 ? "Only one column was found. A dataset needs at least two. Check the column separator of the export." :
    width > 32 ? `The file has ${width} columns. A dataset can be saved with up to 32. Export fewer columns.` : "";
  const facts = {rows: grid.length, data, header, blank, notes, stop};
  cache.set(layout, {grid, facts});
  return facts;
}

/** Applies accepted names, quantities and units. Cells and imported headers stay as they are. */
export const withChoices = (d: WbDataset, columns: ColumnChoice[]): WbDataset => ({...d, columns: d.columns.map((c, i) => columns[i]
  ? {...c, name: columns[i].name.trim(), quantity: columns[i].quantity.trim(), unit: columns[i].unit.trim()} : c)});

// ------------------------------------------------------------------ settings confirmed earlier
/** Settings that a researcher confirmed for exactly these header cells. They are offered again and never applied on their own.
 * Temperatures and sample names belong to one file and are not remembered. */
export type Remembered = {columns: {quantity: string; unit: string}[]; at: string};
type Store = Pick<Storage, "getItem" | "setItem" | "removeItem">;
const KEY = "vitrifit-import-columns", LIMIT = 40;
export const headerKey = (grid: string[][], layout: HeaderLayout) =>
  JSON.stringify([layout.namesRow, layout.unitsRow].map(r => r === null ? null : (grid[r] ?? []).map(c => c.trim())));
const readAll = (store: Store): Record<string, Remembered> => {
  try { const v = JSON.parse(store.getItem(KEY) ?? "{}"); return v && typeof v === "object" && !Array.isArray(v) ? v : {}; } catch { return {}; }
};
const named = (grid: string[][], layout: HeaderLayout) => layout.namesRow !== null && (grid[layout.namesRow] ?? []).some(c => c.trim());
export function remember(store: Store, grid: string[][], layout: HeaderLayout, columns: ColumnChoice[], at: string) {
  if (!named(grid, layout) || !columns.some(c => c.quantity.trim())) return;
  const key = headerKey(grid, layout), {[key]: _, ...others} = readAll(store);
  const entries = [...Object.entries(others), [key, {at, columns: columns.map(c => ({quantity: c.quantity.trim(), unit: c.unit.trim()}))}]].slice(-LIMIT);
  try { store.setItem(KEY, JSON.stringify(Object.fromEntries(entries))); } catch { /* private window or full: not remembered */ }
}
/** Only when it differs from what the file already states, so there is something to choose. */
export function recall(store: Store, grid: string[][], layout: HeaderLayout, columns: ColumnChoice[]): Remembered | null {
  if (!named(grid, layout)) return null;
  const all = readAll(store), key = headerKey(grid, layout), found = Object.hasOwn(all, key) ? all[key] : null;
  if (!Array.isArray(found?.columns) || found.columns.length !== columns.length ||
    !found.columns.every(c => typeof c?.quantity === "string" && typeof c?.unit === "string")) return null;
  return found.columns.some((c, i) => c.quantity !== columns[i].quantity || c.unit !== columns[i].unit) ? found : null;
}
export function forget(store: Store) { try { store.removeItem(KEY); } catch { /* storage disabled */ } }
