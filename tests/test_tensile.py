"""Tensile (stress–strain to break) engine, import, workspace and figures: synthetic known answers."""
import json
import threading
import urllib.request
from urllib.parse import quote

import numpy as np
import pytest

from vitrifit_dma import dataio, figures, synthetic, tensile
from vitrifit_dma.engine import DMAError
from vitrifit_dma.workspace import Workspace

GEOM = {"width_mm": 5.0, "thickness_mm": 0.5, "gauge_length_mm": 20.0}


def _trace(d=None, **kw):
    d = d or synthetic.tensile(**kw)
    n = len(d["strain"])
    return d, tensile.build_trace(sample_id="T", label="T", row_ids=[f"r{i}" for i in range(n)],
                                  stress=d["stress_mpa"].tolist(), strain=(d["strain"] * 100).tolist(),
                                  stress_unit="MPa", strain_unit="%")


def _import(raw, columns, geometry=GEOM):
    p = dataio.preview(raw, "t.csv")
    sm = p["suggested_tensile_mapping"]
    return dataio.import_tensile(raw, filename="t.csv", sample_id="S 1", label="S 1",
                                 mapping={k: v["index"] for k, v in sm.items()},
                                 units={k: v["unit"] for k, v in sm.items()},
                                 options={"encoding": p["encoding"], **{k: p["suggested"][k] for k in
                                          ("delimiter", "decimal", "skip_lines", "header_rows")}},
                                 geometry=geometry)


def test_known_answers_piecewise_linear():
    d, tr = _trace(e_mpa=50, kink_strain=0.04, hardening_mpa=5, strain_break=1.5, step=0.002)
    brk = tr["row_ids"][d["break_index"]]
    a = tensile.analyze(tr, {"modulus": {"strain_low": 0.004, "strain_high": 0.03}, "break_row_id": brk})
    v = {it["quantity"]: it for it in a["items"]}
    assert v["young_modulus"]["value"] == pytest.approx(50e6, rel=1e-9)
    assert v["young_modulus"]["r_squared"] == pytest.approx(1.0)
    assert v["tensile_strength"]["value"] == pytest.approx((50 * 0.04 + 5 * 1.46) * 1e6, rel=1e-9)
    assert v["strain_at_break"]["value"] == pytest.approx(1.5)
    assert v["stress_at_break"]["row_id"] == brk
    toughness = 0.5 * 50 * 0.04 ** 2 + (2.0 + 9.3) / 2 * 1.46  # MJ/m³, exact for a piecewise-linear curve
    assert v["toughness"]["value"] == pytest.approx(toughness * 1e6, rel=1e-9)
    # Oracle: numpy trapezoid over the same rows.
    e, s = np.asarray(tr["strain"]), np.asarray(tr["stress_pa"])
    assert v["toughness"]["value"] == pytest.approx(np.trapezoid(s[:d["break_index"] + 1], e[:d["break_index"] + 1]))
    assert all(it["valid"] for it in a["items"])


def test_modulus_window_past_kink_warns_nonlinear():
    d, tr = _trace(e_mpa=50, kink_strain=0.04, hardening_mpa=5)
    m = tensile.young_modulus(tr, {"strain_low": 0.0, "strain_high": 0.2}, None)
    assert m["valid"] and any("not linear" in w for w in m["warnings"])


def test_refusals_and_no_defaults():
    d, tr = _trace()
    a = tensile.analyze(tr, {})
    v = {it["quantity"]: it for it in a["items"]}
    assert "young_modulus" not in v  # no default window
    assert not v["toughness"]["valid"] and v["toughness"]["value"] is None
    assert not v["strain_at_break"]["valid"]
    assert v["tensile_strength"]["valid"] and v["tensile_strength"]["warnings"]  # all rows, with warning
    m = tensile.young_modulus(tr, {"strain_low": 0.0001, "strain_high": 0.0015}, None)
    assert not m["valid"] and "need ≥ 3" in m["reason"]
    m = tensile.young_modulus(tr, {"strain_low": 0.02, "strain_high": 0.01}, None)
    assert not m["valid"]
    with pytest.raises(DMAError):
        tensile.analyze(tr, {"break_row_id": "nope"})
    with pytest.raises(DMAError):
        tensile.analyze(tr, {"modulus": {"strain_low": 0.0}})
    with pytest.raises(DMAError):
        tensile.analyze(tr, {"extra": 1})


