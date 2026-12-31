/** The figure step that every method shares: preview, size, text, export. A method adds its plot choice and its own settings. */
import {useEffect, useMemo, useState, type ReactNode} from "react";
import {MARKERS, type AxisText, type Look, type Style} from "./common.ts";
import {download, light, post, postJson} from "./files.ts";
import {Check, Field, NumberInput, Select, TextInput} from "./ui.tsx";
import type {Step} from "./method.ts";

/** Titles and limits of the axes stored at `figure[name]`. */
export function Axes({step, name, value}: {step: Step; name: string; value: {x: AxisText; y: AxisText}}) {
  const own = step.doc.figure[name], set = (side: "x" | "y", patch: Partial<AxisText>) => step.setFigure({[name]: {...own, [side]: {...own?.[side], ...patch}}});
  return <>{(["x", "y"] as const).map(side => { const s = value[side]; return <fieldset key={side}><legend>{side.toUpperCase()} axis</legend>
    <Field label="Title">{id => <TextInput id={id} value={s.title} onChange={v => set(side, {title: v})}/>}</Field>
    <div className="two"><Field label="From">{id => <NumberInput id={id} placeholder="auto" value={s.min} onChange={v => set(side, {min: v})}/>}</Field>
      <Field label="To">{id => <NumberInput id={id} placeholder="auto" value={s.max} onChange={v => set(side, {max: v})}/>}</Field></div></fieldset>; })}</>;
}
/** Colour, marker, name and visibility of each trace, stored at `figure[name][id]`. */
export function Looks({step, name, ids, value}: {step: Step; name: string; ids: string[]; value: Record<string, Partial<Look>>}) {
  const own = step.doc.figure[name], set = (id: string, patch: Partial<Look>) => step.setFigure({[name]: {...own, [id]: {...own?.[id], ...patch}}});
  return <ul className="looks">{ids.map(id => { const l = value[id] as Look; return <li key={id}>
    <input type="checkbox" aria-label={`Show ${l.label}`} checked={l.visible} onChange={e => set(id, {visible: e.target.checked})}/>
    <input type="color" aria-label={`Colour of ${l.label}`} value={l.color} onChange={e => set(id, {color: e.target.value})}/>
    <select aria-label={`Marker of ${l.label}`} value={l.marker} onChange={e => set(id, {marker: e.target.value})}>{MARKERS.map(m => <option key={m}>{m}</option>)}</select>
    <TextInput aria-label={`Name of ${l.label}`} value={l.label} onChange={v => v.trim() && set(id, {label: v})}/></li>; })}</ul>;
}

type Answer = {body: object; image?: string; notes?: string[]; error?: string};
/** `settings` is the complete figure model of the service. `missing` says what has to be done before there is something to draw.
 * `sources` names the source files that the figure itself reads, for a plot of the measured data. */
