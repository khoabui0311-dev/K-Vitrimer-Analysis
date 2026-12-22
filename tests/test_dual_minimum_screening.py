"""Weak-mode Dual KWW minima from the frozen-candidate review (issue #39, CP1 and CP3). Synthetic data only."""
import numpy as np
import pytest

from can_relax.core.analyzer import CurveAnalyzer
from can_relax.vendor import kpa_rel_fit
from vitrifit2 import numeric_kinetics, science
from vitrifit2.advanced_relaxation import build_tts
from vitrifit2.comparison import compare_runs
from vitrifit2.material_relaxation import load_relaxation_source, relaxation_rows
from vitrifit2.persistence import VitriFitStore

T = np.geomspace(.25, 8000., 243)


class HistoricalSearch(CurveAnalyzer):
    """Force the reviewed wrong minimum, so that eligibility is tested apart from the search."""
    @staticmethod
    def _dual_kww_fit(prediction, t, g, guess, bounds):
        return kpa_rel_fit._fit_multistart(
            prediction, t, g, kpa_rel_fit.dual_kww_starts(t, g, guess, bounds), bounds,
            kpa_rel_fit._ordered_dual, (1, 3), "dual-KWW", kpa_rel_fit.curve_fit)


def eligibility(tmp_path, amplitude, model="Dual_KWW", component="slow"):
    store = VitriFitStore(tmp_path)
    sample = store.create_sample(store.create_project("Project"), "Sample")
    ids, previews = [], []
    for i, (temp, scale) in enumerate([(105., 1.), (125., .68), (145., .39)]):
        g = (amplitude*np.exp(-(T/(11*scale))**.59) + (1-amplitude)*np.exp(-(T/(820*scale))**.87)
             if model == "Dual_KWW" else np.exp(-(T/(600*scale))**.67))
        curve = store.import_experiment(sample, "a.csv", str(i).encode(), [dict(
            source_curve_id="one", temperature_c=temp, time_s=T.tolist(), modulus_mpa=(2*g).tolist())])["curve_ids"][0]
        ids.append(science.fit_saved_curve(store, curve, model, component=component)["run_id"])
        result = store.get_analysis(ids[-1])["results"]
        previews.append(dict(workbook_id=str(i), title=str(i), model=model, component=component,
                             plateau_mode="Zero", temperature_c=temp,
                             **{k: result[k] for k in ("tau_s", "r2", "flags", "flag_codes", "mode_resolution")}))
    saved = compare_runs(store, ids, "kinetics")["eligibility"]["included"]
    quick = numeric_kinetics.kinetics(store, kinetic_model="Arrhenius", previews=previews)["report"]["eligibility"]["included"]
    try:
        build_tts(store, ids, ids[0])
        tts = True
    except ValueError as exc:
        assert "modes_unresolved" in str(exc)
        tts = False
    material = []
    for run_id in ids:
        source, run, revision = load_relaxation_source(store, run_id)
        relaxation_rows(source, run, revision)
        material.append(source["kinetic_eligibility"]["eligible"])
    fast = [store.get_analysis(i)["results"]["parameters"][1] for i in ids]
    return dict(saved=len(saved), preview=len(quick), tts=tts, material=material), fast


@pytest.mark.parametrize("amplitude", [.049, .051])
def test_forced_wrong_minimum_is_refused_on_every_path(tmp_path, monkeypatch, amplitude):
    monkeypatch.setattr(science, "CurveAnalyzer", HistoricalSearch)
    report, fast = eligibility(tmp_path, amplitude)
    assert fast[0] > 100.                               # truth is 11 s
    assert report == dict(saved=0, preview=0, tts=False, material=[False]*3)


@pytest.mark.parametrize("amplitude,usable", [(.049, False), (.051, True), (.42, True)])
def test_true_minimum_is_found_and_only_the_stated_cutoff_decides(tmp_path, amplitude, usable):
    report, fast = eligibility(tmp_path, amplitude)
    np.testing.assert_allclose(fast, [11., 11*.68, 11*.39], rtol=1e-4)
    n = 3 if usable else 0
    assert report == dict(saved=n, preview=n, tts=usable, material=[usable]*3)


def test_single_mode_fits_stay_usable(tmp_path):
    report, _ = eligibility(tmp_path, 0., "Single_KWW", "characteristic")
    assert report == dict(saved=3, preview=3, tts=True, material=[True]*3)
