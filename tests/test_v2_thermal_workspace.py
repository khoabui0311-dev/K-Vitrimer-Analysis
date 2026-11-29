"""Synthetic-physics, segmentation, immutability and legacy-parity tests for the thermal workspace."""
import io
import json
import sqlite3
from zipfile import ZipFile

import numpy as np
import pytest

from vitrifit2.persistence import VitriFitStore
from vitrifit2.sample_profile import create_measurement, create_specimen
from vitrifit2.thermal_analysis import (
    analyze_dma_ramp, analyze_dma_window, analyze_dsc_trace, analyze_dsc_window,
    propose_segments,
)
from vitrifit2.thermal_workflow import (
    attach_thermal_workspace_file, create_thermal_workspace_analysis,
    get_thermal_analysis, get_thermal_workspace_analysis, import_thermal_csv,
    list_thermal_analyses, list_thermal_workspace_analyses,
    open_thermal_workspace_trace, verify_thermal_workspace_analysis,
)

DMA_COLS = {"temperature_c": "T", "storage_modulus": "Ep", "loss_modulus": "Epp"}


def cycle(rng=None, noise=0.0):
    """30 -> 150 heating, 150 -> 30 cooling, 30 -> 150 heating, 1 degC steps."""
    up, down = np.arange(30.0, 151.0), np.arange(149.0, 29.0, -1.0)
    t = np.concatenate([up, down, np.arange(31.0, 151.0)])
    if noise:
        t = t + rng.normal(0, noise, t.size)
    return t


# ------------------------------------------------------------------ segments
def test_segments_are_exact_and_keep_row_identities():
    t = cycle()
    seg = propose_segments(t, reversal_threshold_c=5)
    assert [(s["direction"], s["row_start"], s["row_end"]) for s in seg] == [
        ("heating", 0, 120), ("cooling", 121, 240), ("heating", 241, 360)]
    assert sum(s["n_points"] for s in seg) == len(t)            # every row in exactly one segment
    assert seg[0]["temperature_max_c"] == 150 and seg[1]["temperature_min_c"] == 30


def test_noise_below_threshold_does_not_create_segments():
    rng = np.random.default_rng(3)
    seg = propose_segments(cycle(rng, noise=0.4), reversal_threshold_c=5)
    assert [s["direction"] for s in seg] == ["heating", "cooling", "heating"]


def test_flat_trace_is_undetermined_and_threshold_is_explicit():
    seg = propose_segments([25.0] * 6, reversal_threshold_c=1)
    assert seg[0]["direction"] == "undetermined"
    for bad in (0, -1, True, None, float("nan"), "5"):
        with pytest.raises(ValueError):
            propose_segments([1, 2, 3, 4], reversal_threshold_c=bad)


# --------------------------------------------------------- DMA legacy parity
def test_dma_window_matches_legacy_values_on_full_monotonic_ramp():
    t = np.arange(20.0, 100.0, 2)
    ep = 1e9 * np.exp(-((t - 60) / 25) ** 2) + 1e7
    epp = 3e7 * np.exp(-((t - 62) / 8) ** 2) + 1e5
    legacy = analyze_dma_ramp(t, ep, epp)
    new = analyze_dma_window(t, ep, epp, modulus_unit="Pa", row_start=0, row_end=len(t) - 1,
                             direction="heating", reversal_threshold_c=5)
    np.testing.assert_array_equal(new["storage_modulus_pa"], legacy["storage_modulus_pa"])
    np.testing.assert_array_equal(new["tan_delta"], legacy["tan_delta"])
    assert new["tan_delta_peak"]["temperature_c"] == legacy["tan_delta_peak_temperature_c"]
    assert new["row_index"] == list(range(len(t)))
    assert new["csv_line"][0] == 2                              # header is line 1


def test_dma_peak_row_identity_and_unit_scaling():
    t = [20, 30, 40, 50, 60]
    r = analyze_dma_window(t, [1000, 900, 700, 500, 400], [100, 180, 350, 100, 40], modulus_unit="MPa",
                           row_start=0, row_end=4, direction="heating", reversal_threshold_c=5)
    assert r["tan_delta_peak"]["row_index"] == 2 and r["tan_delta_peak"]["temperature_c"] == 40
    assert r["tan_delta_peak"]["value"] == pytest.approx(.5)
    assert r["storage_modulus_pa"][0] == 1e9 and r["storage_modulus_onset"] is None


def test_endpoint_or_tied_peak_is_not_claimed():
    flat = analyze_dma_window([20, 30, 40, 50], [100] * 4, [10, 20, 30, 40], modulus_unit="Pa",
                              row_start=0, row_end=3, direction="heating", reversal_threshold_c=5)
    assert flat["tan_delta_peak"]["temperature_c"] is None and not flat["tan_delta_peak"]["is_interior"]
    tied = analyze_dma_window([20, 30, 40, 50, 60], [100] * 5, [10, 30, 30, 20, 10], modulus_unit="Pa",
                              row_start=0, row_end=4, direction="heating", reversal_threshold_c=5)
    assert tied["tan_delta_peak"]["temperature_c"] is None and not tied["tan_delta_peak"]["is_unique"]


# --------------------------------------------------------- onset ground truth
def log_modulus_piecewise(t, t0, m1, m2, a=9.0):
    """log10 E' made of two exact lines meeting at t0 -> analytic onset == t0."""
    return np.where(t <= t0, a + m1 * (t - t0), a + m2 * (t - t0))


def test_onset_recovers_exact_tangent_intersection_piecewise_lines():
    t = np.arange(30.0, 181.0, 1.0)
    ep = 10 ** log_modulus_piecewise(t, 100.0, -0.002, -0.06)
    r = analyze_dma_window(t, ep, ep * 0.05, modulus_unit="Pa", row_start=0, row_end=len(t) - 1,
                           direction="heating", reversal_threshold_c=5,
                           onset_windows={"glassy": {"row_start": 5, "row_end": 50},
                                          "transition": {"row_start": 80, "row_end": 120}})
    o = r["storage_modulus_onset"]
    assert o["valid"] and o["onset_temperature_c"] == pytest.approx(100.0, abs=1e-8)
    assert o["glassy"]["slope_log10_per_c"] == pytest.approx(-0.002)
    assert o["transition"]["slope_log10_per_c"] == pytest.approx(-0.06)
    assert o["glassy"]["r_squared"] == pytest.approx(1.0) and "not a validated Tg" in o["caveat"]


