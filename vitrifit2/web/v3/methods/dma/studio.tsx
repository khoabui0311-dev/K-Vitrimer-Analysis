/** What the two methods of the DMA & Tensile Studio share: reading columns, following the settings with a new analysis, windows on the plot, means. */
import "./style.css";
import {useEffect, useRef, useState, type ReactNode} from "react";
import type {Shape} from "plotly.js";
import {columnLetter, suggestLayout, type HeaderLayout} from "../../../src/workbookModel.ts";
import {readColumns, readSample} from "../../../src/importProposals.ts";
import {fmt, type Doc, type ReadFile, type Sheet} from "../../common.ts";
import {light, postJson} from "../../files.ts";
import {ColumnPick} from "../../columns.tsx";
import {Field, NumberInput} from "../../ui.tsx";
import {parseRows, showRows} from "../../trim.tsx";

// ------------------------------------------------------------------ reading a file
export type Found = {at: number; name: string; unit: string};
/** Names and units of the columns, as the file states them. */
export function columnsOf(cells: string[][]): {layout: HeaderLayout; columns: Found[]} {
  let layout = suggestLayout(cells);
  // A title or a comment above the names fills one cell. It names no column.
  const filled = (row: number | null) => row === null ? 0 : (cells[row] ?? []).filter(c => c.trim()).length;
  if (filled(layout.namesRow) === 1 && filled(layout.unitsRow) > 1) layout = {...layout, namesRow: layout.unitsRow, unitsRow: null};
  return {layout, columns: readColumns(cells, layout).map((c, at) => ({at, name: c.name.trim(), unit: c.unit}))};
}
/** The first column whose name fits. A unit that this quantity does not have is left open, so the researcher chooses it. */
export function find(columns: Found[], name: RegExp, units: string[], taken: Found[] = []): Found | null {
  const c = columns.find(c => name.test(c.name) && !taken.some(t => t.at === c.at));
  return c ? {...c, unit: units.includes(c.unit) ? c.unit : ""} : null;
}
/** The material: what the file names, or the file name without the number of the specimen at its end. */
export function materialOf(stem: string, cells: string[][], layout: HeaderLayout): string {
  return (readSample(stem, cells, layout).value || stem.replace(/[\s_\-–.]*(?:#|no\.?\s*)?\d{1,2}$/i, "") || stem).slice(0, 80);
}
export const newId = (() => { let n = 0; return () => "s" + Date.now().toString(36) + (++n).toString(36) + Math.random().toString(36).slice(2, 6); })();
export const rowsOf = (file: ReadFile, sheet: Sheet, layout: HeaderLayout) => ({source: file.sha256, sheet: sheet.sheet, first_row: layout.dataRow + 1,
  last_row: layout.endRow ?? sheet.cells.length, decimal_comma: Boolean(layout.decimalComma)});

/** A column that may be missing. */
export function OptionalColumn({what, none, column, unit, units, cells, firstRow, of, onChange}: {what: string; none: string; column: number | null; unit: string; units: string[];
  cells: string[][]; firstRow: number; of: string; onChange: (column: number | null, unit: string) => void}) {
  if (column === null) return <select aria-label={`${what} column of ${of}`} value="" onChange={e => onChange(Number(e.target.value), "")}><option value="">{none}</option>
    {(cells[firstRow - 2] ?? cells[0] ?? []).map((_, i) => <option key={i} value={i}>{columnLetter(i)} {cells.slice(Math.max(0, firstRow - 3), firstRow - 1).map(r => r[i]?.trim()).filter(Boolean).join(" · ")}</option>)}</select>;
  return <>{units.length ? <ColumnPick what={what} of={of} cells={cells} firstRow={firstRow} column={column} unit={unit} units={units} onColumn={(c, u) => onChange(c, u)} onUnit={u => onChange(column, u)}/>
    : <select aria-label={`${what} column of ${of}`} value={column} onChange={e => onChange(Number(e.target.value), "")}>{(cells[0] ?? []).map((_, i) => <option key={i} value={i}>{columnLetter(i)} {cells.slice(Math.max(0, firstRow - 3), firstRow - 1).map(r => r[i]?.trim()).filter(Boolean).join(" · ")}</option>)}</select>}
    <button className="link" aria-label={`Do not use the ${what} column of ${of}`} onClick={() => onChange(null, "")}>Do not use</button></>;
}
/** Rows that are left out, as text. The source file keeps them. */
export function LeftOut({rows, first, last, onChange}: {rows: number[]; first: number; last: number; onChange: (rows: number[]) => void}) {
  const shown = showRows(rows), [text, setText] = useState(shown), found = parseRows(text), bad = !found || found.some(r => r < first || r > last);
  useEffect(() => setText(shown), [shown]);
  return <Field label="Rows left out" hint={bad ? <span className="bad">Use file rows {first} to {last}, such as 12, 20-25.</span> : "Row numbers of the file, such as 12, 20-25. The file keeps them."}>{id =>
    <input id={id} value={text} aria-invalid={bad} onChange={e => setText(e.target.value)} onKeyDown={e => { if (e.key === "Enter") e.currentTarget.blur(); }}
      onBlur={() => { if (!bad && showRows(found!) !== shown) onChange(found!); }}/>}</Field>;
}

// ------------------------------------------------------------------ the analysis follows the settings
/** One sample or specimen: `request` is what its result depends on, `body` what the service needs to calculate it. */
export type Task = {id: string; current: boolean; request: unknown; body: () => object};
export type Problem = {key: string; text: string; rows: {reason: string; rows: number[]}[]};
/** Analyses everything that has no current result, one after the other. A setting that is refused is tried again when it changes. */
export function useAnalyses(kind: string, tasks: Task[], store: (id: string, result: any) => void) {
  const [problems, setProblems] = useState<Record<string, Problem>>({}), [busy, setBusy] = useState(false);
  const live = useRef({tasks, store}), last = useRef(new Map<string, string>()), running = useRef(false), gone = useRef(false);
  live.current = {tasks, store};
  const next = () => live.current.tasks.find(t => !t.current && last.current.get(t.id) !== JSON.stringify(t.request));
  useEffect(() => { gone.current = false; return () => { gone.current = true; }; }, []);
  useEffect(() => {
    if (running.current || !next()) return;
    running.current = true; setBusy(true);
    const work = async () => {
      for (let t = next(); t && !gone.current; t = next()) {
        const {id} = t, key = JSON.stringify(t.request), body = t.body();
        last.current.set(id, key);
        try {
          const r = await postJson(kind + "/analyze", body);
          live.current.store(id, r);
          setProblems(({[id]: _, ...rest}) => rest);
        } catch (e: any) {
          const rows = await postJson<{found: Problem["rows"]}>(kind + "/unusable", body).then(r => r.found, () => []);
          setProblems(p => ({...p, [id]: {key, text: e.message, rows}}));
        }
      }
      running.current = false;
      if (!gone.current) setBusy(false);
    };
    const timer = setTimeout(work, 150);
    return () => { if (gone.current) clearTimeout(timer); };
  });
  const problem = (t: Task) => !t.current && problems[t.id]?.key === JSON.stringify(t.request) ? problems[t.id] : null;
  return {busy, problem, retry: (id: string) => { last.current.delete(id); setProblems(({[id]: _, ...rest}) => rest); }};
}
export function ProblemText({p, leaveOut, retry}: {p: Problem; leaveOut: (rows: number[]) => void; retry: () => void}) {
  const rows = p.rows.flatMap(r => r.rows), many = (n: number) => `${n} row${n === 1 ? "" : "s"}`;
  return <div className="doubt" role="alert">{rows.length ? <>{p.rows.map(r => <small key={r.reason} className="doubt">{many(r.rows.length)} {r.reason}: {showRows(r.rows).slice(0, 80)}{showRows(r.rows).length > 80 ? "…" : ""}</small>)}
    <button onClick={() => leaveOut(rows)}>Leave out {rows.length === 1 ? "this row" : `these ${many(rows.length)}`}</button></>
    : <><small className="doubt">{p.text}</small><button className="link" onClick={retry}>Try again</button></>}</div>;
}

/** Means of the materials for the settings on screen. Null while they are not asked for or not there yet. */
export function useSummary<T>(doc: Doc, on: boolean): T | null {
  const [found, setFound] = useState<T | null>(null);
  useEffect(() => {
    if (!on) { setFound(null); return; }
    const control = new AbortController(), timer = setTimeout(() => postJson<T>(doc.kind + "/summary", {analysis: light(doc).analysis}, control.signal).then(setFound, e => { if (e.name !== "AbortError") setFound(null); }), 200);
    return () => { clearTimeout(timer); control.abort(); };
  }, [doc.analysis, on]);
  return found;
}

// ------------------------------------------------------------------ windows on the plot
export type Window = {name: string; low: number | null; high: number | null; color: string; set: (side: "low" | "high", v: number) => void};
/** Lines that can be dragged, and which boundary each one is. */
export function windowShapes(windows: Window[]) {
  const shapes: Partial<Shape>[] = [], move: (((v: number) => void) | null)[] = [];
  for (const w of windows) {
    if (w.low !== null && w.high !== null && w.low < w.high) {
      shapes.push({type: "rect", xref: "x", yref: "paper", x0: w.low, x1: w.high, y0: 0, y1: 1, fillcolor: w.color, opacity: .1, line: {width: 0}, layer: "below", editable: false} as Partial<Shape>);
      move.push(null);
    }
    for (const side of ["low", "high"] as const) if (w[side] !== null) {
      shapes.push({type: "line", xref: "x", yref: "paper", x0: w[side]!, x1: w[side]!, y0: 0, y1: 1, line: {color: w.color, width: 2, dash: "dash"},
        ...(side === "low" ? {label: {text: w.name, textposition: "end", textangle: 0, xanchor: "left", yanchor: "top", font: {size: 12, color: w.color}}} : {})} as Partial<Shape>);
      move.push(v => w.set(side, v));
    }
  }
  return {shapes, move};
}
/** From and to, typed. Both are needed before the window is used. */
export function Range({label, low, high, onChange}: {label: ReactNode; low: number | null; high: number | null; onChange: (side: "low" | "high", v: number | null) => void}) {
  return <fieldset><legend>{label}</legend><div className="two"><Field label="From">{id => <NumberInput id={id} value={low} onChange={v => onChange("low", v)}/>}</Field>
    <Field label="To">{id => <NumberInput id={id} value={high} onChange={v => onChange("high", v)}/>}</Field></div></fieldset>;
}

// ------------------------------------------------------------------ results
export type Item = {quantity: string; label: string; value?: number | null; unit: string; valid: boolean; reason?: string | null; warnings?: string[]; [more: string]: any};
export type Mean = {material: string; label: string; quantity: string; unit: string; valid: boolean; reason: string | null; mean: number | null; sd: number | null; n: number | null;
  samples: string[]; skipped: string[]; parameters?: string; not_pooled?: {name: string; reason: string}[]; warnings?: string[]};
const SCALE: Record<string, [string, number]> = {"Pa": ["MPa", 1e6], "J/m³": ["MJ/m³", 1e6]};
/** The unit that people read, and the factor to it. `ratio` is the unit for numbers without one. */
export const shownUnit = (unit: string, ratio = ""): [string, number] => SCALE[unit] ?? (unit === "1" ? ratio === "%" ? ["%", .01] : ["", 1] : [unit, 1]);
export const shown = (value: number | null | undefined, unit: string, ratio = "") => fmt(value == null ? value : value / shownUnit(unit, ratio)[1]);
export const heading = (label: string, unit: string, ratio = "") => label + (shownUnit(unit, ratio)[0] ? ` (${shownUnit(unit, ratio)[0]})` : "");

export function Means({means, ratio = "", things}: {means: Mean[]; ratio?: string; things: string}) {
  const materials = [...new Set(means.map(m => m.material))];
  if (!means.length) return <p className="notes" role="status">Name the material of the {things} in Data to see means.</p>;
  return <>{materials.map(name => <div className="scroll" key={name}><table><caption className="sr">Means of {name}</caption>
    <thead><tr><th>{name}</th><th className="n">Mean</th><th className="n">SD</th><th className="n">n</th><th>From</th></tr></thead>
    <tbody>{means.filter(m => m.material === name).map((m, i) => <tr key={m.label + i}><td>{heading(m.label, m.unit, ratio)}{m.parameters && <small>{m.parameters}</small>}</td>
      <td className="n">{shown(m.mean, m.unit, ratio)}</td><td className="n">{shown(m.sd, m.unit, ratio)}</td><td className="n">{m.n ?? 0}</td>
      <td>{m.samples.join(", ") || "—"}{!m.valid && m.reason && <small className="doubt">{m.reason}</small>}{m.skipped.length > 0 && <small>Without a value: {m.skipped.join(", ")}</small>}
        {(m.not_pooled ?? []).length > 0 && <small>Not averaged together, other settings: {m.not_pooled!.map(x => x.name).join(", ")}</small>}
        {(m.warnings ?? []).map(w => <small key={w} className="doubt">{w}</small>)}</td></tr>)}</tbody></table></div>)}</>;
}
