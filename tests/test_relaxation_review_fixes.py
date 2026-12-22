"""Corrections from the independent review on PR #35 (R1-R7). Synthetic data only."""
import csv
import io
import json

import matplotlib.pyplot as plt
import numpy as np
import pytest

from can_relax.io.figure_style import time_value_label
from vitrifit2 import numeric_dataset as nd, numeric_kinetics, numeric_relaxation as nr
from vitrifit2 import publication_export as pub
from vitrifit2.advanced_relaxation import advanced_csv, build_spectrum, build_tts
from vitrifit2.comparison import compare_runs
from vitrifit2.comparison_points import POINT_COLUMNS, comparison_points_csv
from vitrifit2.persistence import VitriFitStore
from vitrifit2.science import fit_saved_curve, fit_selected

T = np.arange(20., 4001., 20.)


def mapping(temp, model="Maxwell", component="characteristic", **extra):
    return dict(time="t", modulus="g", temperature=temp, temperature_unit="°C", start_s=float(T[0]),
                end_s=float(T[-1]), model=model, component=component, plateau_mode="Zero", **extra)


def workbook(name, g, t=T):
    return dict(format=nd.FORMAT, workbook={"id": name},
                columns=[dict(id="t", name="Time", quantity="Time", unit="s"),
                         dict(id="g", name="G", quantity="Relaxation modulus", unit="MPa")],
                rows=np.column_stack([t, g]).tolist(), display=dict(x="t", y1="g", y2=None))


@pytest.fixture
def series(tmp_path):
    """Workbook rows 21-60 excluded at 110 and 130 °C, none at 150 °C."""
    store = VitriFitStore(tmp_path)
    sample = store.create_sample(store.create_project("Project"), "Sample")
    runs = []
    for i, (temp, tau) in enumerate([(110., 900.), (130., 600.), (150., 300.)]):
        dataset = nd.save_dataset(store, sample, request_id=f"dataset-{i}", title=str(temp), kind="workbook",
                                  dataset=workbook(str(i), 2*np.exp(-(T/tau)**.7)))
        saved = nr.save_fit(store, dataset["id"], request_id=f"analysis-{i}", mapping=mapping(
            temp, "Single_KWW", excluded_rows=list(range(21, 61)) if temp < 150 else []))
        runs.append(saved["run_id"])
    return store, runs


def rows(text):
    return list(csv.DictReader(io.StringIO(text)))


def test_r2_workbook_rows_and_exclusions_reach_tts_spectrum_and_exports(series):
    store, runs = series
    expected = [i for i in range(200) if not 20 <= i < 60]
    tts = build_tts(store, runs, runs[1])
    assert tts["curves"][0]["retained_row_indices"] == expected
    assert tts["curves"][2]["retained_row_indices"] == list(range(200))
    assert {s["row_identity"] for s in tts["sources"]} == {"workbook_row"}
    # Independent support count: a shared log grid point needs adjacent rows in both curves.
    a, b = tts["curves"][:2]
    grid = np.geomspace(max(a["shifted_time_s"][0], b["shifted_time_s"][0]),
                        min(a["shifted_time_s"][-1], b["shifted_time_s"][-1]), 128)
    inside = np.zeros(128, dtype=bool)
    for curve in (a, b):
        x = curve["shifted_time_s"]
        inside |= (grid > x[19]) & (grid < x[20])
    assert inside.sum() > 0
    assert tts["overlaps"][0]["grid_points"] == 128 - inside.sum() == 89

    session = dict(id="x", kind="tts", report=tts)
    exported = [r for r in rows(advanced_csv(session, "points")) if r["run_id"] == runs[0]]
    assert [int(r["raw_row_index"]) for r in exported] == expected
    assert {r["row_identity"] for r in exported} == {"workbook_row"}

    spectrum = build_spectrum(store, runs[0], 20, .1)
    exported = rows(advanced_csv(dict(kind="spectrum", report=spectrum), "points"))
    assert next(r for r in exported if float(r["time_s"]) == 1220.)["raw_row_index"] == "60"

    comparison = store.save_comparison("Curves", "curves", runs, {})
    exported = [r for r in rows(comparison_points_csv(store, comparison)) if r["run_id"] == runs[0]]
    assert tuple(exported[0]) == POINT_COLUMNS
    assert [int(r["original_row_index"]) for r in exported] == expected
    assert all(float(r["time_s"]) == T[int(r["original_row_index"])] for r in exported)


