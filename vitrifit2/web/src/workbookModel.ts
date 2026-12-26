/** WB-01: Workbook model. Pure functions only (no React), shared by Quick Analysis and Research.
 *
 * A workbook holds several datasets. Each dataset is a grid of cell TEXT exactly as typed, pasted or read, plus
 * explicit column metadata (name, physical quantity, unit). Nothing is inferred: a quantity or unit is whatever the
 * researcher entered, and an empty one stays "not set". Cells that are not one finite number are shown as invalid
 * and plotted as gaps. Strict numeric CSV v1 remains available for complete tables. */
import type {PlotDataset} from "./axisControls.ts";
import type {PlotDraft} from "./genericPlot.ts";
import type {StoredPrep} from "./relaxationSeries.ts";

export type WbColumn = {key: string; name: string; quantity: string; unit: string};
export type WbPlot = {x: string | null; y: string[]; y2: string[]};
export type WbSaved = {id: string; title: string; sampleId: string; dataset_sha256: string; created_at: string};
export type WorkbookSource = {name: string; sheet: string | null; sha256: string};
export type WbDataset = {key: string; title: string; columns: WbColumn[]; cells: string[][]; plot: WbPlot;
  datasetId?: string; file?: WorkbookSource; sourceBase64?: string;
  /** Header cells as imported, by column key. Renaming a column or choosing a unit never changes them. */
  headers?: Record<string, string[]>;
  logX?: boolean; logY?: boolean; overlays?: string[];
  source: string; saved: WbSaved | null; dirty: boolean; rev: number;
  /** Counts inserted and deleted rows, so that settings given as row numbers are not applied to other rows. */
  rowsRev?: number;
  /** Counts, by column key, the block pastes that changed existing cells: the column then holds other measurements. */
  pasted?: Record<string, number>;
  /** Sample name accepted at import. Used as a suggestion in this session, not stored with the dataset. */
  sampleName?: string};
export type Workbook = {datasets: WbDataset[]; active: string; plotDraft?: PlotDraft;
  /** Typed relaxation settings by dataset key. They stay with the sheets in this browser tab. */
  relaxation?: Record<string, StoredPrep>};
export type ContractColumn = {id: string; name: string; unit: string; quantity?: string};
export type ContractDataset = {format: string; columns: ContractColumn[]; rows: (number | null | string)[][];
  workbook?: {id: string; source?: WorkbookSource; headers?: Record<string, string[]>}; display: {x: string; y1: string; y2: string | null}};

export const NO_UNIT = "unit not set";
export const TEMPLATE_MAGIC = "#vitrifit-numeric-template";
export const QUANTITY_SUGGESTIONS = ["Time", "Temperature", "Relaxation modulus", "Normalized modulus", "Storage modulus",
  "Shear modulus", "Tensile modulus", "Dimensionless",
  "Loss modulus", "Loss factor (tan δ)", "Complex viscosity", "Angular frequency", "Frequency", "Stress", "Strain",
  "Force", "Displacement", "Length", "Mass", "Mass loss", "Heat flow", "Mass-normalized heat flow", "Wavenumber", "Absorbance", "Transmittance", "Arbitrary intensity",
  "Relative mass", "Mass percentage", "DTG"];
export const UNIT_SUGGESTIONS = ["s", "min", "h", "°C", "K", "Pa", "kPa", "MPa", "GPa", "Pa·s", "1", "%", "Hz", "rad/s",
  "N", "mm", "µm", "mg", "g", "mW", "W", "W/g", "mW/mg", "mW/g", "W/kg", "cm⁻¹", "m⁻¹", "AU", "a.u.",
  "µg", "mg/°C", "%/°C", "mg/s", "%/s", "mg/min", "%/min", "fraction"];

const NUMBER = /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/;
let counter = 0;
export const newKey = (prefix: string) => `${prefix}${Date.now().toString(36)}${(++counter).toString(36)}${Math.random().toString(36).slice(2, 6)}`;

