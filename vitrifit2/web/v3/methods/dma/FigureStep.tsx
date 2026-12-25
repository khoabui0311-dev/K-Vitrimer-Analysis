import {useMemo} from "react";
import {Axes, FigureFrame, Looks} from "../../FigureFrame.tsx";
import {Check, Field, Select} from "../../ui.tsx";
import type {Step} from "../../method.ts";
import {drawable, holdDone, materials, runKey, figureSettings, labelsOf, type Analysis, type FigureSettings} from "./model.ts";

const PLOTS = [["panels", "E′ and tan δ, side by side"], ["combined", "E′ and tan δ in one plot"], ["storage", "E′"], ["tan", "tan δ"], ["bars", "One result per material, as bars"], ["runs", "Heating and cooling runs"], ["frequencies", "ln f against 1000 / T"], ["holds", "Isothermal holds"]];

export default function FigureStep(step: Step<Analysis, FigureSettings>) {
  const {doc, setFigure, fonts, go} = step, a = doc.analysis, f = useMemo(() => figureSettings(doc, fonts), [doc, fonts]), labels = labelsOf(a), bars = f.plot === "bars", own = f.plot === "runs" || f.plot === "frequencies" || f.plot === "holds";
  // A plot is offered once the analysis has something for it.
  const plots = (PLOTS as [string, string][]).filter(([k]) => k === f.plot || (k === "holds" ? a.holds.length > 0 : k === "runs" ? a.cycles.runs.length > 0 : k === "frequencies" ? a.frequency_fit.points.length > 0 : a.samples.length > 0));
  const missing = f.plot === "holds" ? a.holds.some(h => h.included && holdDone(a, h)) ? null : <>There is no finished hold. <button className="link" onClick={() => go("Analyse")}>Open the analysis</button></>
    : f.plot === "runs" && !a.cycles.runs.length || f.plot === "frequencies" && !a.frequency_fit.points.length ? <>Nothing is compared yet. <button className="link" onClick={() => go("Compare")}>Choose what to compare</button></>
    : !drawable(a) ? <>There is no current result. <button className="link" onClick={() => go("Analyse")}>Open the analysis</button></>
    : bars && !labels.length ? <>Nothing is measured yet. <button className="link" onClick={() => go("Analyse")}>Choose what to measure</button></> : null;
  return <FigureFrame step={step} settings={f} missing={missing} title={bars ? f.bar : own ? f.plot : "figure"} panels={f.plot === "panels" ? 2 : 1}
    plot={<Select label="Plot" value={f.plot} options={plots} onChange={v => setFigure({plot: v as "tan"})}/>}>
    {f.plot === "runs" ? <details open><summary>Curves</summary>
      <Select label="Quantity" value={f.run_quantity} options={[["storage", "E′"], ["loss", "E″"], ["tan_delta", "tan δ"]]} onChange={v => setFigure({run_quantity: v as "loss"})}/>
      {f.run_quantity !== "tan_delta" && <><Check label="Log modulus" checked={f.log_modulus} onChange={v => setFigure({log_modulus: v})}/><Select label="Modulus unit" value={f.modulus_unit} options={["Pa", "kPa", "MPa", "GPa"].map(u => [u, u])} onChange={v => setFigure({modulus_unit: v})}/></>}
      <Check label="Markers on the curves" checked={f.markers} onChange={v => setFigure({markers: v})}/><Looks step={step} name="runs" ids={a.cycles.runs.map(runKey)} value={f.runs}/><Axes step={step} name="run_axes" value={f.run_axes}/></details>
    : f.plot === "frequencies" ? <details open><summary>Points and lines</summary><Looks step={step} name="materials" ids={materials(a)} value={f.materials}/><Axes step={step} name="frequency_axes" value={f.frequency_axes}/></details>
    : f.plot === "holds" ? <details open><summary>Curves</summary>
      <Select label="Show" value={f.hold_value} options={[["retention_percent", "Retention, % of the reference value"], ["value", "Measured value"]]} onChange={v => setFigure({hold_value: v as "value"})}/>
      <Select label="Time unit" value={f.hold_time_unit} options={["s", "min", "h"].map(u => [u, u])} onChange={v => setFigure({hold_time_unit: v})}/>
      {f.hold_value === "value" && <Select label="Modulus unit" value={f.modulus_unit} options={["Pa", "kPa", "MPa", "GPa"].map(u => [u, u])} onChange={v => setFigure({modulus_unit: v})}/>}
      <Check label="Markers on the curves" checked={f.markers} onChange={v => setFigure({markers: v})}/><Looks step={step} name="holds" ids={a.holds.filter(h => h.included).map(h => h.id)} value={f.holds}/><Axes step={step} name="hold_axes" value={f.hold_axes}/></details>
    : bars ? <details open><summary>Bars</summary>
      <Select label="Result" value={f.bar} options={labels.map(([l]) => [l, l])} onChange={v => setFigure({bar: v})}/>
      <Field label="Colour">{id => <input id={id} type="color" value={f.bar_color} onChange={e => setFigure({bar_color: e.target.value})}/>}</Field>
      <Check label="Show single samples as points" checked={f.bar_points} onChange={v => setFigure({bar_points: v})}/><Axes step={step} name="bar_axes" value={f.bar_axes}/></details>
    : <details open><summary>Curves</summary>
      {f.plot !== "tan" && <><Check label="Show E″ (dotted)" checked={f.show_loss} onChange={v => setFigure({show_loss: v})}/><Check label="Log modulus" checked={f.log_modulus} onChange={v => setFigure({log_modulus: v})}/>
        <Select label="Modulus unit" value={f.modulus_unit} options={["Pa", "kPa", "MPa", "GPa"].map(u => [u, u])} onChange={v => setFigure({modulus_unit: v})}/></>}
      {f.plot !== "storage" && <Check label="Mark the tan δ peaks" checked={f.show_peaks} onChange={v => setFigure({show_peaks: v})}/>}
      <Check label="Markers on the curves" checked={f.markers} onChange={v => setFigure({markers: v})}/>
      <Looks step={step} name="samples" ids={a.samples.filter(s => s.included).map(s => s.id)} value={f.samples}/>
      {f.plot !== "tan" && <Axes step={step} name="modulus_axes" value={f.modulus_axes}/>}
      {f.plot !== "storage" && <><h2>tan δ</h2><Axes step={step} name="tan_axes" value={f.tan_axes}/></>}</details>}
  </FigureFrame>;
}
