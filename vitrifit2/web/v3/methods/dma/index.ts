/** DMA: temperature ramps, heating and cooling runs side by side, several frequencies, isothermal holds. */
import type {Method} from "../../method.ts";
import {holdDone, newAnalysis, propose, stateOf, summary, type Analysis} from "./model.ts";
import DataStep from "./DataStep.tsx";
import AnalyseStep from "./AnalyseStep.tsx";
import CompareStep from "./CompareStep.tsx";
import FigureStep from "./FigureStep.tsx";

let limit = 60;
const method: Method<Analysis> = {
  steps: [{name: "Data", view: DataStep}, {name: "Analyse", view: AnalyseStep}, {name: "Compare", view: CompareStep}, {name: "Figure", view: FigureStep}],
  hint: "Temperature ramps with E′ and E″ or tan δ, at one or several frequencies, and isothermal holds. TRIOS files (.tri, .xls) of a DMA850 open as they are.",
  accept: ".csv,.txt,.tsv,.xlsx,.xls,.tri", legacy: [".vdma"],
  newAnalysis, summary, setup: info => { limit = info.samples; },
  add: (file, a) => {
    const p = propose(file);
    if (a.samples.length + p.samples.length > limit || a.holds.length + p.holds.length > limit) return {analysis: a, notes: [`${file.name} was not added: an analysis holds up to ${limit} samples.`]};
    return {analysis: p.samples.length || p.holds.length ? {...a, samples: [...a.samples, ...p.samples], holds: [...a.holds, ...p.holds]} : a, notes: p.notes};
  },
  sources: a => [...a.samples, ...a.holds].map(s => s.pick.source),
  openAt: a => [...a.samples, ...a.holds].some(s => !s.confirmed) ? "Data" : a.samples.every(s => stateOf(a, s) === "current") && a.holds.every(h => holdDone(a, h)) && (a.holds.length > 0 || a.samples.some(s => a.results[s.id].items.length)) ? "Figure" : "Analyse",
  fileName: a => `${(a.samples[0] ?? a.holds[0])?.material || (a.samples[0] ?? a.holds[0])?.name || "Untitled"} DMA`,
};
export default method;