def test_r2_sessions_without_lineage_are_disclosed_and_not_rewritten(series):
    store, runs = series
    report = build_tts(store, runs, runs[1])
    for source in report["sources"]:
        del source["row_identity"]                     # as saved before the correction
    for curve in report["curves"]:
        curve["retained_row_indices"] = list(range(len(curve["time_s"])))
    key = store.save_advanced_relaxation("Historical", "tts", report)["id"]
    before = json.dumps(store.get_advanced_relaxation(key), sort_keys=True)
    exported = rows(advanced_csv(store.get_advanced_relaxation(key), "points"))
    assert {r["row_identity"] for r in exported} == {"not_recorded"}
    assert exported[20]["raw_row_index"] == "20"
    assert json.dumps(store.get_advanced_relaxation(key), sort_keys=True) == before


def test_r2_imported_curve_declares_its_own_basis(tmp_path):
    store = VitriFitStore(tmp_path)
    sample = store.create_sample(store.create_project("Project"), "Sample")
    curve = store.import_experiment(sample, "a.csv", b"synthetic", [dict(
        source_curve_id="one", temperature_c=100., time_s=T.tolist(),
        modulus_mpa=(2*np.exp(-T/600)).tolist())])["curve_ids"][0]
    store.apply_region(curve, "exclude", 420., 1200.)
    run = fit_saved_curve(store, curve, "Maxwell")["run_id"]
    report = build_spectrum(store, run, 20, .1)
    assert report["sources"][0]["row_identity"] == "imported_curve_position"
    assert report["retained_row_indices"][19:21] == [19, 60]


def test_r3_unresolved_modes_leave_every_kinetic_path(tmp_path):
    store = VitriFitStore(tmp_path)
    sample = store.create_sample(store.create_project("Project"), "Sample")
    t, ids, previews = np.geomspace(1., 5000., 200), [], []
    for i, (temp, tau) in enumerate([(110., 900.), (130., 600.), (150., 300.)]):
        g = np.exp(-(t/tau)**.6)
        curve = store.import_experiment(sample, "a.csv", str(i).encode(), [dict(
            source_curve_id="one", temperature_c=temp, time_s=t.tolist(), modulus_mpa=g.tolist())])["curve_ids"][0]
        ids.append(fit_saved_curve(store, curve, "Dual_KWW", component="slow")["run_id"])
        result = store.get_analysis(ids[-1])["results"]
        assert result["mode_resolution"]["status"] == "unresolved"
        previews.append(dict(workbook_id=str(i), title=str(i), model="Dual_KWW", component="slow",
                             plateau_mode="Zero", temperature_c=temp,
                             **{k: result[k] for k in ("tau_s", "r2", "flags", "flag_codes", "mode_resolution")}))
    report = compare_runs(store, ids, "kinetics")
    assert not report["samples"] and report["excluded_unresolved_run_ids"] == ids
    quick = numeric_kinetics.kinetics(store, kinetic_model="Arrhenius", previews=previews)["report"]
    assert not quick["samples"]
    assert {e["reason"] for e in quick["eligibility"]["excluded"]} == {"modes_unresolved"}
    with pytest.raises(ValueError, match="modes_unresolved"):
        build_tts(store, ids, ids[0])