/** The same grammar as the server contract: one finite decimal number, surrounding spaces ignored. */
export function cellNumber(text: string): number | null {
  const t = text.trim();
  if (!NUMBER.test(t)) return null;
  const v = Number(t);
  return Number.isFinite(v) ? v : null;
}
export type CellState = "number" | "blank" | "invalid";
export const cellState = (text: string): CellState => text.trim() === "" ? "blank" : cellNumber(text) === null ? "invalid" : "number";
export const columnLetter = (i: number) => { let s = "", n = i + 1; while (n > 0) { const m = (n - 1) % 26; s = String.fromCharCode(65 + m) + s; n = Math.floor((n - 1) / 26); } return s; };
export const columnLabel = (c: WbColumn, i: number) => c.name.trim() || `Column ${columnLetter(i)}`;

export function emptyDataset(title: string, nCols = 2, nRows = 10): WbDataset {
  const columns = Array.from({length: nCols}, () => ({key: newKey("k"), name: "", quantity: "", unit: ""}));
  return {key: newKey("d"), title, columns, cells: Array.from({length: nRows}, () => columns.map(() => "")),
    plot: {x: columns[0].key, y: [columns[1].key], y2: []}, source: "New dataset", saved: null, dirty: false, rev: 0};
}

// ------------------------------------------------------------------ text grid (paste / file) -> dataset
/** Clipboard text from Excel / Origin: tab-separated (comma only when the text has no tab), one row per line. */
export function parseClipboard(text: string): string[][] {
  const lines = text.replace(/\r\n?/g, "\n").split("\n");
  while (lines.length && lines[lines.length - 1] === "") lines.pop();
  const sep = text.includes("\t") ? "\t" : text.includes(";") && !text.includes(",") ? ";" : ",";
  const rows = lines.map(l => sep === "," ? splitCsvLine(l) : l.split(sep));
  const width = rows.reduce((w, row) => Math.max(w, row.length), 0);
  return rows.map(r => [...r, ...Array(width - r.length).fill("")]);
}
function splitCsvLine(line: string): string[] {
  const out: string[] = []; let cur = "", quoted = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (quoted) { if (ch === '"' && line[i + 1] === '"') { cur += '"'; i++; } else if (ch === '"') quoted = false; else cur += ch; }
    else if (ch === '"' && cur === "") quoted = true;
    else if (ch === ",") { out.push(cur); cur = ""; }
    else cur += ch;
  }
  out.push(cur); return out;
}

/** Header layout of an imported grid; every choice is shown to and changeable by the researcher. */
export type HeaderLayout = {namesRow: number | null; unitsRow: number | null; dataRow: number; splitUnits: boolean;
  /** One past the last data row. Later rows are not imported; the import step says so. */
  endRow?: number;
  decimalComma?: boolean};
const COMMA_NUMBER = /^[+-]?\d*,\d+(?:[eE][+-]?\d+)?$/;
export const commaToPoint = (c: string) => COMMA_NUMBER.test(c.trim()) ? c.replace(",", ".") : c;
const pointGrid = (grid: string[][], on?: boolean) => on ? grid.map(r => r.map(commaToPoint)) : grid;
const numbers = (r: string[]) => r.filter(c => cellState(c) === "number").length;
const firstCell = (r: string[]) => r.find(c => c.trim()) ?? "";
const isTextRow = (row: string[]) => row.some(c => cellState(c) === "invalid");
/** Suggests where names, units and data start: leading rows containing text are header rows. The suggestion is
 * only structural (which row) -- it never assigns a quantity or a unit that is not written in the file. */
