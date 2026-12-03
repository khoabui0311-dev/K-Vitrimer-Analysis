// CL-43: map user-entered wavenumbers (cm^-1) to measured FTIR point indices.
//
// Pure helper for the band / anchor inputs of the FTIR workspace. It only READS the
// measured axis: no reordering, interpolation or resampling, and it does not change
// any analytical definition. Its output is the existing file-order row window
// [first, last] that the backend band analysis already validates.
//
// Rules (shared with the Python oracle tests/test_cl43_ftir_wavenumber_selection.py):
// * Axis: >= 2 finite, positive, strictly monotonic values (ascending or descending
//   file order). Repeated or non-monotonic values are refused, as in analyze_band.
// * The two bounds may be given in either order; the lower is "low", the higher "high".
// * Each bound selects the NEAREST measured point. Distances are compared exactly in
//   decimal (the shortest round-trip text of each number), never in binary floats.
// * Exact midpoint: the point INSIDE the requested range wins ("tie_inward").
// * A bound beyond the axis end is refused, unless it lies within half of the end
//   step ("end_half_step"); nothing is clamped silently.
// * Fewer than opts.minPoints selected points is refused (2 for anchors, 3 for a band).

export type How = "exact" | "nearest" | "tie_inward" | "end_half_step";
export type BoundResult = { requested: string; row: number; wavenumber: number; how: How };
export type Selection = {
  ok: true;
  rows: [number, number];          // file-order indices, rows[0] < rows[1]
  points: number;
  orientation: "ascending" | "descending";
  low: BoundResult;                // lower requested wavenumber
  high: BoundResult;               // higher requested wavenumber
};
export type RefusalCode =
  | "invalid_option" | "axis_too_short" | "axis_too_long" | "axis_not_finite" | "axis_not_positive"
  | "axis_repeated_value" | "axis_not_monotonic" | "input_missing" | "input_not_a_number"
  | "zero_width_range" | "out_of_range" | "too_few_points";
export type Refusal = { ok: false; code: RefusalCode; message: string; bound?: "low" | "high"; row?: number };

export const MAX_POINTS = 200_000;
const MAX_TEXT = 40;
const MAX_EXPONENT = 30;
const DECIMAL = /^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?$/;

// Exact decimal m * 10^e.
type Dec = { m: bigint; e: number };

function parseDecimal(text: string): Dec | null {
  if (text.length > MAX_TEXT || !DECIMAL.test(text)) return null;
  const [mant, expPart] = text.toLowerCase().split("e");
  let exp = expPart === undefined ? 0 : Number(expPart);
  const neg = mant.startsWith("-");
  const body = mant.replace(/^[+-]/, "");
  const [ip, fp = ""] = body.split(".");
  exp -= fp.length;
  if (!Number.isSafeInteger(exp) || Math.abs(exp) > MAX_EXPONENT + MAX_TEXT) return null;
  const digits = (ip + fp).replace(/^0+(?=\d)/, "");
  const m = BigInt(digits || "0");
  return { m: neg ? -m : m, e: exp };
}

// Shortest round-trip decimal of a binary64 value (what the JSON file held when the
// source text had <= 17 significant digits).
function fromNumber(x: number): Dec {
  const d = parseDecimal(String(x));
  if (d === null) throw new Error("unreachable: finite number without decimal text");
  return d;
}

function align(a: Dec, b: Dec): [bigint, bigint] {
  const e = Math.min(a.e, b.e);
  return [a.m * 10n ** BigInt(a.e - e), b.m * 10n ** BigInt(b.e - e)];
}
function cmp(a: Dec, b: Dec): number {
  const [x, y] = align(a, b);
  return x < y ? -1 : x > y ? 1 : 0;
}
function sub(a: Dec, b: Dec): Dec {
  const [x, y] = align(a, b);
  return { m: x - y, e: Math.min(a.e, b.e) };
}

function refuse(code: RefusalCode, message: string, extra: Partial<Refusal> = {}): Refusal {
  return { ok: false, code, message, ...extra };
}

function readInput(value: unknown, bound: "low" | "high" | null): Dec | Refusal {
  const where = bound ? ` (${bound} bound)` : "";
  if (typeof value === "number") {
    if (!Number.isFinite(value)) return refuse("input_not_a_number", `Wavenumber${where} is not finite.`);
    return fromNumber(value);
  }
  if (typeof value !== "string" || value.trim() === "") return refuse("input_missing", `Enter a wavenumber${where} in cm⁻¹.`);
  const d = parseDecimal(value.trim());
  if (d === null) {
    return refuse("input_not_a_number",
      `“${value.trim().slice(0, MAX_TEXT)}” is not a plain decimal number${where}; use a dot as decimal mark (e.g. 1715.5).`);
  }
  return d;
}