def test_onset_logistic_ground_truth_and_cooling_gives_same_value():
    # log10 E' = A - B/(1+exp(-(T-T0)/w)): tangent at inflection meets the glassy plateau at T0 - 2w.
    t = np.arange(30.0, 181.0, 0.5)
    T0, w = 120.0, 3.0
    ep = 10 ** (9.0 - 3.0 / (1 + np.exp(-(t - T0) / w)))
    kw = dict(modulus_unit="Pa", reversal_threshold_c=5,
              onset_windows={"glassy": {"row_start": 0, "row_end": 60},
                             "transition": {"row_start": int(np.argmin(abs(t - (T0 - 1.5)))),
                                            "row_end": int(np.argmin(abs(t - (T0 + 1.5))))}})
    heat = analyze_dma_window(t, ep, ep * .05, row_start=0, row_end=len(t) - 1, direction="heating", **kw)
    assert heat["storage_modulus_onset"]["onset_temperature_c"] == pytest.approx(T0 - 2 * w, abs=0.3)
    # Same physics recorded on a cooling run (rows reversed): windows are row ids of the *source* file.
    n = len(t)
    kw["onset_windows"] = {k: {"row_start": n - 1 - v["row_end"], "row_end": n - 1 - v["row_start"]}
                           for k, v in kw["onset_windows"].items()}
    cool = analyze_dma_window(t[::-1], ep[::-1], ep[::-1] * .05, row_start=0, row_end=n - 1,
                              direction="cooling", **kw)
    assert cool["storage_modulus_onset"]["onset_temperature_c"] == pytest.approx(
        heat["storage_modulus_onset"]["onset_temperature_c"], abs=1e-9)
    assert cool["tan_delta_peak"]["temperature_c"] == heat["tan_delta_peak"]["temperature_c"]


def test_onset_refuses_invalid_selections_instead_of_guessing():
    t = np.arange(30.0, 181.0)
    ep = 10 ** log_modulus_piecewise(t, 100.0, -0.002, -0.06)
    base = dict(modulus_unit="Pa", row_start=0, row_end=len(t) - 1, direction="heating", reversal_threshold_c=5)
    ok_g, ok_t = {"row_start": 5, "row_end": 50}, {"row_start": 80, "row_end": 120}
    def run(g, tr):
        return analyze_dma_window(t, ep, ep * .1, onset_windows={"glassy": g, "transition": tr}, **base)
    with pytest.raises(ValueError, match="overlap"):
        run(ok_g, {"row_start": 40, "row_end": 100})
    with pytest.raises(ValueError, match="at least 4"):
        run(ok_g, {"row_start": 80, "row_end": 82})
    with pytest.raises(ValueError, match="inside"):
        run(ok_g, {"row_start": 80, "row_end": 999})
    with pytest.raises(ValueError, match="explicit"):
        analyze_dma_window(t, ep, ep * .1, onset_windows={"glassy": ok_g}, **base)
    swapped = run(ok_t, ok_g)["storage_modulus_onset"]         # glassy window placed above transition
    assert not swapped["valid"] and swapped["onset_temperature_c"] is None and swapped["reason"]
    parallel = run({"row_start": 5, "row_end": 30}, {"row_start": 35, "row_end": 60})["storage_modulus_onset"]
    assert not parallel["valid"] and parallel["onset_temperature_c"] is None   # same straight line: no steeper tangent


# ------------------------------------------------------------ window validation
def test_window_must_be_single_monotonic_pass_in_the_claimed_direction():
    t = cycle(); ep = np.full(t.size, 1e8); epp = np.full(t.size, 1e6)
    kw = dict(modulus_unit="Pa", reversal_threshold_c=5)
    with pytest.raises(ValueError, match="reverses.*row 120|reverses.*row 1"):
        analyze_dma_window(t, ep, epp, row_start=0, row_end=200, direction="heating", **kw)
    with pytest.raises(ValueError, match="does not move"):
        analyze_dma_window(t, ep, epp, row_start=0, row_end=100, direction="cooling", **kw)
    with pytest.raises(ValueError, match="at least 4"):
        analyze_dma_window(t, ep, epp, row_start=0, row_end=2, direction="heating", **kw)
    for rs, re in ((True, 50), (0.0, 50), (-1, 50), (10, 10), (0, 10_000)):
        with pytest.raises(ValueError):
            analyze_dma_window(t, ep, epp, row_start=rs, row_end=re, direction="heating", **kw)
    with pytest.raises(ValueError, match="direction"):
        analyze_dma_window(t, ep, epp, row_start=0, row_end=50, direction="up", **kw)
    r = analyze_dma_window(t, ep, epp, row_start=121, row_end=240, direction="cooling", **kw)
    assert r["window"]["n_points"] == 120 and r["row_index"][0] == 121


def test_dma_rejects_nonphysical_moduli_and_unit_guesses():
    t = [20, 30, 40, 50, 60]
    kw = dict(row_start=0, row_end=4, direction="heating", reversal_threshold_c=5)
    with pytest.raises(ValueError, match="E'>0"):
        analyze_dma_window(t, [1, 1, 0, 1, 1], [1] * 5, modulus_unit="Pa", **kw)
    with pytest.raises(ValueError, match="unit"):
        analyze_dma_window(t, [1] * 5, [1] * 5, modulus_unit="psi", **kw)