def test_break_limits_rows_used():
    d, tr = _trace(e_mpa=50, kink_strain=0.04, hardening_mpa=5, strain_break=1.0)
    early = tr["row_ids"][100]  # strain 0.2
    v = {it["quantity"]: it for it in tensile.analyze(tr, {"break_row_id": early})["items"]}
    assert v["strain_at_break"]["value"] == pytest.approx(0.2)
    assert v["tensile_strength"]["value"] == pytest.approx((2 + 5 * 0.16) * 1e6)
    # A modulus window wholly after the break has no rows.
    m = tensile.young_modulus(tr, {"strain_low": 0.3, "strain_high": 0.5}, early)
    assert not m["valid"]


def test_build_trace_units_and_refusals():
    rows = ["a", "b", "c"]
    tr = tensile.build_trace(sample_id="x", label="x", row_ids=rows, force=[0, 1, 2], displacement=[0, 0.1, 0.2],
                             force_unit="kN", displacement_unit="mm", geometry=GEOM)
    assert tr["stress_pa"][2] == pytest.approx(2000 / (5 * 0.5 * 1e-6))
    assert tr["strain"][2] == pytest.approx(0.01)
    with pytest.raises(DMAError, match="width and thickness"):
        tensile.build_trace(sample_id="x", label="x", row_ids=rows, force=[0, 1, 2], strain=[0, 1, 2])
    with pytest.raises(DMAError, match="gauge length"):
        tensile.build_trace(sample_id="x", label="x", row_ids=rows, stress=[0, 1, 2], displacement=[0, 1, 2])
    with pytest.raises(DMAError, match="non-finite|empty"):
        tensile.build_trace(sample_id="x", label="x", row_ids=rows, stress=[0, None, 2], strain=[0, 1, 2])
    with pytest.raises(DMAError):
        tensile.build_trace(sample_id="x", label="x", row_ids=rows, stress=[0, 1, 2], strain=[0, 1, 2],
                            strain_unit="in")


def test_import_both_layouts_agree():
    d = synthetic.tensile(e_mpa=50, kink_strain=0.04, hardening_mpa=5)
    pre = ["Instrument;synthetic", "Specimen;S 1", ""]
    a = _import(synthetic.tensile_to_csv(d, delimiter=";", decimal=",", preamble=pre).encode("cp1252"), "ss")
    b = _import(synthetic.tensile_to_csv(d, columns="force_displacement", **{"width_mm": 5, "thickness_mm": 0.5,
                                         "gauge_mm": 20}).encode("utf-8"), "fd")
    assert a["row_ids"][0] == "line-5"  # original file line (3 preamble lines + header)
    assert np.allclose(a["stress_pa"], b["stress_pa"], rtol=1e-12)
    assert np.allclose(a["strain"], b["strain"], rtol=1e-12)
    assert a["source"]["library_tool"] == "WB-IMPORT-01"
    with pytest.raises(DMAError, match="width and thickness"):
        _import(synthetic.tensile_to_csv(d, columns="force_displacement").encode(), "fd", geometry={})


def test_import_mapping_rules():
    raw = synthetic.tensile_to_csv(synthetic.tensile()).encode()
    p = dataio.preview(raw, "t.csv")
    opts = {"encoding": "utf-8", "delimiter": ",", "decimal": ".", "skip_lines": 0, "header_rows": 1}
    with pytest.raises(DMAError):
        dataio.import_tensile(raw, filename="t", sample_id="a", label="a", mapping={"stress": 2}, units={},
                              options=opts, geometry={})
    with pytest.raises(DMAError, match="only one role"):
        dataio.import_tensile(raw, filename="t", sample_id="a", label="a", mapping={"stress": 2, "strain": 2},
                              units={}, options=opts, geometry={})
    assert set(p["suggested_tensile_mapping"]) == {"time", "strain", "stress"}
    full = synthetic.tensile_to_csv(synthetic.tensile(), columns="full", width_mm=5, thickness_mm=0.5,
                                    gauge_mm=20).encode()
    assert set(dataio.preview(full, "t.csv")["suggested_tensile_mapping"]) == \
        {"time", "force", "length", "displacement", "stress", "strain"}


