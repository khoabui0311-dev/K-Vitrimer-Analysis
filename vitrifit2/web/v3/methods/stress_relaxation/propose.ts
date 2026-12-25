/** Finds the relaxation curves in a file: which columns, units and temperature it states. Everything is a proposal that the
 * researcher sees and confirms. What the file does not say stays empty; what can be read in two ways carries a doubt. */
import {columnLetter, cellNumber, suggestLayout, type HeaderLayout} from "../../../src/workbookModel.ts";
import {readColumns, readSample, readTemperature, temperaturesInName, type ColumnChoice} from "../../../src/importProposals.ts";
import {intervalNumber, intervals, type Interval} from "../../intervals.ts";
import type {ReadFile, Sheet} from "../../common.ts";
import {MODULUS_UNITS, TIME_UNITS, type Curve} from "./model.ts";

type Role = "time" | "modulus" | "temperature" | "";
type Column = {role: Role; header: string; unit: string; evidence: string; doubts: string[]; temperature: string; temperatureUnit: string; choice: ColumnChoice};
type Read = {temperature: number | null; unit: "°C" | "K"; evidence: string; doubts: string[]};

const trim = (s: string) => s.replace(/^[\s_\-.,;:]+|[\s_\-.,;:]+$/g, "");
function column(grid: string[][], layout: HeaderLayout, i: number): Column {
  const cell = (r: number | null) => r === null ? "" : (grid[r]?.[i] ?? "").trim();
  const header = cell(layout.namesRow), found = temperaturesInName(header), one = found.length === 1 && !found[0].doubt ? found[0] : null;
  const name = one ? trim(trim(header.slice(0, one.at)) + " " + trim(header.slice(one.end))) : header;
  const [choice] = readColumns([[name], [cell(layout.unitsRow)]], {...layout, namesRow: 0, unitsRow: layout.unitsRow === null ? null : 1, dataRow: 2});
  const word = choice.name.trim().toLowerCase(), doubts = choice.questions.filter(q => q.field === "unit").map(q => q.text);
  let role: Role = "";
  if (choice.quantity === "Time" || !choice.quantity && word === "t") role = "time";
  else if (choice.quantity === "Relaxation modulus" || !choice.quantity && ["modulus", "e", "g"].includes(word)) role = "modulus";
  else if (choice.quantity === "Temperature" || /^temp/.test(word)) role = "temperature";
  if (role && role !== "temperature" && !choice.quantity) doubts.push(`“${choice.name}” is taken as ${role === "time" ? "time" : "the relaxation modulus"}.`);
  const units = role === "time" ? TIME_UNITS : role === "modulus" ? MODULUS_UNITS : ["°C", "K"];
  if (role && choice.unit && !units.includes(choice.unit)) doubts.push(`The file states the unit ${choice.unit}, which is no ${role} unit here.`);
  return {role, header, unit: units.includes(choice.unit) ? choice.unit : "", evidence: choice.stated, doubts, choice,
    temperature: one?.value ?? "", temperatureUnit: one?.unit ?? "°C"};
}
/** Blocks of rows with one temperature. A file with all temperatures below each other gives several. */
function blocks(cells: string[][], i: number, first: number, last: number) {
  const out: {value: number; from: number; to: number}[] = [];
  for (let r = first; r < last; r++) {
    const v = cellNumber(cells[r]?.[i] ?? "");
    if (v === null) continue;
    const open = out[out.length - 1];
    if (open?.value === v) open.to = r + 1; else out.push({value: v, from: r, to: r + 1});
  }
  return out;
}
let counter = 0;
const id = () => "c" + Date.now().toString(36) + (++counter).toString(36) + Math.random().toString(36).slice(2, 6);