# ------------------------------------------------------------------------ DSC
def test_dsc_window_assigns_no_tg_and_keeps_legacy_slope_location():
    t = np.arange(20.0, 100.0, 1.0)
    q = 1 + 0.5 / (1 + np.exp(-(t - 60) / 2))
    legacy = analyze_dsc_trace(t, q, heating_rate_c_min=10)
    new = analyze_dsc_window(t, q, heat_flow_unit="mW", scan_rate_c_min=10, row_start=0,
                             row_end=len(t) - 1, direction="heating", reversal_threshold_c=5)
    assert new["max_abs_heat_flow_slope"]["temperature_c"] == legacy["max_abs_heat_flow_slope_temperature_c"]
    assert new["t_g_onset_c"] is None and new["enthalpy_j_g"] is None
    assert new["heat_flow_sign_convention"] == "unknown"
    with pytest.raises(ValueError, match="strictly advancing in the heating direction; repeat or reversal at row 2"):
        analyze_dsc_window([20, 30, 30, 40, 50, 60], [1] * 6, heat_flow_unit="mW", row_start=0, row_end=5,
                           direction="heating", reversal_threshold_c=5)
    with pytest.raises(ValueError, match="unit"):
        analyze_dsc_window(t, q, heat_flow_unit="J", row_start=0, row_end=10, direction="heating",
                           reversal_threshold_c=5)
    cool = analyze_dsc_window(t[::-1], q[::-1], heat_flow_unit="mW", row_start=0, row_end=len(t) - 1,
                              direction="cooling", reversal_threshold_c=5)
    assert cool["max_abs_heat_flow_slope"]["temperature_c"] == new["max_abs_heat_flow_slope"]["temperature_c"]


# ----------------------------------------------------------------- persistence
def csv_bytes(t, ep, epp, blank_after=None):
    lines = ["T,Ep,Epp,note"]
    for i, (a, b, c) in enumerate(zip(t, ep, epp)):
        lines.append(f"{float(a)!r},{float(b)!r},{float(c)!r},x")
        if i == blank_after:
            lines.append("")                                     # blank line: row identities must not shift silently
    return ("\n".join(lines) + "\n").encode()


@pytest.fixture
def lab(tmp_path):
    store = VitriFitStore(tmp_path / "data")
    sample = store.create_sample(store.create_project("P"), "VUGT")
    specimen = create_specimen(store, sample, "film")
    return store, create_measurement(store, specimen, "DMA", "temperature_ramp"), \
        create_measurement(store, specimen, "DSC", "calorimetry"), tmp_path


def dma_file(store, dma):
    t = cycle()
    ep = 10 ** (9 - 2.5 / (1 + np.exp(-(t - 110) / 4)))
    epp = ep * (0.02 + 0.5 * np.exp(-((t - 112) / 6) ** 2))
    raw = csv_bytes(t, ep, epp, blank_after=9)
    return attach_thermal_workspace_file(store, dma, "cycle.csv", raw), raw, t


def test_trace_open_reports_source_lines_and_segments(lab):
    store, dma, _, _ = lab
    f, raw, t = dma_file(store, dma)
    tr = open_thermal_workspace_trace(store, dma, f["file_id"], columns=DMA_COLS, reversal_threshold_c=5)
    assert tr["source_sha256"] == f["sha256"] and tr["n_rows"] == len(t)
    assert tr["csv_line"][9] == 11 and tr["csv_line"][10] == 13        # the blank line 12 is skipped, not renumbered
    assert [s["direction"] for s in tr["segments"]] == ["heating", "cooling", "heating"]
    assert tr["trace"]["temperature_c"][:3] == [30.0, 31.0, 32.0]
    assert list_thermal_workspace_analyses(store, dma) == []             # opening a trace persists no analysis


def test_analysis_is_immutable_reproducible_and_reanalysis_is_new_record(lab):
    store, dma, _, tmp = lab
    f, raw, t = dma_file(store, dma)
    common = dict(columns=DMA_COLS, reversal_threshold_c=5, modulus_unit="Pa")
    a1 = create_thermal_workspace_analysis(store, dma, f["file_id"], window={"row_start": 0, "row_end": 120, "direction": "heating"},
                                           label="first heat", **common)
    a2 = create_thermal_workspace_analysis(
        store, dma, f["file_id"], window={"row_start": 121, "row_end": 240, "direction": "cooling"},
        onset_windows={"glassy": {"row_start": 135, "row_end": 190}, "transition": {"row_start": 205, "row_end": 218}},
        parent_id=a1["analysis_id"], **common)
    assert a1["algorithm_version"] == "thermal_workspace_v1" and a1["source_sha256"] == f["sha256"]
    assert a2["parent_id"] == a1["analysis_id"] and a1["parent_id"] is None
    assert a1["results"]["tan_delta_peak"]["row_index"] is not None
    assert a2["results"]["window"]["direction"] == "cooling"
    assert [r["analysis_id"] for r in list_thermal_workspace_analyses(store, dma)] == [a1["analysis_id"], a2["analysis_id"]]
    assert get_thermal_workspace_analysis(store, a1["analysis_id"]) == a1             # unchanged after later records
    assert verify_thermal_workspace_analysis(store, a2["analysis_id"])["reproduced"] is True
    # Database-level immutability, independent of Python callers.
    with store._db() as db:
        with pytest.raises(sqlite3.DatabaseError, match="immutable"):
            db.execute("UPDATE v2_thermal_workspace_analyses SET label='x'")
        with pytest.raises(sqlite3.DatabaseError, match="immutable"):
            db.execute("DELETE FROM v2_thermal_workspace_analyses")
    reopened = VitriFitStore(tmp / "data")
    assert get_thermal_workspace_analysis(reopened, a2["analysis_id"]) == a2


def test_legacy_thermal_records_and_history_are_untouched(lab):
    store, dma, _, _ = lab
    raw = b"T,Ep,Epp\n20,1000,100\n30,900,180\n40,700,350\n50,500,100\n60,400,40\n"
    legacy_id = import_thermal_csv(store, dma, "dma.csv", raw, method="temperature_ramp",
                                   columns=DMA_COLS, modulus_unit="MPa")
    before = get_thermal_analysis(store, legacy_id)
    f, _, _ = dma_file(store, dma)
    create_thermal_workspace_analysis(store, dma, f["file_id"], columns=DMA_COLS, reversal_threshold_c=5,
                                      window={"row_start": 0, "row_end": 120, "direction": "heating"})
    assert get_thermal_analysis(store, legacy_id) == before
    assert before["algorithm_version"] == "thermal_csv_v1"
    assert before["results"]["tan_delta_peak_temperature_c"] == 40
    assert [x["analysis_id"] for x in list_thermal_analyses(store, dma)] == [legacy_id]   # workspace rows not leaked


