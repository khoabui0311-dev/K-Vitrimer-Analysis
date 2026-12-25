import {useMemo} from "react";
import {figureSettings, fitState, kineticsCurrent, ordered, seriesOf, type Analysis, type FigureSettings} from "./model.ts";
import {Axes, FigureFrame, Looks} from "../../FigureFrame.tsx";
import {Check, Select} from "../../ui.tsx";
import type {Step} from "../../method.ts";

export default function FigureStep(step: Step<Analysis, FigureSettings>) {
  const {doc, setFigure, fonts, go} = step, a = doc.analysis, f = useMemo(() => figureSettings(doc, fonts), [doc, fonts]);
  const fitted = a.curves.some(c => fitState(a, c) === "current"), kinetics = kineticsCurrent(a), curves = f.plot !== "kinetics", kinetic = f.plot !== "curves";
  const missing = curves && !fitted ? <>There is no current fit. <button className="link" onClick={() => go("Fit")}>Fit the curves</button></>
    : kinetic && !kinetics ? <>There is no current kinetics result. <button className="link" onClick={() => go("Kinetics")}>Open kinetics</button></> : null;
  return <FigureFrame step={step} settings={f} missing={missing} title={f.plot === "both" ? "figure" : f.plot} panels={f.plot === "both" ? 2 : 1}
    plot={<Select label="Plot" value={f.plot} options={[["curves", "Relaxation curves"], ["kinetics", a.kinetic_settings.model + " plot"], ["both", "Both, side by side"]]} onChange={v => setFigure({plot: v as "both"})}/>}>
    {curves && <details open><summary>Relaxation curves</summary>
      <Select label="Modulus" value={f.modulus} options={[["normalized", "Normalized to the first value"], ["absolute", "Absolute (MPa)"]]} onChange={v => setFigure({modulus: v as "absolute"})}/>
      <Select label="Time unit" value={f.time_unit} options={[["s", "s"], ["min", "min"], ["h", "h"]]} onChange={v => setFigure({time_unit: v})}/>
      <Check label="Log time" checked={f.log_time} onChange={v => setFigure({log_time: v})}/><Check label="Log modulus" checked={f.log_modulus} onChange={v => setFigure({log_modulus: v})}/><Check label="Show the fits" checked={f.show_fit} onChange={v => setFigure({show_fit: v})}/>
      <Axes step={step} name="curve_axes" value={f.curve_axes}/><Looks step={step} name="curves" ids={ordered(a).map(c => c.id)} value={f.curves}/></details>}
    {kinetic && <details open={!curves}><summary>{a.kinetic_settings.model} plot</summary>
      {a.kinetic_settings.model === "Arrhenius" && <Check label="Write Ea in the legend" checked={f.show_ea} onChange={v => setFigure({show_ea: v})}/>}
      <Axes step={step} name="kinetic_axes" value={f.kinetic_axes}/><Looks step={step} name="series" ids={seriesOf(a)} value={f.series}/></details>}
  </FigureFrame>;
}
