"""LCE actuation in VitriFit 3: the numbers of 2.1, hand-checked values, reopening, damaged files and refusals. Synthetic data only."""
import base64
import copy
import csv
import hashlib
import io
import json

import pytest
from fastapi.testclient import TestClient

from vitrifit2 import actuation, actuation_comparison, actuation_stability
from vitrifit2.persistence import VitriFitStore
from vitrifit2.sample_profile import create_measurement, create_specimen
from vitrifit3 import document
from vitrifit3.api import app

client = TestClient(app)
# Cycle 1 goes from 20 to 16 mm, cycle 2 from 20 to 17 mm and back to 20.2 mm.
ROWS = [(0, 25, 20), (10, 60, 18), (20, 100, 16), (30, 60, 18), (40, 25, 20), (50, 60, 18.5), (60, 100, 17), (70, 60, 19), (80, 25, 20.2), (90, 100, 16)]
UNEVEN = [(i * .7, 25 + 75 * (1 - abs(i % 40 - 20) / 20), 20.137 - .1931 * (20 - abs(i % 40 - 20)) + .0007 * i) for i in range(121)]


def text(rows, header="Time (s),Temperature (°C),Length (mm)"):
    return (header + "\n" + "\n".join(",".join(map(repr, r)) for r in rows)).encode()


def source(name, data):
    return {"name": name, "base64": base64.b64encode(data).decode()}


def sha(src):
    return hashlib.sha256(base64.b64decode(src["base64"])).hexdigest()


def post(path, body, status=200):
    r = client.post("/api/" + path, json=body)
    assert r.status_code == status, r.text
    return r


def refusal(path, body):
    return post(path, body, 422).json()["detail"]


def pick(src, sheets=None, last=11, **more):
    return {"source": sha(src), "sheets": sheets or [{"sheet": None, "first_row": 2, "last_row": last}], "time_column": 0, "temperature_column": 1,
            "length_column": 2, "time_unit": "s", "temperature_unit": "°C", "length_unit": "mm", "decimal_comma": False, **more}


def measurement(src, cycles, key="m1", p=None, load=None, **more):
    return {"id": key, "name": key, "specimen": "Film", "pick": p or pick(src), "cycles": [{"included": True, "reason": "", "force_n": None, "cold_area_mm2": None,
            "stress_mpa": None, **c} for c in cycles], "load": load or {"mode": "none", "confirmed": False}, "confirmed": True, **more}


def by_browser(v):
    if isinstance(v, dict):
        return {k: by_browser(x) for k, x in v.items()}
    if isinstance(v, list):
        return [by_browser(x) for x in v]
    return int(v) if isinstance(v, float) and v.is_integer() else v


def found(src, p, cold=25, hot=100):
    return post("actuation/find", {"source": src, "pick": p, "cold_c": cold, "hot_c": hot}).json()


def calculated(src, m):
    return by_browser(post("actuation/cycles", {"source": src, "measurement": m}).json())


def analysis(ms, results, **more):
    return {"measurements": ms, "results": results, "blocking": [], "blocking_results": {}, "stability": None,
            "stability_settings": {"exposure_kind": "incremental", "exposure_unit": "min", "entries": [], "confirmed": False}, **more}


@pytest.fixture(scope="module")
def two_cycles():
    src = source("film.csv", text(ROWS))
    cycles = found(src, pick(src))["cycles"]
    load = {"mode": "constant_force_cold_area", "confirmed": True}
    m = measurement(src, [{**c, "force_n": .5, "cold_area_mm2": 2.} for c in cycles], load=load)
    return src, m, calculated(src, m)


