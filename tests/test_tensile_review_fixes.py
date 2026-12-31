"""Findings F1–F5 of the independent Tensile review of 8aced33. Synthetic curves only."""
import csv
import io
import json
import threading
import urllib.error
import urllib.request

import numpy as np
import pytest

from vitrifit_dma import server, tensile, tensile_compare as tc, tensile_mechanics as tm
from vitrifit_dma.tensile_workspace import TensileError
from vitrifit_dma.workspace import Workspace

OPTIONS = {"encoding": "utf-8", "delimiter": ",", "decimal": ".", "skip_lines": 0, "header_rows": 1}
FIVE = [0, .005, .01, .02, .03, .04, .06], [0, 5.5e6, 10e6, 12e6, 29e6, 20e6, 21e6]
THREE = [0, .005, .01, .02, .03, .04, .06, .07, .1], [0, 5.5e6, 10e6, 12e6, 29e6, 20e6, 64e6, 30e6, 31e6]


def add(target, label, strain, stress_pa, **k):
    raw = ("strain,stress\n" + "\n".join(f"{a:.8g},{b:.8g}" for a, b in zip(np.asarray(strain) * 100, np.asarray(stress_pa) / 1e6))).encode()
    return target.add_sample(raw, filename=label + ".csv", label=label, mapping={"strain": 0, "stress": 1},
                             units={"strain": "%", "stress": "MPa"}, options=OPTIONS, geometry={}, **k)["sample_id"]


def window(hi, brk=None):
    return {"modulus": {"strain_low": 0, "strain_high": hi}, "break_row_id": brk}


def method(ws, sid, q="offset_yield_stress", basis="raw"):
    return next(i for i in ws.tensile.mechanics_view(sid)[basis]["methods"] if i["quantity"] == q)


def chosen(points=FIVE, k=1, demo=False, **mechanics):
    """A curve that the offset line crosses several times, with crossing k + 1 chosen by the user."""
    ws = Workspace()
    if demo:
        ws.load_demo()
    e = np.linspace(0, points[0][-1], int(round(points[0][-1] / .0005)) + 1)
    sid = add(ws.tensile, "Amb", e, np.interp(e, *points))
    ws.tensile.set_recipe(sid, window(.009))
    ws.tensile.set_mechanics(sid, {"offset_yield": {"offset": .002, "choose": k},
                                   "secant": {"strain_a": 0, "strain_b": .01, "reference": "origin"}, **mechanics})
    assert method(ws, sid)["valid"] and method(ws, sid)["chosen"] == k
    return ws, sid


def withheld(ws, sid, basis="raw"):
    i = method(ws, sid, basis=basis)
    return not i["valid"] and i["value"] is None and i["choose_again"] and "choose again" in i["reason"]


def edit_window(ws, sid):
    ws.tensile.set_recipe(sid, window(.004))


def edit_break(ws, sid):
    rows = ws.tensile.samples[sid]["trace"]["row_ids"]
    ws.tensile.set_recipe(sid, window(.009, rows[50]))  # before the second crossing


# ------------------------------------------------------------------ F1
@pytest.mark.parametrize("edit", [edit_window, edit_break])
def test_outdated_crossing_withholds_one_result_only(edit):
    """The state, DMA, the other results and the saved project stay readable after the edit."""
    ws, sid = chosen(demo=True)
    before = ws.state()
    edit(ws, sid)
    state = ws.state()
    assert state["samples"] == before["samples"] and len(state["samples"]) == 4  # DMA
    assert withheld(ws, sid) and method(ws, sid, "secant_modulus")["valid"]
    now, was = ({s["sample_id"]: s for s in x["tensile"]["samples"]} for x in (state, before))
    assert all(now[k] == was[k] for k in was if k != sid)
    assert next(i for i in now[sid]["items"] if i["quantity"] == "young_modulus")["valid"]
    assert ws.tensile.samples[sid]["mechanics"]["offset_yield"]["choose"] == 1  # what the user entered is kept
    again = Workspace()
    again.load_project(json.loads(json.dumps(ws.to_project())))
    assert withheld(again, sid)
    assert again.state()["samples"] == state["samples"]
    assert again.tensile.mechanics_view(sid) == ws.tensile.mechanics_view(sid)
    assert again.tensile.samples[sid]["mechanics"] == ws.tensile.samples[sid]["mechanics"]
    r = tc.compare_monotonic(ws.tensile)
    assert next(x for x in r["rows"] if x["specimen_id"] == sid and x["quantity"] == "offset_yield_stress")["value"] is None