def test_corrupt_raw_file_blocks_reads_and_verification(lab):
    store, dma, _, _ = lab
    f, _, _ = dma_file(store, dma)
    a = create_thermal_workspace_analysis(store, dma, f["file_id"], columns=DMA_COLS, reversal_threshold_c=5,
                                          window={"row_start": 0, "row_end": 120, "direction": "heating"})
    (store.blobs / f["sha256"]).write_bytes(b"tampered")
    with pytest.raises(IOError):
        get_thermal_workspace_analysis(store, a["analysis_id"])
    with pytest.raises(IOError):
        verify_thermal_workspace_analysis(store, a["analysis_id"])


def test_invalid_requests_leave_no_record(lab):
    store, dma, dsc, _ = lab
    f, _, _ = dma_file(store, dma)
    g = dict(columns=DMA_COLS, reversal_threshold_c=5)
    good = {"row_start": 0, "row_end": 120, "direction": "heating"}
    bad_calls = [
        dict(window={**good, "row_end": 200}),                                   # reversal inside the window
        dict(window=good, modulus_unit="psi"),
        dict(window=good, scan_rate_c_min=5),                                   # DSC-only field
        dict(window=good, label=" "),
        dict(window=good, parent_id="missing"),
        dict(window=good, columns={**DMA_COLS, "loss_modulus": "Ep"}),            # duplicate header
        dict(window=good, columns={"temperature_c": "T"}),                        # incomplete mapping
        dict(window=good, columns={**DMA_COLS, "loss_modulus": "nope"}),
        dict(window={"row_start": 0, "row_end": 120}),
    ]
    for extra in bad_calls:
        kwargs = {**g, **extra}
        with pytest.raises((ValueError, KeyError)):
            create_thermal_workspace_analysis(store, dma, f["file_id"], **kwargs)
    with pytest.raises(ValueError, match="belong"):
        create_thermal_workspace_analysis(store, dsc, f["file_id"], columns={"temperature_c": "T", "heat_flow": "Ep"},
                                          reversal_threshold_c=5, window=good)
    with pytest.raises(ValueError, match="not implemented"):
        attach = attach_thermal_workspace_file(store, dsc, "d.csv", b"T,q\n1,1\n2,2\n3,3\n4,4\n5,5\n")
        create_thermal_workspace_analysis(store, dsc, attach["file_id"], columns={"temperature_c": "T", "heat_flow": "q"},
                                          reversal_threshold_c=1, window={"row_start": 0, "row_end": 4, "direction": "heating"},
                                          onset_windows={"glassy": {"row_start": 0, "row_end": 3}, "transition": {"row_start": 1, "row_end": 4}})
    with pytest.raises(ValueError):
        attach_thermal_workspace_file(store, dma, "x.csv", b"")
    assert list_thermal_workspace_analyses(store, dma) == []
    assert list_thermal_workspace_analyses(store, dsc) == []


def test_dsc_workspace_roundtrip_and_backup_restore(lab):
    store, dma, dsc, tmp = lab
    t = np.arange(20.0, 100.0)
    q = 1 + 0.5 / (1 + np.exp(-(t - 60) / 2))
    raw = ("T,q\n" + "\n".join(f"{float(a)!r},{float(b)!r}" for a, b in zip(t, q)) + "\n").encode()
    f = attach_thermal_workspace_file(store, dsc, "dsc.csv", raw)
    a = create_thermal_workspace_analysis(store, dsc, f["file_id"], columns={"temperature_c": "T", "heat_flow": "q"},
                                          reversal_threshold_c=5, heat_flow_unit="mW", scan_rate_c_min=10,
                                          window={"row_start": 0, "row_end": len(t) - 1, "direction": "heating"})
    assert a["results"]["t_g_onset_c"] is None and a["config"]["scan_rate_c_min"] == 10
    with ZipFile(io.BytesIO(store.export_backup_bytes())) as archive:
        archive.extractall(tmp / "restored")
    restored = VitriFitStore(tmp / "restored")
    assert get_thermal_workspace_analysis(restored, a["analysis_id"]) == a
    assert verify_thermal_workspace_analysis(restored, a["analysis_id"])["reproduced"] is True


# --------------------------------------------- regressions from Codex review of f31d428
def test_onset_rejects_positive_slope_transition_even_if_steeper_than_baseline():
    t = np.arange(8.0)
    ep = 10 ** np.concatenate([2 + 0.2 * t[:4], 2.35 + 0.1 * t[4:]])      # both slopes positive
    o = analyze_dma_window(t, ep, ep * .1, modulus_unit="Pa", row_start=0, row_end=7, direction="heating",
                           reversal_threshold_c=1,
                           onset_windows={"glassy": {"row_start": 0, "row_end": 3},
                                          "transition": {"row_start": 4, "row_end": 7}})["storage_modulus_onset"]
    assert o["valid"] is False and o["onset_temperature_c"] is None and "must fall" in o["reason"]
    # A genuinely falling transition on the same geometry is still accepted.
    ep2 = 10 ** np.concatenate([2 - 0.01 * t[:4], 2 - 0.03 - 0.5 * (t[4:] - 3)])
    ok = analyze_dma_window(t, ep2, ep2 * .1, modulus_unit="Pa", row_start=0, row_end=7, direction="heating",
                            reversal_threshold_c=1,
                            onset_windows={"glassy": {"row_start": 0, "row_end": 3},
                                           "transition": {"row_start": 4, "row_end": 7}})["storage_modulus_onset"]
    assert ok["valid"] is True and 2.9 < ok["onset_temperature_c"] < 3.1


def test_dsc_window_rejects_non_strict_temperature_in_both_directions_without_spurious_slopes():
    q = [0, 1, 1.1, 2, 3, 4]
    kw = dict(heat_flow_unit="mW", row_start=0, row_end=5, reversal_threshold_c=.5)
    with pytest.raises(ValueError, match="heating direction; repeat or reversal at row 2"):
        analyze_dsc_window([0, 1, 0.9999, 2, 3, 4], q, direction="heating", **kw)     # small reversal (< threshold)
    with pytest.raises(ValueError, match="cooling direction; repeat or reversal at row 2"):
        analyze_dsc_window([4, 3, 3.0001, 2, 1, 0], q, direction="cooling", **kw)
    with pytest.raises(ValueError, match="repeat or reversal at row 3"):
        analyze_dsc_window([0, 1, 2, 2, 3, 4], q, direction="heating", **kw)           # exact repeat
    ok = analyze_dsc_window([0, 1, 2, 3, 4, 5], q, direction="heating", **kw)         # strict -> accepted
    assert ok["max_abs_heat_flow_slope"]["temperature_c"] in (0, 1, 2, 3, 4, 5)


