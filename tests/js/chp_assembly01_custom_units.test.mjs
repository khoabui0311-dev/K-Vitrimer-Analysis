// CHP-ASSEMBLY-01: generic numeric columns may carry any explicit unit. A unit outside the known groups
// plots in that exact unit only, never shares an axis with a different unit and is never converted.
// Run: node --experimental-strip-types --test tests/js/chp_assembly01_custom_units.test.mjs   (Node 22)
import test from "node:test";
import assert from "node:assert/strict";
import {fileURLToPath, pathToFileURL} from "node:url";
import {dirname, join} from "node:path";

const SRC = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "vitrifit2", "web", "src");
const ax = await import(pathToFileURL(join(SRC, "axisControls.ts")).href);
const ds = (vars) => [{id: "d", label: "D", sourceRows: [1, 2, 3],
  variables: vars.map(([id, unit, values]) => ({id, name: id, unit, values}))}];
const data = ds([["t", "s", [0, 1, 2]], ["a", "mV", [1, 2, 3]], ["b", "counts", [4, 5, 6]], ["c", "mV/s", [7, 8, 9]],
  ["E", "MPa", [1, 2, 3]], ["k", "kmol/m^3", [1, 2, 3]]]);

test("custom units plot on their own axis in their own unit", () => {
  const view = ax.buildPlot(ax.initialPlotSettings("t", ["a"], ["b"]), data);
  assert.deepEqual(view.errors, []);
  assert.equal(view.data.length, 2);
  assert.deepEqual(view.data[0].y, [1, 2, 3]);
  assert.match(view.axes.yaxis.title.text, /mV/);
  assert.match(view.axes.yaxis2.title.text, /counts/);
});

test("two different custom units are refused on one axis", () => {
  const view = ax.buildPlot(ax.initialPlotSettings("t", ["a", "c"]), data);
  assert.ok(view.errors.length > 0);
  assert.equal(view.data.length, 0);
});

test("a custom unit never shares an axis with a known dimension", () => {
  assert.ok(ax.buildPlot(ax.initialPlotSettings("t", ["E", "k"]), data).errors.length > 0);
});

test("a custom unit offers no conversion choices and cannot be converted", () => {
  assert.deepEqual(ax.unitChoices("counts"), ["counts"]);
  assert.throws(() => ax.unitFactor("mV", "counts"), /Incompatible/);
  const s = ax.initialPlotSettings("t", ["a"]);
  s.y1.unit = "V";
  assert.ok(ax.buildPlot(s, data).errors.length > 0);
});

test("a misspelled known-dimension display unit is still refused", () => {
  const s = ax.initialPlotSettings("t", ["E"]);
  s.y1.unit = "mpa";
  assert.ok(ax.buildPlot(s, data).errors.some(e => /Incompatible display unit/.test(e)));
});
