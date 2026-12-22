"""SR-01 analytic acceptance cases. All stores are temporary and synthetic."""
import csv
import io
import math
from pathlib import Path

import pytest

from vitrifit2 import numeric_dataset as nd, numeric_kinetics as nk, numeric_relaxation as nr
from vitrifit2.persistence import VitriFitStore
from vitrifit2 import comparison_export, kinetic_plot_export

EX = Path(__file__).parents[1] / "examples/workbook/sr01"


def table(stem):
    with (EX / (stem + ".csv")).open() as f:
        values = list(csv.reader(f))[2:]
    return {"format": nd.FORMAT, "workbook": {"id": stem},
            "columns": [{"id": "t", "name": "Elapsed", "quantity": "Time", "unit": "s"},
                        {"id": "g", "name": "G(t)", "quantity": "Relaxation modulus", "unit": "MPa"}],
            "rows": [[float(t), float(g)] for t, g in values], "display": {"x": "t", "y1": "g", "y2": None}}


def mapping(temp=160, **options):
    return {"time": "t", "modulus": "g", "first_row": 1, "last_row": 321, "temperature": temp,
            "temperature_unit": "°C", "model": "Single_KWW", "component": "characteristic",
            "plateau_mode": "Zero", "start_s": 0, "end_s": 1200, **options}


@pytest.mark.parametrize("model,mode", [("Dual_KWW", "Zero"), (nr.PRONY, "Fit"), (nr.PRONY, "Fixed")])
def test_multimode_pins_and_downsampling(model, mode, tmp_path):
    ds = table("Dual-KWW-160C" if model == "Dual_KWW" else "Prony-160C")
    ds["rows"][59][1] = None
    opts = {"fixed_plateau_mpa": .2} if mode == "Fixed" else {}
    m = mapping(model=model, plateau_mode=mode, component="slow", excluded_rows=[60, 98], first_row=40, **opts)
    fit = nr.preview(ds, m)
    r = fit["results"]
    assert fit["tau_definition"] == f"fit:{model}:slow"
    assert r["reference_time_s"] == ds["rows"][39][0] > 0
    assert r["reference_modulus_mpa"] == ds["rows"][39][1]
    assert r["tau_s"] == pytest.approx(125, rel=1e-4)
    expected = [.38, 6.5, .8, 125, .65] if model == "Dual_KWW" else [.38, 6.5, 125]
    assert r["parameters"] == pytest.approx(expected, rel=1e-4)
    assert r["reliability"]["plateau_mpa"] == pytest.approx(.2 if mode != "Zero" else 0, abs=1e-5)
    assert len(fit["grid"]["rows"]) == len(r["fit_time_s"]) < r["retained_points"] == 280
    assert fit["selection"]["rows"] == [i for i in range(40, 322) if i not in (60, 98)]
    assert [ds["rows"][i-1][0] for i in fit["grid"]["rows"]] == r["fit_time_s"]
    rows = csv.DictReader(line for line in io.StringIO(fit["csv"]) if not line.startswith("#"))
    assert [int(row["row"]) for row in rows if row["fit_modulus_mpa"]] == fit["grid"]["rows"]
    store = VitriFitStore(tmp_path)
    sample = store.create_sample(store.create_project("Polymer"), "A")
    saved = save(store, sample, ds, m)
    assert saved["grid"] == fit["grid"] and saved["mapping"] == fit["mapping"]
    assert nr.get_fit(VitriFitStore(tmp_path), saved["run_id"]) == saved
    assert nr.preview(ds, dict(m, component="fast"))["results"]["tau_s"] == pytest.approx(6.5, rel=1e-4)


def save(store, sample, ds, m):
    key = ds["workbook"]["id"]
    saved = nd.save_dataset(store, sample, request_id="dataset-" + key, title=key, kind="workbook", dataset=ds)
    return nr.save_fit(store, saved["id"], mapping=m, request_id="analysis-" + key,
                       fit_digest=nr.preview(ds, m)["fit_digest"])


