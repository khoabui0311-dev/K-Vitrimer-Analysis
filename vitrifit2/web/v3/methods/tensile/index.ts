/** Tensile tests: stress–strain curves, modulus, strength, strain at break, toughness, yield, corrections, and loading cycles. */
import type {Method} from "../../method.ts";
import {cyclicDone, newAnalysis, partOf, propose, setPlain, stateOf, summary, type Analysis} from "./model.ts";
import DataStep from "./DataStep.tsx";
import AnalyseStep from "./AnalyseStep.tsx";
import FigureStep from "./FigureStep.tsx";

let limit = 60, most = 30;
const method: Method<Analysis> = {
  steps: [{name: "Data", view: DataStep}, {name: "Analyse", view: AnalyseStep}, {name: "Figure", view: FigureStep}],
  hint: "Force and length, or stress and strain, up to the break or in loading cycles. One file per specimen. TRIOS files (.tri, .xls) of a DMA850 open as they are.",
  accept: ".csv,.txt,.tsv,.xlsx,.xls,.tri", legacy: [".vdma"],
  newAnalysis, summary, setup: info => { limit = info.specimens; most = info.cyclic; setPlain(info.mechanics, info.cycles); },
  add: (file, a) => {
    const p = propose(file);
    if (a.specimens.length + p.specimens.length > limit) return {analysis: a, notes: [`${file.name} was not added: an analysis holds up to ${limit} specimens.`]};
    if (a.cyclic.length + p.cyclic.length > most) return {analysis: a, notes: [`${file.name} was not added: an analysis holds up to ${most} tests with loading cycles.`]};
    return {analysis: p.specimens.length || p.cyclic.length ? {...a, specimens: [...a.specimens, ...p.specimens], cyclic: [...a.cyclic, ...p.cyclic]} : a, notes: p.notes};
  },
  sources: a => [...a.specimens, ...a.cyclic.map(c => c.specimen)].map(s => s.pick.source),
  openAt: a => [...a.specimens, ...a.cyclic.map(c => c.specimen)].some(s => !s.confirmed) ? "Data" : a.specimens.every(s => stateOf(a, s) === "current" && partOf(a, s) && s.modulus && s.break_row) && a.cyclic.every(c => cyclicDone(a, c)) ? "Figure" : "Analyse",
  fileName: a => `${(a.specimens[0] ?? a.cyclic[0]?.specimen)?.material || (a.specimens[0] ?? a.cyclic[0]?.specimen)?.name || "Untitled"} tensile`,
};
export default method;
