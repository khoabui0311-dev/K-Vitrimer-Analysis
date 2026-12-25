"""Library #69 in the app (DMA-PROTO-01, MECH-TENSILE-01): exact decimal limits, crossings, choices and outdated results.

Expected rows come from exact fractions of the typed decimals, expected values from closed forms. Synthetic data only."""
import copy
import hashlib
import json
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

from tests.test_dma_protocols import (HOLD60, HOLD_HEADER, HOLD_MAP, HOLD_UNITS, TEXT, _at, _temp_spec, _temp_ws, add_ramp, hold_rows,
                                hold_set, ramp_csv, table)
from vitrifit_dma import protocol_figure, protocols as P, tensile_compare as tc, tensile_cyclic, tensile_mechanics as tm
from vitrifit_dma.workspace import Workspace

VENDOR = Path(__file__).resolve().parents[1] / "vitrifit_dma" / "vendor"
EXACT = lambda v: Fraction(repr(float(v)))
OLD_RULES = "vitrifit-dma-protocols-1"


@pytest.mark.parametrize("pins, blob, sha", [
    ("protocol_pins.json", "5ae752ecae65f54104cd29b963c9db78e3af2665", "d72d79a4d725d831f97227e16e7a8bec4e75337a26b04eddce7142bcb6fd1f8e"),
    ("mechanics_pins.json", "4b5e83c963164f8ca44406c4e70a629001230ba9", "ba5f66efa3332e335842b3509e99ebedc9ac4e928031489e85bfa03117f462eb")])
def test_the_accepted_library_files_are_the_ones_used(pins, blob, sha):
    pin = next(iter(json.loads((VENDOR / pins).read_text("utf-8")).values()))
    data = (VENDOR / Path(pin["local"]).name).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() == blob == pin["blob"]
    assert hashlib.sha256(data).hexdigest() == sha == pin["sha256"]
    assert pin["commit"] == "256244236aae17645baef3b618c29299989c0cc4"
    if pins == "protocol_pins.json":
        assert (P.TOOL_PIN["commit"], P.TOOL_PIN["blob"]) == (pin["commit"], blob)


# ---------------------------------------------------------------- DMA holds

@pytest.mark.parametrize("unit", ["s", "min", "h"])
def test_decimal_hold_limits_take_exactly_their_rows(unit):
    times = [k / 10 for k in range(120)]
    ps, d, _ = hold_set(hold_rows(times))
    data = copy.deepcopy(d["data"])
    data["declared_units"]["time"] = unit
    rng = np.random.default_rng(3)
    for _ in range(60):
        start, length = int(rng.integers(0, 50)) / 10, int(rng.integers(5, 60)) / 10
        want = [i for i, t in enumerate(times) if EXACT(start) <= EXACT(t) <= EXACT(start) + EXACT(length)]
        r = P.analyze_hold(data, {**HOLD60, "start": start, "duration": length, "reference_time": start})
        assert [x["row_id"] for x in r["series"]] == [data["row_ids"][i] for i in want], (unit, start, length)
        assert r["end_of_hold"]["valid"] and r["end_of_hold"]["source_rows"] == [data["row_ids"][want[-1]]]
        assert r["end_of_hold"]["value"] == pytest.approx(1500e6 * (1 - 2e-3 * times[want[-1]]))


def test_a_time_that_is_reached_twice_is_told_or_withheld():
    ps, d, _ = hold_set(hold_rows([0, 10, 20, 5, 15, 25]))                       # 10 min is a row and is crossed again twice
    recipe = {**HOLD60, "duration": 25, "evaluation_times": [10]}
    r = P.analyze_hold(d["data"], recipe)
    e = r["evaluations"][0]
    assert e["valid"] and e["source_rows"] == ["line-3"] and e["value"] == pytest.approx(1470e6)
    assert e["also_crossed"] == [["line-4", "line-5"], ["line-5", "line-6"]]
    assert any("read at measured row line-3" in w and "line-4–line-5, line-5–line-6" in w for w in r["warnings"])
    e = P.analyze_hold(d["data"], {**recipe, "method": "linear_consecutive", "max_step": 20})["evaluations"][0]
    assert not e["valid"] and e["value"] is None and "crossed 3 times" in e["reason"]