@pytest.mark.parametrize("patch", [
    {"model": "Dual_KWW", "component": "slow", "plateau_mode": "Fit"},
    {"model": nr.PRONY}, {"component": "fast"}, {"plateau_mode": "Fixed"},
    {"plateau_mode": "Fixed", "fixed_plateau_mpa": 2}, {"excluded_rows": [2, 2]},
    {"excluded_rows": [999]}, {"first_row": 2, "excluded_rows": [1]},
])
def test_refuse_unsupported_options(patch):
    with pytest.raises(ValueError):
        nr.preview(table("Arrhenius-160C"), mapping(**patch))


@pytest.mark.parametrize("model", ["Arrhenius", "VFT"])
def test_series_snapshot_and_export(model, tmp_path, monkeypatch):
    store = VitriFitStore(tmp_path)
    sample = store.create_sample(store.create_project("Polymer"), "A")
    ids = []
    for c in (120, 140, 160, 180, 200):
        ds = table(f"{model}-{c}C")
        m = mapping(c, model="Single_KWW" if model == "Arrhenius" else "Maxwell")
        fit = save(store, sample, ds, m)
        ids.append(fit["run_id"])
    k = nk.kinetics(store, run_ids=ids, kinetic_model=model, name="Synthetic")
    s = k["report"]["samples"][0]
    assert s["n_distinct_temperatures"] == 5 and not s["fitted_curve"]["extrapolated"]
    if model == "Arrhenius":
        assert s["Ea_kj_mol"] == pytest.approx(62, rel=1e-5)
        assert s["Ea_ci95_kj_mol"] and s["regression_df"] == 3
    else:
        assert s["parameters"] == pytest.approx({"A": -3.2, "B": 1200, "T0": 255}, rel=1e-4)
    assert len(list(csv.DictReader(io.StringIO(k["csv"])))) == (110 if model == "Arrhenius" else 105)
    def forbid(*a, **kw):
        raise AssertionError("Reopening must never run a solver")
    monkeypatch.setattr(nr, "fit_selected", forbid)
    monkeypatch.setattr(nk, "compare_records", forbid)
    assert nk.reopen(VitriFitStore(tmp_path), k["id"]) == k
    assert nk.list_saved(store, sample)[0]["id"] == k["id"]
    monkeypatch.setattr(kinetic_plot_export, "compare_runs", forbid)
    monkeypatch.setattr(comparison_export, "fit_arrhenius", forbid)
    assert kinetic_plot_export.kinetic_plot_csv(store, k["id"]) == k["csv"]
    rows = comparison_export.comparison_rows(store, k["id"])
    assert [r["run_id"] for r in rows] == ids
    if model == "Arrhenius":
        assert rows[0]["r2_regression"] == s["r2_regression"]


def test_replicates_eligibility_and_definitions():
    def point(i, c, tau, **opts):
        return dict(workbook_id=str(i), temperature_c=c, title=str(i), model="Maxwell", component="characteristic",
                    plateau_mode="Zero", tau_s=tau, flags=[], r2=.999, flag_codes=[]) | opts
    points = [point(1, 120, 100), point(2, 120, 25), point(3, 160, 12), point(4, 180, 9),
              point(5, 190, 999, flag_codes=["tau_outside_window"])]
    def quick(items, **kwargs):
        return nk.kinetics(None, previews=items, kinetic_model="Arrhenius", **kwargs)["report"]
    r = quick(points)
    assert r["eligibility"]["excluded"][0]["run_id"] == "5"
    assert r["samples"][0]["temperature_means"][0]["mean_ln_tau"] == pytest.approx(math.log(50))
    other = quick(points, arrhenius_policy="legacy_all_observations_v0")
    assert other["samples"][0]["Ea_kj_mol"] != pytest.approx(r["samples"][0]["Ea_kj_mol"])
    with pytest.raises(ValueError, match="consistent relaxation-time"):
        quick(points + [point(6, 175, 10, model="Single_KWW")])
    with pytest.raises(ValueError, match="components"):
        quick(points + [point(6, 175, 10, component="observed")])
    with pytest.raises(ValueError, match="one fit"):
        quick(points + points)
    with pytest.raises(ValueError, match="save all"):
        quick(points, name="Do not save previews")


