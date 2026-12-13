// WB-01: workbook model -- paste/import layout, editing, plotting through the existing axis controls, save payload.
// Run: node --experimental-strip-types --test tests/js/wb01_workbook_model.test.mjs   (Node 22)
import test from "node:test";
import assert from "node:assert/strict";
import {fileURLToPath, pathToFileURL} from "node:url";
import {dirname, join} from "node:path";

const SRC = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "vitrifit2", "web", "src");
const wb = await import(pathToFileURL(join(SRC, "workbookModel.ts")).href);
const ax = await import(pathToFileURL(join(SRC, "axisControls.ts")).href);

const PASTE = "Time\tModulus\r\ns\tMPa\r\n0.1\t2.5\r\n1\t2.1\r\n10\t1.2\r\n";

test("Excel paste: names and units rows are suggested from layout only; quantities stay unset", () => {
  const grid = wb.parseClipboard(PASTE);
  assert.deepEqual(grid[0], ["Time", "Modulus"]);
  const layout = wb.suggestLayout(grid);
  assert.deepEqual(layout, {namesRow: 0, unitsRow: 1, dataRow: 2, splitUnits: false});
  const d = wb.datasetFromGrid(grid, layout, "SR 1", "Pasted data");
  assert.deepEqual(d.columns.map(c => [c.name, c.unit, c.quantity]), [["Time", "s", ""], ["Modulus", "MPa", ""]]);
  assert.equal(d.cells.length, 3);
  assert.equal(d.plot.x, d.columns[0].key);
});

test("headerless numbers, comma CSV and the VitriFit template layout", () => {
  assert.deepEqual(wb.suggestLayout([["1", "2"], ["3", "4"]]), {namesRow: null, unitsRow: null, dataRow: 0, splitUnits: false});
  assert.deepEqual(wb.parseClipboard('a,"b, c"\n1,2\n'), [["a", "b, c"], ["1", "2"]]);
  assert.equal(wb.suggestLayout([["#vitrifit-numeric-template", "v1"], ["T", "E"], ["°C", "MPa"], ["1", "2"]]).dataRow, 3);
});

test("units written in names are taken only when the researcher opts in", () => {
  const grid = [["Time (s)", "E [MPa]"], ["1", "2"]];
  const layout = wb.suggestLayout(grid);
  assert.equal(wb.datasetFromGrid(grid, layout, "t", "p").columns[0].unit, "");
  const split = wb.datasetFromGrid(grid, {...layout, splitUnits: true}, "t", "p");
  assert.deepEqual(split.columns.map(c => [c.name, c.unit]), [["Time", "s"], ["E", "MPa"]]);
});

test("an edited value changes the plotted series; text cells become gaps, not zeros", () => {
  let d = wb.datasetFromGrid(wb.parseClipboard(PASTE), wb.suggestLayout(wb.parseClipboard(PASTE)), "SR", "p");
  const view = () => ax.buildPlot(ax.initialPlotSettings(d.plot.x, d.plot.y), wb.plotDatasets(d, []).datasets);
  assert.deepEqual(view().data[0].y, [2.5, 2.1, 1.2]);
  d = wb.setCell(d, 1, 1, "1.9");
  assert.deepEqual(view().data[0].y, [2.5, 1.9, 1.2]);
  assert.equal(d.dirty, true);
  d = wb.setCell(d, 2, 1, "n/a");
  assert.deepEqual(view().data[0].y, [2.5, 1.9, null]);
  assert.match(wb.checkDataset(d).blocking.map(i => i.text).join(" "), /row 3, “Modulus”: “n\/a” is not a number/);
});

test("missing unit plots as 'unit not set' but blocks saving", () => {
  const d = wb.datasetFromGrid([["x", "y"], ["1", "2"], ["2", "3"]], {namesRow: 0, unitsRow: null, dataRow: 1, splitUnits: false}, "t", "p");
  const view = ax.buildPlot(ax.initialPlotSettings(d.plot.x, d.plot.y), wb.plotDatasets(d, []).datasets);
  assert.deepEqual(view.errors, []);
  assert.match(view.axes.yaxis.title.text, /unit not set/);
  assert.equal(wb.contractDataset(d), null);
  assert.ok(wb.checkDataset(d).blocking.some(i => i.kind === "unit"));
});

test("multiple Y columns and a right axis; another Y without reimport", () => {
  const grid = [["T", "E'", "E''", "tan d"], ["°C", "MPa", "MPa", "1"], ["25", "2000", "80", "0.04"], ["50", "1500", "120", "0.08"]];
  let d = wb.datasetFromGrid(grid, wb.suggestLayout(grid), "DMA", "p");
  d = wb.setRole(d, d.columns[2].key, "y");
  d = wb.setRole(d, d.columns[3].key, "y2");
  const view = ax.buildPlot(ax.initialPlotSettings(d.plot.x, d.plot.y, d.plot.y2), wb.plotDatasets(d, []).datasets);
  assert.deepEqual(view.errors, []);
  assert.equal(view.data.length, 3);
  assert.deepEqual(wb.displayMapping(d), {x: "c1", y1: "c2", y2: "c4"});
  assert.equal(d.dirty, false);           // plot roles are display choices, not data edits
});

