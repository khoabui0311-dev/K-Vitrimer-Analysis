"""Regression tests for the recovered mechanical studio and its VitriFit mount."""
import pytest
from fastapi.testclient import TestClient
from vitrifit_dma import dataio, engine, tensile
from vitrifit_dma.workspace import Workspace
from vitrifit2.api import app

OPTIONS = {"encoding": "utf-8", "delimiter": ",", "decimal": ".", "skip_lines": 0, "header_rows": 1}


def test_contradictory_dma_units_rejected():
    raw = b"Temperature (C),E' (MPa),E'' (Pa)\n20,10,1\n30,9,2\n40,8,2\n50,7,1\n"
    with pytest.raises(engine.DMAError, match="declares"):
        dataio.import_trace(raw, filename="dma.csv", sample_id="D", label="D",
                            mapping={"temperature": 0, "storage": 1, "loss": 2},
                            units={"temperature": "°C", "modulus": "MPa"}, options=OPTIONS)


def test_tensile_header_units_case_sensitive_and_wrong_percent_refused():
    raw = b"Stress (mPa),Strain (%)\n0,0\n1,1\n2,2\n"
    with pytest.raises(engine.DMAError, match="declares"):
        dataio.import_tensile(raw, filename="t.csv", sample_id="T", label="T",
                              mapping={"stress": 0, "strain": 1},
                              units={"stress": "MPa", "strain": "%"}, options=OPTIONS, geometry={})
    with pytest.raises(engine.DMAError, match="declares"):
        dataio.import_tensile(raw.replace(b"mPa", b"MPa"), filename="t.csv", sample_id="T", label="T",
                              mapping={"stress": 0, "strain": 1},
                              units={"stress": "MPa", "strain": "mm/mm"}, options=OPTIONS, geometry={})


@pytest.mark.parametrize("strain_measure,stress_measure", [("engineering","engineering"),("true","engineering"),
                                                          ("engineering","true"),("true","true")])
def test_toughness_is_engineering_work_density_in_every_display_mode(strain_measure, stress_measure):
    trace = tensile.build_trace(sample_id="T", label="T", row_ids=["a","b","c"],
                                strain=[0,.5,1], stress=[0,5,10], strain_unit="mm/mm",
                                strain_measure=strain_measure, stress_measure=stress_measure)
    result = tensile.toughness(trace, "c")
    assert result["value"] == pytest.approx(5e6)
    assert result["basis"] == "engineering stress–engineering strain"
    assert tensile.analyze(trace, {})["calculation"]["strain_measure"] == strain_measure


def test_exclusion_applies_to_groups_figures_and_representatives():
    ws = Workspace()
    ws.load_demo()
    ws.set_groups(True, ws.groups)
    ws.update_meta("Film A-1", included=False)
    assert all("Film A-1" not in g["samples"] for g in ws.group_summaries() if g["samples"])
    ts = ws.tensile
    ts.set_groups(True, ts.groups)
    excluded = ts.representatives()[0]["used"]
    ts.update_meta(excluded, included=False)
    assert ts.representatives()[0]["used"] != excluded
    assert all(excluded not in g["samples"] for g in ts.group_summaries() if g["samples"])
    ts.set_figure_format({"template": "T4"})
    samples, groups = ts.figure_inputs()
    assert excluded not in [s["sample_id"] for s in samples]
    assert all(excluded not in g["members"] for g in groups)


def test_studio_mount_and_restricted_alpha(monkeypatch):
    with TestClient(app) as client:
        monkeypatch.setenv("VITRIFIT2_PROFILE", "alpha")
        assert client.get("/api/mechanical-studio/").status_code == 404
        assert client.post("/api/mechanical-studio/api/demo", json={}).status_code == 404
        monkeypatch.setenv("VITRIFIT2_PROFILE", "full")
        assert client.get("/api/mechanical-studio/").status_code == 200
        assert client.get("/api/mechanical-studio/app.js").status_code == 200
        assert client.post("/api/mechanical-studio/api/demo", json={}).status_code == 200
        state = client.get("/api/mechanical-studio/api/state").json()
        assert len(state["tensile"]["samples"]) == 6
        assert client.post("/api/mechanical-studio/api/new", json={}, headers={"Origin":"http://evil.test"}).status_code == 403
        assert client.post("/api/mechanical-studio/api/new", json={}).status_code == 200