def test_a_temperature_that_a_cycle_reaches_twice_is_told_in_the_comparison():
    ws = Workspace()
    ramp = [30, 40, 50, 60, 58, 62, 70, 80, 90, 100, 110, 120, 130, 140]          # one heating segment at a 5 °C threshold
    sid = add_ramp(ws, "Wiggle", ramp_csv([(ramp, 95, 100)]))["sample_id"]
    seg = P.cycle_segments(ws.samples[sid]["trace"], 5)[0]
    spec = {"reversal_threshold_c": 5, "entries": [{"sample_id": sid, "segment_index": 0, "row_id_start": seg["row_id_start"],
                                                    "row_id_end": seg["row_id_end"]}],
            "common_temperatures_c": [60], "method": "exact_row"}
    r = ws.protocols.compute(ws, "cycles", spec)
    assert r["rows"][0]["metrics"]["storage@60"]["also_crossed"]
    assert any("storage@60 °C" in w and "passes there again" in w for w in r["warnings"])
    m = ws.protocols.compute(ws, "cycles", {**spec, "method": "linear_consecutive", "max_step_c": 15})["rows"][0]["metrics"]["storage@60"]
    assert not m["valid"] and m["value"] is None


def test_partial_slope_and_warnings_reach_the_batch_and_its_csv():
    ws = Workspace()
    for name, times in (("A", [0, 10, 20, 30, 60]), ("B", [0, 15, 30, 45, 60])):
        ws.protocols.add_dataset(table(HOLD_HEADER, hold_rows(times)), filename=f"{name}.csv", label=name, mapping=HOLD_MAP,
                                 units=HOLD_UNITS, options=TEXT, modulus_kind="tensile")
    spec = _temp_spec("A", "B")
    spec["recipe"] = {**spec["recipe"], "slope_interval": [0, 30.5]}
    rep = ws.protocols.batch_preview(ws, {**spec, "temperature_tolerance_c": 1})
    assert all(any("cover 0 to 30 min of the requested 0 to 30.5 min" in w for w in r["warnings"]) for r in rep["rows"])
    assert P.batch_csv(rep).count("cover 0 to 30 min of the requested") >= 2


def test_ids_that_would_count_twice_or_name_nothing_are_refused():
    ws = _temp_ws(A=_at(150.0))
    with pytest.raises(P.ProtocolError, match="Chosen twice: A"):
        ws.protocols.batch_preview(ws, _temp_spec("A", "A"))
    with pytest.raises(P.ProtocolError, match="empty ID"):
        ws.protocols.batch_preview(ws, _temp_spec("A", " "))


# ---------------------------------------------------------------- windows per frequency

def frequencies(ws, names=("F1", "F2", "F3"), label=None):
    sources = []
    for name, f, tm_ in zip(names, (0.1, 1.0, 10.0), (90, 95, 100)):
        sid = add_ramp(ws, name, ramp_csv([(range(30, 160), tm_, tm_ + 5)]))["sample_id"]
        if label:
            ws.samples[sid]["label"] = ws.samples[sid]["trace"]["label"] = label
        sources.append({"sample_id": sid, "frequency": 1.0 if label else f, "frequency_unit": "Hz"})
    keys = [s["sample_id"] for s in sources]
    return keys, {"reversal_threshold_c": 5, "segment_index": 0, "studio_sources": sources,
                  "definitions": [{"kind": "tan_delta_peak", "label": "Tα", "t_low": 70, "t_high": 130}],
                  "arrhenius": {"model": "arrhenius_ln_f_inverse_t", "definition": "Tα", "points": keys}}


def test_windows_that_differ_between_frequencies_are_named_beside_the_fit():
    ws = Workspace()
    keys, spec = frequencies(ws)
    same = ws.protocols.compute(ws, "multifrequency", spec)["arrhenius"]
    assert same["valid"] and same["differing_choices"] == [] and not any("do not share" in w for w in same["warnings"])
    assert same["choices"][0] == {"definition": "Tα", "window from (°C)": 70, "window to (°C)": 130}
    other = ws.protocols.compute(ws, "multifrequency", {**spec, "overrides": {keys[2]: {"Tα": {"t_low": 80, "t_high": 130}}}})["arrhenius"]
    assert other["differing_choices"] == ["window from (°C)"] and any("do not share the same window from (°C)" in w for w in other["warnings"])
    assert other["value"] == same["value"]                                       # told, not changed: the windows are the researcher's
    a = ws.protocols.save(ws, "multifrequency", {**spec, "overrides": {keys[2]: {"Tα": {"t_low": 80, "t_high": 130}}}}, "f")
    assert b"differing_choices" in ws.protocols.export(ws, a["id"], "csv")[0]


def test_a_frequency_selected_twice_is_deferred_and_equal_names_are_told_apart():
    ws = Workspace()
    keys, spec = frequencies(ws)
    twice = {**spec, "arrhenius": {**spec["arrhenius"], "points": [*keys, keys[0]]}}
    a = ws.protocols.compute(ws, "multifrequency", twice)["arrhenius"]
    assert not a["valid"] and a["deferred"] and "selected twice" in a["reason"]
    ws = Workspace()
    keys, spec = frequencies(ws, label="Film")                                   # one name and one frequency three times
    a = ws.protocols.compute(ws, "multifrequency", spec)["arrhenius"]
    assert a["deferred"] and "Film" in str(a) and "not readable" not in a["reason"]


