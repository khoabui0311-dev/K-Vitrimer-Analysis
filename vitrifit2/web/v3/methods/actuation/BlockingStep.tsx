import {useEffect, useMemo, useRef, useState} from "react";
import type {Data} from "plotly.js";
import {fmt} from "../../common.ts";
import {blockingRequest, blockingState, looks, names, readableForce, type Analysis, type BlockingResult, type FigureSettings} from "./model.ts";
import {download, light, post, postJson} from "../../files.ts";
import {Chart} from "../../ui.tsx";
import type {Step as Frame} from "../../method.ts";

export default function BlockingStep({doc, setAnalysis, go, fail, setFigure}: Frame<Analysis, FigureSettings>) {
  const a = doc.analysis, label = names(a), look = useMemo(() => looks(doc), [doc]), asked = useRef<Record<string, string>>({}), [errors, setErrors] = useState<Record<string, {key: string; text: string}>>({});
  useEffect(() => { for (const b of a.blocking) {
    const key = JSON.stringify(blockingRequest(b));
    if (!b.confirmed || blockingState(a, b) === "current" || asked.current[b.id] === key) continue;
    asked.current[b.id] = key;
    postJson<BlockingResult>("actuation/blocking", {source: doc.sources[b.pick.source], measurement: b}).then(r => setAnalysis(x => x.blocking.some(o => o.id === b.id) ? {...x, blocking_results: {...x.blocking_results, [b.id]: r}} : x),
      e => setErrors(o => ({...o, [b.id]: {key, text: e.message}})));
  } }, [a.blocking]);
  // The force as measured, for a run that has no result yet. It needs columns and units only.
  const [measured, setMeasured] = useState<Record<string, BlockingResult["points"]>>({}), read = useRef(new Set<string>());
  useEffect(() => { for (const b of a.blocking) { const key = JSON.stringify(b.pick);
    if (!readableForce(b) || blockingState(a, b) === "current" || read.current.has(key)) continue;
    read.current.add(key);
    postJson<BlockingResult["points"]>("actuation/force", {source: doc.sources[b.pick.source], pick: b.pick}).then(p => setMeasured(o => ({...o, [key]: p})), e => { read.current.delete(key); setErrors(o => ({...o, [b.id]: {key: JSON.stringify(blockingRequest(b)), text: e.message}})); });
  } }, [a.blocking]);
  const raw = a.blocking.filter(b => blockingState(a, b) !== "current" && measured[JSON.stringify(b.pick)]);
  const current = a.blocking.filter(b => blockingState(a, b) === "current");
  const data = useMemo(() => [...raw.map((b): Data => { const p = measured[JSON.stringify(b.pick)], every = Math.max(1, Math.ceil(p.rows.length / 6000)), at = p.rows.flatMap((_, i) => i % every === 0 ? [i] : []), l = look.series[b.id];
    return {type: "scatter", mode: "lines", name: `${l.label}, measured`, line: {color: l.color, width: 1.5}, x: at.map(i => p.temperature_c[i]), y: at.map(i => p.force_n[i]), customdata: at.map(i => p.rows[i]), hovertemplate: "%{x:.1f} °C, %{y:.4g} N<br>File row %{customdata}<extra></extra>"}; }),
    ...current.flatMap((b): Data[] => { const r = a.blocking_results[b.id], every = Math.max(1, Math.ceil(r.points.rows.length / 6000)), at = r.points.rows.flatMap((_, i) => i % every === 0 ? [i] : []), l = look.series[b.id];
    return [{type: "scatter", mode: "lines", name: l.label, legendgroup: b.id, line: {color: l.color, width: 2}, x: at.map(i => r.points.temperature_c[i]), y: at.map(i => r.points.force_n[i]), customdata: at.map(i => r.points.rows[i]), hovertemplate: "%{x:.1f} °C, %{y:.4g} N<br>File row %{customdata}<extra></extra>"},
      {type: "scatter", mode: "markers", name: "Start and highest force", legendgroup: b.id, showlegend: b === current[0], marker: {color: l.color, size: 11, symbol: ["circle-open", "triangle-up"], line: {width: 2, color: l.color}}, x: [r.start.temperature_c, r.peak.temperature_c], y: [r.start.force_n, r.peak.force_n], hovertemplate: "%{x:.1f} °C, %{y:.4g} N<extra></extra>"}]; })], [a.blocking_results, a.blocking, look, measured]);
  const layout = useMemo(() => ({xaxis: {title: {text: "Temperature (°C)"}}, yaxis: {title: {text: "Force (N)"}}}), []);
  if (!a.blocking.length) return <main><h1>Blocking force</h1><p className="empty">No run in this analysis measures force at a fixed length. <button className="link" onClick={() => go("Data")}>Check the data</button></p></main>;
  return <main><header className="title"><div><h1>Blocking force</h1><p>The highest measured force minus the force at the first point. Blocking stress is that rise divided by the initial cross-section.</p></div></header>
    {data.length > 0 ? <Chart data={data} layout={layout} label="Force against temperature. The values are in the table below."/> : <p className="empty">{a.blocking.some(readableForce) ? "Reading the runs…" : <>Choose the units first. <button className="link" onClick={() => go("Data")}>Check the data</button></>}</p>}
    <div className="scroll"><table><thead><tr><th>Run</th><th className="n">Starting force (N)</th><th className="n">Highest force (N)</th><th className="n">at (°C)</th><th className="n">Cross-section (mm²)</th><th className="n">Blocking force (N)</th><th className="n">Blocking stress (MPa)</th></tr></thead>
      <tbody>{a.blocking.map(b => { const r = blockingState(a, b) === "current" ? a.blocking_results[b.id] : undefined, e = errors[b.id], text = !r && e?.key === JSON.stringify(blockingRequest(b)) ? e.text : "";
        return <tr key={b.id}><td><span className="dot" style={{background: look.series[b.id].color}}/>{label[b.id]}{!b.confirmed && <small className="doubt">Not confirmed</small>}{text && <small className="doubt" role="alert">{text}</small>}{r?.warnings.map(w => <small key={w} className="doubt">{w}</small>)}</td>
          <td className="n">{fmt(r?.start.force_n)}</td><td className="n">{fmt(r?.peak.force_n)}</td><td className="n">{fmt(r?.peak.temperature_c)}</td><td className="n">{fmt(r?.area_mm2)}</td><td className="n"><b>{fmt(r?.blocking_force_n)}</b></td><td className="n"><b>{fmt(r?.blocking_stress_mpa)}</b></td></tr>; })}</tbody></table></div>
    <p>Single highest point, not smoothed. This calculation is new in version 3 and has not been checked independently yet.</p>
    {current.length < 1 && <div className="next"><button disabled={!a.blocking.every(readableForce)} onClick={() => post("actuation/export/measured_force", {...light(doc), sources: doc.sources}).then(async r => download(await r.blob(), "measured force.csv"), fail)}>Download measured force (CSV)</button>
      <button disabled={!raw.length} onClick={() => { setFigure({plot: "raw_force"}); go("Figure"); }}>Figure of the measured data</button></div>}
    {current.length > 0 && <div className="next"><button onClick={() => post("actuation/export/blocking", light(doc)).then(async r => download(await r.blob(), "blocking force.csv"), fail)}>Download results (CSV)</button><button className="primary" onClick={() => { setFigure({plot: "blocking"}); go("Figure"); }}>Make a figure</button></div>}
  </main>;
}