def test_workspace_demo_groups_project_roundtrip():
    ws = Workspace()
    ws.load_demo()
    ts = ws.tensile
    assert len(ts.order) == 6 and ts.group_summaries() == []  # averaging is opt-in
    assert [g["name"] for g in ts.groups] == ["Film A", "Blend B"]
    assert {s["import"]["sources"]["strain"] for s in ts.samples.values()} == {"length"}
    ts.set_groups(True, ts.groups)
    g = [x for x in ts.group_summaries() if x["quantity"] == "young_modulus" and x["group"] == "Film A"][0]
    vals = [ts.samples[s]["analysis"]["items"][0]["value"] for s in ("Film A-1", "Film A-2", "Film A-3")]
    assert g["n"] == 3 and g["mean"] == pytest.approx(np.mean(vals)) and g["sd"] == pytest.approx(np.std(vals, ddof=1))
    ts.update_meta("Blend B-1", label="Blend B-1 (edge)")
    groups = [dict(x) for x in ts.groups]
    groups[1]["representative"] = "Blend B-3"  # the user overrides the proposal
    ts.set_groups(True, groups)
    before = ts.results_rows()
    proj = json.loads(json.dumps(ws.to_project()))
    ws2 = Workspace()
    report = ws2.load_project(proj)
    assert all(r["data_identical"] for r in report) and sum(r.get("kind") == "tensile" for r in report) == 6
    assert ws2.tensile.results_rows() == before and ws2.tensile.averaging
    assert [r["used"] for r in ws2.tensile.representatives()][1] == "Blend B-3"
    ws2.tensile.remove("Blend B-3")  # removing the chosen representative falls back to the proposal
    assert ws2.tensile.representatives()[1]["chosen"] is None and ws2.tensile.representatives()[1]["used"]
    # Tampered stored file is refused.
    proj["tensile"]["samples"][0]["file"]["data_base64"] = proj["tensile"]["samples"][1]["file"]["data_base64"]
    with pytest.raises(ValueError, match="SHA-256"):
        Workspace().load_project(proj)
    # Old projects without a tensile part still open.
    old = json.loads(json.dumps(ws.to_project()))
    del old["tensile"]
    ws3 = Workspace()
    ws3.load_project(old)
    assert ws3.tensile.order == []


def _an(eb, smax, e):
    q = {"strain_at_break": eb, "tensile_strength": smax, "young_modulus": e}
    return {"items": [{"quantity": k, "value": v, "valid": True} for k, v in q.items()]}


def test_representative_proposal_known_answer():
    members = [("a", _an(1.0, 10.0, 100.0)), ("b", _an(1.2, 12.0, 120.0)), ("c", _an(1.4, 14.0, 140.0)),
               ("d", {"items": [{"quantity": "young_modulus", "value": 1.0, "valid": True}]})]
    p = tensile.representative_proposal(members)
    assert p["proposed"] == "b" and p["skipped"] == ["d"]
    sc = {s["sample_id"]: s["score"] for s in p["scores"]}
    assert sc["b"] == pytest.approx(0.0) and sc["a"] == pytest.approx(3 * 0.2 / 1.2)
    assert p["means"]["young_modulus"] == pytest.approx(120.0)
    tie = tensile.representative_proposal([("x", _an(1, 1, 1)), ("y", _an(1, 1, 1))])
    assert tie["proposed"] == "x" and tie["warnings"]
    none = tensile.representative_proposal([("d", members[3][1])])
    assert not none["valid"] and none["proposed"] is None


def test_length_source_and_true_measures_known_answers():
    eps = np.array([0.0, 0.01, 0.02, 0.5, 1.0])
    sig = np.array([0.0, 0.5, 1.0, 4.0, 6.0])  # MPa, engineering
    rows = [f"r{i}" for i in range(len(eps))]
    geom = {"width_mm": 5.0, "thickness_mm": 0.5, "gauge_length_mm": 20.0}
    force = sig * 2.5  # N: σ[MPa] × area 2.5 mm²
    kw = dict(sample_id="x", label="x", row_ids=rows, force=force.tolist(), length=(20 * (1 + eps)).tolist(),
              force_unit="N", length_unit="mm", geometry=geom)
    eng = tensile.build_trace(**kw)
    assert eng["calculation"]["strain_source"] == "length" and eng["calculation"]["stress_source"] == "force"
    assert np.allclose(eng["strain"], eps) and np.allclose(eng["stress_pa"], sig * 1e6)
    tru = tensile.build_trace(**kw, strain_measure="true", stress_measure="true")
    assert np.allclose(tru["strain"], np.log1p(eps)) and np.allclose(tru["stress_pa"], sig * (1 + eps) * 1e6)
    disp = tensile.build_trace(**{**kw, "length": None}, displacement=(20 * eps).tolist(), displacement_unit="mm")
    assert np.allclose(disp["strain"], eps)
    with pytest.raises(DMAError):
        tensile.build_trace(**kw, strain_measure="log")
    with pytest.raises(DMAError, match="1"):  # true strain needs 1 + ε > 0
        tensile.build_trace(**{**kw, "length": [20, 10, 0, -1, 5]}, strain_measure="true")


