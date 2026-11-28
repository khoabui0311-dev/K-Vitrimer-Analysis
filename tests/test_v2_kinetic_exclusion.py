"""Out-of-window fitted relaxation times must not bias kinetic regressions."""
from vitrifit2.comparison import compare_runs
from vitrifit2.persistence import VitriFitStore


def test_kinetics_excludes_out_of_window_tau_but_keeps_curve_comparison(tmp_path):
    store = VitriFitStore(tmp_path / "store")
    project = store.create_project("Synthetic kinetics")
    sample = store.create_sample(project, "Synthetic sample")
    ids = []
    for index, (temp, tau, flagged) in enumerate([
        (70, 100.0, False), (80, 60.0, False),
        (90, 999999.0, True), (100, 20.0, False),
    ]):
        experiment = store.import_experiment(
            sample, f"synthetic-{index}.csv", f"synthetic-{index}".encode(),
            [{"source_curve_id": str(temp), "temperature_c": temp,
              "time_s": [0.01, 1, 10, 100, 1000, 2000, 3000, 4000],
              "modulus_mpa": [1, .95, .8, .5, .3, .2, .15, .1]}])
        run = store.save_analysis(
            experiment["curve_ids"][0], "Single_KWW",
            "fit:Single_KWW:characteristic", {},
            {"tau_s": tau, "r2": 0.99,
             "flags": ["Tau outside measurement window; review before kinetics."] if flagged else []})
        ids.append(run)
    kinetic = compare_runs(store, ids, "kinetics")
    assert kinetic["excluded_unresolved_run_ids"] == [ids[2]]
    assert len(kinetic["samples"][0]["observations"]) == 3
    assert kinetic["samples"][0]["fit_available"]
    curves = compare_runs(store, ids, "curves")
    assert len(curves["curves"]) == 4


def _fixture(tmp_path):
    import math
    from can_relax.core.kinetics import R_GAS

    store = VitriFitStore(tmp_path / "parity")
    sample = store.create_sample(store.create_project("Synthetic"), "S")
    ids = []
    # Five valid modulus observations; only the large, outlying tau is flagged.
    for temp in (140, 160, 180, 200, 120):
        tau = math.exp(2 + 65000/R_GAS*(1/(temp+273.15)-1/433.15))
        flagged = temp == 120
        experiment = store.import_experiment(
            sample, f"{temp}.csv", str(temp).encode(),
            [{"source_curve_id": str(temp), "temperature_c": temp,
              "time_s": [0.01, 1, 10, 100, 200, 300, 400, 500],
              "modulus_mpa": [2, 1.9, 1.8, 1.5, 1.3, 1.1, .9, .8]}])
        ids.append(store.save_analysis(
            experiment["curve_ids"][0], "Maxwell", "fit:Maxwell:characteristic", {},
            {"tau_s": math.exp(8) if flagged else tau, "r2": .99,
             "flags": ["Human wording changed"] if flagged else [],
             "flag_codes": ["tau_outside_window"] if flagged else [],
             "reference_modulus_mpa": 2., "reference_time_s": .01}))
    return store, ids, sample


def test_kinetic_consumers_share_eligibility_and_slope(tmp_path):
    import matplotlib.pyplot as plt
    import pytest
    import numpy as np
    from vitrifit2.publication_export import _get_pinned_runs, _kinetics, figure_eligibility
    from vitrifit2.thermodynamic_figures import draw_eyring, draw_van_t_hoff

    store, ids, sample = _fixture(tmp_path)
    windows = {sample: [120, 200]}
    comparison = compare_runs(store, ids, "kinetics", windows=windows)
    assert comparison["excluded_unresolved_run_ids"] == [ids[-1]]
    assert comparison["samples"][0]["Ea_kj_mol"] == pytest.approx(65, abs=1e-8)
    assert comparison["samples"][0]["retained_temperature_range_c"] == [140, 200]
    runs = _get_pinned_runs(store, ids)
    fig, axes = plt.subplots(1, 3)
    try:
        eligibility = _kinetics(axes[0], runs, {}, "Arrhenius", windows)
        assert eligibility == comparison["eligibility"]
        assert len(axes[0].collections[0].get_offsets()) == 4
        x, y = axes[0].lines[0].get_data()
        expected = 65 / 8.314462
        assert np.polyfit(x, y, 1)[0] == pytest.approx(expected)
        eyring = draw_eyring(axes[1], runs, {}, windows)
        assert eyring[0]["eligibility"] == eligibility
        assert len(axes[1].collections[0].get_offsets()) == 4
        # The modulus plot must not use tau eligibility.
        vh = draw_van_t_hoff(axes[2], runs, {}, windows)
        assert set(vh[0]["eligibility"]["included_run_ids"]) == set(ids)
        assert vh[0]["eligibility"]["excluded"] == []
        assert figure_eligibility(store, ids, {"plot_type": "kinetics", "windows": windows}) == eligibility
    finally:
        plt.close(fig)


