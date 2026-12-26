import {useMemo} from "react";
import {Axes, FigureFrame, Looks} from "../../FigureFrame.tsx";
import {Check, Field, NumberInput, Select} from "../../ui.tsx";
import type {Step} from "../../method.ts";
import {useSummary} from "../dma/studio.tsx";
import {cyclicDone, drawable, figureSettings, labelsOf, type Analysis, type FigureSettings} from "./model.ts";

type Representative = {material: string; proposed: string | null; chosen: string | null; used: string | null; reason: string | null; warnings: string[]};

export default function FigureStep(step: Step<Analysis, FigureSettings>) {
  const {doc, setAnalysis, setFigure, fonts, go} = step, a = doc.analysis, f = useMemo(() => figureSettings(doc, fonts), [doc, fonts]), labels = labelsOf(a), ok = drawable(a);
  const found = useSummary<{representatives: Representative[]}>(doc, ok && f.plot === "representative"), named = (id: string | null) => a.specimens.find(s => s.id === id)?.name ?? "none yet";
  const plots = ([["curves", "All curves"], ["representative", "One curve per material"], ["bars", "One result per material, as bars"], ["cyclic", "Loading cycles"]] as [string, string][]).filter(([k]) => k === f.plot || (k === "cyclic" ? a.cyclic : a.specimens).length > 0);
  const missing = f.plot === "cyclic" ? a.cyclic.some(c => c.specimen.included && cyclicDone(a, c)) ? null : <>There is no finished test with loading cycles. <button className="link" onClick={() => go("Analyse")}>Open the analysis</button></> : ok ? null : <>There is no current {a.basis === "corrected" ? "corrected " : ""}result. <button className="link" onClick={() => go("Analyse")}>Open the analysis</button></>;
  return <FigureFrame step={step} settings={f} missing={missing} title={f.plot === "bars" ? f.bar : f.plot}
    plot={<Select label="Plot" value={f.plot} options={plots} onChange={v => setFigure({plot: v as "bars"})}/>}>
    {f.plot === "representative" && found && <details open><summary>Curve of each material</summary>{found.representatives.map(r => <Select key={r.material} label={r.material} value={r.chosen ?? ""}
      hint={r.used ? r.warnings.join(" ") || undefined : r.reason} options={[["", `Nearest to the means: ${named(r.proposed)}`], ...a.specimens.filter(s => s.included && s.material.trim() === r.material).map((s): [string, string] => [s.id, s.name])]}
      onChange={v => setAnalysis(x => { const {[r.material]: _, ...rest} = x.representatives; return {...x, representatives: v ? {...rest, [r.material]: v} : rest}; })}/>)}</details>}
    {f.plot === "cyclic" ? <details open><summary>Curves</summary>
      <Field label="Only cycle" hint="Empty shows the whole test.">{id => <NumberInput id={id} min={1} value={f.only_cycle} onChange={v => setFigure({only_cycle: v === null ? null : Math.round(v)})}/>}</Field>
      <Select label="Stress unit" value={f.stress_unit} options={["Pa", "kPa", "MPa", "GPa"].map(u => [u, u])} onChange={v => setFigure({stress_unit: v})}/><Check label="Markers on the curves" checked={f.markers} onChange={v => setFigure({markers: v})}/>
      <Looks step={step} name="cyclic" ids={a.cyclic.filter(c => c.specimen.included).map(c => c.specimen.id)} value={f.cyclic}/><Axes step={step} name="curve_axes" value={f.curve_axes}/></details>
    : f.plot === "bars" ? <details open><summary>Bars</summary>
      <Select label="Result" value={f.bar} options={labels.map(([l]) => [l, l])} onChange={v => setFigure({bar: v})}/>
      <Select label="Stress unit" value={f.stress_unit} options={["Pa", "kPa", "MPa", "GPa"].map(u => [u, u])} onChange={v => setFigure({stress_unit: v})}/>
      <Field label="Colour">{id => <input id={id} type="color" value={f.bar_color} onChange={e => setFigure({bar_color: e.target.value})}/>}</Field>
      <Check label="Show single specimens as points" checked={f.bar_points} onChange={v => setFigure({bar_points: v})}/><Axes step={step} name="bar_axes" value={f.bar_axes}/></details>
    : <details open><summary>Curves</summary>
      <Select label="Stress unit" value={f.stress_unit} options={["Pa", "kPa", "MPa", "GPa"].map(u => [u, u])} onChange={v => setFigure({stress_unit: v})}/>
      <Check label="Mark the break points" checked={f.show_break} onChange={v => setFigure({show_break: v})}/><Check label="Markers on the curves" checked={f.markers} onChange={v => setFigure({markers: v})}/>
      <Looks step={step} name="specimens" ids={a.specimens.filter(s => s.included).map(s => s.id)} value={f.specimens}/><Axes step={step} name="curve_axes" value={f.curve_axes}/></details>}
  </FigureFrame>;
}