@pytest.fixture(scope="module")
def forced():
    src = source("held.csv", text([(20, 5), (40, 4), (60, 30), (80, 65), (90, 50)], "Temperature (°C),Force (mN)"))
    b = {"id": "b1", "name": "held", "specimen": "Film", "width_mm": 4, "thickness_mm": .5, "confirmed": True,
         "pick": {"source": sha(src), "sheet": None, "first_row": 2, "last_row": 6, "temperature_column": 0, "force_column": 1, "temperature_unit": "°C",
                  "force_unit": "mN", "decimal_comma": False}}
    return src, b, by_browser(post("actuation/blocking", {"source": src, "measurement": b}).json())


def in_21(tmp_path, raw, name, mapping, cycles):
    """The same file through the library of 2.1."""
    store = VitriFitStore(tmp_path / "store")
    specimen = create_specimen(store, store.create_sample(store.create_project("P"), "S"), "Film")
    file_id = actuation.attach_actuation_source(store, create_measurement(store, specimen, "DMA", "other", {}), name, raw)["file_id"]
    trace = actuation.actuation_trace(store, file_id, **mapping)
    draft = {"file_id": file_id, "mapping": mapping, "expected_trace_digest": trace["trace_digest"], "series_kind": "continuous_cycles",
             "cycles": [{**c, "included": True, "reason": "", "cumulative_hold_h": None} for c in cycles(trace)]}
    preview = actuation.build_actuation_report(store, **draft)
    return store, actuation.save_actuation_report(store, name="r", expected_preview_digest=preview["preview_digest"], confirmed=True, warnings_acknowledged=True, **draft)


MAP = {"sheet": None, "delimiter": ",", "decimal": ".", "first_row": 2, "time_column": 1, "temperature_column": 2, "length_column": 3,
       "time_unit": "s", "temperature_unit": "C", "length_unit": "mm"}


@pytest.mark.parametrize("rows,cold,hot", [(ROWS, 25, 100), (UNEVEN, 30, 95)])
def test_same_numbers_as_21(tmp_path, rows, cold, hot):
    raw, last = text(rows), len(rows) + 1
    store, old = in_21(tmp_path, raw, "film.csv", {**MAP, "last_row": last}, lambda t: [
        {k: c[k] for k in ("number", "start", "hot", "end")} for c in actuation.propose_cycles(t["points"], cold, hot)["cycles"]])
    src = source("film.csv", raw)
    p = pick(src, last=last)
    cycles = found(src, p, cold, hot)["cycles"]
    assert len(cycles) >= 2 and cycles == [{k: c[k] for k in ("number", "start", "hot", "end")} for c in old["cycles"]]
    m = measurement(src, [{**c, "force_n": .37, "cold_area_mm2": 2.13} for c in cycles], p=p, load={"mode": "constant_force_cold_area", "confirmed": True})
    new = post("actuation/cycles", {"source": src, "measurement": m}).json()
    assert [{k: v for k, v in c.items() if k != "work"} for c in new["cycles"]] == [{k: v for k, v in c.items() if k != "cumulative_hold_h"} for c in old["cycles"]]
    assert new["summary"] == old["summary"] and new["warnings"] == old["warnings"]
    for k in ("time_s", "temperature_c", "length_mm"):
        assert new["points"][k] == [q[k] for q in old["trace"]["points"]]
    # Work and the plotted contraction against the 2.1 comparison.
    load = {"mode": "constant_force_cold_area", "confirmed": True, "force_n": .37, "cold_area_mm2": 2.13}
    compared = actuation_comparison.compare_cycles(store, [{"report_id": old["id"], "snapshot_digest": old["snapshot_digest"], "cycle_number": c["number"], "load": load} for c in cycles[:2]])
    assert [c["work"] for c in new["cycles"][:2]] == [e["work"] for e in compared["entries"]]
    a = analysis([m], {"m1": new})
    curves = list(csv.DictReader(io.StringIO(post("actuation/export/curves", {"analysis": a}).content.decode("utf-8-sig"))))
    legs = compared["entries"][0]["legs"]
    assert [float(r["contraction_pct"]) for r in curves if r["cycle"] == "1"] == [q["contraction_pct"] for q in legs["cold_to_hot"] + legs["hot_to_cold"][1:]]
    # Thermal stability against the 2.1 series.
    entries = [(c["number"], 0 if i == 0 else 10. * i) for i, c in enumerate(cycles)]
    series = actuation_stability.build_stability_series(store, exposure_kind="incremental", exposure_unit="min", entries=[
        {"report_id": old["id"], "cycle_number": n, "hold_value": h, "included": True, "reason": ""} for n, h in entries])
    a["stability_settings"].update(confirmed=True, entries=[{"measurement": "m1", "cycle": n, "hold_value": h, "included": True, "reason": ""} for n, h in entries])
    mine = post("actuation/stability", {"analysis": a}).json()
    for k in ("retention_pct", "cumulative_hold_h", "cold_start_length_change_pct", "cold_reference_contraction_pct"):
        assert [e[k] for e in mine["entries"]] == [e[k] for e in series["entries"]]


