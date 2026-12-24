// Import proposals and kept relaxation settings. Run: node --experimental-strip-types --test tests/js/workbook_import_proposals.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import * as ip from "../../vitrifit2/web/src/importProposals.ts";
import * as wb from "../../vitrifit2/web/src/workbookModel.ts";
import * as rs from "../../vitrifit2/web/src/relaxationSeries.ts";

const ROWS = Array.from({length: 10}, (_, i) => [String(i), String(2 - i / 10)]);
const cols = (...head) => { const grid = [...head, ...ROWS]; return ip.readColumns(grid, wb.suggestLayout(grid)); };
const pair = c => [c.name, c.quantity, c.unit];

test("stated units and names are proposed with their evidence", () => {
  const a = cols(["Time (s)", "Relaxation modulus [MPa]"]);
  assert.deepEqual(a.map(pair), [["Time", "Time", "s"], ["Relaxation modulus", "Relaxation modulus", "MPa"]]);
  assert.match(a[0].evidence.join(), /the name states “s”/);
  assert.deepEqual(cols(["Elapsed", "G(t)"], ["sec", "MPa"]).map(pair), [["Elapsed", "Time", "s"], ["G(t)", "Relaxation modulus", "MPa"]]);
});
test("no unit is guessed", () => {
  const c = cols(["Time", "Relaxation modulus"]);
  assert.deepEqual(c.map(x => x.unit), ["", ""]);
  assert.equal(ip.knownUnit("mPa"), null);
  assert.equal(ip.knownUnit("S"), null);
  assert.equal(ip.knownUnit("constructor"), null);
  assert.deepEqual(cols(["Time", "Relaxation modulus"], ["s", "mPa"])[1].quantity, "");   // kept as written, and asked about
});
test("ambiguous names, units and duplicates become questions", () => {
  assert.deepEqual(cols(["Time", "Modulus"], ["s", "MPa"])[1].questions.map(q => q.field), ["quantity"]);
  const clash = cols(["Time (s)", "E(t)"], ["min", "MPa"])[0];
  assert.equal(clash.unit, ""); assert.match(clash.questions[0].text, /states s, row 2 states min/);
  const twice = cols(["Time", "Time"], ["s", "min"]);
  assert.deepEqual(twice.map(c => c.quantity), ["", ""]); assert.match(twice[0].questions[0].text, /A and B could both be Time/);
  assert.equal(cols(["Time", "x"], ["MPa", "s"])[0].quantity, "");
});
test("temperatures in filenames", () => {
  const t = s => ip.temperaturesInName(s).map(f => [f.value, f.unit]);
  for (const [name, want] of [["PolymerA_160C", [["160", "°C"]]], ["Arrhenius-160C", [["160", "°C"]]], ["433K run", [["433", "K"]]], ["a_-40C", [["-40", "°C"]]],
    ["a −40°C", [["-40", "°C"]]], ["x 160 °C", [["160", "°C"]]], ["ramp_5C-min", []], ["ramp_5Cmin", []], ["10K_per_min", []], ["A160C", []], ["22,5C", []], ["140-160C", []],
    ["160", []], ["sample 3 C", []], ["140C_160C", [["140", "°C"], ["160", "°C"]]]]) assert.deepEqual(t(name), want, name);
  assert.match(ip.temperaturesInName("Arrhenius-160C")[0].note, /separator/);
});
test("a temperature needs one meaning; a temperature column has none", () => {
  const grid = [["Time", "G(t)"], ["s", "MPa"], ...ROWS], l = wb.suggestLayout(grid), read = (stem, g = grid, lay = l) => ip.readTemperature(stem, g, lay, ip.readColumns(g, lay));
  assert.equal(read("A_160C").value, "160");
  assert.equal(read("A_140C_160C").value, ""); assert.match(read("A_140C_160C").question, /Several temperatures/);
  const meta = [["Sample", "PA-6"], ["Temperature", "180", "°C"], ...grid], ml = {namesRow: 2, unitsRow: 3, dataRow: 4, splitUnits: false};
  assert.equal(read("A", meta, ml).value, "180"); assert.match(read("A_160C", meta, ml).question, /160C.*180/);
  assert.equal(ip.readSample("other_160C", meta, ml).value, "PA-6");
  assert.equal(ip.readSample("PolymerA_160C", grid, l).value, "PolymerA"); assert.equal(ip.readSample("A_160C_run2", grid, l).value, "");
  const sweep = [["Temperature", "Storage modulus"], ["°C", "MPa"], ...ROWS];
  assert.equal(read("film_160C", sweep, wb.suggestLayout(sweep)).value, "");
});
test("every row of the file is accounted for", () => {
  const grid = [["Time", "G(t)"], ["s", "MPa"], ["0", "n/a"], ...ROWS, ["", ""], ["Operator", "X"]], l = wb.suggestLayout(grid), f = ip.importFacts(grid, l);
  assert.equal(f.header + f.data + f.blank + 2, grid.length);   // the skipped first reading and the text below the table
  assert.match(f.notes.join(" "), /Row 3 above the data is not imported/); assert.match(f.notes.join(" "), /Row 15 after the table is not imported/);
  assert.match(ip.importFacts([["a", "b"]], {namesRow: 0, unitsRow: null, dataRow: 1, splitUnits: false}).stop, /No data rows/);
  assert.match(ip.importFacts([["1"], ["2"]], {namesRow: null, unitsRow: null, dataRow: 0, splitUnits: false}).stop, /one column/);
});
test("accepted settings change only names, quantities and units", () => {
  const grid = [["Time (s)", "G(t) (MPa)"], ...ROWS], l = wb.suggestLayout(grid), d = wb.datasetFromGrid(grid, l, "t", "p"), e = ip.withChoices(d, ip.readColumns(grid, l));
  assert.equal(e.cells, d.cells); assert.equal(e.headers, d.headers); assert.equal(e.rev, d.rev);
  assert.deepEqual(Object.values(e.headers), [["Time (s)"], ["G(t) (MPa)"]]);
  assert.deepEqual(e.columns.map(c => [c.name, c.quantity, c.unit]), [["Time", "Time", "s"], ["G(t)", "Relaxation modulus", "MPa"]]);
});
test("remembered settings are only offered, for exactly the same headers", () => {
  const m = new Map(), store = {getItem: k => m.get(k) ?? null, setItem: (k, v) => m.set(k, v), removeItem: k => m.delete(k)};
  const grid = [["Elapsed", "Modulus"], ["s", "MPa"], ...ROWS], l = wb.suggestLayout(grid), c = ip.readColumns(grid, l);
  assert.equal(ip.recall(store, grid, l, c), null);
  ip.remember(store, grid, l, c.map((x, i) => i ? {...x, quantity: "Relaxation modulus"} : x), "now");
  assert.equal(ip.readColumns(grid, l)[1].quantity, "");      // reading a file never uses the memory
  assert.equal(ip.recall(store, grid, l, c).columns[1].quantity, "Relaxation modulus");
  const other = [["Elapsed", "Modulus"], ["min", "MPa"], ...ROWS];
  assert.equal(ip.recall(store, other, l, ip.readColumns(other, l)), null);
  assert.ok(!JSON.stringify([...m]).includes("temperature"));
  store.setItem("vitrifit-import-columns", "[broken"); assert.equal(ip.recall(store, grid, l, c), null);
});

