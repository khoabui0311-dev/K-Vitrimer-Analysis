"""REL-VIT-02 adapters and synthetic known answers. No research files required."""
import copy
import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from can_relax.core.analyzer import CurveAnalyzer
from can_relax.core.kinetics import KineticsEngine
from can_relax.core.processing import DataProcessor
from can_relax.core.tts import TTSEngine
from can_relax.vendor import kpa_rel_fit, kpa_rel_kinetics, kpa_rel_tts
from vitrifit2 import (api, comparison_export, figure_composer, kinetic_plot_export,
                       kinetic_prediction, numeric_dataset as nd, numeric_relaxation as nr,
                       observed_crossings, observed_kinetics, science, spectrum_solver)
from vitrifit2.import_adapter import import_relaxation_upload, preview_relaxation_upload
from vitrifit2.persistence import VitriFitStore


def test_vendor_inventory_and_legacy_imports():
    root = Path(__file__).resolve().parents[1]
    pins = json.loads((root / "can_relax/vendor/pins.json").read_text())
    assert pins["commit"] == "1b3e4a22252e0de72da6630a7eb1d29a731b0d2c"
    assert len(pins["tools"]) == 11
    for tool, record in pins["tools"].items():
        data = (root / record["path"]).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() == record["git_blob"], tool
    assert CurveAnalyzer.fit_retained is kpa_rel_fit.CurveAnalyzer.fit_retained
    assert KineticsEngine.fit_vft is kpa_rel_kinetics.KineticsEngine.fit_vft
    assert TTSEngine is kpa_rel_tts.TTSEngine
    assert observed_kinetics._fit_window is kpa_rel_kinetics.fit_observed_window


@pytest.mark.parametrize("unit,factor", [("s", 1), ("min", 60), ("h", 3600)])
def test_workbook_row_identity_and_project_parity(unit, factor):
    t = np.linspace(4., 100., 193)
    g = 2*np.exp(-np.sqrt(t/16.))
    rows = [[float(x/factor), float(1e3*y)] for x, y in zip(t, g)]
    rows.insert(3, [rows[2][0], "artifact"])
    dataset = dict(format=nd.FORMAT, workbook={"id":"série"},
                   columns=[dict(id="x", name="Elapsed", quantity="Time", unit=unit),
                            dict(id="y", name="G", quantity="Relaxation modulus", unit="kPa")],
                   rows=rows, display=dict(x="x", y1="y", y2=None))
    original = copy.deepcopy(dataset)
    mapping = dict(time="x", modulus="y", temperature=373.15, temperature_unit="K",
                   start_s=4., end_s=100., excluded_rows=[4], model="Single_KWW",
                   component="characteristic", plateau_mode="Zero")
    quick = nr.preview(dataset, mapping)
    assert dataset == original
    assert quick["selection"]["rows"] == [i for i in range(1, 195) if i != 4]
    assert quick["mapping"]["temperature_c"] == 100.
    assert quick["results"]["tau_s"] == pytest.approx(16., rel=1e-5)
    assert quick["results"]["raw_1e"]["tau_s"] == pytest.approx(32.)
    assert quick["grid"]["status"] == "available"
    _, project, _ = science.fit_selected(t, g, 100.)
    assert quick["results"]["parameters"] == pytest.approx(project["parameters"])
    with pytest.raises(ValueError, match="Row 4"):
        nr.preview(dataset, dict(mapping, excluded_rows=[]))


def test_legacy_duplicate_grouping_is_separate_from_manual_selection():
    t = np.r_[0., 0., np.arange(1., 15.)]
    g = np.r_[3., 1., 2*np.exp(-t[2:]/10.)]
    elapsed, _, ref = DataProcessor().trim_curve(t, g)
    assert elapsed[0] == 0 and ref == 2.
    with pytest.raises(ValueError, match="strictly increasing"):
        science.fit_selected(t, g, 120.)


def test_declared_hours_preview_and_source_preservation(tmp_path):
    raw = b"Temp (C),Time (hours),Modulus (MPa)\n100,0.5,2\n100,1,1\n"
    preview = preview_relaxation_upload("curve.csv", raw, declared_time_unit="h")
    assert preview["curves"][0]["preview_time_s"] == [1800., 3600.]
    assert preview["file_sha256"] == hashlib.sha256(raw).hexdigest()
    with pytest.raises(ValueError, match="conflicts"):
        preview_relaxation_upload("curve.csv", raw, declared_time_unit="min")
    with pytest.raises(ValueError, match="Conflicting"):
        preview_relaxation_upload("curve.csv", raw.replace(b"0.5", b"0.5 min"), declared_time_unit="h")
    store = VitriFitStore(tmp_path)
    sample = store.create_sample(store.create_project("Project"), "Sample")
    result = import_relaxation_upload(store, sample, "curve.csv", raw,
                                      metadata={"declared_time_unit":"h"})
    assert (store.blobs / result["file_sha256"]).read_bytes() == raw
    assert store.get_curve(result["curve_ids"][0])["time_s"] == [1800., 3600.]


