"""VitriFit 3: the same numbers as 2.1, one file that reopens as it was, and refusals that name the file row."""
import base64
import csv
import copy
import hashlib
import io
import json
import math
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vitrifit2 import numeric_dataset as nd
from vitrifit2 import numeric_kinetics as nk
from vitrifit2 import numeric_relaxation as nr
from vitrifit3 import document
from vitrifit3.api import app

EXAMPLES = Path(__file__).parents[1] / "examples"
SR01 = EXAMPLES / "workbook" / "sr01"
client = TestClient(app)
KWW = {"model": "Single_KWW", "component": "characteristic", "plateau_mode": "Zero", "fixed_plateau_mpa": None}


SHARED = {"read", "save", "open"}


def post(path, body, status=200):
    r = client.post("/api/" + ("" if path in SHARED else "stress_relaxation/") + path, json=body)
    assert r.status_code == status, r.text
    return r


def refusal(path, body):
    return post(path, body, 422).json()["detail"]


def source(name, data):
    return {"name": name, "base64": base64.b64encode(data).decode()}


def curve(key, src, temperature, last, series="Epoxy", first=3, columns=(0, 1), units=("s", "MPa"), **more):
    pick = {"source": hashlib.sha256(base64.b64decode(src["base64"])).hexdigest(), "sheet": None, "first_row": first, "last_row": last,
            "time_column": columns[0], "modulus_column": columns[1], "time_unit": units[0], "modulus_unit": units[1],
            "decimal_comma": False, **more.pop("pick", {})}
    return {"id": key, "name": f"{temperature} °C", "series": series, "pick": pick, "temperature": temperature,
            "temperature_unit": "°C", "start_s": None, "end_s": None, "excluded_rows": [], "in_kinetics": True, "evidence": "", "doubts": [], "confirmed": True, **more}


def sr01(name="Arrhenius", temperatures=(120, 140, 160, 180, 200), series="Epoxy"):
    out = []
    for t in temperatures:
        src = source(f"{name}-{t}C.csv", (SR01 / f"{name}-{t}C.csv").read_bytes())
        rows = len(client.post("/api/read", json=src).json()["sheets"][0]["cells"])
        out.append((src, curve(f"{name}{t}", src, t, rows, series)))
    return out


def analysis(pairs, method=KWW, model="Arrhenius", kinetics=True):
    fits = {c["id"]: post("fit", {"source": s, "curve": c, "method": method}).json() for s, c in pairs}
    a = {"curves": [c for _, c in pairs], "method": method, "fits": fits, "kinetics": None,
         "kinetic_settings": {"model": model, "policy": nk.MEAN_POLICY, "exploratory": []}}
    if kinetics:
        a["kinetics"] = post("kinetics", {"analysis": a, "source_names": {c["pick"]["source"]: s["name"] for s, c in pairs}}).json()
    return a


def by_browser(value):
    """The interface keeps 120.0 as 120."""
    if isinstance(value, dict):
        return {k: by_browser(v) for k, v in value.items()}
    if isinstance(value, list):
        return [by_browser(v) for v in value]
    return int(value) if isinstance(value, float) and value.is_integer() else value


def document_of(pairs, a):
    a = by_browser(a)
    return {"kind": "stress_relaxation", "sources": {c["pick"]["source"]: s for s, c in pairs}, "analysis": a, "figure": {"plot": "both"}}


@pytest.fixture(scope="module")
def arrhenius():
    pairs = sr01()
    return pairs, analysis(pairs)


def workbook(src, c, key):
    """The same file as a 2.1 workbook dataset, built without version 3."""
    cells = nd.read_sheet(src["name"], base64.b64decode(src["base64"]))["cells"][c["pick"]["first_row"] - 1:]
    return {"format": nd.FORMAT, "workbook": {"id": key}, "display": {"x": "t", "y1": "g", "y2": None},
            "columns": [{"id": "t", "name": "Elapsed", "unit": "s", "quantity": "Time"},
                        {"id": "g", "name": "G(t)", "unit": "MPa", "quantity": "Relaxation modulus"}],
            "rows": [[float(x) for x in r[:2]] for r in cells]}