# ------------------------------------------------ DSC glass-transition midpoint (owner decision)
def dsc_step(t, t0, w=2.0, s1=0.002, s2=-0.001, a1=1.0, a2=1.6):
    pre, post = a1 + s1 * t, a2 + s2 * t
    return pre + (post - pre) / (1 + np.exp(-(t - t0) / w))


MID = {"pre": {"row_start": 0, "row_end": 29}, "post": {"row_start": 90, "row_end": 119}}


def run_mid(t, q, windows=MID, direction="heating", **kw):
    return analyze_dsc_window(t, q, heat_flow_unit="mW", scan_rate_c_min=10, row_start=0,
                              row_end=len(t) - 1, direction=direction, reversal_threshold_c=5,
                              midpoint_windows=windows, **kw)


def test_dsc_midpoint_recovers_analytic_half_step_height_and_is_sign_and_direction_independent():
    t = np.arange(20.0, 140.0, 1.0)
    q = dsc_step(t, 78.3)
    r = run_mid(t, q)["dsc_midpoint"]
    assert r["valid"] and r["method"] == "dsc_midpoint_half_step_height_v1"
    assert r["midpoint_temperature_c"] == pytest.approx(78.3, abs=0.05)   # piecewise-linear interpolation of a logistic
    assert r["step_height"] == pytest.approx((1.6 - 0.001 * 78.3) - (1.0 + 0.002 * 78.3), abs=1e-4)  # logistic tails leak slightly into baseline windows
    neg = run_mid(t, -q)["dsc_midpoint"]                                   # heat-flow sign is unknown: Tmid must not depend on it
    assert neg["midpoint_temperature_c"] == pytest.approx(r["midpoint_temperature_c"], abs=1e-9)
    assert neg["step_height"] == pytest.approx(-r["step_height"], abs=1e-9)
    # same data scanned downward: 'pre' is whichever baseline is scanned first (high T), windows in scan order
    cool = run_mid(t[::-1], q[::-1], direction="cooling")["dsc_midpoint"]
    assert cool["valid"] and cool["midpoint_temperature_c"] == pytest.approx(78.3, abs=0.05)


def test_dsc_midpoint_exact_for_piecewise_linear_step():
    t = np.arange(0.0, 100.0, 1.0)
    q = np.where(t < 40, 1.0, np.where(t > 60, 3.0, 1.0 + 2.0 * (t - 40) / 20.0))
    r = run_mid(t, q, windows={"pre": {"row_start": 0, "row_end": 30}, "post": {"row_start": 70, "row_end": 99}})["dsc_midpoint"]
    assert r["valid"] and r["midpoint_temperature_c"] == pytest.approx(50.0, abs=1e-9)
    assert r["step_height"] == pytest.approx(2.0, abs=1e-9)


def test_dsc_midpoint_refuses_instead_of_guessing():
    t = np.arange(20.0, 140.0, 1.0)
    rng = np.random.default_rng(3)
    flat = 1.0 + 0.002 * t
    fr = run_mid(t, flat)["dsc_midpoint"]                                          # no step at all
    assert fr["valid"] is False and fr["midpoint_temperature_c"] is None and fr["reason"]
    noisy = flat + rng.normal(0, 0.3, t.size)
    out = run_mid(t, noisy)["dsc_midpoint"]
    assert out["valid"] is False and out["midpoint_temperature_c"] is None        # noise only: crossings or unresolved
    tiny = dsc_step(t, 78.3, a2=1.0 + 0.002 * 78.3 + 0.0 + 0.0005) + rng.normal(0, 0.05, t.size)
    out = run_mid(t, tiny)["dsc_midpoint"]
    assert out["valid"] is False and out["midpoint_temperature_c"] is None
    zig = np.where(np.arange(t.size) % 2 == 0, 1.0, 2.0)
    zr = run_mid(t, zig)["dsc_midpoint"]
    assert zr["valid"] is False and zr["midpoint_temperature_c"] is None


def _hand_step(n=41, hit=20, value=1.0):
    t = np.arange(0.0, float(n), 1.0)
    q = np.where(t < hit, 0.0, 2.0)
    q[hit] = value
    return t, q


def test_dsc_midpoint_on_an_observed_point_reports_that_row_and_its_bracketing_neighbours():
    t, q = _hand_step()                       # baselines 0 and 2 -> half-step line is 1.0, hit exactly at row 20
    w = {"pre": {"row_start": 0, "row_end": 9}, "post": {"row_start": 30, "row_end": 40}}
    r = run_mid(t, q, windows=w)["dsc_midpoint"]
    assert r["valid"] and r["midpoint_temperature_c"] == 20.0
    assert r["midpoint_on_observed_row"] == 20
    assert r["crossing_between_rows"] == [19, 21]                  # neighbours with opposite sign, not [19, 20]
    c = run_mid(t[::-1], q[::-1], windows=w, direction="cooling")["dsc_midpoint"]
    assert c["valid"] and c["midpoint_temperature_c"] == 20.0 and c["midpoint_on_observed_row"] == 20
    assert c["crossing_between_rows"] == [19, 21]
    between = _hand_step(value=0.4)           # no point on the line: interpolated, no observed-row claim
    b = run_mid(*between, windows=w)["dsc_midpoint"]
    assert b["valid"] and b["midpoint_on_observed_row"] is None and b["crossing_between_rows"] == [20, 21]
    assert b["midpoint_temperature_c"] == pytest.approx(20 + (1.0 - 0.4) / (2.0 - 0.4), abs=1e-12)