export function suggestLayout(source: string[][]): HeaderLayout {
  // Decimal commas only when some cells need them and no cell uses a decimal point.
  const decimalComma = source.some(r => r.some(c => COMMA_NUMBER.test(c.trim()))) && !source.some(r => r.some(c => /^[+-]?\d*\.\d+$/.test(c.trim())));
  const grid = pointGrid(source, decimalComma), layout = headerRows(grid);
  // Text after the last row with two numbers, such as an instrument information block, is proposed as not imported.
  let last = grid.length;
  while (last > layout.dataRow && numbers(grid[last - 1]) < 2) last--;
  const tail = grid.slice(last).find(r => r.some(c => c.trim()));
  const cut = last > layout.dataRow && tail && cellState(firstCell(tail)) === "invalid";
  return {...layout, ...(cut ? {endRow: last} : {}), ...(decimalComma ? {decimalComma} : {})};
}
/** A row of values with a name in a text column, such as a sample or a batch: that column holds text down to the last row.
 * Beside two or more numbers it may hold a few numbers further down, such as a note "5" among words. */
function isNamedValues(grid: string[][], i: number) {
  const later = grid.slice(i + 1).filter(r => r.some(c => c.trim())), found = numbers(grid[i]);
  return found > 0 && later.length > 0 && grid[i].every((c, j) => {
    if (cellState(c) !== "invalid") return true;
    const filled = later.filter(r => r[j]?.trim()), text = filled.filter(r => cellState(r[j]) === "invalid").length;
    return text > 0 && (text === filled.length || found > 1 && text * 2 > filled.length);
  });
}
function headerRows(grid: string[][]): HeaderLayout {
  if (grid[0]?.[0]?.trim() === TEMPLATE_MAGIC) return {namesRow: 1, unitsRow: 2, dataRow: 3, splitUnits: false};
  let lead = 0;
  while (lead < grid.length && lead < 6 && isTextRow(grid[lead]) && !isNamedValues(grid, lead)) lead++;
  if (lead === 0) return {namesRow: null, unitsRow: null, dataRow: 0, splitUnits: false};
  if (lead === 1) return {namesRow: 0, unitsRow: null, dataRow: 1, splitUnits: false};
  // Instrument sheets put a single title cell above the names and units.
  const filled = (r: string[]) => r.filter(c => c.trim()).length;
  if (lead === 6) {
    // A longer metadata block: the table starts at the first of three consecutive numeric rows.
    const start = grid.findIndex((_, i) => i >= 6 && [0, 1, 2].every(k => i + k < grid.length && numbers(grid[i + k]) > 1 && !isTextRow(grid[i + k])));
    if (start > 6) {
      const above = grid[start - 1];
      return {namesRow: filled(above) > 1 && above.every(c => cellState(c) !== "number") ? start - 1 : null, unitsRow: null, dataRow: start, splitUnits: false};
    }
  }
  if (lead === 3 && filled(grid[0]) === 1 && filled(grid[1]) > 1) return {namesRow: 1, unitsRow: 2, dataRow: 3, splitUnits: false};
  return {namesRow: 0, unitsRow: 1, dataRow: lead, splitUnits: false};   // e.g. Origin: long name, units, comments
}
const UNIT_IN_NAME = /^(.*?)\s*[([]\s*([^()[\]]+?)\s*[)\]]\s*$/;
/** "Time (s)" -> {name: "Time", unit: "s"}; only used when the researcher ticks the option. */
export function splitNameUnit(header: string): {name: string; unit: string} | null {
  const m = UNIT_IN_NAME.exec(header.trim());
  return m && m[1].trim() ? {name: m[1].trim(), unit: m[2].trim()} : null;
}
export const hasUnitsInNames = (grid: string[][], layout: HeaderLayout) =>
  layout.namesRow !== null && (grid[layout.namesRow] ?? []).some(h => splitNameUnit(h) !== null);

