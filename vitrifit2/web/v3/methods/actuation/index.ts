/** LCE actuation: contraction per cycle, work under a constant load, blocking force and thermal stability. */
import type {Method} from "../../method.ts";
import {newAnalysis, stabilityCurrent, summary, type Analysis} from "./model.ts";
import {propose} from "./propose.ts";
import {setDefinitions} from "./CyclesStep.tsx";
import DataStep from "./DataStep.tsx";
import CyclesStep from "./CyclesStep.tsx";
import BlockingStep from "./BlockingStep.tsx";
import StabilityStep from "./StabilityStep.tsx";
import FigureStep from "./FigureStep.tsx";
import "./style.css";

let limit = 40;
const method: Method<Analysis> = {
  steps: [{name: "Data", view: DataStep}, {name: "Cycles", view: CyclesStep}, {name: "Blocking force", view: BlockingStep}, {name: "Stability", view: StabilityStep}, {name: "Figure", view: FigureStep}],
  hint: "Time, temperature and specimen length over heating and cooling, or force at a fixed length.",
  accept: ".csv,.txt,.tsv,.xlsx,.xls,.tri",
  newAnalysis, summary, setup: info => { limit = info.measurements; setDefinitions(info.definitions); },
  add: (file, a) => {
    const p = propose(file);
    if (Math.max(a.measurements.length + p.measurements.length, a.blocking.length + p.blocking.length) > limit) return {analysis: a, notes: [`${file.name} was not added: an analysis holds up to ${limit} runs.`]};
    return {analysis: p.measurements.length + p.blocking.length ? {...a, measurements: [...a.measurements, ...p.measurements], blocking: [...a.blocking, ...p.blocking]} : a, notes: p.notes};
  },
  sources: a => [...a.measurements, ...a.blocking].map(m => m.pick.source),
  openAt: a => [...a.measurements, ...a.blocking].some(m => !m.confirmed) ? "Data" : stabilityCurrent(a) ? "Stability"
    : a.measurements.length || !a.blocking.length ? "Cycles" : "Blocking force",
  fileName: a => `${(a.measurements[0] ?? a.blocking[0])?.specimen.trim() || "Untitled"} actuation`,
};
export default method;