def test_dsc_midpoint_refuses_several_points_on_the_half_step_line_and_ignores_a_mere_touch():
    t, q = _hand_step()
    w = {"pre": {"row_start": 0, "row_end": 9}, "post": {"row_start": 30, "row_end": 40}}
    q2 = q.copy(); q2[21] = 1.0                                    # two consecutive points exactly on the line
    r = run_mid(t, q2, windows=w)["dsc_midpoint"]
    assert r["valid"] is False and r["midpoint_temperature_c"] is None and "ambiguous" in r["reason"]
    q3 = np.where(t < 20, 0.0, 2.0).astype(float); q3[15] = 1.0     # touches the line from below, never crosses
    t3 = run_mid(t, q3, windows=w)["dsc_midpoint"]
    assert t3["valid"] and t3["midpoint_temperature_c"] == pytest.approx(19.5, abs=1e-12)
    q4 = q3.copy(); q4[15] = 1.5                                   # genuine early crossing plus the real step: two crossings
    r4 = run_mid(t, q4, windows=w)["dsc_midpoint"]
    assert r4["valid"] is False and "crossings" in r4["reason"]


@pytest.mark.parametrize("windows,match", [
    ({"pre": {"row_start": 0, "row_end": 29}}, "explicit 'pre' and 'post'"),
    ({"pre": {"row_start": 0, "row_end": 60}, "post": {"row_start": 50, "row_end": 119}}, "must not overlap|end before"),
    ({"pre": {"row_start": 90, "row_end": 119}, "post": {"row_start": 0, "row_end": 29}}, "end before"),
    ({"pre": {"row_start": 0, "row_end": 2}, "post": {"row_start": 90, "row_end": 119}}, "at least 4 points"),
    ({"pre": {"row_start": 0, "row_end": 29}, "post": {"row_start": 90, "row_end": 500}}, "inside the analysis window"),
    ({"pre": {"row_start": 0, "row_end": 29, "x": 1}, "post": {"row_start": 90, "row_end": 119}}, "row_start and row_end"),
])
def test_dsc_midpoint_window_validation(windows, match):
    t = np.arange(20.0, 140.0, 1.0)
    with pytest.raises(ValueError, match=match):
        run_mid(t, dsc_step(t, 78.3), windows=windows)


def test_dsc_without_midpoint_windows_is_byte_for_byte_unchanged():
    t = np.arange(20.0, 100.0, 1.0)
    q = 1 + 0.5 / (1 + np.exp(-(t - 60) / 2))
    r = analyze_dsc_window(t, q, heat_flow_unit="mW", row_start=0, row_end=len(t) - 1,
                           direction="heating", reversal_threshold_c=5)
    assert r["schema"] == "thermal-dsc-window-1" and "dsc_midpoint" not in r
    assert r["warning"].endswith("none is assigned automatically.")


def test_dsc_midpoint_workflow_is_immutable_verifiable_and_scoped_to_dsc(lab):
    store, dma, dsc, tmp = lab
    t = np.arange(20.0, 140.0, 1.0)
    q = dsc_step(t, 78.3)
    raw = ("T,q\n" + "\n".join(f"{float(a)!r},{float(b)!r}" for a, b in zip(t, q)) + "\n").encode()
    f = attach_thermal_workspace_file(store, dsc, "dsc.csv", raw)
    kw = dict(columns={"temperature_c": "T", "heat_flow": "q"}, reversal_threshold_c=5, heat_flow_unit="mW",
              scan_rate_c_min=10, window={"row_start": 0, "row_end": len(t) - 1, "direction": "heating"})
    a = create_thermal_workspace_analysis(store, dsc, f["file_id"], midpoint_windows=MID, **kw)
    assert a["results"]["dsc_midpoint"]["valid"] and a["config"]["midpoint_method"] == "dsc_midpoint_half_step_height_v1"
    assert a["config"]["midpoint_windows"] == MID
    assert verify_thermal_workspace_analysis(store, a["analysis_id"])["reproduced"] is True
    with pytest.raises(ValueError, match="onset and enthalpy"):
        create_thermal_workspace_analysis(store, dsc, f["file_id"], onset_windows={"glassy": {}, "transition": {}}, **kw)
    before = len(list_thermal_workspace_analyses(store, dsc))
    with pytest.raises(ValueError):
        create_thermal_workspace_analysis(store, dsc, f["file_id"],
                                          midpoint_windows={"pre": MID["post"], "post": MID["pre"]}, **kw)
    assert len(list_thermal_workspace_analyses(store, dsc)) == before          # refusals write nothing
    dfile = dma_file(store, dma)[0]
    with pytest.raises(ValueError, match="DSC only"):
        create_thermal_workspace_analysis(store, dma, dfile["file_id"], columns=DMA_COLS, reversal_threshold_c=5,
                                          window={"row_start": 0, "row_end": 100, "direction": "heating"},
                                          midpoint_windows=MID)
    with sqlite3.connect(store.root / "vitrifit.sqlite3") as db:
        with pytest.raises(sqlite3.DatabaseError, match="immutable"):
            db.execute("UPDATE v2_thermal_workspace_analyses SET results_json='{}'")


# ------------------------------------------------ strict numeric parsing (no silent misreads)
@pytest.mark.parametrize("cell", ["1_0", "１２", "nan", "inf", "-inf", "0x10", "--1", "1e", "", " ", "1 2"])
def test_workspace_parser_refuses_text_that_python_float_would_silently_accept(lab, cell):
    store, dma, dsc, tmp = lab
    rows = ["T,q"] + [f"{20 + i}.0,{1 + i / 10}" for i in range(6)]
    rows[3] = f"{22}.0,{cell}"
    f = attach_thermal_workspace_file(store, dsc, "dsc.csv", ("\n".join(rows) + "\n").encode())
    with pytest.raises(ValueError, match=r"Non-numeric or missing mapped CSV values \(CSV line 4, column 'q'\)"):
        open_thermal_workspace_trace(store, dsc, f["file_id"], columns={"temperature_c": "T", "heat_flow": "q"},
                                     reversal_threshold_c=1)


def test_workspace_parser_still_accepts_ordinary_decimal_and_scientific_notation(lab):
    store, dma, dsc, tmp = lab
    cells = ["1e3", " 7 ", "+.5", "-3.", "2E-2", "0.25", "1e+2", "12"]
    rows = ["T,q"] + [f"{20 + i}.0,{c}" for i, c in enumerate(cells)]
    f = attach_thermal_workspace_file(store, dsc, "dsc.csv", ("\n".join(rows) + "\n").encode())
    tr = open_thermal_workspace_trace(store, dsc, f["file_id"], columns={"temperature_c": "T", "heat_flow": "q"},
                                      reversal_threshold_c=1)
    assert tr["n_rows"] == len(cells)


