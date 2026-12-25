import {useEffect, useId, useRef, useState, type ReactNode} from "react";
// @ts-ignore: the smaller Plotly bundle with scatter plots only has no types of its own.
import Plotly from "plotly.js/dist/plotly-basic";
import type {Data, Layout} from "plotly.js";
import {cellNumber} from "../src/workbookModel.ts";

export function Field({label, hint, children}: {label: string; hint?: ReactNode; children: (id: string) => ReactNode}) {
  const id = useId();
  return <div className="field"><label htmlFor={id}>{label}</label>{children(id)}{hint && <small>{hint}</small>}</div>;
}
export function Select({label, value, options, onChange, hint, disabled}: {label: string; value: string; options: [string, string][];
  onChange: (v: string) => void; hint?: ReactNode; disabled?: boolean}) {
  return <Field label={label} hint={hint}>{id => <select id={id} value={value} disabled={disabled} onChange={e => onChange(e.target.value)}>
    {options.map(([v, text]) => <option key={v} value={v}>{text}</option>)}</select>}</Field>;
}
/** Text that is used when the person leaves the field or presses Enter. */
export function TextInput({value, onChange, ...rest}: {value: string; onChange: (v: string) => void; id?: string; "aria-label"?: string; className?: string; placeholder?: string}) {
  const [text, setText] = useState(value);
  useEffect(() => setText(value), [value]);
  const done = () => { if (text !== value) onChange(text); };
  return <input {...rest} type="text" value={text} onChange={e => setText(e.target.value)} onBlur={done} onKeyDown={e => { if (e.key === "Enter") done(); }}/>;
}
/** A number or nothing. Text that is no number stays visible, is marked and is not used. */
export function NumberInput({value, onChange, min, max, ...rest}: {value: number | null; onChange: (v: number | null) => void; min?: number; max?: number;
  id?: string; "aria-label"?: string; className?: string; placeholder?: string}) {
  const shown = value === null ? "" : String(value), [text, setText] = useState(shown), error = useId();
  useEffect(() => setText(shown), [shown]);
  const n = text.trim() === "" ? null : cellNumber(text), bad = text.trim() !== "" && (n === null || min !== undefined && n < min || max !== undefined && n > max);
  const done = () => { if (!bad && n !== value) onChange(n); };
  return <><input {...rest} type="text" inputMode="decimal" value={text} aria-invalid={bad} aria-describedby={bad ? error : undefined}
    onChange={e => setText(e.target.value)} onBlur={done} onKeyDown={e => { if (e.key === "Enter") done(); }}/>
    {bad && <small id={error} className="bad">{n === null ? "Not a number" : `Use ${min ?? "…"} to ${max ?? "…"}`}</small>}</>;
}
export const Check = ({label, checked, onChange, disabled}: {label: ReactNode; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean}) =>
  <label className="check"><input type="checkbox" checked={checked} disabled={disabled} onChange={e => onChange(e.target.checked)}/>{label}</label>;
export const Chip = ({kind, children}: {kind: "good" | "warn" | "plain"; children: ReactNode}) => <span className={"chip " + kind}>{children}</span>;

/** Plotly chart. `onShape` reports a dragged boundary line  `onPoint` a clicked point, and `onSelect` the points inside a box (with `dragmode: "select"`). */
export function Chart({data, layout, label, low, onShape, onPoint, onSelect}: {data: Data[]; layout: Partial<Layout>; label: string; low?: boolean;
  onShape?: (index: number, x: number) => void; onPoint?: (curve: number, point: number) => void; onSelect?: (points: {curve: number; point: number}[]) => void}) {
  const box = useRef<HTMLDivElement>(null), on = useRef({onShape, onPoint, onSelect});
  on.current = {onShape, onPoint, onSelect};
  useEffect(() => {
    const el = box.current as any;
    const axis = {gridcolor: "#e3e9e7", linecolor: "#aebab6", zeroline: false, ticks: "outside", tickcolor: "#aebab6", automargin: true};
    Plotly.react(el, data, {font: {family: "inherit", size: 14, color: "#51605d"}, margin: {l: 70, r: 16, t: 16, b: 56}, paper_bgcolor: "#fff", plot_bgcolor: "#fff",
      legend: {orientation: "h", y: 1.02, yanchor: "bottom", x: 0}, hovermode: "closest", dragmode: "zoom", ...layout,
      xaxis: {...axis, ...layout.xaxis}, yaxis: {...axis, ...layout.yaxis}},
      {responsive: true, displaylogo: false, edits: {shapePosition: true}, modeBarButtonsToRemove: ["select2d", "lasso2d", "toImage", "autoScale2d"]});
    if (el.dataset.ready) return;
    el.dataset.ready = "1";
    el.on("plotly_relayout", (e: Record<string, number>) => {
      const k = Object.keys(e).map(x => /^shapes\[(\d+)\]\.x0$/.exec(x)).find(Boolean);
      if (k) on.current.onShape?.(Number(k[1]), Number(e[k[0]]));
    });
    el.on("plotly_selected", (e: any) => {
      if (!e?.range) return;
      const hit = e.points.map((p: any) => ({curve: p.curveNumber, point: p.pointNumber}));
      // The box has done its work, so it goes away and no point stays faded.
      setTimeout(() => { if (el.isConnected) Plotly.update(el, {selectedpoints: [null]}, {selections: []}); on.current.onSelect?.(hit); });
    });
    el.on("plotly_click", (e: any) => { const p = e.points?.[0]; if (p) on.current.onPoint?.(p.curveNumber, p.pointNumber); });
  }, [data, layout]);
  useEffect(() => { const el = box.current!; return () => { Plotly.purge(el); delete el.dataset.ready; }; }, []);
  return <div className={low ? "chart low" : "chart"} ref={box} role="img" aria-label={label}/>;
}
