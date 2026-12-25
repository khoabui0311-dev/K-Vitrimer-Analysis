import {useEffect, useMemo, useState} from "react";
import {MARKERS, figureSettings, fitState, kineticsCurrent, ordered, seriesOf, type AxisText, type FigureSettings, type Look} from "./model.ts";
import {download, light, post, postJson} from "./files.ts";
import {Check, Field, NumberInput, Select, TextInput} from "./ui.tsx";
import type {Step} from "./App.tsx";

export default function FigureStep({doc, setFigure, fonts, name, go}: Step & {fonts: string[]; name: string}) {
  const f = useMemo(() => figureSettings(doc, fonts), [doc, fonts]), a = doc.analysis, [preview, setPreview] = useState<{image: string; notes: string[]} | null>(null), [error, setError] = useState("");
  const [format, setFormat] = useState("pdf"), [dpi, setDpi] = useState("600"), [busy, setBusy] = useState(false);
  const body = useMemo(() => ({...light(doc), figure: f}), [doc, f]);
  const fitted = a.curves.some(c => fitState(a, c) === "current"), kinetics = kineticsCurrent(a);
  const possible = f.plot === "curves" ? fitted : f.plot === "kinetics" ? kinetics : fitted && kinetics;
  useEffect(() => {
    if (!possible) { setPreview(null); setError(""); return; }
    const control = new AbortController(), timer = setTimeout(() => postJson<{image: string; notes: string[]}>("figure/preview", body, control.signal)
      .then(p => { setPreview(p); setError(""); }, e => { if (e.name !== "AbortError") setError(e.message); }), 250);
    return () => { clearTimeout(timer); control.abort(); };
  }, [body, possible]);
  const save = async () => {
    setBusy(true);
    try { download(await (await post("figure", {...body, format, dpi: Number(dpi)})).blob(), `${name.replace(/\.vitrifit$/, "")} ${f.plot === "both" ? "figure" : f.plot}.${format}`); setError(""); }
    catch (e: any) { setError(e.message); } finally { setBusy(false); }
  };
  const width = f.width_mm === 84 || f.width_mm === 174 ? String(f.width_mm) : "custom", [custom, setCustom] = useState(width === "custom");
  const axis = (which: "curve_axes" | "kinetic_axes", side: "x" | "y", patch: Partial<AxisText>) => setFigure({[which]: {...doc.figure[which], [side]: {...doc.figure[which]?.[side], ...patch}}} as Partial<FigureSettings>);
  const look = (kind: "curves" | "series", id: string, patch: Partial<Look>) => setFigure({[kind]: {...doc.figure[kind], [id]: {...doc.figure[kind]?.[id], ...patch}}});
  const Axes = (which: "curve_axes" | "kinetic_axes") => (["x", "y"] as const).map(side => { const s = f[which][side], label = `${side.toUpperCase()} axis`; return <fieldset key={which + side}><legend>{label}</legend>
    <Field label="Title">{id => <TextInput id={id} value={s.title} onChange={v => axis(which, side, {title: v})}/>}</Field>
    <div className="two"><Field label="From">{id => <NumberInput id={id} placeholder="auto" value={s.min} onChange={v => axis(which, side, {min: v})}/>}</Field><Field label="To">{id => <NumberInput id={id} placeholder="auto" value={s.max} onChange={v => axis(which, side, {max: v})}/>}</Field></div></fieldset>; });
  const Looks = (kind: "curves" | "series", ids: string[]) => <ul className="looks">{ids.map(id => { const l = f[kind][id] as Look; return <li key={id}>
    <input type="checkbox" aria-label={`Show ${l.label}`} checked={l.visible} onChange={e => look(kind, id, {visible: e.target.checked})}/>
    <input type="color" aria-label={`Colour of ${l.label}`} value={l.color} onChange={e => look(kind, id, {color: e.target.value})}/>
    <select aria-label={`Marker of ${l.label}`} value={l.marker} onChange={e => look(kind, id, {marker: e.target.value})}>{MARKERS.map(m => <option key={m}>{m}</option>)}</select>
    <TextInput aria-label={`Name of ${l.label}`} value={l.label} onChange={v => v.trim() && look(kind, id, {label: v})}/></li>; })}</ul>;
  const number = (label: string, key: "label_size" | "tick_size" | "legend_size" | "line_width" | "marker_size", min: number, max: number) =>
    <Field label={label}>{id => <NumberInput id={id} value={f[key]} min={min} max={max} onChange={v => v !== null && setFigure({[key]: v})}/>}</Field>;
  const curves = f.plot !== "kinetics", kinetic = f.plot !== "curves";
  return <main className="split"><section>
    <header className="title"><div><h1>Export a figure</h1><p>{f.width_mm} × {f.height_mm} mm. The preview shows the exported figure.</p></div></header>
    {!possible && <p className="notes" role="status">{!fitted ? <>There is no current fit. <button className="link" onClick={() => go("Fit")}>Fit the curves</button></> : <>There is no current kinetics result. <button className="link" onClick={() => go("Kinetics")}>Open kinetics</button></>}</p>}
    {error && <p className="notes bad" role="alert">{error}</p>}
    {preview && possible && <img className="paper" style={{width: `min(100%, ${f.width_mm / 25.4 * 96 * (f.width_mm > 120 ? 1.35 : 1.8)}px)`}} src={preview.image} alt="Preview of the figure"/>}
    {preview && possible && preview.notes.length > 0 && <><h2>Notes for the caption</h2><ul className="caption">{preview.notes.map(n => <li key={n}>{n}</li>)}</ul></>}
  </section><aside>
    <Select label="Plot" value={f.plot} options={[["curves", "Relaxation curves"], ["kinetics", a.kinetic_settings.model + " plot"], ["both", "Both, side by side"]]} onChange={v => setFigure({plot: v as "both"})}/>
    <Select label="Width" value={custom ? "custom" : width} options={[["84", "One column, 84 mm"], ["174", "Two columns, 174 mm"], ["custom", "Other size"]]} onChange={v => { setCustom(v === "custom"); if (v !== "custom") setFigure({width_mm: Number(v)}); }}/>
    <div className="two">{custom && <Field label="Width (mm)">{id => <NumberInput id={id} value={f.width_mm} min={50} max={400} onChange={v => v && setFigure({width_mm: v})}/>}</Field>}
      <Field label="Height (mm)">{id => <NumberInput id={id} value={f.height_mm} min={45} max={400} onChange={v => v && setFigure({height_mm: v})}/>}</Field></div>
    <Select label="Font" value={f.font} options={fonts.map(x => [x, x])} onChange={v => setFigure({font: v})}/>
    <div className="two"><Select label="File format" value={format} options={[["pdf", "PDF"], ["svg", "SVG"], ["png", "PNG"], ["tiff", "TIFF"]]} onChange={setFormat}/>
      {(format === "png" || format === "tiff") && <Select label="Resolution" value={dpi} options={[["300", "300 dpi"], ["600", "600 dpi"], ["1200", "1200 dpi"]]} onChange={setDpi}/>}</div>
    <button className="primary" disabled={!possible || busy || Boolean(error)} onClick={save}>{busy ? "Exporting…" : "Export figure"}</button>
    {curves && <details open><summary>Relaxation curves</summary>
      <Select label="Modulus" value={f.modulus} options={[["normalized", "Normalized to the first value"], ["absolute", "Absolute (MPa)"]]} onChange={v => setFigure({modulus: v as "absolute"})}/>
      <Select label="Time unit" value={f.time_unit} options={[["s", "s"], ["min", "min"], ["h", "h"]]} onChange={v => setFigure({time_unit: v})}/>
      <Check label="Log time" checked={f.log_time} onChange={v => setFigure({log_time: v})}/><Check label="Log modulus" checked={f.log_modulus} onChange={v => setFigure({log_modulus: v})}/><Check label="Show the fits" checked={f.show_fit} onChange={v => setFigure({show_fit: v})}/>
      {Axes("curve_axes")}{Looks("curves", ordered(a).map(c => c.id))}</details>}
    {kinetic && <details open={!curves}><summary>{a.kinetic_settings.model} plot</summary>
      {a.kinetic_settings.model === "Arrhenius" && <Check label="Write Ea in the legend" checked={f.show_ea} onChange={v => setFigure({show_ea: v})}/>}{Axes("kinetic_axes")}{Looks("series", seriesOf(a))}</details>}
    <details><summary>Text, lines and legend</summary>
      <Select label="Legend" value={f.legend} options={[["best", "Where it fits best"], ["upper right", "Upper right"], ["upper left", "Upper left"], ["lower left", "Lower left"], ["lower right", "Lower right"], ["below", "Below the plot"], ["none", "No legend"]]} onChange={v => setFigure({legend: v})}/>
      <div className="two">{number("Titles (pt)", "label_size", 4, 30)}{number("Numbers (pt)", "tick_size", 4, 30)}{number("Legend (pt)", "legend_size", 4, 16)}{number("Lines (pt)", "line_width", .1, 8)}{number("Markers (pt)", "marker_size", 1, 20)}</div>
      <Check label="Open markers" checked={f.open_markers} onChange={v => setFigure({open_markers: v})}/>{f.plot === "both" && <Check label="Panel letters" checked={f.letters} onChange={v => setFigure({letters: v})}/>}
      {format !== "tiff" && <Check label="Transparent background" checked={f.transparent} onChange={v => setFigure({transparent: v})}/>}
      <button onClick={() => { setCustom(false); setFigure(null); }}>Reset the look</button></details>
  </aside></main>;
}