def test_workspace_parser_checks_the_temperature_column_and_tolerates_bom_crlf_and_padding(lab):
    store, dma, dsc, tmp = lab
    bad = ["T,q", "20.0,1.0", "2_1.0,1.1", "22.0,1.2", "23.0,1.3"]
    f = attach_thermal_workspace_file(store, dsc, "bad.csv", ("\n".join(bad) + "\n").encode())
    with pytest.raises(ValueError, match=r"CSV line 3, column 'T'"):
        open_thermal_workspace_trace(store, dsc, f["file_id"], columns={"temperature_c": "T", "heat_flow": "q"},
                                     reversal_threshold_c=1)
    good = "\ufeffT,q\r\n" + "\r\n".join(f" {20 + i}.0 , {1 + i / 10} " for i in range(6)) + "\r\n"
    g = attach_thermal_workspace_file(store, dsc, "good.csv", good.encode("utf-8"))
    tr = open_thermal_workspace_trace(store, dsc, g["file_id"], columns={"temperature_c": "T", "heat_flow": "q"},
                                      reversal_threshold_c=1)
    assert tr["n_rows"] == 6


# ------------------------------------------------ declared temperature unit (C default, K converted and recorded)
def _dsc_csv(t, q):
    return ("T,q\n" + "\n".join(f"{float(a)!r},{float(b)!r}" for a, b in zip(t, q)) + "\n").encode()


def test_kelvin_declaration_gives_the_celsius_result_and_is_recorded_while_default_records_are_unchanged(lab):
    store, dma, dsc, tmp = lab
    t = np.arange(20.0, 140.0, 1.0)
    q = dsc_step(t, 78.3)
    cols = {"temperature_c": "T", "heat_flow": "q"}
    kw = dict(columns=cols, reversal_threshold_c=5, heat_flow_unit="mW", scan_rate_c_min=10,
              window={"row_start": 0, "row_end": len(t) - 1, "direction": "heating"}, midpoint_windows=MID)
    fc = attach_thermal_workspace_file(store, dsc, "c.csv", _dsc_csv(t, q))
    fk = attach_thermal_workspace_file(store, dsc, "k.csv", _dsc_csv(t + 273.15, q))
    c = create_thermal_workspace_analysis(store, dsc, fc["file_id"], **kw)
    k = create_thermal_workspace_analysis(store, dsc, fk["file_id"], temperature_unit="K", **kw)
    assert "temperature_unit" not in c["config"] and "temperature_conversion" not in c["config"]   # default: record shape unchanged
    assert k["config"]["temperature_unit"] == "K" and k["config"]["temperature_conversion"] == "K_to_C_subtract_273.15"
    assert k["results"]["dsc_midpoint"]["midpoint_temperature_c"] == pytest.approx(
        c["results"]["dsc_midpoint"]["midpoint_temperature_c"], abs=1e-9)
    assert k["results"]["temperature_c"] == pytest.approx(c["results"]["temperature_c"], abs=1e-9)
    assert verify_thermal_workspace_analysis(store, k["analysis_id"])["reproduced"] is True
    # declaring nothing for a Kelvin file is exactly the old behaviour: the numbers are read as Celsius
    wrong = create_thermal_workspace_analysis(store, dsc, fk["file_id"], **kw)
    assert wrong["results"]["dsc_midpoint"]["midpoint_temperature_c"] == pytest.approx(
        c["results"]["dsc_midpoint"]["midpoint_temperature_c"] + 273.15, abs=1e-6)
    tr = open_thermal_workspace_trace(store, dsc, fk["file_id"], columns=cols, reversal_threshold_c=5,
                                      temperature_unit="K")
    assert tr["temperature_unit"] == "K" and tr["trace"]["temperature_c"][0] == pytest.approx(20.0, abs=1e-9)


@pytest.mark.parametrize("unit", ["F", "c", "k", "", None, "kelvin", 1])
def test_unknown_temperature_unit_is_refused_and_leaves_no_record(lab, unit):
    store, dma, dsc, tmp = lab
    t = np.arange(20.0, 140.0, 1.0)
    f = attach_thermal_workspace_file(store, dsc, "c.csv", _dsc_csv(t, dsc_step(t, 78.3)))
    before = len(list_thermal_workspace_analyses(store, dsc))
    with pytest.raises(ValueError, match="temperature_unit"):
        create_thermal_workspace_analysis(
            store, dsc, f["file_id"], columns={"temperature_c": "T", "heat_flow": "q"}, reversal_threshold_c=5,
            heat_flow_unit="mW", window={"row_start": 0, "row_end": len(t) - 1, "direction": "heating"},
            temperature_unit=unit)
    assert len(list_thermal_workspace_analyses(store, dsc)) == before
    with pytest.raises(ValueError, match="temperature_unit"):
        open_thermal_workspace_trace(store, dsc, f["file_id"], columns={"temperature_c": "T", "heat_flow": "q"},
                                     reversal_threshold_c=5, temperature_unit=unit)


def test_kelvin_declaration_also_converts_a_dma_trace_and_keeps_the_peak_row(lab):
    store, dma, dsc, tmp = lab
    t = np.arange(60.0, 125.0, 5.0)
    e1 = np.array([2000, 1900, 1700, 1300, 700, 250, 80, 30, 15, 10, 8, 7, 6.5])
    e2 = np.array([40, 50, 80, 150, 200, 120, 40, 12, 4, 2, 1.2, 0.9, 0.8])
    raw = lambda tt: ("T,E1,E2\n" + "\n".join(f"{float(a)!r},{float(b)!r},{float(c)!r}" for a, b, c in zip(tt, e1, e2)) + "\n").encode()
    cols = {"temperature_c": "T", "storage_modulus": "E1", "loss_modulus": "E2"}
    kw = dict(columns=cols, reversal_threshold_c=1, modulus_unit="MPa",
              window={"row_start": 0, "row_end": 12, "direction": "heating"})
    fc = attach_thermal_workspace_file(store, dma, "c.csv", raw(t))
    fk = attach_thermal_workspace_file(store, dma, "k.csv", raw(t + 273.15))
    c = create_thermal_workspace_analysis(store, dma, fc["file_id"], **kw)
    k = create_thermal_workspace_analysis(store, dma, fk["file_id"], temperature_unit="K", **kw)
    assert k["results"]["tan_delta_peak"]["temperature_c"] == pytest.approx(90.0, abs=1e-9)
    assert k["results"]["tan_delta_peak"]["row_index"] == c["results"]["tan_delta_peak"]["row_index"] == 6
    assert verify_thermal_workspace_analysis(store, k["analysis_id"])["reproduced"] is True