# ---------------------------------------------------------------- older projects: protocols

def older(ws):
    """The project as Owner Previews 1 to 4 wrote it: the rules are named once, not per analysis."""
    p = json.loads(json.dumps(ws.to_project()))
    p["protocols"]["protocol_version"] = OLD_RULES
    for a in p["protocols"]["analyses"]:
        a.pop("protocol_version")
    return p


def test_protocol_results_of_older_rules_are_withheld_until_confirmed():
    ws = _temp_ws(A=_at(150.0), B=_at(150.0))
    ps = ws.protocols
    sid = add_ramp(ws, "R", ramp_csv([(range(30, 160), 95, 100)]))["sample_id"]
    ws.set_recipe(sid, {**ws.samples[sid]["recipe"], "peaks": [{"label": "Tα", "t_low": 70, "t_high": 130}]})
    seg = P.cycle_segments(ws.samples[sid]["trace"], 5)[0]
    entry = {"sample_id": sid, "segment_index": 0, "row_id_start": seg["row_id_start"], "row_id_end": seg["row_id_end"]}
    peak = {"reversal_threshold_c": 5, "entries": [entry], "transitions": [{"kind": "tan_delta_peak", "t_low": 70, "t_high": 130}]}
    hold = ps.save(ws, "hold", {"dataset_id": "A", "recipe": HOLD60}, "hold")["id"]
    pair = ps.save(ws, "batch", _temp_spec("A", "B"), "pair")["id"]
    at60 = ps.save(ws, "cycles", {**peak, "common_temperatures_c": [60], "method": "exact_row"}, "at 60")["id"]
    peaks = ps.save(ws, "cycles", peak, "peaks")["id"]
    ramp = ps.save(ws, "batch", {"kind": "ramp", "sample_ids": [sid], "recipe": ws.samples[sid]["recipe"], "expected_direction": "heating"}, "ramp")["id"]
    old = older(ws)
    new = Workspace()
    report = new.load_project(copy.deepcopy(old))
    outdated = {hold, pair, at60}
    assert {r["analysis_id"] for r in report if r.get("outdated")} == outdated and all(r["data_identical"] for r in report)
    state = {a["id"]: a for a in new.protocols.state(new)["analyses"]}
    assert {i for i, a in state.items() if a["stale_reason"]} == outdated and not state[peaks]["withheld_reason"] and not state[ramp]["withheld_reason"]
    for aid in outdated:
        view = new.protocols.view(new, aid)
        assert view["stale"] and view["result"] is None and OLD_RULES in view["stale_reason"]
        with pytest.raises(P.ProtocolError, match="Outdated"):
            new.protocols.export(new, aid, "csv")
    with pytest.raises(P.ProtocolError, match="Outdated"):
        protocol_figure.build(new.protocols, new, hold, "value")
    # Opening and saving again changes no record and keeps the mark.
    kept = json.loads(json.dumps(new.to_project()))
    assert [{k: v for k, v in a.items() if k != "protocol_version"} for a in kept["protocols"]["analyses"]] == old["protocols"]["analyses"]
    again = Workspace()
    again.load_project(kept)
    assert again.protocols.view(again, hold)["stale"]
    a = again.protocols.get(hold)
    again.protocols.save(again, a["kind"], a["spec"], a["name"], hold)           # Review & confirm
    assert not again.protocols.view(again, hold)["stale"] and again.protocols.view(again, pair)["stale"]
    last = Workspace()
    last.load_project(json.loads(json.dumps(again.to_project())))
    assert not last.protocols.view(last, hold)["stale"]


def test_a_hold_in_an_earlier_figure_is_marked_and_not_changed():
    from tests.test_final_21_figures import plot, render, trace
    def figure(version):
        t = {k: v for k, v in trace(0, [0, 1, 2], [3, 2, 1], role="raw").items() if k != "plot"}
        t["pin"] = {"source": "dma_protocols", "kind": "hold", "title": "Hold", "protocol_version": version}
        return {"kind": "workbook", "axes": plot([trace(0, [0, 1], [1, 2])])["axes"], "traces": [t]}
    before = figure(OLD_RULES)
    sent = copy.deepcopy(before)
    assert any(d.startswith("Outdated") for d in render(before)[1]["disclosures"]) and before["traces"][0]["x"] == sent["traces"][0]["x"]
    assert not any("Outdated" in d for d in render(figure(P.PROTOCOL_VERSION))[1]["disclosures"])


# ---------------------------------------------------------------- tensile

def specimen(ws, name="S1", step=Fraction(1, 200), n=160):
    e = [float(step * k) for k in range(n)]
    s = [20.0 * (1 - np.exp(-x / 0.15)) for x in e]                              # MPa, curved
    raw = ("strain (mm/mm),stress (MPa)\n" + "\n".join(f"{a!r},{float(b)!r}" for a, b in zip(e, s)) + "\n").encode()
    ws.tensile.add_sample(raw, filename=f"{name}.csv", label=name, mapping={"strain": 0, "stress": 1},
                          units={"strain": "mm/mm", "stress": "MPa"}, options=TEXT, geometry={}, sample_id=name)
    return e, s


