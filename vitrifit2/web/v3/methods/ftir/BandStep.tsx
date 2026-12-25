import {Fragment, useEffect, useMemo, useState} from "react";
import type {Data} from "plotly.js";
import {complete, emptyBand, finiteAxis, setPart, setPeak, snapPair} from "../../../src/ftirBands.ts";
import {MAX_BANDS, bandName, bandRequest, baseOf, drawable, looks, plainBand, resultState, traceOf, type Analysis, type Band, type Change, type FigureSettings, type Pair, type Result, type Settings, type Spectrum, type Trace} from "./model.ts";
import {useTraces} from "./useTraces.ts";
import {fmt, same} from "../../common.ts";
import {download, light, post, postJson} from "../../files.ts";
import {Chart, Check, Chip, Field, NumberInput, Select, TextInput} from "../../ui.tsx";
import type {Step} from "../../method.ts";

const text = (v: number | null) => v === null ? "" : String(v), number = (v: string) => v.trim() === "" ? null : Number(v);
const sorted = (p: Pair) => [...p].sort((a, b) => +a - +b) as Pair;
/** Wavenumbers are written without a separator for thousands. */
const place = (v?: number | null) => v == null ? "—" : String(+v.toFixed(2));
const signed = (v: number, digits = 3) => (v > 0 ? "+" : "") + fmt(v, digits);

/** The baseline and the area between it and the spectrum, as the settings on screen would give them. For the eye only; the numbers come from the service. */
function preview(t: Trace, b: Band) {
  const axis = finiteAxis(t.x), at = (v: string) => { const w = axis.reduce((m, x) => Math.abs(x - +v) < Math.abs(m - +v) ? x : m, axis[0]); return t.x.indexOf(w); };
  const [i, j] = b.anchors.map(at), [k, l] = b.band.map(at).sort((x, y) => x - y), [x0, x1, y0, y1] = [t.x[i], t.x[j], t.y[i], t.y[j]];
  if (x0 == null || x1 == null || y0 == null || y1 == null || x0 === x1) return null;
  const base = (x: number) => y0 + (y1 - y0) * (x - x0) / (x1 - x0), inside = t.x.slice(k, l + 1).flatMap((x, n) => x !== null && t.y[k + n] !== null ? [[x, t.y[k + n]!]] : []);
  return {line: {x: [x0, x1], y: [y0, y1]}, area: {x: [...inside.map(p => p[0]), ...inside.map(p => p[0]).reverse()], y: [...inside.map(p => p[1]), ...inside.map(p => base(p[0])).reverse()]}};
}