/** At least two numeric cells in one row, so not an instrument details sheet. */
export const hasTable = (grid: string[][]) => grid.some(r => r.filter(c => cellState(c) === "number").length > 1);
/** Appends data rows of sheets whose names and units are identical. Each sheet keeps its own row range in the label. */
export function appendSheets(parts: {sheet: string; grid: string[][]}[], layout: HeaderLayout) {
  const head = (g: string[][]) => JSON.stringify([layout.namesRow, layout.unitsRow].map(i => i === null ? null : (g[i] ?? []).map(c => c.trim())));
  const used = parts.filter((p, i) => i === 0 || (hasTable(p.grid) && head(p.grid) === head(parts[0].grid)));
  let at = 0;
  const label = used.map(p => { const n = p.grid.length - layout.dataRow; const text = `${p.sheet} [${at + 1}–${at + n}]`; at += n; return text; }).join(" + ");
  return {count: used.length, label, grid: used.flatMap((p, i) => i ? p.grid.slice(layout.dataRow) : p.grid)};
}

/** The header cells of each column: every text cell from the names row down to the data, also when its row was not
 * chosen as units or has no other cell. Without a names row, the two rows above the data are read.
 * Skipping a stated unit must not lose it. */
function importedHeaders(grid: string[][], {namesRow, unitsRow, dataRow}: HeaderLayout, width: number): string[][] {
  const first = namesRow ?? unitsRow ?? Math.max(0, dataRow - 2);
  return Array.from({length: width}, (_, i) => {
    const cells: string[] = [];
    for (let r = first; r < Math.max(dataRow, (unitsRow ?? 0) + 1) && cells.length < 3; r++) {
      const cell = (grid[r]?.[i] ?? "").trim();
      if (r !== namesRow && r !== unitsRow && cellNumber(commaToPoint(cell)) !== null) break;   // observations left out of the import
      if (cell) cells.push(cell);
    }
    return cells;
  });
}
export function datasetFromGrid(grid: string[][], layout: HeaderLayout, title: string, source: string): WbDataset {
  const width = grid.reduce((w, row) => Math.max(w, row.length), 2);
  const pad = (r: string[] | undefined) => [...(r ?? []), ...Array(width)].slice(0, width).map(c => (c ?? "").trim());
  const names = layout.namesRow === null ? Array(width).fill("") : pad(grid[layout.namesRow]);
  const units = layout.unitsRow === null ? Array(width).fill("") : pad(grid[layout.unitsRow]);
  const columns: WbColumn[] = names.map((n: string, i: number) => {
    const split = layout.splitUnits && !units[i] ? splitNameUnit(n) : null;
    return {key: newKey("k"), name: split ? split.name : n, quantity: "", unit: split ? split.unit : units[i]};
  });
  const headers = Object.fromEntries(importedHeaders(grid, layout, width).flatMap((h, i) => h.length ? [[columns[i].key, h]] : []));
  const cells = pointGrid(grid.slice(layout.dataRow, layout.endRow), layout.decimalComma).map(r => pad(r));
  while (cells.length && cells[cells.length - 1].every(c => c === "")) cells.pop();
  if (!cells.length) cells.push(columns.map(() => ""));
  return {key: newKey("d"), title, columns, headers, cells, plot: {x: columns[0].key, y: [columns[1].key], y2: []}, source, saved: null, dirty: false, rev: 0};
}

// ------------------------------------------------------------------ editing (immutable updates)
const touched = (d: WbDataset, patch: Partial<WbDataset>): WbDataset => ({...d, ...patch, dirty: true, rev: d.rev + 1});
export const setCell = (d: WbDataset, r: number, c: number, v: string) =>
  touched(d, {cells: d.cells.map((row, i) => i === r ? row.map((x, j) => j === c ? v : x) : row)});
export const setColumn = (d: WbDataset, c: number, patch: Partial<Omit<WbColumn, "key">>) =>
  touched(d, {columns: d.columns.map((col, j) => j === c ? {...col, ...patch} : col)});
