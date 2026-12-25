import {useEffect, useMemo, useRef, useState, type ReactNode} from "react";
import type {Data} from "plotly.js";
import {fmt} from "../../common.ts";
import {download, light, post, postJson} from "../../files.ts";
import {Chart, Check, Field, NumberInput, Select} from "../../ui.tsx";
import type {Step} from "../../method.ts";
import {fitState, looks, ordered, spectrumOf, spectrumSettings, type Analysis, type FigureSettings, type Spectrum, type SpectrumSettings} from "./model.ts";

/** The measured points inside the fit window as a sum of exponentials with nonnegative weights. */
export default function SpectrumView({step: {doc, setAnalysis, setFigure, go, fail}, choice}: {step: Step<Analysis, FigureSettings>; choice: ReactNode}) {
  const a = doc.analysis, s = spectrumSettings(a), look = useMemo(() => looks(doc), [doc]), ready = ordered(a).filter(c => fitState(a, c) === "current");
  const [chosen, setChosen] = useState(""), [error, setError] = useState(""), [busy, setBusy] = useState(false), [log, setLog] = useState(true), live = useRef(true);
  const c = ready.find(x => x.id === chosen) ?? ready[0], saved = c ? spectrumOf(a, c) : null, r = saved?.report, label = c ? look.curves[c.id].label : "", color = c ? look.curves[c.id].color : "#0f5c63";
  useEffect(() => { live.current = true; return () => { live.current = false; }; }, []);
  const calculate = (id: string, signal?: AbortSignal) => postJson<Spectrum>(`stress_relaxation/spectrum/${id}`, light(doc), signal).then(x => setAnalysis(o => o.curves.some(q => q.id === id) ? {...o, spectra: {...o.spectra, [id]: x}} : o));
  // The spectrum of the curve on screen follows its fit and the settings.
  const key = c && !saved ? JSON.stringify([c.id, a.fits[c.id].fit_digest, s]) : "";
  useEffect(() => {
    setError("");
    if (!c || saved) return;
    const control = new AbortController();
    calculate(c.id, control.signal).catch(e => { if (e.name !== "AbortError") setError(e.message); });
    return () => control.abort();
  }, [key]);
  const rest = ready.filter(x => !spectrumOf(a, x));
  const all = async () => { setBusy(true); try { for (const x of rest) { if (!live.current) return; await calculate(x.id); } } catch (e) { fail(e); } finally { setBusy(false); } };
  const set = (patch: Partial<SpectrumSettings>) => setAnalysis(x => ({...x, spectrum_settings: {...spectrumSettings(x), ...patch}}));
  const {weights, weightLayout, rebuilt, rebuiltLayout} = useMemo(() => ({
    weights: r ? [{type: "bar", x: r.tau_s, y: r.modal_weights_mpa, width: r.tau_s.map(t => .7 * t * (r.tau_s[1] / r.tau_s[0] - 1)), marker: {color: r.within_observed_time_window.map(v => v ? color : "#c3cdca")}, hovertemplate: "τ = %{x:.4g} s, %{y:.4g} MPa<extra></extra>"}] as Data[] : [],
    weightLayout: {showlegend: false, xaxis: {type: "log" as const, title: {text: "Relaxation time τ (s)"}, exponentformat: "power" as const}, yaxis: {title: {text: "Discrete weight (MPa)"}}},
    rebuilt: r ? [{type: "scatter", mode: "markers", name: "Measured", x: r.time_s, y: r.observed_mpa, marker: {color, size: 6, symbol: "circle-open"}}, {type: "scatter", mode: "lines", name: "From the spectrum", x: r.time_s.filter(t => !log || t > 0), y: r.reconstructed_mpa.filter((_, i) => !log || r.time_s[i] > 0), line: {color, width: 2}}] as Data[] : [],
    rebuiltLayout: {xaxis: {type: log ? "log" as const : "linear" as const, title: {text: "Time (s)"}, exponentformat: "power" as const}, yaxis: {title: {text: "Relaxation modulus (MPa)"}, rangemode: "tozero" as const}},
  }), [r, color, log]);
  const csv = (table: string, file: string) => post("stress_relaxation/export/" + table, light(doc)).then(async x => download(await x.blob(), file), fail);
  const tail = r?.tail_provenance;
  return <main className="split"><section>
    <header className="title"><div><h1>Relaxation spectrum</h1><p>{c ? `${label}, from the measured points inside the fit window.` : "Weights of many relaxation times that together give the measured curve."}</p></div>{choice}</header>
    {error && <p className="notes bad" role="alert">{error}</p>}
    {!c && <p className="notes" role="status">There is no current fit. <button className="link" onClick={() => go("Fit")}>Fit the curves</button></p>}
    {r && tail && <>
      <Chart low data={weights} layout={weightLayout} label="Weights of the relaxation times. Download the CSV for the values."/>
      <p>Grey bars lie outside the measured times.</p>
      {tail.status === "ignored_above_90_percent" && <p className="notes" role="status">The plateau was not subtracted, because the last points are above 90 % of the first modulus. Slow relaxation times may stand for a lasting plateau.</p>}
      <div className="scroll"><table><tbody>
        <tr><td>Difference from the measured curve (RMSE / first modulus)</td><td className="n">{fmt(100 * r.relative_rmse, 3)} %</td></tr>
        <tr><td>Weighted geometric mean of τ</td><td className="n">{fmt(r.weighted_geometric_tau_s)} s</td></tr>
        <tr><td>Weight at times longer than the measurement</td><td className="n">{tail.slow_modal_weight_fraction === null ? "—" : `${fmt(100 * tail.slow_modal_weight_fraction, 3)} %`}</td></tr>
        <tr><td>Plateau subtracted</td><td className="n">{fmt(r.estimated_plateau_mpa)} MPa</td></tr>
        <tr><td>Mean of the last {tail.point_count} point{tail.point_count === 1 ? "" : "s"}, relative to the first</td><td className="n">{fmt(100 * tail.measured_fraction_of_first, 3)} %</td></tr></tbody></table></div>
      <h2>Measured curve and curve from the spectrum</h2>
      <Chart low data={rebuilt} layout={rebuiltLayout} label="Measured modulus and the modulus that the spectrum gives."/>
      <div className="toolbar"><Check label="Log time" checked={log} onChange={setLog}/>{log && r.time_s.includes(0) && <small>Points at time 0 cannot be shown on a log axis.</small>}</div></>}
  </section><aside>
    {c && <Select label="Curve" value={c.id} options={ready.map((x): [string, string] => [x.id, look.curves[x.id].label])} onChange={setChosen}/>}
    <div className="two"><Field label="Relaxation times" hint="10 to 100">{id => <NumberInput id={id} min={10} max={100} value={s.modes} onChange={v => v !== null && set({modes: Math.round(v)})}/>}</Field>
      <Field label="Smoothing α" hint="Larger is smoother">{id => <NumberInput id={id} min={1e-6} max={100} value={s.alpha} onChange={v => v !== null && set({alpha: v})}/>}</Field></div>
    <Check label="Subtract the last points as a plateau (estimate)" checked={s.subtract_tail} onChange={v => set({subtract_tail: v})}/>
    {ready.length > 1 && <button disabled={busy || !rest.length} onClick={all}>{busy ? "Calculating…" : rest.length ? "Calculate all curves" : "All curves are calculated"}</button>}
    <button className="primary" disabled={!r} onClick={() => { setFigure({plot: "spectrum"}); go("Figure"); }}>Make a figure</button>
    <button disabled={!r} onClick={() => csv("spectrum", "spectrum.csv")}>Download weights (CSV)</button>
    <button disabled={!r} onClick={() => csv("spectrum_points", "curves from the spectrum.csv")}>Download curves (CSV)</button>
    {r && <details><summary>What a spectrum does not show</summary>{r.limitations.map(t => <p key={t}>{t}</p>)}</details>}
  </aside></main>;
}
