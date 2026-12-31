/** What DSC and TGA share: curves over temperature, analyses on them and their results. Pure functions, no React and no request.
 *
 * `conditions` and `requestOf` mirror vitrifit3/thermal.py: a result is current while its own request equals the one on screen. */
import {fmt, same, type State} from "../common.ts";

export type Span = [number, number];
export type Column = {at: number; unit: string};
export type Pick = {source: string; sheet: string | null; first_row: number; last_row: number; decimal_comma: boolean; columns: Record<string, Column>};
export type CurveBase = {id: string; name: string; pick: Pick; evidence: string[]; doubts: string[]; confirmed: boolean};
export type TaskBase = {id: string; curve: string; method: string; region: Span; a: Span | null; b: Span | null; c?: Span | null; windows?: Span[]; passes?: Span[];
  excluded_rows?: number[]; picked_row?: number | null};
export type Series = {name: string; x: number[]; y: number[]; unit: string; rows: number[]; role: "signal" | "marker" | "baseline" | "reference"};
export type Metric = {name: string; value: number; unit: string};
export type Report = {method: string; metrics: Metric[]; series: Series[]; definition: string;
  sensitivity?: {windows: ({window_c: number; status: string} & Record<string, number | string>)[]}};
export type Result = {request: unknown; report: Report; warnings: string[]; omitted: number[]; digest: string; engine: unknown};
export type Scan = {first: number; last: number; direction: string; label?: string; start?: number; repeats?: number[]};
export type View = {request: unknown; first_row: number; t: (number | null)[]; curves: {name: string; unit: string; y: (number | null)[]}[];
  scans: Scan[]; passes: Scan[]; gases?: {gas: string; first: number; last: number}[]};
export type Analysis<C extends CurveBase = CurveBase, T extends TaskBase = TaskBase> = {curves: C[]; tasks: T[]; results: Record<string, Result>; views: Record<string, View>};

let counter = 0;
export const newId = (kind: string) => kind + Date.now().toString(36) + (++counter).toString(36) + Math.random().toString(36).slice(2, 6);

const NO_CONDITION = ["id", "name", "evidence", "doubts", "confirmed", "rate", "rate_unit"];
const without = (o: object, keys: string[]) => Object.fromEntries(Object.entries(o).filter(([k]) => !keys.includes(k)));
export const conditions = (c: CurveBase) => without(c, NO_CONDITION);
export const requestOf = (c: CurveBase, t: TaskBase) => ({curve: conditions(c), task: without(t, ["id", "curve"])});
/** Whether the measured curve can be read. The conditions of an analysis and the confirmation are asked for later. */
export const readable = (c: CurveBase) => { const all = Object.values(c.pick.columns); return all.every(v => v.unit) && new Set(all.map(v => v.at)).size === all.length; };
export const viewOf = (a: Analysis, c?: CurveBase): View | undefined => c && a.views[c.id] && same(a.views[c.id].request, conditions(c)) ? a.views[c.id] : undefined;
export function stateOf(a: Analysis, t: TaskBase): State {
  const r = a.results[t.id], c = a.curves.find(c => c.id === t.curve);
  return !r || !c ? "none" : same(r.request, requestOf(c, t)) ? "current" : "stale";
}
/** Curves in this order, each with its analyses. */
export const tasksOf = (a: Analysis, c: CurveBase) => a.tasks.filter(t => t.curve === c.id);
export function removeCurve<A extends Analysis>(a: A, id: string): A {
  const gone = new Set(a.tasks.filter(t => t.curve === id).map(t => t.id));
  return {...a, curves: a.curves.filter(c => c.id !== id), tasks: a.tasks.filter(t => t.curve !== id),
    results: Object.fromEntries(Object.entries(a.results).filter(([k]) => !gone.has(k))), views: without(a.views, [id])} as A;
}

