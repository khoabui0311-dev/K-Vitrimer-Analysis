"""TH-02 to TH-05: pinned Library thermal tools and the DSC workbook methods on synthetic data."""
import csv
import hashlib
import json
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vitrifit2 import (linear_peak, numeric_dataset as nd, numeric_thermal as th, tga_mass_loss_steps, tga_maxdtg_onset,
                       tga_onset_core, thermal_analysis, thermal_revisions as revisions)
from vitrifit2.persistence import VitriFitStore
from vitrifit2.sample_profile import create_specimen
from vitrifit2.vendor import kpa_dsc, kpa_tga

ROOT = Path(__file__).parents[1]
MASS, RATE = dict(value=5, unit="mg"), dict(value=10, unit="°C/min")
COLUMNS = {"t": "t", "heat": "q"}


def dataset(quantity="Heat flow", unit="mW", factor=1.):
    path = ROOT / "examples/workbook/th05/DSC-Cycles.csv"
    _, _, *rows = csv.reader(path.read_text(encoding="utf-8").splitlines())
    return {"format": nd.FORMAT, "workbook": {"id": "cycles"},
            "columns": [dict(id="t", name="Temperature", quantity="Temperature", unit="°C"),
                        dict(id="q", name="Signal", quantity=quantity, unit=unit)],
            "rows": [[float(t), round(float(q) * factor, 12)] for t, q in rows],
            "display": dict(x="t", y1="q", y2=None)}


def span(lo, hi, scan=0):
    """Workbook rows of a temperature interval on one of the three passes."""
    if scan == 1:
        return [442 + int((219.5 - hi) * 2), 442 + int((219.5 - lo) * 2)]
    start = 1 if scan == 0 else 881
    return [start + int(lo * 2), start + int(hi * 2)]


def config(method, region, scan=0, **more):
    first, last = span(*region, scan)
    return dict(method=method, columns=COLUMNS, first=first, last=last, direction="cooling" if scan == 1 else "heating",
                sign="endo-up") | more


def metrics(r):
    return {m["name"]: m["value"] for m in r["metrics"]}


def test_vendor_files_match_the_pinned_library_blobs():
    pins = json.loads((ROOT / "vitrifit2/vendor/pins.json").read_text())
    assert len(pins["commit"]) == 40 and {t["id"] for t in pins["tools"]} == {"TGA-CORE-01", "DSC-CORE-01"}
    for tool in pins["tools"]:
        data = (ROOT / tool["path"]).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() == tool["git_blob_sha"], tool["id"]


def test_each_method_has_one_engine():
    assert tga_onset_core.tga_onset_two_window is kpa_tga.tga_onset_two_window
    assert tga_maxdtg_onset.tga_onset_at_max_dtg is kpa_tga.tga_onset_at_max_dtg
    assert tga_mass_loss_steps.tga_mass_loss_steps is kpa_tga.tga_mass_loss_steps
    assert thermal_analysis.analyze_dsc_window is kpa_dsc.analyze_dsc_window
    assert thermal_analysis.propose_segments is kpa_dsc.propose_segments
    assert linear_peak.linear_peak is kpa_dsc.linear_peak


def test_cycles_are_named_and_overlaid_unchanged():
    ds = dataset()
    view = th.trace(ds, "cycles", COLUMNS)
    assert [(c["label"], c["first"], c["last"]) for c in view["cycles"]] == [
        ("First heating", 1, 441), ("First cooling", 442, 881), ("Second heating", 882, 1321)]
    assert [s["label"] for s in view["scans"]] == [c["label"] for c in view["cycles"]]
    cfg = dict(method="cycles", columns=COLUMNS, first=1, last=1321, direction="cycles", sign="endo-up",
               windows=[[1, 441], [442, 881], [882, 1321]])
    r = th.analyze(ds, cfg)
    assert [s["name"] for s in r["series"]] == [c["label"] for c in view["cycles"]]
    assert r["series"][1]["rows"][0] == 442 and r["series"][1]["y"] == [row[1] for row in ds["rows"][441:881]]
    specific = th.analyze(ds, dict(cfg, specific=True, mass=MASS))
    assert specific["series"][0]["unit"] == "W/g"
    assert specific["series"][0]["y"][3] == pytest.approx(ds["rows"][3][1] / 5)
    # A blank row between passes does not renumber them.
    ds["rows"].insert(441, [None, None])
    assert [c["first"] for c in th.trace(ds, "cycles", COLUMNS)["cycles"]] == [1, 443, 883]
    ds["rows"][500][1] = None
    gap = th.analyze(ds, dict(cfg, last=1322, windows=[[1, 441], [443, 882], [883, 1322]]))
    assert [s["name"] for s in gap["series"]] == ["First heating", "First cooling", "First cooling", "Second heating"]
    assert 501 not in gap["rows"] and any("1 row(s) with missing" in w for w in gap["warnings"])
    for bad in ([[1, 441]], [[1, 500], [883, 1000]], [[1, 100], [200, 300]]):
        with pytest.raises(ValueError):
            th.analyze(dataset(), dict(cfg, windows=bad, first=bad[0][0], last=bad[-1][1]))


