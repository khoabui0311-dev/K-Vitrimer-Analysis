/** DMA temperature ramps: E′, E″ and tan δ, glass transition, plateau moduli, crosslink density. */
import type {Method} from "../../method.ts";
import {propose, stateOf, summary, type Analysis} from "./model.ts";
import DataStep from "./DataStep.tsx";
import AnalyseStep from "./AnalyseStep.tsx";
import FigureStep from "./FigureStep.tsx";

let limit = 60;
const method: Method<Analysis> = {
  steps: [{name: "Data", view: DataStep}, {name: "Analyse", view: AnalyseStep}, {name: "Figure", view: FigureStep}],
  hint: "A temperature ramp with E′ and E″ or tan δ. TRIOS files (.tri, .xls) of a DMA850 open as they are.",
  accept: ".csv,.txt,.tsv,.xlsx,.xls,.tri", legacy: [".vdma"],
  newAnalysis: () => ({samples: [], results: {}}), summary, setup: info => { limit = info.samples; },
  add: (file, a) => {
    const p = propose(file);
    if (a.samples.length + p.samples.length > limit) return {analysis: a, notes: [`${file.name} was not added: an analysis holds up to ${limit} samples.`]};
    return {analysis: p.samples.length ? {...a, samples: [...a.samples, ...p.samples]} : a, notes: p.notes};
  },
  sources: a => a.samples.map(s => s.pick.source),
  openAt: a => a.samples.some(s => !s.confirmed) ? "Data" : a.samples.every(s => stateOf(a, s) === "current") && a.samples.some(s => a.results[s.id].items.length) ? "Figure" : "Analyse",
  fileName: a => `${a.samples[0]?.material || a.samples[0]?.name || "Untitled"} DMA`,
};
export default method;
