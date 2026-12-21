// CL-49: universal axis controls acceptance (prepares CX-67). Test/docs only.
// Run: node --experimental-strip-types --test tests/js/cl49_axis_contract.test.mjs   (Node 22)
// Contract: docs/v2/proposals/CL49_AXIS_CONTROLS_ACCEPTANCE.md
//
// A. Today: existing display helpers already keep display apart from science.
// B. Oracle: a pure axis model (validate -> layout -> display values), checked against
//    hand-written cases and mutants.
// C. Adapters: the same table against vitrifit2/web/src/axisControls.ts once CX-67 adds it.
import test from "node:test";
import assert from "node:assert/strict";
import {existsSync} from "node:fs";
import {fileURLToPath, pathToFileURL} from "node:url";
import {dirname, join} from "node:path";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const SRC = join(ROOT, "vitrifit2", "web", "src");
const load = (f) => import(pathToFileURL(join(SRC, f)).href);

// ------------------------------------------------------------------ shared synthetic data
// Variables a plot may offer. dimension decides which axis units are allowed; values keep source
// order and carry their physical source rows. Includes zero, negative and non-finite values.
const ROWS = [23, 24, 25, 26, 27, 28];
const VARS = {
  T: {label: "Temperature", dimension: "temperature", unit: "°C", values: [20, 40, 60, 80, 100, 120], rows: ROWS},
  t: {label: "Time", dimension: "time", unit: "s", values: [0, 60, 120, 180, 240, 300], rows: ROWS},
  Ep: {label: "E′", dimension: "modulus", unit: "Pa", values: [1.8e9, 1.2e9, 0, -5e6, NaN, 2e7], rows: ROWS},
  Epp: {label: "E″", dimension: "modulus", unit: "Pa", values: [9e7, 2e8, 4e8, 1e8, 3e7, Infinity], rows: ROWS},
  tan: {label: "tan δ", dimension: "dimensionless", unit: "1", values: [0.05, 0.17, 0.85, 0.3, 0.1, 0.06], rows: ROWS},
  wn: {label: "Wavenumber", dimension: "wavenumber", unit: "cm-1", values: [4000, 3000, 2000, 1720, 1000, 500], rows: ROWS},
  A: {label: "Absorbance", dimension: "dimensionless", unit: "1", values: [0.1, 0.12, -0.01, 0.43, 0.3, 0], rows: ROWS},
};
const UNITS = {  // display unit -> divide the canonical value by this factor
  modulus: {Pa: 1, kPa: 1e3, MPa: 1e6, GPa: 1e9},
  temperature: {"°C": 1}, time: {s: 1, min: 60}, dimensionless: {"1": 1}, wavenumber: {"cm-1": 1},
};
const axis = (o = {}) => ({scale: "linear", range: null, reversed: false, ...o});
const base = (o = {}) => ({x: {variable: "T", ...axis()}, y1: {variables: ["Ep", "Epp"], unit: "MPa", ...axis({scale: "log"})},
  y2: {variables: ["tan"], unit: "1", ...axis()}, ...o});

// ============================================================ B. oracle
export const ORACLE_RULES = {strictIncreasing: true, logPositive: true, log10Range: true, reverseManual: true,
  nullPlaceholders: true, dimensionCheck: true};

export function validateAxisSettings(s, vars) {
  const errors = [];
  const err = (axis, code) => errors.push({axis, code});
  const checkAxis = (name, a, ids) => {
    if (!["linear", "log"].includes(a.scale)) err(name, "unknown_scale");
    if (typeof a.reversed !== "boolean") err(name, "reversed_not_boolean");
    for (const id of ids) if (!(id in vars)) err(name, "unknown_variable");
    if (a.range !== null) {
      if (!Array.isArray(a.range) || a.range.length !== 2) err(name, "range_shape");
      else {
        const [lo, hi] = a.range;
        if (typeof lo !== "number" || typeof hi !== "number" || !Number.isFinite(lo) || !Number.isFinite(hi)) err(name, "range_not_finite");
        else {
          if (ORACLE_RULES.strictIncreasing && !(lo < hi)) err(name, "range_not_increasing");
          if (ORACLE_RULES.logPositive && a.scale === "log" && !(lo > 0)) err(name, "log_range_nonpositive");
        }
      }
    }
    const dims = new Set(ids.filter((id) => id in vars).map((id) => vars[id].dimension));
    if (ORACLE_RULES.dimensionCheck && dims.size > 1) err(name, "mixed_dimensions_on_axis");
    if (name !== "x" && dims.size === 1) {
      const dim = [...dims][0];
      if (!(a.unit in (UNITS[dim] ?? {}))) err(name, "unit_not_valid_for_variable");
    }
  };
  checkAxis("x", s.x, [s.x.variable]);
  if (!Array.isArray(s.y1.variables) || s.y1.variables.length === 0) err("y1", "no_variable");
  checkAxis("y1", s.y1, s.y1.variables ?? []);
  if (s.y2) {
    if (!Array.isArray(s.y2.variables) || s.y2.variables.length === 0) err("y2", "no_variable");
    checkAxis("y2", s.y2, s.y2.variables ?? []);
  }
  const ys = [...(s.y1.variables ?? []), ...(s.y2?.variables ?? [])];
  if (new Set(ys).size !== ys.length) err("y", "duplicate_y_variable");
  if (ys.includes(s.x.variable)) err("y", "same_variable_on_x_and_y");
  return errors.length ? {ok: false, errors} : {ok: true};
}

