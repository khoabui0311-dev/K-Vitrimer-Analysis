import {useEffect, useMemo, useState, type ReactNode} from "react";
import type {Data} from "plotly.js";
import {fmt} from "../../common.ts";
import {download, light, post, postJson} from "../../files.ts";
import {Chart, Check, Chip, Select} from "../../ui.tsx";
import type {Step} from "../../method.ts";
import {fitState, looks, masterCurrent, masterRequest, masterSettings, ordered, reasonText, seriesOf, temperatureText, type Analysis, type Curve, type FigureSettings, type Master, type MasterSettings} from "./model.ts";

const symbol = (m: string) => (m === "triangle" ? "triangle-up" : m) + "-open" as any;

/** One series shifted along log time by the ratios of its fitted relaxation times. */
export default function MasterView({step: {doc, setAnalysis, setFigure, go, fail}, choice}: {step: Step<Analysis, FigureSettings>; choice: ReactNode}) {
  const a = doc.analysis, s = masterSettings(a), request = masterRequest(a), current = masterCurrent(a), key = JSON.stringify(request), look = useMemo(() => looks(doc), [doc]);
  const [error, setError] = useState(""), [raw, setRaw] = useState(false), [log, setLog] = useState(true);
  useEffect(() => {
    setError("");
    if (!request || current) return;
    const control = new AbortController();
    postJson<Master>("stress_relaxation/master", light({...doc, analysis: {...a, master_settings: s}}), control.signal)
      .then(m => setAnalysis(x => ({...x, master: m})), e => { if (e.name !== "AbortError") setError(e.message); });
    return () => control.abort();
  }, [key, current]);
  const set = (patch: Partial<MasterSettings>) => setAnalysis(x => ({...x, master_settings: {...masterSettings(x), ...patch}}));
  const curves = ordered(a).filter(c => c.series.trim() === s.series), used = curves.filter(c => !s.left_out.includes(c.id)), waiting = used.filter(c => fitState(a, c) !== "current");
  const r = current ? a.master!.report : null, of = Object.fromEntries((r?.curves ?? []).map(c => [c.run_id, c])), name = (id: string) => look.curves[id]?.label ?? id;
  /** Why the engine cannot use the relaxation time of this curve. A two-mode time can still enter by choice. */
  const problem = (c: Curve) => { const codes = a.fits[c.id]?.results.flag_codes ?? []; return fitState(a, c) === "current" ? codes.find(x => x !== a.fits[c.id].unqualified) : undefined; };
  const blocked = used.filter(problem);
  const {data, layout, shifts, shiftLayout} = useMemo(() => {
    const absolute = s.modulus === "absolute";
    return {data: (r?.curves ?? []).map((c): Data => { const l = look.curves[c.run_id]; return {type: "scatter", mode: "markers", name: l.label, x: raw ? c.time_s : c.shifted_time_s, y: c.modulus, marker: {color: l.color, size: 6, symbol: symbol(l.marker)}}; }),
      layout: {xaxis: {type: log ? "log" as const : "linear" as const, title: {text: raw ? "Time (s)" : "Reduced time t / a_T (s)"}, exponentformat: "power" as const}, yaxis: {title: {text: absolute ? "Relaxation modulus (MPa)" : "Modulus / first modulus in window"}, rangemode: "tozero" as const}, showlegend: (r?.curves.length ?? 0) <= 12},
      shifts: [{type: "scatter", mode: "markers", x: r?.curves.map(c => c.temperature_c) ?? [], y: r?.curves.map(c => c.log10_shift_factor) ?? [], text: r?.curves.map(c => look.curves[c.run_id].label), marker: {size: 9, color: "#0f5c63", symbol: "circle-open", line: {width: 2}}}] as Data[],
      shiftLayout: {showlegend: false, xaxis: {title: {text: "Temperature (°C)"}}, yaxis: {title: {text: "log₁₀ a_T"}}}};
  }, [r, raw, log, look, s.modulus]);
  const csv = (table: string, file: string) => post("stress_relaxation/export/" + table, light(doc)).then(async x => download(await x.blob(), file), fail);
  return <main className="split"><section>
    <header className="title"><div><h1>Master curve</h1><p>{r ? `Candidate at ${fmt(r.settings.reference_temperature_c)} °C, shifted by the fitted relaxation times.` : "The curves of one series, shifted by their fitted relaxation times."}</p></div>{choice}</header>
    {error && <p className="notes bad" role="alert">{error}</p>}
    {waiting.length > 0 && <p className="notes" role="status">{waiting.length} curve{waiting.length > 1 ? "s have" : " has"} no current fit. <button className="link" onClick={() => go("Fit")}>Fit {waiting.length > 1 ? "them" : "it"}</button> or leave {waiting.length > 1 ? "them" : "it"} out below.</p>}
    {blocked.length > 0 && <p className="notes" role="status">{blocked.length} relaxation time{blocked.length > 1 ? "s" : ""} cannot be used for a master curve. <button className="link" onClick={() => set({left_out: [...s.left_out, ...blocked.map(c => c.id)]})}>Leave {blocked.length > 1 ? "them" : "it"} out</button></p>}
    {used.length < 2 && <p className="notes" role="status">A master curve needs at least two fitted curves at different temperatures.</p>}
    {used.length > 1 && !waiting.length && !used.some(c => c.id === s.reference) && <p className="notes" role="status">Choose the reference curve at the right.</p>}
    {r && <><Chart data={data} layout={layout} label={`Master curve of ${r.curves.length} curves. The shift factors are in the table below.`}/>
      <div className="toolbar"><Check label="Log time" checked={log} onChange={setLog}/><Check label="Show the curves without the shift" checked={raw} onChange={setRaw}/>{log && r.curves.some(c => c.time_s.includes(0)) && <small>Points at time 0 cannot be shown on a log axis.</small>}</div></>}
    <div className="scroll"><table><thead><tr><th>Use</th><th>Temperature</th><th className="n">τ (s)</th><th className="n">a_T</th><th className="n">log₁₀ a_T</th><th>Status</th></tr></thead><tbody>{curves.map(c => {
      const f = a.fits[c.id], state = fitState(a, c), out = s.left_out.includes(c.id), why = problem(c), t = of[c.id];
      return <tr key={c.id}><td><input type="checkbox" aria-label={`Use ${name(c.id)}`} checked={!out} onChange={e => set({left_out: e.target.checked ? s.left_out.filter(x => x !== c.id) : [...s.left_out, c.id]})}/></td>
        <td>{temperatureText(c)}{c.id === s.reference && <small>Reference</small>}</td><td className="n">{fmt(f?.results.tau_s)}</td><td className="n">{fmt(t?.shift_factor)}</td><td className="n">{fmt(t?.log10_shift_factor)}</td>
        <td>{out ? <Chip kind="plain">Left out by you</Chip> : state !== "current" ? <Chip kind="warn">{state === "stale" ? "Stale fit" : "Not fitted"}</Chip> : why ? <Chip kind="warn">Cannot be used</Chip> : t ? <Chip kind={f.unqualified ? "warn" : "good"}>{f.unqualified ? "Exploratory" : "Used"}</Chip> : null}
          {why && <small className="doubt">{reasonText(why)}</small>}
          {!out && state === "current" && f.unqualified && <label className="check"><input type="checkbox" checked={a.kinetic_settings.exploratory.includes(c.id)} onChange={e => setAnalysis(x => ({...x, kinetic_settings: {...x.kinetic_settings,
            exploratory: e.target.checked ? [...x.kinetic_settings.exploratory, c.id] : x.kinetic_settings.exploratory.filter(i => i !== c.id)}}))}/>Use it anyway, marked as exploratory (also for Arrhenius or VFT)</label>}</td></tr>;
    })}</tbody></table></div>
    {r && <><h2>Shift factors</h2><Chart low data={shifts} layout={shiftLayout} label="Logarithm of the shift factor against temperature. The values are in the table above."/>
      <details><summary>How well the shifted curves overlap</summary><div className="scroll"><table><thead><tr><th>Curves</th><th className="n">Shared time (decades)</th><th className="n">Covered by points</th><th className="n">Difference (RMSE)</th></tr></thead>
        <tbody>{r.overlaps.map(p => <tr key={p.run_a + p.run_b}><td>{name(p.run_a)} and {name(p.run_b)}</td><td className="n">{fmt(p.overlap_decades, 3)}</td><td className="n">{fmt(100 * p.supported_fraction, 3)} %</td>
          <td className="n">{p.relative_rmse === null ? "Too little overlap" : `${fmt(100 * p.relative_rmse, 3)} %`}</td></tr>)}</tbody></table></div><p>The difference is relative to the largest modulus in the shared time. There is no limit for a good or bad overlap.</p></details></>}
  </section><aside>
    {seriesOf(a).length > 1 && <Select label="Series" value={s.series} options={seriesOf(a).map((n): [string, string] => [n, n])} onChange={v => set({series: v, reference: "", left_out: []})}/>}
    <Select label="Reference curve" value={used.some(c => c.id === s.reference) ? s.reference : ""} options={[["", "Choose…"], ...used.map((c): [string, string] => [c.id, name(c.id)])]} onChange={v => set({reference: v})}/>
    <Select label="Modulus" value={s.modulus} options={[["observed", "Normalized to the first value"], ["absolute", "Absolute (MPa)"]]} onChange={v => set({modulus: v as "absolute"})}/>
    <button className="primary" disabled={!r} onClick={() => { setFigure({plot: "master"}); go("Figure"); }}>Make a figure</button>
    <button disabled={!r} onClick={() => csv("master", "master curve.csv")}>Download curve (CSV)</button>
    <button disabled={!r} onClick={() => csv("overlap", "master curve overlap.csv")}>Download overlap (CSV)</button>
    {r && <details><summary>What this curve does not show</summary>{r.limitations.map(t => <p key={t}>{t}</p>)}</details>}
  </aside></main>;
}
