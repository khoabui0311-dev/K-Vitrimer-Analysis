"""Owner decision on issue #39: the researcher may use unqualified two-mode times, always labelled. Synthetic data only."""
import csv
import io
import json

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from can_relax.core.qualification import NOTE, SHORT_NOTE
from tests.test_dual_minimum_screening import T
from vitrifit2 import numeric_kinetics, publication_export, science
from vitrifit2.advanced_relaxation import advanced_csv, build_tts
from vitrifit2.api import app, get_store
from vitrifit2.comparison import compare_runs
from vitrifit2.comparison_export import comparison_csv
from vitrifit2.kinetic_plot_export import kinetic_plot_csv
from vitrifit2.kinetic_prediction import predict_saved_kinetics, prediction_csv
from vitrifit2.kinetic_windows import compare_saved_windows, windows_csv
from vitrifit2.persistence import VitriFitStore

LEGACY = "legacy_mode_resolution_unverified"
CODE = "modes_unresolved"


def series(tmp_path, kind, step=15.):
    """Four temperatures: a current Dual fit, one saved by the frozen candidate, or a single mode."""
    store = VitriFitStore(tmp_path)
    project = store.create_project("Project")
    sample = store.create_sample(project, "Sample")
    ids = []
    for i, scale in enumerate((1., .68, .46, .32)):
        if not step:                                                # one sample each at the same temperature
            sample = store.create_sample(project, f"Sample {i}")
        g = .4*np.exp(-(T/(11*scale))**.8) + .6*np.exp(-(T/(820*scale))**.87) if kind != "single" else np.exp(-(T/(600*scale))**.7)
        curve = store.import_experiment(sample, "a.csv", f"{kind}{i}".encode(), [dict(
            source_curve_id="one", temperature_c=105.+step*i, time_s=T.tolist(), modulus_mpa=(2*g).tolist())])["curve_ids"][0]
        model, component = ("Single_KWW", "characteristic") if kind == "single" else ("Dual_KWW", "slow")
        ids.append(science.fit_saved_curve(store, curve, model, component=component)["run_id"])
        if kind == "legacy":
            run = store.get_analysis(ids[-1])
            clean = {"status": "no_screening_flag", "reasons": []}
            result = run["results"]
            result.update(flags=[], flag_codes=[], mode_resolution=clean)
            result["reliability"].update(mode_resolution=clean)
            ids[-1] = store.save_analysis(curve, model, run["tau_definition"], run["config"], result)
    return store, sample, ids


@pytest.fixture
def client():
    def make(store):
        app.dependency_overrides[get_store] = lambda: store
        return TestClient(app)
    yield make
    app.dependency_overrides.clear()


def window(low, high):
    return dict(model="Arrhenius", min_c=low, max_c=high)


def rows(text):
    return list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))


@pytest.mark.parametrize("kind,reason", [("current", CODE), ("legacy", LEGACY)])
def test_default_leaves_out_and_choice_is_labelled_everywhere(tmp_path, client, kind, reason):
    store, sample, ids = series(tmp_path, kind)
    before = [store.get_analysis(i) for i in ids]
    api = client(store)
    default = compare_runs(store, ids, "kinetics")
    assert not default["samples"] and default["qualification"] == "not_flagged"
    assert [e["reason"] for e in default["eligibility"]["excluded"]] == [reason]*4

    body = dict(run_ids=ids, mode="kinetics", capture=True, exploratory_run_ids=ids[:3])
    report = api.post("/api/compare", json=body).json()
    assert report["eligibility"]["included_run_ids"] == ids[:3]
    assert report["qualification"] == report["samples"][0]["qualification"] == "unqualified"
    assert report["qualification_note"] == NOTE

    # A saved preview cannot be stored under another choice.
    save = dict(name="k", mode="kinetics", run_ids=ids, pin_kinetics=True, preview_id=report["preview_id"])
    assert api.post("/api/comparisons", json={**save, "settings": {"exploratory_run_ids": ids}}).status_code >= 400
    assert api.post("/api/comparisons", json={**save, "settings": {}}).status_code >= 400
    key = api.post("/api/comparisons", json={**save, "settings": {"exploratory_run_ids": ids[:3]}}).json()["id"]
    settings = VitriFitStore(tmp_path).get_comparison(key)["settings"]
    assert settings["exploratory_run_ids"] == ids[:3]
    assert [u["reason"] for u in settings["project_report"]["eligibility"]["unqualified"]] == [reason]*3

    plot = rows(kinetic_plot_csv(store, key))
    assert {r["qualification"] for r in plot if r["row_kind"] == "model_line"} == {"unqualified"}
    assert {r["run_id"]: (r["qualification"], r["unqualified_reason"]) for r in plot if r["row_kind"] == "observation"} == {
        **{i: ("unqualified", reason) for i in ids[:3]}, ids[3]: ("", "")}
    table = rows(comparison_csv(store, key))
    assert {r["tau_qualification"] for r in table} == {reason}
    prediction = predict_saved_kinetics(store, key, sample, [120.], False, {"mode": "none"})
    assert prediction["qualification"] == "unqualified" and prediction["warnings"][0] == NOTE
    assert "unqualified" in prediction_csv(prediction)
    windows = compare_saved_windows(store, key, sample, [window(105., 135.), window(105., 120.)])
    assert {w["qualification"] for w in windows["windows"]} == {"unqualified"} and NOTE in windows["windows"][0]["warnings"]
    assert "unqualified" in windows_csv(windows)
    for path in ("parameter-trends", "relaxation-crossings"):
        response = api.get(f"/api/comparisons/{key}/{path}")
        assert response.status_code == 200, response.text
        found = {r["run_id"]: r["qualification"] for r in response.json()["rows"]}
        assert found == {**dict.fromkeys(ids[:3], "unqualified"), ids[3]: None}
    assert [store.get_analysis(i) for i in ids] == before


