"""TGA in VitriFit 3: the numbers of 2.1 and of the older viewer, the known answers, save and reopen, and refusals."""
import hashlib

import pytest

from tests.thermal_v3 import AXIS, LOOK, STYLE, Kind, dataset, example, pick, rows_of, source, value, values
from vitrifit2 import numeric_thermal as nt
from vitrifit2 import tga_workspace as old_viewer
from vitrifit3.methods import tga as v3

tga = Kind("tga")
COLUMNS = {"t": (0, "°C"), "mass": (2, "mg"), "time": (1, "min"), "dtg": (3, "mg/°C")}


def curve(src, columns=COLUMNS, **more):
    return {"id": "c", "name": "Material A", "pick": more.pop("pick", None) or pick(src, columns), "evidence": [], "doubts": [], "confirmed": True, "gas": "Nitrogen",
            "gas_column": None, "reference": "first", "reference_row": None, "reference_mass": None, "reference_unit": "mg", "percent": True, **more}


def task(method, region=(3, 203), key="t", **more):
    return {"id": key, "curve": "c", "method": method, "region": list(region), "a": None, "b": None, "windows": [], "thresholds": [5, 10, 50], "residue_at_c": [],
            "picked_row": None, "excluded_rows": [], "derivative": "temperature", "smoothing_c": None, "sign": "", "clock": False, "tolerance": 1e-9, "legacy_bounds": False, **more}


row = lambda t: 3 + round((t - 100) / 2)  # of the example files: 100 °C in file row 3, then every 2 °C
span = lambda a, b: [row(a), row(b)]


def workbook(src, method, columns=("t", "mass"), region=(1, 201), **config):
    """The same analysis with 2.1, whose rows count from the first data row."""
    know = {"t": ("t", "°C", "Temperature"), "mass": ("mass", "mg", "Mass"), "time": ("time", "min", "Time"), "dtg": ("dtg", "mg/°C", "DTG")}
    return nt.analyze(dataset([know[c] for c in columns], rows_of(src, [COLUMNS[c][0] for c in columns])),
                      {"method": method, "columns": {c: c for c in columns}, "direction": "heating", "first": region[0], "last": region[1], "gas": "Nitrogen", **config})


def test_mass_loss_same_as_21_and_known():
    src = example("th02/TGA-One.csv")
    r = tga.run(src, curve(src), task("mass", residue_at_c=[300, 480]))
    assert [round(value(r, k), 3) for k in ("T5%", "T10%", "T50%")] == [272.172, 277.674, 306.734]
    assert value(r, "Residue") == pytest.approx(60, abs=.01)
    assert values(r["report"]) == values(workbook(src, "mass", reference_row=1, normalize=True, thresholds=[5, 10, 50], residue_at_c=[300, 480]))


def test_dtg_and_onsets_same_as_21_and_known():
    src = example("th02/TGA-One.csv")
    c = curve(src, percent=False)
    dtg = tga.run(src, c, task("dtg", clock=True))
    assert value(dtg, "DTG peak") == 300 and value(dtg, "Maximum loss rate") == pytest.approx(.149875, abs=1e-6)
    columns = ("t", "mass", "time")
    assert values(dtg["report"]) == values(workbook(src, "dtg", columns, derivative="temperature", tolerance=1e-9))
    by_time = tga.run(src, c, task("dtg", derivative="time"))
    assert value(by_time, "Maximum loss rate") == pytest.approx(.0249792, abs=1e-6)
    supplied = tga.run(src, c, task("supplied", sign="signed"))
    assert value(supplied, "Maximum loss rate") == pytest.approx(.15, abs=1e-6)
    assert values(supplied["report"]) == values(workbook(src, "supplied", ("t", "mass", "dtg"), derivative="signed", tolerance=1e-9))
    lines = {"a": span(120, 200), "b": span(250, 350)}
    onset = tga.run(src, c, task("maxdtg", **lines))
    assert value(onset, "Extrapolated onset") == pytest.approx(273.311, abs=.001)
    local = {k: [r - 2 for r in v] for k, v in lines.items()}
    assert values(onset["report"]) == values(workbook(src, "maxdtg", tolerance=1e-9, **local))
    smooth = tga.run(src, c, task("dtg", smoothing_c=10))
    assert values(smooth["report"]) == values(workbook(src, "dtg", derivative="temperature", tolerance=1e-9, smoothing={"method": "local_quadratic", "order": 2, "window_c": 10}))


def test_steps_known():
    src = example("th02/TGA-Two.csv")
    r = tga.run(src, curve(src), task("steps", windows=[span(220, 300), span(380, 460)]))
    m = values(r["report"])
    assert [v for k, v in m.items() if k.endswith(" / reference") and k.startswith(("Step", "Window"))] == pytest.approx([30, 50], abs=.05)


