"""Tensile tests in VitriFit 3: the numbers of the 2.1 studio, known answers, a file that reopens as it was, and refusals."""
import base64
import copy
import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from vitrifit3.api import app
from vitrifit_dma import synthetic, tensile, tensile_compare
from vitrifit_dma import tensile_mechanics as tm
from vitrifit_dma.workspace import Workspace

client = TestClient(app)
WINDOW = {"strain_low": .005, "strain_high": .03}
SIZE = {"width_mm": 5.0, "thickness_mm": .5, "length_mm": 20.0}
MECHANICS = {"corrections": {"compliance": {"value": .01, "unit": "mm/N", "signal": "crosshead", "already_applied": False}, "strain_zero": None, "stress_zero": None,
                             "toe": True},
             "secant": {"strain_a": 0.0, "strain_b": .02, "reference": "curve"}, "tangent": {"strain_center": .02, "half_width": .01},
             "offset_yield": {"offset": .002}, "observed_yield": {"min_drop": .05, "unit": "MPa"}}


def post(path, body, status=200):
    r = client.post(f"/api/{'' if path in ('read', 'save', 'open') else 'tensile/'}{path}", json=body)
    assert r.status_code == status, r.text
    return r


def source(name, text):
    return {"name": name, "base64": base64.b64encode(text.encode()).decode()}


def sha(src):
    return hashlib.sha256(base64.b64decode(src["base64"])).hexdigest()


def curve(**more):
    data = synthetic.tensile(**{"strain_break": .6, **more})
    return synthetic.tensile_to_csv(data, columns="full"), int(data["break_index"]) + 2  # row 1 holds the names


def specimen(src, break_row, key="s1", name="A1", **more):
    pick = {"source": sha(src), "first_row": 2, "last_row": base64.b64decode(src["base64"]).count(b"\n"), "stress_from": "force", "stress_column": 1,
            "stress_unit": "N", "strain_from": "length", "strain_column": 2, "strain_unit": "mm", **more.pop("pick", {})}
    return {"id": key, "name": name, "material": "Material A", "pick": pick, **SIZE, "modulus": WINDOW, "break_row": break_row, "confirmed": True, **more}


def analysis(*pairs, **more):
    measures = more.get("measures", {})
    found = {s["id"]: post("analyze", {"source": src, "specimen": s, "measures": measures}).json() for src, s in pairs}
    return {"specimens": [s for _, s in pairs], "results": found, **more}


def by_browser(value):
    if isinstance(value, dict):
        return {k: by_browser(v) for k, v in value.items()}
    if isinstance(value, list):
        return [by_browser(v) for v in value]
    return int(value) if isinstance(value, float) and value.is_integer() else value


def studio(*curves, mechanics=None, measures=None, sources=None):
    """The same data in the 2.1 studio."""
    ws = Workspace()
    ts = ws.tensile
    for i, (text, row) in enumerate(curves, 1):
        s = ts.add_sample(text.encode(), filename=f"a{i}.csv", label=f"A{i}", mapping={"force": 1, "length": 2, "displacement": 3, "stress": 4, "strain": 5},
                          units={"force": "N", "length": "mm", "displacement": "mm", "stress": "MPa", "strain": "%"},
                          options={"encoding": "utf-8", "delimiter": ",", "decimal": ".", "skip_lines": 0, "header_rows": 1},
                          geometry={"width_mm": 5.0, "thickness_mm": .5, "gauge_length_mm": 20.0}, sources=sources or {"stress": "force", "strain": "length"},
                          material="Material A")
        ts.set_recipe(s["sample_id"], {"modulus": WINDOW, "break_row_id": f"line-{row}"})
        if mechanics:
            ts.set_mechanics(s["sample_id"], copy.deepcopy(mechanics))
    if measures:
        ts.set_measures(measures)
    return ws


def values(items):
    return {i["label"]: (i.get("value"), i["unit"], i["valid"], i["reason"]) for i in items}


ONE, TWO = curve(yield_mpa=4.0, noise=.005, seed=1), curve(yield_mpa=4.4, e_mpa=55.0, strain_break=.7, noise=.005, seed=2)


