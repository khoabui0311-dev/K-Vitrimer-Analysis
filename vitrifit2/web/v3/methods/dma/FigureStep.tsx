import {useMemo} from "react";
import {Axes, FigureFrame, Looks} from "../../FigureFrame.tsx";
import {Check, Field, Select} from "../../ui.tsx";
import type {Step} from "../../method.ts";
import {drawable, figureSettings, labelsOf, type Analysis, type FigureSettings} from "./model.ts";

export default function FigureStep(step: Step<Analysis, FigureSettings>) {
  const {doc, setFigure, fonts, go} = step, a = doc.analysis, f = useMemo(() => figureSettings(doc, fonts), [doc, fonts]), labels = labelsOf(a), bars = f.plot === "bars";
  const missing = !drawable(a) ? <>There is no current result. <button className="link" onClick={() => go("Analyse")}>Open the analysis</button></>
    : bars && !labels.length ? <>Nothing is measured yet. <button className="link" onClick={() => go("Analyse")}>Choose what to measure</button></> : null;
  return <FigureFrame step={step} settings={f} missing={missing} title={bars ? f.bar : "figure"} panels={f.plot === "panels" ? 2 : 1}
    plot={<Select label="Plot" value={f.plot} options={[["panels", "E′ and tan δ, side by side"], ["combined", "E′ and tan δ in one plot"], ["storage", "E′"], ["tan", "tan δ"], ["bars", "One result per material, as bars"]]} onChange={v => setFigure({plot: v as "tan"})}/>}>
    {bars ? <details open><summary>Bars</summary>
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
