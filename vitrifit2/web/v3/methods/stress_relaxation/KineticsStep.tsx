import {useEffect, useMemo, useState, type ReactNode} from "react";
import type {Data} from "plotly.js";
import {fmt} from "../../common.ts";
import {ALL_POLICY, MEAN_POLICY, celsius, fitState, halfWidth, kineticRequest, kineticsCurrent, looks, ordered, reasonText, temperatureNames, useInKinetics, type Kinetics, type KineticSettings} from "./model.ts";
import {download, light, post, postJson} from "../../files.ts";
import {Chart, Chip, Select} from "../../ui.tsx";
import MasterView from "./MasterView.tsx";
import SpectrumView from "./SpectrumView.tsx";
import type {Step as Frame} from "../../method.ts";
import type {Analysis, FigureSettings} from "./model.ts";

type Step = Frame<Analysis, FigureSettings>;

const VIEWS = [["kinetics", "Arrhenius or VFT"], ["master", "Master curve"], ["spectrum", "Spectrum"]] as const;
let last: (typeof VIEWS)[number][0] = "kinetics";
/** Three results of the same fits. The first is what most people need; the others are one click away. */
export default function KineticsStep(step: Step) {
  const [view, setView] = useState(last);
  last = view;
  const choice = <div className="choice" role="group" aria-label="Result">{VIEWS.map(([v, t]) => <button key={v} aria-pressed={view === v} onClick={() => setView(v)}>{t}</button>)}</div>;
  return view === "master" ? <MasterView step={step} choice={choice}/> : view === "spectrum" ? <SpectrumView step={step} choice={choice}/> : <KineticsView step={step} choice={choice}/>;
}