@pytest.mark.parametrize("measures", [{}, {"strain": "true", "stress": "true"}])
@pytest.mark.parametrize("sources,pick", [
    ({"stress": "force", "strain": "length"}, {}),
    ({"stress": "stress", "strain": "strain"}, {"stress_from": "stress", "stress_column": 4, "stress_unit": "MPa", "strain_from": "strain",
                                                "strain_column": 5, "strain_unit": "%"}),
    ({"stress": "force", "strain": "displacement"}, {"strain_from": "displacement", "strain_column": 3})])
def test_same_numbers_as_21(measures, sources, pick):
    src = source("a.csv", ONE[0])
    new = analysis((src, specimen(src, ONE[1], pick=pick)), measures=measures)["results"]["s1"]
    old = next(iter(studio(ONE, measures=measures, sources=sources).tensile.samples.values()))
    assert values(new["raw"]["items"]) == values(old["analysis"]["items"])
    assert new["raw"]["curve"]["strain"] == old["trace"]["strain"] and new["raw"]["curve"]["stress_pa"] == old["trace"]["stress_pa"]
    assert new["corrected"] is None


def test_further_methods_and_corrections_as_in_21():
    src = source("a.csv", ONE[0])
    new = analysis((src, specimen(src, ONE[1], mechanics=MECHANICS)))["results"]["s1"]
    old = next(iter(studio(ONE, mechanics=MECHANICS).tensile.samples.values()))
    old = tm.analyze(old["trace"], old["recipe"], old["mechanics"])
    assert values(new["raw"]["methods"]) == values(old["raw"]["methods"]) and len(new["raw"]["methods"]) == 4
    assert values(new["corrected"]["items"]) == values(old["corrected"]["analysis"]["items"])
    assert values(new["corrected"]["methods"]) == values(old["corrected"]["methods"])
    assert [h["kind"] for h in new["corrected"]["history"]] == ["compliance", "toe"]


def test_known_answers():
    text, row = curve(e_mpa=50.0, kink_strain=.04, hardening_mpa=5.0)
    src = source("a.csv", text)
    found = {i["quantity"]: i["value"] for i in analysis((src, specimen(src, row)))["results"]["s1"]["raw"]["items"]}
    top = 2 + 5 * .56  # MPa: 50 · 0.04, then 5 · (0.6 − 0.04)
    assert found["young_modulus"] == pytest.approx(50e6, rel=1e-9)
    assert found["tensile_strength"] == pytest.approx(top * 1e6, rel=1e-9) and found["strain_at_break"] == pytest.approx(.6, rel=1e-9)
    assert found["toughness"] == pytest.approx((.5 * 2 * .04 + .5 * (2 + top) * .56) * 1e6, rel=1e-9)


@pytest.mark.parametrize("kind,text", [("engineering", "Stress is engineering stress, force / initial cross-section."), ("true", "Stress is the true stress σ(1 + ε) at constant volume.")])
def test_the_figure_says_which_stress_it_shows(kind, text):
    from vitrifit3.methods.tensile import figures, specimens
    src = source("a.csv", ONE[0])
    a = specimens.Tensile(**analysis((src, specimen(src, ONE[1])), measures={"stress": kind}))
    axes = {"x": {"title": "Strain"}, "y": {"title": "Stress"}}
    fig = figures.Figure(width_mm=84, height_mm=70, font="DejaVu Sans", label_size=8, tick_size=7, legend_size=6, line_width=1, marker_size=3, curve_axes=axes,
                         bar_axes=axes, specimens={"s1": {"color": "#000000", "label": "A1"}})
    assert text in figures.panels(a, fig)[1]


def test_nothing_is_chosen_for_the_researcher():
    src = source("a.csv", ONE[0])
    found = {i["quantity"]: i for i in analysis((src, specimen(src, None, modulus=None)))["results"]["s1"]["raw"]["items"]}
    assert "young_modulus" not in found and not found["strain_at_break"]["valid"] and not found["toughness"]["valid"]
    assert "No break point selected" in found["tensile_strength"]["warnings"][0]


