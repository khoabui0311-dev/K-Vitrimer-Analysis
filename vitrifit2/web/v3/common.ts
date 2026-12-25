/** What every method shares: the open document, sheets, colours and numbers. Pure functions, no React and no request. */
export type Source = {name: string; base64: string};
/** `kind` names the method. `analysis` belongs to that method; the rest is the same for all. */
export type Doc<A = any, F extends Style = any> = {kind: string; sources: Record<string, Source>; analysis: A; figure: Partial<F>};
export type Sheet = {sheet: string | null; cells: string[][]; notes: string[]};
/** A source file as the service read it. */
export type ReadFile = {name: string; sha256: string; sheets: Sheet[]};

const stable = (v: unknown): string => JSON.stringify(v, (_, x) => x && typeof x === "object" && !Array.isArray(x)
  ? Object.fromEntries(Object.keys(x).sort().map(k => [k, x[k]])) : x);
export const same = (a: unknown, b: unknown) => stable(a) === stable(b);

/** A result is current while the request it was made from equals the one that the settings on screen give now. */
export type State = "none" | "current" | "stale";

// ------------------------------------------------------------------ look
/** Cold to hot. The same temperature has the same colour in every series, and the marker tells the series. */
const RAMP = [[15, 92, 99], [63, 143, 123], [184, 134, 11], [180, 80, 27]];
export const SERIES_COLORS = ["#0f5c63", "#b4501b", "#5556a8", "#8a6a00", "#ae3c74", "#408345"];
export const MARKERS = ["circle", "square", "diamond", "triangle", "cross"];
const hex = (rgb: number[]) => "#" + rgb.map(v => Math.round(v).toString(16).padStart(2, "0")).join("");
/** Colour from cold (0) to hot (1). */
export function ramp(at: number) {
  const x = at * (RAMP.length - 1), i = Math.min(Math.floor(x), RAMP.length - 2);
  return hex(RAMP[i].map((v, k) => v + (RAMP[i + 1][k] - v) * (x - i)));
}
export type Look = {color: string; marker: string; label: string; visible: boolean};
export type AxisText = {title: string; min: number | null; max: number | null};
/** The look that every method offers, as Style in vitrifit3/figures.py. */
export type Style = {width_mm: number; height_mm: number; font: string; label_size: number; tick_size: number; legend_size: number; line_width: number;
  marker_size: number; open_markers: boolean; legend: string; letters: boolean; transparent: boolean};
export function baseStyle(set: Partial<Style>, fonts: string[], panels = 1): Style {
  const font = ["Arial", "Helvetica", "Liberation Sans", "DejaVu Sans"].find(x => fonts.includes(x)) ?? fonts[0];
  const own = {width_mm: panels > 1 ? 174 : 84, height_mm: 70, label_size: 8, tick_size: 7, legend_size: 6.5, line_width: 1.2, marker_size: 3,
    open_markers: true, legend: "best", letters: true, transparent: false};
  return {...own, ...Object.fromEntries(Object.keys(own).filter(k => k in set).map(k => [k, set[k as keyof Style]])), font: set.font && fonts.includes(set.font) ? set.font : font};
}
export const axisText = (title: string, set?: Partial<AxisText>): AxisText => ({title, min: null, max: null, ...set});
export const fmt = (n?: number | null, digits = 4) => n == null || !Number.isFinite(n) ? "—"
  : Math.abs(n) >= 1e7 || n !== 0 && Math.abs(n) < 1e-3 ? n.toExponential(digits - 1) : (+n.toPrecision(digits)).toLocaleString("en-US", {maximumFractionDigits: 12});