@pytest.mark.parametrize("name,temperatures,method,kinetic_model", [
    ("Arrhenius", (120, 140, 160, 180, 200), KWW, "Arrhenius"),
    ("Arrhenius", (120, 140, 160, 180, 200), {**KWW, "model": "Maxwell", "plateau_mode": "Fit"}, "Arrhenius"),
    ("VFT", (120, 140, 160, 180, 200), KWW, "VFT"),
])
def test_same_numbers_as_21(name, temperatures, method, kinetic_model):
    pairs = sr01(name, temperatures)
    a = analysis(pairs, method, kinetic_model)
    previews = []
    for src, c in pairs:
        ds = workbook(src, c, c["id"])
        times = [r[0] for r in ds["rows"]]
        old = nr.preview(ds, {"time": "t", "modulus": "g", "temperature": c["temperature"], "temperature_unit": "°C", "first_row": 1,
                              "last_row": len(times), "start_s": min(times), "end_s": max(times), "excluded_rows": [],
                              **{k: method[k] for k in ("model", "component", "plateau_mode")}})
        new = a["fits"][c["id"]]
        assert new["results"] == json.loads(nd.canonical(old["results"]))
        assert (new["time_s"], new["modulus_mpa"], new["grid"]) == (old["time_s"], old["modulus_mpa"], old["grid"])
        r = old["results"]
        previews.append({"workbook_id": c["id"], "title": src["name"], "model": method["model"], "component": "characteristic",
                         "plateau_mode": method["plateau_mode"], "temperature_c": float(c["temperature"]), "tau_s": r["tau_s"], "r2": r["r2"],
                         "flags": r["flags"], "flag_codes": r["flag_codes"], "mode_resolution": r["mode_resolution"]})
    old = nk.kinetics(None, kinetic_model=kinetic_model, previews=previews)["report"]["samples"][0]
    new = a["kinetics"]["report"]["samples"][0]
    assert {k: v for k, v in new.items() if k not in ("sample_id", "sample", "project", "observations")} == json.loads(nd.canonical(
        {k: v for k, v in old.items() if k not in ("sample_id", "sample", "project", "observations")}))
    assert [o["tau_s"] for o in new["observations"]] == [o["tau_s"] for o in old["observations"]]


def test_known_parameters_are_found(arrhenius):
    """Independent values: the equations that generated the example files (examples/workbook/sr01/README.md)."""
    assert arrhenius[1]["kinetics"]["report"]["samples"][0]["Ea_kj_mol"] == pytest.approx(62, rel=1e-3)
    for (_, c) in arrhenius[0]:
        tau = 45 * math.exp(62000 / 8.314462 * (1 / (c["temperature"] + 273.15) - 1 / 433.15))
        assert arrhenius[1]["fits"][c["id"]]["results"]["tau_s"] == pytest.approx(tau, rel=1e-3)
    vft = analysis(sr01("VFT"), {**KWW, "model": "Maxwell"}, "VFT")["kinetics"]["report"]["samples"][0]["parameters"]
    assert (vft["A"], vft["B"], vft["T0"]) == (pytest.approx(-3.2, rel=1e-2), pytest.approx(1200, rel=1e-2), pytest.approx(255, rel=1e-2))


def test_series_are_fitted_apart(arrhenius):
    pairs, single = arrhenius
    both = [(s, {**c, "series": "Epoxy"}) for s, c in pairs] + sr01("VFT", series="Other")
    report = analysis(both)["kinetics"]["report"]
    assert [s["sample_id"] for s in report["samples"]] == ["Epoxy", "Other"]
    assert report["samples"][0]["Ea_kj_mol"] == single["kinetics"]["report"]["samples"][0]["Ea_kj_mol"]


