/** DSC: glass transition, melting and crystallization on heating and cooling scans. */
import type {Method} from "../../method.ts";
import type {CurveBase} from "../../thermal/model.ts";
import {propose, statedMass, type Stated} from "../../thermal/propose.ts";
import {newAnalysis, summary, HEAT_UNITS, total, type Analysis, type Curve} from "./model.ts";
import {AnalysePage, DataPage, FigurePage} from "./steps.tsx";

let limit = 40;
const HEAT = {key: "heat", units: HEAT_UNITS, name: /^(norm(ali[sz]ed)? )?heat ?flow|^dsc$|^hf$/i, not: /revers|baseline|t4|t1|tzero/i, words: "heat flow",
  best: (units: string[]) => Math.max(0, units.findIndex(u => u && !total(u)))};
function finish(c: CurveBase, s: Stated): Curve {
  const mass = statedMass(s), exo = s.pairs.find(([k, v]) => /exotherm/i.test(k) && /^(up|down)$/i.test(v.trim())), text = s.pairs.map(p => p.join(" ")), evidence = [...c.evidence];
  const both = text.map(t => /\b(endo|exo)\w*\s+(up|down)\b/i.exec(t)).find(Boolean), up = exo ? /up/i.test(exo[1]) ? "endo-down" : "endo-up" : both ? /endo/i.test(both[1]) === /up/i.test(both[2]) ? "endo-up" : "endo-down" : "";
  const rate = text.map(t => /(\d+(?:[.,]\d+)?)\s*(°C|K)\s*\/?\s*min/.exec(t)).find(Boolean);
  const read = [...(mass ? [mass.text] : []), ...(up ? [`exotherm ${up === "endo-down" ? "up" : "down"}`] : []), ...(rate ? [rate[0].trim()] : [])], tri = !up && /\.tri$/i.test(s.file);
  if (read.length) evidence.push(`From the file: ${read.join("; ")}.`);
  return {...c, evidence, doubts: tri ? [...c.doubts, "A .tri file does not tell the direction. In the files checked so far, endothermic is down."] : c.doubts, sign: tri ? "endo-down" : up, mass: mass?.value ?? null, mass_unit: mass?.unit ?? "mg", per_gram: Boolean(mass) && total(c.pick.columns.heat.unit), advancing_only: false, rate: rate ? Number(rate[1].replace(",", ".")) : null, rate_unit: rate ? `${rate[2]}/min` : "°C/min", min_span_c: 5, reversal_c: 1};
}
const method: Method<Analysis> = {
  steps: [{name: "Data", view: DataPage}, {name: "Analyse", view: AnalysePage}, {name: "Figure", view: FigurePage}],
  hint: "Temperature and heat flow. One file can hold several heating and cooling scans.",
  accept: ".csv,.txt,.tsv,.xlsx,.xls,.tri",
  newAnalysis, summary, setup: info => { limit = info.curves; },
  add: (file, a) => { const p = propose<Curve>(file, HEAT, [], finish);
    if (a.curves.length + p.curves.length > limit) return {analysis: a, notes: [`${file.name} was not added: an analysis holds up to ${limit} curves.`]};
    return {analysis: p.curves.length ? {...a, curves: [...a.curves, ...p.curves]} : a, notes: p.notes}; },
  sources: a => a.curves.map(c => c.pick.source),
  openAt: a => a.curves.some(c => !c.confirmed) ? "Data" : "Analyse",
  fileName: a => `${a.curves[0]?.name.replace(/, (heating|cooling).*$/, "").trim() || "Untitled"} DSC`,
};
export default method;
