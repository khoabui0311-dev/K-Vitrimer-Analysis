/** IR: spectra on one graph, bands with their ratios, and comparison. */
import type {Method} from "../../method.ts";
import {newAnalysis, resultState, summary, type Analysis} from "./model.ts";
import {propose} from "./propose.ts";
import DataStep from "./DataStep.tsx";
import BandStep from "./BandStep.tsx";
import FigureStep from "./FigureStep.tsx";
import "./style.css";

let limit = 60;
const method: Method<Analysis> = {
  steps: [{name: "Data", view: DataStep}, {name: "Bands", view: BandStep}, {name: "Figure", view: FigureStep}],
  hint: "One file per spectrum, or a table with several. Text exports, Excel, JASCO .jws and FTIR sessions of VitriFit 2 (.json) can be opened.",
  accept: ".csv,.txt,.tsv,.dpt,.dat,.prn,.asc,.xlsx,.xls,.jws,.json", read: "ftir/read",
  newAnalysis, summary, setup: info => { limit = info.spectra; },
  add: (file, a) => {
    const p = propose(file);
    if (a.spectra.length + p.spectra.length > limit) return {analysis: a, notes: [`${file.name} was not added: an analysis holds up to ${limit} spectra.`]};
    return {analysis: p.spectra.length ? {...a, spectra: [...a.spectra, ...p.spectra]} : a, notes: p.notes};
  },
  sources: a => a.spectra.map(s => s.pick.source),
  openAt: a => a.spectra.some(s => !s.confirmed) ? "Data" : a.settings.bands.length && a.spectra.some(s => resultState(a, s) !== "none") ? "Bands" : "Figure",
  fileName: a => `${a.spectra[0]?.name.trim().replace(/[\\/:*?"<>|]/g, "-").slice(0, 80) || "Untitled"} IR`,
};
export default method;