@pytest.mark.parametrize("kind", ["legacy", "single"])
def test_tts_needs_an_explicit_choice_and_keeps_the_label(tmp_path, client, kind):
    store, _, ids = series(tmp_path, kind)
    api = client(store)
    body = dict(name="t", run_ids=ids, reference_run_id=ids[0])
    if kind == "legacy":
        with pytest.raises(ValueError, match=LEGACY):
            build_tts(store, ids, ids[0], exploratory=ids[:3])      # every curve has to be named
        body["exploratory_run_ids"] = ids
    session = api.post("/api/advanced-relaxation/tts", json=body).json()
    expected = "unqualified" if kind == "legacy" else "not_flagged"
    session = store.get_advanced_relaxation(session["id"])
    assert session["report"]["qualification"] == expected
    assert (NOTE in session["report"]["limitations"]) == (kind == "legacy")
    for section in ("points", "overlap"):
        assert {r["qualification"] for r in rows(advanced_csv(session, section))} == {expected}


@pytest.fixture
def drawn(monkeypatch):
    """Text on every exported figure, read from the figure itself."""
    from matplotlib.figure import Figure
    texts, real = [], Figure.savefig

    def savefig(fig, *args, **kwargs):
        texts.append([t.get_text() for ax in fig.axes for t in ax.texts])
        return real(fig, *args, **kwargs)
    monkeypatch.setattr(Figure, "savefig", savefig)
    return texts


@pytest.mark.parametrize("kind", ["legacy", "single"])
def test_exported_figures_carry_the_label(tmp_path, client, drawn, kind):
    store, _, ids = series(tmp_path, kind)
    api = client(store)
    chosen = ids if kind == "legacy" else []
    for plot in ("kinetics", "eyring", "fixed_temperature"):
        spec = dict(plot_type=plot, temperature_c=105., exploratory_run_ids=chosen)
        if plot == "fixed_temperature":
            store, _, ids_now = series(tmp_path / "same", kind, step=0.)
            api = client(store)
        else:
            ids_now = ids
            if kind == "legacy":
                left_out = api.post("/api/figures/preview", json=dict(run_ids=ids, composition={**spec, "exploratory_run_ids": []}))
                assert left_out.status_code >= 400
        saved = api.post("/api/figures", json=dict(name=plot, run_ids=ids_now, composition=spec)).json()["id"]
        drawn.clear()
        response = api.get(f"/api/figures/{saved}/export?fmt=png&dpi=300")
        assert response.status_code == 200, response.text
        assert any(SHORT_NOTE in t for t in drawn) == (kind == "legacy"), plot
    api = client(VitriFitStore(tmp_path))
    panel = dict(kind="kinetics", run_ids=ids, exploratory_run_ids=chosen)
    drawn.clear()
    response = api.post("/api/figure-compositions", json=dict(name="c", columns=1, panels=[panel], style={}))
    assert response.status_code == 201, response.text
    response = api.get(f"/api/figure-compositions/{response.json()['id']}/export?fmt=png&dpi=300")
    assert response.status_code == 200, response.text
    assert any(SHORT_NOTE in t for t in drawn) == (kind == "legacy")


