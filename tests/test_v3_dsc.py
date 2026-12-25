"""DSC in VitriFit 3: the numbers of 2.1 and the known answers, one file that reopens as it was, and refusals that name the file row."""
import copy

import pytest

from tests.thermal_v3 import AXIS, LOOK, STYLE, Kind, dataset, example, pick, rows_of, source, value, values
from vitrifit2 import numeric_thermal as nt
from vitrifit3 import thermal
from vitrifit3.methods import dsc as v3

dsc = Kind("dsc")
RATE = {"energy": True, "rate": 10, "rate_unit": "°C/min"}


def curve(src, unit="mW", **more):
    return {"id": "c", "name": "Material A", "pick": more.pop("pick", None) or pick(src, {"t": (0, "°C"), "heat": (1, unit)}), "evidence": [], "doubts": [], "confirmed": True,
            "sign": "endo-up", "mass": 10, "mass_unit": "mg", "per_gram": False, "advancing_only": False, "rate": None, "rate_unit": "°C/min",
            "min_span_c": 5, "reversal_c": 1, **more}


def task(method, region, key="t", **more):
    return {"id": key, "curve": "c", "method": method, "direction": "heating", "region": region, "a": None, "b": None, "c": None, "inflection_c": None,
            "energy": False, "rate": None, "rate_unit": "°C/min", "baseline": method not in ("step", "cycles"), "passes": [], "passes_confirmed": False, **more}


def at(src, *temperatures, first=3, last=None):
    """File rows of these temperatures."""
    rows = rows_of(src)[first - 3:last and last - 2]
    return [first + min(range(len(rows)), key=lambda i: abs(rows[i][0] - t)) for t in temperatures]


def step(src, key="t", **more):
    return task("step", at(src, 30, 130), key, a=at(src, 35, 55), b=at(src, 105, 125), **{**RATE, **more})


def test_glass_transition_same_as_21_and_known():
    src = example("th01/DSC-Step.csv")
    t = step(src)
    r = dsc.run(src, curve(src), t)
    assert value(r, "Tg midpoint") == pytest.approx(80, abs=1e-6)
    assert value(r, "Step") == pytest.approx(1, abs=1e-6)
    assert value(r, "Apparent ΔCp") == pytest.approx(.6, abs=1e-6)
    move = lambda span: [i - 2 for i in span]
    old = nt.analyze(dataset([("t", "°C", "Temperature"), ("q", "mW", "Heat flow")], rows_of(src)), {
        "method": "step", "columns": {"t": "t", "heat": "q"}, "direction": "heating", "first": t["region"][0] - 2, "last": t["region"][1] - 2, "sign": "endo-up",
        "a": move(t["a"]), "b": move(t["b"]), "energy": True, "rate": {"value": 10, "unit": "°C/min"}, "mass": {"value": 10, "unit": "mg"}})
    assert values(r["report"]) == values(old)
    assert r["omitted"] == []


@pytest.mark.parametrize("name,method,direction,span,peak,energy", [
    ("Melt", "melting", "heating", (65, 135), "Melting peak", 180), ("Cooling", "crystallization", "cooling", (135, 65), "Crystallization peak", -180)])
def test_peaks_same_as_21_and_known(name, method, direction, span, peak, energy):
    src = example(f"th01/DSC-{name}.csv")
    t = task(method, at(src, *span), direction=direction, **RATE)
    r = dsc.run(src, curve(src, "W/g", mass=None), t)
    assert value(r, peak) == 100
    assert value(r, "Window ΔH") == pytest.approx(energy, rel=.01)
    old = nt.analyze(dataset([("t", "°C", "Temperature"), ("q", "W/g", "Mass-normalized heat flow")], rows_of(src)), {
        "method": method, "columns": {"t": "t", "heat": "q"}, "direction": direction, "first": t["region"][0] - 2, "last": t["region"][1] - 2, "sign": "endo-up",
        "energy": True, "baseline": "endpoint_chord", "rate": {"value": 10, "unit": "°C/min"}})
    assert values(r["report"]) == values(old)