def test_save_reopen_and_damage():
    src = source("a.csv", ONE[0])
    doc = by_browser({"kind": "tensile", "sources": {sha(src): src}, "figure": {},
                      "analysis": analysis((src, specimen(src, ONE[1], mechanics=MECHANICS)), basis="corrected")})
    opened = client.post("/api/open", content=post("save", doc).content).json()
    assert opened["analysis"]["results"] == doc["analysis"]["results"]
    text = post("export/results", {"analysis": opened["analysis"], "source_names": {sha(src): "a.csv"}}).text
    assert "basis: corrected: compliance, toe" in text and "a.csv" in text
    for change in (lambda r: r["raw"]["items"][0].update(value=99), lambda r: r["corrected"]["curve"]["stress_pa"].__setitem__(3, 1.0)):
        bad = copy.deepcopy(doc)
        change(bad["analysis"]["results"]["s1"])
        assert "does not match its data" in post("save", bad, 422).json()["detail"]
    bad = copy.deepcopy(doc)
    bad["analysis"]["specimens"][0]["mechanics"]["unknown"] = 1
    assert "Unknown mechanics keys" in post("save", bad, 422).json()["detail"]


def test_only_like_values_are_averaged():
    one, two = source("a.csv", ONE[0]), source("b.csv", TWO[0])
    a = analysis((one, specimen(one, ONE[1])), (two, specimen(two, TWO[1], "s2", "A2")))
    e = [m for m in post("summary", {"analysis": a}).json()["means"] if m["label"] == "E"]
    x, y = (values(a["results"][k]["raw"]["items"])["E"][0] for k in ("s1", "s2"))
    assert len(e) == 1 and e[0]["n"] == 2 and e[0]["mean"] == pytest.approx((x + y) / 2) and e[0]["sd"] == pytest.approx(abs(x - y) / 2 ** .5)
    a = analysis((one, specimen(one, ONE[1])), (two, specimen(two, TWO[1], "s2", "A2", modulus={"strain_low": .005, "strain_high": .02})))
    e = [m for m in post("summary", {"analysis": a}).json()["means"] if m["label"] == "E"]
    assert [m["n"] for m in e] == [1, 1] and e[0]["not_pooled"][0]["name"] == "A2"
    assert "different settings" in post("figure/preview", {"analysis": a, "figure": {**FIGURE, "plot": "bars", "bar": "E"}}, 422).json()["detail"]


def test_means_are_those_of_the_21_comparison():
    ws = studio(ONE, TWO)
    old = tensile_compare.compare_monotonic(ws.tensile, averaging=True)["groups"]
    one, two = source("a.csv", ONE[0]), source("b.csv", TWO[0])
    new = post("summary", {"analysis": analysis((one, specimen(one, ONE[1])), (two, specimen(two, TWO[1], "s2", "A2")))}).json()
    assert {m["label"]: (m["mean"], m["sd"], m["n"]) for m in new["means"]} == {g["symbol"]: (g["mean"], g["sd"], g["n"]) for g in old}
    used = ws.tensile.representatives()[0]
    assert new["representatives"][0]["used"] == {"A1": "s1", "A2": "s2"}[used["used_label"]]


def test_a_chosen_crossing_keeps_what_it_was_chosen_from():
    text, row = curve(e_mpa=50.0, kink_strain=.04, hardening_mpa=5.0)
    src = source("a.csv", text)
    s = specimen(src, row, mechanics={"offset_yield": {"offset": .002, "choose": 0}})
    made = post("crossing", {"source": src, "specimen": s, "stored": None}).json()["mechanics"]
    assert made["offset_yield"]["selection"]["made_for"]["raw"]["rows"]
    s["mechanics"] = made
    found = values(analysis((src, s))["results"]["s1"]["raw"]["methods"])["σy (offset)"]
    # 50 (ε − 0.002) = 2 + 5 (ε − 0.04) gives ε = 0.042, so 2.0044 MPa at 0.0420
    strain = (2 - .2 + .1) / 45
    assert found[0] == pytest.approx((2 + 5 * (strain - .04)) * 1e6, rel=1e-3) and found[2]
    assert "crossing number" in post("crossing", {"source": src, "stored": None, "specimen": {**s, "mechanics": {"offset_yield": {
        "offset": .002, "choose": 7}}}}, 422).json()["detail"]