/** Pastes a rectangular block at (r, c), growing the grid as needed (as a spreadsheet does). */
/** Filling blank cells or adding rows below leaves the existing measurements as they are, and so does pasting the same values. */
export function pasteBlock(d: WbDataset, r: number, c: number, block: string[][]): WbDataset {
  const width = block.reduce((w, row) => Math.max(w, c + row.length), d.columns.length);
  const columns = [...d.columns, ...Array.from({length: width - d.columns.length}, () => ({key: newKey("k"), name: "", quantity: "", unit: ""}))];
  const height = Math.max(d.cells.length, r + block.length);
  const cells = Array.from({length: height}, (_, i) => {
    const row = [...(d.cells[i] ?? []), ...Array(width).fill("")].slice(0, width);
    const b = block[i - r];
    if (b) b.forEach((v, j) => { row[c + j] = v.trim(); });
    return row;
  });
  const replaced = d.columns.filter((_, j) => d.cells.some((row, i) => row[j]?.trim() && row[j].trim() !== cells[i][j]));
  return touched(d, {columns, cells, ...(replaced.length ? {pasted: {...d.pasted, ...Object.fromEntries(replaced.map(x => [x.key, (d.pasted?.[x.key] ?? 0) + 1]))}} : {})});
}
export const insertRow = (d: WbDataset, at: number) =>
  touched(d, {rowsRev: (d.rowsRev ?? 0) + 1, cells: [...d.cells.slice(0, at), d.columns.map(() => ""), ...d.cells.slice(at)]});
export const appendRows = (d: WbDataset, n: number) =>
  touched(d, {cells: [...d.cells, ...Array.from({length: n}, () => d.columns.map(() => ""))]});
export const deleteRow = (d: WbDataset, at: number) =>
  d.cells.length <= 1 ? d : touched(d, {rowsRev: (d.rowsRev ?? 0) + 1, cells: d.cells.filter((_, i) => i !== at)});
export function insertColumn(d: WbDataset, at: number): WbDataset {
  const col = {key: newKey("k"), name: "", quantity: "", unit: ""};
  return touched(d, {columns: [...d.columns.slice(0, at), col, ...d.columns.slice(at)],
    cells: d.cells.map(r => [...r.slice(0, at), "", ...r.slice(at)])});
}
export function deleteColumn(d: WbDataset, at: number): WbDataset {
  if (d.columns.length <= 2) return d;
  const key = d.columns[at].key, columns = d.columns.filter((_, j) => j !== at);
  const plot = {x: d.plot.x === key ? null : d.plot.x, y: d.plot.y.filter(k => k !== key), y2: d.plot.y2.filter(k => k !== key)};
  return touched(d, {columns, cells: d.cells.map(r => r.filter((_, j) => j !== at)), plot});
}
/** Plot roles are display choices only. Assigning a role removes the column from any other role. */
export type Role = "" | "x" | "y" | "y2";
export const roleOf = (d: WbDataset, key: string): Role => d.plot.x === key ? "x" : d.plot.y.includes(key) ? "y" : d.plot.y2.includes(key) ? "y2" : "";
export function setRole(d: WbDataset, key: string, role: Role): WbDataset {
  const p = {x: d.plot.x === key ? null : d.plot.x, y: d.plot.y.filter(k => k !== key), y2: d.plot.y2.filter(k => k !== key)};
  if (role === "x") p.x = key;       // the previous X column simply loses its role
  if (role === "y") p.y.push(key);
  if (role === "y2") p.y2.push(key);
  return {...d, plot: p};        // display only: does not mark data as edited
}

// ------------------------------------------------------------------ plotting
const columnValues = (d: WbDataset, j: number) => d.cells.map(r => cellNumber(r[j] ?? "") ?? NaN);
const plotUnit = (c: WbColumn) => c.unit.trim() || NO_UNIT;
/** Matches a column of another dataset for an overlay: the same explicit quantity when both have one,
 * otherwise the same column name. Never by position. */
