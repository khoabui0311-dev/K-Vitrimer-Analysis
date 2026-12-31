"""Loading cycles and the common strain window in VitriFit 3: the numbers of 2.1, known answers, refusals, and old projects."""
import copy
import json

import pytest
from tests.test_v3_tensile import ONE, TWO, analysis, by_browser, client, post, sha, source, specimen, studio

from vitrifit3.common import Source
from vitrifit3.methods.tensile import specimens
from vitrifit_dma import tensile_compare
from vitrifit_dma.tensile_cyclic import synthetic_cyclic_csv
from vitrifit_dma.workspace import Workspace

OPTIONS = {"encoding": "utf-8", "delimiter": ",", "decimal": ".", "skip_lines": 1, "header_rows": 1}
SIZE = {"width_mm": 4.0, "thickness_mm": 1.0, "length_mm": 20.0}
CORRECTIONS = {"compliance": {"value": .01, "unit": "mm/N", "signal": "crosshead", "already_applied": False}, "strain_zero": None, "stress_zero": {"value": 1.0, "unit": "kPa"}, "toe": False}
SETTINGS = {"reference_stress": {"value": 0.0, "unit": "MPa"}, "matched_strain": .4, "peak_strain_tolerance": .001}


def cyclic(src, key="c1", name="C1", recipe=None, **more):
    lines = post("read", src).json()["sheets"][0]["cells"]
    s = specimen(src, None, key, name, modulus=None, pick={"first_row": 3, "last_row": len(lines), "stress_column": 2, "strain_from": "displacement", "strain_column": 1,
                                                          "time_column": 0, "time_unit": "s"}, **more)
    return {"specimen": {**s, **SIZE}, "recipe": recipe or {}}


def confirmed(src, test, **settings):
    found = post("cyclic/propose", {"source": src, "test": test, "min_amplitude": .01}).json()
    cycles = [{k: c[k] for k in ("start_row", "peak_row", "end_row")} for c in found["cycles"]]
    return {**test, "recipe": {**SETTINGS, "cycles": cycles, **settings}}


def cyclic_analysis(*pairs, **more):
    return {"cyclic": [t for _, t in pairs], "cyclic_results": {t["specimen"]["id"]: post("cyclic/analyze", {"source": s, "test": t}).json() for s, t in pairs}, **more}


TEXTS = [synthetic_cyclic_csv(e_mpa=2.0, seed=1), synthetic_cyclic_csv(e_mpa=2.4, softening=.2, seed=2)]


def old_studio(corrections=None):
    ws = Workspace()
    for i, text in enumerate(TEXTS, 1):
        s = ws.tensile.cyclic.add_sample(text.encode(), filename=f"c{i}.csv", label=f"C{i}", mapping={"time": 0, "displacement": 1, "force": 2},
                                         units={"time": "s", "displacement": "mm", "force": "N"}, options=OPTIONS, material="Material A",
                                         geometry={"width_mm": 4.0, "thickness_mm": 1.0, "gauge_length_mm": 20.0}, sources={"stress": "force", "strain": "displacement"})
        found = ws.tensile.cyclic.propose(s["sample_id"], .01)
        ws.tensile.cyclic.set_recipe(s["sample_id"], {**SETTINGS, "cycles": [{k: c[k] for k in ("start_row", "peak_row", "end_row")} for c in found["cycles"]], "corrections": corrections})
    return ws


def both(**settings):
    srcs = [source(f"c{i}.csv", t) for i, t in enumerate(TEXTS, 1)]
    return srcs, cyclic_analysis(*((s, confirmed(s, cyclic(s, f"c{i}", f"C{i}"), **settings)) for i, s in enumerate(srcs, 1)))


@pytest.mark.parametrize("corrections", [None, CORRECTIONS])
def test_cycles_have_the_numbers_of_21(corrections):
    _, a = both(corrections=corrections)
    keys = ("cycle", "status", "peak_strain", "peak_stress", "loading_work", "unloading_work", "net_work", "loss_ratio", "duration_s", "warnings")
    for new, old in zip(a["cyclic_results"].values(), old_studio(corrections).tensile.cyclic.samples.values()):
        new, old = new["analysis"], old["analysis"]
        assert [[c[k] for k in keys] for c in new["cycles"]] == [[c[k] for k in keys] for c in old["cycles"]] and len(new["cycles"]) == 3
        assert new["series"] == old["series"] and new["basis"] == old["basis"] == ("corrected" if corrections else "raw")
        assert [c["residual_strain"].get("value") for c in new["cycles"]] == [c["residual_strain"].get("value") for c in old["cycles"]]


