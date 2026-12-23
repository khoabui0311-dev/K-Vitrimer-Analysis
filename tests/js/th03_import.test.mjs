import test from "node:test";
import assert from "node:assert/strict";
import {appendSheets, hasTable, suggestLayout} from "../../vitrifit2/web/src/workbookModel.ts";

const sheet = (title, rows) => [[title, ""], ["Temperature", "Heat Flow"], ["°C", "W/g"], ...rows];

test("a title above names and units is not read as column names", () => {
  assert.deepEqual(suggestLayout(sheet("Ramp 1", [["1", "2"]])), {namesRow: 1, unitsRow: 2, dataRow: 3, splitUnits: false});
  assert.equal(suggestLayout([["Time", "Mass"], ["s", "mg"], ["a", "b"], ["1", "2"]]).namesRow, 0);
  assert.equal(hasTable([["Sample", "A1"], ["Pan", "0.0"]]), false);
});

test("sheets are appended in file order with their row ranges", () => {
  const up = sheet("Up", [["1", "5"], ["2", "6"]]), down = sheet("Down", [["2", "7"]]);
  const other = [["x", ""], ["Time", "Heat Flow"], ["s", "W/g"], ["1", "2"]];
  const r = appendSheets([{sheet: "A", grid: up}, {sheet: "X", grid: other}, {sheet: "B", grid: down}], suggestLayout(up));
  assert.equal(r.count, 2);
  assert.equal(r.label, "A [1–2] + B [3–3]");
  assert.deepEqual(r.grid.slice(3), [["1", "5"], ["2", "6"], ["2", "7"]]);
});