def test_same_number_of_another_crossing_is_not_used():
    """Three crossings become two others. Crossing 2 exists before and after, but it is not the one the user chose."""
    ws, sid = chosen(THREE)
    rows = ws.tensile.samples[sid]["trace"]["row_ids"]
    a = method(ws, sid)
    ws.tensile.set_recipe(sid, window(.009, rows[100]))
    b = method(ws, sid)
    assert len(a["candidates"]) > len(b["candidates"]) >= 2 and withheld(ws, sid)
    ws.tensile.set_recipe(sid, window(.009))  # back to the curve the choice was made for
    assert method(ws, sid) == a
    m = ws.tensile.samples[sid]["mechanics"]
    ws.tensile.set_mechanics(sid, {**m, "offset_yield": {**m["offset_yield"], "offset": .004}})  # other line, other crossings
    assert withheld(ws, sid)


def test_choosing_again_keeps_the_earlier_choice():
    ws, sid = chosen()
    edit_window(ws, sid)
    with pytest.raises(TensileError, match="1–1"):
        ws.tensile.set_mechanics(sid, {"offset_yield": {"offset": .002, "choose": 1}})
    assert withheld(ws, sid)  # the refused entry changed nothing
    ws.tensile.set_mechanics(sid, {"offset_yield": {"offset": .002, "choose": 0}})
    assert method(ws, sid)["valid"]
    sel = ws.tensile.samples[sid]["mechanics"]["offset_yield"]["selection"]
    assert [x["choose"] for x in sel["earlier"]] == [1] and sel["earlier"][0]["made_for"]["raw"]["strain"] > .02
    again = Workspace()
    again.load_project(json.loads(json.dumps(ws.to_project())))
    assert method(again, sid) == method(ws, sid)
    assert again.tensile.samples[sid]["mechanics"]["offset_yield"]["selection"] == sel
    ws.tensile.set_mechanics(sid, {"offset_yield": {"offset": .002}})  # choice taken back
    p = ws.tensile.samples[sid]["mechanics"]["offset_yield"]
    assert "choose" not in p and [x["choose"] for x in p["selection"]["earlier"]] == [1, 0]


def test_project_without_a_record_opens_and_asks():
    """Projects of 8aced33 hold only the number. It is not matched to whatever crossing has that number now."""
    ws, sid = chosen()
    project = json.loads(json.dumps(ws.to_project()))
    text = json.dumps(project)
    record = json.dumps(ws.tensile.samples[sid]["mechanics"]["offset_yield"]["selection"])
    assert f', "selection": {record}' in text
    for old in (text.replace(f', "selection": {record}', ""),
                text.replace(f', "selection": {record}', "").replace('"choose": 1', '"choose": 9')):
        again = Workspace()
        again.load_project(json.loads(old))
        assert withheld(again, sid) and "not recorded" in method(again, sid)["reason"]
        assert method(again, sid, "secant_modulus") == method(ws, sid, "secant_modulus")
        again.state()


def test_corrected_basis_has_its_own_crossings():
    ws, sid = chosen(corrections={"toe": True})
    assert method(ws, sid, basis="corrected")["valid"]
    m = json.loads(json.dumps(ws.tensile.samples[sid]["mechanics"]))
    m["corrections"]["strain_zero"] = {"value": .1, "unit": "%"}  # shifts the axis, same rows are crossed
    ws.tensile.set_mechanics(sid, m)
    assert method(ws, sid)["valid"]
    edit_window(ws, sid)
    ws.state()
    assert withheld(ws, sid) and withheld(ws, sid, "corrected")


def test_unreadable_choice_record_is_refused_with_a_reason():
    ws, sid = chosen()
    for bad in ({"made_for": 3}, {"made_for": {"raw": {}}}, {"made_for": {}, "earlier": [1]}, [], {"x": 1}):
        with pytest.raises(TensileError, match="record of the chosen crossing"):
            ws.tensile.set_mechanics(sid, {"offset_yield": {"offset": .002, "choose": 1, "selection": bad}})