@pytest.mark.parametrize("model", ["Maxwell", "Single_KWW"])
def test_fixed_plateau_and_observed_time_are_distinct(model):
    ds = table("Arrhenius-160C")
    for row in ds["rows"]:
        row[1] = .5 + 2 * math.exp(-row[0] / 30)
    f = nr.preview(ds, mapping(model=model, plateau_mode="Fixed", fixed_plateau_mpa=.5, start_s=3))
    r = f["results"]
    assert r["tau_s"] == pytest.approx(30, rel=1e-4)
    assert r["raw_1e"]["tau_s"] > 30
    assert r["raw_1e"]["crossing_s"] - r["reference_time_s"] == pytest.approx(r["raw_1e"]["tau_s"])
    assert r["reliability"]["plateau_mpa"] == pytest.approx(.5)


def test_refuse_different_save_input_and_cross_sample_pooling(tmp_path):
    store = VitriFitStore(tmp_path)
    project = store.create_project("Polymer")
    sample = store.create_sample(project, "A")
    a = table("Arrhenius-160C")
    fa = save(store, sample, a, mapping())
    with pytest.raises(ValueError, match="differ from the displayed"):
        nr.save_fit(store, fa["dataset_id"], request_id="different-window", mapping=mapping(start_s=4),
                    fit_digest=nr.preview(a, mapping())["fit_digest"])
    assert len(nr.list_fits(store, fa["dataset_id"])) == 1
    fb = save(store, store.create_sample(project, "B"), table("Arrhenius-140C"), mapping(140))
    with pytest.raises(ValueError, match="single sample"):
        nk.kinetics(store, run_ids=[fa["run_id"], fb["run_id"]], kinetic_model="Arrhenius")


def test_quick_series_preserves_preview_line_on_persist_and_publish(tmp_path, monkeypatch):
    from vitrifit2 import comparison, figure_composer
    store = VitriFitStore(tmp_path)
    sample = store.create_sample(store.create_project("Polymer"), "A")
    points, ids = [], []
    for c in (120, 140, 160):
        ds = table(f"Arrhenius-{c}C")
        fit = nr.preview(ds, mapping(c))
        points.append(dict(workbook_id=fit["workbook_id"], title="Quick", model="Single_KWW",
                           component="characteristic", plateau_mode="Zero", temperature_c=c,
                           **{k:fit["results"][k] for k in ("tau_s","flags","flag_codes","r2")}))
        ids.append(save(store, sample, ds, mapping(c))["run_id"])
    preview = nk.kinetics(None, kinetic_model="Arrhenius", previews=points, capture=True)
    line = preview["report"]["samples"][0]["fitted_curve"]

    def forbid(*args, **kwargs):
        raise AssertionError("Saving or publishing a preview must preserve the original regression")

    monkeypatch.setattr(comparison, "fit_arrhenius", forbid)
    saved = nk.kinetics(store, run_ids=ids, kinetic_model="Arrhenius", name="Confirmed",
                        preview_id=preview["report"]["preview_id"])
    assert saved["report"]["samples"][0]["fitted_curve"] == line
    assert saved["report"]["eligibility"]["included_run_ids"] == ids
    assert "preview_id" not in saved["report"]
    panel = dict(kind="kinetics", comparison_id=saved["id"], run_ids=ids)
    _, _, design, _ = figure_composer.render_composition(store, dict(columns=1, panels=[panel]), "svg")
    assert design["panels"][0]["kinetic_report"] == saved["report"]
