/** Finds runs in a file: length against temperature, or force at a fixed length. Everything is a proposal that the researcher sees and
 * confirms. What the file does not say stays empty. */
import {cellNumber, hasTable, suggestLayout} from "../../../src/workbookModel.ts";
import {readColumns, readSample, unitTextInName} from "../../../src/importProposals.ts";
import type {ReadFile, Sheet} from "../../common.ts";
import {FORCE_UNITS, LENGTH_UNITS, TEMPERATURE_UNITS, TIME_UNITS, type Blocking, type Measurement} from "./model.ts";

const NAMES = {time: /^(elapsed |test |total )?time$/i, step: /^step time$/i, temperature: /^(sample )?temp(\.|erature)?$/i,
  length: /^((sample|specimen|gauge|gage) )?length$/i, force: /^(axial |static )?force$/i, strain: /^(true |tensile )?strain$|^displacement$/i};
type Role = keyof typeof NAMES;
type Table = {sheet: Sheet; first: number; last: number; comma: boolean; at: Record<Role, number>; unit: (role: Role, known: string[]) => string; header: string; sample: string};
let counter = 0;
const id = () => "a" + Date.now().toString(36) + (++counter).toString(36) + Math.random().toString(36).slice(2, 6);

function read(sheet: Sheet, stem: string): Table {
  const layout = suggestLayout(sheet.cells), columns = readColumns(sheet.cells, layout);
  const at = Object.fromEntries((Object.keys(NAMES) as Role[]).map(role => [role, columns.findIndex(c => NAMES[role].test(c.name.replace(/\s*[([].*$/, "").trim()))])) as Record<Role, number>;
  return {sheet, first: layout.dataRow + 1, last: layout.endRow ?? sheet.cells.length, comma: Boolean(layout.decimalComma), at, header: JSON.stringify((["time", "temperature", "length"] as Role[]).map(r => [at[r], columns[at[r]]?.name, columns[at[r]]?.unit])),
    sample: readSample(stem, sheet.cells, layout).value,
    unit: (role, known) => { const c = columns[at[role]], text = c ? c.unit || unitTextInName(c.name) : ""; return known.includes(text) ? text : text === "um" || text === "μm" ? "µm" : ""; }};
}
const value = (t: Table, row: number, column: number) => cellNumber((t.sheet.cells[row - 1]?.[column] ?? "").replace(",", t.comma ? "." : ","));
/** The last or first number of a column inside the data rows. */
function edge(t: Table, column: number, last: boolean) {
  for (let i = 0; i <= t.last - t.first; i++) { const v = value(t, last ? t.last - i : t.first + i, column); if (v !== null) return v; }
  return null;
}
/** Time goes on from one sheet to the next, so they are parts of one run. */
const goesOn = (a: Table, b: Table) => { const x = edge(a, a.at.time, true), y = edge(b, b.at.time, false); return a.at.time >= 0 && a.header === b.header && x !== null && y !== null && y > x; };
function fixedLength(t: Table) {
  if (t.at.force < 0 || t.at.temperature < 0) return false;
  if (t.at.length < 0) return /iso-?strain/i.test(t.sheet.sheet ?? "");
  let low = Infinity, high = -Infinity;
  for (let r = t.first; r <= t.last; r++) { const v = value(t, r, t.at.length); if (v !== null) { low = Math.min(low, v); high = Math.max(high, v); } }
  return low > 0 && high / low < 1.002;
}
/** "Width" and "3.53 mm" side by side, as instrument exports write the size of the specimen. */
export function size(sheets: Sheet[], name: string) {
  for (const s of sheets) for (const r of s.cells.slice(0, 300)) if (r[0]?.trim().toLowerCase() === name) {
    const m = /^(\d+(?:[.,]\d+)?)\s*mm$/.exec((r[1] ?? "").trim());
    if (m && Number(m[1].replace(",", ".")) > 0) return Number(m[1].replace(",", "."));
  }
  return null;
}

/** The measured force in N in one row, for a proposal. Null when the sheet has no force column with a unit. */
export function forceAt(sheet: Sheet | undefined, row: number) {
  if (!sheet) return null;
  const t = read({...sheet, cells: sheet.cells.slice(0, 12)}, ""), unit = t.unit("force", FORCE_UNITS), v = t.at.force < 0 || !unit ? null : cellNumber(sheet.cells[row - 1]?.[t.at.force] ?? "");
  return v === null ? null : unit === "mN" ? v / 1000 : v;
}

/** `as` forces one kind, for a run that was taken for the other one. */
export function propose(file: ReadFile, as?: "length" | "force"): {measurements: Measurement[]; blocking: Blocking[]; notes: string[]} {
  const stem = file.name.replace(/\.[^.]+$/, ""), notes: string[] = [], measurements: Measurement[] = [], blocking: Blocking[] = [];
  const several = file.sheets.filter(s => hasTable(s.cells)).length > 1;
  const tables = file.sheets.map(s => hasTable(s.cells) ? read(s, stem) : null);
  const label = (from: Table, to = from) => (several ? `${stem} · ${from.sheet.sheet}${to === from ? "" : ` to ${to.sheet.sheet}`}` : stem).slice(0, 200);
  const at = (t: Table, role: Role) => Math.max(0, t.at[role]);
  const unread: Table[] = [];
  for (let i = 0; i < tables.length; i++) {
    const t = tables[i];
    if (!t) continue;
    const specimen = (t.sample || stem).slice(0, 80);
    if (as === "force" || !as && fixedLength(t)) {
      const width = size(file.sheets, "width"), thickness = size(file.sheets, "thickness");
      blocking.push({id: id(), name: label(t), specimen, width_mm: width, thickness_mm: thickness, confirmed: false,
        evidence: width !== null && thickness !== null ? "Width and thickness from the file" : "",
        doubts: as ? [] : ["The length stays the same while the force is measured, so this is read as a blocking force run."],
        pick: {source: file.sha256, sheet: t.sheet.sheet, first_row: t.first, last_row: t.last, temperature_column: at(t, "temperature"), force_column: at(t, "force"),
          temperature_unit: t.unit("temperature", TEMPERATURE_UNITS), force_unit: t.unit("force", FORCE_UNITS), decimal_comma: t.comma}});
      continue;
    }
    if (!as && (t.at.length < 0 || t.at.temperature < 0)) { unread.push(t); continue; }
    const run = [t];
    for (let next = tables[i + 1]; next && goesOn(run[run.length - 1], next) && !fixedLength(next); next = tables[i + 1]) { run.push(next); i++; }
    const doubts = t.at.time < 0 && t.at.step >= 0 && several ? ["Only step time was found, which starts again in every step. Each sheet is a run of its own."]
      : t.at.time < 0 && t.at.step < 0 ? ["No time column was found. Choose it."] : [];
    measurements.push({id: id(), name: label(t, run[run.length - 1]), specimen, cold_c: null, hot_c: null, cycles: [], load: {mode: "none", confirmed: false}, confirmed: false, doubts,
      evidence: run.length > 1 ? `${run.length} sheets read as one run, because the time goes on from sheet to sheet` : "",
      pick: {source: file.sha256, sheets: run.map(r => ({sheet: r.sheet.sheet, first_row: r.first, last_row: r.last})), time_column: t.at.time >= 0 ? t.at.time : at(t, "step"),
        temperature_column: at(t, "temperature"), length_column: at(t, "length"), time_unit: t.unit(t.at.time >= 0 ? "time" : "step", TIME_UNITS),
        temperature_unit: t.unit("temperature", TEMPERATURE_UNITS), length_unit: t.unit("length", LENGTH_UNITS), decimal_comma: t.comma}});
  }
  const strain = unread.filter(t => t.at.strain >= 0);
  if (strain.length) notes.push(`${file.name}: ${!several ? "it has" : strain.length === 1 ? `the sheet ${strain[0].sheet.sheet} has` : `${strain.length} sheets have`} no specimen length, only strain or displacement, so contraction cannot be calculated there. `
    + "Open the .tri file of the same test, or export it again with Time and Length for every step.");
  else if (unread.length && !measurements.length && !blocking.length) {
    const t = unread[0];
    if ((t.sheet.cells[0]?.length ?? 0) < 3) notes.push(`${file.name} was not used: it needs time, temperature and length.`);
    else measurements.push({...propose({...file, sheets: [t.sheet]}, "length").measurements[0], doubts: ["The columns were not recognised. Choose time, temperature and length."]});
  } else if (unread.length) notes.push(`${file.name}: ${unread.length} sheet${unread.length > 1 ? "s were" : " was"} not used, because no temperature and length were found.`);
  if (!tables.some(Boolean)) notes.push(`${file.name} holds no table of numbers.`);
  for (const s of file.sheets) for (const n of s.notes) if (/not UTF-8/.test(n)) notes.push(`${file.name}: ${n}`);
  return {measurements, blocking, notes};
}
