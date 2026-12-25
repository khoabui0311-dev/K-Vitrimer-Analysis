/** Finds the oscillatory sweeps in a file: which columns, units and conditions it states. Everything is a proposal that the
 * researcher sees and confirms. What the file does not say stays empty; what can be read in two ways carries a doubt. */
import {readFrequencyHeader} from "../../../src/frequencyHeader.ts";
import {readColumns, readSample, readTemperature, temperaturesInName, type ColumnChoice} from "../../../src/importProposals.ts";
import {cellNumber, columnLetter, commaToPoint, suggestLayout, type HeaderLayout} from "../../../src/workbookModel.ts";
import {intervalNumber, intervals, type Interval} from "../../intervals.ts";
import type {ReadFile, Sheet} from "../../common.ts";
import {UNITS, type Conditions, type Kind, type Sweep} from "./model.ts";

type Role = Kind | "storage" | "loss" | "temperature" | "tensile" | "";
type Column = {role: Role; header: string; unit: string; doubts: string[]; choice: ColumnChoice};
const FEWEST = 4;  // rows of a sweep that is split off by itself

function roleOf(header: string, name: string): Role {
  const plain = (t: string) => t.trim().toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, ""), n = plain(name).replace(/[′’´`]/g, "'").replace(/[″”"]/g, "''").replace(/\s+/g, " ");
  if (/(?:^|[^a-z])e ?'|^epp?(?:$|[_ ])|tensile|extensional/.test(n)) return "tensile";
  if (/loss mod|module de perte|verlustmodul|^g ?''|^gpp(?:$|[_ ])/.test(n)) return "loss";
  if (/storage mod|module de (?:stockage|conservation)|speichermodul|^g ?'|^gp(?:$|[_ ])/.test(n)) return "storage";
  if (/^temp(?!s\b)/.test(n)) return "temperature";
  if (/rate|static|normal/.test(n)) return "";
  if (/freq|omega|ω|^[fwν](?:$|[_ (,])/.test(plain(header))) return "frequency";
  if (/strain|deformation|^γ|^gamma/.test(n)) return "strain";
  return /stress|contrainte|schubspannung|^τ/.test(n) ? "stress" : "";
}
function column(grid: string[][], layout: HeaderLayout, choice: ColumnChoice, i: number): Column {
  const header = (layout.namesRow === null ? "" : grid[layout.namesRow]?.[i] ?? "").trim(), role = roleOf(header, choice.name);
  const doubts = choice.questions.filter(q => q.field === "unit").map(q => q.text), units = role === "storage" || role === "loss" ? UNITS.stress : role in UNITS ? UNITS[role as Kind] : [];
  let unit = choice.unit;
  if (role === "strain") {
    const ending = /[_([ ](pct|percent|fraction)[)\]]?$/i.exec(header)?.[1].toLowerCase();
    unit = ending ? (ending === "fraction" ? "fraction" : "%") : ["1", "-", "mm/mm"].includes(unit) ? "fraction" : unit;
  }
  if (role === "frequency" && !units.includes(unit)) try {
    const read = readFrequencyHeader(header);
    if (read.hz !== read.radians) unit = read.hz ? "Hz" : "rad/s";
    else if (read.angular && !unit) unit = "rad/s";
  } catch { /* the engine refuses this name with its reason when the sweep is analysed */ }
  if (units.length && unit && !units.includes(unit)) { doubts.push(`Column ${columnLetter(i)} states the unit ${unit}, which is not used here. Choose the unit.`); unit = ""; }
  return {role, header, unit: units.length || role === "temperature" ? unit : "", doubts, choice};
}
export function readTable(cells: string[][]) {
  const layout = suggestLayout(cells), choices = readColumns(cells, layout);
  return {layout, columns: choices.map((c, i) => column(cells, layout, c, i))};
}

let counter = 0;
const id = () => "s" + Date.now().toString(36) + (++counter).toString(36) + Math.random().toString(36).slice(2, 6);

const intervalColumns = (v: Interval) => v.names.map((n, i) => ({role: roleOf(n, n), unit: v.units[i] ?? ""}));
/** Role and unit of the columns at a data row, in a plain table or in an export with many results below each other. */
export function columnsAt(cells: string[][], row: number): {role: Role; unit: string}[] {
  const at = intervals(cells).find(v => row >= v.first_row && row <= v.last_row);
  return at ? intervalColumns(at) : readTable(cells).columns;
}
/** Oscillatory sweeps of an export with many results below each other. An interval counts when G′, G″ and what was swept are measured. */
function fromIntervals(file: ReadFile, sheet: Sheet, found: Interval[], stem: string): {sweeps: Sweep[]; notes: string[]} {
  const sweeps: Sweep[] = [];
  for (const v of found) {
    const columns = intervalColumns(v), at = (role: Role) => columns.findIndex(c => c.role === role), rows = sheet.cells.slice(v.first_row - 1, v.last_row);
    const values = (i: number) => i < 0 ? [] : rows.map(r => intervalNumber(r[i], v.decimal_comma)).filter((n): n is number => n !== null);
    const range = (i: number) => { const n = values(i); return n.length ? [Math.min(...n), Math.max(...n)] : null; };
    const g = at("storage"), loss = at("loss"), good = (i: number) => values(i).filter(n => n > 0).length;
    // The stress follows the strain and the strain is never quite constant, so the first of the three that really varies was swept.
    const kind = (["frequency", "strain", "stress"] as Kind[]).find(k => { const r = range(at(k)); return r && r[1] > 0 && r[1] - r[0] > .05 * r[1]; });
    if (!kind || Math.min(good(g), good(loss), good(at(kind))) < Math.max(FEWEST, rows.length / 2)) continue;
    const x = at(kind), T = at("temperature"), t = range(T), whole = t && Math.round((t[0] + t[1]) / 2), steady = t && whole !== null && t[0] > whole - .5 && t[1] < whole + .5;
    const kelvin = columns[T]?.unit === "K" ? "K" as const : "°C" as const, doubts: string[] = [], evidence = v.result ? [`result “${v.result}”${v.number ? `, interval ${v.number}` : ""}`] : [];
    if (t && !steady) doubts.push(`The temperature varies from ${t[0]} to ${t[1]} ${kelvin}. Enter the test temperature.`);
    if (steady) evidence.push(`temperature column, ${t[0] === t[1] ? t[0] : `${t[0]} to ${t[1]}`} ${kelvin}`);
    const named = temperaturesInName(v.result);
    if (steady && named.length === 1 && !named[0].doubt && named[0].unit === kelvin && Math.abs(Number(named[0].value) - whole!) > 1) doubts.push(`The result is named “${v.result}”, but the file measured ${whole} ${kelvin}.`);
    const held = at(kind === "frequency" ? "strain" : "frequency"), h = range(held), constant = h && h[0] === h[1] && h[0] > 0 ? h[0] : null, unit = (i: number, k: Kind) => UNITS[k].includes(columns[i]?.unit) ? columns[i].unit : "";
    if (h && constant === null && kind === "frequency" && h[1] > 0 && unit(held, "strain")) evidence.push(`strain ${h[0]} to ${h[1]} ${columns[held].unit}`);
    sweeps.push({id: id(), kind, name: (v.test || stem).trim().slice(0, 200), excluded_rows: [], reference: null, flags: [], lvr_sweep: "", confirmed: false, evidence: evidence.join(", "), doubts,
      conditions: {temperature: steady ? whole : null, temperature_unit: kelvin, frequency: kind !== "frequency" && unit(held, "frequency") ? constant : null, frequency_unit: columns[held]?.unit === "Hz" ? "Hz" : "rad/s",
        strain_percent: kind === "frequency" && columns[held]?.unit === "%" ? constant : null, specimen: "", geometry: "", state: ""},
      pick: {source: file.sha256, sheet: sheet.sheet, first_row: v.first_row, last_row: v.last_row, x_column: x, storage_column: g, loss_column: loss, x_unit: unit(x, kind), modulus_unit: unit(g, "stress"),
        loss_unit: unit(loss, "stress"), decimal_comma: v.decimal_comma}});
  }
  const others = found.length - sweeps.length;
  return {sweeps, notes: [`${file.name}: ${sweeps.length} oscillatory sweep${sweeps.length === 1 ? "" : "s"} found.${others ? ` ${others} other interval${others > 1 ? "s hold" : " holds"} no sweep and ${others > 1 ? "were" : "was"} not used.` : ""}`]};
}

export function propose(file: ReadFile): {sweeps: Sweep[]; notes: string[]} {
  const stem = file.name.replace(/\.[^.]+$/, ""), sweeps: Sweep[] = [], notes: string[] = [], several = file.sheets.length > 1;
  for (const {sheet, cells} of file.sheets) {
    const where = several ? `Sheet ${sheet} of ${file.name}` : file.name;
    if (!cells.length) { if (!several) notes.push(`${where} is empty.`); continue; }
    const tables = intervals(cells), read = tables.length ? fromIntervals(file, {sheet, cells, notes: []}, tables, stem) : null;
    if (read?.sweeps.length) { sweeps.push(...read.sweeps); notes.push(...read.notes); continue; }
    const {layout, columns} = readTable(cells), last = layout.endRow ?? cells.length, letter = columnLetter;
    const value = (r: number, i: number) => cellNumber(layout.decimalComma ? commaToPoint(cells[r]?.[i] ?? "") : cells[r]?.[i] ?? "");
    const values = (i: number, [from, to]: [number, number]) => Array.from({length: to - from}, (_, k) => value(from + k, i)).filter((v): v is number => v !== null);
    const all = (role: Role) => columns.flatMap((c, i) => c.role === role ? [i] : []);
    const varies = (i: number, rows: [number, number] = [layout.dataRow, last]) => { const v = values(i, rows), low = v.reduce((a, b) => Math.min(a, b), Infinity), high = v.reduce((a, b) => Math.max(a, b), -Infinity); return high - low > .05 * Math.abs(high); };
    const storages = all("storage"), losses = all("loss"), axes = (["frequency", "strain", "stress"] as Kind[]).filter(k => all(k).length);
    if (!storages.length || !losses.length || !axes.length) {
      const lacks = [!axes.length && "frequency, strain or stress", !storages.length && "G′", !losses.length && "G″"].filter(Boolean).join(" and ");
      if (columns.some(c => c.role === "tensile")) { notes.push(`${where} was not used: it holds tensile moduli (E′, E″), and this method needs shear moduli. Use DMA for it.`); continue; }
      if (columns.length < 3 || !storages.length && !losses.length && layout.namesRow !== null) { notes.push(`${where} was not used: no ${lacks} column was found.`); continue; }
    }
    const kind = axes.find(k => all(k).some(i => varies(i))) ?? axes[0] ?? "frequency", many = storages.length > 1;
    const commas = layout.decimalComma ? cells.slice(layout.dataRow, last).flat().filter(c => /^\s*[+-]?\d+,\d+\s*$/.test(c)) : [];
    const unclear = commas.length > 0 && commas.every(c => /,\d{3}\s*$/.test(c)) ? [`The comma is read as a decimal mark: “${commas[0].trim()}” is ${commas[0].trim().replace(",", ".")}. If it separates thousands, open Rows and clear that box.`] : [];
    // Without a storage modulus column the researcher chooses all three.
    for (const g of storages.length ? storages : [-1]) {
      const before = storages.filter(i => i < g).pop() ?? -1, next = storages.find(i => i > g) ?? Infinity;
      const near = (list: number[]) => list.filter(i => i > before && i < g).pop() ?? list.find(i => i > g && i < next) ?? list[0];
      const loss = losses.find(i => i > g && i < next) ?? losses.filter(i => i > before && i < g).pop() ?? losses[0], x = near(all(kind)), whole: [number, number] = [layout.dataRow, last];
      const named = [g, x, loss].flatMap(i => i >= 0 ? temperaturesInName(columns[i]?.header ?? "").filter(t => !t.doubt) : [])[0], at = named ? -1 : near(all("temperature")) ?? -1;
      const known = x !== undefined && g >= 0 && loss !== undefined;
      const parts = known ? split(cells, value, whole, x, at) : [whole];
      const constant = (k: Kind, unitWanted: string[], rows: [number, number]) => {
        const i = near(all(k)), v = i === undefined ? [] : values(i, rows);
        return i !== undefined && v.length && unitWanted.includes(columns[i].unit) && v.every(n => n === v[0]) ? {value: v[0], unit: columns[i].unit, i} : null;
      };
      for (const rows of parts) {
        const doubts = [...unclear, ...known ? [] : ["The columns were not all recognised. Choose the sweep column, G′ and G″."],
          ...[x, g, loss].flatMap(i => columns[i]?.doubts ?? [])];
        const conditions: Conditions = {temperature: null, temperature_unit: "°C", frequency: null, frequency_unit: "rad/s", strain_percent: null, specimen: "", geometry: "", state: ""}, evidence: string[] = [];
        if (named) { conditions.temperature = Number(named.value); conditions.temperature_unit = named.unit as "°C"; evidence.push(`temperature from the column name`); }
        else if (at >= 0) {
          const t = values(at, rows), low = t.reduce((a, b) => Math.min(a, b), Infinity), high = t.reduce((a, b) => Math.max(a, b), -Infinity);
          if (t.length && low === high) {
            conditions.temperature = low; conditions.temperature_unit = columns[at].unit === "K" ? "K" : "°C"; evidence.push(`temperature from column ${letter(at)}`);
            if (!columns[at].unit) doubts.push(`Column ${letter(at)} states no temperature unit. It is read as °C.`);
          } else if (t.length) doubts.push(`The temperature in column ${letter(at)} varies from ${low} to ${high}. Enter the test temperature.`);
        } else {
          const inSheet = several ? temperaturesInName(sheet ?? "") : [], t = readTemperature(stem, cells, layout, columns.map(c => c.choice));
          if (inSheet.length === 1 && !inSheet[0].doubt) { conditions.temperature = Number(inSheet[0].value); conditions.temperature_unit = inSheet[0].unit as "°C"; evidence.push("temperature from the sheet name"); }
          else if (t.value) { conditions.temperature = cellNumber(t.value); conditions.temperature_unit = t.unit as "°C"; evidence.push(`temperature: ${t.evidence}`); }
          else if (t.question) doubts.push(t.question);
        }
        const held = kind === "frequency" ? constant("strain", ["%"], rows) : constant("frequency", UNITS.frequency, rows);
        if (held && kind === "frequency") conditions.strain_percent = held.value;
        else if (held) { conditions.frequency = held.value; conditions.frequency_unit = held.unit as "Hz"; }
        if (held) evidence.push(`${kind === "frequency" ? "strain" : "frequency"} from column ${letter(held.i)}`);
        if (parts.length > 1) doubts.push(`The table holds ${parts.length} sweeps below each other. This one is taken from rows ${rows[0] + 1} to ${rows[1]}.`);
        const sample = readSample(stem, cells, layout).value || stem, extra = [several ? sheet : "", many ? columns[g]?.header || letter(g) : "", parts.length > 1 && conditions.temperature === null ? `rows ${rows[0] + 1} to ${rows[1]}` : ""];
        sweeps.push({id: id(), kind, name: [sample, ...extra].filter(Boolean).join(" · ").slice(0, 200), conditions, excluded_rows: [], reference: null, flags: [], lvr_sweep: "", confirmed: false,
          evidence: evidence.join(", "), doubts: doubts.slice(0, 20), pick: {source: file.sha256, sheet, first_row: rows[0] + 1, last_row: rows[1], x_column: x ?? 0, storage_column: Math.max(g, 0),
            loss_column: loss ?? 0, x_unit: x === undefined ? "" : columns[x].unit, modulus_unit: columns[g]?.unit ?? "", loss_unit: columns[loss]?.unit ?? "", decimal_comma: Boolean(layout.decimalComma)}});
      }
    }
  }
  for (const s of file.sheets) for (const n of s.notes) if (/not UTF-8/.test(n)) notes.push(`${file.name}: ${n}`);
  return {sweeps, notes};
}
/** One sweep measures each frequency or amplitude once. A new one starts with a new temperature or where a value comes again. */
function split(cells: string[][], value: (r: number, i: number) => number | null, [from, to]: [number, number], x: number, t: number): [number, number][] {
  const cut = (starts: (r: number, first: number) => boolean) => {
    const out: [number, number][] = [];
    for (let r = from, first = from; r <= to; r++) if (r === to || r > from && starts(r, first)) { if (r > first) out.push([first, r]); first = r; }
    return out;
  };
  let seen = new Set<number>();
  const byTemperature = t < 0 ? [] : cut(r => { const a = value(r - 1, t), b = value(r, t); return a !== null && b !== null && a !== b; });
  const first = value(from, x);
  if (first !== null) seen.add(first);
  const byRepeat = cut(r => { const v = value(r, x); if (v === null) return false; const again = seen.has(v); if (again) seen = new Set(); seen.add(v); return again; });
  const unique = ([a, b]: [number, number]) => { const v = Array.from({length: b - a}, (_, k) => value(a + k, x)).filter(n => n !== null); return new Set(v).size === v.length; };
  for (const parts of [byTemperature, byRepeat]) if (parts.length > 1 && parts.length <= 40 && parts.every(p => p[1] - p[0] >= FEWEST && unique(p))) return parts;
  return [[from, to]];
}