const TIME = /^(temps|time|zeit|tiempo|tempo)$/i, MODULUS = /^(module de relaxation|relaxation modulus|relaxationsmodul|módulo de relajación|modulo di rilassamento)$/i, TEMPERATURE = /^(temp[ée]rature|temperatur|temperatura)$/i;
/** Relaxation curves of a file with many results below each other. An interval counts when it holds a positive relaxation modulus. */
function fromIntervals(file: ReadFile, sheet: Sheet, found: Interval[], stem: string): {curves: Curve[]; notes: string[]} {
  const curves: Curve[] = [], column = (v: Interval, name: RegExp) => v.names.findIndex(n => name.test(n));
  for (const [i, v] of found.entries()) {
    const t = column(v, TIME), g = column(v, MODULUS), T = column(v, TEMPERATURE), rows = sheet.cells.slice(v.first_row - 1, v.last_row);
    const values = (c: number, w = v, r = rows) => r.map(x => intervalNumber(x[c], w.decimal_comma)).filter((n): n is number => n !== null);
    const positive = g < 0 ? 0 : values(g).filter(n => n > 0).length;
    if (t < 0 || positive < 8 || positive < rows.length / 2) continue;
    const doubts: string[] = [], temperatures = T < 0 ? [] : values(T), low = Math.min(...temperatures), high = Math.max(...temperatures), whole = Math.round((low + high) / 2);
    const steady = temperatures.length > 0 && low > whole - .5 && high < whole + .5, unit = v.units[T] === "K" ? "K" as const : "°C" as const;
    if (temperatures.length && !steady) doubts.push(`The temperature varies from ${low} to ${high} ${unit}. Enter the test temperature.`);
    const named = temperaturesInName(v.result);
    if (steady && named.length === 1 && !named[0].doubt && named[0].unit === unit && Math.abs(Number(named[0].value) - whole) > 1) doubts.push(`The result is named “${v.result}”, but the file measured ${whole} ${unit}.`);
    // The clock of the instrument runs on from interval to interval, so the loading is where the interval before ends.
    const before = found[i - 1], start = values(t)[0], last = before && before.result === v.result && column(before, TIME) === t ? values(t, before, sheet.cells.slice(before.first_row - 1, before.last_row)).pop() : undefined;
    const zero = last !== undefined && last <= start && before.units[t] === v.units[t] ? last : undefined;
    if (zero === undefined && start > (values(t)[1] - start) * 10) doubts.push(`The time starts at ${start} ${v.units[t]}. If the loading was later than time 0, choose t₀ in the Fit step.`);
    const same = curves.some(c => c.name === v.result);
    curves.push({id: id(), name: (v.result || `${stem} · ${i + 1}`).slice(0, 180) + (same && v.number ? `, interval ${v.number}` : ""), series: (v.test || stem).slice(0, 80).trim(),
      pick: {source: file.sha256, sheet: sheet.sheet, first_row: v.first_row, last_row: v.last_row, time_column: t, modulus_column: g, time_unit: TIME_UNITS.includes(v.units[t]) ? v.units[t] : "",
        modulus_unit: MODULUS_UNITS.includes(v.units[g]) ? v.units[g] : "", decimal_comma: v.decimal_comma, ...(zero !== undefined ? {time_zero: zero} : {})},
      temperature: steady ? whole : null, temperature_unit: unit, start_s: null, end_s: null, excluded_rows: [], in_kinetics: true, confirmed: false, ...(zero !== undefined ? {loading: zero} : {}),
      evidence: steady ? `the temperature column, ${low === high ? low : `${low} to ${high}`} ${unit}` : "", doubts});
  }
  if (!curves.length) return {curves, notes: []};
  const others = found.length - curves.length, count = new Map<number, number>();
  for (const c of curves) if (c.temperature !== null) count.set(c.temperature, (count.get(c.temperature) ?? 0) + 1);
  const twice = [...count].filter(([, n]) => n > 1).map(([v]) => v).sort((a, b) => a - b);
  return {curves, notes: [`${file.name}: ${curves.length} relaxation curve${curves.length > 1 ? "s" : ""} found.${others ? ` ${others} other interval${others > 1 ? "s hold" : " holds"} no relaxation modulus and ${others > 1 ? "were" : "was"} not used.` : ""}`,
    ...(twice.length ? [`${twice.join(", ")} ${curves[0].temperature_unit} ${twice.length > 1 ? "were" : "was"} measured more than once. Give the repeats another series name if they should be analysed apart.`] : [])]};
}