def test_duplicate_curve_rejected_in_both_comparison_modes(tmp_path):
    import pytest

    store, ids, _ = _fixture(tmp_path)
    original = store.get_analysis(ids[0])
    alternate = store.save_analysis(original["curve_id"], "Maxwell",
                                    "fit:Maxwell:characteristic", {}, original["results"])
    for mode in ("kinetics", "fixed_temperature"):
        with pytest.raises(ValueError, match="one analysis run per measured curve"):
            compare_runs(store, [ids[0], alternate, ids[1]], mode, temperature_c=140)


def test_retained_minimum_and_inclusive_window(tmp_path):
    store, ids, sample = _fixture(tmp_path)
    windows = {sample: [120, 160]}
    arr = compare_runs(store, ids, "kinetics", windows=windows)
    assert arr["samples"][0]["n_distinct_temperatures"] == 2
    assert arr["samples"][0]["Ea_ci95_kj_mol"] is None
    assert arr["eligibility"]["included_run_ids"] == ids[:2]
    assert {e["reason"] for e in arr["eligibility"]["excluded"]} == {
        "tau_outside_window", "temperature_outside_window"}
    vft = compare_runs(store, ids, "kinetics", kinetic_model="VFT", windows=windows)
    assert not vft["samples"][0]["fit_available"]


def test_legacy_eligibility_reconstruction_and_boundary():
    from can_relax.core.kinetic_inputs import kinetic_inputs

    def run(i, tau, result):
        return {"id": str(i), "curve_id": str(i), "sample_id": "S",
                "temperature_c": 100, "model": "Maxwell",
                "results": {"tau_s": tau, **result}}

    runs = [run(1, 1, {"parameters": [1], "fit_time_s": [1, 10]}),
            run(2, 10, {"parameters": [10], "fit_time_s": [1, 10]}),
            run(3, 11, {"parameters": [11], "fit_time_s": [1, 10]}),
            run(4, 2, {})]
    _, metadata = kinetic_inputs(runs)
    assert metadata["included_run_ids"] == ["1", "2", "4"]
    assert [x["run_id"] for x in metadata["excluded"]] == ["3"]
    assert [x["run_id"] for x in metadata["warnings"]] == ["4"]


def test_saved_csv_and_figure_metadata_preserve_exclusion(tmp_path):
    from fastapi.testclient import TestClient
    from vitrifit2.api import app, get_store
    from vitrifit2.comparison_export import comparison_rows

    store, ids, sample = _fixture(tmp_path)
    windows = {sample: [120, 200]}
    comparison = store.save_comparison("Parity", "kinetics", ids, {"windows": windows})
    rows = comparison_rows(store, comparison)
    assert len(rows) == 5  # provenance, not destructive filtering
    assert rows[-1]["kinetic_eligibility"] == "excluded"
    assert rows[-1]["kinetic_reason"] == "tau_outside_window"
    assert rows[0]["kinetic_eligibility"] == "included"
    app.dependency_overrides[get_store] = lambda: store
    try:
        with TestClient(app) as client:
            payload = {"run_ids": ids, "composition": {"plot_type": "kinetics", "windows": windows}}
            response = client.post("/api/figures/eligibility", json=payload)
            assert response.status_code == 200
            assert response.json() == compare_runs(store, ids, "kinetics", windows=windows)["eligibility"]
            saved = client.post("/api/figures", json={"name": "Parity", **payload})
            assert saved.status_code == 201
            assert client.get("/api/figures/"+saved.json()["id"]+"/eligibility").json() == response.json()
    finally:
        app.dependency_overrides.clear()


def test_conflicting_flags_conservatively_excluded():
    from can_relax.core.kinetic_inputs import kinetic_inputs, LEGACY_OUTSIDE_WINDOW

    run = {"id": "1", "curve_id": "1", "sample_id": "S",
           "temperature_c": 100, "model": "Maxwell",
           "results": {"tau_s": 10, "flag_codes": [], "flags": [LEGACY_OUTSIDE_WINDOW]}}
    groups, metadata = kinetic_inputs([run])
    assert not groups
    assert metadata["excluded"][0]["reason"] == "tau_outside_window"
    assert metadata["warnings"][0]["reason"] == "legacy_flag_conflict"


def test_empty_kinetic_selection_explains_both_exclusion_reasons(tmp_path):
    import matplotlib.pyplot as plt
    import pytest
    from vitrifit2.publication_export import _get_pinned_runs, _kinetics
    from vitrifit2.thermodynamic_figures import draw_eyring

    store, ids, sample = _fixture(tmp_path)
    windows = {sample: [120, 120]}
    result = compare_runs(store, ids, "kinetics", windows=windows)
    assert result["samples"] == []
    assert "No eligible observations remain" in result["warning"]
    assert "tau_outside_window: 1" in result["warning"]
    assert "temperature_outside_window: 4" in result["warning"]
    runs = _get_pinned_runs(store, ids)
    fig, axes = plt.subplots(1, 2)
    try:
        with pytest.raises(ValueError, match="No eligible observations remain") as err:
            _kinetics(axes[0], runs, {}, "Arrhenius", windows)
        assert str(err.value) == result["warning"]
        with pytest.raises(ValueError, match="No eligible observations remain") as err:
            draw_eyring(axes[1], runs, {}, windows)
        assert str(err.value) == result["warning"]
    finally:
        plt.close(fig)