function KineticsView({step: {doc, setAnalysis, setFigure, go, fail}, choice}: {step: Step; choice: ReactNode}) {
  const a = doc.analysis, request = kineticRequest(a), current = kineticsCurrent(a), look = useMemo(() => looks(doc), [doc]), key = JSON.stringify(request);
  const [error, setError] = useState(""), curves = ordered(a), called = temperatureNames(a);
  // The regression follows the fits and the settings on this screen. A saved one with the same request is kept as it is.
  useEffect(() => {
    setError("");
    if (!request || current) return;
    const control = new AbortController();
    postJson<Kinetics>("stress_relaxation/kinetics", light(doc), control.signal).then(k => setAnalysis(x => ({...x, kinetics: k})), e => { if (e.name !== "AbortError") setError(e.message); });
    return () => control.abort();
  }, [key, current]);
  const k = current ? a.kinetics! : null, s = a.kinetic_settings, vft = s.model === "VFT";
  const set = (patch: Partial<KineticSettings>) => setAnalysis(x => ({...x, kinetic_settings: {...x.kinetic_settings, ...patch}}));
  const include = (id: string, on: boolean) => setAnalysis(x => useInKinetics(x, [id], on));
  const reasons = Object.fromEntries((k?.report.eligibility.excluded ?? []).map(e => [e.run_id, e.reason])), warned = Object.fromEntries((k?.report.eligibility.warnings ?? []).map(e => [e.run_id, e.reason]));
  const loose = new Set(k?.report.eligibility.unqualified.map(u => u.run_id));
  /** Relaxation times that the researcher left out. The plot shows them as crosses, so that a regression over fewer temperatures is seen as one. */
  const outside = curves.filter(c => !c.in_kinetics && fitState(a, c) === "current" && a.fits[c.id].results.tau_s > 0);
  const data = useMemo(() => [...(k?.report.samples ?? []).flatMap((q): Data[] => {
    const l = look.series[q.sample_id], symbol = (l.marker === "triangle" ? "triangle-up" : l.marker) + "-open";
    return [{type: "scatter", mode: "markers", name: l.label, legendgroup: q.sample_id, x: q.observations.map(o => 1000 / (o.temperature_c + 273.15)), y: q.observations.map(o => Math.log(o.tau_s)),
      customdata: q.observations.map(o => [o.temperature_c, o.tau_s]) as any, hovertemplate: "%{customdata[0]:.5g} °C, τ = %{customdata[1]:.4g} s<extra>" + l.label.replace(/</g, "&lt;") + "</extra>", marker: {color: l.color, size: 9, symbol: symbol as any, line: {width: 2}}},
    ...(q.fitted_curve ? [{type: "scatter", mode: "lines", legendgroup: q.sample_id, showlegend: false, hoverinfo: "skip", x: q.fitted_curve.x_1000_per_k, y: q.fitted_curve.ln_tau, line: {color: l.color, width: 2}} as Data] : [])];
  }), ...(outside.length ? [{type: "scatter", mode: "markers", name: "Left out by you", x: outside.map(c => 1000 / (celsius(c)! + 273.15)), y: outside.map(c => Math.log(a.fits[c.id].results.tau_s)), text: outside.map(c => look.curves[c.id].label.replace(/</g, "&lt;")),
    hovertemplate: "%{text}<extra>Left out by you</extra>", marker: {color: "#7b8a86", size: 9, symbol: "x-thin-open", line: {width: 2}}} as Data] : [])], [k, look, a.curves, a.fits]);
  const layout = useMemo(() => ({xaxis: {title: {text: "1000 / T (K⁻¹)"}}, yaxis: {title: {text: "ln(τ / s)"}}}), []);
  const waiting = curves.filter(c => c.in_kinetics && fitState(a, c) !== "current"), used = curves.filter(c => c.in_kinetics).length;
  const omitted = (series: string) => curves.filter(c => !c.in_kinetics && c.series.trim() === series).length;
  const csv = () => post("stress_relaxation/export/kinetics", light(doc)).then(async r => download(await r.blob(), "kinetics.csv"), fail);
  return <main className="split"><section>
    <header className="title"><div><h1>{vft ? "Temperature dependence" : "Activation energy"}</h1><p>{s.model} model for every series.</p></div>{choice}</header>
    {error && <p className="notes bad" role="alert">{error}</p>}
    {waiting.length > 0 && <p className="notes" role="status">{waiting.length} included curve{waiting.length > 1 ? "s have" : " has"} no current fit. <button className="link" onClick={() => go("Fit")}>Fit {waiting.length > 1 ? "them" : "it"}</button> or leave {waiting.length > 1 ? "them" : "it"} out below.</p>}
    {!waiting.length && used < 2 && <p className="notes" role="status">Kinetics needs at least two fitted temperatures.</p>}
    {k && !k.report.samples.length && <p className="notes" role="status">None of these relaxation times can be used. The reasons are in the table below.</p>}
    {k && <Chart data={data} layout={layout} label="Logarithm of the relaxation time against reciprocal temperature. The values are in the tables below."/>}
    {k && <div className="scroll"><table><thead><tr><th>Series</th>{vft ? <><th className="n">A</th><th className="n">B (K)</th><th className="n">T₀ (K)</th></> : <><th className="n">Eₐ (kJ/mol)</th><th className="n">95 % interval</th></>}<th className="n">R²</th><th className="n">Temperatures</th></tr></thead>
      <tbody>{k.report.samples.map(q => <tr key={q.sample_id}><td><i className="dot" style={{background: look.series[q.sample_id].color}}/><b>{q.sample_id}</b>
        {q.observations.some(o => loose.has(o.run_id)) && <small className="doubt">Exploratory: uses times that the engine does not qualify</small>}{q.warning && <small className="doubt">{q.warning}</small>}</td>
        {vft ? <><td className="n">{fmt(q.parameters?.A)}</td><td className="n">{fmt(q.parameters?.B)}</td><td className="n">{fmt(q.parameters?.T0)}</td></>
          : <><td className="n">{fmt(q.Ea_kj_mol)}</td><td className="n">{q.Ea_ci95_kj_mol ? `± ${fmt(halfWidth(q.Ea_ci95_kj_mol), 2)}` : "—"}</td></>}
        <td className="n">{fmt(vft ? q.r2 : q.r2_regression, 5)}</td><td className="n">{q.n_distinct_temperatures}{omitted(q.sample_id) > 0 && <small>{omitted(q.sample_id)} curve{omitted(q.sample_id) > 1 ? "s" : ""} left out by you</small>}</td></tr>)}</tbody></table></div>}
    <h2>Relaxation times</h2>
    <div className="scroll"><table><thead><tr><th>Use</th><th>Series</th><th>Temperature</th><th className="n">τ (s)</th><th>Status</th></tr></thead><tbody>{curves.map(c => {
      const f = a.fits[c.id], state = fitState(a, c), name = `${c.series}, ${called[c.id]}`;
      return <tr key={c.id}><td><input type="checkbox" aria-label={`Use ${name}`} checked={c.in_kinetics} onChange={e => include(c.id, e.target.checked)}/></td><td>{c.series}</td><td>{called[c.id]}</td><td className="n">{fmt(f?.results.tau_s)}</td>
        <td>{!c.in_kinetics ? <Chip kind="plain">Left out by you</Chip> : state !== "current" ? <Chip kind="warn">{state === "stale" ? "Stale fit" : "Not fitted"}</Chip> : reasons[c.id] ? <Chip kind="warn">Not used</Chip> : k ? <Chip kind={loose.has(c.id) ? "warn" : "good"}>{loose.has(c.id) ? "Exploratory" : "Used"}</Chip> : null}
          {c.in_kinetics && (reasons[c.id] || warned[c.id]) && <small className="doubt">{reasonText(reasons[c.id] ?? warned[c.id])}</small>}
          {c.in_kinetics && state === "current" && f.unqualified && <label className="check"><input type="checkbox" checked={s.exploratory.includes(c.id)} onChange={e => set({exploratory: e.target.checked ? [...s.exploratory, c.id] : s.exploratory.filter(x => x !== c.id)})}/>Use it anyway, marked as exploratory</label>}</td></tr>;
    })}</tbody></table></div>
  </section><aside>
    <Select label="Model" value={s.model} options={[["Arrhenius", "Arrhenius"], ["VFT", "VFT (needs four temperatures)"]]} onChange={v => set({model: v as "VFT"})}/>
    {!vft && <Select label="Repeated temperatures" value={s.policy} options={[[MEAN_POLICY, "Mean of ln τ per temperature"], [ALL_POLICY, "Every measurement by itself"]]} onChange={v => set({policy: v})}
      hint={s.policy === MEAN_POLICY ? "Each temperature counts once." : "A temperature measured twice counts twice."}/>}
    <button className="primary" disabled={!k} onClick={() => { setFigure({plot: "kinetics"}); go("Figure"); }}>Make a figure</button>
    <button disabled={!k} onClick={csv}>Download results (CSV)</button>
    {k && <details><summary>What the uncertainty covers</summary>{[...new Set(k.report.samples.map(q => q.uncertainty_limitations).filter(Boolean))].map(t => <p key={t}>{t}</p>)}</details>}
  </aside></main>;
}