export function matchColumn(target: WbColumn, other: WbDataset): number {
  const q = target.quantity.trim().toLowerCase();
  const n = target.name.trim().toLowerCase();
  const sameQuantity = other.columns.filter(c => q && c.quantity.trim().toLowerCase() === q);
  if (sameQuantity.length === 1) return other.columns.indexOf(sameQuantity[0]);
  // A name can disambiguate replicates, but cannot override a conflicting declared quantity.
  const candidates = sameQuantity.length ? sameQuantity : other.columns.filter(c => !q || !c.quantity.trim());
  const named = candidates.filter(c => n && c.name.trim().toLowerCase() === n);
  return named.length === 1 ? other.columns.indexOf(named[0]) : -1;
}
export function plotDatasets(active: WbDataset, overlays: WbDataset[]): {datasets: PlotDataset[]; skipped: string[]} {
  const keys = [active.plot.x, ...active.plot.y, ...active.plot.y2].filter((k): k is string => !!k);
  const variables = (d: WbDataset, pick: (key: string) => number) => keys.map(key => {
    const j = pick(key), c = d.columns[j];
    return {id: key, sourceId:c.key, quantity:c.quantity.trim(), name: columnLabel(c, j), unit: plotUnit(c), values: columnValues(d, j)};
  });
  const own = (key: string) => active.columns.findIndex(c => c.key === key);
  const datasets: PlotDataset[] = [{id: active.key, label: active.title, mode: "lines+markers",
    sourceRows: active.cells.map((_, i) => i + 1), variables: variables(active, own)}];
  const skipped: string[] = [];
  for (const o of overlays) {
    const matches = new Map(keys.map(k => [k, matchColumn(active.columns[own(k)], o)]));
    const missing = keys.filter(k => matches.get(k)! < 0);
    if (missing.length) { skipped.push(`${o.title}: no column matching ${missing.map(k => "“" + columnLabel(active.columns[own(k)], own(k)) + "”").join(", ")} unambiguously. Check names and quantities.`); continue; }
    if (new Set(matches.values()).size !== keys.length) {
      skipped.push(`${o.title}: multiple signals would use the same column. Give each a distinct name or quantity.`);
      continue;
    }
    datasets.push({id: o.key, label: o.title, mode: "lines+markers", sourceRows: o.cells.map((_, i) => i + 1),
      variables: variables(o, k => matches.get(k)!)});
  }
  return {datasets, skipped};
}

