"""Known-answer tests for the DMA temperature-ramp engine (synthetic data only)."""
import math

import numpy as np
import pytest

from vitrifit_dma import engine, synthetic
from vitrifit_dma.engine import DMAError


def make_trace(data=None, **kw):
    d = data or synthetic.ramp(**kw)
    n = len(d["temperature_c"])
    return engine.build_trace(sample_id="S1", label="Sample 1", row_ids=[f"r{i}" for i in range(n)],
                              temperature=d["temperature_c"].tolist(), storage=d["storage_mpa"].tolist(),
                              loss=d["loss_mpa"].tolist(), time=d["time_min"].tolist(), time_unit="min",
                              modulus_unit="MPa")


def segment(trace, thr=2.0, k=0):
    return engine.propose_segments(trace["temperature_c"], reversal_threshold_c=thr)[k]


# ---------------------------------------------------------------- trace

def test_units_are_normalised_to_celsius_and_pascal():
    tr = engine.build_trace(sample_id="k", label="", row_ids=list("abcd"), temperature=[300, 310, 320, 330],
                            storage=[2, 1.5, 1, 0.5], loss=[0.1, 0.2, 0.3, 0.1], temperature_unit="K",
                            modulus_unit="GPa")
    assert tr["temperature_c"] == pytest.approx([26.85, 36.85, 46.85, 56.85])
    assert tr["storage_pa"][0] == 2e9
    assert tr["tan_delta"][1] == pytest.approx(0.2 / 1.5)
    assert tr["declared_units"] == {"temperature": "K", "modulus": "GPa", "time": None}


def test_loss_derived_from_tan_delta_is_flagged():
    tr = engine.build_trace(sample_id="t", label="", row_ids=list("abcd"), temperature=[1, 2, 3, 4],
                            storage=[10, 10, 10, 10], tan_delta=[0.1, 0.2, 0.3, 0.4], modulus_unit="kPa")
    assert tr["loss_pa"] == pytest.approx([1e3, 2e3, 3e3, 4e3])
    assert tr["loss_origin"].startswith("derived")
    assert any("derived" in w for w in tr["warnings"])


def test_measured_tan_delta_mismatch_is_warned_not_corrected():
    tr = engine.build_trace(sample_id="m", label="", row_ids=list("abcd"), temperature=[1, 2, 3, 4],
                            storage=[10, 10, 10, 10], loss=[1, 2, 3, 4], tan_delta=[0.1, 0.2, 0.3, 0.5])
    assert tr["tan_delta"] == pytest.approx([0.1, 0.2, 0.3, 0.4])  # computed E''/E' by default (TH-01)
    assert tr["tan_delta_mismatch_max"] == pytest.approx(0.25)
    assert any("differs" in w for w in tr["warnings"])
    measured = engine.build_trace(sample_id="m", label="", row_ids=list("abcd"), temperature=[1, 2, 3, 4],
                                  storage=[10, 10, 10, 10], loss=[1, 2, 3, 4], tan_delta=[0.1, 0.2, 0.3, 0.5],
                                  tan_delta_source="measured")
    assert measured["tan_delta"][-1] == 0.5


@pytest.mark.parametrize("kw,msg", [
    (dict(storage=[1, None, 1, 1]), "empty cell at b"),
    (dict(storage=[1, -1, 1, 1]), "positive"),
    (dict(loss=[0, -0.1, 0, 0]), "non-negative"),
    (dict(temperature=[1, 2, float("nan"), 4]), "non-finite"),
])
def test_bad_values_are_refused_with_row(kw, msg):
    base = dict(sample_id="x", label="", row_ids=list("abcd"), temperature=[1, 2, 3, 4], storage=[1, 1, 1, 1],
                loss=[0.1, 0.1, 0.1, 0.1])
    with pytest.raises(DMAError, match=msg):
        engine.build_trace(**{**base, **kw})


# ---------------------------------------------------------------- segments

def test_heat_cool_heat_segments():
    tr = make_trace(synthetic.heat_cool_heat())
    segs = engine.propose_segments(tr["temperature_c"], reversal_threshold_c=2.0)
    assert [s["direction"] for s in segs] == ["heating", "cooling", "heating"]
    assert segs[0]["temperature_max_c"] == 200.0 and segs[1]["temperature_min_c"] == 20.0


def test_window_with_reversal_is_refused():
    t = [20, 30, 40, 35, 45, 50]
    with pytest.raises(DMAError, match="reverses"):
        engine.check_window(t, 0, 5, "heating", 2.0)
    with pytest.raises(DMAError, match="at least 2"):
        engine.check_window([20, 20.5, 21, 21.5], 0, 3, "heating", 2.0)


# ---------------------------------------------------------------- Tα

