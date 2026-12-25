/** Finds the oscillatory sweeps in a file: which columns, units and conditions it states. Everything is a proposal that the
 * researcher sees and confirms. What the file does not say stays empty; what can be read in two ways carries a doubt. */
import {readFrequencyHeader} from "../../../src/frequencyHeader.ts";
import {readColumns, readSample, readTemperature, temperaturesInName, type ColumnChoice} from "../../../src/importProposals.ts";
import {cellNumber, columnLetter, commaToPoint, suggestLayout, type HeaderLayout} from "../../../src/workbookModel.ts";
import type {ReadFile} from "../../common.ts";
import {UNITS, type Conditions, type Kind, type Sweep} from "./model.ts";

type Role = Kind | "storage" | "loss" | "temperature" | "tensile" | "";
type Column = {role: Role; header: string; unit: string; doubts: string[]; choice: ColumnChoice};
const FEWEST = 4;  // rows of a sweep that is split off by itself

function roleOf(header: string, name: string): Role {
  const n = name.trim().toLowerCase().replace(/[′’´`]/g, "'").replace(/[″”"]/g, "''").replace(/\s+/g, " ");
  if (/(?:^|[^a-z])e ?'|^epp?(?:$|[_ ])|tensile|extensional/.test(n)) return "tensile";
  if (/loss mod|^g ?''|^gpp(?:$|[_ ])/.test(n)) return "loss";
  if (/storage mod|^g ?'|^gp(?:$|[_ ])/.test(n)) return "storage";
  if (/^temp/.test(n)) return "temperature";
  if (/rate|static|normal/.test(n)) return "";
  if (/freq|omega|ω|^[fwν](?:$|[_ (,])/.test(header.trim().toLowerCase())) return "frequency";
  if (/strain|^γ|^gamma/.test(n)) return "strain";
  return /stress|^τ/.test(n) ? "stress" : "";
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

export function propose(file: ReadFile): {sweeps: Sweep[]; notes: string[]} {
  const stem = file.name.replace(/\.[^.]+$/, ""), sweeps: Sweep[] = [], notes: string[] = [], several = file.sheets.length > 1;
  for (const {sheet, cells} of file.sheets) {
    const where = several ? `Sheet ${sheet} of ${file.name}` : file.name;
    if (!cells.length) { if (!several) notes.push(`${where} is empty.`); continue; }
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
      const unit = known && columns[g].unit === columns[loss].unit ? columns[g].unit : "", constant = (k: Kind, unitWanted: string[], rows: [number, number]) => {
        const i = near(all(k)), v = i === undefined ? [] : values(i, rows);
        return i !== undefined && v.length && unitWanted.includes(columns[i].unit) && v.every(n => n === v[0]) ? {value: v[0], unit: columns[i].unit, i} : null;
      };
      for (const rows of parts) {
        const doubts = [...unclear, ...known ? [] : ["The columns were not all recognised. Choose the sweep column, G′ and G″."],
          ...[x, g, loss].flatMap(i => columns[i]?.doubts ?? []), ...known && columns[g].unit !== columns[loss].unit ? ["The file states different units for G′ and G″. Check them."] : []];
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
            loss_column: loss ?? 0, x_unit: x === undefined ? "" : columns[x].unit, modulus_unit: unit, decimal_comma: Boolean(layout.decimalComma)}});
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