def test_save_and_reopen_is_the_same_analysis(arrhenius):
    pairs, a = arrhenius
    doc = document_of(pairs, a)
    data = post("save", doc).content
    back = client.post("/api/open", content=data)
    assert back.status_code == 200
    back = back.json()
    assert {k: back[k] for k in doc} == doc and back["notes"] == []
    assert base64.b64decode(back["sources"][pairs[0][1]["pick"]["source"]]["base64"]) == (SR01 / "Arrhenius-120C.csv").read_bytes()


def test_open_never_fits_again(arrhenius, monkeypatch):
    data = document.save(document_of(*arrhenius))
    monkeypatch.setattr(nr, "fit_selected", lambda *a, **k: pytest.fail("fitted on open"))
    monkeypatch.setattr("vitrifit3.methods.stress_relaxation.kinetics.compare_records", lambda *a, **k: pytest.fail("regression on open"))
    document.open_file(data)


def reseal(doc):
    doc["digest"] = document._digest(doc)
    return json.dumps(doc).encode()


def opened(data):
    r = client.post("/api/open", content=data)
    assert r.status_code == 422
    return r.json()["detail"]


def test_open_refuses_what_does_not_hold_together(arrhenius):
    good = json.loads(document.save(document_of(*arrhenius)))
    edited = copy.deepcopy(good)
    edited["analysis"]["fits"]["Arrhenius120"]["results"]["tau_s"] *= 2
    assert "damaged or was edited" in opened(json.dumps(edited).encode())
    # The same edits with a fresh outer digest are found in the contents.
    assert "does not match its data" in opened(reseal(edited))
    for change, message in [
        (lambda d: d["analysis"]["fits"]["Arrhenius120"]["time_s"].__setitem__(3, 99.), "does not match its data"),
        (lambda d: d["analysis"]["fits"]["Arrhenius120"]["grid"]["absolute_mpa"].__setitem__(3, 99.), "does not match its data"),
        (lambda d: d["analysis"]["kinetics"]["records"][0]["results"].__setitem__("tau_s", 1.), "kinetics do not match"),
        (lambda d: next(iter(d["sources"].values())).__setitem__("base64", "QQ=="), "is damaged"),
        (lambda d: d.__setitem__("schema", 2), "newer version"),
        (lambda d: d.__setitem__("kind", "DSC"), "kind this version cannot open"),
        (lambda d: d.__setitem__("format", "other"), "not a VitriFit analysis file"),
        (lambda d: d["analysis"]["curves"].pop(), "without its curve"),
        (lambda d: d["analysis"]["curves"][0]["pick"].__setitem__("last_row", 10**6), "not in Arrhenius-120C.csv"),
    ]:
        d = copy.deepcopy(good)
        change(d)
        assert message in opened(reseal(d))
    for junk in (b"", b"\xff\xfe", b"[]", b'{"format": "vitrifit-analysis"}', b"[" * 100_000, b'{"a": NaN}'):
        opened(junk)


def test_other_engine_is_reported_and_the_numbers_stay(arrhenius):
    doc = json.loads(document.save(document_of(*arrhenius)))
    doc["analysis"]["fits"]["Arrhenius120"]["config"]["engine_identity"] = "older"
    back = client.post("/api/open", content=reseal(doc)).json()
    assert "another version of the fit engine" in back["notes"][0]
    assert back["analysis"]["fits"]["Arrhenius120"]["results"] == doc["analysis"]["fits"]["Arrhenius120"]["results"]


def test_a_changed_input_makes_results_stale(arrhenius):
    pairs, a = arrhenius
    a = copy.deepcopy(a)
    a["curves"][0]["start_s"] = 1.
    names = {}
    assert "has no current fit" in refusal("kinetics", {"analysis": a, "source_names": names})
    rows = list(csv.DictReader(io.StringIO(post("export/fits", {"analysis": a}).content.decode("utf-8-sig"))))
    assert [r["curve"] for r in rows] == ["140 °C", "160 °C", "180 °C", "200 °C"]
    assert "Calculate the kinetics first" in refusal("export/kinetics", {"analysis": {**a, "curves": a["curves"][1:], "fits": {k: v for k, v in a["fits"].items() if k != "Arrhenius120"}}})
    # Stale results are kept in the file and stay stale after reopening.
    back = client.post("/api/open", content=post("save", document_of(pairs, a)).content).json()["analysis"]
    assert back["fits"] == a["fits"] and back["curves"][0]["start_s"] == 1.