def test_tan_delta_peak_is_observed_maximum():
    tr = make_trace()
    w = engine.window_from_temperature(tr, segment(tr), 80, 130)
    p = engine.tan_delta_peak(tr, w, 2.0)
    assert p["valid"] and p["value"] == 105.0 and p["peak_value"] == pytest.approx(1.0)
    assert p["row_id"] == "r170"


def test_peak_at_window_edge_or_tied_is_invalid():
    tr = make_trace()
    w = engine.window_from_temperature(tr, segment(tr), 80, 100)
    p = engine.tan_delta_peak(tr, w, 2.0)
    assert not p["valid"] and p["value"] is None and "edge" in p["reason"]
    tied = engine.build_trace(sample_id="t", label="", row_ids=list("abcdef"), temperature=[1, 4, 7, 10, 13, 16],
                              storage=[1] * 6, loss=[0.1, 0.5, 0.9, 0.9, 0.5, 0.1])
    w = {"row_start": 0, "row_end": 5, "direction": "heating"}
    assert "Tied" in engine.tan_delta_peak(tied, w, 2.0)["reason"]


def test_two_tan_delta_peaks_are_proposed_and_selected_separately():
    tr = make_trace(peaks=((60.0, 0.15, 8.0), (110.0, 1.0, 9.0)), base=0.02)
    cands = engine.tan_delta_peak_candidates(tr, segment(tr))
    assert [c["temperature_c"] for c in cands] == [60.0, 110.0]
    recipe = {"peaks": [{"label": "Tα1", "t_low": cands[0]["suggested_window_c"][0],
                         "t_high": cands[0]["suggested_window_c"][1]},
                        {"label": "Tα2", "t_low": cands[1]["suggested_window_c"][0],
                         "t_high": cands[1]["suggested_window_c"][1]}]}
    a = engine.analyze(tr, recipe)
    got = {i["label"]: i["value"] for i in a["items"]}
    assert got == {"Tα1": 60.0, "Tα2": 110.0}


def test_noise_does_not_create_candidates_above_prominence_floor():
    tr = make_trace(noise=0.002, seed=3)
    cands = engine.tan_delta_peak_candidates(tr, segment(tr))
    assert len(cands) >= 1 and abs(cands[np.argmax([c["prominence"] for c in cands])]["temperature_c"] - 105) <= 1


def test_fwhm_of_gaussian_peak():
    tr = make_trace()
    w = engine.window_from_temperature(tr, segment(tr), 70, 140)
    p = engine.tan_delta_peak(tr, w, 2.0)
    shape = engine.tan_delta_peak_shape(tr, w, p, baseline="zero")
    assert shape["valid"]
    assert shape["value"] == pytest.approx(2 * 9 * math.sqrt(math.log(2)), abs=0.01)
    narrow = engine.window_from_temperature(tr, segment(tr), 100, 110)
    p2 = engine.tan_delta_peak(tr, narrow, 2.0)
    assert not engine.tan_delta_peak_shape(tr, narrow, p2)["valid"]


def test_loss_modulus_peak():
    tr = make_trace()
    w = engine.window_from_temperature(tr, segment(tr), 70, 125)
    p = engine.loss_modulus_peak(tr, w, 2.0)
    t = np.asarray(tr["temperature_c"])
    sel = (t >= 70) & (t <= 125)
    assert p["valid"] and p["value"] == float(t[sel][np.argmax(np.asarray(tr["loss_pa"])[sel])])


# ---------------------------------------------------------------- onset

def piecewise_log_trace():
    t = np.arange(20.0, 140.5, 1.0)
    log_e = np.where(t <= 80, 9.4 - 0.002 * t, 9.4 - 0.002 * 80 - 0.05 * (t - 80))
    e = 10 ** log_e
    return engine.build_trace(sample_id="p", label="", row_ids=[f"r{i}" for i in range(len(t))],
                              temperature=t.tolist(), storage=e.tolist(), loss=(0.05 * e).tolist(), modulus_unit="Pa")


def test_onset_intersection_known_answer_and_independent_oracle():
    tr = piecewise_log_trace()
    seg = segment(tr)
    g = engine.window_from_temperature(tr, seg, 30, 70)
    tw = engine.window_from_temperature(tr, seg, 90, 120)
    res = engine.storage_modulus_onset(tr, g, tw, 2.0)
    assert res["valid"] and res["value"] == pytest.approx(80.0, abs=1e-9)
    # Independent oracle: numpy polyfit on the same rows (TH-01 uses plain OLS too).
    t = np.asarray(tr["temperature_c"]); y = np.log10(tr["storage_pa"])
    m1, b1 = np.polyfit(t[10:51], y[10:51], 1)
    m2, b2 = np.polyfit(t[70:101], y[70:101], 1)
    assert res["value"] == pytest.approx((b2 - b1) / (m1 - m2), rel=1e-12)


