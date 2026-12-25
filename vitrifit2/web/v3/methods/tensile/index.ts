/** Tensile tests: stress–strain curves, modulus, strength, strain at break, toughness, yield, corrections. */
import type {Method} from "../../method.ts";
import {newAnalysis, partOf, propose, setPlain, stateOf, summary, type Analysis} from "./model.ts";
import DataStep from "./DataStep.tsx";
import AnalyseStep from "./AnalyseStep.tsx";
import FigureStep from "./FigureStep.tsx";

let limit = 60;
const method: Method<Analysis> = {
  steps: [{name: "Data", view: DataStep}, {name: "Analyse", view: AnalyseStep}, {name: "Figure", view: FigureStep}],
  hint: "Force and length, or stress and strain, up to the break. One file per specimen. TRIOS files (.tri, .xls) of a DMA850 open as they are.",
  accept: ".csv,.txt,.tsv,.xlsx,.xls,.tri", legacy: [".vdma"],
  newAnalysis, summary, setup: info => { limit = info.specimens; setPlain(info.mechanics); },
  add: (file, a) => {
    const p = propose(file);
    if (a.specimens.length + p.specimens.length > limit) return {analysis: a, notes: [`${file.name} was not added: an analysis holds up to ${limit} specimens.`]};
    return {analysis: p.specimens.length ? {...a, specimens: [...a.specimens, ...p.specimens]} : a, notes: p.notes};
  },
  sources: a => a.specimens.map(s => s.pick.source),
  openAt: a => a.specimens.some(s => !s.confirmed) ? "Data" : a.specimens.every(s => stateOf(a, s) === "current" && partOf(a, s) && s.modulus && s.break_row) ? "Figure" : "Analyse",
  fileName: a => `${a.specimens[0]?.material || a.specimens[0]?.name || "Untitled"} tensile`,
};
export default method;
