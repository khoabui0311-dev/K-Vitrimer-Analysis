"""Rheology in VitriFit 3: the same numbers as 2.1, known values, one file that reopens as it was, refusals that name the file row."""
import base64
import copy
import csv
import hashlib
import io
import json
import math

import pytest
from fastapi.testclient import TestClient

from vitrifit2 import numeric_dataset as nd
from vitrifit2 import numeric_rheology as nr
from vitrifit2.api import app as app21
from vitrifit3 import document
from vitrifit3.api import app

client = TestClient(app)
SCREENING = {"departure_fraction": .05, "max_plateau_cv": .03, "reference_trend": True}
G, TAU, G0, GAMMA_C = 1e5, .1, 2e5, 20.
OMEGA = [10 ** (k / 4) for k in range(-4, 13)]
STRAIN = [10 ** (k / 4) for k in range(-8, 9)]


def post(path, body, status=200):
    r = client.post("/api/" + ("" if path in ("read", "save", "open") else "rheology/") + path, json=body)
    assert r.status_code == status, r.text
    return r


def refusal(path, body):
    return post(path, body, 422).json()["detail"]


def maxwell(w):
    return G * (w * TAU) ** 2 / (1 + (w * TAU) ** 2), G * w * TAU / (1 + (w * TAU) ** 2)


def softening(s):
    g = G0 / (1 + (s / GAMMA_C) ** 2)
    return g, .05 * g


def source(name, header, rows):
    text = "\n".join([header, *(",".join(map(repr, r)) for r in rows)])
    return {"name": name, "base64": base64.b64encode(text.encode()).decode()}


def sweep(key, src, kind="frequency", units=("rad/s", "Pa"), rows=17, **more):
    pick = {"source": hashlib.sha256(base64.b64decode(src["base64"])).hexdigest(), "sheet": None, "first_row": 2, "last_row": rows + 1, "x_column": 0,
            "storage_column": 1, "loss_column": 2, "x_unit": units[0], "modulus_unit": units[1], "loss_unit": units[1], "decimal_comma": False, **more.pop("pick", {})}
    conditions = {"temperature": 160, "temperature_unit": "°C", "frequency": None, "frequency_unit": "rad/s", "strain_percent": None,
                  "specimen": "A-1", "geometry": "pp8", "state": "cured", **more.pop("conditions", {})}
    return {"id": key, "name": key, "kind": kind, "pick": pick, "conditions": conditions, "excluded_rows": [], "reference": None, "flags": [],
            "lvr_sweep": "", "evidence": "", "doubts": [], "confirmed": True, **more}


FREQUENCY = source("Material A.csv", "Angular frequency (rad/s),Storage modulus (Pa),Loss modulus (Pa)", [(w, *maxwell(w)) for w in OMEGA])
AMPLITUDE = source("Material A strain.csv", "Strain (%),G' (Pa),G'' (Pa)", [(s, *softening(s)) for s in STRAIN])


def analyse(src, s, screening=SCREENING):
    return post("analyse", {"source": src, "sweep": s, "screening": screening}).json()


@pytest.fixture(scope="module")
def made():
    f = sweep("f", FREQUENCY, lvr_sweep="a", conditions={"strain_percent": 1.})
    a = sweep("a", AMPLITUDE, "strain", ("%", "Pa"), conditions={"frequency": OMEGA[8]})
    sources = {f["pick"]["source"]: FREQUENCY, a["pick"]["source"]: AMPLITUDE}
    out = {"sweeps": [f, a], "screening": SCREENING, "results": {"f": analyse(FREQUENCY, f), "a": analyse(AMPLITUDE, a)}, "checks": {}}
    out["checks"]["f"] = post("lvr", {"analysis": out, "sweep": "f", "sources": sources}).json()
    return sources, out