@pytest.mark.parametrize("scan", [0, 1, 2])
def test_glass_transition_onset_midpoint_endset_and_delta_cp(scan):
    low, high, mid = span(20, 50, scan), span(70, 90, scan), span(57, 63, scan)
    pre, post = (high, low) if scan == 1 else (low, high)
    cfg = config("step", (20, 90), scan, a=pre, b=post, energy=True, mass=MASS, rate=RATE)
    plain = metrics(th.analyze(dataset(), cfg))
    assert "Tg onset" not in plain
    r = th.analyze(dataset(), dict(cfg, c=mid))
    got = metrics(r)
    onset, endset = (65, 55) if scan == 1 else (55, 65)
    assert (got["Tg onset"], got["Tg midpoint"], got["Tg endset"]) == pytest.approx((onset, 60, endset))
    assert got["Apparent ΔCp"] == pytest.approx(.3) and got["Tg midpoint"] == plain["Tg midpoint"]
    assert r["construction"]["onset_endset"]["method"] == "dsc_tg_two_tangent_onset_endset_v1"
    flat = th.analyze(dataset(), dict(cfg, c=span(50.5, 53, scan)))
    assert "Tg onset" not in metrics(flat) and any("not reported" in w for w in flat["warnings"])


def test_events_enthalpy_sign_and_single_mass_normalization():
    melt = config("melting", (165, 195), 2, baseline="endpoint_chord", energy=True, mass=MASS, rate=RATE)
    r = th.analyze(dataset(), melt)
    assert metrics(r)["Melting peak"] == 180 and metrics(r)["Window ΔH"] == pytest.approx(30)
    cold = th.analyze(dataset(), config("cold_crystallization", (95, 125), 2, baseline="endpoint_chord", energy=True,
                                        mass=MASS, rate=RATE))
    assert metrics(cold)["Cold crystallization peak"] == 110 and metrics(cold)["Window ΔH"] == pytest.approx(-15)
    once = th.analyze(dataset(), dict(melt, specific=True))
    assert metrics(once)["Window ΔH"] == pytest.approx(30) and once["series"][0]["unit"] == "W/g"
    wg = dataset("Mass-normalized heat flow", "W/g", .2)
    same = {k: v for k, v in melt.items() if k != "mass"}
    assert metrics(th.analyze(wg, same))["Window ΔH"] == pytest.approx(30)
    for ds, cfg, text in ((wg, melt, "total heat flow"), (wg, dict(same, specific=True), "already"),
                          (dataset(), same, "sample mass"), (dataset(), dict(melt, sign="endo-down"), "eak|opposes")):
        with pytest.raises(ValueError, match=text):
            th.analyze(ds, cfg)
    with pytest.raises(ValueError, match="heating"):
        th.analyze(dataset(), config("cold_crystallization", (95, 125), 1, baseline="endpoint_chord"))


def test_analysis_leaves_the_dataset_unchanged_and_is_reproducible():
    ds = dataset()
    before = deepcopy(ds)
    cfg = config("melting", (165, 195), baseline="endpoint_chord")
    assert th.analyze(ds, cfg)["digest"] == th.analyze(ds, cfg)["digest"] and ds == before