export default function BandStep(step: Step<Analysis, FigureSettings>) {
  const {doc, name, setAnalysis, setFigure, go, fail} = step, a = doc.analysis, s = a.settings, look = useMemo(() => looks(doc), [doc]), reading = useTraces(step);
  const [index, setIndex] = useState(0), [selected, setSelected] = useState(""), [busy, setBusy] = useState(false), [problem, setProblem] = useState(""), [errors, setErrors] = useState<Record<string, string>>({});
  const [changes, setChanges] = useState<Record<string, Change | string>>({});
  const {shown, other} = drawable(a), focus = shown.find(r => r.s.id === selected) ?? shown[0], ready = a.spectra.filter(x => traceOf(a, x)), um = focus?.t.x_unit === "µm", offset = doc.figure.offset ?? 0, reverse = doc.figure.reverse ?? !um;
  const band: Band | undefined = s.bands[index], arbitrary = a.spectra.some(x => x.pick.signal === "arbitrary"), kinds = new Set(a.spectra.map(x => x.pick.signal.split("_")[0]));
  const ratios = shown.length > 0 && focus.t.signal === "absorbance", visible = shown.filter(r => look[r.s.id].visible || r === focus);

  const set = (patch: Partial<Settings>) => { setErrors({}); setProblem(""); setAnalysis(x => ({...x, settings: {...x.settings, ...patch}})); };
  const change = (i: number, b: Band) => set({bands: s.bands.map((o, j) => j === i ? b : o)});
  const attempt = (f: () => void) => { setProblem(""); try { f(); } catch (e: any) { setProblem(e.message); } };
  const peakAt = (x: number) => attempt(() => {
    const inside = s.bands.findIndex(b => complete(b.band) && +sorted(b.band)[0] <= x && x <= +sorted(b.band)[1]), open = inside >= 0 ? inside : s.bands.findIndex(b => !complete(b.band));
    if (open < 0 && s.bands.length >= MAX_BANDS) throw Error(`One analysis holds up to ${MAX_BANDS} bands.`);
    const next = plainBand(setPeak(focus.t.x, s.bands[open] ?? emptyBand(), x));
    if (open >= 0) { change(open, next); setIndex(open); } else { set({bands: [...s.bands, next]}); setIndex(s.bands.length); }
  });
  const drag = (shape: number, x: number) => band && attempt(() => {
    const part = shape < 2 ? "anchors" : "band", old = sorted(band[part]), side = shape % 2, other = +old[1 - side];
    // A baseline point stays outside the limits, and a limit takes the baseline point with it.
    const inner = sorted(band.band), to = part === "anchors" ? side ? Math.max(x, +inner[1]) : Math.min(x, +inner[0]) : x;
    change(index, plainBand(setPart(band, part, snapPair(focus.t.x, side ? other : to, side ? to : other, part === "band" ? 3 : 2))));
  });
  const removeBand = (i: number) => { const ref = s.reference; setIndex(Math.max(0, index >= i ? index - 1 : index)); set({bands: s.bands.filter((_, j) => j !== i), reference: !ref || ref === i + 1 || s.bands.length < 3 ? null : ref > i + 1 ? ref - 1 : ref}); };

  const state = (x: Spectrum) => resultState(a, x), todo = ready.filter(x => state(x) !== "current");
  const measure = async () => {
    setBusy(true); setErrors({});
    for (const x of todo.length ? todo : ready) try {
      const r = await postJson<Result>("ftir/measure", {source: doc.sources[x.pick.source], spectrum: x, settings: s});
      setAnalysis(o => o.spectra.some(y => y.id === x.id) ? {...o, results: {...o.results, [x.id]: r}} : o);
    } catch (e: any) { setErrors(o => ({...o, [x.id]: e.message})); }
    setBusy(false);
  };
  const base = baseOf(a), current = a.spectra.filter(x => state(x) === "current"), first = base && current.includes(base) ? a.results[base.id] : null, rest = current.filter(x => x !== base);
  const key = first ? [first, ...rest.map(x => a.results[x.id])].map(r => r.digest).join() : "";
  useEffect(() => {
    let live = true;
    setChanges({});
    if (first && rest.length) postJson<{changes: (Change | string)[]}>("ftir/compare", {before: first.construction, after: rest.map(x => a.results[x.id].construction)})
      .then(r => { if (live) setChanges(Object.fromEntries(rest.map((x, i) => [x.id, r.changes[i]]))); }, e => { if (live) fail(e); });
    return () => { live = false; };
  }, [key]);

  const {data, picks} = useMemo(() => {
    const data: Data[] = [], picks: (Trace | null)[] = [], put = (d: object, t: Trace | null = null) => { data.push(d as Data); picks.push(t); };
    visible.forEach(({s: x, t}, i) => {
      const up = offset * i, l = look[x.id], on = x.id === focus.s.id, lift = (y: (number | null)[]) => up ? y.map(v => v === null ? null : v + up) : y;
      if (on) s.bands.forEach((b, k) => {
        const p = !um && complete(b.band) && complete(b.anchors) ? preview(t, b) : null;
        if (!p) return;
        put({type: "scatter", mode: "lines", x: p.area.x, y: lift(p.area.y), fill: "toself", fillcolor: k === index ? "rgba(217,131,36,.32)" : "rgba(15,92,99,.16)", line: {width: 0}, hoverinfo: "skip", showlegend: false});
        put({type: "scatter", mode: "lines", x: p.line.x, y: lift(p.line.y), line: {color: k === index ? "#b4501b" : "#0f5c63", width: 1.5, dash: "dash"}, hoverinfo: "skip", showlegend: false});
      });
      put({type: "scatter", mode: "lines", name: l.label, x: t.x, y: lift(t.y), connectgaps: false, line: {color: l.color, width: on ? 2 : 1.4}, customdata: t.y.map((v, n) => [x.pick.first_row + n, v]),
        hovertemplate: `${l.label}<br>%{x:.7g} ${t.x_unit}, %{customdata[1]:.5g} ${t.unit}<br>File row %{customdata[0]}<extra></extra>`}, t);
      if (state(x) === "current") { const dots = a.results[x.id].series.filter(v => v.role === "marker");
        put({type: "scatter", mode: "markers", x: dots.flatMap(d => d.x), y: lift(dots.flatMap(d => d.y)), marker: {color: l.color, size: 9, symbol: "diamond", line: {color: "#fff", width: 1.5}}, hoverinfo: "skip", showlegend: false}); }
    });
    return {data, picks};
  }, [a, look, focus?.s.id, index, offset]);
  const layout = useMemo(() => {
    const line = (x: string, limit: boolean) => ({type: "line", xref: "x", yref: "paper", x0: +x, x1: +x, y0: 0, y1: limit ? .82 : 1, line: {color: limit ? "#b4501b" : "#7b8a86", width: 3, dash: limit ? "solid" : "dash"}});
    const on = band && !um && complete(band.band) && complete(band.anchors);
    return {xaxis: {title: {text: `${um ? "Wavelength" : "Wavenumber"} (${focus?.t.x_unit})`}, autorange: reverse ? "reversed" : true}, yaxis: {title: {text: focus ? `${focus.t.title}${offset && visible.length > 1 ? ", offset for clarity" : ""} (${focus.t.unit})` : ""}},
      showlegend: visible.length > 1, uirevision: `${focus?.t.unit}${reverse}${offset}`, shapes: on ? [...sorted(band.anchors).map(v => line(v, false)), ...sorted(band.band).map(v => line(v, true))] : [],
      annotations: um ? [] : s.bands.flatMap((b, i) => complete(b.band) ? [{x: (+b.band[0] + +b.band[1]) / 2, y: 1, yref: "paper", yanchor: "bottom", showarrow: false, text: `B${i + 1}`, font: {size: 12, color: i === index ? "#b4501b" : "#0f5c63"}}] : []),
      legend: {orientation: "h", y: -.2, x: 0}, margin: {l: 70, r: 16, t: 28, b: 56}} as any;
  }, [a, focus?.s.id, index, offset, reverse]);

  const pair = (label: string, value: Pair, store: (p: Pair) => void) => <div className="two">{([0, 1] as const).map(k => <Field key={k} label={`${label} ${k ? "to" : "from"}`}>{id =>
    <NumberInput id={id} min={0} value={number(value[k])} onChange={v => store(k ? [value[0], text(v)] : [text(v), value[1]])}/>}</Field>)}</div>;
  const csv = async (table: string, title: string) => { try { download(await (await post("ftir/export/" + table, light(doc))).blob(), `${name.replace(/\.vitrifit$/, "")} ${title}`); } catch (e) { fail(e); } };
  const cell = (value: string, delta?: {change: number; percent?: number | null; within_sampling?: boolean}) => <td className="n">{value}{delta && <small>{signed(delta.change)}{delta.percent != null ? ` (${signed(delta.percent)} %)` : ""}{delta.within_sampling && delta.change ? ", within one step" : ""}</small>}</td>;
  const unit = focus?.t.unit ?? "", ref = s.reference, showRatio = Boolean(ref && ref !== index + 1 && ratios);
  const words = [...new Set(current.flatMap(x => a.results[x.id].warnings.map(w => (current.length > 1 ? x.name + ": " : "") + w)))];

  return <main className="split"><section>
    <header className="title"><div><h1>Spectra and bands</h1><p>{um ? "Spectra in µm can be shown and exported. Bands need wavenumbers (cm⁻¹)." : band ? "Drag the solid lines to set the limits of the band and the dashed lines to set its baseline. Click another peak to add a band." : "Click a peak to measure its position, height and area."}</p></div></header>
    <div className="toolbar"><Check label="High to low from left to right" checked={reverse} onChange={v => setFigure({reverse: v})}/>
      {shown.length > 1 && <label className="check">Shift each spectrum up by <span style={{width: 90}}><NumberInput aria-label="Shift between spectra" value={offset} onChange={v => setFigure({offset: v ?? 0})}/></span> {unit}</label>}</div>
    {other.length > 0 && <p className="notes" role="status">Not drawn, because the position or signal is of another kind: {other.map(x => x.name).join(", ")}.{kinds.size === 2 && kinds.has("absorbance") && kinds.has("transmittance") ? " Choose one form under “Show and measure as”." : ""}</p>}
    {problem && <p className="notes bad" role="alert">{problem}</p>}
    {data.length ? <Chart data={data} layout={layout} label={`${visible.length} IR spectra. The band values are in the table below.`} onShape={drag}
      onPoint={(c, p) => { const x = picks[c]?.x[p]; if (x != null && !um) peakAt(x); }}/> : <p className="empty">{a.spectra.some(x => x.confirmed) ? Object.keys(reading).length ? "The spectra could not be read. The reason is in the table." : "Reading the spectra…" : "Confirm the data first."}</p>}
    <div className="scroll"><table><thead><tr><th>{band ? bandName(s, index) + (ref === index + 1 ? ", reference" : "") : "Spectrum"}</th>{band && <><th className="n">Position (cm⁻¹)</th><th className="n">Height ({unit})</th><th className="n">Area ({unit}·cm⁻¹)</th>{showRatio && <><th className="n">Height / B{ref}</th><th className="n">Area / B{ref}</th></>}<th>Result</th></>}</tr></thead>
      <tbody>{a.spectra.map(x => {
        const r = a.results[x.id], st = state(x), c = changes[x.id], delta = st === "current" && typeof c === "object" ? c : null, wanted = band && bandRequest(x.pick, {...s, bands: [band]}).bands[0];
        // A stale result is shown only while it is about this very band.
        const m = r && wanted && same(r.request.bands[index], wanted) ? r.construction.bands[index] : undefined, k = (q: string) => r?.construction.ratios.findIndex(v => v.target === index && v.quantity === q) ?? -1, said = errors[x.id] ?? reading[x.id];
        return <tr key={x.id} className={x.id === focus?.s.id ? "on" : ""}><td><button className="pickcurve" aria-pressed={x.id === focus?.s.id} onClick={() => setSelected(x.id)}><i style={{background: look[x.id].color}}/>{x.name}</button>{!band && said && <small className="doubt" role="alert">{said}</small>}</td>
          {band && <>{cell(place(m?.peak_wavenumber_cm_inv.float), delta?.bands[index]?.position_cm_inv)}{cell(fmt(m?.peak_height.float), delta?.bands[index]?.height)}{cell(fmt(m?.signed_area.float), delta?.bands[index]?.area)}
            {showRatio && ["height", "area"].map(q => <Fragment key={q}>{cell(fmt(m && k(q) >= 0 ? r.construction.ratios[k(q)].ratio.float : null), delta?.ratios[k(q)])}</Fragment>)}
            <td>{st === "current" ? <Chip kind="good">Current</Chip> : st === "stale" ? <Chip kind="warn">Stale, measure again</Chip> : <Chip kind="plain">{x.confirmed ? "Not measured" : "Not confirmed"}</Chip>}
              {said && <small className="doubt" role="alert">{said}</small>}{st === "current" && typeof c === "string" && <small className="doubt">Not compared. {c}</small>}</td></>}</tr>;
      })}</tbody></table></div>
    {first && rest.length > 0 && <p>Small numbers are changes against {base.name}. Heights and areas compare amounts only at equal film thickness and contact. A ratio to a reference band depends less on them.</p>}
    {words.length > 0 && <ul className="notes">{words.map(w => <li key={w}>{w}</li>)}</ul>}
    {current.length > 0 && <p>{a.results[current[0].id].definition}</p>}
    {ready.length > 0 && <div className="next">{current.length > 0 && <button onClick={() => csv("bands", "bands.csv")}>Download results (CSV)</button>}<button onClick={() => csv("spectra", "spectra.csv")}>Download spectra (CSV)</button></div>}
  </section><aside>
    {(kinds.has("absorbance") || kinds.has("transmittance")) && <Select label="Show and measure as" value={s.convert} options={[["", "As recorded"], ["absorbance", "Absorbance"], ["transmittance_percent", "Transmittance (%)"]]} onChange={v => set({convert: v})}/>}
    {!um && <div className="panel"><h2>Bands</h2>
      {s.bands.length > 0 && <div className="ir-bands">{s.bands.map((_, i) => <button key={i} aria-pressed={i === index} onClick={() => setIndex(i)}>{bandName(s, i)}</button>)}</div>}
      {band && <><Field label={`Name of B${index + 1}`}>{id => <TextInput id={id} placeholder="Optional, such as C=O" value={band.name} onChange={v => setAnalysis(x => ({...x, settings: {...x.settings, bands: x.settings.bands.map((o, j) => j === index ? {...o, name: v.trim().slice(0, 40)} : o)}}))}/>}</Field>
        {pair("Limit", band.band, p => change(index, {...band, band: p}))}{pair("Baseline", band.anchors, p => change(index, {...band, anchors: p}))}<button className="link" onClick={() => removeBand(index)}>Remove B{index + 1}</button></>}
      {s.bands.length < MAX_BANDS && <button onClick={() => { set({bands: [...s.bands, plainBand(emptyBand())]}); setIndex(s.bands.length); }}>Add a band by its limits</button>}</div>}
    {s.bands.length > 1 && <Select label="Reference band for ratios" value={text(ref)} disabled={!ratios && !ref} hint={ratios ? undefined : "Ratios need absorbance. Choose it under “Show and measure as”."}
      options={[["", "None"], ...s.bands.map((_, i): [string, string] => [String(i + 1), bandName(s, i)])]} onChange={v => set({reference: number(v)})}/>}
    {a.spectra.length > 1 && !um && <Select label="Compare with" value={base.id} options={a.spectra.map(x => [x.id, x.name])} onChange={v => setAnalysis(x => ({...x, settings: {...x.settings, compare_to: v}}))}/>}
    {arbitrary && !um && <Select label="Bands in arbitrary units are" value={s.polarity} options={[["", "Choose…"], ["peak", "Peaks (upwards)"], ["dip", "Dips (downwards)"]]} onChange={v => set({polarity: v})}/>}
    {!um && <button className="primary" disabled={busy || !ready.length || !s.bands.length} onClick={measure}>{busy ? "Measuring…" : !todo.length && s.bands.length ? "All results are current. Measure again" : `Measure ${s.bands.length || ""} band${s.bands.length === 1 ? "" : "s"}${todo.length > 1 ? ` in ${todo.length} spectra` : ""}`}</button>}
    <button disabled={!ready.length} onClick={() => go("Figure")}>Make a figure</button>
    {!um && <details><summary>More settings</summary>{pair("Use only", s.range, p => set({range: p}))}
      <Field label="Two maxima count as equal within" hint="Relative difference. Equal maxima are refused.">{id => <NumberInput id={id} min={0} max={.999} value={number(s.tolerance)} onChange={v => v !== null && set({tolerance: String(v)})}/>}</Field>
      <p>Nothing is smoothed. Limits use the nearest measured points, and gaps are not bridged.</p></details>}
  </aside></main>;
}
