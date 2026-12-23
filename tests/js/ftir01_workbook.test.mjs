import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {datasetFromGrid, suggestLayout} from "../../vitrifit2/web/src/workbookModel.ts";
import {emptyBand, ftirTransfer, resultCsv, resultRows, setPart, setPeak, settings, snapPair} from "../../vitrifit2/web/src/ftirBands.ts";

const text = new TextDecoder("latin1").decode(readFileSync(new URL("../../examples/workbook/ftir01/Instrument-export.csv", import.meta.url)));
const width = 2, grid = text.split("\n").map(l => [...l.split(";"), ""].slice(0, width));

test("an instrument export proposes its table, decimal comma and trailing block", () => {
  const layout = suggestLayout(grid);
  assert.deepEqual(layout, {namesRow: null, unitsRow: null, dataRow: 10, splitUnits: false, endRow: 1011, decimalComma: true});
  const d = datasetFromGrid(grid, layout, "S", "S");
  assert.equal(d.cells.length, 1001);
  assert.deepEqual(d.cells[0], ["1000.0000", "102.8016"]);
  assert.ok(d.columns.every(c => c.quantity === "" && c.unit === ""));      // nothing is assigned from the header
  assert.equal(grid[10][0], "1000,0000");                                   // the source grid is unchanged
});

test("other layouts keep their previous suggestion", () => {
  assert.deepEqual(suggestLayout([["XYDATA", "a.jws"], ["649,8934", "94,1"], ["651,8", "94,2"]]),
    {namesRow: 0, unitsRow: null, dataRow: 1, splitUnits: false, decimalComma: true});
  // Trailing gaps in a numeric table and a point decimal are not touched.
  assert.deepEqual(suggestLayout([["x", "y"], ["1.5", "2"], ["2.5", ""], ["3.5", "n/a"]]), {namesRow: 0, unitsRow: null, dataRow: 1, splitUnits: false});
  assert.deepEqual(suggestLayout([["x", "y"], ["1.5", "3"], ["2.5", "1,234"]]), {namesRow: 0, unitsRow: null, dataRow: 1, splitUnits: false});
});

const axis = [2000, 1990, 1980, 1970, null, 1960, 1950];
test("graph selections snap to observed wavenumbers", () => {
  assert.deepEqual(snapPair(axis, 1988, 1961, 3), ["1960", "1990"]);
  assert.throws(() => snapPair(axis, 1981, 1979, 3), /too narrow/);
  const b = setPart(emptyBand(), "band", ["1960", "1980"]);
  assert.deepEqual(b.anchors, ["1960", "1980"]);
  assert.deepEqual(setPart({...b, anchors: ["1950", "1970"]}, "band", ["1960", "1990"]).anchors, ["1950", "1990"]);
  const p = setPeak(axis, emptyBand(), 1971);
  assert.equal(p.peak, "1970"); assert.deepEqual(p.band, ["1950", "1990"]);
  assert.deepEqual(setPeak(axis, b, 1971).band, b.band);
});

test("settings are complete and explicit", () => {
  const columns = {wave: "x", signal: "y"}, b = {name: " A ", band: ["1", "2"], anchors: ["0.5", "3"]};
  assert.deepEqual(settings(columns, [b], {tolerance: "1e-9", range: ["", ""], normalize: "height"}),
    {method: "spectrum", columns, tolerance: "1e-9", bands: [{anchors: ["0.5", "3"], band: ["1", "2"], name: "A"}]});
  assert.throws(() => settings(columns, [emptyBand()], {tolerance: "0"}), /Band 1/);
  assert.throws(() => settings(columns, [b], {tolerance: "0", range: ["1", ""]}), /both ends/);
});

const cell = v => ({exact: String(v), float: v});
const report = (title, h) => ({technique: "FTIR", title, method: "spectrum", label: "1 band", metrics: [], warnings: [], definition: "", digest: title,
  dataset_sha256: "s", conditions: {conversion: "none"}, rows: [1, 2], config: {bands: [{}, {}], reference: 2},
  series: [{name: "Absorbance", x: [1, 2], y: [h, 0], rows: [1, 2], role: "signal", unit: "AU"}],
  construction: {signal_type: "absorbance", reference: 1, bands: [h, 1].map(v => ({feature: "peak", peak_wavenumber_cm_inv: cell(1700), peak_height: cell(v), signed_area: cell(v * 50)})),
    ratios: [{target: 0, reference: 1, quantity: "height", ratio: cell(h)}]}});
const amount = (change, percent) => ({change, percent});
const change = {bands: [0, 1].map(i => ({position_cm_inv: {change: 0, within_sampling: true}, height: amount(i ? 0 : -1, i ? 0 : -50), area: amount(i ? 0 : -50, i ? 0 : -50)})),
  ratios: [{target: 0, quantity: "height", ...amount(-1, -50)}]};

test("the display offset stays out of values, rows and results", () => {
  const a = report("=A", 2), b = report("B", 1), before = JSON.stringify([a, b]);
  const plain = ftirTransfer([a, b], 0), moved = ftirTransfer([a, b], .5);
  assert.deepEqual(moved.plot.traces.map(t => t.y), plain.plot.traces.map(t => t.y));
  assert.deepEqual(moved.plot.traces.map(t => t.offset), [undefined, .5]);
  assert.equal(plain.plot.axes.x.reverse, true);
  assert.match(moved.plot.axes.y1.title, /offset for clarity/);
  assert.ok(!("construction" in moved.plot.traces[0].pin) && !("rows" in moved.plot.traces[0].pin));
  assert.equal(JSON.stringify([a, b]), before);
});

test("result rows show the change against the first spectrum", () => {
  const rows = resultRows([report("=A", 2), report("B", 1)], [change]);
  assert.deepEqual(rows.at(-1), {label: "B1 / B2 height", unit: "", digits: 5, cells: [{value: 2}, {value: 1, change: -1, percent: -50}]});
  const csv = resultCsv([report("=A", 2), report("B", 1)], [change]);
  assert.match(csv, /"'=A","B1 position"/); assert.match(csv, /"B","B1 area","50","AU·cm⁻¹","-50","-50"/);
});

test("a peak shift is marked only when the server places it within one sampling step", () => {
  const note = (shift, within_sampling) => {
    const c = structuredClone(change);
    c.bands[0].position_cm_inv = {change: shift, sampling_step: .1, within_sampling};
    return resultRows([report("A", 2), report("B", 1)], [c])[0].cells[1].note;
  };
  assert.equal(note(.1, true), "within one sampling step");
  assert.equal(note(-.1, true), "within one sampling step");
  assert.equal(note(.2, false), undefined);
  assert.equal(note(0, true), undefined);
});