export function FigureFrame({step, settings: f, missing, title, panels = 1, sources, plot, children}: {step: Step; settings: Style; missing: ReactNode; title: string;
  panels?: number; sources?: string[]; plot?: ReactNode; children?: ReactNode}) {
  const {doc, setFigure, fonts, name} = step, possible = !missing, [answer, setAnswer] = useState<Answer | null>(null), [failed, setFailed] = useState("");
  const [format, setFormat] = useState("pdf"), [dpi, setDpi] = useState("600"), [busy, setBusy] = useState(false);
  const files = sources && [...new Set(sources)].sort().join();
  const body = useMemo(() => ({...light(doc), figure: f, ...(files === undefined ? {} : {sources: Object.fromEntries(files.split(",").filter(k => doc.sources[k]).map(k => [k, doc.sources[k]]))})}), [doc, f, files]);
  // The preview belongs to the request it answers. Only what the preview shows can be exported.
  const settled = possible && answer?.body === body, error = failed || (settled ? answer!.error ?? "" : ""), preview = possible && answer?.image ? answer : null;
  useEffect(() => {
    setFailed("");
    if (!possible) { setAnswer(null); return; }
    const control = new AbortController(), timer = setTimeout(() => postJson<{image: string; notes: string[]}>(`${doc.kind}/figure/preview`, body, control.signal)
      .then(p => { if (!control.signal.aborted) setAnswer({body, ...p}); }, e => { if (e.name !== "AbortError" && !control.signal.aborted) setAnswer({body, error: e.message}); }), 250);
    return () => { clearTimeout(timer); control.abort(); };
  }, [body, possible]);
  const save = async () => {
    if (!settled || error) return;
    setBusy(true); setFailed("");
    try { download(await (await post(`${doc.kind}/figure`, {...body, format, dpi: Number(dpi)})).blob(), `${name.replace(/\.vitrifit$/, "")} ${title}.${format}`); }
    catch (e: any) { setFailed(e.message); } finally { setBusy(false); }
  };
  const width = f.width_mm === 84 || f.width_mm === 174 ? String(f.width_mm) : "custom", [custom, setCustom] = useState(width === "custom");
  const number = (label: string, key: "label_size" | "tick_size" | "legend_size" | "line_width" | "marker_size", min: number, max: number) =>
    <Field label={label}>{id => <NumberInput id={id} value={f[key]} min={min} max={max} onChange={v => v !== null && setFigure({[key]: v})}/>}</Field>;
  return <main className="split"><section>
    <header className="title"><div><h1>Export a figure</h1><p>{f.width_mm} × {f.height_mm} mm. The preview shows the exported figure.</p></div></header>
    {missing && <p className="notes" role="status">{missing}</p>}
    {error && <p className="notes bad" role="alert">{error}</p>}
    {possible && !settled && <p className="notes" role="status">{preview ? "The preview is being updated. The figure below is the one before your last change." : "The preview is being drawn."}</p>}
    {preview && <img className={settled ? "paper" : "paper pending"} aria-busy={!settled} style={{width: `min(100%, ${f.width_mm / 25.4 * 96 * (f.width_mm > 120 ? 1.35 : 1.8)}px, max(280px, calc((100vh - 200px) * ${f.width_mm / f.height_mm})))`}} src={preview.image} alt="Preview of the figure"/>}
    {preview && settled && preview.notes!.length > 0 && <><h2>Notes for the caption</h2><ul className="caption">{preview.notes!.map(n => <li key={n}>{n}</li>)}</ul></>}
  </section><aside>
    {plot}
    <Select label="Width" value={custom ? "custom" : width} options={[["84", "One column, 84 mm"], ["174", "Two columns, 174 mm"], ["custom", "Other size"]]} onChange={v => { setCustom(v === "custom"); if (v !== "custom") setFigure({width_mm: Number(v)}); }}/>
    <div className="two">{custom && <Field label="Width (mm)">{id => <NumberInput id={id} value={f.width_mm} min={50} max={400} onChange={v => v && setFigure({width_mm: v})}/>}</Field>}
      <Field label="Height (mm)">{id => <NumberInput id={id} value={f.height_mm} min={45} max={400} onChange={v => v && setFigure({height_mm: v})}/>}</Field></div>
    <Select label="Font" value={f.font} options={fonts.map(x => [x, x])} onChange={v => setFigure({font: v})}/>
    <div className="two"><Select label="File format" value={format} options={[["pdf", "PDF"], ["svg", "SVG"], ["png", "PNG"], ["tiff", "TIFF"]]} onChange={setFormat}/>
      {(format === "png" || format === "tiff") && <Select label="Resolution" value={dpi} options={[["300", "300 dpi"], ["600", "600 dpi"], ["1200", "1200 dpi"]]} onChange={setDpi}/>}</div>
    <button className="primary" disabled={!settled || busy || Boolean(answer?.error)} onClick={save}>{busy ? "Exporting…" : possible && !settled ? "Updating the preview…" : "Export figure"}</button>
    {children}
    <details><summary>Text, lines and legend</summary>
      <Select label="Legend" value={f.legend} options={[["best", "Where it fits best"], ["upper right", "Upper right"], ["upper left", "Upper left"], ["lower left", "Lower left"], ["lower right", "Lower right"], ["below", "Below the plot"], ["none", "No legend"]]} onChange={v => setFigure({legend: v})}/>
      <div className="two">{number("Titles (pt)", "label_size", 4, 30)}{number("Numbers (pt)", "tick_size", 4, 30)}{number("Legend (pt)", "legend_size", 4, 16)}{number("Lines (pt)", "line_width", .1, 8)}{number("Markers (pt)", "marker_size", 1, 20)}</div>
      <Check label="Open markers" checked={f.open_markers} onChange={v => setFigure({open_markers: v})}/>{panels > 1 && <Check label="Panel letters" checked={f.letters} onChange={v => setFigure({letters: v})}/>}
      {format !== "tiff" && <Check label="Transparent background" checked={f.transparent} onChange={v => setFigure({transparent: v})}/>}
      <button onClick={() => { setCustom(false); setFigure(null); }}>Reset the look</button></details>
  </aside></main>;
}
