"""Tensile Studio extension: cyclic tests, modulus/yield methods, explicit corrections, comparison, batch recipes,
Figure Studio transfer. Synthetic data only. Reference numbers are closed-form or come from the accepted
2.0 baseline (tests/fixtures/tensile_v45_*), computed with commit 4338d906 in a separate checkout."""
import copy
import hashlib
import json
import math
import threading
import urllib.request
from pathlib import Path

import numpy as np
import pytest

from vitrifit_dma import dataio, tensile, tensile_compare as tc, tensile_mechanics as tm
from vitrifit_dma.tensile_cyclic import CyclicError, CyclicSet, analyze as cyc_analyze
from vitrifit_dma.tensile_workspace import TensileError, TensileSet
from vitrifit_dma.workspace import Workspace

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures"
REF = json.loads((FIX / "tensile_v45_reference.json").read_text(encoding="utf-8"))
OLD = json.loads((FIX / "tensile_v45_demo.vdma").read_text(encoding="utf-8"))


def _blob(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def test_library_tool_is_pinned_unmodified():
    pins = json.loads((ROOT / "vitrifit_dma/vendor/mechanics_pins.json").read_text(encoding="utf-8"))["MECH-TENSILE-01"]
    data = (ROOT / pins["local"]).read_bytes().replace(b"\r\n", b"\n")
    assert len(pins["commit"]) == 40 and _blob(data) == pins["blob"]
    assert b"EXPERIMENTAL:" in data[:600]


# --------------------------------------------------------------------------- regression vs accepted 2.0

def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def same(a, b, rel=1e-12):
    """Equal structure, text and hashes; numbers equal to a relative 1e-12 (last-digit platform differences)."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k], rel) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y, rel) for x, y in zip(a, b))
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return a == b or math.isclose(a, b, rel_tol=rel, abs_tol=0.0)
    return a == b


def same_csv(a, b, rel=1e-12):
    ra, rb = a.splitlines(), b.splitlines()
    if len(ra) != len(rb):
        return False
    for x, y in zip(ra, rb):
        cx, cy = x.split(","), y.split(",")
        if len(cx) != len(cy):
            return False
        for u, v in zip(cx, cy):
            nu, nv = _num(u), _num(v)
            if u != v and not (nu is not None and nv is not None and math.isclose(nu, nv, rel_tol=rel)):
                return False
    return True


def _demo():
    ws = Workspace()
    ws.load_demo()
    return ws


def test_monotonic_numbers_identical_to_accepted_baseline():
    ts = _demo().tensile
    assert same_csv(ts.results_csv(), REF["results_csv"])
    for sid in ts.order:
        assert ts.samples[sid]["trace"]["data_sha256"] == REF["data_sha256"][sid]
        assert same(json.loads(json.dumps(ts.samples[sid]["analysis"]["items"])), REF["items"][sid])
    ts.set_groups(True, ts.groups)
    assert same_csv(ts.results_csv(), REF["results_csv_groups_on"])


def test_methods_and_corrections_do_not_touch_the_accepted_results():
    ts = _demo().tensile
    before = copy.deepcopy({sid: ts.samples[sid]["analysis"] for sid in ts.order})
    raw = copy.deepcopy(ts.samples[ts.order[0]]["trace"])
    for sid in ts.order:
        ts.set_mechanics(sid, {"corrections": {"compliance": {"value": 0.002, "unit": "mm/N", "signal": "crosshead",
                                                              "already_applied": False}, "toe": True},
                               "secant": {"strain_a": 0, "strain_b": 0.01, "reference": "origin"},
                               "offset_yield": {"offset": 0.002}})
    assert {sid: ts.samples[sid]["analysis"] for sid in ts.order} == before
    assert ts.samples[ts.order[0]]["trace"] == raw
    assert same_csv(ts.results_csv(), REF["results_csv"])


def test_old_project_opens_with_identical_data_and_results():
    ws = Workspace()
    report = ws.load_project(copy.deepcopy(OLD))
    tens = [r for r in report if r.get("kind") == "tensile"]
    assert len(tens) == 6 and all(r["data_identical"] for r in tens)
    assert same_csv(ws.tensile.results_csv(), REF["results_csv"])
    assert ws.tensile.cyclic.order == []
    assert all(s["mechanics"] == tm.default_mechanics() for s in ws.tensile.samples.values())
    assert "cyclic" in ws.tensile.state() and ws.state()["tensile"]["samples"][0]["mechanics_result"]["corrected"] is None


def test_new_project_round_trip_keeps_methods_corrections_and_cycles():
    ws = _demo()
    ts = ws.tensile
    sid = ts.order[0]
    ts.set_mechanics(sid, {"corrections": {"strain_zero": {"value": 0.1, "unit": "%"}},
                           "observed_yield": {"min_drop": 0.05, "unit": "MPa"}})
    ts.cyclic.load_demo()
    before = (ts.mechanics_view(sid), {c: ts.cyclic.samples[c]["analysis"] for c in ts.cyclic.order})
    blob = json.loads(json.dumps(ws.to_project()))
    ws2 = Workspace()
    report = ws2.load_project(blob)
    assert all(r["data_identical"] for r in report)
    assert all(r["results_identical"] for r in report if r.get("kind") == "tensile_cyclic")
    after = (ws2.tensile.mechanics_view(sid), {c: ws2.tensile.cyclic.samples[c]["analysis"] for c in ws2.tensile.cyclic.order})
    assert json.dumps(after, sort_keys=True, default=str) == json.dumps(before, sort_keys=True, default=str)
    assert ws2.tensile.results_csv() == ts.results_csv()


# --------------------------------------------------------------------------- import helpers

def _csv_import(text, *, sources=None, geometry=None, cls=TensileSet, label="S1", recipe=None, mechanics=None):
    raw = text.encode()
    p = dataio.preview(raw, "x.csv")
    sm = p["suggested_tensile_mapping"]
    kw = dict(filename="x.csv", label=label, mapping={k: v["index"] for k, v in sm.items()},
              units={k: v["unit"] for k, v in sm.items()},
              options={"encoding": p["encoding"], **{k: p["suggested"][k] for k in ("delimiter", "decimal",
                                                                                    "skip_lines", "header_rows")}},
              geometry=geometry or {"width_mm": 5.0, "thickness_mm": 1.0, "gauge_length_mm": 20.0},
              sources=sources or {}, recipe=recipe)
    if mechanics is not None:
        kw["mechanics"] = mechanics
    ts = cls()
    s = ts.add_sample(raw, **kw)
    return ts, s


def piecewise_csv(E=1000.0, ey=0.01, h=100.0, e_end=0.05, n=101):
    """Stress (MPa) / strain (%) piecewise-linear: σ = E ε to ε_y, then slope h."""
    e = np.linspace(0, e_end, n)
    s = np.where(e <= ey, E * e, E * ey + h * (e - ey))
    return "Strain (%),Stress (MPa)\n" + "\n".join(f"{a * 100:.10g},{b:.10g}" for a, b in zip(e, s)) + "\n"


def force_csv(e, s, *, area=5.0, l0=20.0, time=None):
    head = ("Time (s)," if time is not None else "") + "Displacement (mm),Force (N)\n"
    rows = [((f"{time[i]:.6f}," if time is not None else "") + f"{e[i] * l0:.12f},{s[i] * area:.12f}")
            for i in range(len(e))]
    return head + "\n".join(rows) + "\n"


# --------------------------------------------------------------------------- CP2 methods

def test_secant_tangent_offset_yield_known_answers():
    ts, s = _csv_import(piecewise_csv(), recipe={"modulus": {"strain_low": 0.001, "strain_high": 0.008},
                                                  "break_row_id": None})
    r = ts.set_mechanics(s["sample_id"], {"secant": {"strain_a": 0, "strain_b": 0.02, "reference": "origin"},
                                          "tangent": {"strain_center": 0.03, "half_width": 0.00501},
                                          "offset_yield": {"offset": 0.002}})
    m = {i["quantity"]: i for i in r["raw"]["methods"]}
    assert m["secant_modulus"]["value"] == pytest.approx((1000 * 0.01 + 100 * 0.01) / 0.02 * 1e6)
    assert m["tangent_modulus"]["value"] == pytest.approx(100e6)
    ey = (1000 * 0.01 - 100 * 0.01 + 1000 * 0.002) / (1000 - 100)
    assert m["offset_yield_stress"]["strain_at_yield"] == pytest.approx(ey)
    assert m["offset_yield_stress"]["value"] == pytest.approx(1000e6 * (ey - 0.002))
    assert m["offset_yield_stress"]["row_before_id"] and m["offset_yield_stress"]["valid"]


def test_yield_unavailable_cases():
    brittle = piecewise_csv(ey=1.0, e_end=0.02, n=41)
    ts, s = _csv_import(brittle, recipe={"modulus": {"strain_low": 0.001, "strain_high": 0.008}, "break_row_id": None})
    r = ts.set_mechanics(s["sample_id"], {"offset_yield": {"offset": 0.002}, "observed_yield": {"min_drop": 1, "unit": "MPa"}})
    m = {i["quantity"]: i for i in r["raw"]["methods"]}
    assert not m["offset_yield_stress"]["valid"] and "does not cross" in m["offset_yield_stress"]["reason"]
    assert not m["observed_yield_stress"]["valid"] and "no observed yield" in m["observed_yield_stress"]["reason"]
    ts2, s2 = _csv_import(piecewise_csv())
    r2 = ts2.set_mechanics(s2["sample_id"], {"offset_yield": {"offset": 0.002}})
    assert "E strain window" in r2["raw"]["methods"][0]["reason"]
    # two crossings: unavailable until the user chooses one
    e = np.linspace(0, 0.06, 61)
    sig = np.interp(e, [0, .01, .015, .02, .03, .06], [0, 10, 10.5, 20, 21, 22])
    text = "Strain (%),Stress (MPa)\n" + "\n".join(f"{a * 100:.10g},{b:.10g}" for a, b in zip(e, sig)) + "\n"
    ts3, s3 = _csv_import(text, recipe={"modulus": {"strain_low": 0.0, "strain_high": 0.0045}, "break_row_id": None})
    amb = ts3.set_mechanics(s3["sample_id"], {"offset_yield": {"offset": 0.002}})["raw"]["methods"][0]
    assert not amb["valid"] and "choose" in amb["reason"] and len(amb["candidates"]) == 2
    pick = ts3.set_mechanics(s3["sample_id"], {"offset_yield": {"offset": 0.002, "choose": 1}})["raw"]["methods"][0]
    assert pick["valid"] and pick["strain_at_yield"] == pytest.approx(amb["candidates"][1]["strain"])


def test_true_stress_is_labelled_as_constant_volume_estimate():
    ts = _demo().tensile
    ts.set_measures({"strain": "engineering", "stress": "true"})
    r = ts.mechanics_view(ts.order[0])
    assert any("constant volume" in n and "necking" in n for n in r["notes"])


# --------------------------------------------------------------------------- CP3 corrections

def test_zero_corrections_reproduce_raw_numbers():
    ts = _demo().tensile
    sid = ts.order[0]
    r = ts.set_mechanics(sid, {"corrections": {"compliance": {"value": 0.0, "unit": "mm/N", "signal": "crosshead",
                                                              "already_applied": False},
                                               "strain_zero": {"value": 0.0, "unit": "%"},
                                               "stress_zero": {"value": 0.0, "unit": "MPa"}}})
    raw = {i["quantity"]: i["value"] for i in ts.samples[sid]["analysis"]["items"]}
    cor = {i["quantity"]: i["value"] for i in r["corrected"]["analysis"]["items"]}
    assert cor == pytest.approx(raw, rel=1e-12)
    assert [h["kind"] for h in r["corrected"]["history"]] == ["compliance", "strain_zero", "stress_zero"]


def test_compliance_formula_and_basis_of_work():
    e = np.linspace(0, 0.1, 101)
    s = 10e6 * e
    ts, sp = _csv_import(force_csv(e, s / 1e6), sources={"stress": "force", "strain": "displacement"},
                         recipe={"modulus": None, "break_row_id": None})
    sid = sp["sample_id"]
    ts.set_recipe(sid, {"modulus": None, "break_row_id": sp["trace"]["row_ids"][-1]})
    C = 0.01  # mm/N; F = σ·A with A = 5 mm²
    r = ts.set_mechanics(sid, {"corrections": {"compliance": {"value": C, "unit": "mm/N", "signal": "crosshead",
                                                              "already_applied": False}}})
    ct = tm.basis_trace(ts.samples[sid]["trace"], ts.samples[sid]["recipe"], ts.samples[sid]["mechanics"], "corrected")
    expect = e - C * (s * 5e-6) / 20.0
    assert ct["engineering_strain"] == pytest.approx(expect.tolist(), abs=1e-12)
    tough = {i["quantity"]: i for i in r["corrected"]["analysis"]["items"]}["toughness"]
    assert tough["value"] == pytest.approx(0.5 * 10e6 * 0.1 * expect[-1], rel=1e-9)
    # same compliance in other units gives the same curve (explicit, declared conversion)
    r2 = ts.set_mechanics(sid, {"corrections": {"compliance": {"value": C * 1000, "unit": "µm/N", "signal": "crosshead",
                                                               "already_applied": False}}})
    ct2 = tm.basis_trace(ts.samples[sid]["trace"], ts.samples[sid]["recipe"], ts.samples[sid]["mechanics"], "corrected")
    assert ct2["engineering_strain"] == pytest.approx(ct["engineering_strain"], abs=1e-15)


def test_compliance_refusals():
    ts = _demo().tensile
    sid = ts.order[0]
    comp = {"value": 0.001, "unit": "mm/N", "signal": "crosshead", "already_applied": False}
    with pytest.raises(TensileError):
        ts.set_mechanics(sid, {"corrections": {"compliance": {**comp, "value": -0.001}}})
    with pytest.raises(TensileError):
        ts.set_mechanics(sid, {"corrections": {"compliance": {**comp, "unit": "in/lbf"}}})
    with pytest.raises(TensileError):
        ts.set_mechanics(sid, {"corrections": {"compliance": {"value": 0.001, "unit": "mm/N"}}})
    for bad, text in (({**comp, "signal": "extensometer"}, "crosshead displacement only"),
                      ({**comp, "already_applied": True}, "applying it again is refused")):
        r = ts.set_mechanics(sid, {"corrections": {"compliance": bad}})
        assert r["corrected"] is None and text in r["errors"][0]
    # strain from a strain column (extensometer) cannot be compliance corrected
    ts2, s2 = _csv_import(piecewise_csv())
    r = ts2.set_mechanics(s2["sample_id"], {"corrections": {"compliance": comp}})
    assert r["corrected"] is None and "crosshead displacement only" in r["errors"][0]


def test_zero_reference_mixed_units_and_invalid():
    ts = _demo().tensile
    sid = ts.order[0]
    a = ts.set_mechanics(sid, {"corrections": {"strain_zero": {"value": 0.5, "unit": "%"},
                                               "stress_zero": {"value": 100.0, "unit": "kPa"}}})
    b = ts.set_mechanics(sid, {"corrections": {"strain_zero": {"value": 0.005, "unit": "mm/mm"},
                                               "stress_zero": {"value": 0.1, "unit": "MPa"}}})
    ia = {i["quantity"]: i["value"] for i in a["corrected"]["analysis"]["items"]}
    ib = {i["quantity"]: i["value"] for i in b["corrected"]["analysis"]["items"]}
    assert ia == pytest.approx(ib, rel=1e-12)
    for bad in ({"strain_zero": {"value": 0.5}}, {"strain_zero": {"value": "x", "unit": "%"}},
                {"stress_zero": {"value": 1, "unit": "psi"}}, {"toe": "yes"}, {"smoothing": True}):
        with pytest.raises(TensileError):
            ts.set_mechanics(sid, {"corrections": bad})
    big = ts.set_mechanics(sid, {"corrections": {"strain_zero": {"value": 500, "unit": "%"}}})
    assert big["corrected"] is None and "greater than −1" in big["errors"][0]
    row = ts.samples[sid]["trace"]["row_ids"][3]
    by_row = ts.set_mechanics(sid, {"corrections": {"strain_zero": {"row_id": row}}})
    assert by_row["corrected"]["history"][0]["parameters"]["reference_mm_per_mm"] == pytest.approx(
        ts.samples[sid]["trace"]["engineering_strain"][3])


def test_toe_compensation_and_reproducibility():
    e = np.linspace(0, 0.05, 51)
    s = np.where(e < 0.005, 0.0, 1000 * (e - 0.005))  # slack then linear: toe at 0.5 %
    text = "Strain (%),Stress (MPa)\n" + "\n".join(f"{a * 100:.10g},{b:.10g}" for a, b in zip(e, s)) + "\n"
    ts, sp = _csv_import(text, recipe={"modulus": {"strain_low": 0.01, "strain_high": 0.03}, "break_row_id": None})
    r = ts.set_mechanics(sp["sample_id"], {"corrections": {"toe": True}})
    h = r["corrected"]["history"][0]
    # rows 0–4 lie in the slack; row 5 sits on the fitted toe strain within rounding (kept either way)
    assert h["parameters"]["toe_strain"] == pytest.approx(0.005) and h["parameters"]["n_toe_rows"] in (5, 6)
    E = {i["quantity"]: i for i in r["corrected"]["analysis"]["items"]}["young_modulus"]
    assert E["value"] == pytest.approx(1000e6)
    assert ts.mechanics_view(sp["sample_id"]) == ts.mechanics_view(sp["sample_id"])
    ts.set_measures({"strain": "true", "stress": "engineering"})
    assert "engineering curve" in ts.mechanics_view(sp["sample_id"])["errors"][0]


# --------------------------------------------------------------------------- CP1 cyclic

def tri_rows(peaks, E1=1e6, E2=4e6, n=11):
    e, s, start = [0.0], [0.0], 0.0
    for ep in peaks:
        up = np.linspace(start, ep, n)[1:]
        er = ep - (ep - start) * E1 / E2
        down = np.linspace(ep, er, n)[1:]
        e += up.tolist() + down.tolist()
        s += (E1 * (up - start)).tolist() + (E2 * (down - er)).tolist()
        start = er
    return np.asarray(e), np.asarray(s)


def _cyc(text, **kw):
    return _csv_import(text, cls=CyclicSet, sources={"stress": "force", "strain": "displacement"}, **kw)


def test_cyclic_import_proposal_and_closed_form_metrics():
    e, s = tri_rows([0.1, 0.2])
    t = np.cumsum(np.r_[0, np.linspace(0.5, 1.5, len(e) - 1)])  # nonuniform time
    cs, sp = _cyc(force_csv(e, s / 1e6, time=t))
    sid, rows = sp["sample_id"], sp["trace"]["row_ids"]
    assert sp["analysis"]["cycles"] is None and "confirm" in sp["analysis"]["errors"][0]  # nothing automatic
    prop = cs.propose(sid, 0.0)
    assert prop["proposal_only"] and [c["peak_row"] for c in prop["cycles"]] == [rows[10], rows[30]]
    cycles = [{k: c[k] for k in ("start_row", "peak_row", "end_row")} for c in prop["cycles"]]
    an = cs.set_recipe(sid, {"cycles": cycles, "reference_stress": {"value": 0, "unit": "MPa"}, "matched_strain": 0.12})
    c1, c2 = an["cycles"]
    ep, er1 = 0.1, 0.1 * (1 - 1 / 4)
    assert c1["loading_work"] == pytest.approx(0.5 * 1e6 * ep * ep, rel=1e-9)
    assert c1["net_work"] == pytest.approx(0.5 * 1e5 * er1, rel=1e-9)
    assert c1["residual_strain"]["value"] == pytest.approx(er1, rel=1e-9)
    assert c1["status"] == "open" and c1["closure"]["net_work_is_enclosed_area"]
    sp2 = 0.2 - er1
    assert c2["loading_work"] == pytest.approx(0.5 * 1e6 * sp2 ** 2, rel=1e-9)
    assert an["drift"][1]["start_strain_change"] == pytest.approx(er1)
    ser = {c["cycle"]: c for c in an["series"]["cycles"]}
    assert ser[1]["matched_stress"] is None and "no extrapolation" in ser[1]["matched_reason"]
    assert ser[2]["matched_stress"] == pytest.approx(1e6 * (0.12 - er1))
    assert an["series"]["unequal_strain_ranges"]
    assert c1["duration_s"] == pytest.approx(t[20] - t[0])


def test_cyclic_elastic_zero_loss_and_incomplete():
    up = np.linspace(0, 0.05, 21)
    e = np.r_[up, up[::-1][1:], up[1:]]
    s = 2e6 * e
    cs, sp = _cyc(force_csv(e, s / 1e6))
    rows = sp["trace"]["row_ids"]
    an = cs.set_recipe(sp["sample_id"], {"cycles": [{"start_row": rows[0], "peak_row": rows[20], "end_row": rows[40]},
                                                     {"start_row": rows[40], "peak_row": rows[60], "end_row": None}]})
    assert abs(an["cycles"][0]["net_work"]) < 1e-6 and an["cycles"][0]["status"] == "closed"
    assert an["cycles"][1]["status"] == "incomplete" and an["cycles"][1]["net_work"] is None
    with pytest.raises(CyclicError):
        cs.set_recipe(sp["sample_id"], {"cycles": [{"start_row": "nope", "peak_row": rows[20], "end_row": rows[40]}]})
    with pytest.raises(CyclicError):
        cs.set_recipe(sp["sample_id"], {"cycles": [{"start_row": rows[0], "peak_row": rows[20]}]})
    with pytest.raises(CyclicError):
        cs.set_recipe(sp["sample_id"], {"smooth": True})
    with pytest.raises(CyclicError):
        cs.set_recipe(sp["sample_id"], {"corrections": {"toe": True}})


def test_cyclic_offset_corrections_and_exports():
    e, s = tri_rows([0.1])
    cs, sp = _cyc(force_csv(e + 0.01, s / 1e6))
    rows = sp["trace"]["row_ids"]
    base = {"cycles": [{"start_row": rows[0], "peak_row": rows[10], "end_row": rows[-1]}],
            "reference_stress": {"value": 0, "unit": "MPa"}}
    raw = cs.set_recipe(sp["sample_id"], base)
    cor = cs.set_recipe(sp["sample_id"], {**base, "corrections": {"strain_zero": {"value": 1.0, "unit": "%"}}})
    assert raw["cycles"][0]["residual_strain"]["value"] == pytest.approx(0.01 + 0.075)
    assert cor["cycles"][0]["residual_strain"]["value"] == pytest.approx(0.075)
    assert cor["cycles"][0]["net_work"] == pytest.approx(raw["cycles"][0]["net_work"], rel=1e-12)
    assert cor["basis"] == "corrected" and cor["history"][0]["kind"] == "strain_zero"
    curve = cs.curve_csv(sp["sample_id"])
    assert curve.splitlines()[1].startswith("row_id,time_s,engineering_strain") and ",1,loading" in curve
    table = cs.cycles_csv()
    assert "net_cycle_work_j_m3" in table.splitlines()[0] and sp["trace"]["source"]["original_sha256"] in table


def test_cyclic_compliance_refused_on_strain_column():
    up = np.linspace(0, 0.05, 11)
    e = np.r_[up, up[::-1][1:]]
    text = "Strain (%),Stress (MPa)\n" + "\n".join(f"{a * 100:.10g},{b:.10g}" for a, b in zip(e, 2 * e)) + "\n"
    cs, sp = _csv_import(text, cls=CyclicSet)
    with pytest.raises(CyclicError, match="crosshead"):
        cs.set_recipe(sp["sample_id"], {"corrections": {"compliance": {"value": 0.001, "unit": "mm/N",
                                                                       "signal": "crosshead", "already_applied": False}}})


# --------------------------------------------------------------------------- CP4 comparison, batch, transfer

def test_window_comparison_coverage_and_opt_in_groups():
    ts = _demo().tensile
    r = tc.compare_monotonic(ts, window={"strain_low": 0.01, "strain_high": 1.3})
    assert r["groups"] == []  # averaging is opt-in
    work = {x["specimen_id"]: x for x in r["rows"] if x["quantity"] == "window_work"}
    assert all(work[s]["valid"] for s in ("Film A-1", "Film A-2", "Film A-3"))
    assert all("insufficient coverage" in work[s]["reason"] for s in ("Blend B-1", "Blend B-2", "Blend B-3"))
    ts.update_meta("Film A-2", included=False)
    g = tc.compare_monotonic(ts, window={"strain_low": 0.01, "strain_high": 1.3}, averaging=True)
    gw = {x["group"]: x for x in g["groups"] if x["quantity"] == "window_work"}
    assert gw["Film A"]["n"] == 2 and gw["Film A"]["not_compared"] == ["Film A-2"]
    assert gw["Blend B"]["n"] == 0 and not gw["Blend B"]["valid"]
    vals = [work[s]["value"] for s in ("Film A-1", "Film A-3")]
    assert gw["Film A"]["mean"] == pytest.approx(np.mean(vals)) and gw["Film A"]["sd"] == pytest.approx(np.std(vals, ddof=1))
    assert g["excluded"][0]["specimen_id"] == "Film A-2"
    csv_text = tc.comparison_csv(g)
    assert "source_sha256" in csv_text and "insufficient coverage" in csv_text and "Excluded by the user" in csv_text
    # corrected basis: specimens without corrections are excluded, not mixed in
    c = tc.compare_monotonic(ts, basis="corrected")
    assert len(c["excluded"]) == 6


def test_window_work_matches_analytic_piecewise():
    ts, s = _csv_import(piecewise_csv(), recipe={"modulus": None, "break_row_id": None})
    r = tc.compare_monotonic(ts, window={"strain_low": 0.002, "strain_high": 0.008})
    w = next(x for x in r["rows"] if x["quantity"] == "window_work")
    assert w["value"] == pytest.approx(0.5 * 1000e6 * (0.008 ** 2 - 0.002 ** 2), rel=1e-9)


def test_cyclic_comparison_matched_conditions():
    ts = _demo().tensile
    ts.cyclic.load_demo()
    r = tc.compare_cyclic(ts.cyclic, cycle=2, target_peak_strain=0.5, peak_tolerance=0.001, averaging=True)
    assert len(r["specimens"]) == 2 and r["groups"] and r["groups"][0]["n"] == 2
    r3 = tc.compare_cyclic(ts.cyclic, cycle=3, target_peak_strain=0.5, peak_tolerance=0.001)
    assert not r3["specimens"] and all("unmatched condition" in x["reason"] for x in r3["excluded"])
    r9 = tc.compare_cyclic(ts.cyclic, cycle=9)
    assert all("No confirmed cycle 9" in x["reason"] for x in r9["excluded"])


def test_batch_recipe_preview_confirm_and_stale_token():
    ts = _demo().tensile
    ids = ts.order[:3]
    before = copy.deepcopy([ts.samples[i]["recipe"] for i in ids])
    rec = {"modulus": {"strain_low": 0.004, "strain_high": 0.015},
           "mechanics": {"offset_yield": {"offset": 0.002}}}
    p = tc.preview_batch(ts, ids, rec)
    assert [ts.samples[i]["recipe"] for i in ids] == before  # preview changes nothing
    ts.set_recipe(ids[0], {**ts.samples[ids[0]]["recipe"], "modulus": {"strain_low": 0.006, "strain_high": 0.02}})
    with pytest.raises(tc.CompareError, match="preview again"):
        tc.apply_batch(ts, ids, rec, p["token"])
    p = tc.preview_batch(ts, ids, rec)
    tc.apply_batch(ts, ids, rec, p["token"])
    assert all(ts.samples[i]["recipe"]["modulus"] == rec["modulus"] for i in ids)
    assert [ts.samples[i]["recipe"]["break_row_id"] for i in ids] == [b["break_row_id"] for b in before]
    ts.set_mechanics(ids[1], {"offset_yield": {"offset": 0.005}})  # per-specimen adjustment afterwards
    assert ts.samples[ids[1]]["mechanics"]["offset_yield"]["offset"] == 0.005


def test_figure_transfer_uses_existing_snapshot_contract_and_refuses_stale():
    from vitrifit2.snapshot_panel import prepare_snapshot
    ts = _demo().tensile
    ts.cyclic.load_demo()
    ids = ts.order[:2]
    exp = {sid: ts.mechanics_view(sid)["inputs_sha256"] for sid in ids}
    t = tc.figure_transfer(ts, kind="monotonic", sample_ids=ids, expected=exp)
    vis, prov, n = prepare_snapshot(t["plot"], 0, 100_000)
    assert len(vis) == 2 and prov["sources"][0]["source_sha256"] == ts.samples[ids[0]]["trace"]["source"]["original_sha256"]
    assert any("not saved in the Research Library" in d for d in prov["disclosures"])
    end = ts.samples[ids[0]]["trace"]["row_ids"].index(ts.samples[ids[0]]["recipe"]["break_row_id"])
    assert len(t["plot"]["traces"][0]["x"]) == end + 1  # up to the selected break, no extension
    ts.set_recipe(ids[0], {**ts.samples[ids[0]]["recipe"], "modulus": {"strain_low": 0.004, "strain_high": 0.01}})
    with pytest.raises(tc.CompareError, match="changed since it was displayed"):
        tc.figure_transfer(ts, kind="monotonic", sample_ids=ids, expected=exp)
    c = tc.figure_transfer(ts, kind="cyclic", sample_ids=ts.cyclic.order)
    prepare_snapshot(c["plot"], 0, 100_000)
    with pytest.raises(tc.CompareError):
        tc.figure_transfer(ts, kind="monotonic", sample_ids=ids, basis="corrected")


def test_http_routes():
    from vitrifit_dma.server import make_server
    httpd = make_server(0)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def call(path, body=None, method=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/{path}", data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if "json" in r.headers.get("Content-Type", "") else raw)
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    try:
        call("demo", {})
        st, state = call("tensile/cyclic/demo", {})
        assert st == 200 and len(state["tensile"]["cyclic"]["samples"]) == 2
        st, r = call("tensile/sample/Film%20A-1/mechanics", {"mechanics": {"secant": {"strain_a": 0, "strain_b": 0.01, "reference": "origin"}}})
        assert st == 200 and r["mechanics"]["raw"]["methods"][0]["valid"]
        st, r = call("tensile/sample/Film%20A-1/mechanics", {"mechanics": {"bogus": 1}})
        assert st == 400 and "Unknown mechanics" in r["error"]
        st, r = call("tensile/compare.csv", {"window": {"strain_low": 0.01, "strain_high": 0.5}})
        assert st == 200 and b"window_work" in r
        st, r = call("tensile/cyclic/sample/Cyclic-1/propose", {"min_amplitude": 0.01})
        assert st == 200 and r["proposal_only"]
        st, r = call("tensile/cyclic/cycles.csv")
        assert st == 200 and b"net_cycle_work" in r
        st, r = call("tensile/figure-transfer", {"kind": "cyclic", "sample_ids": ["Cyclic-1"]})
        assert st == 200 and r["plot"]["kind"] == "workbook"
        st, r = call("tensile/cyclic/sample/Cyclic-2", method="DELETE")
        assert st == 200 and len(r["tensile"]["cyclic"]["samples"]) == 1
        st, r = call("tensile/trace/Film%20A-1")  # accepted routes unchanged
        assert st == 200 and r["sample_id"] == "Film A-1"
    finally:
        httpd.shutdown()


def test_studio_scripts_parse_as_modules():
    import shutil
    import subprocess
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    for name in ("app.js", "tensile_ext.js"):
        src = (ROOT / "vitrifit_dma/static" / name).read_text(encoding="utf-8")
        r = subprocess.run([node, "--input-type=module", "--check"], input=src, text=True, encoding="utf-8", capture_output=True)
        assert r.returncode == 0, name + r.stderr


def test_inputs_hash_ignores_int_float_spelling_of_the_same_value():
    ts = _demo().tensile
    sid = ts.order[0]
    a = ts.set_mechanics(sid, {"secant": {"strain_a": 0, "strain_b": 0.01, "reference": "origin"}})["inputs_sha256"]
    b = ts.set_mechanics(sid, {"secant": {"strain_a": 0.0, "strain_b": 0.01, "reference": "origin"}})["inputs_sha256"]
    assert a == b
    ts.cyclic.load_demo()
    c = ts.cyclic.order[0]
    r = copy.deepcopy(ts.cyclic.samples[c]["recipe"])
    x = ts.cyclic.set_recipe(c, {**r, "closure_strain_tolerance": 0})["inputs_sha256"]
    y = ts.cyclic.set_recipe(c, {**r, "closure_strain_tolerance": 0.0})["inputs_sha256"]
    assert x == y


def test_cyclic_specimen_name_with_a_slash_can_be_opened_and_removed():
    """Review F6 of #60: "A/B" was imported, but its curve and Remove answered 404. Old projects keep such an ID."""
    from urllib.parse import quote
    from fastapi.testclient import TestClient
    from vitrifit2.api import app
    from vitrifit_dma import tensile_cyclic as cy
    raw = cy.synthetic_cyclic_csv().encode()
    fresh = cy.CyclicSet()
    fresh.load_demo()
    source = fresh.samples[fresh.order[0]]
    imp = source["import"]
    s = fresh.add_sample(source["raw"], filename="A/B.csv", label="A/B", mapping=imp["mapping"], units=imp["units"],
                         options=imp["options"], geometry=imp["geometry"])
    assert s["sample_id"] == "A_B" and s["label"] == "A/B" and raw
    with TestClient(app, base_url="http://127.0.0.1") as c:
        base = "/api/mechanical-studio/api/"
        c.post(base + "new", json={})
        c.post(base + "tensile/cyclic/demo", json={})
        project = c.get(base + "project").json()
        for name, item in zip(("A/B", "50% (1)", "ü %2F"), project["tensile"]["cyclic"]["samples"]):
            item["sample_id"] = item["label"] = name
        names = [i["sample_id"] for i in project["tensile"]["cyclic"]["samples"]]
        assert c.post(base + "project", json=project).status_code == 200
        for name in names:
            sid = quote(name, safe="")
            assert c.get(f"{base}tensile/cyclic/trace/{sid}").status_code == 200, name
            assert c.delete(f"{base}tensile/cyclic/sample/{sid}").status_code == 200, name
        assert c.get(base + "state").json()["tensile"]["cyclic"]["samples"] == []
        c.post(base + "new", json={})