def test_report_saved_before_the_label_is_read_labelled_and_never_rewritten(tmp_path, client):
    store, sample, ids = series(tmp_path, "legacy")
    report = compare_runs(store, ids, "kinetics", exploratory=ids)
    for field in ("qualification", "qualification_note"):
        report.pop(field)
    report["eligibility"].pop("unqualified")
    report["samples"][0].pop("qualification")
    key = store.save_comparison("old", "kinetics", ids, {"project_report": report})
    before = json.dumps(store.get_comparison(key), sort_keys=True)
    prediction = predict_saved_kinetics(store, key, sample, [120.], False, {"mode": "none"})
    assert prediction["qualification"] == "unqualified"
    assert {r["qualification"] for r in rows(kinetic_plot_csv(store, key)) if r["row_kind"] != "temperature_mean"} == {"unqualified"}
    windows = compare_saved_windows(store, key, sample, [window(105., 150.), window(105., 135.)])
    assert windows["windows"][0]["qualification"] == "unqualified"
    assert json.dumps(store.get_comparison(key), sort_keys=True) == before


def test_selection_without_a_report_defaults_to_left_out(tmp_path):
    store, _, ids = series(tmp_path, "legacy")
    key = store.save_comparison("old", "kinetics", ids, {})
    assert {r["tau_qualification"] for r in rows(comparison_csv(store, key))} == {LEGACY}
    assert not compare_runs(store, ids, "kinetics")["samples"]


def test_quick_series_choice(tmp_path):
    point = dict(title="a", model="Dual_KWW", component="slow", plateau_mode="Zero", flags=[], flag_codes=[CODE], r2=1.)
    previews = [{**point, "workbook_id": str(i), "temperature_c": 100.+10*i, "tau_s": 900./2**i} for i in range(3)]
    store = VitriFitStore(tmp_path)
    assert not numeric_kinetics.kinetics(store, kinetic_model="Arrhenius", previews=previews)["report"]["samples"]
    used = numeric_kinetics.kinetics(store, kinetic_model="Arrhenius", previews=previews, exploratory_run_ids=["0", "1", "2"])
    assert used["report"]["qualification"] == "unqualified" and set(used["unqualified"]) == {"0", "1", "2"}
    assert {r["qualification"] for r in rows(used["csv"])} == {"unqualified"}


def test_researcher_settings_are_respected(tmp_path):
    """No model, mode or plateau is switched, whatever the data or the checks say (CP3)."""
    store = VitriFitStore(tmp_path)
    sample = store.create_sample(store.create_project("Project"), "Sample")
    curve = store.import_experiment(sample, "a.csv", b"x", [dict(source_curve_id="one", temperature_c=105., time_s=T.tolist(),
        modulus_mpa=(.2+1.8*np.exp(-(T/600)**.7)).tolist())])["curve_ids"][0]
    index = {"characteristic": 0, "fast": 1, "slow": -2}
    for model, component, plateau in [("Maxwell", "characteristic", "Zero"), ("Single_KWW", "characteristic", "Fit"),
                                      ("Single_KWW", "characteristic", "Fixed"), ("Dual_KWW", "fast", "Zero"), ("Dual_KWW", "slow", "Zero")]:
        fixed = dict(fixed_plateau_mpa=.2) if plateau == "Fixed" else {}
        saved = store.get_analysis(science.fit_saved_curve(store, curve, model, component=component, plateau_mode=plateau, **fixed)["run_id"])
        assert (saved["model"], saved["config"]["component"], saved["config"]["plateau_mode"]) == (model, component, plateau)
        assert saved["results"]["tau_s"] == saved["results"]["parameters"][index[component]]
        assert saved["results"]["r2"] is not None                    # poor fits are returned, not hidden


# ---------------------------------------------------------------- v1 desktop
@pytest.fixture
def desktop(monkeypatch):
    import streamlit as st
    from streamlit.testing.v1 import AppTest
    from can_relax.gui.tabs import tab_pub_main
    from can_relax.io import parser
    from tests import APP_PATH
    t = np.geomspace(1., 5000., 120)
    monkeypatch.setattr(parser, "parse_curve_records", lambda path: [
        {"Temp": temp, "Curve_ID": f"curve_{i}", "Data": pd.DataFrame({"Time": t, "Modulus": 2*np.exp(-(t/tau)**.6)})}
        for i, (temp, tau) in enumerate([(110, 900.), (130, 600.), (150, 300.)])])
    figures, downloads, keys = {}, {}, {}
    monkeypatch.setattr(tab_pub_main, "save_and_download",
                        lambda fig, name, *a: figures.update({name: [x.get_text() for ax in fig.axes for x in ax.texts]}))
    editor, download = st.data_editor, st.download_button

    def data_editor(*args, **kwargs):
        if str(kwargs.get("key")).startswith("kinetics_editor"):
            keys["kinetics"] = kwargs["key"]
        return editor(*args, **kwargs)

    def download_button(label, data, *args, **kwargs):
        downloads[label] = data
        return download(label, data, *args, **kwargs)
    monkeypatch.setattr(st, "data_editor", data_editor)
    monkeypatch.setattr(st, "download_button", download_button)

    def start(model="Dual_KWW", **state):
        at = AppTest.from_file(APP_PATH, default_timeout=90).run()
        at.checkbox(key="use_example_data").check().run()
        at.selectbox(key="analysis_fit_model").select(model).run()
        for key, value in state.items():
            at.session_state[key] = value
        next(b for b in at.button if "Run Analysis" in b.label).click().run()
        assert not at.exception
        return at

    def tick(at, *indices):
        at.session_state[keys["kinetics"]] = {"edited_rows": {i: {"Include": True} for i in indices}, "added_rows": [], "deleted_rows": []}
        at.run()
        assert not at.exception
    return start, tick, figures, downloads