def request21(src, kind, x_unit, **config):
    """The same file as a 2.1 workbook dataset, built without version 3."""
    cells = nd.read_sheet(src["name"], base64.b64decode(src["base64"]))["cells"]
    names = {"frequency": "Frequency", "strain": "Strain", "stress": "Stress"}[kind], "Storage modulus", "Loss modulus"
    ds = {"format": nd.FORMAT, "workbook": {"id": "sheet"}, "display": {"x": "c1", "y1": "c2", "y2": "c3"},
          "columns": [{"id": f"c{i}", "name": n, "quantity": n, "unit": u} for i, (n, u) in enumerate(zip(names, (x_unit, "Pa", "Pa")), 1)],
          "rows": [[float(v) for v in r] for r in cells[1:]]}
    return {"title": "Same", "dataset": ds, "config": {
        "method": "frequency_sweep" if kind == "frequency" else "amplitude_sweep", "x": "c1", "storage": "c2", "loss": "c3", "x_unit": x_unit,
        "modulus_unit": "Pa", "first_row": 1, "last_row": len(ds["rows"]),
        "conditions": {"temperature_c": 160, "specimen_id": "A-1", "geometry_id": "pp8", "material_state_id": "cured"}, **config}}


@pytest.fixture
def post21(tmp_path, monkeypatch):
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(tmp_path / "library"))
    old = TestClient(app21)

    def send(path, body):
        r = old.post("/api/v2/numeric/rheology" + path, json=body)
        assert r.status_code == 200, r.text
        return r.json()
    return send


@pytest.mark.parametrize("excluded", [[], [9, 11]])
def test_same_numbers_as_21(post21, excluded):
    rows = [r - 1 for r in excluded]
    old = post21("/preview", request21(FREQUENCY, "frequency", "rad/s", excluded_rows=rows))
    assert analyse(FREQUENCY, sweep("f", FREQUENCY, excluded_rows=excluded))["results"] == old["results"]
    for kind, unit in (("strain", "%"), ("strain", "fraction"), ("stress", "kPa")):
        src = source("s.csv", "x,G',G''", [(s, *softening(s)) for s in STRAIN])
        old = post21("/preview", request21(src, kind, unit, excluded_rows=rows, plateau_start_row=2, plateau_end_row=6, reference_trend=True, departure_fraction=.1))
        new = analyse(src, sweep("s", src, kind, (unit, "Pa"), excluded_rows=excluded, reference=[3, 7]), {**SCREENING, "departure_fraction": .1})
        assert new["results"] == old["results"]


def test_same_lvr_check_as_21(made, post21):
    f, a = request21(FREQUENCY, "frequency", "rad/s"), request21(AMPLITUDE, "strain", "%", reference_trend=True)
    f["config"]["conditions"]["strain_percent"], a["config"]["conditions"]["frequency_hz"] = 1., OMEGA[8] / (2 * math.pi)
    old, new = post21("/compatibility", {"frequency": f, "amplitude": a}), made[1]["checks"]["f"]
    assert new["rows"] == old["rows"] and [r["source_row"] for r in new["rows"] if r["status"] == "verified_oscillatory_lvr"] == [9]


def test_known_values(made):
    """Independent values: the Maxwell and softening equations above."""
    f, a = (made[1]["results"][k]["results"] for k in "fa")
    assert f["crossover_angular_frequency_rad_s"] == [pytest.approx(1 / TAU, rel=1e-9)]
    assert f["complex_viscosity_pa_s"] == pytest.approx([G * TAU / math.hypot(1, w * TAU) for w in OMEGA])
    assert f["tan_delta"] == pytest.approx([1 / (w * TAU) for w in OMEGA])
    limit = GAMMA_C * math.sqrt(1 / 19)  # G′ is 5 % below G0
    assert a["highest_measured_in_range_strain_percent"] == max(s for s in STRAIN if s < limit)
    assert a["first_departure_strain_percent"] == min(s for s in STRAIN if s > limit)
    hz = source("hz.csv", "f_Hz,Gp_kPa,Gpp_kPa", [(w / (2 * math.pi), *(g / 1e3 for g in maxwell(w))) for w in OMEGA])
    other = analyse(hz, sweep("h", hz, units=("Hz", "kPa")))["results"]
    assert other["crossover_frequency_hz"] == [pytest.approx(1 / TAU / (2 * math.pi), rel=1e-9)]
    assert other["storage_modulus_pa"] == pytest.approx(f["storage_modulus_pa"])


