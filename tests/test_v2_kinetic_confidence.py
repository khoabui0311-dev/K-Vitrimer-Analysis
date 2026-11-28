"""Kinetic uncertainty reporting with synthetic, known Arrhenius slope."""
import math

import pytest

from can_relax.core.kinetics import R_GAS
from vitrifit2.comparison import compare_runs
from vitrifit2.persistence import VitriFitStore


@pytest.mark.parametrize("n", [2, 3, 5])
def test_arrhenius_confidence_and_small_sample_reporting(tmp_path, n):
    store = VitriFitStore(tmp_path / "store")
    project = store.create_project("Synthetic")
    sample = store.create_sample(project, "Arrhenius")
    ids = []
    for index, temp in enumerate([70, 80, 90, 100, 110][:n]):
        inv_t = 1 / (temp + 273.15)
        tau = math.exp(-12 + 65000 / R_GAS * inv_t)
        exp = store.import_experiment(
            sample, f"synthetic-{index}.csv", f"synthetic-{index}".encode(),
            [{"source_curve_id": str(temp), "temperature_c": temp,
              "time_s": [0.01, 1, 2, 3, 4, 5, 6, 7],
              "modulus_mpa": [1, .9, .8, .7, .6, .5, .4, .3]}])
        ids.append(store.save_analysis(
            exp["curve_ids"][0], "Maxwell", "fit:Maxwell:characteristic",
            {}, {"tau_s": tau, "flags": []}))
    result = compare_runs(store, ids, "kinetics")["samples"][0]
    assert result["n_distinct_temperatures"] == n
    assert result["retained_temperature_range_c"] == [70, [80, 90, 110][{2:0,3:1,5:2}[n]]]
    assert result["Ea_kj_mol"] == pytest.approx(65, abs=1e-5)
    if n == 2:
        assert result["r2"] is None
        assert result["Ea_ci95_kj_mol"] is None
        assert "Two-point" in result["warning"]
    else:
        lo, hi = result["Ea_ci95_kj_mol"]
        # Perfect synthetic data can give a CI only a few floating-point steps wide.
        assert lo - 1e-10 <= 65 <= hi + 1e-10
        if n == 3:
            assert "three" in result["warning"]


def _replicate_store(tmp_path, design):
    store = VitriFitStore(tmp_path / "replicates")
    sample = store.create_sample(store.create_project("Synthetic"), "Replicates")
    ids = []
    for temp, offsets in design:
        for offset in offsets:
            tau = math.exp(-20 + 65000 / R_GAS / (temp + 273.15) + offset)
            i = len(ids)
            experiment = store.import_experiment(
                sample, f"{i}.csv", str(i).encode(),
                [{"source_curve_id": str(i), "temperature_c": temp,
                  "time_s": [.01, 1, 10], "modulus_mpa": [1, .8, .2]}])
            ids.append(store.save_analysis(experiment["curve_ids"][0], "Maxwell",
                "fit:Maxwell:characteristic", {}, {"tau_s": tau, "flag_codes": []}))
    return store, ids


@pytest.mark.parametrize("design,ea,half_width", [
    ([(140,[.03,0,-.03]), (160,[.04,.01,-.02]), (180,[-.05,-.02,.01])], 65.7538, 11.6746),
    ([(140,[.03,0,-.03]), (160,[.02]), (180,[-.04]), (200,[.03])], 64.7911, 5.8922),
    ([(140,[-.05,0,.05]), (160,[-.05,0,.05]), (180,[-.05,0,.05])], 65., 0.),
])
def test_arrhenius_temperature_mean_fixtures_and_publication_parity(tmp_path, design, ea, half_width):
    import matplotlib.pyplot as plt
    import numpy as np
    from vitrifit2.arrhenius_policy import MEAN_POLICY, LEGACY_POLICY
    from vitrifit2.publication_export import _get_pinned_runs, _kinetics
    from vitrifit2.comparison_export import comparison_rows

    store, ids = _replicate_store(tmp_path, design)
    result = compare_runs(store, ids, "kinetics")["samples"][0]
    assert result["arrhenius_policy"] == MEAN_POLICY
    assert result["n_observations"] == len(ids)
    assert result["regression_df"] == len(design)-2
    assert result["Ea_kj_mol"] == pytest.approx(ea, abs=.0001)
    lo, hi = result["Ea_ci95_kj_mol"]
    assert (hi-lo)/2 == pytest.approx(half_width, abs=.0001)
    assert [m["n_replicates"] for m in result["temperature_means"]] == [len(o) for _, o in design]
    legacy = compare_runs(store, ids, "kinetics", arrhenius_policy=LEGACY_POLICY)["samples"][0]
    assert "provisional" in legacy["warning"]
    assert legacy["regression_df"] == len(ids)-2
    assert legacy["ci_df"] == len(design)-2
    if len(design) == 4:
        assert legacy["Ea_kj_mol"] == pytest.approx(64.8212, abs=.0001)
    fig, ax = plt.subplots()
    try:
        _kinetics(ax, _get_pinned_runs(store, ids), {}, "Arrhenius", None)
        x,y = ax.lines[0].get_data()
        assert np.polyfit(x,y,1)[0]*R_GAS == pytest.approx(ea, abs=.0001)
        assert len(ax.collections[0].get_offsets()) == len(ids)
        assert len(ax.collections[1].get_offsets()) == len(design)
        assert "Mean ln(τ) per T" in ax.lines[0].get_label()
    finally:
        plt.close(fig)
    key = store.save_comparison("Replicates", "kinetics", ids)
    assert store.get_comparison(key)["settings"]["arrhenius_policy"] == MEAN_POLICY
    rows = comparison_rows(store, key)
    assert [r["run_id"] for r in rows] == ids
    assert all(r["arrhenius_policy"] == MEAN_POLICY and r["regression_df"] == len(design)-2 for r in rows)
    assert rows[0]["n_replicates_at_temperature"] == len(design[0][1])