def test_scans_of_one_file_are_told_apart():
    src = example("th05/DSC-Cycles.csv")
    c = curve(src, mass=5, per_gram=True)
    v = dsc.post("view", {"source": src, "curve": c}).json()
    assert [(p["label"], p["first"], p["last"]) for p in v["passes"]] == [("First heating", 3, 443), ("First cooling", 444, 883), ("Second heating", 884, 1323)]
    assert v["curves"][0]["unit"] == "W/g" and v["curves"][0]["y"][0] == pytest.approx(rows_of(src)[0][1] / 5)
    for p in v["passes"]:
        turn = (lambda *t: at(src, *(reversed(t) if p["direction"] == "cooling" else t), first=p["first"], last=p["last"]))
        lines = [turn(20, 50), turn(70, 100)]
        if p["direction"] == "cooling":
            lines.reverse()
        r = dsc.run(src, c, task("step", [p["first"], p["last"]], direction=p["direction"], a=lines[0], b=lines[1], **RATE))
        assert value(r, "Tg midpoint") == pytest.approx(60, abs=.05)
        assert value(r, "Apparent ΔCp") == pytest.approx(.3, rel=.01)
    named = task("cycles", [3, 1323], passes=[[p["first"], p["last"]] for p in v["passes"]])
    assert "confirm" in dsc.refusal("run", {"source": src, "curve": c, "task": named})
    assert len(dsc.run(src, c, {**named, "passes_confirmed": True})["report"]["metrics"]) == 6


def rounded():
    """The step example with a temperature that repeats, as an export with few digits writes it."""
    rows = [r for x in rows_of(example("th01/DSC-Step.csv")) for r in (x, x)]
    return source("Rounded.csv", ("Temperature,Heat flow\n°C,mW\n" + "\n".join(f"{t:g},{q!r}" for t, q in rows)).encode())


def test_rows_are_left_out_only_by_choice_and_counted():
    src = rounded()
    c = curve(src)
    t = step(src)
    said = dsc.refusal("run", {"source": src, "curve": c, "task": t})
    assert said.startswith("The temperature repeats or turns back in") and f"file row {t['region'][0] + 1}." in said
    r = dsc.run(src, {**c, "advancing_only": True}, t)
    assert value(r, "Tg midpoint") == pytest.approx(80, abs=1e-6)
    assert len(r["omitted"]) == 100 and any(w.startswith("100 row(s)") for w in r["warnings"])
    # 2.1 with the same rows
    first, kept = t["region"][0], [i for i in range(t["region"][0], t["region"][1] + 1) if i not in r["omitted"]]
    all_rows = rows_of(src)
    local = lambda span: [sum(k < span[0] for k in kept) + 1, sum(k <= span[1] for k in kept)]
    old = nt.analyze(dataset([("t", "°C", "Temperature"), ("q", "mW", "Heat flow")], [all_rows[i - 3] for i in kept]), {
        "method": "step", "columns": {"t": "t", "heat": "q"}, "direction": "heating", "first": 1, "last": len(kept), "sign": "endo-up", "a": local(t["a"]), "b": local(t["b"]),
        "energy": True, "rate": {"value": 10, "unit": "°C/min"}, "mass": {"value": 10, "unit": "mg"}})
    assert values(r["report"]) == values(old) and first == kept[0]
    # The saved result is checked with the rows left out, and the CSV names rows of the file
    doc = dsc.document(src, {**c, "advancing_only": True}, [t])
    assert dsc.post("open", dsc.post("save", doc).content).json()["analysis"] == doc["analysis"]
    assert dsc.table("results", doc)[0]["rows_left_out"] == "100"