function layoutAxis(a) {
  const out = {type: a.scale};
  if (a.range === null) { out.autorange = a.reversed ? "reversed" : true; return out; }
  let [lo, hi] = a.range;
  if (a.scale === "log" && ORACLE_RULES.log10Range) { lo = Math.log10(lo); hi = Math.log10(hi); }
  out.autorange = false;
  out.range = a.reversed && ORACLE_RULES.reverseManual ? [hi, lo] : [lo, hi];
  return out;
}

export function axisLayout(s, vars) {
  const v = validateAxisSettings(s, vars);
  if (!v.ok) throw new Error("invalid axis settings: " + v.errors.map((e) => `${e.axis}:${e.code}`).join(","));
  const unitLabel = (a) => (a.unit && a.unit !== "1" ? ` (${a.unit})` : "");
  const title = (a, ids) => ids.map((id) => vars[id].label).join(", ") + unitLabel(a);
  const layout = {xaxis: {...layoutAxis(s.x), title: {text: title({unit: vars[s.x.variable].unit}, [s.x.variable])}},
    yaxis: {...layoutAxis(s.y1), title: {text: title(s.y1, s.y1.variables)}}};
  if (s.y2) layout.yaxis2 = {...layoutAxis(s.y2), title: {text: title(s.y2, s.y2.variables)}, overlaying: "y", side: "right"};
  return layout;
}

export function displayValues(values, a, unitFactor = 1) {
  const hidden = {nonfinite: 0, nonpositive_on_log: 0, underflow: 0};
  const y = values.map((v) => {
    if (typeof v !== "number" || !Number.isFinite(v)) { hidden.nonfinite++; return null; }
    const c = v / unitFactor;
    if (!Number.isFinite(c)) { hidden.nonfinite++; return null; }
    if (v !== 0 && c === 0) { hidden.underflow++; return null; }
    if (a.scale === "log" && c <= 0) { hidden.nonpositive_on_log++; return null; }
    return c;
  });
  if (!ORACLE_RULES.nullPlaceholders) return {y: y.filter((x) => x !== null), hidden};
  return {y, hidden};
}