def workbook(parts, title=None):
    from openpyxl import Workbook
    book, out = Workbook(), io.BytesIO()
    book.remove(book.active)
    for name, rows in parts:
        sheet = book.create_sheet(name)
        for r in [[name], ["Time", "Temperature", "Length"], ["s", "°C", "mm"], *rows]:
            sheet.append(list(r))
    book.save(out)
    return out.getvalue()


def test_sheets_as_one_run_as_in_21(tmp_path):
    raw = workbook([("Notes", []), ("Heat 1", ROWS[:3]), ("Cool 1", ROWS[3:5]), ("Heat 2", ROWS[5:7]), ("Cool 2", ROWS[7:9])])
    names = [("Heat 1", 6), ("Cool 1", 5), ("Heat 2", 5), ("Cool 2", 5)]
    ranges = [{"sheet": n, "first_row": 4, "last_row": last} for n, last in names]
    _, old = in_21(tmp_path, raw, "steps.xlsx", {**MAP, "first_row": 4, "last_row": 6, "sheet_ranges": ranges}, lambda t: [
        {k: c[k] for k in ("number", "start", "hot", "end")} for c in actuation.propose_sheet_pairs(t, 3)["cycles"]])
    src = source("steps.xlsx", raw)
    p = pick(src, ranges)
    cycles = post("actuation/pairs", {"source": src, "pick": p, "first_cycle_number": 3}).json()["cycles"]
    new = post("actuation/cycles", {"source": src, "measurement": measurement(src, cycles, p=p)}).json()
    assert [{k: v for k, v in c.items() if k != "work"} for c in new["cycles"]] == [{k: v for k, v in c.items() if k != "cumulative_hold_h"} for c in old["cycles"]]
    assert new["cycles"][0]["hot_endpoint"]["source_sheet"] == "Heat 1" and new["points"]["sheets"][1]["first_index"] == 4
    assert "contiguous" in refusal("actuation/points", {"source": src, "pick": pick(src, [ranges[0], ranges[2]])})
    assert "strictly increasing" in refusal("actuation/points", {"source": source("back.xlsx", back := workbook([("A", ROWS[3:6]), ("B", ROWS[:3])])),
                                            "pick": pick(source("back.xlsx", back), [{"sheet": n, "first_row": 4, "last_row": 6} for n in "AB"])})


def test_known_values(two_cycles, forced):
    """Worked out by hand from the lengths and forces at the top of this file."""
    a, b = two_cycles[2]["cycles"]
    assert (a["cold_reference_contraction_pct"], b["cold_reference_contraction_pct"]) == pytest.approx((20, 15))
    assert (a["hot_reference_amplitude_pct"], b["retention_pct"], b["cold_end_drift_pct"]) == pytest.approx((25, 75, 1))
    # 0.5 N on 2 mm² is 0.25 MPa. Times 20 % this is 50 kJ/m³, and 0.5 N × 4 mm is 2 mJ.
    assert (a["work"]["stress_mpa"], a["work"]["heating_density_kj_m3"], a["work"]["heating_work_mj"]) == pytest.approx((.25, 50, 2))
    r = forced[2]
    # 65 − 5 mN on 4 × 0.5 mm² is 0.03 MPa. The dip to 4 mN does not count.
    assert (r["blocking_force_n"], r["blocking_stress_mpa"], r["area_mm2"]) == pytest.approx((.06, .03, 2))
    assert (r["start"]["source_row"], r["peak"]["source_row"], r["peak"]["temperature_c"]) == (2, 5, 80) and r["warnings"] == []