export function selectWavenumberWindow(
  axis: readonly number[], a: string | number, b: string | number, opts: { minPoints: number },
): Selection | Refusal {
  if (!opts || !Number.isInteger(opts.minPoints) || opts.minPoints < 1) {
    return refuse("invalid_option", "minPoints must be a positive integer (2 for anchors, 3 for a band).");
  }
  if (!Array.isArray(axis) || axis.length < 2) return refuse("axis_too_short", "The spectrum needs at least 2 points.");
  if (axis.length > MAX_POINTS) return refuse("axis_too_long", `The spectrum has more than ${MAX_POINTS} points.`);
  const n = axis.length;
  const xs: Dec[] = [];
  for (let i = 0; i < n; i++) {
    const v = axis[i];
    if (typeof v !== "number" || !Number.isFinite(v)) return refuse("axis_not_finite", `Axis value at row ${i} is not a finite number.`, { row: i });
    if (!(v > 0)) return refuse("axis_not_positive", `Axis value at row ${i} is not a positive wavenumber.`, { row: i });
    xs.push(fromNumber(v));
  }
  const first = cmp(xs[1], xs[0]);
  if (first === 0) return refuse("axis_repeated_value", "Axis value repeats at row 1; repeated wavenumbers are not accepted.", { row: 1 });
  const ascending = first > 0;
  for (let i = 1; i < n; i++) {
    const c = cmp(xs[i], xs[i - 1]);
    if (c === 0) return refuse("axis_repeated_value", `Axis value repeats at row ${i}; repeated wavenumbers are not accepted.`, { row: i });
    if ((c > 0) !== ascending) return refuse("axis_not_monotonic", `Axis changes direction at row ${i}; the spectrum must be strictly monotonic.`, { row: i });
  }

  const ra = readInput(a, null);
  if ("ok" in ra) return ra;
  const rb = readInput(b, null);
  if ("ok" in rb) return rb;
  const order = cmp(ra, rb);
  if (order === 0) return refuse("zero_width_range", "The two wavenumbers are equal; enter a range.");
  const [lowDec, highDec] = order < 0 ? [ra, rb] : [rb, ra];
  const [lowText, highText] = order < 0 ? [String(a).trim(), String(b).trim()] : [String(b).trim(), String(a).trim()];

  // Ascending view of the axis without copying or reordering the data.
  const at = (k: number) => xs[ascending ? k : n - 1 - k];
  const rowOf = (k: number) => (ascending ? k : n - 1 - k);

  const locate = (w: Dec, bound: "low" | "high"): { k: number; how: How } | Refusal => {
    const lo = at(0), hi = at(n - 1);
    if (cmp(w, lo) < 0 || cmp(w, hi) > 0) {
      const below = cmp(w, lo) < 0;
      const step = below ? sub(at(1), lo) : sub(hi, at(n - 2));
      const dist = below ? sub(lo, w) : sub(w, hi);
      // dist <= step / 2  <=>  2 * dist <= step
      if (cmp({ m: dist.m * 2n, e: dist.e }, step) <= 0) return { k: below ? 0 : n - 1, how: "end_half_step" };
      return refuse("out_of_range",
        `${bound === "low" ? "Lower" : "Upper"} wavenumber is outside the measured range ` +
        `${axis[rowOf(0)]}–${axis[rowOf(n - 1)]} cm⁻¹ (nearest end ${String(axis[rowOf(below ? 0 : n - 1)])}).`, { bound });
    }
    let l = 0, r = n - 1;                    // invariant: at(l) <= w <= at(r)
    while (r - l > 1) {
      const mid = (l + r) >> 1;
      if (cmp(at(mid), w) <= 0) l = mid; else r = mid;
    }
    if (cmp(at(l), w) === 0) return { k: l, how: "exact" };
    if (cmp(at(r), w) === 0) return { k: r, how: "exact" };
    const c = cmp(sub(w, at(l)), sub(at(r), w));
    if (c < 0) return { k: l, how: "nearest" };
    if (c > 0) return { k: r, how: "nearest" };
    return { k: bound === "low" ? r : l, how: "tie_inward" };
  };

  const pl = locate(lowDec, "low");
  if ("ok" in pl) return pl;
  const ph = locate(highDec, "high");
  if ("ok" in ph) return ph;
  const points = ph.k - pl.k + 1;
  if (points < opts.minPoints) {
    return refuse("too_few_points",
      `The range selects ${points} measured point${points === 1 ? "" : "s"}; at least ${opts.minPoints} are needed. Widen the range.`);
  }
  const rl = rowOf(pl.k), rh = rowOf(ph.k);
  return {
    ok: true,
    rows: [Math.min(rl, rh), Math.max(rl, rh)],
    points,
    orientation: ascending ? "ascending" : "descending",
    low: { requested: lowText, row: rl, wavenumber: axis[rl], how: pl.how },
    high: { requested: highText, row: rh, wavenumber: axis[rh], how: ph.how },
  };
}
