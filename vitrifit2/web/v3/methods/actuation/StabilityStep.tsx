import {useEffect, useMemo, useRef, useState} from "react";
import type {Data} from "plotly.js";
import {fmt} from "../../common.ts";
import {cycleState, names, stabilityCurrent, stabilityRequest, type Analysis, type Entry, type FigureSettings, type Stability, type StabilitySettings} from "./model.ts";
import {download, light, post, postJson} from "../../files.ts";
import {Chart, Check, NumberInput, Select} from "../../ui.tsx";
import type {Step as Frame} from "../../method.ts";

export default function StabilityStep({doc, setAnalysis, go, fail, setFigure}: Frame<Analysis, FigureSettings>) {
  const a = doc.analysis, s = a.stability_settings, label = names(a), wanted = stabilityRequest(a), current = stabilityCurrent(a), key = wanted ? JSON.stringify(wanted) : "", asked = useRef(""), [error, setError] = useState({key: "", text: ""});
  useEffect(() => {
    if (!key || current || asked.current === key) return;
    asked.current = key;
    postJson<Stability>("actuation/stability", {analysis: a}).then(r => { if (asked.current === key) setAnalysis(x => ({...x, stability: r})); asked.current = ""; }, e => setError({key, text: e.message}));
  }, [key, current]);
  const set = (patch: Partial<StabilitySettings>) => setAnalysis(x => ({...x, stability_settings: {...x.stability_settings, ...patch}}));
  const entry = (i: number, patch: Partial<Entry>) => set({entries: s.entries.map((e, k) => k === i ? {...e, ...patch} : e)});
  // The first cycle is the reference, whose dwell is zero by definition.
  const arrange = (entries: Entry[]) => set({confirmed: false, entries: entries.map((e, i) => i === 0 ? {...e, hold_value: 0, included: true, reason: ""} : e.hold_value === 0 ? {...e, hold_value: null} : e)});
  const swap = (i: number) => { const e = [...s.entries]; [e[i - 1], e[i]] = [e[i], e[i - 1]]; arrange(e); };
  const free = a.measurements.filter(m => cycleState(a, m) === "current").flatMap(m => m.cycles.filter(c => c.included && !s.entries.some(e => e.measurement === m.id && e.cycle === c.number)).map(c => ({m, c})));
  const problem = error.key === key && key && !current ? error.text : "", r = current ? a.stability! : null, blank = s.entries.filter(e => e.hold_value === null).length;
  const data = useMemo((): Data[] => { const used = r?.entries.filter(e => e.included) ?? [], x = used.map(e => e.cumulative_hold_h);
    return [{type: "scatter", mode: "lines+markers", name: "Contraction kept", x, y: used.map(e => e.retention_pct), line: {color: "#0f5c63"}, marker: {size: 9}, hovertemplate: "%{x:.4g} h, %{y:.4g} %<extra></extra>"},
      {type: "scatter", mode: "lines+markers", name: "Change of the cold length", x, y: used.map(e => e.cold_start_length_change_pct), line: {color: "#b4501b"}, marker: {size: 9, symbol: "square"}, hovertemplate: "%{x:.4g} h, %{y:.4g} %<extra></extra>"}]; }, [r]);
  const layout = useMemo(() => ({xaxis: {title: {text: "Time at high temperature (h)"}}, yaxis: {title: {text: "Compared with the reference cycle (%)"}}}), []);
  const unit = `${s.exposure_kind === "incremental" ? "Time kept hot since the cycle before" : "Total time kept hot"} (${s.exposure_unit})`;
  return <main className="split"><section>
    <header className="title"><div><h1>Thermal stability</h1><p>How the contraction of one specimen changes with the time it was kept hot. Add cycles in the order of the protocol. The first one is the reference.</p></div></header>
    {problem && <p className="notes bad" role="alert">{problem}</p>}
    {r && <Chart data={data} layout={layout} label="Thermal stability. The values are in the table below."/>}
    {s.entries.length ? <div className="scroll"><table className="cycles"><thead><tr><th>Cycle</th><th>{unit}</th><th>Use</th><th className="n">Total (h)</th><th className="n">Contraction (%)</th><th className="n">Kept (%)</th><th className="n">Change of cold length (%)</th><th><span className="sr">Actions</span></th></tr></thead>
      <tbody>{s.entries.map((e, i) => { const name = `${label[e.measurement]}, cycle ${e.cycle}`, o = r?.entries[i];
        return <tr key={e.measurement + e.cycle}><td>{name}{i === 0 && <small>Reference</small>}</td>
          <td>{i === 0 ? "0" : <NumberInput aria-label={`Time kept hot before ${name}`} className={e.hold_value === null ? "number empty" : "number"} min={0} value={e.hold_value} onChange={v => entry(i, {hold_value: v})}/>}</td>
          <td><input type="checkbox" aria-label={`Use ${name}`} disabled={i === 0} checked={e.included} onChange={v => entry(i, {included: v.target.checked})}/>
            {!e.included && <input type="text" aria-label={`Why ${name} is left out`} className={e.reason.trim() ? "reason" : "reason empty"} placeholder="Reason" maxLength={500} defaultValue={e.reason} onBlur={v => v.target.value !== e.reason && entry(i, {reason: v.target.value})}/>}</td>
          <td className="n">{fmt(o?.cumulative_hold_h)}</td><td className="n">{fmt(o?.cold_reference_contraction_pct)}</td><td className="n"><b>{fmt(o?.retention_pct)}</b></td><td className="n">{fmt(o?.cold_start_length_change_pct, 3)}</td>
          <td className="actions"><span className="order"><button aria-label={`Move ${name} up`} disabled={i === 0} onClick={() => swap(i)}>↑</button><button aria-label={`Move ${name} down`} disabled={i === s.entries.length - 1} onClick={() => swap(i + 1)}>↓</button></span>
            <button className="link" aria-label={`Remove ${name}`} onClick={() => arrange(s.entries.filter((_, k) => k !== i))}>Remove</button></td></tr>; })}</tbody></table></div>
      : <p className="empty">{free.length ? "Add the reference cycle on the right. Leave this step out if the specimen was not kept hot between cycles." : <>There are no calculated cycles yet. <button className="link" onClick={() => go("Cycles")}>Find the cycles</button></>}</p>}
    {r && r.warnings.length > 0 && <><h2>Please check</h2><ul className="caption">{r.warnings.map(w => <li key={w}>{w}</li>)}</ul></>}
    {r && <div className="next"><button onClick={() => post("actuation/export/stability", light(doc)).then(async x => download(await x.blob(), "thermal stability.csv"), fail)}>Download results (CSV)</button><button className="primary" onClick={() => { setFigure({plot: "stability"}); go("Figure"); }}>Make a figure</button></div>}
  </section><aside>
    <Select label={s.entries.length ? "Add a later cycle" : "Add the reference cycle"} value="" disabled={!free.length} options={[["", "Choose…"], ...free.map(({m, c}): [string, string] => [`${m.id}:${c.number}`, `${label[m.id]}, cycle ${c.number}`])]}
      onChange={v => { const [measurement, n] = v.split(":"); if (n) set({entries: [...s.entries, {measurement, cycle: Number(n), hold_value: s.entries.length ? null : 0, included: true, reason: ""}], confirmed: false}); }}/>
    <Select label="Times are" value={s.exposure_kind} options={[["incremental", "Per step: 0, 10, 30"], ["cumulative", "Total: 0, 10, 40"]]} onChange={v => set({exposure_kind: v as "cumulative", confirmed: false})}/>
    <Select label="Time unit" value={s.exposure_unit} options={[["s", "s"], ["min", "min"], ["h", "h"]]} onChange={v => set({exposure_unit: v as "h", confirmed: false})}/>
    <Check label="All cycles are of the same specimen, in this order, and the times are the dwell at high temperature from the protocol" checked={s.confirmed} disabled={s.entries.length < 2 || blank > 0} onChange={v => set({confirmed: v})}/>
    {blank > 0 && <p>{blank} cycle{blank > 1 ? "s need" : " needs"} a time.</p>}
  </aside></main>;
}