def test_units_are_converted():
    src = source("u.csv", text([(t / 60, c + 273.15, x / 10) for t, c, x in ROWS]))
    p = pick(src, time_unit="min", temperature_unit="K", length_unit="cm")
    shown = post("actuation/points", {"source": src, "pick": p}).json()
    assert shown["length_mm"] == pytest.approx([r[2] for r in ROWS]) and shown["temperature_c"] == pytest.approx([r[1] for r in ROWS])
    assert shown["time_s"] == pytest.approx([r[0] for r in ROWS]) and shown["rows"][0] == 2


def test_refusals(two_cycles, forced):
    src, m, _ = two_cycles
    ask = lambda **more: refusal("actuation/cycles", {"source": src, "measurement": {**m, **more}})
    assert "Confirm the columns" in ask(confirmed=False) and "at least one cycle" in ask(cycles=[])
    assert "Write why" in ask(cycles=[{**m["cycles"][0], "included": False}, m["cycles"][1]])
    assert "unit of length" in ask(pick={**m["pick"], "length_unit": ""})
    assert "hotter" in ask(cycles=[{**m["cycles"][0], "hot": 4, "end": 7}]) or "warmer" in ask(cycles=[{**m["cycles"][0], "hot": 4, "end": 7}])
    bad = source("bad.csv", text(ROWS[:3]) + b"\n30,60,n/a\n40,25,20")
    assert "Row 5" in refusal("actuation/points", {"source": bad, "pick": pick(bad, last=6)})
    held, b, _ = forced
    ask = lambda **more: refusal("actuation/blocking", {"source": held, "measurement": {**b, **more}})
    assert "width and thickness" in ask(width_mm=None) and "Confirm" in ask(confirmed=False) and "units" in ask(pick={**b["pick"], "force_unit": ""})


def test_no_work_without_a_confirmed_load(two_cycles):
    src, m, _ = two_cycles
    for change in ({"load": {**m["load"], "confirmed": False}}, {"cycles": [{**c, "force_n": None} for c in m["cycles"]]}):
        assert all(c["work"]["heating_density_kj_m3"] is None for c in calculated(src, {**m, **change})["cycles"])


def test_blocking_force_warnings(forced):
    src = source("odd.csv", text([(20, -5), (10, 9), (30, 2)], "T,F"))
    b = {**forced[1], "pick": {**forced[1]["pick"], "source": sha(src), "last_row": 4}}
    r = post("actuation/blocking", {"source": src, "measurement": b}).json()
    assert r["blocking_force_n"] == pytest.approx(.014) and len(r["warnings"]) == 2 and "negative" in r["warnings"][0]
    falling = source("down.csv", text([(20, 5), (30, 4), (40, 3)], "T,F"))
    r = post("actuation/blocking", {"source": falling, "measurement": {**b, "pick": {**b["pick"], "source": sha(falling)}}}).json()
    assert r["blocking_force_n"] == 0 and "never rises" in r["warnings"][0]


def whole(two_cycles, forced):
    src, m, r = two_cycles
    a = analysis([m], {"m1": r}, blocking=[forced[1]], blocking_results={"b1": forced[2]})
    a["stability_settings"].update(confirmed=True, entries=[{"measurement": "m1", "cycle": n, "hold_value": h, "included": True, "reason": ""} for n, h in ((1, 0), (2, 30))])
    a["stability"] = by_browser(post("actuation/stability", {"analysis": a}).json())
    return {"kind": "actuation", "sources": {sha(s): s for s in (src, forced[0])}, "analysis": a, "figure": {"plot": "cycles"}}


