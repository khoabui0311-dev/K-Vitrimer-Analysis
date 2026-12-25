/** Stress relaxation: fits at several temperatures, then Arrhenius or VFT. */
import type {Method} from "../../method.ts";
import {kineticsCurrent, newAnalysis, setReasons, summary, type Analysis} from "./model.ts";
import {propose} from "./propose.ts";
import DataStep from "./DataStep.tsx";
import FitStep from "./FitStep.tsx";
import KineticsStep from "./KineticsStep.tsx";
import FigureStep from "./FigureStep.tsx";

let limit = 80;
const method: Method<Analysis> = {
  steps: [{name: "Data", view: DataStep}, {name: "Fit", view: FitStep}, {name: "Kinetics", view: KineticsStep}, {name: "Figure", view: FigureStep}],
  hint: "Time and relaxation modulus. One file or a whole temperature series.",
  newAnalysis, summary, setup: info => { setReasons(info.reasons); limit = info.curves; },
  add: (file, a) => {
    const p = propose(file, "Series 1");
    if (a.curves.length + p.curves.length > limit) return {analysis: a, notes: [`${file.name} was not added: an analysis holds up to ${limit} curves.`]};
    return {analysis: p.curves.length ? {...a, curves: [...a.curves, ...p.curves]} : a, notes: p.notes};
  },
  sources: a => a.curves.map(c => c.pick.source),
  openAt: a => a.curves.some(c => !c.confirmed) ? "Data" : kineticsCurrent(a) ? "Kinetics" : "Fit",
  fileName: a => `${a.curves[0]?.series.trim() || "Untitled"} relaxation`,
};
export default method;