def test_r1_recovered_dual_modes_stay_visible_but_leave_kinetics(tmp_path):
    t, previews = np.linspace(0., 20000., 2001), []
    for i, (temp, scale) in enumerate([(110., 1.), (130., .6), (150., .3)]):
        g = .3*np.exp(-(t/(20*scale))**.6) + .7*np.exp(-(t/(1000*scale))**.8)
        _, result, _ = fit_selected(t, 2*g, temp, "Dual_KWW", component="slow")
        assert result["tau_s"] == pytest.approx(1000*scale, rel=1e-6)
        evidence = result["reliability"]
        assert evidence["optimizer"]["attempted_starts"] > 13
        assert evidence["mode_resolution"]["status"] == "not_established"
        assert evidence["optimizer_method"].startswith("deterministic multi-start")
        previews.append(dict(workbook_id=str(i), title=str(i), model="Dual_KWW", component="slow",
                             plateau_mode="Zero", temperature_c=temp,
                             **{k: result[k] for k in ("tau_s", "r2", "flags", "flag_codes", "mode_resolution")}))
    report = numeric_kinetics.kinetics(VitriFitStore(tmp_path), kinetic_model="Arrhenius", previews=previews)["report"]
    assert not report["samples"] and not report["eligibility"]["warnings"]
    assert {e["reason"] for e in report["eligibility"]["excluded"]} == {"modes_unresolved"}


def test_r4_evidence_states_reference_noise_treatment():
    rng, t = np.random.default_rng(4), np.geomspace(1., 1e4, 150)
    _, result, _ = fit_selected(t, 2*np.maximum(np.exp(-t/600)+rng.normal(0, .003, 150), 1e-4), 100., "Maxwell")
    evidence = result["reliability"]
    assert evidence["uncertainty"]["method"] == "reference_noise_sandwich_v1"
    assert "reference point" in evidence["uncertainty"]["assumptions"]
    # Noise in one shared reference gives a floor near tau*sd*|b|, well above the ordinary error.
    assert evidence["local_standard_errors"][0] > 600*.003


@pytest.mark.parametrize("seconds,factor,expected", [
    (600., 1., "600.0"), (600., 60., "10.0"), (600., 3600., "0.167"), (100., 3600., "0.0278"),
    (100., 60., "1.67"), (1., 3600., "0.000278"), (.01, 3600., r"2.78\times10^{-6}"), (0., 1., "0.0")])
def test_r6_time_labels_keep_significant_digits(seconds, factor, expected):
    assert time_value_label(seconds/factor) == expected


@pytest.mark.parametrize("unit,label", [
    ("Seconds (s)", "600.0"), ("Minutes (min)", "10.0"), ("Hours (h)", "0.167")])
def test_r6_r7_published_labels_for_600_s(tmp_path, unit, label):
    store = VitriFitStore(tmp_path)
    sample = store.create_sample(store.create_project("Project"), "Sample")
    t, ids = np.linspace(1., 6001., 601), []
    for i, (temp, tau) in enumerate([(100., 600.), (120., 300.), (140., 150.)]):
        curve = store.import_experiment(sample, "a.csv", str(i).encode(), [dict(
            source_curve_id="one", temperature_c=temp, time_s=t.tolist(),
            modulus_mpa=(2*np.exp(-t/tau)).tolist())])["curve_ids"][0]
        ids.append(fit_saved_curve(store, curve, "Maxwell")["run_id"])
    fig, (ax, kinetic) = plt.subplots(1, 2)
    try:
        pub._relaxation(ax, pub._get_pinned_runs(store, ids[:1]), {"pub_taulabel": True, "pub_xunit": unit})
        assert any(rf"\tau^* = {label}\ " in text.get_text() for text in ax.texts)
        pub._kinetics(kinetic, pub._get_pinned_runs(store, ids), {}, "Arrhenius", None)
        assert kinetic.get_ylabel() == r"$\ln(\tau\,/\,\mathrm{s})$"
        fig.canvas.draw()                               # mathtext must parse
    finally:
        plt.close(fig)