def test_units_gaps_and_wide_files():
    lines = ["Time (min);G1 (Pa);t2;G2", "min;Pa;s;MPa"]
    for i in range(12):
        t = i / 2
        lines.append(f"{t};{2e6 * math.exp(-t)};" + (f"{i};{3 * math.exp(-i / 4)}" if i < 10 else ";"))
    lines[6] = "2;n/a;4;1.1"
    src = source("wide.csv", "\n".join(lines).encode())
    grid = post("read", src).json()
    assert grid["sha256"] == hashlib.sha256("\n".join(lines).encode()).hexdigest() and len(grid["sheets"][0]["cells"]) == 14
    a = curve("a", src, 150, 14, units=("min", "Pa"))
    shown = post("points", {"source": src, "pick": a["pick"]}).json()
    assert shown["time_s"][1] == 30. and shown["modulus_mpa"][0] == 2. and shown["modulus_mpa"][4] is None and shown["rows"][4] == 7
    assert "file row(s) 7" in refusal("fit", {"source": src, "curve": a, "method": KWW})
    fitted = post("fit", {"source": src, "curve": {**a, "excluded_rows": [7]}, "method": KWW}).json()
    assert fitted["results"]["tau_s"] == pytest.approx(60, rel=1e-4) and 5 not in fitted["selection"]["rows"]
    b = curve("b", src, 150, 14, columns=(2, 3))
    assert len(post("points", {"source": src, "pick": b["pick"]}).json()["rows"]) == 10  # the shorter curve ends where its values end
    assert "incompatible with unit" in refusal("points", {"source": src, "pick": {**a["pick"], "time_unit": ""}})
    assert "temperature" in refusal("fit", {"source": src, "curve": {**b, "temperature": None}, "method": KWW})
    assert "Confirm the columns" in refusal("fit", {"source": src, "curve": {**b, "confirmed": False}, "method": KWW})
    assert "fast or the slow" in refusal("fit", {"source": src, "curve": b, "method": {**KWW, "model": "Dual_KWW", "component": ""}})
    assert "at least 8" in refusal("fit", {"source": src, "curve": {**b, "end_s": 5.}, "method": KWW})
    assert "fixed plateau" in refusal("fit", {"source": src, "curve": b, "method": {**KWW, "plateau_mode": "Fixed"}})


def test_decimal_comma_is_read_only_when_chosen():
    rows = ["t\tG"] + [f"{i},5\t{str(5 * math.exp(-i / 3)).replace('.', ',')}" for i in range(9)]
    src = source("comma.txt", "\n".join(rows).encode())
    pick = curve("a", src, 100, 10, first=2)["pick"]
    assert post("points", {"source": src, "pick": {**pick, "decimal_comma": True}}).json()["time_s"][:2] == [.5, 1.5]
    assert post("points", {"source": src, "pick": pick}).json()["time_s"][:2] == [None, None]


def test_every_excel_sheet_is_read():
    from openpyxl import Workbook
    book, buffer = Workbook(), io.BytesIO()
    book.active.title = "120C"
    for sheet, tau in ((book.active, 50), (book.create_sheet("140C"), 9)):
        sheet.append(["Time", "G"])
        for i in range(1, 30):
            sheet.append([i, 2 * math.exp(-i / tau)])
    book.save(buffer)
    src = source("two.xlsx", buffer.getvalue())
    assert [s["sheet"] for s in post("read", src).json()["sheets"]] == ["120C", "140C"]
    c = curve("a", src, 140, 30, first=2, pick={"sheet": "140C"})
    assert post("fit", {"source": src, "curve": c, "method": KWW}).json()["results"]["tau_s"] == pytest.approx(9, rel=1e-3)