def test_batch_never_copies_a_crossing():
    ws, sid = chosen()
    e = np.linspace(0, .06, 121)
    other = add(ws.tensile, "Other", e, np.interp(e, *FIVE))
    ws.tensile.set_recipe(other, window(.009))
    recipe = {"modulus": {"strain_low": 0, "strain_high": .009}, "mechanics": ws.tensile.samples[sid]["mechanics"]}
    ids = [sid, other]
    p = tc.preview_batch(ws.tensile, ids, recipe)
    tc.apply_batch(ws.tensile, ids, recipe, p["token"])
    assert method(ws, sid)["chosen"] == 1
    assert not method(ws, other)["valid"] and len(method(ws, other)["candidates"]) == 2
    assert "choose" not in ws.tensile.samples[other]["mechanics"]["offset_yield"]
    # The E window alone, for a specimen whose choice becomes outdated.
    short = {"modulus": {"strain_low": 0, "strain_high": .004}}
    p = tc.preview_batch(ws.tensile, ids, short)
    tc.apply_batch(ws.tensile, ids, short, p["token"])
    ws.state()
    assert withheld(ws, sid)


# ------------------------------------------------------------------ F2
def cyclic(cs, name, peak=.5, matched=.1, reference=0, material="N", **recipe):
    up, down = np.linspace(0, peak, 50), np.linspace(peak, .1 * peak, 50)[1:]
    sid = add(cs, name, np.r_[up, down], np.r_[1e6 * up, 1e6 * peak * ((down - .1 * peak) / (.9 * peak)) ** 2], material=material)
    r = cs.get(sid)["trace"]["row_ids"]
    cs.set_recipe(sid, {"cycles": [{"start_row": r[0], "peak_row": r[49], "end_row": r[-1]}], "matched_strain": matched,
                        "reference_stress": {"value": reference, "unit": "MPa"}, **recipe})
    return sid


def of(result, quantity):
    return [g for g in result["groups"] if g["quantity"] == quantity]


def test_cycles_with_unlike_peaks_are_not_averaged():
    cs = Workspace().tensile.cyclic
    cyclic(cs, "a", .5)
    cyclic(cs, "b", 1.)
    r = tc.compare_cyclic(cs, cycle=1, peak_tolerance=.001, averaging=True)
    assert len(r["specimens"]) == 2 and len(r["rows"]) == 16  # the values stay visible
    for g in r["groups"]:
        assert not g["valid"] and g["mean"] is None and g["sd"] is None and g["n"] == 0
    assert "peak strain goes from 50 to 100 %" in of(r, "peak_stress")[0]["reason"]
    r = tc.compare_cyclic(cs, cycle=1, target_peak_strain=.5, peak_tolerance=.001, averaging=True)
    assert of(r, "peak_stress")[0]["n"] == 1 and "unmatched condition" in r["excluded"][0]["reason"]
    # Around a target, peaks on both sides of it still belong together.
    cs = Workspace().tensile.cyclic
    cyclic(cs, "a", .4992)
    cyclic(cs, "b", .5008)
    assert of(tc.compare_cyclic(cs, cycle=1, target_peak_strain=.5, peak_tolerance=.001, averaging=True), "peak_stress")[0]["n"] == 2
    assert of(tc.compare_cyclic(cs, cycle=1, peak_tolerance=.001, averaging=True), "peak_stress")[0]["n"] == 0


def test_a_peak_at_the_edge_of_the_tolerance_belongs_to_it():
    for peaks, target, tol, n in (((.30, .28), .29, .01, 2), ((.57, .57), .57, 0, 2), ((1.1, .9), 1., .1, 2),
                                  ((.3001, .28), .29, .01, 1), ((.5701, .57), .57, 0, 1)):
        cs = Workspace().tensile.cyclic
        for name, peak in zip("ab", peaks):
            cyclic(cs, name, peak)
        r = tc.compare_cyclic(cs, cycle=1, target_peak_strain=target, peak_tolerance=tol, averaging=True)
        assert (len(r["specimens"]), len(r["excluded"])) == (n, 2 - n) and of(r, "peak_stress")[0]["n"] == n