/** `defaultSeries` is used when the file names no sample. */
export function propose(file: ReadFile, defaultSeries: string): {curves: Curve[]; notes: string[]} {
  const stem = file.name.replace(/\.[^.]+$/, ""), curves: Curve[] = [], notes: string[] = [], unread: {sheet: Sheet; layout: HeaderLayout; width: number}[] = [];
  const several = file.sheets.length > 1;
  for (const sheet of file.sheets) {
    const {cells} = sheet, where = several ? `${file.name}, sheet ${sheet.sheet}` : file.name;
    if (!cells.length) { if (!several) notes.push(`${where} is empty.`); continue; }
    const tables = intervals(cells), read = tables.length ? fromIntervals(file, sheet, tables, stem) : null;
    if (read?.curves.length) { curves.push(...read.curves); notes.push(...read.notes); continue; }
    const layout = suggestLayout(cells), width = cells[0].length, last = layout.endRow ?? cells.length;
    const columns = Array.from({length: width}, (_, i) => column(cells, layout, i));
    const add = (t: number, g: number, read: Read, rows: [number, number], doubts: string[], many: boolean) => {
      const sample = readSample(stem, cells, layout), label = [stem, several ? sheet.sheet : "", many ? columns[g].header || columnLetter(g) : ""].filter(Boolean).join(" · ");
      curves.push({id: id(), name: label.slice(0, 200), series: (sample.value || (many || several ? stem : defaultSeries)).slice(0, 80),
        pick: {source: file.sha256, sheet: sheet.sheet, first_row: rows[0] + 1, last_row: rows[1], time_column: t, modulus_column: g,
          time_unit: columns[t].unit, modulus_unit: columns[g].unit, decimal_comma: Boolean(layout.decimalComma)},
        temperature: read.temperature, temperature_unit: read.unit, start_s: null, end_s: null, excluded_rows: [], in_kinetics: true, confirmed: false,
        evidence: read.evidence, doubts: [...doubts, ...columns[t].doubts, ...columns[g].doubts, ...read.doubts].slice(0, 20)});
    };
    const times = columns.flatMap((c, i) => c.role === "time" ? [i] : []), moduli = columns.flatMap((c, i) => c.role === "modulus" ? [i] : []);
    const bare = layout.namesRow === null && width === 2;
    const pairs = bare ? [[0, 1]] : moduli.flatMap(g => { const t = times.filter(i => i < g).pop() ?? times[0]; return t === undefined ? [] : [[t, g]]; });
    if (!pairs.length) { unread.push({sheet, layout, width}); continue; }
    // "1,250" alone does not say whether the comma marks decimals or thousands.
    const commas = layout.decimalComma ? cells.slice(layout.dataRow, last).flat().filter(c => /^\s*[+-]?\d+,\d+\s*$/.test(c)) : [];
    const unclear = commas.length > 0 && commas.every(c => /,\d{3}\s*$/.test(c)) ? [`The comma is read as a decimal mark: “${commas[0].trim()}” is ${commas[0].trim().replace(",", ".")}. If it separates thousands, open Rows and clear that box.`] : [];
    const order = [...unclear, ...bare ? ["The file has no column names. The first column is taken as time and the second as relaxation modulus."] : []];
    const fromFile = (): Read => {
      const inSheet = several ? temperaturesInName(sheet.sheet ?? "") : [];
      if (inSheet.length === 1 && !inSheet[0].doubt) return {temperature: Number(inSheet[0].value), unit: inSheet[0].unit as "°C", evidence: `“${inSheet[0].text}” in the sheet name`, doubts: []};
      const t = readTemperature(stem, cells, layout, columns.map(c => c.choice));
      return {temperature: t.value ? cellNumber(t.value) : null, unit: t.unit as "°C", evidence: t.evidence, doubts: t.question ? [t.question] : []};
    };
    for (const [t, g] of pairs) {
      const named = [g, t].map(i => columns[i]).find(c => c.temperature);
      // The temperature column of this group: the nearest one to the left, after the previous modulus.
      const before = moduli.filter(i => i < g).pop() ?? -1, single = columns.filter(c => c.role === "temperature").length === 1;
      const at = columns.findIndex((c, i) => c.role === "temperature" && (single || i > before && i < g));
      const runs = at < 0 ? [] : blocks(cells, at, layout.dataRow, last), unit = at < 0 ? "°C" : (columns[at].unit || "°C") as "°C" | "K";
      const unsaid = at >= 0 && !columns[at].unit ? [`Column ${columnLetter(at)} states no temperature unit. It is read as °C.`] : [], from = `column ${columnLetter(at)}`;
      const many = pairs.length > 1, whole: [number, number] = [layout.dataRow, last];
      if (named) add(t, g, {temperature: Number(named.temperature), unit: named.temperatureUnit as "°C", evidence: `the column name “${named.header}”`, doubts: []}, whole, order, many);
      else if (runs.length === 1) add(t, g, {temperature: runs[0].value, unit, evidence: from, doubts: unsaid}, whole, order, many);
      else if (runs.length > 1 && runs.length <= 40 && runs.every(r => r.to - r.from >= 8) && new Set(runs.map(r => r.value)).size === runs.length)
        for (const r of runs) add(t, g, {temperature: r.value, unit, evidence: `${from}, rows ${r.from + 1} to ${r.to}`, doubts: unsaid}, [r.from, r.to], order, many);
      else if (runs.length > 1) {
        const values = runs.map(r => r.value), low = values.reduce((a, b) => Math.min(a, b)), high = values.reduce((a, b) => Math.max(a, b));
        add(t, g, {temperature: null, unit, evidence: "", doubts: [`The temperature in ${from} varies from ${low} to ${high}. Enter the test temperature.`]}, whole, order, many);
      } else add(t, g, fromFile(), whole, order, many);
    }
  }
  for (const {sheet, layout, width} of unread) {
    const where = several ? `Sheet ${sheet.sheet} of ${file.name}` : file.name;
    if (curves.length || width < 2) { notes.push(`${where} was not used: no time and relaxation modulus columns were found.`); continue; }
    curves.push({id: id(), name: (several ? `${stem} · ${sheet.sheet}` : stem).slice(0, 200), series: defaultSeries,
      pick: {source: file.sha256, sheet: sheet.sheet, first_row: layout.dataRow + 1, last_row: layout.endRow ?? sheet.cells.length, time_column: 0, modulus_column: 0,
        time_unit: "", modulus_unit: "", decimal_comma: Boolean(layout.decimalComma)}, temperature: null, temperature_unit: "°C", start_s: null, end_s: null,
      excluded_rows: [], in_kinetics: true, evidence: "", doubts: ["The columns were not recognised. Choose the time and the relaxation modulus."], confirmed: false});
  }
  for (const s of file.sheets) for (const n of s.notes) if (/not UTF-8/.test(n)) notes.push(`${file.name}: ${n}`);
  return {curves, notes};
}