def item(result, basis, quantity="tangent_modulus"):
    return next(i for i in result[basis]["methods"] if i["quantity"] == quantity)


def test_tangent_window_takes_exactly_its_rows_on_the_raw_and_the_corrected_curve():
    ws = Workspace()
    e, s = specimen(ws)
    shift = {"corrections": {"stress_zero": {"value": 0.5, "unit": "MPa"}}}
    rng = np.random.default_rng(4)
    for _ in range(40):
        centre, half = float(Fraction(int(rng.integers(12, 145)), 200)), float(Fraction(int(rng.integers(2, 10)), 200))
        want = [i for i, x in enumerate(e) if abs(EXACT(x) - EXACT(centre)) <= EXACT(half)]
        slope = np.polyfit([e[i] for i in want], [s[i] for i in want], 1)[0] * 1e6
        r = ws.tensile.set_mechanics("S1", {**shift, "tangent": {"strain_center": centre, "half_width": half}})
        for basis in ("raw", "corrected"):
            i = item(r, basis)
            assert (i["n"], i["first_row_id"], i["last_row_id"]) == (len(want), f"line-{want[0] + 2}", f"line-{want[-1] + 2}")
            assert i["value"] == pytest.approx(slope, rel=1e-9)


def test_tensile_values_of_older_rules_are_marked_until_applied_again():
    ws = Workspace()
    for name in ("S1", "S2"):
        specimen(ws, name)
    ws.tensile.set_mechanics("S1", {"tangent": {"strain_center": 0.1, "half_width": 0.02}, "corrections": {"strain_zero": {"value": 0.1, "unit": "%"}}})
    ws.tensile.set_mechanics("S2", {"secant": {"strain_a": 0, "strain_b": 0.1, "reference": "origin"}})
    project = json.loads(json.dumps(ws.to_project()))
    for x in project["tensile"]["samples"]:
        assert x.pop("mechanics_version") == tm.MECHANICS_VERSION
    new = Workspace()
    report = new.load_project(copy.deepcopy(project))
    assert [r.get("outdated") for r in report] == ["S1: E tan", None]            # a secant does not depend on the changed rule
    for _ in range(2):                                                           # also after it was saved and opened again
        r = new.tensile.mechanics_view("S1")
        assert r["outdated"] == ["E tan"] and all("Outdated setting" in item(r, b)["warnings"][-1] for b in ("raw", "corrected"))
        assert item(r, "raw")["value"] == item(ws.tensile.mechanics_view("S1"), "raw")["value"]
        rows = tc.compare_monotonic(new.tensile, basis="raw")
        assert "Outdated setting" in tc.comparison_csv(rows)
        saved = json.loads(json.dumps(new.to_project()))
        new = Workspace()
        new.load_project(saved)
    new.tensile.set_mechanics("S1", new.tensile.samples["S1"]["mechanics"])      # Apply to this specimen
    assert not new.tensile.mechanics_view("S1")["outdated"]
    assert new.to_project()["tensile"]["samples"][0]["mechanics_version"] == tm.MECHANICS_VERSION
    copy20 = new.compatible_copy()["tensile"]["samples"]
    assert all("mechanics_version" not in x and "mechanics" not in x for x in copy20)


def test_cyclic_tolerances_of_older_rules_are_marked_until_confirmed():
    ws = Workspace()
    ws.tensile.cyclic.load_demo()                                                # peak tolerance 0.001 is declared
    second = ws.tensile.cyclic.order[1]
    ws.tensile.cyclic.set_recipe(second, {**ws.tensile.cyclic.samples[second]["recipe"], "peak_strain_tolerance": 0.0})
    project = json.loads(json.dumps(ws.to_project()))
    project["tensile"]["cyclic"]["engine_version"] = "vitrifit-tensile-cyclic-1"
    new = Workspace()
    report = {r["sample_id"]: r for r in new.load_project(project)}
    first = ws.tensile.cyclic.order[0]
    assert not report[first]["results_identical"] and report[first]["outdated"] and report[second]["results_identical"]
    again = Workspace()
    again.load_project(json.loads(json.dumps(new.to_project())))
    cs = again.tensile.cyclic
    assert "Outdated setting" in cs.samples[first]["analysis"]["warnings"][0] and not cs.samples[second]["analysis"]["outdated"]
    cs.set_recipe(first, cs.samples[first]["recipe"])
    assert not cs.samples[first]["analysis"]["outdated"] and tensile_cyclic.CYCLIC_VERSION == cs.to_project()["engine_version"]