def test_historical_policy_pinned_without_rewriting_saved_records(tmp_path):
    from vitrifit2.arrhenius_policy import LEGACY_POLICY, MEAN_POLICY
    store, ids = _replicate_store(tmp_path, [(140,[0,.03]),(160,[.01]),(180,[-.02])])
    key = store.save_comparison("Historical", "kinetics", ids)
    fig = store.save_figure("Historical", ids, None, {"plot_type":"kinetics"})
    with store._db() as db:
        db.execute("UPDATE comparison_sessions SET settings_json = '{}' WHERE id = ?", (key,))
        db.execute("UPDATE saved_figures SET composition_json = ? WHERE id = ?", ('{"plot_type":"kinetics"}', fig))
    assert store.get_comparison(key)["settings"]["arrhenius_policy"] == LEGACY_POLICY
    assert store.get_figure(fig)["composition"]["arrhenius_policy"] == LEGACY_POLICY
    new = store.save_figure("New", ids, None, {"plot_type":"kinetics"})
    assert store.get_figure(new)["composition"]["arrhenius_policy"] == MEAN_POLICY
    with store._db() as db:
        assert db.execute("SELECT settings_json FROM comparison_sessions WHERE id = ?", (key,)).fetchone()[0] == "{}"


@pytest.mark.parametrize("n,shared", [(3,False),(3,True),(5,True)])
def test_seeded_temperature_mean_interval_coverage(n, shared):
    # Conditional Gaussian homoscedastic errors at the temperature level.
    # This is not evidence of coverage under arbitrary experimental noise.
    import numpy as np
    from scipy.stats import t
    from vitrifit2.arrhenius_policy import fit_arrhenius
    rng = np.random.default_rng(4200 + n + int(shared))
    temps = np.repeat(np.linspace(140,220,n), 3)
    base = -20 + 65000/R_GAS/(temps+273.15)
    critical = t.ppf(.975, n-2)
    count = 0
    for _ in range(1600):
        errors = rng.normal(0,.03,len(temps))
        if shared:
            errors += np.repeat(rng.normal(0,.05,n),3)
        fit = fit_arrhenius(temps, np.exp(base+errors))
        count += abs(fit["Ea"]-65) <= critical*fit["Ea_std"]
    assert .93 <= count/1600 <= .97


def test_arrhenius_r2_reports_same_line_replicate_scatter_and_csv(tmp_path):
    import numpy as np
    from vitrifit2.comparison_export import comparison_rows
    store, ids = _replicate_store(tmp_path, [
        (140, [.03,0,-.03]), (160,[.04,.01,-.02]), (180,[-.05,-.02,.01])])
    row = compare_runs(store, ids, "kinetics")["samples"][0]
    x = np.array([1/(r["temperature_c"]+273.15) for r in row["observations"]])
    y = np.log([r["tau_s"] for r in row["observations"]])
    expected = 1 - np.sum((y - (row["slope"]*x+row["intercept"]))**2)/np.sum((y-y.mean())**2)
    assert row["r2_basis"] == "temperature_means"
    assert row["r2_regression"] == row["r2"]
    assert row["r2_observations"] == pytest.approx(expected)
    assert row["r2_observations"] < row["r2"]
    assert "zero-width" in row["warning"]
    key = store.save_comparison("R2", "kinetics", ids)
    for exported in comparison_rows(store, key):
        assert exported["r2_basis"] == row["r2_basis"]
        assert exported["r2_regression"] == pytest.approx(row["r2"])
        assert exported["r2_observations"] == pytest.approx(expected)
        assert exported["temperature_grouping"] == "exact_stored_temperature_no_tolerance"


def test_exact_temperature_grouping_does_not_merge_nearby_values():
    from vitrifit2.arrhenius_policy import temperature_means
    groups = temperature_means([140, 140.01, 140, 160], [1, 2, 4, 5])
    assert [g["temperature_c"] for g in groups] == [140, 140.01, 160]
    assert [g["n_replicates"] for g in groups] == [2, 1, 1]
    assert groups[0]["mean_ln_tau"] == pytest.approx(math.log(2))
