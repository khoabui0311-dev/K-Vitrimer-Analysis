import test from "node:test";
import assert from "node:assert/strict";
import * as wb from "../../vitrifit2/web/src/workbookModel.ts";
import {initialPlotSettings, buildPlot} from "../../vitrifit2/web/src/axisControls.ts";

const grid = [["Time", "G", "Notes"], ["min", "Pa", ""], ["0", "1200000", ""], ["0.5", "500000", "trace"]];
function example() {
  let d = wb.datasetFromGrid(grid, wb.suggestLayout(grid), "B", "input.csv");
  d = wb.setColumn(d, 0, {quantity:"Time"});
  return wb.setColumn(d, 1, {quantity:"Relaxation modulus"});
}
const dataset = d => wb.contractDataset(d, wb.checkDataset(d), "workbook");

test("workbook JSON keeps IDs across insert, save and reopen, including missing cells and annotations", () => {
  const d = example();
  const before = dataset(d);
  const added = dataset(wb.insertColumn(d, 1));
  assert.equal(added.columns[2].id, before.columns[1].id);
  assert.equal(added.display.y1, before.display.y1);
  assert.equal(added.rows[0][1], null);
  const restored = wb.datasetFromSaved({id:"revision-a", title:d.title, dataset:JSON.parse(JSON.stringify(added))});
  assert.equal(restored.cells[0][3], "");
  assert.equal(restored.cells[1][3], "trace");
  assert.deepEqual(dataset(restored), added);
  assert.equal(wb.contractDataset(d), null); // template v1 cannot represent gaps
});

test("incompatible scientific labels still plot and a display change leaves the input intact", () => {
  const d = wb.setColumn(example(), 1, {quantity:"Storage modulus"});
  const before = dataset(d);
  const view = wb.plotDatasets(d, []).datasets;
  const settings = initialPlotSettings(d.plot.x, d.plot.y);
  settings.y1.unit = "MPa";
  const plot = buildPlot(settings, view);
  assert.deepEqual(plot.errors, []);
  assert.deepEqual(plot.data[0].y, [1.2, 0.5]);
  assert.deepEqual(dataset(d), before);
  assert.equal(before.rows[0][1], 1200000);
});