def test_set_measures_all_or_nothing_and_t4_needs_averaging():
    ws = Workspace()
    ws.load_demo()
    ts = ws.tensile
    e_before = ts.samples["Film A-1"]["analysis"]["items"][0]["value"]
    with pytest.raises(Exception):
        ts.set_measures({"strain": "true", "stress": "nominal"})
    assert ts.measures == {"strain": "engineering", "stress": "engineering"}
    ts.set_measures({"strain": "true", "stress": "true"})
    tr = ts.samples["Film A-1"]["trace"]
    assert tr["calculation"]["strain_measure"] == "true"
    assert ts.samples["Film A-1"]["analysis"]["items"][0]["value"] != e_before
    ts.set_measures({"strain": "engineering", "stress": "engineering"})
    assert ts.samples["Film A-1"]["analysis"]["items"][0]["value"] == pytest.approx(e_before)
    ts.set_figure_format({"template": "T4", "bar_property": "tensile_strength"})
    with pytest.raises(figures.FigureError, match="mean"):
        ts.figure_inputs()
    ts.set_groups(True, ts.groups)
    samples, groups = ts.figure_inputs()
    csv_text = figures.plotted_data_csv(samples, ts.figure_format, groups)
    lines = csv_text.strip().splitlines()
    assert lines[0].startswith("material") and len(lines) == 1 + 6
    png, _, checks = figures.export(samples, ts.figure_format, "png", groups=groups)
    assert png[:4] == b"\x89PNG" and not any(c["status"] == "FAIL" for c in checks)
    ts.set_figure_format({"template": "T3"})
    samples, _ = ts.figure_inputs()
    assert [s["label"] for s in samples] == ["Film A", "Blend B"]
    png, _, checks = figures.export(samples, ts.figure_format, "png")
    assert not any(c["status"] == "FAIL" for c in checks)


def test_geometry_change_reimports():
    ws = Workspace()
    d = synthetic.tensile(e_mpa=50, kink_strain=0.04, hardening_mpa=5)
    raw = synthetic.tensile_to_csv(d, columns="force_displacement").encode()
    p = dataio.preview(raw, "t.csv")
    sm = p["suggested_tensile_mapping"]
    s = ws.tensile.add_sample(raw, filename="t.csv", label="t", mapping={k: v["index"] for k, v in sm.items()},
                              units={k: v["unit"] for k, v in sm.items()},
                              options={"encoding": "utf-8", "delimiter": ",", "decimal": ".", "skip_lines": 0,
                                       "header_rows": 1}, geometry=GEOM,
                              recipe={"modulus": {"strain_low": 0.004, "strain_high": 0.03}, "break_row_id": None})
    e1 = s["analysis"]["items"][0]["value"]
    ws.tensile.set_geometry("t", {**GEOM, "thickness_mm": 1.0})
    assert ws.tensile.samples["t"]["analysis"]["items"][0]["value"] == pytest.approx(e1 / 2)
    with pytest.raises(ValueError):
        ws.tensile.set_geometry("t", {"width_mm": 5})


@pytest.mark.parametrize("template", ["T1", "T2"])
def test_figures_exact_size_and_checks(tmp_path, template):
    ws = Workspace()
    ws.load_demo()
    ws.tensile.set_groups(True, ws.tensile.groups)
    samples, groups = ws.tensile.figure_inputs()
    fmt = {"template": template, "height_mm": 62 if template == "T1" else 90, "show_modulus_fit": True}
    png, mime, checks = figures.export(samples, fmt, "png", groups=groups)
    from PIL import Image
    import io
    with Image.open(io.BytesIO(png)) as im:
        w, h = im.size  # within one pixel of the exact physical size at 600 dpi
        assert abs(w - 82.55 / 25.4 * 600) <= 1 and abs(h - fmt["height_mm"] / 25.4 * 600) <= 1
    status = {c["rule"]: c["status"] for c in checks}
    assert status["column_width"] == "PASS" and status["live_text_size"] == "PASS"
    svg, _, _ = figures.export(samples, fmt, "svg", groups=groups)
    assert b"<svg" in svg[:400]
    csv_text = figures.plotted_data_csv(samples, fmt)
    assert csv_text.splitlines()[0].startswith("specimen_id")