def test_same_measurement_twice_is_refused(arrhenius):
    pairs, _ = arrhenius
    a = analysis(pairs[:2] + [(pairs[0][0], {**pairs[0][1], "id": "copy", "start_s": 2.})], kinetics=False)
    assert "twice" in refusal("kinetics", {"analysis": a})


def test_two_modes_enter_only_by_choice():
    src = source("Dual-KWW-160C.csv", (SR01 / "Dual-KWW-160C.csv").read_bytes())
    rows = len(post("read", src).json()["sheets"][0]["cells"])
    dual = {"model": "Dual_KWW", "component": "slow", "plateau_mode": "Zero", "fixed_plateau_mpa": None}
    single = sr01(temperatures=(140, 180))
    a = analysis([(src, curve("d", src, 160, rows))] + single, dual, kinetics=False)
    loose = [k for k, f in a["fits"].items() if f["unqualified"]]
    assert "Arrhenius140" in loose  # generated with one mode
    k = post("kinetics", {"analysis": a}).json()["report"]
    assert {e["run_id"] for e in k["eligibility"]["excluded"]} >= set(loose)
    a["kinetic_settings"]["exploratory"] = loose
    k = post("kinetics", {"analysis": a}).json()["report"]
    assert {u["run_id"] for u in k["eligibility"]["unqualified"]} == set(loose)


def look(label, color="#0f5c63", **more):
    return {"color": color, "marker": "circle", "label": label, "visible": True, **more}


def figure(a, **more):
    axis = lambda title: {"title": title, "min": None, "max": None}
    return {"plot": "curves", "modulus": "normalized", "time_unit": "s", "log_time": True, "log_modulus": False, "show_fit": True, "show_ea": True,
            "width_mm": 174, "height_mm": 80, "font": "DejaVu Sans", "label_size": 8, "tick_size": 7, "legend_size": 7, "line_width": 1.2,
            "marker_size": 3, "open_markers": True, "legend": "best", "letters": True, "transparent": False,
            "curve_axes": {"x": axis("Time"), "y": axis("G / G0")}, "kinetic_axes": {"x": axis("1000 / T"), "y": axis("ln(τ / s)")},
            **{k: {"x": axis("x"), "y": axis("y")} for k in ("master_axes", "shift_axes", "spectrum_axes", "rebuilt_axes")},
            "curves": {c["id"]: look(c["name"]) for c in a["curves"]}, "series": {c["series"]: look(c["series"]) for c in a["curves"]}, **more}


@pytest.mark.parametrize("fmt,magic", [("pdf", b"%PDF"), ("png", b"\x89PNG"), ("svg", b"<?xml"), ("tiff", b"II")])
def test_figure_export(arrhenius, fmt, magic):
    a = arrhenius[1]
    for plot in ("curves", "kinetics", "both"):
        r = post("figure", {"analysis": a, "figure": figure(a, plot=plot), "format": fmt, "dpi": 300})
        assert r.content.startswith(magic)
        if fmt == "png":
            from PIL import Image
            assert abs(Image.open(io.BytesIO(r.content)).width - 174 / 25.4 * 300) <= 1


def test_figure_shows_the_saved_numbers(arrhenius):
    from vitrifit3 import figures
    from vitrifit3.methods.stress_relaxation import METHOD
    a = METHOD.analysis(**arrhenius[1])
    settings = METHOD.figure(**figure(arrhenius[1], plot="both"))
    snaps, notes = METHOD.panels(a, settings)
    plan = figures.design(snaps, settings)
    curves, kinetic = (p["snapshot"]["traces"] for p in plan["panels"])
    fit = arrhenius[1]["fits"]["Arrhenius120"]
    assert curves[0]["y"][0] == 1. and curves[0]["x"] == fit["time_s"] and curves[0]["rows"][0] == 3
    s = arrhenius[1]["kinetics"]["report"]["samples"][0]
    assert kinetic[1]["y"] == s["fitted_curve"]["ln_tau"]
    assert kinetic[0]["x"][0] == 1000 / 393.15 and kinetic[0]["y"][0] == math.log(fit["results"]["tau_s"])
    assert "Ea = 62" in kinetic[0]["label"] and any("95 %" in n for n in notes)


