import {useMemo} from "react";
import {drawable, figureSettings, resultState, type Analysis, type FigureSettings} from "./model.ts";
import {useTraces} from "./useTraces.ts";
import {Axes, FigureFrame} from "../../FigureFrame.tsx";
import {Check, Field, NumberInput, Select, TextInput} from "../../ui.tsx";
import type {Look} from "../../common.ts";
import type {Step} from "../../method.ts";

export default function FigureStep(step: Step<Analysis, FigureSettings>) {
  const {doc, setFigure, setAnalysis, fonts, go} = step, a = doc.analysis, f = useMemo(() => figureSettings(doc, fonts), [doc, fonts]);
  const errors = useTraces(step), {shown} = drawable(a), measured = a.spectra.some(s => resultState(a, s) === "current"), ref = a.settings.reference;
  const missing = shown.length ? null : Object.keys(errors).length ? Object.values(errors)[0] : a.spectra.some(s => s.confirmed) ? "Reading the spectra…"
    : <>No spectrum is confirmed. <button className="link" onClick={() => go("Data")}>Check the data</button></>;
  const look = (id: string, patch: Partial<Look>) => setFigure({spectra: {...doc.figure.spectra, [id]: {...doc.figure.spectra?.[id], ...patch}}});
  const move = (i: number, by: number) => setAnalysis(x => { const all = [...x.spectra]; [all[i], all[i + by]] = [all[i + by], all[i]];
    // The spectrum that the others are compared with stays the same one.
    return {...x, spectra: all, settings: {...x.settings, compare_to: x.settings.compare_to ?? x.spectra[0].id}}; });
  return <FigureFrame step={step} settings={f} missing={missing} title="spectra">
    <details open><summary>Spectra</summary>
      <Field label={`Shift each spectrum up by${shown[0] ? ` (${shown[0].t.unit})` : ""}`}>{id => <NumberInput id={id} value={f.offset} onChange={v => setFigure({offset: v ?? 0})}/>}</Field>
      {ref && measured && <Select label="Divide by the reference band" value={f.normalize} options={[["", "Not divided"], ["height", `Height of B${ref}`], ["area", `Area of B${ref}`]]} onChange={v => setFigure({normalize: v})}/>}
      <Check label="High to low from left to right" checked={f.reverse} onChange={v => setFigure({reverse: v})}/>
      {measured && <Check label="Mark the measured bands" checked={f.show_bands} onChange={v => setFigure({show_bands: v})}/>}
      <ul className="ir-lines">{a.spectra.map((s, i) => { const l = f.spectra[s.id] as Look; return <li key={s.id}>
        <input type="checkbox" aria-label={`Show ${l.label}`} checked={l.visible} onChange={e => look(s.id, {visible: e.target.checked})}/>
        <input type="color" aria-label={`Colour of ${l.label}`} value={l.color} onChange={e => look(s.id, {color: e.target.value})}/>
        <TextInput aria-label={`Name of ${l.label}`} value={l.label} onChange={v => v.trim() && look(s.id, {label: v.slice(0, 200)})}/>
        <button aria-label={`Move ${l.label} up`} disabled={!i} onClick={() => move(i, -1)}>↑</button><button aria-label={`Move ${l.label} down`} disabled={i === a.spectra.length - 1} onClick={() => move(i, 1)}>↓</button></li>; })}</ul>
      <Axes step={step} name="axes" value={f.axes}/></details>
  </FigureFrame>;
}