// ------------------------------------------------------------------ checks and library contract
export type Issue = {kind: "unit" | "name" | "cell" | "quantity" | "duplicate"; text: string};
/** Only size limits block a workbook save. The strict v1 CSV still needs a complete numeric table. */
export function checkDataset(d: WbDataset) {
  const blocking: Issue[] = [], info: Issue[] = [];
  let end = d.cells.length;
  while (end > 1 && d.cells[end - 1].every(c => c.trim() === "")) end--;
  const trailingEmpty = d.cells.length - end;
  if (d.columns.length > 32) blocking.push({kind: "name", text: "Saving supports up to 32 columns. Remove extra columns to save."});
  if (end > 100000) blocking.push({kind: "cell", text: "Saving supports up to 100,000 rows."});
  const limits = [...blocking];
  d.columns.forEach((c, j) => {
    const label = columnLabel(c, j);
    if (!c.name.trim()) blocking.push({kind: "name", text: `Column ${columnLetter(j)} needs a name.`});
    if (!c.unit.trim()) blocking.push({kind: "unit", text: `“${label}” needs a unit (use 1 for a dimensionless number).`});
    if (!c.quantity.trim()) info.push({kind: "quantity", text: label});
  });
  const names = d.columns.map(c => c.name.trim()).filter(Boolean);
  if (new Set(names).size !== names.length) blocking.push({kind: "duplicate", text: "Two columns have the same name."});
  let bad = 0, first = "";
  for (let i = 0; i < end; i++) d.cells[i].forEach((v, j) => {
    if (cellState(v) !== "number") { bad++; if (!first) first = `row ${i + 1}, “${columnLabel(d.columns[j], j)}”: ${v.trim() ? "“" + v.trim().slice(0, 30) + "” is not a number" : "empty cell"}`; }
  });
  if (bad) blocking.push({kind: "cell", text: `${bad} cell${bad > 1 ? "s are" : " is"} empty or not a number (first: ${first}). They appear as gaps in the plot.`});
  return {blocking, info, trailingEmpty, limits, bad};
}
/** The manual-table payload of the existing save route (cells stay text; the server applies the strict contract). */
export function manualTable(d: WbDataset, {trailingEmpty} = checkDataset(d)) {
  const rows = d.cells.slice(0, d.cells.length - trailingEmpty);
  return {names: d.columns.map(c => c.name.trim()), units: d.columns.map(c => c.unit.trim()),
    quantities: d.columns.map(c => c.quantity.trim()), cells: rows.map(r => r.map(v => v.trim()))};
}
/** The saved display mapping keeps X, the first left Y and the first right Y (the contract's x/y1/y2). */
export function displayMapping(d: WbDataset, stable = false): {x: string; y1: string; y2: string | null} | null {
  const id = (key: string | undefined | null) => { const j = d.columns.findIndex(c => c.key === key); return j >= 0 ? (stable ? d.columns[j].key : `c${j + 1}`) : null; };
  const x = id(d.plot.x), y1 = id(d.plot.y[0]) ?? id(d.plot.y2[0]), y2 = d.plot.y.length ? id(d.plot.y2[0]) : null;
  return x && y1 ? {x, y1, y2: y2 && y2 !== y1 ? y2 : null} : null;
}
/** One dataset format. Workbook records keep column identity across insertions and preserve gaps. */
export function contractDataset(d: WbDataset, check = checkDataset(d), mode: "template" | "workbook" = "template"): ContractDataset | null {
  const stable = mode === "workbook";
  if ((stable ? check.limits : check.blocking).length) return null;
  const t = manualTable(d, check);
  const columns = d.columns.map((c, j) => ({id: stable ? c.key : `c${j + 1}`, name: t.names[j], unit: t.units[j],
    ...(t.quantities[j] ? {quantity: t.quantities[j]} : {})}));
  const display = displayMapping(d, stable) ?? {x: columns[0].id, y1: columns[1].id, y2: null};
  return {format: "vitrifit-numeric-dataset-v1",
    ...(stable ? {workbook: {id: d.datasetId ?? d.key, source: d.file, ...(d.headers ? {headers:
      Object.fromEntries(d.columns.flatMap(c => d.headers![c.key] ? [[c.key, d.headers![c.key]]] : []))} : {})}} : {}),
    columns, rows: t.cells.map(r => r.map(v => v === "" ? null : cellNumber(v) ?? v)), display};
}
/** A dataset reopened from the library becomes a workbook sheet; cells are the stored numbers as text. */
export function datasetFromSaved(rec: {id: string; title: string; sample_id: string; dataset_sha256: string; created_at: string; dataset: ContractDataset}): WbDataset {
  const columns = rec.dataset.columns.map(c => ({key: c.id, name: c.name, quantity: c.quantity ?? "", unit: c.unit}));
  const byId = (id: string | null) => id ? columns[rec.dataset.columns.findIndex(c => c.id === id)]?.key ?? null : null;
  const disp = rec.dataset.display;
  return {key: newKey("d"), datasetId: rec.dataset.workbook?.id ?? rec.id, file: rec.dataset.workbook?.source, headers: rec.dataset.workbook?.headers,
    title: rec.title, columns, cells: rec.dataset.rows.map(r => r.map(v => v === null ? "" : String(v))),
    plot: {x: byId(disp.x), y: [byId(disp.y1)].filter((k): k is string => !!k), y2: [byId(disp.y2)].filter((k): k is string => !!k)},
    source: "Research library", saved: {id: rec.id, title: rec.title, sampleId: rec.sample_id, dataset_sha256: rec.dataset_sha256, created_at: rec.created_at},
    dirty: false, rev: 0};
}