def test_figure_preview_reports_points_a_log_axis_hides(arrhenius):
    a = arrhenius[1]
    out = post("figure/preview", {"analysis": a, "figure": figure(a)}).json()
    assert out["image"].startswith("data:image/png") and any("5 measured point(s) at or below zero" in n for n in out["notes"])
    assert not any("Library" in n for n in out["notes"])
    stale = copy.deepcopy(a)
    stale["curves"][0]["temperature"] = 121
    out = post("figure/preview", {"analysis": stale, "figure": figure(a)}).json()
    assert "120 °C · No current fit, not drawn." in out["notes"]
    assert "no current fit" in refusal("figure", {"analysis": stale, "figure": figure(a, plot="kinetics")})


def test_figure_names_times_the_regression_leaves_out():
    pairs = sr01()
    pairs[0][1]["end_s"] = 200.  # shorter than the relaxation time of 259 s
    a = analysis(pairs)
    out = post("figure/preview", {"analysis": a, "figure": figure(a, plot="kinetics")}).json()
    note = next(n for n in out["notes"] if n.startswith("Epoxy, 120 °C · Not in the regression"))
    assert "τ is longer or shorter than the times inside the fit window" in note and "tau_outside_window" not in note


def test_a_curve_left_out_of_the_kinetics_stays_in_the_figure_and_is_named():
    pairs = sr01()
    pairs[1][1]["in_kinetics"] = False
    a = analysis(pairs)
    label = f"Epoxy, {pairs[1][1]['temperature']:g} °C"
    out = post("figure/preview", {"analysis": a, "figure": figure(a, plot="both")}).json()
    assert f"{label} · Left out of the kinetics by the researcher and not drawn." in out["notes"]
    assert not any("No current fit" in n for n in out["notes"]), "its curve is drawn"
    rows = list(csv.DictReader(io.StringIO(post("export/fits", {"analysis": a}).text.lstrip("\ufeff"))))
    assert [r["chosen_for_kinetics"] for r in rows] == ["yes", "no", *["yes"] * (len(pairs) - 2)]


def test_csv_exports(arrhenius):
    pairs, a = arrhenius
    body = {"analysis": a, "source_names": {c["pick"]["source"]: s["name"] for s, c in pairs}}
    fits = list(csv.DictReader(io.StringIO(post("export/fits", body).content.decode("utf-8-sig"))))
    assert [float(r["tau_s"]) for r in fits] == [f["results"]["tau_s"] for f in a["fits"].values()]
    assert fits[0]["source_file"] == "Arrhenius-120C.csv"
    points = list(csv.DictReader(io.StringIO(post("export/points", body).content.decode("utf-8-sig"))))
    assert len(points) == sum(f["selection"]["count"] for f in a["fits"].values()) and points[0]["file_row"] == "3"
    assert "Ea_kj_mol" in post("export/kinetics", body).content.decode("utf-8-sig").splitlines()[0]


def test_only_this_computer_and_this_page():
    assert client.get("/api/info").status_code == 200
    assert client.get("/api/info", headers={"host": "evil.example"}).status_code == 403
    for origin in ("http://evil.example", "null", "http://localhost:9999"):
        assert client.post("/api/open", content=b"{}", headers={"origin": origin}).status_code == 403


def test_an_instrument_reader_serves_every_method(monkeypatch):
    from vitrifit3 import readers
    rows = [["Time (s)", "G (MPa)"]] + [[str(i), str(2 - i / 10)] for i in range(12)]
    monkeypatch.setitem(readers.READERS, ".zzz", lambda name, data: [{"sheet": s, "cells": rows, "notes": []} for s in ("one", "two")])
    src = source("run.ZZZ", b"anything")
    assert [s["sheet"] for s in post("read", src).json()["sheets"]] == ["one", "two"]
    c = curve("a", src, 100, 13, first=2, pick={"sheet": "two"})
    assert post("points", {"source": src, "pick": c["pick"]}).json()["modulus_mpa"][:2] == [2., 1.9]
    assert "no part named" in refusal("points", {"source": src, "pick": {**c["pick"], "sheet": "three"}})