def test_the_edge_agrees_with_exact_decimals():
    """Every target, tolerance and peak in tenths of a percent, stored as a percent column or as mm over a 20 mm gauge."""
    for target in range(5, 3000, 37):
        for tol in (0, 1, 2, 5, 10, 25, 100):
            for off in (-tol - 1, -tol, 1 - tol, 0, tol - 1, tol, tol + 1):
                peak = target + off
                if peak > 0:
                    for stored in ((peak / 10) * .01, (peak / 50) / 20, peak / 1000):
                        assert tc._within(stored, target / 1000, tol / 1000) == (abs(off) <= tol), (stored, target, tol)


def test_cyclic_values_of_other_parameters_are_apart():
    cs = Workspace().tensile.cyclic
    cyclic(cs, "c1", matched=.1, reference=0)
    cyclic(cs, "c2", matched=.4, reference=.3)
    c = cyclic(cs, "c3", matched=.1, reference=0, corrections={"strain_zero": {"value": .1, "unit": "%"}})
    r = tc.compare_cyclic(cs, cycle=1, target_peak_strain=.5, peak_tolerance=.002, averaging=True)
    for q in ("residual_strain", "matched_stress"):
        assert sorted(g["n"] for g in of(r, q)) == [1, 1, 1]
        for g in of(r, q):
            assert g["mean"] is not None and g["sd"] is None and len(g["not_pooled"]) == 2
    raw, corrected = sorted(of(r, "peak_stress"), key=lambda g: -g["n"])
    assert (raw["n"], corrected["n"]) == (2, 1) and "corrected: strain_zero" in corrected["parameters"]
    assert raw["mean"] == pytest.approx(5e5) and raw["not_pooled"][0]["specimen_id"] == c
    text = tc.comparison_csv(r)
    rows = list(csv.reader(io.StringIO(text)))
    head = next(x for x in rows if "other_parameters" in x)
    line = next(x for x in rows if len(x) == len(head) and "residual_strain" in x and "0.3 MPa" in x[head.index("parameters")])
    assert "c1 (basis: raw; reference stress: 0 MPa)" in line[head.index("other_parameters")]
    assert "matched strain: 40 %" in text


def test_monotonic_means_need_the_same_method():
    ws = Workspace()
    e = np.linspace(0, .1, 201)
    ids = [add(ws.tensile, n, e, 1e9 * e * (1 - 2 * e)) for n in ("a", "b", "c")]
    for sid, hi in zip(ids, (.01, .01, .05)):
        ws.tensile.set_recipe(sid, window(.02))
        ws.tensile.set_mechanics(sid, {"secant": {"strain_a": 0, "strain_b": hi, "reference": "origin"}})
    ws.tensile.set_groups(True, [{"name": "M", "members": ids, "representative": None}])
    r = tc.compare_monotonic(ws.tensile, averaging=True)
    assert sorted(g["n"] for g in of(r, "secant_modulus")) == [1, 2]
    assert {g["parameters"] for g in of(r, "secant_modulus")} == {"strain range: 0–1 % from the origin", "strain range: 0–5 % from the origin"}
    assert [g["n"] for g in of(r, "young_modulus")] == [3]
    ws.tensile.set_recipe(ids[0], window(.03))
    assert sorted(g["n"] for g in of(tc.compare_monotonic(ws.tensile, averaging=True), "young_modulus")) == [1, 2]
    # Corrected specimens with other kinds of correction are not one basis.
    for sid, c in zip(ids, ({"toe": True}, {"strain_zero": {"value": .1, "unit": "%"}}, {"strain_zero": {"value": .2, "unit": "%"}})):
        ws.tensile.set_mechanics(sid, {"corrections": c})
    r = tc.compare_monotonic(ws.tensile, basis="corrected", averaging=True)
    assert sorted(g["n"] for g in of(r, "tensile_strength")) == [1, 2]


# ------------------------------------------------------------------ F3
def toe(hi=.019, **corrections):
    ws, e = Workspace(), np.linspace(0, .04, 401)
    sid = add(ws.tensile, "Toe", e, np.where(e < .01, 5e6 * (e / .01) ** 2, np.where(e <= .02, 1e9 * (e - .005), 15e6 + 5e7 * (e - .02))))
    ws.tensile.set_recipe(sid, {"modulus": {"strain_low": .011, "strain_high": hi}, "break_row_id": None})
    ws.tensile.set_mechanics(sid, {"corrections": {"toe": True, **corrections}, "offset_yield": {"offset": .002}})
    return ws, sid


