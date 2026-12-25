/** Removing points on a plot: rows as text, the choice of what a drag does, the rows inside a box, and undo. Shared by the methods. */
import {useEffect, useRef, useState} from "react";

/** Row numbers such as "5, 8-12". Null when the text is something else. */
export function parseRows(text: string): number[] | null {
  const out = new Set<number>();
  for (const part of text.split(/[,;\s]+/).filter(Boolean)) {
    const m = /^(\d+)(?:[-–](\d+))?$/.exec(part);
    if (!m) return null;
    const a = Number(m[1]), b = Number(m[2] ?? m[1]);
    if (b < a || b - a > 100_000) return null;
    for (let i = a; i <= b; i++) out.add(i);
  }
  return [...out].sort((a, b) => a - b);
}
export function showRows(rows: number[]): string {
  const out: string[] = [];
  for (let i = 0; i < rows.length;) { let j = i; while (rows[j + 1] === rows[j] + 1) j++; out.push(j > i ? `${rows[i]}-${rows[j]}` : String(rows[i])); i = j + 1; }
  return out.join(", ");
}

export type Drag = "zoom" | "remove" | "back";
/** New removed rows of every data set that a box changes: of the selected one, or of all shown when none is selected. `traces` tells what each trace of the plot holds. */
export function boxRows(points: {curve: number; point: number}[], traces: {id: string; rows: number[]}[], shown: {id: string; excluded_rows: number[]}[], selected: string, drag: Drag) {
  const rows: Record<string, Set<number>> = {}, out: Record<string, {excluded_rows: number[]}> = {};
  for (const {curve, point} of points) { const hit = traces[curve], row = hit?.rows[point]; if (row !== undefined && (!selected || hit.id === selected)) (rows[hit.id] ??= new Set()).add(row); }
  for (const s of shown) if (rows[s.id]) {
    const excluded_rows = drag === "remove" ? [...new Set([...s.excluded_rows, ...rows[s.id]])].sort((x, y) => x - y) : s.excluded_rows.filter(r => !rows[s.id].has(r));
    if (excluded_rows.length !== s.excluded_rows.length) out[s.id] = {excluded_rows};
  }
  return out;
}

/** Undo and redo of snapshots, with Ctrl+Z, Ctrl+Y and Ctrl+Shift+Z outside text fields. Call `remember` before a change. */
export function useHistory<T>(now: () => T, restore: (snapshot: T) => void) {
  const [past, setPast] = useState<T[]>([]), [future, setFuture] = useState<T[]>([]);
  const step = (from: T[], setFrom: typeof setPast, setTo: typeof setPast) => {
    if (!from.length) return;
    const here = now(), to = from[from.length - 1];
    setFrom(from.slice(0, -1)); setTo(t => [...t, here]); restore(to);
  };
  const undo = () => step(past, setPast, setFuture), redo = () => step(future, setFuture, setPast), keys = useRef({undo, redo});
  keys.current = {undo, redo};
  useEffect(() => { const k = (e: KeyboardEvent) => {
    const key = e.key.toLowerCase();
    if (!(e.ctrlKey || e.metaKey) || key !== "z" && key !== "y" || (e.target as HTMLElement).matches?.("input:not([type=checkbox]), textarea, select")) return;
    e.preventDefault(); if (key === "y" || e.shiftKey) keys.current.redo(); else keys.current.undo();
  }; window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, []);
  return {undo, redo, canUndo: past.length > 0, canRedo: future.length > 0, remember: () => { const here = now(); setPast(p => [...p.slice(-99), here]); setFuture([]); }};
}

/** `one` and `all` name the data in the hint, such as "the selected curve" and "the curves shown". `many` is how many data sets a box reaches; the buttons then say so. */
export function TrimTools({drag, setDrag, history, one, all, selected, noBack, many = 1}: {drag: Drag; setDrag: (d: Drag) => void; history: {undo: () => void; redo: () => void; canUndo: boolean; canRedo: boolean};
  one: string; all: string; selected: boolean; noBack?: boolean; many?: number}) {
  return <div className="toolbar tools"><div className="choice" role="group" aria-label="Dragging on the plot">{([["zoom", "Zoom"], ["remove", many > 1 ? `Remove from all ${many}` : "Remove points"], ["back", many > 1 ? `Take back in all ${many}` : "Take points back"]] as const).map(([v, t]) =>
    <button key={v} aria-pressed={drag === v} disabled={v === "back" && noBack} onClick={() => setDrag(v)}>{t}</button>)}</div>
    <button disabled={!history.canUndo} onClick={history.undo}>Undo</button><button disabled={!history.canRedo} onClick={history.redo}>Redo</button>
    <small>{drag === "zoom" ? "Drag to zoom, double-click to see everything." : `Drag a box over the points to ${drag === "remove" ? "remove them from" : "take them back into"} ${selected ? one : all}. The source file keeps every point.`}</small></div>;
}