def test_a_workbook_is_read_as_the_21_reader_reads_it():
    from openpyxl import Workbook
    book = Workbook()
    book.active.title = "first"
    book.active.append(["Time (s)", "G (MPa)", None])
    for i in range(70):
        ws = book.create_sheet(f"step {i}")
        for k in range(3):
            ws.append([k, 1 / (k + 3), True, None])
    out = io.BytesIO()
    book.save(out)
    got = post("read", source("many.xlsx", out.getvalue())).json()["sheets"]
    assert len(got) == 71
    for s in got[:3]:
        assert s["cells"] == nd.read_sheet("many.xlsx", out.getvalue(), s["sheet"])["cells"]
    assert "could not be opened" in refusal("read", source("broken.xls", b"no workbook"))


def test_time_counts_from_the_chosen_zero():
    from validation.v3_interval_export import LOADING, export, tau
    src = source("run.csv", export((160,)))
    cells = post("read", src).json()["sheets"][0]["cells"]
    first = next(i for i, r in enumerate(cells, 1) if r[1:2] == ["1"] and r[7] == "Dy_auto")
    c = curve("a", src, 160, first + 59, first=first, columns=(2, 3), units=("s", "Pa"), pick={"decimal_comma": True})
    c["pick"]["time_zero"] = LOADING
    shown = post("points", {"source": src, "pick": c["pick"]}).json()
    assert shown["time_s"][0] == .1 and shown["rows"][0] == first
    fitted = post("fit", {"source": src, "curve": c, "method": KWW}).json()
    assert fitted["results"]["tau_s"] == pytest.approx(tau(160), rel=1e-3) and fitted["results"]["beta"] == pytest.approx(.8, rel=1e-3)
    late = {**c, "pick": {k: v for k, v in c["pick"].items() if k != "time_zero"}}
    wrong = post("fit", {"source": src, "curve": late, "method": KWW}).json()
    assert "time_zero" not in wrong["request"]["pick"] and wrong["workbook_id"] != fitted["workbook_id"]
    # A later t0 leaves the points before it out, as the first VitriFit did with its loading origin
    later = {**c, "pick": {**c["pick"], "time_zero": 56.}}
    times = post("points", {"source": src, "pick": later["pick"]}).json()["time_s"]
    cut = post("fit", {"source": src, "curve": later, "method": KWW}).json()
    assert min(times) < 0 and cut["mapping"]["start_s"] == min(t for t in times if t >= 0) and cut["selection"]["count"] == sum(t >= 0 for t in times)
    assert "starts before t₀" in refusal("fit", {"source": src, "curve": {**later, "start_s": -.5}, "method": KWW})
    assert "Every point lies before t₀" in refusal("fit", {"source": src, "curve": {**c, "pick": {**c["pick"], "time_zero": 1e6}}, "method": KWW})
    a = {**analysis([(src, c)], kinetics=False)}
    back = client.post("/api/open", content=post("save", document_of([(src, c)], a)).content)
    assert back.status_code == 200 and back.json()["analysis"]["curves"][0]["pick"]["time_zero"] == LOADING


def test_an_older_file_can_be_given_the_settings_it_lacks(monkeypatch):
    from dataclasses import replace
    from vitrifit3.methods import METHODS
    data = post("save", document_of([], {"curves": []})).content
    monkeypatch.setitem(METHODS, "stress_relaxation", replace(METHODS["stress_relaxation"], upgrade=lambda a: {"new_setting": 1, **a}))
    opened = client.post("/api/open", content=data).json()
    assert opened["analysis"]["new_setting"] == 1
    monkeypatch.undo()
    assert opened["analysis"] == {"new_setting": 1, **client.post("/api/open", content=data).json()["analysis"]}


