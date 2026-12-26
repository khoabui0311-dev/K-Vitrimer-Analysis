import {useMemo} from "react";
import {Axes, FigureFrame, Looks} from "../../FigureFrame.tsx";
import {Check, Field, NumberInput, Select} from "../../ui.tsx";
import type {Step} from "../../method.ts";
import {PLOTS, UNITS, currentResult, figureSettings, kindName, kindsOf, ordered, type Analysis, type FigureSettings, type Kind, type Plot} from "./model.ts";

export default function FigureStep(step: Step<Analysis, FigureSettings>) {
  const {doc, setFigure, fonts, go} = step, a = doc.analysis, f = useMemo(() => figureSettings(doc, fonts), [doc, fonts]), kinds = kindsOf(a), list = ordered(a, f.sweep);
  const missing = list.some(s => currentResult(a, s)) ? null : <>There is no current result. <button className="link" onClick={() => go("Sweeps")}>Open the sweeps</button></>;
  // Titles and limits belong to one quantity and unit, so another choice starts with new ones.
  const x = {axes: undefined}, moduli = f.plot !== "tan" && f.plot !== "viscosity", tan = f.plot === "tan" || f.plot === "moduli_tan";
  return <FigureFrame step={step} settings={f} missing={missing} title={f.sweep + " sweep"} plot={<>
    {kinds.length > 1 && <Select label="Sweeps" value={f.sweep} options={kinds.map(k => [k, kindName(k) + "s"])} onChange={v => setFigure({sweep: v as Kind, ...x})}/>}
    <Select label="Plot" value={f.plot} options={PLOTS.filter(([p]) => p !== "viscosity" || f.sweep === "frequency")} onChange={v => setFigure({plot: v as Plot, ...x})}/></>}>
    <details open><summary>Curves and axes</summary>
      <Select label={f.sweep === "frequency" ? "Frequency unit" : "Amplitude unit"} value={f.x_unit} options={UNITS[f.sweep].map(u => [u, u])} onChange={v => setFigure({x_unit: v, ...x})}/>
      {moduli && <Select label="Modulus unit" value={f.modulus_unit} options={UNITS.stress.map(u => [u, u])} onChange={v => setFigure({modulus_unit: v, ...x})}/>}
      {f.plot === "viscosity" && <Select label="Viscosity unit" value={f.viscosity_unit} options={["mPa·s", "Pa·s", "kPa·s"].map(u => [u, u])} onChange={v => setFigure({viscosity_unit: v, ...x})}/>}
      <Check label="Log X axis" checked={f.log_x} onChange={v => setFigure({log_x: v})}/>
      {f.plot !== "tan" && <Check label={f.plot === "viscosity" ? "Log viscosity" : "Log modulus"} checked={f.log_y} onChange={v => setFigure({log_y: v})}/>}
      {tan && <Check label="Log tan δ" checked={f.log_tan} onChange={v => setFigure({log_tan: v})}/>}
      <Check label="Join the points" checked={f.lines} onChange={v => setFigure({lines: v})}/>
      <Axes step={step} name="axes" value={f.axes}/>
      {f.plot === "moduli_tan" && <fieldset><legend>tan δ axis</legend><div className="two">{(["min", "max"] as const).map(k => <Field key={k} label={k === "min" ? "From" : "To"}>{id =>
        <NumberInput id={id} placeholder="auto" value={f.tan_axis[k]} onChange={v => setFigure({tan_axis: {...f.tan_axis, [k]: v}})}/>}</Field>)}</div></fieldset>}
      <Looks step={step} name="sweeps" ids={list.map(s => s.id)} value={f.sweeps}/></details>
  </FigureFrame>;
}
