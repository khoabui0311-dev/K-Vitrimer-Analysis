"""Master curve and spectrum in VitriFit 3: the numbers of the 2.1 library, bound to the fits they came from."""
import copy
import csv
import io

import numpy as np
import pytest

from tests.test_v3_analysis import KWW, analysis, by_browser, client, document_of, figure, post, refusal, reseal, sr01
from vitrifit2.advanced_relaxation import build_spectrum, build_tts
from vitrifit2.persistence import VitriFitStore
from vitrifit2.science import fit_saved_curve


@pytest.fixture(scope="module")
def series():
    pairs = sr01()
    a = analysis(pairs, kinetics=False)
    return pairs, {**a, "master_settings": {"series": "Epoxy", "reference": "Arrhenius160", "modulus": "observed", "left_out": []},
                   "spectrum_settings": {"modes": 50, "alpha": .1, "subtract_tail": False}, "master": None, "spectra": {}}


@pytest.fixture(scope="module")
def full(series):
    pairs, a = series
    a = {**a, "master": post("master", {"analysis": a}).json(),
         "spectra": {"Arrhenius160": post("spectrum/Arrhenius160", {"analysis": a}).json()}}
    return pairs, a


@pytest.fixture(scope="module")
def library(series, tmp_path_factory):
    """The same curves, saved and fitted in the library of 2.1."""
    store = VitriFitStore(tmp_path_factory.mktemp("library"))
    fits = series[1]["fits"]
    ids = store.import_experiment(store.create_sample(store.create_project("P"), "Epoxy"), "a.csv", b"a", [
        {"source_curve_id": k, "temperature_c": f["mapping"]["temperature_c"], "time_s": f["time_s"], "modulus_mpa": f["modulus_mpa"]}
        for k, f in fits.items()])["curve_ids"]
    return store, {k: fit_saved_curve(store, i, "Single_KWW")["run_id"] for k, i in zip(fits, ids)}


@pytest.mark.parametrize("modulus", ["observed", "absolute"])
def test_master_curve_is_that_of_21(series, library, modulus):
    a = {**series[1], "master_settings": {**series[1]["master_settings"], "modulus": modulus}}
    new = post("master", {"analysis": a}).json()["report"]
    store, runs = library
    old = build_tts(store, list(runs.values()), runs["Arrhenius160"], modulus)
    for x, y in zip(new["curves"], old["curves"], strict=True):
        for k in ("temperature_c", "shift_factor", "log10_shift_factor", "time_s", "shifted_time_s", "modulus"):
            assert x[k] == y[k]
    for x, y in zip(new["overlaps"], old["overlaps"], strict=True):
        assert {k: v for k, v in x.items() if k not in ("run_a", "run_b")} == {k: v for k, v in y.items() if k not in ("run_a", "run_b")}
    assert new["settings"]["reference_temperature_c"] == 160 and new["limitations"] == old["limitations"]


@pytest.mark.parametrize("settings", [{}, {"modes": 30, "alpha": 1e-3, "subtract_tail": True}])
def test_spectrum_is_that_of_21(series, library, settings):
    a = {**series[1], "spectrum_settings": {**series[1]["spectrum_settings"], **settings}}
    new = post("spectrum/Arrhenius140", {"analysis": a}).json()["report"]
    old = build_spectrum(library[0], library[1]["Arrhenius140"], **settings)
    for k in ("tau_s", "modal_weights_mpa", "reconstructed_mpa", "residual_mpa", "estimated_plateau_mpa", "relative_rmse", "weighted_geometric_tau_s",
              "within_observed_time_window", "tail_provenance"):
        assert new[k] == old[k]


def test_shifts_are_ratios_of_the_fitted_times(full):
    a = full[1]
    ref = a["fits"]["Arrhenius160"]["results"]["tau_s"]
    for c in a["master"]["report"]["curves"]:
        assert c["shift_factor"] == pytest.approx(a["fits"][c["run_id"]]["results"]["tau_s"] / ref, rel=1e-12)
        assert c["retained_row_indices"][0] == 3  # numbered as in the file, below two header rows


def test_removed_rows_are_gaps_and_stay_out(series):
    pairs, _ = series
    src, c = pairs[0]
    c = {**c, "excluded_rows": list(range(20, 30))}
    a = analysis([(src, c)] + pairs[1:3], kinetics=False)
    a["master_settings"] = {"series": "Epoxy", "reference": "Arrhenius140"}
    rows = post("master", {"analysis": a}).json()["report"]["curves"][0]["retained_row_indices"]
    assert not set(rows) & set(range(20, 30)) and {19, 30} <= set(rows)
    assert post("spectrum/Arrhenius120", {"analysis": a}).json()["report"]["retained_row_indices"] == rows