def test_t0_at_zero_is_a_choice_and_not_the_zero_of_the_file():
    t = [-5, -4, -3, -2, -1] + [.5 * i for i in range(76)]
    src = source("loading.csv", ("Time,Modulus\ns,MPa\n" + "\n".join(f"{v},{2 * math.exp(-v / 12) if v >= 0 else .1!r}" for v in t)).encode())
    maxwell = {**KWW, "model": "Maxwell"}
    out = post("fit", {"source": src, "curve": curve("a", src, 140, len(t) + 2, pick={"time_zero": 0}), "method": maxwell}).json()
    assert out["results"]["tau_s"] == pytest.approx(12) and len(out["mapping"]["source_rows"]) == 76 and out["request"]["pick"]["time_zero"] == 0
    assert "negative" in refusal("fit", {"source": src, "curve": curve("a", src, 140, len(t) + 2), "method": maxwell})


def test_measured_data_needs_columns_and_units_only():
    src = source("raw.csv", b"Time,Modulus\nmin,kPa\n0,2000\n1,1500\n2,\n3,800\n")
    c = curve("a", src, None, 6, series="", units=("min", "kPa"), confirmed=False, excluded_rows=[4])
    a = {"curves": [c], "method": KWW}
    body = {"analysis": a, "source_names": {c["pick"]["source"]: "raw.csv"}, "sources": {c["pick"]["source"]: src}}
    rows = list(csv.DictReader(io.StringIO(post("export/measured", body).content.decode("utf-8-sig"))))
    assert [(r["file_row"], r["time_s"], r["modulus_mpa"], r["removed_from_fit"]) for r in rows] == [
        ("3", "0.0", "2.0", "no"), ("4", "60.0", "1.5", "yes"), ("5", "120.0", "", "no"), ("6", "180.0", "0.8", "no")]
    assert rows[0]["temperature"] == "" and rows[0]["columns_confirmed"] == "no"
    drawn = {**body, "figure": figure(a, plot="raw", log_time=False)}
    notes = post("figure/preview", drawn).json()["notes"]
    assert any("not confirmed" in n for n in notes)
    assert post("figure", {**drawn, "format": "pdf"}).content.startswith(b"%PDF")
    # Points come from the file with the stated SHA-256 or not at all
    assert "missing" in refusal("figure/preview", {**drawn, "sources": {}})
    other = source("raw.csv", b"Time,Modulus\nmin,kPa\n0,9000\n1,1500\n2,\n3,800\n")
    assert "is not the file" in refusal("export/measured", {**body, "sources": {c["pick"]["source"]: other}})
    c["pick"]["modulus_unit"] = ""
    assert "unit of modulus" in refusal("export/measured", body)


def test_the_kept_plateau_is_saved_and_changes_no_result(arrhenius):
    pairs, a = arrhenius
    doc = document_of(pairs, {**a, "kept_plateau": {"plateau_mode": "Fixed", "fixed_plateau_mpa": .2}})
    opened = client.post("/api/open", content=post("save", doc).content).json()
    assert opened["analysis"]["kept_plateau"] == {"plateau_mode": "Fixed", "fixed_plateau_mpa": .2}
    body = {"source_names": {}}
    assert post("export/fits", {**body, "analysis": opened["analysis"]}).content == post("export/fits", {**body, "analysis": by_browser(a)}).content


def test_a_file_without_one_of_its_parts_is_refused_by_name(arrhenius):
    whole = json.loads(post("save", document_of(*arrhenius)).content)
    for part, words in (("app", "version that saved it is missing"), ("saved_at", "time of saving is missing"), ("sources", "source files is missing"),
                        ("analysis", "the analysis is missing"), ("figure", "figure settings is missing")):
        for damaged, said in (({k: v for k, v in whole.items() if k != part}, words), ({**whole, part: 7}, "cannot be read")):
            damaged["digest"] = document._digest(damaged)
            r = client.post("/api/open", content=json.dumps(damaged).encode())
            assert r.status_code == 422 and said in r.json()["detail"], (part, r.text)