@pytest.mark.parametrize("zero", [{}, {"strain_zero": {"value": .05, "unit": "%"}}])
def test_toe_only_shifts_the_strain_axis(zero):
    ws, sid = toe(**zero)
    m = ws.tensile.mechanics_view(sid)
    step = m["corrected"]["history"][-1]["parameters"]
    e = m["corrected"]["analysis"]["items"][0]
    assert e["quantity"] == "young_modulus" and e["value"] == step["modulus_pa"] == pytest.approx(1e9)
    rows = next(i for i in ws.tensile.samples[sid]["analysis"]["items"] if i["quantity"] == "young_modulus")
    if not zero:  # the same measured rows as the accepted raw result
        assert [e[k] for k in ("n", "row_id_first", "row_id_last")] == [rows[k] for k in ("n", "row_id_first", "row_id_last")]
    assert e["window"]["strain_low"] == pytest.approx(.011 - step["toe_strain"]) and "before the toe" in e["rows_note"]
    assert e["intercept_pa"] == pytest.approx(0, abs=1)
    y = method(ws, sid, basis="corrected")
    if not zero:
        raw = method(ws, sid)
        assert y["strain_at_yield"] == pytest.approx(raw["strain_at_yield"] - step["toe_strain"], abs=1e-12)
        assert y["value"] == pytest.approx(raw["value"]) and y["row_before_id"] == raw["row_before_id"]
    row = next(x for x in tc.compare_monotonic(ws.tensile, basis="corrected")["rows"] if x["quantity"] == "young_modulus")
    assert row["value"] == e["value"] and "before the toe is taken off" in row["parameters"]["E window"]


def test_without_toe_the_accepted_analysis_is_used():
    ws, sid = toe(toe=False, strain_zero={"value": .1, "unit": "%"})
    s = ws.tensile.samples[sid]
    ct = tm.corrected_trace(s["trace"], tm.validate(s["mechanics"]), s["recipe"]["modulus"], None)
    assert ws.tensile.mechanics_view(sid)["corrected"]["analysis"] == json.loads(json.dumps(tensile.analyze(ct, s["recipe"])))


# ------------------------------------------------------------------ F4
def test_result_identity_and_input_hashes_move_together():
    """Whatever changes the numbers of a comparison also changes the hashes the page compares, and the reverse for labels."""
    ws = Workspace()
    ws.load_demo()
    ws.tensile.cyclic.load_demo()
    ts, cs = ws.tensile, ws.tensile.cyclic
    ids, cids = ts.order, cs.order
    mono = lambda: tc.compare_monotonic(ts, window={"strain_low": .01, "strain_high": .5}, averaging=True)
    cyc = lambda: tc.compare_cyclic(cs, cycle=1, target_peak_strain=.5, peak_tolerance=.001, averaging=True)
    for run, kind, edits in (
            (mono, "monotonic", [lambda: ts.update_meta(ids[0], included=False), lambda: ts.update_meta(ids[0], included=True),
                                 lambda: ts.set_groups(True, [{**g, "members": g["members"][:-1]} for g in ts.groups]),
                                 lambda: ts.set_recipe(ids[1], {**ts.samples[ids[1]]["recipe"], "break_row_id": None}),
                                 lambda: ts.set_mechanics(ids[1], {"secant": {"strain_a": 0, "strain_b": .01, "reference": "origin"}}),
                                 lambda: ts.remove(ids[0])]),
            (cyc, "cyclic", [lambda: cs.update_meta(cids[0], included=False), lambda: cs.update_meta(cids[0], included=True),
                             lambda: cs.update_meta(cids[0], material="Other"),
                             lambda: cs.set_recipe(cids[0], {**cs.samples[cids[0]]["recipe"], "matched_strain": .2}),
                             lambda: cs.remove(cids[0])])):
        r = run()
        assert run()["result_sha256"] == r["result_sha256"]
        assert r["inputs"] == ts.state()["comparison_inputs"][kind]
        for edit in edits:
            edit()
            now = run()
            assert now["result_sha256"] != r["result_sha256"] and now["inputs"] != r["inputs"]
            with pytest.raises(tc.CompareError, match="compare again"):
                tc.check_displayed(now, r["result_sha256"])
            assert now["inputs"] == ts.state()["comparison_inputs"][kind]
            r = now