def test_onset_refusals():
    tr = piecewise_log_trace()
    seg = segment(tr)
    a = engine.window_from_temperature(tr, seg, 30, 70)
    b = engine.window_from_temperature(tr, seg, 90, 120)
    assert "lower temperature" in engine.storage_modulus_onset(tr, b, a, 2.0)["reason"]
    over = engine.window_from_temperature(tr, seg, 60, 95)
    assert "overlap" in engine.storage_modulus_onset(tr, a, over, 2.0)["reason"]


# ---------------------------------------------------------------- moduli, ν, replicates

def test_modulus_at_temperature_interpolates_between_measured_rows():
    tr = engine.build_trace(sample_id="i", label="", row_ids=list("abcde"), temperature=[150, 160, 170, 180, 190],
                            storage=[10, 9, 8, 7, 6], loss=[1] * 5)
    w = {"row_start": 0, "row_end": 4, "direction": "heating"}
    r = engine.modulus_at_temperature(tr, w, 165, 2.0, quantity="rubbery_modulus")
    assert r["valid"] and r["value"] == pytest.approx(8.5e6) and r["source_rows"] == ["b", "c"]
    assert engine.modulus_at_temperature(tr, w, 170, 2.0, quantity="x")["source_rows"] == ["c"]
    assert not engine.modulus_at_temperature(tr, w, 200, 2.0, quantity="x")["valid"]


def test_crosslink_density_known_answer():
    t_c = 150.0
    e = 3 * engine.GAS_CONSTANT * (t_c + 273.15) * 1000.0  # ν = 1000 mol/m³
    res = engine.crosslink_density({"valid": True, "value": e, "temperature_c": t_c}, density_g_cm3=1.2)
    assert res["value"] == pytest.approx(1000.0)
    assert res["mc_g_mol"] == pytest.approx(1200.0)


def test_non_flat_plateau_is_warned():
    tr = make_trace(er=8.0)
    seg = segment(tr)
    flat = engine.modulus_window_mean(tr, engine.window_from_temperature(tr, seg, 160, 190), 2.0, quantity="r")
    assert flat["valid"] and not any("not a flat" in w for w in flat["warnings"])
    assert flat["value"] == pytest.approx(8e6, rel=1e-2)
    slope = engine.modulus_window_mean(tr, engine.window_from_temperature(tr, seg, 95, 125), 2.0, quantity="r")
    assert any("not a flat" in w for w in slope["warnings"])


def test_replicate_summary_uses_only_chosen_valid_values():
    s = engine.replicate_summary([("a", {"valid": True, "value": 100.0}), ("b", {"valid": True, "value": 104.0}),
                                  ("c", {"valid": False, "value": None})])
    assert s["mean"] == 102.0 and s["sd"] == pytest.approx(math.sqrt(8)) and s["n"] == 2 and s["skipped"] == ["c"]
    assert engine.replicate_summary([("a", {"valid": True, "value": 1.0})])["sd"] is None


# ---------------------------------------------------------------- full recipe

def test_full_recipe_items_are_independent():
    tr = make_trace()
    recipe = {"peaks": [{"label": "Tα", "t_low": 80, "t_high": 130}, {"label": "bad", "t_low": 80, "t_high": 95}],
              "onset": {"glassy": [40, 75], "transition": [90, 100]},
              "glassy_modulus": {"mode": "point", "temperature_c": 30},
              "rubbery_modulus": {"mode": "window", "t_low": 150, "t_high": 180},
              "density_g_cm3": 1.2}
    a = engine.analyze(tr, recipe)
    by = {i["label"]: i for i in a["items"]}
    assert by["Tα"]["value"] == 105.0 and not by["bad"]["valid"]
    assert by["E′ onset"]["valid"] and 80 < by["E′ onset"]["value"] < 95
    assert by["ν"]["value"] == pytest.approx(by["E′ rubbery"]["value"] / (3 * engine.GAS_CONSTANT *
                                                                          (by["E′ rubbery"]["temperature_c"] + 273.15)))
    assert a["heating_rate"]["value"] == pytest.approx(3.0)
    rows = engine.summary_rows(a)
    assert {"Tα", "FWHM Tα", "Mc"} <= {r["label"] for r in rows}
    assert a["data_sha256"] == tr["data_sha256"] and len(a["data_sha256"]) == 64


def test_analysis_on_cooling_segment():
    tr = make_trace(synthetic.heat_cool_heat())
    a = engine.analyze(tr, {"segment": 1, "peaks": [{"label": "Tα cool", "t_low": 80, "t_high": 130}]})
    assert a["segment"]["direction"] == "cooling" and a["items"][0]["value"] == 105.0