def test_desktop_reopened_project_never_includes_unresolved_fits_by_itself(desktop):
    start, _, _, _ = desktop
    at = start(restore_kinetics_exclusions=[])                       # what an older project restores
    assert not at.session_state["kinetics_df"]["Include"].any()
    at = start(restore_kinetics_exclusions=["curve_2"], restore_kinetics_exploratory=["curve_0", "curve_1"])
    assert at.session_state["kinetics_df"]["Include"].tolist() == [True, True, False]


def test_desktop_choice_is_labelled_in_results_exports_and_project(desktop):
    from can_relax.io.project import load_project
    start, tick, figures, downloads = desktop
    at = start()
    assert not any(b.label == "Generate Mastercurve" for b in at.button)
    tick(at, 0, 1, 2)
    snapshot = at.session_state["kinetics_snapshot"]
    assert snapshot["qualification"] == "unqualified" and snapshot["fit"]
    assert any(NOTE in e.value for e in at.error)
    for name in ("Download kinetics selection CSV", "Download Arrhenius result CSV"):
        assert set(pd.read_csv(io.StringIO(downloads[name]))["Qualification"]) == {"unqualified"}
    assert SHORT_NOTE in figures["Tau_Kinetics"]
    at.checkbox(key="tts_exploratory").check().run()
    next(b for b in at.button if b.label == "Generate Mastercurve").click().run()
    assert at.session_state["master_data"]["Warning"].startswith(NOTE)
    options = load_project(downloads["Save project"])["options"]
    assert sorted(options["kinetics_exploratory"]) == ["curve_0", "curve_1", "curve_2"] and options["tts_exploratory"]
    at.button(key="prepare_report").click().run()
    assert not at.exception
    report = at.session_state["prepared_report"]
    assert json.loads(report["json"])["kinetics"]["qualification"] == "unqualified"
    html = report["html"] if isinstance(report["html"], str) else report["html"].decode()
    assert html.count(NOTE) == 2                                     # kinetics and mastercurve


def test_desktop_single_mode_is_unchanged(desktop):
    start, _, figures, _ = desktop
    at = start("Single_KWW", restore_kinetics_exclusions=[])
    assert at.session_state["kinetics_df"]["Include"].all()
    assert at.session_state["kinetics_snapshot"]["qualification"] == "not_flagged"
    assert SHORT_NOTE not in figures["Tau_Kinetics"]
    next(b for b in at.button if b.label == "Generate Mastercurve").click().run()
    assert NOTE not in at.session_state["master_data"]["Warning"]


@pytest.mark.parametrize("qualification", [None, "unqualified", "not_flagged"])
def test_desktop_comparison_asks_before_using_imported_dual_times(desktop, monkeypatch, qualification):
    import streamlit as st
    table = pd.DataFrame({"Temperature (°C)": [110., 130., 150.], "Tau 1 (s)": [9., 6., 3.], "Tau 2 (s)": [900., 600., 300.]})
    if qualification:
        table["Qualification"] = qualification
    data = table.to_csv(index=False).encode()
    real = st.file_uploader
    monkeypatch.setattr(st, "file_uploader", lambda *a, **k: io.BytesIO(data) if k.get("key") == "file_1" else real(*a, **k))
    at = desktop[0]()
    asked = qualification != "not_flagged"
    assert len(at.session_state["comparison_samples"]["sample_1"]["data"]) == (0 if asked else 3)
    if asked:
        at.checkbox(key="comp_exploratory_1").check().run()
    next(b for b in at.button if "Analyze All Samples" in b.label).click().run()
    assert not at.exception
    assert [r["Qualification"] for r in at.session_state["comparison_results"]] == ["unqualified" if asked else "not_flagged"]
    assert any(NOTE in e.value for e in at.error) == asked
