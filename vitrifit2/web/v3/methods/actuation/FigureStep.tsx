import {useMemo} from "react";
import {CYCLE_VALUES, STABILITY_VALUES, figureSettings, possible, type Analysis, type FigureSettings, type Plot} from "./model.ts";
import {Axes, FigureFrame, Looks} from "../../FigureFrame.tsx";
import {Check, Select} from "../../ui.tsx";
import type {Step} from "../../method.ts";

const PLOTS: [Plot, string][] = [["raw", "Measured length and temperature"], ["raw_force", "Measured force"], ["curves", "Contraction against temperature"], ["cycles", "Values per cycle"], ["both", "Both, side by side"], ["work", "Work density against stress"], ["blocking", "Blocking force"], ["stability", "Thermal stability"]];
const NEEDS: Record<Plot, [string, string, string]> = {raw: ["The columns or units of the length runs are missing.", "Data", "Check the data"], raw_force: ["The columns or units of the force runs are missing.", "Data", "Check the data"],
  curves: ["There are no current cycles.", "Cycles", "Find the cycles"], cycles: ["There are no current cycles.", "Cycles", "Find the cycles"], both: ["There are no current cycles.", "Cycles", "Find the cycles"],
  work: ["No cycle has a confirmed load.", "Cycles", "Enter the load"], blocking: ["There is no current blocking force.", "Blocking force", "Open blocking force"], stability: ["There is no current stability series.", "Stability", "Open stability"]};

export default function FigureStep(step: Step<Analysis, FigureSettings>) {
  const {doc, setFigure, fonts, go} = step, a = doc.analysis, f = useMemo(() => figureSettings(doc, fonts), [doc, fonts]), can = possible(a), [text, where, action] = NEEDS[f.plot];
  const curves = f.plot === "curves" || f.plot === "both", cycles = f.plot === "cycles" || f.plot === "both";
  // Another quantity gets its own title and limits.
  const choose = (key: keyof FigureSettings, axes: "curve_axes" | "cycle_axes" | "stability_axes" | "blocking_axes", v: string) => setFigure({[key]: v, [axes]: {...doc.figure[axes], y: undefined}} as Partial<FigureSettings>);
  const runs = a.measurements.map(m => m.id);
  const measured = f.plot === "raw" ? a.measurements : f.plot === "raw_force" ? a.blocking : null;
  return <FigureFrame step={step} settings={f} sources={measured?.filter(m => f.series[m.id].visible).map(m => m.pick.source)} missing={can[f.plot] ? null : <>{text} <button className="link" onClick={() => go(where)}>{action}</button></>} title={f.plot === "both" ? "figure" : f.plot === "raw" ? "measured data" : f.plot === "raw_force" ? "measured force" : f.plot} panels={f.plot === "both" ? 2 : 1}
    plot={<Select label="Plot" value={f.plot} options={PLOTS.filter(([k]) => can[k] || k === f.plot || k === "curves" && runs.length > 0)} onChange={v => setFigure({plot: v as Plot})}/>}>
    {measured && <details open><summary>Measured data</summary><Check label="Mark every point" checked={f.show_points} onChange={v => setFigure({show_points: v})}/>
      <Axes step={step} name={f.plot === "raw" ? "raw_axes" : "raw_force_axes"} value={f.plot === "raw" ? f.raw_axes : f.raw_force_axes}/><Looks step={step} name="series" ids={measured.map(m => m.id)} value={f.series}/></details>}
    {curves && <details open><summary>Curves</summary>
      <Select label="Show" value={f.curve_value} options={[["contraction", "Contraction (%)"], ["length", "Length (mm)"]]} onChange={v => choose("curve_value", "curve_axes", v)}/>
      <Check label="Mark every point" checked={f.show_points} onChange={v => setFigure({show_points: v})}/>
      <Axes step={step} name="curve_axes" value={f.curve_axes}/><Looks step={step} name="curves" ids={Object.keys(f.curves)} value={f.curves}/></details>}
    {cycles && <details open={!curves}><summary>Values per cycle</summary>
      <Select label="Value" value={f.cycle_value} options={CYCLE_VALUES} onChange={v => choose("cycle_value", "cycle_axes", v)}/>
      <Axes step={step} name="cycle_axes" value={f.cycle_axes}/><Looks step={step} name="series" ids={runs} value={f.series}/></details>}
    {f.plot === "work" && <details open><summary>Work density</summary><Axes step={step} name="work_axes" value={f.work_axes}/><Looks step={step} name="series" ids={runs} value={f.series}/></details>}
    {f.plot === "blocking" && <details open><summary>Blocking force</summary>
      <Select label="Show" value={f.blocking_value} options={[["stress", "Stress (MPa)"], ["force", "Force (N)"]]} onChange={v => choose("blocking_value", "blocking_axes", v)}/>
      <Check label="Mark every point" checked={f.show_points} onChange={v => setFigure({show_points: v})}/>
      <Axes step={step} name="blocking_axes" value={f.blocking_axes}/><Looks step={step} name="series" ids={a.blocking.map(b => b.id)} value={f.series}/></details>}
    {f.plot === "stability" && <details open><summary>Thermal stability</summary>
      <Select label="Value" value={f.stability_value} options={STABILITY_VALUES} onChange={v => choose("stability_value", "stability_axes", v)}/>
      <Select label="Time unit" value={f.time_unit} options={[["s", "s"], ["min", "min"], ["h", "h"]]} onChange={v => setFigure({time_unit: v})}/>
      <Axes step={step} name="stability_axes" value={f.stability_axes}/></details>}
  </FigureFrame>;
}