def viewer(raw, cfg, **selection):
    """The older TGA viewer. Its rows count from 0."""
    settings = old_viewer.Settings(encoding="utf-8", delimiter=",", decimal_mark=".", header_rows=1, temperature_unit="C", mass_unit="mg", reference_mass_mg="10", **cfg)
    parsed = old_viewer.parse_source(raw, settings)
    return old_viewer.analyze_source(parsed, old_viewer.selection_adapter.validate_python({"source_token": parsed[5]["source_token"], **selection}))["result"]


def number(v):
    from fractions import Fraction
    return float(Fraction(v)) if isinstance(v, str) else float(v["value"] if isinstance(v, dict) else v)


@pytest.mark.parametrize("policy,legacy", [("after_baseline_end_to_loss_end", False), ("legacy_baseline_start_to_loss_end", True)])
def test_two_line_onset_same_as_the_older_viewer(policy, legacy):
    src = example("th02/TGA-One.csv")
    raw = ("t,m\n" + "\n".join(f"{t:g},{m!r}" for t, m in rows_of(src, (0, 2)))).encode()
    a, b = span(120, 200), span(290, 310)
    r = tga.run(src, curve(src, percent=False), task("tangent", a=a, b=b, legacy_bounds=legacy))
    old = viewer(raw, {"gas_mode": "constant", "gas": "Nitrogen"}, method="onset", baseline=[x - 3 for x in a], loss=[x - 3 for x in b], bounds_policy=policy)
    assert value(r, "Extrapolated onset") == pytest.approx(number(old["onset_temperature_c"]), abs=1e-9)
    assert ("Legacy rule" in r["report"]["definition"]) is legacy
    if not legacy:
        assert r["report"]["conditions"].get("onset_bounds") is None


def test_legacy_rule_accepts_what_the_present_rule_refuses():
    # The mass begins to fall inside the baseline interval, so both lines meet there.
    rows = [(100 + 2 * i, 10 if i < 30 else 10 - .1 * (i - 30)) for i in range(101)]
    src = source("Early.csv", ("Temperature,Mass\n°C,mg\n" + "\n".join(f"{t},{m:.4f}" for t, m in rows)).encode())
    c = curve(src, {"t": (0, "°C"), "mass": (1, "mg")}, percent=False)
    t = task("tangent", (3, 103), a=[3, 34], b=[60, 90])
    assert "outside the range where an onset is accepted" in tga.refusal("run", {"source": src, "curve": c, "task": t})
    onset = value(tga.run(src, c, {**t, "legacy_bounds": True}), "Extrapolated onset")
    assert 155 < onset < 162


def gas_file(change=101, empty=None):
    names = ["Nitrogen" if i < change else "Air" for i in range(201)]
    if empty is not None:
        names[empty] = ""
    rows = rows_of(example("th02/TGA-One.csv"), (0, 2))
    return source("Gas.csv", ("Temperature,Mass,Gas\n°C,mg,\n" + "\n".join(f"{t:g},{m!r},{g}" for (t, m), g in zip(rows, names))).encode())


def test_the_atmosphere_is_read_row_by_row():
    src = gas_file()
    c = curve(src, {"t": (0, "°C"), "mass": (1, "mg")}, gas="", gas_column=2)
    v = tga.post("view", {"source": src, "curve": c}).json()
    assert v["gases"] == [{"gas": "Nitrogen", "first": 3, "last": 103}, {"gas": "Air", "first": 104, "last": 203}]
    said = tga.refusal("run", {"source": src, "curve": c, "task": task("mass")})
    assert "changes from Nitrogen to Air at file row 104" in said
    r = tga.run(src, c, task("mass", (3, 103), thresholds=[5]))
    assert r["report"]["conditions"]["atmosphere"] == "Nitrogen" or "Nitrogen" in str(r["report"]["conditions"])
    assert value(r, "T5%") == pytest.approx(272.172, abs=.001)
    gap = gas_file(empty=10)
    assert "No atmosphere is stated for file row 13" in tga.refusal("run", {"source": gap, "curve": curve(gap, {"t": (0, "°C"), "mass": (1, "mg")}, gas="", gas_column=2), "task": task("mass", (3, 103))})
    # The older viewer refuses the same interval
    raw = "\n".join(["t,m,g", *(f"{t:g},{m!r},{'Nitrogen' if i < 101 else 'Air'}" for i, (t, m) in enumerate(rows_of(example("th02/TGA-One.csv"), (0, 2))))]).encode()
    with pytest.raises(Exception):
        viewer(raw, {"gas_mode": "column", "gas": ""}, method="steps", windows=[[50, 150]])
    assert viewer(raw, {"gas_mode": "column", "gas": ""}, method="steps", windows=[[50, 90]])["valid"]