def test_save_open_figure_and_tables():
    src = example("th01/DSC-Step.csv")
    doc = dsc.document(src, curve(src), [step(src, inflection_c=1)])
    saved = dsc.post("save", doc).content
    again = dsc.post("open", saved).json()
    assert again["analysis"] == doc["analysis"] and again["notes"] == []
    figure = {**STYLE, "offset": 0, "show_constructions": True, "show_values": True, "axes": {"x": AXIS, "y": AXIS}, "curves": {"c:0": LOOK}}
    panel, notes = v3.panels(v3.Dsc(**doc["analysis"]), v3.Figure(**figure))
    lines = [t for t in panel[0]["traces"] if t["role"] == "baseline"]
    assert len(lines) >= 2 and all(34.9 <= x <= 125.1 for t in lines for x in t["x"])  # between the two intervals, not over the range
    pre = next(t for t in lines if t["y"][0] == pytest.approx(t["y"][1], abs=1e-6))
    assert pre["y"][0] == pytest.approx(1, abs=1e-6)
    assert panel[0]["traces"][0]["label"] == "Material A, Tg = 80.0 °C" and notes == []
    body = {"analysis": doc["analysis"], "source_names": {}, "figure": figure}
    assert dsc.post("figure/preview", body).json()["image"].startswith("data:image/")
    assert dsc.post("figure", {**body, "format": "pdf", "dpi": 600}).content.startswith(b"%PDF")
    table = dsc.table("results", doc)
    assert float(next(r for r in table if r["result"] == "Tg midpoint")["value"]) == pytest.approx(80, abs=1e-6)
    assert dsc.table("curves", doc)[0]["file_row"] == "3"


def test_a_stale_result_stays_out_of_figure_and_table():
    src = example("th01/DSC-Step.csv")
    doc = dsc.document(src, curve(src), [step(src)])
    doc["analysis"]["curves"][0]["mass"] = 11
    assert "no current result" in dsc.refusal("export/results", {"analysis": doc["analysis"], "source_names": {}})
    dsc.post("open", dsc.post("save", doc).content)


@pytest.mark.parametrize("damage", [
    lambda a: a["results"]["t"]["report"]["metrics"][0].update(value=81),
    lambda a: a["results"]["t"]["request"]["curve"].update(mass=20),
    lambda a: a["results"]["t"]["warnings"].pop(),
    lambda a: a["views"]["c"]["curves"][0]["y"].__setitem__(5, 9),
    lambda a: a["results"].update(other=a["results"]["t"]),
    lambda a: a["curves"].append(a["curves"][0]),
])
def test_a_damaged_file_is_refused(damage):
    src = example("th01/DSC-Step.csv")
    doc = dsc.document(src, curve(src), [step(src)])
    damage(doc["analysis"])
    dsc.post("save", doc, 422)


def test_refusals_say_what_to_do():
    src = example("th01/DSC-Step.csv")
    c, t = curve(src), step(src)
    ask = lambda c=c, t=t: dsc.refusal("run", {"source": src, "curve": c, "task": t})
    assert "Confirm the columns" in ask({**c, "confirmed": False})
    assert "sample mass" in ask({**c, "mass": None})
    assert "scan rate" in ask(t={**t, "rate": None})
    assert "baseline after the step" in ask(t={**t, "b": None})
    assert "outside the rows" in ask(t={**t, "region": [1, 100]})
    assert "endotherm" in ask({**c, "sign": ""})
    same = copy.deepcopy(c)
    same["pick"]["columns"]["heat"]["at"] = 0
    assert "different column" in ask(same)


def test_a_long_curve_is_drawn_with_its_extremes():
    n = 50_000
    y = [0.] * n
    y[31_234], y[40_001], y[20_000] = 5., -3., None
    x, drawn, rows = thermal.thinned([i / 100 for i in range(n)], y, list(range(1, n + 1)))
    assert len(x) <= thermal.MAX_DRAWN * 1.3 and x == sorted(x)
    assert max(v for v in drawn if v is not None) == 5 and rows[drawn.index(5.)] == 31_235 and -3. in drawn and None in drawn
