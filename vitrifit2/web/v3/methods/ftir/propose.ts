/** Finds the spectra in a file: which columns, units and signal it states. Everything is a proposal that the researcher sees and
 * confirms. What the file does not say stays empty; `likely` then tells what the values look like, and nothing is set before a click. */
import {columnLetter, cellNumber, commaToPoint, suggestLayout, type HeaderLayout} from "../../../src/workbookModel.ts";
import type {ReadFile} from "../../common.ts";
import type {Spectrum} from "./model.ts";

type Column = {role: "x" | "y" | ""; unit: string; signal: string; text: string; numbers: number};
const SUPER = (t: string) => t.replace(/⁻¹/g, "-1").replace(/[−–]/g, "-").toLowerCase().replace(/\s+/g, " ").trim();
const CM = /(?<![a-z])cm\s?\^?\s?\(?-\s?1\)?|1\s?\/\s?cm|(?<![a-z])cm\*\*-1/, M = /(?<![a-z])m\s?\^?\(?-1\)?|1\s?\/\s?m(?![a-z])/, UM = /(?<![a-z])[uµμ]m(?![a-z])|micron|micrometer|micrometre/;
export function positionUnit(text: string): string { const t = SUPER(text); return CM.test(t) ? "cm⁻¹" : UM.test(t) ? "µm" : M.test(t) ? "m⁻¹" : ""; }
/** The signal that a text states. "transmittance" alone leaves open whether 1 or 100 is full scale. */
export function signalIn(text: string): {signal: string; is: boolean} {
  const t = SUPER(text), trans = /transmi(ttance|ssion)|^t$/.test(t);
  if (/%\s?t(?![a-z])|%\s?transm|\bt\s?[([]?%/.test(t) || trans && /%|percent/.test(t)) return {signal: "transmittance_percent", is: true};
  if (trans && /fraction/.test(t)) return {signal: "transmittance_fraction", is: true};
  if (trans) return {signal: "", is: true};
  if (/absorbance|absorption|^abs\.?(?![a-z])|^a(\.?u\.?)?$|[([]\s*au\s*[)\]]/.test(t)) return {signal: "absorbance", is: true};
  if (/^a\.u\.$|arbitrary/.test(t)) return {signal: "arbitrary", is: true};
  if (/reflect|kubelka|atr|single beam|intensity|signal/.test(t)) return {signal: "", is: true};
  return {signal: "", is: false};
}
function column(cells: string[][], layout: HeaderLayout, i: number, last: number): Column {
  const cell = (r: number | null) => r === null ? "" : (cells[r]?.[i] ?? "").trim(), name = cell(layout.namesRow), unit = cell(layout.unitsRow), text = [name, unit].filter(Boolean).join(" ");
  let numbers = 0;
  for (let r = layout.dataRow; r < last; r++) if (cellNumber(commaToPoint(cells[r]?.[i] ?? "")) !== null) numbers++;
  const named = signalIn(name), byUnit = signalIn(unit), y = {is: named.is || byUnit.is, signal: named.signal || (/^a\.?u\.?$/i.test(unit) && named.is ? "" : byUnit.signal) || (/^%$/.test(unit) && named.is ? signalIn(name + " %").signal : "") || (unit === "fraction" ? signalIn(name + " fraction").signal : "")};
  const position = /wave\s?-?(number|length)|frequency|raman shift/i.test(name) || Boolean(positionUnit(name) || positionUnit(unit));
  return {role: position && !named.is ? "x" : y.is ? "y" : "", unit: positionUnit(unit) || positionUnit(name), signal: y.signal, text, numbers};
}
/** "XUNITS;1/CM" and the like above or below the table, as spectrometer software writes them. */
function metadata(cells: string[][], from: number, to: number) {
  const out = {unit: "", signal: "", title: "", said: [] as string[]};
  cells.forEach((r, i) => {
    if (i >= from && i < to) return;
    const key = SUPER(r[0] ?? "").replace(/[#\s:=]/g, ""), value = (r[1] ?? "").trim();
    if (key === "xunits" && value) { out.unit = positionUnit(value); out.said.push(`“${r[0].trim()} ${value}” in row ${i + 1}`); }
    if (key === "yunits" && value) { out.signal = signalIn(value).signal; out.said.push(`“${r[0].trim()} ${value}” in row ${i + 1}`); }
    if (key === "xydata" && value) out.title = value;
  });
  return out;
}
let counter = 0;
const id = () => "s" + Date.now().toString(36) + (++counter).toString(36) + Math.random().toString(36).slice(2, 6);

export function propose(file: ReadFile): {spectra: Spectrum[]; notes: string[]} {
  const stem = file.name.replace(/\.[^.]+$/, ""), spectra: Spectrum[] = [], notes: string[] = [], several = file.sheets.length > 1;
  for (const {sheet, cells, notes: said} of file.sheets) {
    const where = several ? `${file.name}, sheet ${sheet}` : file.name;
    for (const n of said) if (/not UTF-8|JASCO/.test(n)) notes.push(`${where}: ${n}`);
    if (!cells.length) { notes.push(`${where} is empty.`); continue; }
    const layout = suggestLayout(cells), last = layout.endRow ?? cells.length, meta = metadata(cells, layout.dataRow, last);
    // "XYDATA" marks the start of the values. It names no column.
    if (/^\W*xydata/i.test(cells[layout.namesRow ?? 0]?.[0] ?? "")) { layout.namesRow = null; layout.unitsRow = null; }
    const all = Array.from({length: cells[0].length}, (_, i) => column(cells, layout, i, last)), filled = all.flatMap((c, i) => c.numbers > 1 ? [i] : []);
    if (filled.length < 2) { notes.push(`${where} was not used: no two columns with numbers were found.`); continue; }
    const stated = filled.filter(i => all[i].role === "x"), xs = stated.length ? stated : [filled[0]];
    const ys = filled.filter(i => !xs.includes(i)), signals = ys.filter(i => all[i].role === "y");
    // A column that names its signal, or, when no column does, every other column with numbers: tables of spectra head them with the samples.
    const used = signals.length && signals.length < ys.length && stated.length ? signals : ys;
    if (!used.length) { notes.push(`${where} was not used: no signal column was found.`); continue; }
    if (used.length < ys.length) notes.push(`${where}: column ${ys.filter(i => !used.includes(i)).map(columnLetter).join(", ")} is not taken as a spectrum.`);
    const commas = layout.decimalComma ? cells.slice(layout.dataRow, last).flat().filter(c => /^\s*[+-]?\d+,\d+\s*$/.test(c)) : [];
    const unclear = commas.length > 0 && commas.every(c => /,\d{3}\s*$/.test(c)) ? [`The comma is read as a decimal mark: “${commas[0].trim()}” is ${commas[0].trim().replace(",", ".")}. If it separates thousands, open Rows and clear that box.`] : [];
    for (const y of used) {
      const x = xs.filter(i => i < y).pop() ?? xs[0], label = [stem, several ? sheet : "", used.length > 1 ? all[y].text || columnLetter(y) : ""].filter(Boolean).join(" · ");
      const evidence = [all[x].role === "x" ? `“${all[x].text}”` : "", all[y].role === "y" && all[y].text !== "Signal" ? `“${all[y].text}”` : "", ...meta.said, meta.title ? `title “${meta.title}”` : ""].filter(Boolean).join(", ");
      spectra.push({id: id(), name: label.slice(0, 200), confirmed: false, evidence: evidence.slice(0, 2000),
        doubts: [...unclear, ...stated.length || meta.unit || all[x].text === "Position" ? [] : [`No column is named as the position. Column ${columnLetter(x)} is taken as the position and ${columnLetter(y)} as the signal.`]],
        pick: {source: file.sha256, sheet, first_row: layout.dataRow + 1, last_row: last, x_column: x, y_column: y, x_unit: all[x].unit || meta.unit, signal: all[y].signal || meta.signal, decimal_comma: Boolean(layout.decimalComma)}});
    }
  }
  return {spectra, notes};
}

/** What the values look like when the file does not say it. Shown as an offer, never set by itself. */
export function likely(cells: string[][], s: Spectrum): {x_unit: string; signal: string; range: string} {
  const p = s.pick, read = (c: number) => {
    let low = Infinity, high = -Infinity;
    for (let r = p.first_row - 1; r < Math.min(p.last_row, cells.length); r++) { const t = cells[r]?.[c] ?? "", v = cellNumber(p.decimal_comma ? commaToPoint(t) : t); if (v !== null) { low = Math.min(low, v); high = Math.max(high, v); } }
    return {low, high};
  };
  const x = read(p.x_column), y = read(p.y_column), n = (v: number) => String(+v.toPrecision(4));
  return {x_unit: x.low >= 50 && x.high >= 1000 && x.high <= 15_000 ? "cm⁻¹" : x.low >= .5 && x.high <= 50 && x.high > 5 ? "µm" : "",
    signal: y.low > -10 && y.high > 20 && y.high <= 150 ? "transmittance_percent" : "", range: `${n(x.low)} to ${n(x.high)}, signal ${n(y.low)} to ${n(y.high)}`};
}