def test_import_mixed_width_and_non_utf8():
    raw = "Durée;G\nmin;kPa\n1;0,2".encode("cp1252")
    assert nd.read_sheet("source.csv", raw)["cells"] == [["Durée", "G"], ["min", "kPa"], ["1", "0,2"]]
    grid = nd.read_sheet("source.csv", b"Instrument\nTime;G\n1;5")["cells"]
    assert grid[0][0] == "Instrument" and grid[-1] == ["1", "5"]


def test_revision_reopen_and_kinetics_export_without_fitting(tmp_path, monkeypatch):
    store = VitriFitStore(tmp_path)
    sample = store.create_sample(store.create_project("Project"), "Sample")
    ids = []
    t = np.linspace(0., 100., 101)
    for i, temp in enumerate([80., 80., 100., 120.]):
        g = 3*np.exp(-t/(25.-3*i))
        exp = store.import_experiment(sample, "source.csv", f"synthetic-{i}".encode(), [
            dict(source_curve_id="one", temperature_c=temp, time_s=t.tolist(), modulus_mpa=g.tolist())])
        curve = exp["curve_ids"][0]
        ids.append(science.fit_saved_curve(store, curve, "Maxwell")["run_id"])
    req = api.SavedComparison(name="Pinned", run_ids=ids, mode="kinetics", pin_kinetics=True,
                              settings={"windows": {sample: [80, 120]}})
    key = api.save_comparison(req, store)["id"]
    before = store.get_analysis(ids[-1])
    report = store.get_comparison(key)["settings"]["project_report"]
    assert report["samples"][0]["n_distinct_temperatures"] == 3

    def forbid(*args, **kwargs):
        raise AssertionError("Reopening or exporting pinned results invoked a fit")

    for module, name in [(science, "analyze_selected"), (comparison_export, "fit_arrhenius"),
                         (kinetic_prediction, "compare_runs"), (kinetic_plot_export, "compare_runs")]:
        monkeypatch.setattr(module, name, forbid)
    reopened = VitriFitStore(tmp_path)
    assert kinetic_prediction._reopen(reopened, key)[1] == report
    assert "model_line" in kinetic_plot_export.kinetic_plot_csv(reopened, key)
    assert len(comparison_export.comparison_rows(reopened, key)) == 4
    reopened.apply_region(curve, "exclude", 0., 5.)
    historical = api.analysis_curve(ids[-1], reopened)
    assert historical["revision_id"] == before["revision_id"]
    assert historical["time_s"] == t.tolist()
    assert historical["fit_absolute_status"] == "available"
    assert reopened.get_analysis(ids[-1])["results"] == before["results"]
    with pytest.raises(ValueError, match="stale"):
        kinetic_prediction.prediction_catalog(reopened, key)


def test_observed_gap_and_v2_solver_identity():
    assert observed_crossings._observed([0, 3], [0., 3.], [2., .5], .5)["status"] == "masked_bracket"
    t = np.geomspace(.2, 1000., 320)
    solved = spectrum_solver.solve_spectrum(t, 2*np.exp(-t/100.), 80, 1e-4, False)
    assert solved["diagnostics"]["solver"] == "scipy_nnls_augmented_v1"
    assert solved["relative_rmse"] < .001


def test_figure_advisory_uses_snapshot_without_regression(monkeypatch):
    def forbid(*args, **kwargs):
        raise AssertionError("Snapshot must not regress")

    monkeypatch.setattr(figure_composer, "_kinetics", forbid)
    trace = dict(x=[0, 1, 2], y=[3., 2., 1.], rows=[1, 2, 3], visible=True,
                 xUnit="s", yUnit="MPa", xQuantity="Time", yQuantity="Relaxation modulus",
                 label="Measured", role="measured", color="#247589", width=1.5,
                 size=3, marker="circle", dash="none", axis="y1", pin={"workbook_id":"quick"})
    axes = {k:dict(title=title, unit=unit, rangeMode="auto", scale="linear")
            for k, title, unit in [("x","Time","s"), ("y1","Modulus","MPa")]}
    panel = dict(kind="snapshot", snapshot=dict(kind="relaxation", axes=axes, traces=[trace]))
    advisory = {}
    _, _, design, _ = figure_composer.render_composition(
        None, dict(columns=1, panels=[panel]), preview=True, preview_checks=advisory)
    assert "column_width" in {item["rule"] for item in advisory["checks"]}
    assert "checks" not in design