def test_save_and_reopen_is_the_same_analysis(two_cycles, forced):
    doc = whole(two_cycles, forced)
    assert doc["analysis"]["stability"]["entries"][1]["retention_pct"] == pytest.approx(75)
    back = client.post("/api/open", content=post("save", doc).content)
    assert back.status_code == 200, back.text
    assert {k: back.json()[k] for k in doc} == doc and back.json()["notes"] == []


def reseal(doc):
    doc["digest"] = document._digest(doc)
    return json.dumps(doc).encode()


def test_open_refuses_what_does_not_hold_together(two_cycles, forced):
    good = json.loads(document.save(whole(two_cycles, forced)))
    for change, message in [
        (lambda a: a["results"]["m1"]["cycles"][0].__setitem__("cold_reference_contraction_pct", 30), "do not match the data"),
        (lambda a: a["results"]["m1"]["points"]["length_mm"].__setitem__(1, 19), "do not match the data"),
        (lambda a: a["blocking_results"]["b1"].__setitem__("blocking_force_n", 9), "does not match the data"),
        (lambda a: a["stability"]["entries"][1].__setitem__("retention_pct", 99), "stability series does not match"),
        (lambda a: a["measurements"].pop(), "without their measurement"),
        (lambda a: a["blocking"][0].__setitem__("id", "m1"), "two measurements"),
        (lambda a: a["measurements"][0].__setitem__("more", 1), "damaged"),
    ]:
        d = copy.deepcopy(good)
        change(d["analysis"])
        r = client.post("/api/open", content=reseal(d))
        assert r.status_code == 422 and message in r.json()["detail"], r.text


def test_other_engine_is_reported_and_the_numbers_stay(two_cycles, forced):
    doc = json.loads(document.save(whole(two_cycles, forced)))
    r = doc["analysis"]["results"]["m1"]
    r["engine"] = "older"
    r["cycles"][0]["retention_pct"] = 101
    from vitrifit3.common import digest
    r["digest"] = digest({k: v for k, v in r.items() if k != "digest"})
    back = client.post("/api/open", content=reseal(doc)).json()
    assert "another version" in back["notes"][0] and back["analysis"]["results"]["m1"]["cycles"][0]["retention_pct"] == 101


def test_a_changed_cycle_makes_results_stale(two_cycles, forced):
    doc = whole(two_cycles, forced)
    a = copy.deepcopy(doc["analysis"])
    a["measurements"][0]["cycles"][0]["hot"] = 2
    assert "no current result" in refusal("actuation/export/cycles", {"analysis": a}) and "Calculate" in refusal("actuation/export/stability", {"analysis": a})
    assert post("actuation/export/blocking", {"analysis": a}).status_code == 200
    back = client.post("/api/open", content=post("save", {**doc, "analysis": a}).content)
    assert back.json()["analysis"]["results"] == a["results"]


def look(label, **more):
    return {"color": "#0f5c63", "marker": "circle", "label": label, "visible": True, **more}


def figure(plot, **more):
    axes = {"x": {"title": "x", "min": None, "max": None}, "y": {"title": "y", "min": None, "max": None}}
    return {"plot": plot, "width_mm": 174, "height_mm": 80, "font": "DejaVu Sans", "label_size": 8, "tick_size": 7, "legend_size": 7, "line_width": 1.2, "marker_size": 3,
            **{f"{k}_axes": axes for k in ("curve", "cycle", "work", "blocking", "stability")}, "curves": {"m1:1": look("Cycle 1"), "m1:2": look("Cycle 2")},
            "series": {"m1": look("Film"), "b1": look("Held")}, **more}