// Hand-written cases: [name, settings, expected error codes or null]
const CASES = [
  ["valid dual axis log Y1", base(), null],
  ["independent scales: log X, linear Y1, log Y2", base({x: {variable: "t", ...axis({scale: "log"})}, y1: {variables: ["tan"], unit: "1", ...axis()}, y2: {variables: ["Ep"], unit: "MPa", ...axis({scale: "log"})}}), null],
  ["manual ranges on all three axes", base({x: {variable: "T", ...axis({range: [20, 150]})}, y1: {variables: ["Ep"], unit: "MPa", ...axis({scale: "log", range: [1, 3000]})}, y2: {variables: ["tan"], unit: "1", ...axis({range: [0, 1]})}}), null],
  ["range min == max", base({x: {variable: "T", ...axis({range: [50, 50]})}}), ["x:range_not_increasing"]],
  ["range min > max is never silently swapped", base({x: {variable: "T", ...axis({range: [150, 20]})}}), ["x:range_not_increasing"]],
  ["NaN in range", base({y2: {variables: ["tan"], unit: "1", ...axis({range: [0, NaN]})}}), ["y2:range_not_finite"]],
  ["Infinity in range", base({y2: {variables: ["tan"], unit: "1", ...axis({range: [0, Infinity]})}}), ["y2:range_not_finite"]],
  ["string in range", base({y2: {variables: ["tan"], unit: "1", ...axis({range: ["0", 1]})}}), ["y2:range_not_finite"]],
  ["one-sided range", base({x: {variable: "T", ...axis({range: [20]})}}), ["x:range_shape"]],
  ["log range with zero", base({y1: {variables: ["Ep"], unit: "MPa", ...axis({scale: "log", range: [0, 3000]})}}), ["y1:log_range_nonpositive"]],
  ["log range negative", base({y1: {variables: ["Ep"], unit: "MPa", ...axis({scale: "log", range: [-1, 3000]})}}), ["y1:log_range_nonpositive"]],
  ["unknown scale", base({x: {variable: "T", ...axis({scale: "symlog"})}}), ["x:unknown_scale"]],
  ["modulus with a temperature unit", base({y1: {variables: ["Ep"], unit: "°C", ...axis({scale: "log"})}}), ["y1:unit_not_valid_for_variable"]],
  ["misspelled unit", base({y1: {variables: ["Ep"], unit: "mpa", ...axis({scale: "log"})}}), ["y1:unit_not_valid_for_variable"]],
  ["modulus and tan δ on one axis", base({y1: {variables: ["Ep", "tan"], unit: "MPa", ...axis()}, y2: null}), ["y1:mixed_dimensions_on_axis"]],
  ["same variable on X and Y", base({x: {variable: "tan", ...axis()}}), ["y:same_variable_on_x_and_y"]],
  ["variable on Y1 and Y2", base({y2: {variables: ["Ep"], unit: "MPa", ...axis()}}), ["y:duplicate_y_variable"]],
  ["unknown variable", base({y1: {variables: ["Gp"], unit: "MPa", ...axis()}}), ["y1:unknown_variable"]],
  ["empty Y1", base({y1: {variables: [], unit: "MPa", ...axis()}}), ["y1:no_variable"]],
  ["reversed must be boolean", base({x: {variable: "wn", ...axis({reversed: "yes"})}, y1: {variables: ["A"], unit: "1", ...axis()}, y2: null}), ["x:reversed_not_boolean"]],
];

const codes = (r) => (r.ok ? null : r.errors.map((e) => `${e.axis}:${e.code}`).sort());

function runTable(impl) {
  for (const [name, s, expected] of CASES) {
    assert.deepEqual(codes(impl.validateAxisSettings(s, VARS)), expected && [...expected].sort(), name);
  }
}

function layoutChecks(impl) {
  // FTIR: wavenumber reversed by default, and it STAYS reversed under a manual range.
  const ftir = {x: {variable: "wn", ...axis({reversed: true})}, y1: {variables: ["A"], unit: "1", ...axis()}, y2: null};
  assert.equal(impl.axisLayout(ftir, VARS).xaxis.autorange, "reversed");
  const manual = {...ftir, x: {...ftir.x, range: [1600, 1800]}};
  assert.deepEqual(impl.axisLayout(manual, VARS).xaxis.range, [1800, 1600], "manual range keeps reversal");
  // Plotly log axes take log10 range units.
  const lg = impl.axisLayout(base({y1: {variables: ["Ep"], unit: "MPa", ...axis({scale: "log", range: [1, 1000]})}}), VARS);
  assert.deepEqual(lg.yaxis.range, [0, 3]);
  assert.equal(lg.yaxis.type, "log");
  // Independent axes and dual-axis wiring.
  const L = impl.axisLayout(base(), VARS);
  assert.equal(L.xaxis.type, "linear"); assert.equal(L.yaxis.type, "log"); assert.equal(L.yaxis2.type, "linear");
  assert.equal(L.yaxis2.overlaying, "y"); assert.equal(L.yaxis2.side, "right");
  assert.match(L.yaxis.title.text, /\(MPa\)/);                 // the label names the unit actually used
  // Invalid settings never produce a layout.
  assert.throws(() => impl.axisLayout(base({x: {variable: "T", ...axis({range: [150, 20]})}}), VARS));
}

function valueChecks(impl) {
  const log = impl.displayValues(VARS.Ep.values, axis({scale: "log"}), 1e6);
  assert.deepEqual(log.y, [1800, 1200, null, null, null, 20]);  // index-aligned with source rows
  assert.deepEqual(log.hidden, {nonfinite: 1, nonpositive_on_log: 2, underflow: 0});
  const lin = impl.displayValues(VARS.Ep.values, axis(), 1e6);
  assert.deepEqual(lin.y, [1800, 1200, 0, -5, null, 20]);      // zero and negatives plotted on linear
  assert.deepEqual(lin.hidden, {nonfinite: 1, nonpositive_on_log: 0, underflow: 0});
  const inf = impl.displayValues(VARS.Epp.values, axis(), 1e6);
  assert.equal(inf.y[5], null); assert.equal(inf.hidden.nonfinite, 1);
  const tiny = impl.displayValues([1e-320, 0], axis(), 1e9);
  assert.deepEqual(tiny.y, [null, 0]); assert.equal(tiny.hidden.underflow, 1);
  // Never altered: no abs(), no epsilon substitution, no clipping to the manual range.
  const clipped = impl.displayValues([5, 50, 500], axis({range: [10, 100]}), 1);
  assert.deepEqual(clipped.y, [5, 50, 500]);
}

