// CL-66: interactive FTIR band selection on the plot (display and input only).
//
// A drag on the spectrum gives two wavenumbers. They are mapped with the existing CL-43 rules
// (selectWavenumberWindow: nearest measured point, midpoint ties inward), and the numeric
// fields are then set to the SNAPPED measured wavenumbers, so plot and fields always describe
// the same measured rows. Nothing here changes the analysis: the backend still receives the
// same file-order row windows as with manual entry.
import {selectWavenumberWindow} from "./ftirWavenumberSelection.ts";
import type {Selection,Refusal} from "./ftirWavenumberSelection.ts";

export type Snap = { ok: true; values: [string, string]; selection: Selection; notice: string } | Refusal;

/** Map two dragged plot X values (cm⁻¹, any order) to measured points.
 * A drag end beyond the measured range is moved to the end point, and this is DISCLOSED in
 * `notice`; manual entry keeps the stricter CL-43 refusal. */
export function snapDrag(axis: readonly number[], x0: number, x1: number, minPoints: number): Snap {
  if (!Number.isFinite(x0) || !Number.isFinite(x1)) return { ok: false, code: "input_not_a_number", message: "The drag did not give finite wavenumbers." };
  if (axis.length < 2) return { ok: false, code: "axis_too_short", message: "The spectrum needs at least 2 points." };
  const first = axis[0], last = axis[axis.length - 1];
  const lo = Math.min(first, last), hi = Math.max(first, last);
  let clamped = 0;
  const clamp = (x: number) => { if (x < lo) { clamped++; return lo; } if (x > hi) { clamped++; return hi; } return x; };
  const a = clamp(x0), b = clamp(x1);
  const selection = selectWavenumberWindow(axis, a, b, { minPoints });
  if (!selection.ok) {
    return selection.code === "zero_width_range" || selection.code === "too_few_points"
      ? { ...selection, message: `The dragged range is too narrow; drag across at least ${minPoints} measured points.` }
      : selection;
  }
  return {
    ok: true, selection,
    values: [String(selection.low.wavenumber), String(selection.high.wavenumber)],
    notice: clamped ? "The drag extended past the measured spectrum; that end was moved to the last measured point." : "",
  };
}

/** Exactly the backend's two-point baseline (ftir_band_analysis): the straight line through the
 * measured points at the two anchor rows. For display before analysis only. */
export function baselinePreview(axis: readonly number[], signal: readonly number[], anchors: Selection) {
  const [a, b] = anchors.rows;
  return { x0: axis[a], y0: signal[a], x1: axis[b], y1: signal[b], rows: [a, b] as [number, number] };
}

/** Do the anchor rows bracket the band rows (the backend refuses otherwise)? */
export function anchorsBracketBand(anchors: Selection, band: Selection) {
  return anchors.rows[0] <= band.rows[0] && band.rows[1] <= anchors.rows[1];
}

export type ShapeRole = { set: "target" | "reference"; part: "band" | "anchor-low" | "anchor-high" | "baseline" };
const COLORS = { target: { band: "rgba(183,121,36,0.16)", line: "#b77924" }, reference: { band: "rgba(134,83,168,0.14)", line: "#8653a8" } };

/** Plot shapes for one band set. `roles[i]` names what shapes[i] is, so a drag on the plot can be
 * mapped back to the right field. The baseline preview is drawn only before analysis. */
export function selectionShapes(set: "target" | "reference", band: Selection | Refusal, anchors: Selection | Refusal,
  axis: readonly number[], signal: readonly number[], showBaseline: boolean) {
  const shapes: any[] = [], roles: ShapeRole[] = [], c = COLORS[set];
  if (band.ok) {
    shapes.push({ type: "rect", xref: "x", yref: "paper", x0: band.low.wavenumber, x1: band.high.wavenumber, y0: 0, y1: 1,
      fillcolor: c.band, line: { width: 1, color: c.line }, layer: "below" });
    roles.push({ set, part: "band" });
  }
  if (anchors.ok) {
    for (const [part, w] of [["anchor-low", anchors.low.wavenumber], ["anchor-high", anchors.high.wavenumber]] as const) {
      shapes.push({ type: "line", xref: "x", yref: "paper", x0: w, x1: w, y0: 0, y1: 1, line: { width: 2, dash: "dash", color: c.line } });
      roles.push({ set, part });
    }
    if (showBaseline) {
      const p = baselinePreview(axis, signal, anchors);
      shapes.push({ type: "line", xref: "x", yref: "y", x0: p.x0, y0: p.y0, x1: p.x1, y1: p.y1, line: { width: 2, color: c.line } });
      roles.push({ set, part: "baseline" });
    }
  }
  return { shapes, roles };
}

/** Read a Plotly relayout event produced by dragging an editable shape.
 * Returns the moved shape index and its new x0/x1 (either may be missing). */
export function shapeEdits(event: Record<string, unknown>) {
  const out = new Map<number, { x0?: number; x1?: number }>();
  for (const [k, v] of Object.entries(event ?? {})) {
    const m = /^shapes\[(\d+)\]\.(x0|x1)$/.exec(k);
    if (m && typeof v === "number") {
      const i = Number(m[1]);
      out.set(i, { ...out.get(i), [m[2]]: v });
    }
  }
  return out;
}
