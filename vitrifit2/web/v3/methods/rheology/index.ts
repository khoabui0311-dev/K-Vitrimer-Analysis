/** Oscillatory shear: frequency sweeps with crossover and viscosity, strain and stress sweeps with the linear range. */
import type {Method} from "../../method.ts";
import {newAnalysis, summary, type Analysis} from "./model.ts";
import {propose} from "./propose.ts";
import DataStep from "./DataStep.tsx";
import SweepStep from "./SweepStep.tsx";
import FigureStep from "./FigureStep.tsx";

let limit = 40;
const method: Method<Analysis> = {
  steps: [{name: "Data", view: DataStep}, {name: "Sweeps", view: SweepStep}, {name: "Figure", view: FigureStep}],
  hint: "Frequency, strain or stress sweeps with G′ and G″. One file or several.",
  newAnalysis, summary, setup: info => { limit = info.sweeps; },
  add: (file, a) => {
    const p = propose(file);
    if (a.sweeps.length + p.sweeps.length > limit) return {analysis: a, notes: [`${file.name} was not added: an analysis holds up to ${limit} sweeps.`]};
    return {analysis: p.sweeps.length ? {...a, sweeps: [...a.sweeps, ...p.sweeps]} : a, notes: p.notes};
  },
  sources: a => a.sweeps.map(s => s.pick.source),
  openAt: a => a.sweeps.some(s => !s.confirmed) ? "Data" : "Sweeps",
  fileName: a => `${a.sweeps[0]?.name.trim().replace(/[\\/:*?"<>|]/g, " ") || "Untitled"} rheology`,
};
export default method;