function purityChecks(impl) {
  const s = base(); const frozen = structuredClone(s);
  const vars = structuredClone(VARS);
  impl.axisLayout(s, VARS); impl.displayValues(VARS.Ep.values, s.y1, 1e6);
  assert.deepEqual(s, frozen, "settings not mutated");
  assert.deepEqual(VARS.Ep.values.map(String), vars.Ep.values.map(String), "source values not mutated");
  assert.deepEqual(VARS.Ep.rows, vars.Ep.rows, "row references not mutated");
}

test("B1 oracle: validation table", () => runTable({validateAxisSettings}));
test("B2 oracle: Plotly layout (reversed FTIR, log10 ranges, dual axis)", () => layoutChecks({axisLayout}));
test("B3 oracle: zero/negative/non-finite values are hidden with counts, never altered", () => valueChecks({displayValues}));
test("B4 oracle: pure (no mutation of settings, values or rows)", () => purityChecks({axisLayout, displayValues}));

test("B5 oracle mutants are killed", () => {
  for (const rule of Object.keys(ORACLE_RULES)) {
    ORACLE_RULES[rule] = false;
    let killed = false;
    for (const f of [() => runTable({validateAxisSettings}), () => layoutChecks({axisLayout}), () => valueChecks({displayValues})]) {
      try { f(); } catch { killed = true; }
    }
    ORACLE_RULES[rule] = true;
    assert.ok(killed, `mutant ${rule} survived`);
  }
});

// ============================================================ A. today's helpers
test("A1 dmaFigure: log display hides non-positive values with a count; saved values untouched", async () => {
  const {modulusDisplay} = await load("dmaFigure.ts");
  const saved = [1.8e9, 0, -5e6, 2e7];
  const copy = [...saved];
  const r = modulusDisplay(saved, "MPa", "log");
  assert.deepEqual(r.y, [1800, null, null, 20]); assert.equal(r.hidden, 2);
  assert.deepEqual(modulusDisplay(saved, "MPa", "linear").y, [1800, 0, -5, 20]);
  assert.deepEqual(saved, copy);
});

test("A2 thermal binding: display state is not part of the analysis source key", async () => {
  const {sourceKey, saveBody} = await load("thermalBinding.ts");
  const cfg = {file_id: "f", columns: {temperature_c: "1", storage_modulus: "2", loss_modulus: "3"}, reversal_threshold_c: 5,
    modulus_unit: "MPa", heat_flow_unit: "", scan_rate_c_min: null};
  const withDisplay = {...cfg, axis: {y1: {scale: "linear"}}, figure_scale: "linear", x_axis: "row"};
  assert.equal(sourceKey(withDisplay), sourceKey(cfg), "axis/display fields must not affect the source key");
  const body = saveBody(cfg, true, {row_start: 0, row_end: 9, direction: "heating"}, null, null, "x");
  assert.ok(!JSON.stringify(body).match(/"(axis|scale|yscale|xscale|range|reversed)"/),
    "the analysis save body carries no display settings");
});

test("A3 FTIR band rows depend on wavenumber values, not on display direction", async () => {
  const {selectWavenumberWindow} = await load("ftirWavenumberSelection.ts");
  const desc = [1800, 1780, 1760, 1740, 1720, 1700, 1680, 1660, 1640];
  const asc = [...desc].reverse();
  const a = selectWavenumberWindow(desc, 1700, 1740, {minPoints: 3});
  const b = selectWavenumberWindow(asc, 1740, 1700, {minPoints: 3});        // bounds typed in either order
  assert.ok(a.ok && b.ok);
  assert.deepEqual([a.low.wavenumber, a.high.wavenumber], [b.low.wavenumber, b.high.wavenumber]);
  assert.equal(a.points, b.points);
  assert.deepEqual(a.rows, [3, 5]);                                         // file-order rows of the stored spectrum
});

// ============================================================ C. adapters
const ADAPTER = join(SRC, "axisControls.ts");
const skip = existsSync(ADAPTER) ? false : "CX-67 axisControls.ts not present yet";
const impl = async () => import(pathToFileURL(ADAPTER).href);
test("C1 production: validation table", {skip}, async () => runTable(await impl()));
test("C2 production: layout", {skip}, async () => layoutChecks(await impl()));
test("C3 production: display values", {skip}, async () => valueChecks(await impl()));
test("C4 production: purity", {skip}, async () => purityChecks(await impl()));
