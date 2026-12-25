/** Finds the curves over temperature in a file. Everything is a proposal that the researcher sees and confirms. */
import {columnLetter, cellNumber, suggestLayout, type HeaderLayout} from "../../src/workbookModel.ts";
import type {ReadFile, Sheet} from "../common.ts";
import {newId, type CurveBase, type Pick} from "./model.ts";

export type Role = {key: string; units: string[]; name: RegExp; not?: RegExp; optional?: boolean};
export type Stated = {/** name of the file */ file: string; /** what the file says beside the table, as name and value */ pairs: [string, string][]; stem: string};
const TEMPERATURE: Role = {key: "t", units: ["°C", "K"], name: /^(sample |program(me)? )?temp|^t(s|r)?$/i};
/** The unit of the list that a text writes, and whether it was written in another way. */
function unitFor(text: string, units: string[]): string {
  const t = text.trim().replace(/^[([]\s*(.*?)\s*[)\]]$/, "$1").replace(/\s*\/\s*/g, "/").replace(/μ/g, "µ").replace(/º|℃/g, "°").replace(/°$/, "°C");
  return units.find(u => u === t || u === t.replace(/(^|\/)(deg ?)?C$/, "$1°C")) ?? "";
}
function header(cells: string[][], layout: HeaderLayout, i: number) {
  const name = (layout.namesRow === null ? "" : cells[layout.namesRow]?.[i] ?? "").trim(), below = (layout.unitsRow === null ? "" : cells[layout.unitsRow]?.[i] ?? "").trim();
  const inside = /^(.+?)\s*(?:\(([^()]+)\)|\[([^[\]]+)\]|\s\/\s*(\S+))$/.exec(name);
  return {name, plain: (inside?.[1] ?? name).trim(), unit: below || (inside?.[2] ?? inside?.[3] ?? inside?.[4] ?? "")};
}
/** "Name, value" and "Name: value" lines outside the table. */
export function pairsOf(rows: string[][]): [string, string][] {
  return rows.flatMap(r => { const c = r.map(x => x.trim()).filter(Boolean), m = c.length === 1 ? /^([^:=]{2,40})[:=]\s*(.+)$/.exec(c[0]) : null;
    return m ? [[m[1].trim(), m[2].trim()] as [string, string]] : c.length >= 2 ? [[c[0].replace(/[:=]\s*$/, ""), c.slice(1).join(" ")] as [string, string]] : c.length ? [["", c[0]] as [string, string]] : []; });
}
/** A mass such as "5,59 mg" beside a name such as "Sample Mass" or "Size". */
export function statedMass(s: Stated): {value: number; unit: string; text: string} | null {
  for (const [k, v] of s.pairs) if (/^(sample )?(mass|size|weight)$|^initial (mass|weight)$/i.test(k)) {
    const m = /^(\d+(?:[.,]\d+)?)\s*(mg|µg|μg|g)$/.exec(v.trim()), n = m && cellNumber(m[1].replace(",", "."));
    if (m && n) return {value: n, unit: m[2].replace("μ", "µ"), text: `${k}: ${v.trim()}`};
  }
  return null;
}
/** How far the temperature goes in a table, and whether it ends below its start. */
function scanned(rows: string[][], at: number) {
  const v = rows.map(r => cellNumber((r[at] ?? "").replace(",", "."))).filter((n): n is number => n !== null);
  let low = Infinity, high = -Infinity;
  for (const x of v) { low = Math.min(low, x); high = Math.max(high, x); }
  return {span: high - low, down: v.length > 1 && v[v.length - 1] < v[0]};
}