def test_changes_to_a_specimen_left_out_count():
    ws = Workspace()
    ws.load_demo()
    ts = ws.tensile
    a = ts.order[0]
    ts.update_meta(a, included=False)
    w = {"strain_low": 0, "strain_high": .5}
    r = tc.compare_monotonic(ts, window=w)
    assert a in [x["specimen_id"] for x in r["excluded"]]
    ts.set_recipe(a, {**ts.samples[a]["recipe"], "modulus": None})
    assert ts.state()["comparison_inputs"]["monotonic"] != r["inputs"]
    assert tc.compare_monotonic(ts, window=w)["result_sha256"] == r["result_sha256"]  # what the CSV holds is the same
    ts.update_meta(a, included=True)
    assert tc.compare_monotonic(ts, window=w)["result_sha256"] != r["result_sha256"]


def test_csv_route_refuses_another_result():
    app = server.App()
    app.ws.load_demo()
    app.ws.tensile.cyclic.load_demo()
    httpd = server.make_server(0, app)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def call(path, body):
        q = urllib.request.Request(f"http://127.0.0.1:{httpd.server_address[1]}/api/tensile/{path}", json.dumps(body).encode(),
                                   {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(q, timeout=20) as r:
                return r.status, r.read().decode("utf-8-sig")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()
    try:
        for path, exclude in (("compare", lambda: app.ws.tensile.update_meta(app.ws.tensile.order[0], included=False)),
                              ("compare-cyclic", lambda: app.ws.tensile.cyclic.update_meta(app.ws.tensile.cyclic.order[0], included=False))):
            shown = json.loads(call(path, {"averaging": True})[1])["result_sha256"]
            assert call(path + ".csv", {"averaging": True, "displayed_sha256": shown})[0] == 200
            exclude()
            code, text = call(path + ".csv", {"averaging": True, "displayed_sha256": shown})
            assert code == 400 and "compare again" in text
            assert call(path + ".csv", {"averaging": True})[0] == 200  # no displayed result named: as before
    finally:
        httpd.shutdown()
        httpd.server_close()


# ------------------------------------------------------------------ F5
def test_corrected_basis_reports_its_own_reason_and_warning():
    """The page shows these; see validation/tensile_review_fixes_browser.py."""
    ws, sid = toe()
    m = ws.tensile.samples[sid]["mechanics"]
    ws.tensile.set_mechanics(sid, {**m, "secant": {"strain_a": 0, "strain_b": .037, "reference": "origin"}})
    assert method(ws, sid, "secant_modulus")["valid"]
    assert method(ws, sid, "secant_modulus", "corrected")["reason"]
    ws.tensile.set_recipe(sid, {"modulus": {"strain_low": .002, "strain_high": .03}, "break_row_id": None})
    e = ws.tensile.mechanics_view(sid)["corrected"]["analysis"]["items"][0]
    assert any("not linear" in w for w in e["warnings"])


def test_same_number_that_means_another_crossing_on_the_corrected_curve_is_told():
    """Review #63 N1: one number serves both bases. With another zero strain it can be another point."""
    ws, sid = chosen(corrections={"toe": True})
    told = [w for w in method(ws, sid, basis="corrected")["warnings"] if "other rows" in w]
    assert not told                                                    # the same rows: nothing to tell
    ws, sid = chosen(corrections={"strain_zero": {"value": .5, "unit": "%"}})
    raw, corrected = method(ws, sid), method(ws, sid, basis="corrected")
    assert raw["valid"] and corrected["valid"]
    differs = (raw["row_before_id"], raw["row_after_id"]) != (corrected["row_before_id"], corrected["row_after_id"])
    told = [w for w in corrected["warnings"] if "Crossing 2 is on other rows than on the raw curve" in w]
    assert differs and len(told) == 1 and raw["row_before_id"] in told[0]
