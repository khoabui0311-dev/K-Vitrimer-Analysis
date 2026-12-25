/** An IR analysis and what follows from it. Pure functions, no React and no request.
 *
 * `traceRequest` and `bandRequest` mirror spectra.py and bands.py in vitrifit3/methods/ftir: a result is current while its own request
 * equals the one that the settings on screen give now. */
import {COLORS, type Band as Band2, type Change, type Measured, type Pair} from "../../../src/ftirBands.ts";
import {axisText, baseStyle, ramp, same, type AxisText, type Doc, type Look, type State, type Style} from "../../common.ts";

export type Band = {name: string; anchors: Pair; band: Pair};
export type Pick = {source: string; sheet: string | null; first_row: number; last_row: number; x_column: number; y_column: number;
  x_unit: string; signal: string; decimal_comma: boolean};
export type Spectrum = {id: string; name: string; pick: Pick; evidence: string; doubts: string[]; confirmed: boolean};
export type Settings = {convert: string; bands: Band[]; range: Pair; polarity: string; reference: number | null; tolerance: string; compare_to: string | null};
export type Trace = {request: unknown; x: (number | null)[]; y: (number | null)[]; signal: string; title: string; unit: string; x_unit: string; missing: number};
export type Line = {name: string; x: number[]; y: number[]; unit: string; role: string; rows: number[]};
export type Result = {request: {bands: Omit<Band, "name">[]}; first_row: number; points: number; series: Line[]; warnings: string[]; definition: string;
  construction: Measured; digest: string};
export type Analysis = {spectra: Spectrum[]; settings: Settings; traces: Record<string, Trace>; results: Record<string, Result>};
export type {Change, Pair};

export const X_UNITS = ["cm⁻¹", "m⁻¹", "µm"], MAX_BANDS = 12;
export const SIGNALS: Record<string, string> = {absorbance: "Absorbance", transmittance_percent: "Transmittance (%)", transmittance_fraction: "Transmittance (0 to 1)", arbitrary: "Arbitrary (a.u.)"};
export const newAnalysis = (): Analysis => ({spectra: [], traces: {}, results: {},
  settings: {convert: "", bands: [], range: ["", ""], polarity: "", reference: null, tolerance: "1e-9", compare_to: null}});

/** A conversion applies only to spectra recorded in the other form. Arbitrary intensity is never converted. */
export function conversion(p: Pick, wanted: string) {
  const recorded = p.signal === "transmittance_fraction" ? "transmittance_percent" : p.signal;
  return wanted && recorded !== "arbitrary" && recorded !== wanted ? wanted : "";
}
export const traceRequest = (p: Pick, s: Settings) => ({pick: p, convert: conversion(p, s.convert)});
export const bandRequest = (p: Pick, s: Settings) => ({...traceRequest(p, s), bands: s.bands.map(({anchors, band}) => ({anchors, band})),
  range: s.range.every(v => v.trim()) ? s.range : null, polarity: p.signal === "arbitrary" ? s.polarity : "", reference: s.reference, tolerance: s.tolerance});
export function traceOf(a: Analysis, s: Spectrum): Trace | null {
  const t = a.traces[s.id];
  return t && s.confirmed && same(t.request, traceRequest(s.pick, a.settings)) ? t : null;
}
export function resultState(a: Analysis, s: Spectrum): State {
  const r = a.results[s.id];
  return !r ? "none" : s.confirmed && same(r.request, bandRequest(s.pick, a.settings)) ? "current" : "stale";
}
export const baseOf = (a: Analysis) => a.spectra.find(s => s.id === a.settings.compare_to) ?? a.spectra[0];
/** The spectra that share one graph: those with the position and the signal of the first one. The others are named, not drawn on a false scale. */
export function drawable(a: Analysis) {
  const ready = a.spectra.flatMap(s => { const t = traceOf(a, s); return t ? [{s, t}] : []; }), first = ready[0]?.t;
  const fits = (t: Trace) => t.x_unit === first.x_unit && t.unit === first.unit;
  return {shown: ready.filter(r => fits(r.t)), other: ready.filter(r => !fits(r.t)).map(r => r.s)};
}
export const bandName = (s: Settings, i: number) => `B${i + 1}${s.bands[i]?.name ? " " + s.bands[i].name : ""}`;
/** A clicked point only proposes the limits. The position is always that of the largest corrected value, so the click is not kept. */
export const plainBand = (b: Band2): Band => ({name: b.name, anchors: b.anchors, band: b.band});

/** What still has to be entered before the spectrum can be confirmed. */
export function missing(s: Spectrum): string[] {
  const out = [];
  if (s.pick.x_column === s.pick.y_column) out.push("two different columns");
  if (!s.pick.x_unit) out.push("position unit");
  if (!s.pick.signal) out.push("signal");
  if (!s.name.trim()) out.push("name");
  return out;
}
export function summary(a: Analysis) {
  const n = `${a.spectra.length} spectr${a.spectra.length === 1 ? "um" : "a"}`, s = a.spectra.find(x => resultState(a, x) === "current");
  return s ? `${n}, bands at ${a.results[s.id].construction.bands.map(b => +b.peak_wavenumber_cm_inv.float!.toFixed(1)).join(", ")} cm⁻¹` : n;
}

// ------------------------------------------------------------------ look
export type FigureSettings = Style & {offset: number; reverse: boolean; show_bands: boolean; normalize: string; axes: {x: AxisText; y: AxisText}; spectra: Record<string, Partial<Look>>};
export type Ftir = Doc<Analysis, FigureSettings>;
/** Up to eight spectra have the colours of 2.1, more follow their order from cold to hot. */
export function looks(doc: Ftir): Record<string, Look> {
  const all = doc.analysis.spectra;
  return Object.fromEntries(all.map((s, i) => [s.id, {color: all.length > COLORS.length ? ramp(i / (all.length - 1)) : COLORS[i], marker: "circle", label: s.name, visible: true, ...doc.figure.spectra?.[s.id]}]));
}
/** Every setting of the figure. The document stores only what the researcher changed. */
export function figureSettings(doc: Ftir, fonts: string[]): FigureSettings {
  const f = doc.figure, a = doc.analysis, first = drawable(a).shown[0]?.t, um = first?.x_unit === "µm", offset = f.offset ?? 0;
  // Ratios and normalization need a reference band that is still there.
  const ref = a.settings.reference, normalize = ref ? f.normalize ?? "" : "";
  const title = (first?.title ?? "Absorbance") + (normalize ? ` / B${ref} ${normalize}` : "") + (offset ? ", offset for clarity" : "");
  return {...baseStyle(f, fonts), offset, reverse: f.reverse ?? !um, show_bands: f.show_bands ?? false, normalize,
    axes: {x: axisText(um ? "Wavelength" : "Wavenumber", f.axes?.x), y: axisText(title, f.axes?.y)}, spectra: looks(doc)};
}
