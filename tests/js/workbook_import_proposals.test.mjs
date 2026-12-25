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
  const t = s => ip.temperaturesInName(s).filter(f => !f.doubt).map(f => [f.value, f.unit]);
  for (const [name, want] of [["PolymerA_160C", [["160", "°C"]]], ["a_-40C", [["-40", "°C"]]], ["-40C", [["-40", "°C"]]], ["film -40C", [["-40", "°C"]]], ["film(-40C)", [["-40", "°C"]]],
    ["a −40°C", [["-40", "°C"]]], ["x 160 °C", [["160", "°C"]]], ["ramp_5C-min", []], ["ramp_5Cmin", []], ["10K_per_min", []], ["A160C", []],
    ["160", []], ["sample 3 C", []], ["140C_160C", [["140", "°C"], ["160", "°C"]]]]) {
    assert.deepEqual(t(name), want, name); assert.equal(ip.temperaturesInName(name).some(f => f.doubt), false, name);
  }
});
// The readings are written out here, not taken from the code.
test("an unclear sign, range, kelvin or impossible temperature is never a value", () => {
  const grid = [["Time", "G(t)"], ["s", "MPa"], ...ROWS], l = wb.suggestLayout(grid), both = [["-40", "°C"], ["40", "°C"]];
  for (const [name, readings, why] of [["PDMS-40C", both, /“-40C”/], ["PDMS−40C", both, /“−40C”/], ["PDMS–40C", both, /“–40C”/], ["film_–40C", both, /“–40C”/], ["PDMS - 40C", both, /“- 40C”/], ["PA(6)-40C", both, /-40C/],
    ["film--40C", both, /-40C/], ["minus_40C", both, /minus/], ["film neg 40C", both, /neg/], ["Tg+40C", [["40", "°C"]], /relative/], ["Arrhenius-160C", [["-160", "°C"], ["160", "°C"]], /separator/],
    ["PDMS-300C", [["300", "°C"]], /-300C/], ["run_-300C", [], /absolute zero/], ["run_-273.15C", [], /absolute zero/], ["run_0K", [], /absolute zero/], ["PDMS_200K", [["200", "K"]], /molar mass/], ["433K run", [["433", "K"]], /molar mass/],
    ["140-160C", [["160", "°C"]], /range/], ["P_140–160C", [["160", "°C"]], /range/], ["140C-160C", [["140", "°C"], ["-160", "°C"], ["160", "°C"]], /-160C/]]) {
    const x = ip.readTemperature(name, grid, l, ip.readColumns(grid, l));
    assert.equal(x.value, "", name); assert.match(x.question, why, name); assert.deepEqual(x.readings.map(r => [r.value, r.unit]), readings, name);
  }
  // Numbers and words that make it one end of a range, a second temperature or a difference from another one.
  for (const [name, value, why] of [["P_140 to 160C", "160", /range/], ["140C to 160", "140", /range/], ["140C-160", "140", /range/], ["RT to 160C", "160", /range/], ["from 25C", "25", /range/], ["P 140 and 160C", "160", /range/], ["25 to -40C", "-40", /range/],
    ["P_140_160C", "160", /another number/], ["T160_180C", "180", /another number/], ["P_4 0C", "0", /another number/], ["P_22_5C", "5", /another number/], ["140C_160", "140", /range/],
    ["Tg plus 40C", "40", /relative/], ["P 40C below Tg", "40", /relative/], ["40C_above_Tg", "40", /relative/], ["40C over Tg", "40", /relative/], ["Tg 40C", "40", /relative/], ["dT 20C", "20", /relative/], ["under 40C", "40", /relative/]]) {
    const x = ip.readTemperature(name, grid, l, ip.readColumns(grid, l));
    assert.equal(x.value, "", name); assert.match(x.question, why, name); assert.deepEqual(x.readings, [{value, unit: "°C"}], name); assert.equal(ip.readSample(name, grid, l).value, "", name);
  }
  // An index, a date, a time or a composition beside a plain temperature is no reason to ask.
  for (const [name, value, sample] of [["run_2_160C", "160", "run_2"], ["P_3_160C", "160", "P_3"], ["film_2_-40C", "-40", "film_2"], ["film_01_160C", "160", "film_01"], ["sample_1_160C", "160", "sample_1"], ["P 40 wt% 160C", "160", "P 40 wt%"], ["film_2.5 mm_160C", "160", "film_2.5 mm"], ["160C (2)", "160", ""], ["P_162.5C", "162.5", "P"], ["25.12.2026_160C", "160", ""], ["2026-12-25_160C", "160", ""], ["20261225_160C", "160", ""],
    ["160C_2", "160", ""], ["160C-01", "160", ""], ["160C-30min", "160", "30min"], ["160C_100 s", "160", "100 s"], ["160C_run_2", "160", "run_2"], ["P 160C to failure", "160", ""], ["EP50_160C", "160", "EP50"]]) {
    const x = ip.readTemperature(name, grid, l, ip.readColumns(grid, l));
    assert.deepEqual([x.value, x.question, ip.readSample(name, grid, l).value], [value, "", sample], name);
  }
  // Review of #72: the word or specimen name before a number, and the sign between two numbers, never decide what it means.
  const asks = (name, value) => {
    const x = ip.readTemperature(name, grid, l, ip.readColumns(grid, l));
    assert.equal(x.value, "", name); assert.match(x.question, /Enter the test temperature/, name); assert.equal(ip.readSample(name, grid, l).value, "", name);
    if (value !== undefined) assert.deepEqual(x.readings, value === null ? [] : [{value, unit: "°C"}], name);
  };
  for (const word of ["film", "sample", "test", "specimen", "run", "batch", "scan", "series", "part", "rep", "replicate", "lot", "no", "nr", "exp", "P", "PolymerA", "EP50"]) {
    for (const join of ["_", " ", "__", ", ", " & ", ";", "; ", "→", "…", " → ", "/", "+", "~", "|", ":", "=", " - ", "–", "_to_", " and ", " bis "]) {
      asks(`${word}_140${join}160C`, "160"); asks(`${word} 80${join}120C`, "120"); asks(`${word} 5${/[ _]$/.test(join) && !/[^ _]/.test(join) ? ", " : join}160C`, "160");
    }
    for (const join of [",", ")", "to", "and"]) asks(`${word}_140${join}160C`, null);
    asks(`${word}_140.160C`, "140.160"); asks(`${word}_12_160C`, "160"); asks(`${word}_0_160C`, "160");
    for (const name of ["4 0C", "1 60C", "1_60C", "16 0C"]) asks(`${word}_${name}`, name.split(/[ _]/)[1].slice(0, -1));
    for (const name of ["20C_Tg", "20C Tg", "Tg_20C", "Tg film 20C", "20C_film_Tg", "20C-Tg", "Tg + 20C", "dTg 20C", "20C_offset", "20C above Tg", "RT 20C"]) asks(`${word}_${name}`, "20");
    for (const name of ["160C_140", "160C, 140", "160C_80", "160C→180", "160C…180", "160C & 180", "160C;5", "160C±2", "160C_film_140"]) asks(`${word}_${name}`, "160");
  }
  // One temperature in another spelling and one in plain letters, in both orders and with every joint.
  for (const other of ["140ºC", "140oC", "140celsius", "140 Celsius", "140˚C", "140degC", "140°C", "140degrees celsius", "413kelvin"])
    for (const joint of ["_", "-", " ", ",", "→", "_to_", "to"]) for (const name of [`film_${other}${joint}160C`, `film_160C${joint}${other}`]) {
      if (joint !== "to" && joint !== ",") {
        asks(name);
        // Offering only one of the two temperatures would hide the other one.
        if (!/^140(?:°C|degC)$/.test(other)) assert.deepEqual(ip.readTemperature(name, grid, l, ip.readColumns(grid, l)).readings, [], name);
      }
      // Text that touches the number hides it in "140Cto160C" and "140ºC,160C". Nothing is read then, and nothing is filled in.
      else assert.deepEqual([ip.readTemperature(name, grid, l, ip.readColumns(grid, l)).value, ip.readSample(name, grid, l).value], ["", ""], name);
    }
  for (const name of ["film_160C", "run_2_160C", "EP50_160C", "2026-12-25_160C", "octane_160C"]) assert.equal(ip.readTemperature(name, grid, l, ip.readColumns(grid, l)).value, "160", name);
  for (const name of ["film140_160C", "sample80_120C", "run12_160C", "film_140_2_160C", "film_140_x_160C", "140°_160C", "140 C_160C", "140deg_160C", "(140) 160C"]) asks(name);
  for (const name of ["22,5C", "Tg40C", "140C160C", "(140)160C"]) asks(name, null);
  for (const name of ["PDMS_200K", "run_-300C", "P_140-160C"]) assert.equal(ip.readSample(name, grid, l).value, "", name);
  assert.equal(ip.readSample("PDMS−40C", grid, l).value, "PDMS");
  for (const [v, u, bad] of [["-273.15", "°C", true], ["-273.14", "°C", false], ["0", "K", true], ["-5", "K", true], ["0", "°C", false], ["14O", "°C", true], ["", "K", false]]) assert.equal(!!ip.temperatureProblem(v, u), bad, v + u);
});
test("a temperature in the file is compared with the filename, wherever the layout puts its line", () => {
  const head = [["Instrument", "X"], ["Operator", "Y"], ["Mode", "Tension"], ["Geometry", "Film"]], table = [["Time (s)", "Relaxation modulus (MPa)"], ...ROWS];
  const read = (line, stem = "P_160C") => { const g = [...head, line, ["End", ""], ...table], l = wb.suggestLayout(g); return ip.readTemperature(stem, g, l, ip.readColumns(g, l)); };
  for (const line of [["Temperature", "150", "C"], ["Temperature: 150 °C"], ["Temperature = 150°C"], ["Temperature (°C)", "150"], ["Test temperature", "150 °C"], ["Temperature", "150"], ["Temperature", "302", "F"],
    ["Temperature", "150", "°C", "155"], ["Chamber temperature", "150", "°C"], ["Held at 150 °C"], ["Temp.", "−150", "°C"]]) {
    assert.equal(read(line).value, "", line.join()); assert.match(read(line).question, /150|302/, line.join());
  }
  for (const line of [["Temperature", "160", "C"], ["Temperature: 160,0 °C"], ["Temperature control", "on"]]) assert.equal(read(line).value, "160", line.join());
  assert.deepEqual([read(["Temperature", "−40", "°C"], "film").value, read(["Temperature", "433.15", "K"], "film").unit, read(["Temperature", "-300", "°C"], "film").value], ["-40", "K", ""]);
  const g = [["Time (s)", "G at 150 °C"], ...ROWS], l = wb.suggestLayout(g); assert.equal(ip.readTemperature("P_160C", g, l, ip.readColumns(g, l)).value, "");
  const tail = [...table, ["Temperature: 150 °C", ""]], tl = wb.suggestLayout(tail); assert.equal(ip.readTemperature("P_160C", tail, tl, ip.readColumns(tail, tl)).value, "");
});
test("a unit in the name that the app does not know still disagrees with the units row", () => {
  const units = (names, row) => cols(names, row).map(c => [c.unit, ip.openQuestions(c).filter(q => q.field === "unit").length]);
  const ask = [["", 1], ["", 1]], ok = [["s", 0], ["MPa", 0]];
  for (const names of [["Time (ms)", "Relaxation modulus (psi)"], ["time_ms", "modulus_psi"], ["Time / min", "Relaxation modulus / Pa"], ["Time [d]", "E(t) (dyn/cm²)"], ["Time (S)", "G(t) (mPa)"]]) assert.deepEqual(units(names, ["s", "MPa"]), ask, names.join());
  for (const names of [["Time (s)", "G(t)"], ["Time (sec)", "relaxation_modulus"], ["Time", "E(t) [MPa]"], ["Time_s", "tan(delta)"]]) assert.deepEqual(units(names, ["s", "MPa"]), ok, names.join());
  assert.deepEqual(units(["Temperature (C)", "Storage modulus"], ["°C", "MPa"]), [["°C", 0], ["MPa", 0]]);
  assert.deepEqual(units(["Temperature (F)", "Storage modulus"], ["°C", "MPa"]), [["", 1], ["MPa", 0]]);
  assert.match(cols(["Time (ms)", "Relaxation modulus (MPa)"])[0].questions[0].text, /ms, which is not a unit/);
  assert.deepEqual(units(["Heat flow W/g", "x"], ["W/g", "s"]), [["W/g", 0], ["s", 0]]);
});
test("columns are shared only between the same named headers with as many columns", () => {
  const f = grid => ({grid, layout: wb.suggestLayout(grid)}), three = ROWS.map(r => [...r, "1"]), H = [["Time", "Modulus"], ["s", "MPa"]];
  assert.equal(ip.sameHeaders(f([...H, ...ROWS]), f([...H, ...ROWS.slice(1)])), true);
  for (const [a, b] of [[ROWS, three], [ROWS, ROWS], [[...H, ...ROWS], [...H, ...three]], [[["Time", ""], ...ROWS], [["Time", ""], ...ROWS]], [[...H, ...ROWS], ROWS], [[...H, ...ROWS], [["Time", "Modulus"], ["min", "MPa"], ...ROWS]], [[], []]])
    assert.equal(ip.sameHeaders(f(a), f(b)), false, JSON.stringify([a[0], b[0]]));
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

test("settings on measurements do not move to other measurements", () => {
  const g = [["Time", "G(t)", "Other"], ["s", "MPa", "MPa"], ...ROWS.map(r => [...r, "7"])], l = wb.suggestLayout(g), d = ip.withChoices(wb.datasetFromGrid(g, l, "A", "p"), ip.readColumns(g, l));
  const base = {...rs.initialPrep(d), temp: "160", unit: "K", first: "2", last: "9", excluded: "3", start: "1", end: "8"}, typed = rs.storePrep(d, base);
  const look = x => { const {prep: p, cleared} = rs.currentPrep(x, typed); assert.deepEqual([p.temp, p.unit], ["160", "K"]); return [[p.first, p.last, p.excluded, p.start, p.end].join("|"), cleared]; };
  const other = ROWS.map((r, i) => [String(i * 2), String(5 - i)]), KEPT = "2|9|3|1|8";
  for (const [what, x, why] of [["whole curve", wb.pasteBlock(d, 0, 0, other), /Pasted values/], ["time only", wb.pasteBlock(d, 0, 0, other.map(r => [r[0]])), /Pasted values/], ["part of the modulus", wb.pasteBlock(d, 4, 1, [["9"], ["9"]]), /Pasted values/],
    ["blanks", wb.pasteBlock(d, 0, 0, other.map(() => ["", ""])), /Pasted values/], ["then renamed", wb.setColumn(wb.pasteBlock(d, 0, 0, other), 1, {name: "x"}), /Pasted values/],
    ["modulus column", wb.setColumn(wb.setColumn(d, 1, {quantity: "Storage modulus"}), 2, {quantity: "Relaxation modulus"}), /modulus column changed/], ["modulus undeclared", wb.setColumn(d, 1, {quantity: "Storage modulus"}), /modulus column changed/],
    ["modulus deleted", wb.deleteColumn(d, 1), /modulus column changed/], ["time column", wb.setColumn(wb.setColumn(d, 0, {quantity: "Force"}), 2, {quantity: "Time"}), /time column changed/]]) {
    const [kept, cleared] = look(x); assert.equal(kept, "||||", what); assert.match(cleared, why, what);
  }
  for (const [what, x] of [["cell", wb.setCell(d, 3, 1, "1.2")], ["same values", wb.pasteBlock(d, 0, 0, ROWS)], ["other column", wb.pasteBlock(d, 0, 2, [["1"], ["2"]])], ["rows below", wb.pasteBlock(d, d.cells.length, 0, [["11", "1"], ["12", "1"]])],
    ["new column", wb.insertColumn(d, 0)], ["name", wb.setColumn(d, 1, {name: "x"})], ["modulus unit", wb.setColumn(d, 1, {unit: "Pa"})]]) assert.deepEqual(look(x), [KEPT, ""], what);
  const picked = rs.mapColumns(base, {modulus: d.columns[2].key});
  assert.equal(picked.prep.excluded + picked.prep.end + picked.prep.first, ""); assert.equal(picked.prep.temp, "160"); assert.match(picked.cleared, /modulus column changed/);
  assert.match(rs.currentPrep(d, rs.storePrep(d, picked.prep, picked.cleared)).cleared, /modulus column changed/);   // stays until the next change
  assert.deepEqual(rs.mapColumns({...base, modulus: ""}, {modulus: d.columns[1].key}).prep.excluded, "3");           // a first choice is no change
});

test("a text column with a few numbers takes no measured row away", () => {
  const rows = ROWS.map((r, i) => [...r, i === 3 ? "5" : "ok"]), head = ["Time (s)", "G(t) (MPa)", "Note"];
  for (const top of [[head], [["Time", "G(t)", "Note"], ["s", "MPa", "text"]]]) {
    const g = [...top, ...rows], l = wb.suggestLayout(g);
    assert.equal(l.dataRow, top.length); assert.equal(l.unitsRow, top.length - 1 || null);
    assert.deepEqual(wb.datasetFromGrid(g, l, "t", "p").cells, rows);          // as written, in order
  }
  // A units row with "1" and an instrument comment above numbers stay header rows.
  assert.equal(wb.suggestLayout([["tan d", "E"], ["-", "1"], ...ROWS]).dataRow, 2);
  assert.equal(wb.suggestLayout([["Time", "A", "B"], ["s", "MPa", "MPa"], ["Batch", "140", "160"], ...ROWS.map(r => [...r, "1"])]).dataRow, 3);
});