def test_percent_without_an_initial_mass_gives_no_mg():
    rows = [(t, m * 10) for t, m in rows_of(example("th02/TGA-One.csv"), (0, 2))]
    src = source("Percent.csv", ("Temperature,Weight\n°C,%\n" + "\n".join(f"{t:g},{m!r}" for t, m in rows)).encode())
    c = curve(src, {"t": (0, "°C"), "mass": (1, "%")}, reference="unknown")
    r = tga.run(src, c, task("mass"))
    assert value(r, "T5%") == pytest.approx(272.172, abs=.001)
    assert "mg" not in {m["unit"] for m in r["report"]["metrics"]} and "_mg" not in str(r["report"])
    assert any("initial mass is not known" in w for w in r["warnings"])
    known = tga.run(src, {**c, "reference": "mass", "reference_mass": 10}, task("mass"))
    assert value(known, "Final mass") == pytest.approx(rows_of(example("th02/TGA-One.csv"), (0, 2))[-1][1])
    doc = tga.document(src, c, [task("mass")])
    assert tga.post("open", tga.post("save", doc).content).json()["analysis"] == doc["analysis"]
    assert "instrument took as 100 %" in tga.refusal("run", {"source": src, "curve": {**c, "reference": ""}, "task": task("mass")})


def test_save_open_figure_and_tables():
    src = example("th02/TGA-One.csv")
    tasks = [task("mass", key="m"), task("dtg", key="d"), task("maxdtg", key="o", a=span(120, 200), b=span(250, 350))]
    doc = tga.document(src, curve(src), tasks)
    assert tga.post("open", tga.post("save", doc).content).json()["analysis"] == doc["analysis"]
    figure = {**STYLE, "plot": "both", "marks": "mass", "show_values": True, "axes": {"x": AXIS, "y": AXIS}, "dtg_axis": AXIS, "curves": {"c": LOOK}}
    panel, notes = v3.panels(v3.Tga(**doc["analysis"]), v3.Figure(**figure))
    assert set(panel[0]["axes"]) == {"x", "y1", "y2"} and panel[0]["traces"][0]["label"] == "Material A, T5% = 272.2 °C"
    assert "Material A · Atmosphere: Nitrogen." in notes
    body = {"analysis": doc["analysis"], "source_names": {}, "figure": figure}
    for plot in ("mass", "dtg", "both"):
        assert tga.post("figure/preview", {**body, "figure": {**figure, "plot": plot}}).json()["image"].startswith("data:image/")
    assert tga.post("figure", {**body, "format": "svg", "dpi": 600}).content[:200].count(b"<")
    table = tga.table("results", doc)
    assert {r["analysis"] for r in table} == {"Mass loss and residue", "Calculated DTG", "Onset, tangent at the DTG peak"} and {r["atmosphere"] for r in table} == {"Nitrogen"}
    assert {r["signal"] for r in tga.table("curves", doc)} >= {"Mass remaining"}
    doc["analysis"]["results"]["d"]["report"]["metrics"][0]["value"] += 1
    tga.post("save", doc, 422)


def test_refusals_say_what_to_do():
    src = example("th02/TGA-One.csv")
    c = curve(src)
    ask = lambda c=c, **t: tga.refusal("run", {"source": src, "curve": c, "task": task(t.pop("method", "mass"), **t)})
    assert ask({**c, "gas": " "}) == "Enter the atmosphere"
    assert "100 %" in ask({**c, "reference": ""})
    assert "which sign" in ask(method="supplied")
    assert "baseline interval" in ask(method="tangent")
    assert "different column" in ask({**c, "gas_column": 2})
    assert hashlib.sha256(b"").hexdigest() not in str(c)


def test_measured_mass_needs_no_reference_atmosphere_or_confirmation():
    src = example("th02/TGA-One.csv")
    for open_choice in ({"reference": ""}, {"reference": "row"}, {"reference": "mass"}):
        c = curve(src, gas="", confirmed=False, **open_choice)
        shown = tga.post("view", {"source": src, "curve": c}).json()
        assert shown["curves"][0]["unit"] == "mg" and shown["curves"][0]["y"] == [r[0] for r in rows_of(src, (2,))]
        figure = {**STYLE, "plot": "mass", "marks": "none", "show_values": True, "axes": {"x": AXIS, "y": AXIS}, "dtg_axis": AXIS, "curves": {"c": LOOK}}
        notes = tga.post("figure/preview", {"analysis": {"curves": [c], "views": {"c": shown}}, "figure": figure}).json()["notes"]
        assert any("not stated" in n for n in notes) and any("not confirmed" in n for n in notes)
        assert "Confirm" in tga.refusal("run", {"source": src, "curve": c, "task": task("mass")})