def by_browser(value):
    """The interface keeps 120.0 as 120."""
    if isinstance(value, dict):
        return {k: by_browser(v) for k, v in value.items()}
    if isinstance(value, list):
        return [by_browser(v) for v in value]
    return int(value) if isinstance(value, float) and value.is_integer() else value


def document_of(made):
    return {"kind": "rheology", "sources": made[0], "analysis": by_browser(made[1]), "figure": {"plot": "moduli_tan"}}


def test_save_and_reopen_is_the_same_analysis(made, monkeypatch):
    doc = document_of(made)
    data = post("save", doc).content
    for name in ("analyze_frequency_sweep", "analyze_amplitude_sweep", "screen_frequency_points"):
        monkeypatch.setattr(nr, name, lambda *a, **k: pytest.fail("calculated on open"))
    back = client.post("/api/open", content=data).json()
    assert {k: back[k] for k in doc} == doc and back["notes"] == []


def test_damaged_files_are_refused(made):
    good = json.loads(document.save(document_of(made)))

    def opened(d):
        d["digest"] = document._digest(d)  # a fresh outer digest: the edit is found in the contents
        r = client.post("/api/open", content=json.dumps(d).encode())
        assert r.status_code == 422, r.text
        return r.json()["detail"]
    for change, message in [
        (lambda a: a["results"]["f"]["results"]["crossover_angular_frequency_rad_s"].__setitem__(0, 5), "does not match its data"),
        (lambda a: a["results"]["a"]["request"]["pick"].__setitem__("last_row", 12), "does not match its data"),
        (lambda a: a["results"]["a"]["config"].__setitem__("departure_fraction", .2), "does not match its data"),
        (lambda a: a["results"]["a"].pop("engine"), "does not match its data"),
        (lambda a: a["results"].__setitem__("f", a["results"]["a"]), "does not match its data"),
        (lambda a: a["checks"]["f"]["rows"][0].__setitem__("status", "verified_oscillatory_lvr"), "LVR check"),
        (lambda a: a["sweeps"].pop(), "without its sweep|is missing"),
        (lambda a: a["sweeps"][0]["pick"].__setitem__("last_row", 99), "not in Material A.csv"),
        (lambda a: a["sweeps"][0].__setitem__("lvr_sweep", "f"), "checked against is missing"),
        (lambda a: a["sweeps"][0].__setitem__("kind", "creep"), "damaged"),
    ]:
        d = copy.deepcopy(good)
        change(d["analysis"])
        said = opened(d)
        assert any(m in said for m in message.split("|")), said
    d = copy.deepcopy(good)
    r = d["analysis"]["results"]["f"]
    from vitrifit3.common import digest
    from vitrifit3.methods.rheology.sweeps import KEPT
    r["engine"] = {**r["engine"], "commit": "older"}
    r["digest"] = digest([r[k] for k in (*KEPT, "unit_evidence")])
    d["digest"] = document._digest(d)
    assert "another version" in client.post("/api/open", content=json.dumps(d).encode()).json()["notes"][0]


def test_refusals_name_the_file_row():
    rows = [(w, *maxwell(w)) for w in OMEGA[:6]]
    text = "\n".join(["note", "freq,Gp,Gpp", *(",".join(map(repr, r)) for r in rows), "", "5,n/a,3", f"{OMEGA[0]!r},4,5"])
    src = {"name": "gaps.csv", "base64": base64.b64encode(text.encode()).decode()}
    s = sweep("g", src, pick={"first_row": 3, "last_row": 11})
    body = {"source": src, "sweep": s, "screening": SCREENING}
    assert "file row(s) 9, 10" in refusal("analyse", body)
    s["excluded_rows"] = [9, 10]
    assert "File rows 3 and 11 have the same frequency" in refusal("analyse", body)
    s["excluded_rows"] = [9, 10, 11]
    assert len(analyse(src, s)["results"]["x"]) == 6
    s["excluded_rows"] = [2]
    assert "outside this sweep" in refusal("analyse", body)
    s["excluded_rows"] = []
    for change, message in [({"x_unit": ""}, "unit of the frequency"), ({"x_unit": "%"}, "unit of the frequency"), ({"modulus_unit": "GPa"}, "Pa, kPa or MPa"), ({"loss_unit": ""}, "Pa, kPa or MPa"),
                            ({"loss_column": 1}, "three different columns"), ({"loss_column": 7}, "not in gaps.csv")]:
        assert message in refusal("analyse", {**body, "sweep": {**s, "pick": {**s["pick"], **change}}})
    assert "Confirm" in refusal("analyse", {**body, "sweep": {**s, "confirmed": False}})
    out = post("points", {"source": src, "kind": "frequency", "pick": s["pick"]}).json()
    assert out["rows"][0] == 3 and out["storage"][7] is None


