import {useMemo} from "react";
import {figureSettings, fitState, kineticsCurrent, masterCurrent, masterSettings, ordered, readable, spectrumOf, seriesOf, type Analysis, type FigureSettings} from "./model.ts";
import {Axes, FigureFrame, Looks} from "../../FigureFrame.tsx";
import {Check, Select} from "../../ui.tsx";
import type {Step} from "../../method.ts";

export default function FigureStep(step: Step<Analysis, FigureSettings>) {
  const {doc, setFigure, fonts, go} = step, a = doc.analysis, f = useMemo(() => figureSettings(doc, fonts), [doc, fonts]);
  const fitted = a.curves.some(c => fitState(a, c) === "current"), kinetics = kineticsCurrent(a), curves = f.plot === "curves" || f.plot === "both", kinetic = f.plot === "kinetics" || f.plot === "both";
  const master = f.plot === "master" || f.plot === "shifts", spectral = f.plot === "spectrum" || f.plot === "rebuilt", hasMaster = masterCurrent(a), withSpectrum = ordered(a).filter(c => spectrumOf(a, c));
  const s = masterSettings(a), shown = master ? ordered(a).filter(c => c.series.trim() === s.series && !s.left_out.includes(c.id)) : withSpectrum;
  // The plots of the master curve and the spectrum are offered once there is something to draw.
  const more: [string, string][] = [...(hasMaster || master ? [["master", "Master curve"], ["shifts", "Shift factors"]] as [string, string][] : []), ...(withSpectrum.length || spectral ? [["spectrum", "Relaxation spectrum"], ["rebuilt", "Curves from the spectrum"]] as [string, string][] : [])];
  const axes = {master: "master_axes", shifts: "shift_axes", spectrum: "spectrum_axes", rebuilt: "rebuilt_axes"} as const;
  const raw = f.plot === "raw";
  const missing = raw ? a.curves.some(readable) ? null : <>The units of time and modulus are missing. <button className="link" onClick={() => go("Data")}>Check the data</button></>
    : curves && !fitted ? <>There is no current fit. <button className="link" onClick={() => go("Fit")}>Fit the curves</button></>
    : kinetic && !kinetics ? <>There is no current kinetics result. <button className="link" onClick={() => go("Kinetics")}>Open kinetics</button></>
    : master && !hasMaster || spectral && !withSpectrum.length ? <>There is no current {master ? "master curve" : "spectrum"}. <button className="link" onClick={() => go("Kinetics")}>Open kinetics</button></> : null;
  return <FigureFrame step={step} settings={f} missing={missing} sources={raw ? a.curves.filter(c => f.curves[c.id].visible).map(c => c.pick.source) : undefined} title={{raw: "measured data", both: "figure", master: "master curve", shifts: "shift factors", rebuilt: "curves from the spectrum"}[f.plot as string] ?? f.plot} panels={f.plot === "both" ? 2 : 1}
    plot={<Select label="Plot" value={f.plot} options={[["raw", "Measured data"], ["curves", "Relaxation curves"], ["kinetics", a.kinetic_settings.model + " plot"], ["both", "Both, side by side"], ...more]} onChange={v => setFigure({plot: v as "both"})}/>}>
    {raw && <details open><summary>Measured data</summary>
      <Select label="Time unit" value={f.time_unit} options={[["s", "s"], ["min", "min"], ["h", "h"]]} onChange={v => setFigure({time_unit: v})}/>
      <Check label="Log time" checked={f.log_time} onChange={v => setFigure({log_time: v})}/><Check label="Log modulus" checked={f.log_modulus} onChange={v => setFigure({log_modulus: v})}/>
      <Axes step={step} name="raw_axes" value={f.raw_axes}/><Looks step={step} name="curves" ids={ordered(a).map(c => c.id)} value={f.curves}/></details>}
    {curves && <details open><summary>Relaxation curves</summary>
      <Select label="Modulus" value={f.modulus} options={[["normalized", "Normalized to the first value"], ["absolute", "Absolute (MPa)"]]} onChange={v => setFigure({modulus: v as "absolute"})}/>
      <Select label="Time unit" value={f.time_unit} options={[["s", "s"], ["min", "min"], ["h", "h"]]} onChange={v => setFigure({time_unit: v})}/>
      <Check label="Log time" checked={f.log_time} onChange={v => setFigure({log_time: v})}/><Check label="Log modulus" checked={f.log_modulus} onChange={v => setFigure({log_modulus: v})}/><Check label="Show the fits" checked={f.show_fit} onChange={v => setFigure({show_fit: v})}/>
      <Axes step={step} name="curve_axes" value={f.curve_axes}/><Looks step={step} name="curves" ids={ordered(a).map(c => c.id)} value={f.curves}/></details>}
    {kinetic && <details open={!curves}><summary>{a.kinetic_settings.model} plot</summary>
      {a.kinetic_settings.model === "Arrhenius" && <Check label="Write Ea in the legend" checked={f.show_ea} onChange={v => setFigure({show_ea: v})}/>}
      <Axes step={step} name="kinetic_axes" value={f.kinetic_axes}/><Looks step={step} name="series" ids={seriesOf(a)} value={f.series}/></details>}
    {(master || spectral) && <details open><summary>{more.find(m => m[0] === f.plot)?.[1]}</summary>
      {f.plot !== "shifts" && <Select label="Time unit" value={f.time_unit} options={[["s", "s"], ["min", "min"], ["h", "h"]]} onChange={v => setFigure({time_unit: v})}/>}
      {(master && f.plot !== "shifts" || f.plot === "rebuilt") && <Check label="Log time" checked={f.log_time} onChange={v => setFigure({log_time: v})}/>}{f.plot === "master" && <Check label="Log modulus" checked={f.log_modulus} onChange={v => setFigure({log_modulus: v})}/>}
      <Axes step={step} name={axes[f.plot as "master"]} value={f[axes[f.plot as "master"]]}/>
      {f.plot === "shifts" ? <Looks step={step} name="series" ids={[s.series]} value={f.series}/> : <Looks step={step} name="curves" ids={shown.map(c => c.id)} value={f.curves}/>}</details>}
  </FigureFrame>;
}