def test_plotted_csv_stops_at_break_unless_asked():
    ws = Workspace()
    ws.load_demo()
    samples, _ = ws.tensile.figure_inputs()
    one = [samples[0]]
    n_all = len(one[0]["trace"]["row_ids"])
    cut = figures.plotted_data_csv(one, {"template": "T1"}).strip().splitlines()
    full = figures.plotted_data_csv(one, {"template": "T1", "truncate_at_break": False}).strip().splitlines()
    assert len(full) - 1 == n_all and len(cut) - 1 == n_all - 6
    with pytest.raises(figures.FigureError):
        figures.validate_format({"template": "T1", "strain_unit": "in"})
    with pytest.raises(figures.FigureError):
        figures.validate_format({"template": "F1"}, kind="tensile")


def test_http_tensile_flow():
    from vitrifit_dma.server import make_server
    httpd = make_server(0)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}/api/"

    def call(path, body=None, method=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(base + path, data=data, method=method or ("POST" if body is not None else "GET"),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req) as r:
            raw = r.read()
            return json.loads(raw) if r.headers.get_content_type() == "application/json" and \
                not r.headers.get("Content-Disposition") else raw

    try:
        import base64
        d = synthetic.tensile(e_mpa=50, kink_strain=0.04, hardening_mpa=5)
        raw = synthetic.tensile_to_csv(d, columns="force_displacement").encode()
        b64 = base64.b64encode(raw).decode()
        p = call("preview", {"filename": "t.csv", "data_base64": b64})
        sm = p["suggested_tensile_mapping"]
        r = call("tensile/import", {"filename": "t.csv", "data_base64": b64, "label": "Spec 1",
                                    "mapping": {k: v["index"] for k, v in sm.items()},
                                    "units": {k: v["unit"] for k, v in sm.items()},
                                    "options": {"encoding": "utf-8", "delimiter": ",", "decimal": ".",
                                                "skip_lines": 0, "header_rows": 1}, "geometry": GEOM})
        sid = r["sample_id"]
        tr = call("tensile/trace/" + quote(sid))
        brk = tr["row_ids"][d["break_index"]]
        r = call(f"tensile/sample/{quote(sid)}/recipe",
                 {"recipe": {"modulus": {"strain_low": 0.004, "strain_high": 0.03}, "break_row_id": brk}})
        rows = {x["quantity"]: x for x in r["state"]["tensile"]["samples"][0]["rows"]}
        assert rows["young_modulus"]["value"] == pytest.approx(50e6, rel=1e-9)
        r = call(f"tensile/sample/{quote(sid)}/import", {"geometry": {**GEOM, "thickness_mm": 1.0}})
        rows = {x["quantity"]: x for x in r["state"]["tensile"]["samples"][0]["rows"]}
        assert rows["young_modulus"]["value"] == pytest.approx(25e6, rel=1e-9)
        st = call("tensile/measures", {"measures": {"strain": "true", "stress": "engineering"}})
        assert st["tensile"]["measures"]["strain"] == "true"
        st = call("tensile/groups", {"enabled": True, "groups": [{"name": "M", "members": [sid],
                                                                    "representative": sid}]})
        assert st["tensile"]["representatives"][0]["used"] == sid
        csv_bytes = call("tensile/results.csv")
        assert b"young_modulus" in csv_bytes
        png = call("figure/export", {"figure_kind": "tensile", "format": {"template": "T1"}, "kind": "png"})
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
        with pytest.raises(urllib.error.HTTPError) as e:
            call(f"tensile/sample/{quote(sid)}/recipe", {"recipe": {"break_row_id": "line-999999"}})
        assert e.value.code == 400
        st = call("tensile/sample/" + quote(sid), method="DELETE")
        assert st["tensile"]["samples"] == []
    finally:
        httpd.shutdown()
        httpd.server_close()