def test_revisions_keep_passes_separate_and_reopen_without_recalculation(tmp_path, monkeypatch):
    store = VitriFitStore(tmp_path / "library")
    sample = store.create_sample(store.create_project("TH-05"), "Synthetic")
    sid = create_specimen(store, sample, "S1")
    key = nd.save_dataset(store, sample, request_id="thermal-05", title="Cycles", kind="workbook", dataset=dataset())["id"]

    def save(cfg):
        return revisions.save(store, key, sid, cfg, th.analyze(dataset(), cfg)["digest"])
    first = save(config("melting", (165, 195), 0, baseline="endpoint_chord"))
    second = save(config("melting", (165, 195), 2, baseline="endpoint_chord"))
    again = save(config("melting", (166, 194), 2, baseline="endpoint_chord"))
    assert first["parent_id"] is None and second["parent_id"] is None and again["parent_id"] == second["analysis_id"]
    assert {h["technique"] for h in revisions.history(store, sample)} == {"DSC"}
    monkeypatch.setattr(th, "analyze", lambda *a: pytest.fail("recalculated"))
    assert revisions.reopen(store, first["analysis_id"]) == first


def test_routes_accept_tga_and_dsc_selections():
    from vitrifit2.api import app
    client = TestClient(app)
    cfg = config("step", (20, 90), a=span(20, 50), b=span(70, 90), c=span(57, 63))
    r = client.post("/api/v2/numeric/thermal/analyze", json={"dataset": dataset(), "config": cfg})
    assert r.status_code == 200 and r.json()["technique"] == "DSC", r.text[:300]
    ds = dataset()
    ds["columns"][1].update(quantity="Mass", unit="mg")
    ds["rows"] = [[100 + i, 10 - i * .01] for i in range(60)]
    tga = dict(method="mass", columns={"t": "t", "mass": "q"}, first=1, last=60, direction="heating", gas="N2",
               reference_row=1, thresholds=[5], residue_at_c=[120.5])
    r = client.post("/api/v2/numeric/thermal/analyze", json={"dataset": ds, "config": tga})
    assert r.status_code == 200 and r.json()["thresholds"][0]["temperature_c"] == pytest.approx(150), r.text[:300]


def test_display_units_change_neither_results_nor_identity(tmp_path):
    from vitrifit2.snapshot_panel import prepare_snapshot, verify_sources
    store = VitriFitStore(tmp_path / "library")
    sample = store.create_sample(store.create_project("TH-06"), "Synthetic")
    sid = create_specimen(store, sample, "S1")
    ds = dataset()
    ds["columns"][1].update(quantity="Mass", unit="g")
    ds["rows"] = [[100 + i, round(.01 - i * .00001, 8)] for i in range(60)]
    key = nd.save_dataset(store, sample, request_id="units-06", title="Pan", kind="workbook", dataset=ds)["id"]
    cfg = dict(method="mass", columns={"t": "t", "mass": "q"}, first=1, last=60, direction="heating", gas="N2",
               reference_row=1, thresholds=[5])
    saved = revisions.save(store, key, sid, cfg, th.analyze(ds, cfg)["digest"])
    pin = {k: v for k, v in saved.items() if k not in ("series", "rows", "construction")}
    axis = dict(title="Mass", scale="linear", rangeMode="auto", min="", max="", tickSpacing="", reverse=False)
    traces = [dict(x=s["x"], y=s["y"], rows=s["rows"], role=s["role"], xUnit="°C", yUnit=s["unit"], axis="y1", label=s["name"],
                   xQuantity="Temperature", yQuantity="Mass", visible=True, inLegend=True, color="#126a77", width=1, size=3,
                   marker="diamond", dash="solid", pin={**pin, "series_index": i}) for i, s in enumerate(saved["series"])]
    shown = {}
    for unit in ("mg", "g", "µg"):
        snap = dict(kind="TGA", traces=deepcopy(traces), axes=dict(x={**axis, "unit": "°C"}, y1={**axis, "unit": unit}))
        verify_sources(store, dict(panels=[dict(kind="snapshot", snapshot=snap)]))
        visible, provenance, _ = prepare_snapshot(snap, 0, 1000)
        shown[unit] = visible[0][2][0]
        assert snap["traces"] == traces and provenance["sources"][0]["digest"] == saved["digest"]
    assert shown == pytest.approx({"mg": 10, "g": .01, "µg": 10000})
    assert revisions.reopen(store, saved["analysis_id"]) == saved and len(revisions.history(store, sample)) == 1
    traces[0]["y"][0] += .001
    with pytest.raises(ValueError, match="differ"):
        verify_sources(store, dict(panels=[dict(kind="snapshot", snapshot=dict(
            kind="TGA", traces=traces, axes=dict(x={**axis, "unit": "°C"}, y1={**axis, "unit": "mg"})))]))