@pytest.mark.parametrize("plot", ["curves", "cycles", "both", "work", "blocking", "stability"])
def test_figures(two_cycles, forced, plot):
    a = whole(two_cycles, forced)["analysis"]
    for fmt, magic in (("pdf", b"%PDF"), ("png", b"\x89PNG")):
        assert post("actuation/figure", {"analysis": a, "figure": figure(plot), "format": fmt}).content.startswith(magic)
    notes = post("actuation/figure/preview", {"analysis": a, "figure": figure(plot)}).json()["notes"]
    assert notes and not any("Library" in n for n in notes)


def test_figure_shows_the_calculated_numbers(two_cycles, forced):
    from vitrifit3.methods.actuation import METHOD
    a = METHOD.analysis(**whole(two_cycles, forced)["analysis"])
    draw = lambda plot, **more: METHOD.panels(a, METHOD.figure(**figure(plot, **more)))[0]
    heating, cooling = draw("curves")[0]["traces"][:2]
    assert heating["y"] == pytest.approx([0, 10, 20]) and cooling["y"] == pytest.approx([20, 10, 0]) and heating["rows"] == [2, 3, 4]
    assert draw("cycles", cycle_value="retention_pct")[0]["traces"][0]["y"] == pytest.approx([100, 75])
    work = draw("work")[0]["traces"][0]
    assert work["x"] == [.25, .25] and work["y"] == pytest.approx([50, 37.5])
    assert max(draw("blocking")[0]["traces"][0]["y"]) == pytest.approx(.03)
    stable = draw("stability", time_unit="min")[0]["traces"][0]
    assert stable["x"] == pytest.approx([0, 30]) and stable["y"] == pytest.approx([100, 75])


def test_csv_names_file_and_row(two_cycles, forced):
    a = whole(two_cycles, forced)["analysis"]
    body = {"analysis": a, "source_names": {sha(two_cycles[0]): "film.csv", sha(forced[0]): "held.csv"}}
    rows = {t: list(csv.DictReader(io.StringIO(post("actuation/export/" + t, body).content.decode("utf-8-sig")))) for t in ("cycles", "blocking", "stability")}
    assert rows["cycles"][0]["source_file"] == "film.csv" and rows["cycles"][0]["hot_endpoint_file_row"] == "4"
    assert float(rows["blocking"][0]["blocking_stress_mpa"]) == pytest.approx(.03) and rows["stability"][1]["dwell_incremental_min"] == "30"


def test_measured_data_needs_no_cycles_no_size_and_no_confirmation(forced):
    src = source("film.csv", text(ROWS))
    force, b, _ = forced
    b = {**b, "width_mm": None, "thickness_mm": None, "specimen": "", "confirmed": False}
    a = analysis([{**measurement(src, []), "specimen": "", "confirmed": False}], {}, blocking=[b])
    body = {"analysis": a, "source_names": {}, "sources": {sha(src): src, sha(force): force}}
    rows = lambda name: list(csv.DictReader(io.StringIO(post("actuation/export/" + name, body).content.decode("utf-8-sig"))))
    assert [(float(r["time_s"]), float(r["temperature_c"]), float(r["length_mm"])) for r in rows("measured")] == ROWS
    points = post("actuation/force", {"source": force, "pick": b["pick"]}).json()
    assert [float(r["force_n"]) for r in rows("measured_force")] == points["force_n"] and rows("measured_force")[0]["file_row"] == str(points["rows"][0])
    for plot in ("raw", "raw_force"):
        out = post("actuation/figure/preview", {**body, "figure": figure(plot)}).json()
        assert any("not confirmed" in n for n in out["notes"]), plot
    assert "missing" in refusal("actuation/figure/preview", {**body, "sources": {}, "figure": figure("raw")})
    assert "Confirm" in refusal("actuation/blocking", {"source": force, "measurement": b})


def test_a_cross_section_outside_the_number_range_is_refused(forced):
    src, b, _ = forced
    for size in (1e-200, 1e200):
        assert "cross-section" in refusal("actuation/blocking", {"source": src, "measurement": {**b, "width_mm": size, "thickness_mm": size}})