/** `signal` is the measured quantity, `extra` are optional columns. `finish` adds what the method keeps with a curve. */
export function propose<C extends CurveBase>(file: ReadFile, signal: Role & {words: string; best: (units: string[], extra: Record<string, string>) => number}, extra: Role[],
  finish: (c: CurveBase, stated: Stated, sheet: {cells: string[][]; layout: HeaderLayout}) => C): {curves: C[]; notes: string[]} {
  const stem = file.name.replace(/\.[^.]+$/, ""), notes: string[] = [], found: {c: C; down: boolean; sheet: Sheet; order: string}[] = [], idle: string[] = [], unread: {sheet: Sheet; layout: HeaderLayout}[] = [];
  const page = (s: Sheet) => s.cells.length > 0 && s.cells[0].length <= 2 && !s.cells.some(r => r.length > 1 && r.every(x => cellNumber(x) !== null));  // names with values, no table
  const general = file.sheets.filter(page).flatMap(s => pairsOf(s.cells));
  const several = file.sheets.length > 1;
  for (const sheet of file.sheets) {
    const {cells} = sheet;
    if (!cells.length || cells[0].length < 2) continue;
    const layout = suggestLayout(cells), width = cells[0].length, last = layout.endRow ?? cells.length, heads = Array.from({length: width}, (_, i) => header(cells, layout, i));
    const numeric = Array.from({length: width}, (_, i) => cells.slice(layout.dataRow, layout.dataRow + 20).some(r => /\d/.test(r[i] ?? "") && cellNumber((r[i] ?? "").replace(",", ".")) !== null));
    if (!numeric.some(Boolean)) continue;
    const named = (r: Role, i: number) => numeric[i] && r.name.test(heads[i].plain) && !r.not?.test(heads[i].plain) && (!heads[i].unit || Boolean(unitFor(heads[i].unit, r.units)) || r.key === "t");
    const all = [TEMPERATURE, signal, ...extra];
    const matches = (r: Role) => { const byName = heads.flatMap((_, i) => named(r, i) ? [i] : []);
      // Without a known name the unit tells the quantity, unless the name belongs to another one.
      return byName.length ? byName : heads.flatMap((h, i) => numeric[i] && h.unit && unitFor(h.unit, r.units) && !all.some(o => o !== r && named(o, i)) ? [i] : []); };
    const temperatures = matches(TEMPERATURE), signals = matches(signal), title = sheet.sheet ?? "";
    const bare = layout.namesRow === null && width === 2;
    if (bare) { temperatures.splice(0, 9, 0); signals.splice(0, 9, 1); }
    if (several && page(sheet)) continue;
    if (!temperatures.length || !signals.length) { unread.push({sheet, layout}); continue; }
    const others: Record<string, number[]> = Object.fromEntries(extra.map(r => [r.key, matches(r).filter(i => !temperatures.includes(i) && !signals.includes(i))]));
    const column = (r: Role, at: number) => ({at, unit: unitFor(heads[at].unit, r.units)});
    // Each signal belongs to the nearest temperature on its left. Signals of one temperature with different units are one measurement.
    const groups = new Map<number, number[]>();
    for (const s of signals) { const t = temperatures.length === signals.length || temperatures.length > 1 && signals.length > 1 ? temperatures.filter(i => i < s).pop() ?? temperatures[0] : temperatures[0]; groups.set(t, [...groups.get(t) ?? [], s]); }
    const commas = layout.decimalComma ? cells.slice(layout.dataRow, last).flat().filter(x => /^\s*[+-]?\d+,\d+\s*$/.test(x)) : [];
    const doubts = [...(commas.length && commas.every(x => /,\d{3}\s*$/.test(x)) ? [`The comma is read as a decimal mark: “${commas[0].trim()}” is ${commas[0].trim().replace(",", ".")}. If it separates thousands, open Rows and clear that box.`] : []),
      ...(bare ? [`The file has no column names. The first column is taken as temperature and the second as ${signal.words}.`] : []),
      ...(groups.size === 1 && temperatures.length > 1 ? [`Columns ${temperatures.map(columnLetter).join(" and ")} both hold a temperature. Column ${columnLetter(temperatures[0])} is used.`] : [])];
    const stated: Stated = {file: file.name, stem, pairs: [...pairsOf([...cells.slice(0, layout.namesRow ?? layout.dataRow), ...cells.slice(last)]), ...general]};
    for (const [t, list] of groups) {
      const units = list.map(i => unitFor(heads[i].unit, signal.units)), one = list.length > 1 && new Set(units).size === units.length;
      const near = Object.fromEntries(extra.flatMap(r => { const i = others[r.key].find(i => i > t) ?? others[r.key][0]; return i === undefined ? [] : [[r.key, column(r, i)]]; }));
      for (const s of one ? [list[signal.best(units, Object.fromEntries(Object.entries(near).map(([k, c]) => [k, c.unit])))]] : list) {
        const pick: Pick = {source: file.sha256, sheet: sheet.sheet, first_row: layout.dataRow + 1, last_row: last, decimal_comma: Boolean(layout.decimalComma),
          columns: {t: column(TEMPERATURE, t), [signal.key]: column(signal, s), ...near}};
        const range = scanned(cells.slice(layout.dataRow, last), t), step = `${title} ${cells[0]?.[0] ?? ""}`;
        // An instrument writes each step of its program into a sheet. A hold or a jump is no scan.
        if (several && (range.span < 5 || /equilibrate|isothermal|jump|equilibrer|isotherme/i.test(title))) { idle.push(title); continue; }
        const label = [stem, list.length > 1 && !one ? heads[s].plain || columnLetter(s) : groups.size > 1 ? columnLetter(s) : ""].filter(Boolean).join(" · ");
        const also = one ? [`The file also holds ${signal.words} in ${list.filter(i => i !== s).map(i => `${heads[i].unit} (column ${columnLetter(i)})`).join(" and ")}.`] : [];
        found.push({sheet, down: range.down, order: "", c: finish({id: newId("c"), name: label, pick, confirmed: false, doubts, evidence: also}, {...stated, pairs: [...stated.pairs, ["", step]]}, {cells, layout})});
      }
    }
  }
  // The scans of one instrument file are named by their direction and order.
  if (new Set(found.map(f => f.sheet.sheet)).size > 1) for (const f of found) {
    const same = found.filter(o => o.down === f.down && o.c.name === f.c.name), sheets = [...new Set(same.map(o => o.sheet.sheet))];
    f.order = `${f.down ? "cooling" : "heating"}${sheets.length > 1 ? " " + (sheets.indexOf(f.sheet.sheet) + 1) : ""}`;
  }
  const curves = found.map(f => ({...f.c, name: (f.order ? `${f.c.name}, ${f.order}` : f.c.name).slice(0, 200)}));
  if (idle.length) notes.push(`${file.name}: ${idle.length} step${idle.length > 1 ? "s" : ""} without a temperature scan ${idle.length > 1 ? "were" : "was"} not used (${idle.slice(0, 4).join("; ")}${idle.length > 4 ? "; …" : ""}).`);
  for (const {sheet, layout} of unread) {
    const where = several ? `Sheet ${sheet.sheet} of ${file.name}` : file.name;
    if (curves.length) { notes.push(`${where} was not used: no temperature and ${signal.words} columns were found.`); continue; }
    curves.push(finish({id: newId("c"), name: stem.slice(0, 200), confirmed: false, evidence: [], doubts: [`The columns were not recognised. Choose the temperature and the ${signal.words}.`],
      pick: {source: file.sha256, sheet: sheet.sheet, first_row: layout.dataRow + 1, last_row: layout.endRow ?? sheet.cells.length, decimal_comma: Boolean(layout.decimalComma),
        columns: {t: {at: 0, unit: ""}, [signal.key]: {at: 0, unit: ""}}}}, {file: file.name, stem, pairs: general}, {cells: sheet.cells, layout}));
  }
  if (!curves.length && !notes.length) notes.push(`${file.name} holds no table with a temperature and ${signal.words} column.`);
  // What was said while reading a sheet that is not used does not matter here.
  const used = new Set(curves.map(c => c.pick.sheet));
  const said = [...new Set(file.sheets.filter(s => used.has(s.sheet)).flatMap(s => s.notes))];
  if (said.length) notes.push(`${file.name}: ${said.join(" ")}`);
  return {curves, notes};
}