def test_moduli_in_different_units():
    """A RheoCompass export writes G′ in MPa and G″ in Pa. The result is the one of the same data in Pa."""
    g, both = [maxwell(w) for w in OMEGA], analyse(FREQUENCY, sweep("f", FREQUENCY))["results"]
    src = source("m.csv", "Fréquence [Hz],Module de Stockage [MPa],Module de Perte [Pa]", [(w / (2 * math.pi), a / 1e6, b) for w, (a, b) in zip(OMEGA, g)])
    s = sweep("m", src, units=("Hz", "MPa"), pick={"loss_unit": "Pa"})
    out = analyse(src, s)
    assert out["results"]["storage_modulus_pa"] == pytest.approx(both["storage_modulus_pa"]) and out["results"]["loss_modulus_pa"] == both["loss_modulus_pa"]
    assert out["results"]["crossover_angular_frequency_rad_s"] == [pytest.approx(1 / TAU, rel=1e-9)] and out["unit_evidence"]["status"] == "stated"
    shown = post("points", {"source": src, "kind": "frequency", "pick": s["pick"]}).json()
    assert shown["storage"][0] == g[0][0] / 1e6 and shown["loss"][0] == g[0][1]
    doc = {"kind": "rheology", "sources": {s["pick"]["source"]: src}, "analysis": {"sweeps": [s], "screening": SCREENING, "results": {"m": out}, "checks": {}}, "figure": {}}
    assert client.post("/api/open", content=post("save", doc).content).status_code == 200
    for wrong in ({"modulus_unit": "kPa"}, {"loss_unit": "kPa"}):
        assert "not supported by the original column header" in refusal("analyse", {"source": src, "sweep": {**s, "pick": {**s["pick"], **wrong}}, "screening": SCREENING})


@pytest.mark.parametrize("header,units", [("f (Hz),G' (Pa),G'' (Pa)", ("rad/s", "Pa")), ("f (kHz),G',G''", ("Hz", "Pa")), ("w,G' (kPa),G'' (kPa)", ("rad/s", "Pa")),
                                          ("w,G'',G'", ("rad/s", "Pa")), ("w,E' (Pa),E'' (Pa)", ("rad/s", "Pa"))])
def test_a_header_that_contradicts_the_choice_is_refused(header, units):
    src = source("x.csv", header, [(w, *maxwell(w)) for w in OMEGA])
    refusal("analyse", {"source": src, "sweep": sweep("x", src, units=units), "screening": SCREENING})


def test_unit_evidence_comes_from_the_file(made):
    assert made[1]["results"]["f"]["unit_evidence"]["status"] == "stated"
    src = source("x.csv", "freq,Gp,Gpp", [(w, *maxwell(w)) for w in OMEGA])
    assert analyse(src, sweep("x", src))["unit_evidence"]["status"] == "declared"