def test_refusals_are_plain(series):
    pairs, a = series
    settings = a["master_settings"]
    assert refusal("master", {"analysis": {**a, "master_settings": {**settings, "reference": ""}}}) == "Choose the reference curve"
    assert "at least two" in refusal("master", {"analysis": {**a, "master_settings": {**settings, "series": "Other"}}})
    curves = [{**c, "end_s": 500.} if c["id"] == "Arrhenius120" else c for c in a["curves"]]
    assert "120 °C has no current fit" in refusal("master", {"analysis": {**a, "curves": curves}})
    assert "Fit this curve first" in refusal("spectrum/Arrhenius120", {"analysis": {**a, "curves": curves}})
    # A relaxation time beyond the window is named with its curve and in words
    f = a["fits"]["Arrhenius120"]
    short = analysis([(pairs[0][0], {**pairs[0][1], "end_s": f["results"]["tau_s"] / 3})] + pairs[1:3], KWW, kinetics=False)
    short["master_settings"] = {**settings, "reference": "Arrhenius140"}
    said = refusal("master", {"analysis": short})
    assert "120 °C: τ is longer or shorter than the times" in said and "tau_outside_window" not in said
    short["master_settings"]["left_out"] = ["Arrhenius120"]
    assert len(post("master", {"analysis": short}).json()["report"]["curves"]) == 2


def test_two_modes_enter_a_master_curve_only_by_choice():
    dual = {"model": "Dual_KWW", "component": "slow", "plateau_mode": "Zero", "fixed_plateau_mpa": None}
    a = analysis(sr01(temperatures=(140, 160)), dual, kinetics=False)
    loose = [k for k, f in a["fits"].items() if f["unqualified"]]
    assert loose
    a["master_settings"] = {"series": "Epoxy", "reference": "Arrhenius160"}
    assert "could not be told apart" in refusal("master", {"analysis": a})


def test_save_reopen_and_older_files(full):
    pairs, a = full
    doc = document_of(pairs, a)
    back = client.post("/api/open", content=post("save", doc).content).json()
    assert back["analysis"] == doc["analysis"] and back["notes"] == []
    older = document_of(pairs, {k: v for k, v in a.items() if k not in ("master_settings", "master", "spectrum_settings", "spectra")})
    assert client.post("/api/open", content=post("save", older).content).json()["analysis"] == older["analysis"]


@pytest.mark.parametrize("change", [
    lambda a: a["master"]["report"]["curves"][0].update(shift_factor=2.),
    lambda a: a["master"]["report"]["curves"][1]["shifted_time_s"].__setitem__(3, 9.),
    lambda a: a["master"]["report"]["curves"][1]["modulus"].__setitem__(3, 9.),
    lambda a: a["spectra"]["Arrhenius160"]["report"]["modal_weights_mpa"].__setitem__(20, 9.),
    lambda a: a["spectra"]["Arrhenius160"]["report"]["observed_mpa"].__setitem__(3, 9.),
    lambda a: a["spectra"].update(Arrhenius140=a["spectra"]["Arrhenius160"])])
def test_changed_results_are_refused(full, change):
    import json
    pairs, a = full
    doc = json.loads(post("save", document_of(pairs, a)).content)
    change(doc["analysis"])
    r = client.post("/api/open", content=reseal(doc))
    assert r.status_code == 422 and "master curve or spectrum does not match" in r.json()["detail"]


def test_a_new_fit_makes_them_stale(full):
    a = copy.deepcopy(full[1])
    a["fits"]["Arrhenius160"]["fit_digest"] = "0" * 64
    assert "Calculate the master curve first" in refusal("export/master", {"analysis": a, "source_names": {}})
    assert "Calculate a spectrum first" in refusal("export/spectrum", {"analysis": a, "source_names": {}})


def test_csv(full):
    a = full[1]
    read = lambda name: list(csv.DictReader(io.StringIO(post("export/" + name, {"analysis": a, "source_names": {}}).content.decode("utf-8-sig"))))
    rows = read("master")
    assert len(rows) == sum(len(c["time_s"]) for c in a["master"]["report"]["curves"])
    assert all(float(r["reduced_time_s"]) == pytest.approx(float(r["time_s"]) / float(r["a_t"])) for r in rows)
    assert len(read("overlap")) == 10 and len(read("spectrum")) == 50
    point = read("spectrum_points")[0]
    assert float(point["modulus_mpa"]) - float(point["rebuilt_modulus_mpa"]) == pytest.approx(float(point["residual_mpa"]))


def test_figures_draw_the_saved_numbers(full):
    from vitrifit3.methods.stress_relaxation import figures, kinetics
    a = full[1]
    model = kinetics.Relaxation(**by_browser(a))
    draw = lambda plot: figures.panels(model, figures.Figure(**figure(a, plot=plot)))
    (snap,), notes = draw("master")
    assert snap["traces"][0]["x"] == a["master"]["report"]["curves"][0]["shifted_time_s"] and "160 °C" in notes[0]
    (snap,), _ = draw("shifts")
    assert snap["traces"][0]["y"] == [c["log10_shift_factor"] for c in a["master"]["report"]["curves"]]
    (snap,), notes = draw("spectrum")
    drawn = np.sort(np.concatenate([t["x"] for t in snap["traces"]]))
    assert drawn.tolist() == a["spectra"]["Arrhenius160"]["report"]["tau_s"] and "Crosses" in notes[-1]
    for plot in ("master", "shifts", "spectrum", "rebuilt"):
        r = post("figure", {"analysis": a, "figure": figure(a, plot=plot), "format": "pdf", "dpi": 300})
        assert r.content.startswith(b"%PDF")