# Traits seen in TA Instruments exports, reproduced with synthetic values.
def tga_like(temps, unit="% / °C"):
    return {"format": nd.FORMAT, "workbook": {"id": "pan"},
            "columns": [dict(id="t", name="Temperature", quantity="Temperature", unit="°C"),
                        dict(id="m", name="Weight", quantity="Relative mass", unit="%"),
                        dict(id="d", name="Deriv. Weight", quantity="DTG", unit=unit)],
            "rows": [[t, 100 - i * .5, -.5] for i, t in enumerate(temps)], "display": dict(x="t", y1="m", y2=None)}


def test_settling_and_isolated_repeats_are_listed_never_dropped():
    temps = [30, 30, 29.99, 30.02, *range(31, 60), 59, *range(60, 90)]
    ds, columns = tga_like(temps), {"t": "t", "mass": "m"}
    scan, = th.trace(ds, "mass", columns)["scans"]
    assert (scan["first"], scan["start"], scan["repeats"]) == (1, 4, [34])
    cfg = dict(method="mass", columns=columns, first=4, last=len(temps), direction="heating", gas="N2",
               mass=dict(value=10, unit="mg"), thresholds=[5])
    with pytest.raises(ValueError, match="workbook row 34.*Excluded rows"):
        th.analyze(ds, cfg)
    assert th.analyze(ds, dict(cfg, excluded_rows=[34]))["thresholds"][0]["status"] == "observed_row"
    steps = {k: v for k, v in cfg.items() if k != "thresholds"} | dict(method="steps", excluded_rows=[34])
    r = th.analyze(ds, dict(steps, windows=[[4, 20], [30, 50]]))
    assert metrics(r)["Step 2 change"] == 10 and [s["rows"] for s in r["series"] if s["role"] == "marker"] == [[4, 20], [30, 50]]
    with pytest.raises(ValueError, match="used rows"):
        th.analyze(ds, dict(steps, windows=[[4, 34]]))
    supplied = dict(method="supplied", columns=columns | {"dtg": "d"}, first=4, last=33, direction="heating", gas="N2",
                    mass=dict(value=10, unit="mg"), derivative="signed", tolerance=1e-9)
    ds["rows"][15][2] = -.8
    r = th.analyze(ds, supplied)
    assert metrics(r)["Maximum loss rate"] == .8 and r["conversions"]["dtg"]["from"] == "%/°C"


def test_a_noise_spike_is_flagged_but_not_smoothed():
    ds, columns = tga_like([100 + i * .1 for i in range(200)]), {"t": "t", "mass": "m"}
    for i, row in enumerate(ds["rows"]):
        row[0], row[1] = round(row[0], 3), round(100 - .05 * i - (.05 if i > 91 else .02 if i > 90 else 0), 4)
    r = th.analyze(ds, dict(method="dtg", columns=columns, first=1, last=200, direction="heating", gas="N2",
                            mass=dict(value=10, unit="mg"), derivative="temperature", tolerance=0))
    assert metrics(r)["Maximum loss rate"] == pytest.approx(.75) and any("Noise likely" in w for w in r["warnings"])


def test_dma_reversal_tolerance_is_explicit_and_recorded():
    temps = [v + (.3 if i % 5 == 0 else 0) for i, v in enumerate([-50 + .1 * k for k in range(400)])]
    ds = tga_like([round(t, 3) for t in temps])
    ds["columns"] = [ds["columns"][0], dict(id="x", name="Tan(delta)", quantity="Loss factor", unit="1")]
    ds["rows"] = [[row[0], 1 / (1 + (row[0] + 30.04) ** 2 / 25)] for row in ds["rows"]]
    ds["display"] = dict(x="t", y1="x", y2=None)
    columns = {"t": "t", "tan": "x"}
    assert len(th.trace(ds, "tan", columns)["scans"]) > 50
    assert len(th.trace(ds, "tan", columns, 1.)["scans"]) == 1
    cfg = dict(method="tan", columns=columns, first=1, last=400, direction="heating")
    with pytest.raises(ValueError, match="First at workbook row 2"):
        th.analyze(ds, cfg)
    r = th.analyze(ds, dict(cfg, reversal_tolerance_c=1.))
    assert abs(metrics(r)["Tα · tan δ peak"] + 30) < .15 and r["conditions"]["repeated_or_reversed_rows"] > 50
    with pytest.raises(ValueError, match="reverses"):
        th.analyze(ds, dict(cfg, reversal_tolerance_c=.05))
    with pytest.raises(ValueError, match="DMA"):
        th.trace(dataset(), "melting", COLUMNS, 1.)