def test_changed_settings_make_results_stale(made):
    sources, a = copy.deepcopy(made)
    a["sweeps"][0]["conditions"]["temperature"] = 150
    rows = list(csv.DictReader(io.StringIO(post("export/results", {"analysis": a}).content.decode("utf-8-sig"))))
    assert [r["sweep"] for r in rows] == ["a"]
    assert "no current LVR check" in refusal("export/checks", {"analysis": a})
    assert "no current result" in refusal("lvr", {"analysis": a, "sweep": "f", "sources": sources})
    a["results"]["f"] = analyse(FREQUENCY, a["sweeps"][0])
    check = post("lvr", {"analysis": a, "sweep": "f", "sources": sources}).json()
    assert {r["status"] for r in check["rows"]} == {"not_directly_verified"}  # 150 °C against 160 °C


def figure(a, **more):
    axis = {"title": "Title", "min": None, "max": None}
    return {"plot": "moduli", "sweep": "frequency", "x_unit": "Hz", "modulus_unit": "kPa", "width_mm": 84, "height_mm": 70, "font": "DejaVu Sans", "label_size": 8,
            "tick_size": 7, "legend_size": 6, "line_width": 1.2, "marker_size": 3, "axes": {"x": axis, "y": axis}, "tan_axis": axis,
            "sweeps": {s["id"]: {"color": "#0f5c63", "marker": "circle", "label": s["name"], "visible": True} for s in a["sweeps"]}, **more}


def test_figures(made):
    from vitrifit3.methods.rheology import METHOD
    a = made[1]
    for sweeps, unit in (("frequency", "Hz"), ("strain", "fraction")):
        for plot in ("moduli", "moduli_tan", "complex", "tan", "viscosity"):
            body = {"analysis": a, "figure": figure(a, plot=plot, sweep=sweeps, x_unit=unit), "format": "svg"}
            if (sweeps, plot) == ("strain", "viscosity"):
                assert "needs a frequency sweep" in refusal("figure", body)
            else:
                assert post("figure", body).content.startswith(b"<?xml")
    snaps, notes = METHOD.panels(METHOD.analysis(**a), METHOD.figure(**figure(a)))
    storage, loss = snaps[0]["traces"]
    r = a["results"]["f"]["results"]
    assert (storage["x"], storage["y"], loss["y"]) == (r["x"], r["storage_modulus_pa"], r["loss_modulus_pa"]) and storage["rows"][0] == 2
    assert any("G′ = G″ at 10 rad/s" in n for n in notes)
    notes = post("figure/preview", {"analysis": a, "figure": figure(a)}).json()["notes"]
    assert not any("Library" in n or "Quick" in n for n in notes)


def test_zero_loss_and_left_out_rows_are_said_on_the_figure():
    src = source("z.csv", "Strain (%),G' (Pa),G'' (Pa)", [(s, 100., 0. if i == 3 else 5.) for i, s in enumerate(STRAIN)])
    s = sweep("z", src, "strain", ("%", "Pa"), excluded_rows=[10])
    a = {"sweeps": [s], "screening": SCREENING, "results": {"z": analyse(src, s)}, "checks": {}}
    notes = post("figure/preview", {"analysis": a, "figure": figure(a, sweep="strain", x_unit="%")}).json()["notes"]
    assert any("1 point(s) with G″ = 0" in n for n in notes) and any("line is broken" in n for n in notes)


def test_csv(made):
    body = {"analysis": made[1], "source_names": {k: s["name"] for k, s in made[0].items()}}
    f, a = csv.DictReader(io.StringIO(post("export/results", body).content.decode("utf-8-sig")))
    assert float(f["crossover_rad_s"]) == pytest.approx(10) and f["crossover_file_rows"].split()[0] in ("9", "10") and f["source_file"] == "Material A.csv"
    assert a["lvr_status"] == "departure_detected" and a["reference_file_rows"] == "2 3 4 5 6" and a["amplitude_unit"] == "%"
    points = list(csv.DictReader(io.StringIO(post("export/points", body).content.decode("utf-8-sig"))))
    assert len(points) == 34 and points[0]["file_row"] == "2" and float(points[0]["x"]) == OMEGA[0]
    checks = list(csv.DictReader(io.StringIO(post("export/checks", body).content.decode("utf-8-sig"))))
    assert [c["file_row"] for c in checks if c["status"] == "verified_oscillatory_lvr"] == ["10"]