const sheet = () => { const g = [["Time", "G(t)"], ["s", "MPa"], ...ROWS], l = wb.suggestLayout(g); return ip.withChoices(wb.datasetFromGrid(g, l, "A", "p"), ip.readColumns(g, l)); };
test("settings survive edits; row numbers do not survive moved rows", () => {
  const d = sheet(), typed = rs.storePrep(d, {...rs.initialPrep(d), temp: "160", unit: "K", excluded: "3", last: "9", start: "1", end: "8"});
  const same = rs.currentPrep(wb.setCell(d, 9, 1, "1"), typed);
  assert.deepEqual([same.prep.temp, same.prep.unit, same.prep.excluded, same.prep.end, same.cleared], ["160", "K", "3", "8", ""]);
  for (const moved of [wb.insertRow(d, 0), wb.deleteRow(d, 0), wb.deleteRow(wb.insertRow(d, 0), 5)]) {
    const p = rs.currentPrep(moved, typed);
    assert.deepEqual([p.prep.temp, p.prep.excluded, p.prep.last, p.prep.end], ["160", "", "", "8"]); assert.match(p.cleared, /Rows were inserted/);
  }
  const unit = rs.currentPrep(wb.setColumn(d, 0, {unit: "min"}), typed);
  assert.deepEqual([unit.prep.temp, unit.prep.start, unit.prep.end], ["160", "", ""]); assert.match(unit.cleared, /interval was cleared/);
  const gone = rs.currentPrep(wb.setColumn(d, 1, {quantity: "Storage modulus"}), typed);
  assert.equal(gone.prep.modulus, ""); assert.equal(gone.prep.temp, "160");
});
test("each missing item has its own sentence", () => {
  const d = sheet(), p = rs.initialPrep(d);
  assert.deepEqual(rs.missingFields(d, p).map(m => m.text), ["Enter the temperature."]);
  assert.deepEqual(rs.missingFields(d, {...p, temp: "16O"}).map(m => m.text), ["“16O” is not a number."]);
  assert.deepEqual(rs.missingFields(d, {...p, temp: "160"}), []);
  const blank = wb.setColumn(wb.setColumn(d, 0, {quantity: "", unit: ""}), 1, {unit: "s"});
  assert.deepEqual(rs.missingFields(blank, {...p, temp: "1"}).map(m => m.fix ?? m.text), ["quantity", "unit", "Column B has the unit s, which is not a modulus unit."]);
});
test("nothing of this enters the saved dataset", () => {
  const d = sheet(), plain = JSON.stringify(wb.contractDataset(d, undefined, "workbook"));
  assert.equal(JSON.stringify(wb.contractDataset({...d, sampleName: "S", rowsRev: 4}, undefined, "workbook")), plain);
});