def test_refusals():
    src = source("a.csv", ONE[0])
    for change, says in (({"confirmed": False}, "Confirm the columns"), ({"width_mm": None}, "width and thickness"), ({"length_mm": None}, "gauge length"),
                         ({"pick": {"stress_unit": "lbf"}}, "Force unit"), ({"break_row": 9999}, "not in this test"), ({"excluded_rows": [9999]}, "outside this test"),
                         ({"pick": {"strain_column": 1}}, "own columns")):
        assert says in post("analyze", {"source": src, "specimen": specimen(src, change.pop("break_row", ONE[1]), **change)}, 422).json()["detail"], change
    lines = ONE[0].splitlines()
    lines[7] = lines[7].replace(lines[7].split(",")[1], "", 1)
    gap = source("a.csv", "\n".join(lines) + "\n")
    s = specimen(gap, ONE[1])
    assert post("unusable", {"source": gap, "specimen": s}).json()["found"] == [{"reason": "without a number", "rows": [8]}]
    post("analyze", {"source": gap, "specimen": s}, 422)
    assert 8 not in post("analyze", {"source": gap, "specimen": {**s, "excluded_rows": [8]}}).json()["raw"]["curve"]["rows"]


AXES = {"x": {"title": "Strain"}, "y": {"title": "Stress"}}
FIGURE = {"width_mm": 85, "height_mm": 70, "font": "DejaVu Sans", "label_size": 8, "tick_size": 7, "legend_size": 7, "line_width": 1.2, "marker_size": 5,
          "curve_axes": AXES, "bar_axes": AXES, "bar": "σmax", "specimens": {k: {"color": "#0f5c63", "label": k} for k in ("s1", "s2")}}


@pytest.mark.parametrize("plot,says", [("curves", "Crosses mark the break"), ("representative", "Representative specimen"), ("bars", "n = 2")])
def test_figures(plot, says):
    one, two = source("a.csv", ONE[0]), source("b.csv", TWO[0])
    a = analysis((one, specimen(one, ONE[1])), (two, specimen(two, TWO[1], "s2", "A2")))
    assert post("figure", {"analysis": a, "figure": {**FIGURE, "plot": plot}, "format": "svg"}).content.lstrip().startswith(b"<?xml")
    assert any(says in n for n in post("figure/preview", {"analysis": a, "figure": {**FIGURE, "plot": plot}}).json()["notes"])


@pytest.mark.parametrize("mechanics", [None, MECHANICS, {**MECHANICS, "corrections": {**MECHANICS["corrections"], "strain_zero": {"row_id": "line-4"}}}])
def test_a_21_project_opens_with_the_same_numbers(mechanics):
    ws = studio(ONE, TWO, mechanics=mechanics)
    ts = ws.tensile
    ts.set_groups(True, [{"name": "Material A", "members": list(ts.order), "representative": ts.order[1]}])
    found = client.post("/api/tensile/legacy", content=json.dumps(ws.to_project()).encode()).json()
    a = found["doc"]["analysis"]
    assert [s["name"] for s in a["specimens"]] == ["A1", "A2"] and a["representatives"] == {"Material A": a["specimens"][1]["id"]}
    for s, sid in zip(a["specimens"], ts.order):
        old = ts.samples[sid]
        assert values(a["results"][s["id"]]["raw"]["items"]) == values(old["analysis"]["items"])
        if mechanics:
            more = tm.analyze(old["trace"], old["recipe"], old["mechanics"])
            assert values(a["results"][s["id"]]["corrected"]["items"]) == values(more["corrected"]["analysis"]["items"])
    assert post("save", by_browser(found["doc"])).status_code == 200


def test_the_break_is_never_proposed():
    assert "No automatic detection" in client.get("/api/info").json()["methods"]["tensile"]["definitions"]["tensile_break_user_point_v1"]
    assert tensile.default_recipe()["break_row_id"] is None