// ------------------------------------------------------------------ rows and temperatures
export const longest = (scans: Scan[]) => scans.reduce<Scan | undefined>((best, s) => !best || s.last - s.first > best.last - best.first ? s : best, undefined);
/** The scan that holds an interval, or the whole curve. */
export const scanOf = (v: View, span: Span): Scan => v.scans.find(s => s.first <= span[0] && s.last >= span[1]) ?? {first: v.first_row, last: v.first_row + v.t.length - 1, direction: ""};
/** The rows of a scan to begin with: without the turn at its start, where the oven settles, and without empty rows at its end. */
export function spanOf(v: View, s: Scan): Span {
  let a = s.start ?? s.first, b = s.last;
  const early = (s.repeats ?? []).filter(r => r > a && r < a + (b - a) * .02), y = v.curves[0].y;
  if (early.length) a = early[early.length - 1];
  while (b > a + 4 && (y[b - v.first_row] === null || v.t[b - v.first_row] === null)) b--;
  return [a, b];
}
export const temperatureAt = (v: View, row: number) => v.t[row - v.first_row] ?? null;
/** The row of a scan whose temperature is nearest. */
export function rowNear(v: View, scan: Scan, temperature: number): number {
  let best = scan.first, distance = Infinity;
  for (let r = scan.first; r <= scan.last; r++) {
    const t = v.t[r - v.first_row];
    if (t !== null && Math.abs(t - temperature) < distance) { best = r; distance = Math.abs(t - temperature); }
  }
  return best;
}
/** Scans worth offering: the longest one and those that hold at least a twentieth of its rows. The rest are turns and jitter. */
export function offered(v: View): Scan[] {
  const most = longest(v.scans);
  return most ? v.scans.filter(s => (s.last - s.first) * 20 >= most.last - most.first && s.last - s.first >= 3) : [];
}
export const scanName = (v: View, s: Scan) => `${s.label ?? (s.direction === "cooling" ? "Cooling" : s.direction === "heating" ? "Heating" : "Curve")}, ${fmt(temperatureAt(v, s.first))} to ${fmt(temperatureAt(v, s.last))} °C`;
/** The same intervals on another curve, by temperature. Null when it has no scan in this direction. */
export function moved<T extends TaskBase>(t: T, from: View, to: View): Partial<T> | null {
  const own = scanOf(from, t.region), other = longest(offered(to).filter(s => s.direction === own.direction && (!own.label || s.label === own.label)))
    ?? longest(offered(to).filter(s => s.direction === own.direction));
  if (!other) return null;
  const whole = same(spanOf(from, own), t.region);
  const span = (s?: Span | null): Span | null => s ? [rowNear(to, other, temperatureAt(from, s[0]) ?? 0), rowNear(to, other, temperatureAt(from, s[1]) ?? 0)] : null;
  const a = span(t.a), b = span(t.b), c = span(t.c), region = whole ? spanOf(to, other) : span(t.region)!;
  const all = [region, a, b, c].filter((s): s is Span => Boolean(s));
  return {region: [Math.min(...all.map(s => s[0])), Math.max(...all.map(s => s[1]))], a, b, ...("c" in t ? {c} : {}),
    ...(t.windows ? {windows: t.windows.map(w => span(w)!)} : {}), ...(t.excluded_rows ? {excluded_rows: []} : {}), ...("picked_row" in t ? {picked_row: null} : {})} as Partial<T>;
}
/** First intervals to look at, as 2.1 proposes them: the first fifth, the last fifth or the middle. */
export function proposed(span: Span) {
  const [a, b] = span, n = Math.max(3, Math.floor((b - a) * .2)), middle = a + Math.floor((b - a) / 2) - Math.floor(n / 2);
  return {start: [a, a + n] as Span, end: [b - n, b] as Span, middle: [middle, middle + n] as Span};
}
export const metricOf = (r: Result | undefined, start: string) => r?.report.metrics.find(m => m.name.startsWith(start));
/** Long names do not fit inside a plot of one column, so their legend begins below it. */
export const legendFor = (labels: string[], values: boolean) => labels.length > 5 || Math.max(0, ...labels.map(l => l.length)) + (values ? 14 : 0) > 34 ? "below" : "best";
export const valueText = (m: Metric) => `${fmt(m.value, 5)} ${m.unit}`;