def test_new_research_tensile_record_available_for_publication_and_matrix(tmp_path):
    from vitrifit2.persistence import VitriFitStore
    from vitrifit2.sample_profile import create_specimen, create_measurement
    from vitrifit2.tensile_workflow import import_tensile_csv
    from vitrifit2.material_publication import list_material_sources, load_material_source, material_panel
    from vitrifit2.material_matrix import create_material_matrix
    store = VitriFitStore(tmp_path)
    sample = store.create_sample(store.create_project("P"), "Film")
    mid = create_measurement(store, create_specimen(store, sample, "A"), "Tensile", "tensile_test")
    aid = import_tensile_csv(store, mid, "t.csv", b"extension,load\n0,0\n.01,1\n.02,2\n.03,3\n.04,4\n.05,5\n",
                             columns={"displacement_mm":"extension","force_n":"load"},
                             gauge_length_mm=10, width_mm=2, thickness_mm=1)
    assert aid in [s["analysis_id"] for s in list_material_sources(store)]
    src = load_material_source(store, aid)
    assert src["algorithm_version"] == "tensile_csv_studio_compat_v2"
    assert material_panel("tensile_engineering", [src])

    assert create_material_matrix(store, "Tensile comparison", [aid], [25.0], 0.5)["rows"]


def test_shared_dma_peak_and_onset_against_baseline():
    import numpy as np
    from vitrifit2 import thermal_analysis as baseline
    t = np.arange(20., 141., 5.)
    ep = 10 ** np.where(t < 80, 9. - .001*(t-20), 8.94 - .05*(t-80))
    tan = np.exp(-((t-95)/15)**2)
    tr = engine.build_trace(sample_id="T", label="T", row_ids=list(range(len(t))),
                            temperature=t.tolist(), storage=ep.tolist(), loss=(ep*tan).tolist(),
                            modulus_unit="Pa")
    common = dict(row_start=0, row_end=len(t)-1, direction="heating")
    g = dict(row_start=1,row_end=7,direction="heating")
    trans = dict(row_start=13,row_end=18,direction="heating")
    base = baseline.analyze_dma_window(t, ep, ep*tan, modulus_unit="Pa", **common,
                                       reversal_threshold_c=2.,
                                       onset_windows={name: {k:w[k] for k in ("row_start","row_end")}
                                                      for name,w in (("glassy",g),("transition",trans))})
    assert engine.tan_delta_peak(tr, common, 2.)["value"] == base["tan_delta_peak"]["temperature_c"]
    assert engine.loss_modulus_peak(tr, common, 2.)["value"] == base["loss_modulus_peak"]["temperature_c"]
    onset = engine.storage_modulus_onset(tr,g,trans,2.)
    assert onset["valid"] and base["storage_modulus_onset"]["valid"]
    assert onset["value"] == pytest.approx(base["storage_modulus_onset"]["onset_temperature_c"], abs=1e-8)


def test_figure_csv_preserves_provenance_and_f4_quantities():
    import csv
    import io
    from vitrifit_dma import figures
    ws = Workspace()
    ws.load_demo()
    ws.set_groups(True, ws.groups)
    samples, groups = ws.figure_inputs()
    rows = list(csv.DictReader(io.StringIO(figures.plotted_data_csv(samples, {"template":"F4"}, groups))))
    assert any(r["kind"] == "group" for r in rows)
    assert all(r["input_sha256"] and r["definition_id"] for r in rows if r["kind"] == "specimen")
    tsamples, _ = ws.tensile.figure_inputs()
    rows = list(csv.DictReader(io.StringIO(figures.plotted_data_csv(tsamples, {"template":"T1"}))))
    assert rows and rows[0]["input_sha256"] and rows[0]["stress_measure"] == "engineering"