def test_a_cycle_known_answer():
    _, a = both()
    first = a["cyclic_results"]["c1"]["analysis"]["cycles"][0]
    # Loading 2 MPa · e · (1 + 0.3 e) up to e = 0.5: work = 2 (e²/2 + 0.1 e³)
    assert first["loading_work"] == pytest.approx(2e6 * (.125 + .1 * .125), rel=2e-4)
    assert first["residual_strain"]["value"] == pytest.approx(.04, abs=1e-6)


def test_no_cycle_before_the_researcher_confirms_it():
    src = source("c.csv", TEXTS[0])
    r = post("cyclic/analyze", {"source": src, "test": cyclic(src)}).json()
    assert r["analysis"]["cycles"] is None and "No cycles confirmed" in r["analysis"]["errors"][0] and r["curve"]["raw"]["strain"]
    bad = cyclic(src, recipe={"cycles": [{"start_row": "1", "peak_row": "70", "end_row": None}]})
    assert "not in this test" in post("cyclic/analyze", {"source": src, "test": bad}, 422).json()["detail"]


@pytest.mark.parametrize("cycle,target", [(1, None), (2, .5), (3, .5)])
def test_specimens_are_compared_as_in_21(cycle, target):
    _, a = both()
    a["cycle_compare"] = {"cycle": cycle, "target_peak_strain": target, "peak_tolerance": .001}
    new = post("summary", {"analysis": a}).json()["cyclic"]
    old = tensile_compare.compare_cyclic(old_studio().tensile.cyclic, cycle=cycle, target_peak_strain=target, peak_tolerance=.001, averaging=True)
    assert [(r["quantity"], r["value"], r["valid"]) for r in new["rows"]] == [(r["quantity"], r["value"], r["valid"]) for r in old["rows"]]
    assert [(g["quantity"], g["mean"], g["sd"], g["n"]) for g in new["means"]] == [(g["quantity"], g["mean"], g["sd"], g["n"]) for g in old["groups"]]
    assert len(new["excluded"]) == len(old["excluded"]) == (2 if cycle == 3 else 0)


@pytest.mark.parametrize("measures", [{}, {"strain": "true", "stress": "true"}])
def test_a_common_window_as_in_21(measures):
    window = {"strain_low": .05, "strain_high": .4}
    one, two = source("a.csv", ONE[0]), source("b.csv", TWO[0])
    a = analysis((one, specimen(one, ONE[1])), (two, specimen(two, TWO[1], "s2", "A2")), measures={**measures, "window": window})
    ts = studio(ONE, TWO, measures=measures).tensile
    old = tensile_compare.compare_monotonic(ts, window=window, averaging=True)
    new = [m["value"] for r in a["results"].values() for m in r["raw"]["methods"] if m["quantity"].startswith("window")]
    assert new == [r["value"] for r in old["rows"] if r["quantity"].startswith("window")] and len(new) == 8
    means = {m["quantity"]: (m["mean"], m["sd"], m["n"], m["parameters"]) for m in post("summary", {"analysis": a}).json()["means"]}
    assert {k: v for k, v in means.items() if k.startswith("window")} == {g["quantity"]: (g["mean"], g["sd"], g["n"], g["parameters"]) for g in old["groups"]
                                                                          if g["quantity"].startswith("window")}


def test_a_window_beyond_the_curve_is_not_extrapolated():
    one = source("a.csv", ONE[0])
    a = analysis((one, specimen(one, ONE[1])), measures={"window": {"strain_low": .05, "strain_high": 5.0}})
    item = next(m for m in a["results"]["s1"]["raw"]["methods"] if m["quantity"] == "window_work")
    assert not item["valid"] and "no extrapolation" in item["reason"]


