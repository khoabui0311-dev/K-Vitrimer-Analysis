/** TGA: mass loss, residue, DTG and decomposition onset. */
import type {Method} from "../../method.ts";
import {cellNumber} from "../../../src/workbookModel.ts";
import type {CurveBase} from "../../thermal/model.ts";
import {propose, statedMass, type Role, type Stated} from "../../thermal/propose.ts";
import {MASS_UNITS, TIME_UNITS, absolute, newAnalysis, summary, type Analysis, type Curve} from "./model.ts";
import {AnalysePage, DataPage, FigurePage, setDtgUnits} from "./steps.tsx";

let limit = 40;
const DTG: Role = {key: "dtg", units: [], name: /deriv|^dtg|dm\/d|dw\/d/i}, TIME: Role = {key: "time", units: TIME_UNITS, name: /^time/i};
const MASS = {key: "mass", units: MASS_UNITS, name: /^(sample )?(weight|mass|tga?)\b|^residual (weight|mass)/i, not: /deriv|loss|flow/i, words: "mass",
  // With a DTG column the mass that has its unit is used, because both must be on the same basis.
  best: (units: string[], extra: Record<string, string>) => Math.max(0, extra.dtg ? units.findIndex(u => u !== "" && extra.dtg.startsWith(u)) : units.findIndex(absolute))};
const GASES: [RegExp, string][] = [[/\b(n2|nitrogen|azote)\b/i, "Nitrogen"], [/\b(ar|argon)\b/i, "Argon"], [/\bair\b/i, "Air"], [/\b(o2|oxygen)\b/i, "Oxygen"], [/\b(he|helium)\b/i, "Helium"]];
function finish(c: CurveBase, s: Stated, {cells, layout}: {cells: string[][]; layout: {namesRow: number | null; unitsRow: number | null}}): Curve {
  const evidence = [...c.evidence], doubts = [...c.doubts], mass = statedMass(s), percent = !absolute(c.pick.columns.mass.unit), names = layout.namesRow === null ? [] : cells[layout.namesRow];
  const column = names.findIndex(n => /^(gas|atmosphere|purge gas)$/i.test(n.trim())), text = s.pairs.find(([k]) => /gas|atmosphere/i.test(k) && !/2$|error|flow/i.test(k))?.[1] ?? "", from = GASES.find(([r]) => r.test(text)), name = GASES.find(([r]) => r.test(s.stem.replace(/[_-]/g, " ")));
  const gas = column >= 0 ? "" : (from ?? name)?.[1] ?? "";
  if (column >= 0) evidence.push(`The atmosphere is read row by row from the column ${names[column].trim()}.`); else if (gas) evidence.push(from ? `From the file: ${text}.` : `${gas} comes from the file name.`);
  // A file with both the mass and its percentage states what 100 % was.
  const units = layout.unitsRow === null ? [] : cells[layout.unitsRow], at = percent && !mass ? units.findIndex((u, i) => absolute(u.trim()) && MASS.name.test(names[i] ?? "")) : -1, last = cells.slice(0, c.pick.last_row);
  const full = (r: string[]) => { const m = at < 0 ? null : cellNumber(r[at]?.replace(",", ".") ?? ""), p = cellNumber(r[c.pick.columns.mass.at]?.replace(",", ".") ?? ""); return m !== null && p ? m / p * 100 : null; };
  const start = full(cells[c.pick.first_row - 1] ?? []), end = full(last[last.length - 1] ?? []), whole = start && end && Math.abs(end / start - 1) < .005 ? Number(start.toPrecision(6)) : null;
  if (whole) evidence.push(`100 % is ${whole} ${units[at].trim()}, from the first row of both columns.`);
  if (percent && mass) evidence.push(`From the file: ${mass.text}.`);
  return {...c, evidence, doubts, gas, gas_column: column >= 0 ? column : null, reference: percent ? mass || whole ? "mass" : "" : "first", reference_row: null, reference_mass: percent ? mass?.value ?? whole : null, reference_unit: mass?.unit ?? (whole ? units[at].trim() : "mg"), percent: true};
}
const method: Method<Analysis> = {
  steps: [{name: "Data", view: DataPage}, {name: "Analyse", view: AnalysePage}, {name: "Figure", view: FigurePage}],
  hint: "Temperature and sample mass, in mg or %.",
  newAnalysis, summary, setup: info => { limit = info.curves; DTG.units = info.dtg_units; setDtgUnits(info.dtg_units); },
  add: (file, a) => { const p = propose<Curve>(file, MASS, [DTG, TIME], finish);
    if (a.curves.length + p.curves.length > limit) return {analysis: a, notes: [`${file.name} was not added: an analysis holds up to ${limit} curves.`]};
    return {analysis: p.curves.length ? {...a, curves: [...a.curves, ...p.curves]} : a, notes: p.notes}; },
  sources: a => a.curves.map(c => c.pick.source),
  openAt: a => a.curves.some(c => !c.confirmed) ? "Data" : "Analyse",
  fileName: a => `${a.curves[0]?.name.trim() || "Untitled"} TGA`,
};
export default method;