test("overlay matches by explicit quantity, then by name, and converts compatible units for display", () => {
  const mk = (title, unit, vals, qty = "") => {
    let d = wb.datasetFromGrid([["Time", "Modulus"], ["s", unit], ...vals.map((v, i) => [String(i + 1), String(v)])],
      {namesRow: 0, unitsRow: 1, dataRow: 2, splitUnits: false}, title, "p");
    if (qty) d = wb.setColumn(d, 1, {quantity: qty, name: title + " E"});
    return d;
  };
  const a = mk("A", "MPa", [1, 2], "Relaxation modulus"), b = mk("B", "GPa", [0.001, 0.002], "Relaxation modulus"), c = mk("C", "MPa", [5]);
  const {datasets, skipped} = wb.plotDatasets(a, [b, c]);
  assert.equal(datasets.length, 2);
  assert.match(skipped[0], /^C: no column matching “A E”/);
  const view = ax.buildPlot(ax.initialPlotSettings(a.plot.x, a.plot.y), datasets);
  assert.deepEqual(view.errors, []);
  assert.deepEqual(view.data[1].y, [1, 2]);          // 0.001 GPa shown as 1 MPa (display only)
});

test("overlays cannot silently match conflicting quantities or ambiguous replicates", () => {
  const grid = wb.parseClipboard(PASTE);
  const raw = wb.datasetFromGrid(grid, wb.suggestLayout(grid), "A", "paste");
  const a = wb.setColumn(raw, 1, {quantity:"Relaxation modulus"});
  const b = wb.setColumn({...raw, title:"B"}, 1, {quantity:"Storage modulus"});
  assert.equal(wb.matchColumn(a.columns[1], b), -1);
  assert.equal(wb.plotDatasets(a, [b]).datasets.length, 1);
  const replicated = wb.setColumn(wb.insertColumn(a, 2), 2, {quantity:"Relaxation modulus", name:"Repeat"});
  assert.equal(wb.matchColumn(a.columns[1], replicated), 1);
  assert.equal(wb.matchColumn({...a.columns[1], name:"Unknown"}, replicated), -1);
  assert.equal(wb.plotDatasets(wb.setRole(replicated, replicated.columns[2].key, "y"), [a]).datasets.length, 1);
});

test("library payload and round trip through a saved record keep names, quantities and units", () => {
  let d = wb.datasetFromGrid(wb.parseClipboard(PASTE), wb.suggestLayout(wb.parseClipboard(PASTE)), "SR", "p");
  d = wb.setColumn(d, 0, {quantity: "Time"});
  d = wb.appendRows(d, 2);
  const check = wb.checkDataset(d);
  assert.deepEqual(check.blocking, []);
  assert.equal(check.trailingEmpty, 2);
  const t = wb.manualTable(d);
  assert.deepEqual(t, {names: ["Time", "Modulus"], units: ["s", "MPa"], quantities: ["Time", ""],
    cells: [["0.1", "2.5"], ["1", "2.1"], ["10", "1.2"]]});
  const contract = wb.contractDataset(d);
  const back = wb.datasetFromSaved({id: "x1", title: "SR", sample_id: "s", dataset_sha256: "h", created_at: "now", dataset: contract});
  assert.deepEqual(back.columns.map(c => [c.name, c.quantity, c.unit]), [["Time", "Time", "s"], ["Modulus", "", "MPa"]]);
  assert.deepEqual(back.cells, [["0.1", "2.5"], ["1", "2.1"], ["10", "1.2"]]);
  assert.equal(back.dirty, false);
});

test("row/column editing and block paste grow the table like a spreadsheet", () => {
  let d = wb.emptyDataset("E");
  d = wb.pasteBlock(d, 9, 1, [["1", "2"], ["3", "4"]]);
  assert.equal(d.columns.length, 3);
  assert.equal(d.cells.length, 11);
  assert.deepEqual(d.cells[10], ["", "3", "4"]);
  d = wb.deleteColumn(d, 0);
  assert.deepEqual(d.cells[10], ["3", "4"]);
  assert.equal(wb.deleteColumn(d, 0).columns.length, 2);   // never below two columns
  d = wb.insertRow(d, 0);
  assert.equal(d.cells.length, 12);
  d = wb.deleteRow(d, 0);
  assert.equal(d.cells.length, 11);
});