def test_save_reopen_damage_tables_and_figure():
    srcs, a = both()
    doc = by_browser({"kind": "tensile", "sources": {sha(s): s for s in srcs}, "analysis": a, "figure": {}})
    opened = client.post("/api/open", content=post("save", doc).content).json()["analysis"]
    names = {sha(s): s["name"] for s in srcs}
    assert len(post("export/cycles", {"analysis": opened, "source_names": names}).text.splitlines()) == 7
    assert "W net / W load" in post("export/cycle_means", {"analysis": opened, "source_names": names}).text
    axes, look = {"x": {"title": "Strain"}, "y": {"title": "Stress"}}, {"color": "#0f5c63", "label": "A"}
    figure = {"width_mm": 84, "height_mm": 70, "font": "DejaVu Sans", "label_size": 8, "tick_size": 7, "legend_size": 6, "line_width": 1, "marker_size": 3, "plot": "cyclic",
              "curve_axes": axes, "bar_axes": axes, "specimens": {}, "cyclic": {"c1": look, "c2": look}}
    assert "engineering stress" in post("figure/preview", {"analysis": opened, "figure": figure}).json()["notes"][0]
    assert post("figure/preview", {"analysis": opened, "figure": {**figure, "only_cycle": 2}}).json()["notes"][0] == "Cycle 2 is drawn."
    bad = copy.deepcopy(doc)
    bad["analysis"]["cyclic_results"]["c1"]["analysis"]["cycles"][0]["net_work"] = 1
    assert "does not match its data" in post("save", bad, 422).json()["detail"]


@pytest.mark.parametrize("corrections", [None, CORRECTIONS])
def test_an_old_project_brings_its_cyclic_tests(corrections):
    r = client.post("/api/tensile/legacy", content=json.dumps(old_studio(corrections).to_project()).encode()).json()
    a = r["doc"]["analysis"]
    assert [c["specimen"]["name"] for c in a["cyclic"]] == ["C1", "C2"] and len(a["cyclic_results"]["c1"]["analysis"]["cycles"]) == 3
    assert not any("not taken over, because" in n for n in r["notes"]), r["notes"]
    post("save", r["doc"])


def test_a_file_from_before_these_methods_opens():
    """Files of the first version of tensile in 3.0 lack the new settings. Their results stay current."""
    src = source("a.csv", ONE[0])
    a = analysis((src, specimen(src, ONE[1])), measures={"strain": "engineering", "stress": "engineering"})
    record = a["results"]["s1"]
    raw = copy.deepcopy(record["raw"])
    del record["request"]["measures"]["window"], record["request"]["pick"]["time_column"], record["request"]["pick"]["time_unit"]
    record["result_digest"] = specimens._signature(record)
    opened = client.post("/api/open", content=post("save", by_browser({"kind": "tensile", "sources": {sha(src): src}, "analysis": a, "figure": {}})).content).json()["analysis"]
    assert opened["cyclic"] == [] and opened["measures"]["window"] is None and opened["results"]["s1"]["raw"] == raw
    new = specimens.Tensile(**opened)
    assert new.current().keys() == {"s1"} and not specimens.check(new, {sha(src): Source(**src)})


def test_a_peak_at_the_edge_of_the_tolerance_is_kept():
    def text(peak):
        up = [peak * i / 20 for i in range(21)]
        strain = up + up[-2:4:-1]
        return "time,displacement,force\ns,mm,N\n" + "".join(f"{i},{x:.6g},{x * (1 if i < 21 else .8):.6g}\n" for i, x in enumerate(strain))
    srcs = [source(f"e{i}.csv", text(peak)) for i, peak in enumerate((6.0, 5.6, 6.2), 1)]  # mm over 20 mm: 30, 28 and 31 %
    a = cyclic_analysis(*((s, confirmed(s, cyclic(s, f"c{i}", f"C{i}", material="M"))) for i, s in enumerate(srcs, 1)))
    a["cycle_compare"] = {"cycle": 1, "target_peak_strain": .29, "peak_tolerance": .01}
    found = post("summary", {"analysis": a}).json()["cyclic"]
    assert [x["name"] for x in found["excluded"]] == ["C3"] and "not within" in found["excluded"][0]["reason"]
    assert next(m for m in found["means"] if m["quantity"] == "peak_stress")["n"] == 2