# ------------------------------------------------ spreadsheet column padding and actionable refusals
def _padded_csv(n_good=120, n_pad=7, pad_cell="", middle_gap=None, tail_text=None):
    t = np.arange(20.0, 20.0 + n_good, 1.0)
    q = dsc_step(t, 78.3)
    lines = ["T,q"] + [f"{float(a)!r},{float(b)!r}" for a, b in zip(t, q)]
    if middle_gap is not None:
        lines[middle_gap] = f"{float(t[middle_gap - 1])!r},{pad_cell}"
    lines += [f"{140.0 + i},{pad_cell}" for i in range(n_pad)]
    if tail_text is not None:
        lines[-1] = f"{140.0 + n_pad - 1},{tail_text}"
    return ("\n".join(lines) + "\n").encode(), n_good, n_pad


def test_trailing_padding_refuses_by_default_and_is_set_aside_only_when_declared(lab):
    store, dma, dsc, tmp = lab
    raw, n, pad = _padded_csv()
    f = attach_thermal_workspace_file(store, dsc, "padded.csv", raw)
    cols = {"temperature_c": "T", "heat_flow": "q"}
    with pytest.raises(ValueError, match=rf"CSV line {n + 2}, column 'q'"):
        open_thermal_workspace_trace(store, dsc, f["file_id"], columns=cols, reversal_threshold_c=5)
    tr = open_thermal_workspace_trace(store, dsc, f["file_id"], columns=cols, reversal_threshold_c=5,
                                      trailing_empty="exclude")
    assert tr["n_rows"] == n and tr["excluded_trailing_rows"] == {
        "first_csv_line": n + 2, "last_csv_line": n + 1 + pad, "count": pad}
    kw = dict(columns=cols, reversal_threshold_c=5, heat_flow_unit="mW", scan_rate_c_min=10,
              window={"row_start": 0, "row_end": n - 1, "direction": "heating"}, midpoint_windows=MID)
    a = create_thermal_workspace_analysis(store, dsc, f["file_id"], trailing_empty="exclude", **kw)
    assert a["config"]["trailing_empty"] == "exclude"
    assert a["config"]["excluded_trailing_rows"]["count"] == pad
    assert a["results"]["dsc_midpoint"]["valid"] is True
    assert verify_thermal_workspace_analysis(store, a["analysis_id"])["reproduced"] is True
    with pytest.raises(ValueError, match="CSV line"):                       # not declared -> still refused
        create_thermal_workspace_analysis(store, dsc, f["file_id"], **kw)
    clean = attach_thermal_workspace_file(store, dsc, "clean.csv", _padded_csv(n_pad=0)[0])
    c = create_thermal_workspace_analysis(store, dsc, clean["file_id"], **kw)
    assert "trailing_empty" not in c["config"] and "excluded_trailing_rows" not in c["config"]   # default shape unchanged


@pytest.mark.parametrize("variant", ["middle_gap", "tail_text", "all_padding"])
def test_exclusion_never_hides_a_gap_inside_the_data_or_non_numeric_text(lab, variant):
    store, dma, dsc, tmp = lab
    cols = {"temperature_c": "T", "heat_flow": "q"}
    if variant == "middle_gap":
        raw = _padded_csv(middle_gap=50)[0]
        match = r"CSV line 51, column 'q'"
    elif variant == "tail_text":
        raw = _padded_csv(tail_text="n/a")[0]
        match = r"column 'q'"
    else:
        raw = b"T,q\n1.0,\n2.0,\n"
        match = "no observations"
    f = attach_thermal_workspace_file(store, dsc, "x.csv", raw)
    with pytest.raises(ValueError, match=match):
        open_thermal_workspace_trace(store, dsc, f["file_id"], columns=cols, reversal_threshold_c=5,
                                     trailing_empty="exclude")


@pytest.mark.parametrize("mode", ["drop", "", None, True])
def test_unknown_trailing_empty_mode_is_refused(lab, mode):
    store, dma, dsc, tmp = lab
    raw, n, pad = _padded_csv(n_pad=0)
    f = attach_thermal_workspace_file(store, dsc, "x.csv", raw)
    with pytest.raises(ValueError, match="trailing_empty"):
        open_thermal_workspace_trace(store, dsc, f["file_id"], columns={"temperature_c": "T", "heat_flow": "q"},
                                     reversal_threshold_c=5, trailing_empty=mode)


def test_dma_nonpositive_modulus_refusal_names_the_first_row_and_csv_line_and_the_count(lab):
    store, dma, dsc, tmp = lab
    t = np.arange(60.0, 125.0, 5.0)
    e1 = np.array([2000, 1900, 1700, 1300, 700, 250, 80, 30, 15, 10, 8, 7, 6.5])
    e2 = np.array([40, 50, 80, 150, 200, -1, 40, 12, 4, 2, -2, 0.9, 0.8])
    raw = ("T,E1,E2\n" + "\n".join(f"{float(a)!r},{float(b)!r},{float(c)!r}" for a, b, c in zip(t, e1, e2)) + "\n").encode()
    f = attach_thermal_workspace_file(store, dma, "neg.csv", raw)
    with pytest.raises(ValueError, match=r"first violation at row 5 \(CSV line 7\), 2 row\(s\) in the window"):
        create_thermal_workspace_analysis(
            store, dma, f["file_id"], columns={"temperature_c": "T", "storage_modulus": "E1", "loss_modulus": "E2"},
            reversal_threshold_c=1, modulus_unit="MPa", window={"row_start": 0, "row_end": 12, "direction": "heating"})