def test_historical_invalid_selection_csv_preserves_all_rows(tmp_path):
    import csv
    from io import StringIO
    from vitrifit2.comparison_export import comparison_csv

    store, ids, sample = _fixture(tmp_path)
    orig = store.get_analysis(ids[0])
    alternate = store.save_analysis(orig["curve_id"], "Maxwell",
                                    "fit:Maxwell:characteristic", {}, orig["results"])
    for run_ids, settings, reason in (
        ([ids[0], alternate, ids[1]], {}, "duplicate_curve"),
        (ids, {"windows": {sample: [200, 120]}}, "eligibility_validation_failed"),
        (ids, {"windows": [1, 2]}, "eligibility_validation_failed"),
    ):
        key = store.save_comparison("Legacy invalid", "kinetics", run_ids, settings)
        rows = list(csv.DictReader(StringIO(comparison_csv(store, key))))
        assert [row["run_id"] for row in rows] == run_ids
        assert all(row["kinetic_eligibility"] == "invalid" for row in rows)
        assert all(row["kinetic_reason"] == reason for row in rows)
        assert all("Invalid saved selection:" in row["kinetic_warning"] for row in rows)
        assert all(row["results_json"] for row in rows)


def test_thermodynamic_metrics_scope_eligibility_by_sample(tmp_path):
    import copy
    import matplotlib.pyplot as plt
    from vitrifit2.publication_export import _get_pinned_runs
    from vitrifit2.thermodynamic_figures import draw_eyring, draw_van_t_hoff

    store, ids, sample = _fixture(tmp_path)
    first = _get_pinned_runs(store, ids)
    second = copy.deepcopy(first)
    for run in second:
        run["id"] += "-other"
        run["curve_id"] += "-other"
        run["sample_id"] = "other"
        run["sample_name"] = "Other"
    fig, axes = plt.subplots(1, 2)
    try:
        for metrics in (draw_eyring(axes[0], first + second, {}, None),
                        draw_van_t_hoff(axes[1], first + second, {}, None)):
            assert len(metrics) == 2
            for metric, expected in zip(metrics, (sample, "other")):
                eligibility = metric["eligibility"]
                assert set(eligibility["retained_windows_c"]) == {expected}
                for key in ("included", "excluded", "warnings"):
                    assert all(item["sample_id"] == expected for item in eligibility[key])
                expected_ids = [run["id"] for run in (first if expected == sample else second)]
                assert set(eligibility["included_run_ids"]).issubset(expected_ids)
                assert len(eligibility["included_run_ids"]) == (4 if eligibility["observable"] == "tau" else 5)
    finally:
        plt.close(fig)


def test_minimum_retained_temperatures_across_comparison_and_publication(tmp_path):
    import matplotlib.pyplot as plt
    import pytest
    from vitrifit2.publication_export import _get_pinned_runs, _kinetics
    from vitrifit2.thermodynamic_figures import draw_eyring, draw_van_t_hoff

    store, ids, sample = _fixture(tmp_path)
    runs = _get_pinned_runs(store, ids)
    for n, upper in enumerate((140, 160, 180), 1):
        windows = {sample: [140, upper]}
        comparison = compare_runs(store, ids, "kinetics", windows=windows)
        result = comparison["samples"][0]
        assert result["n_distinct_temperatures"] == n
        assert result["fit_available"] == (n >= 2)
        if n == 2:
            assert result["Ea_ci95_kj_mol"] is None and result["r2"] is None
        vft = compare_runs(store, ids, "kinetics", kinetic_model="VFT", windows=windows)
        assert not vft["samples"][0]["fit_available"]
        fig, axes = plt.subplots(1, 4)
        try:
            if n < 2:
                with pytest.raises(ValueError, match="two distinct"):
                    _kinetics(axes[0], runs, {}, "Arrhenius", windows)
                with pytest.raises(ValueError, match="2 distinct"):
                    draw_eyring(axes[1], runs, {}, windows)
            else:
                assert _kinetics(axes[0], runs, {}, "Arrhenius", windows) == comparison["eligibility"]
                assert draw_eyring(axes[1], runs, {}, windows)[0]["eligibility"] == comparison["eligibility"]
            with pytest.raises(ValueError):
                _kinetics(axes[2], runs, {}, "VFT", windows)
            with pytest.raises(ValueError, match="4 distinct"):
                draw_van_t_hoff(axes[3], runs, {}, windows)
        finally:
            plt.close(fig)
