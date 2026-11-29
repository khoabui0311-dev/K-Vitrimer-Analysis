"""Scientific ground truth and persistence for the advanced workspace."""
import csv
import io
import json
from zipfile import ZipFile

import numpy as np
import pytest
from fastapi.testclient import TestClient

from vitrifit2.advanced_relaxation import build_spectrum, build_tts, _overlap, advanced_csv
from vitrifit2.api import app, get_store
from vitrifit2.persistence import VitriFitStore
from vitrifit2.science import fit_saved_curve


def dataset(tmp_path):
    store = VitriFitStore(tmp_path/"library")
    project = store.create_project("Synthetic benchmark")
    sample = store.create_sample(project, "Simple Maxwell")
    reduced = np.geomspace(.02, 100, 320)
    curves = []
    for i, (temp, tau, amp) in enumerate([(100, 40, 3), (120, 10, 2), (140, 2.5, 1), (120, 8, 2)]):
        t = reduced*tau
        g = amp*np.exp(-reduced/10)  # actual tau = tau*10
        curves.append({"source_curve_id":str(i), "temperature_c":temp,
                       "time_s":t.tolist(), "modulus_mpa":g.tolist()})
    ids = store.import_experiment(sample,"synthetic.csv",b"synthetic",curves)["curve_ids"]
    # Mask a broad INTERNAL interval; preserve the reference row.
    t = np.array(curves[0]["time_s"])
    store.apply_region(ids[0],"exclude",float(t[80]),float(t[145]))
    runs = [fit_saved_curve(store,c,"Maxwell")["run_id"] for c in ids]
    return store, ids, runs


def test_tts_shift_convention_replicates_overlap_and_absolute_modulus(tmp_path):
    store, ids, runs = dataset(tmp_path)
    report = build_tts(store,runs,runs[1])
    assert report["schema"] == "v2-tts-1"
    assert report["settings"]["reference_temperature_c"] == 120
    assert report["settings"]["reference_tau_s"] == pytest.approx(100,rel=1e-5)
    assert len(report["curves"]) == 4
    assert len(report["overlaps"]) == 6
    np.testing.assert_allclose([c["shift_factor"] for c in report["curves"]], [4,1,.25,.8], rtol=1e-5)
    for c in report["curves"]:
        np.testing.assert_allclose(c["shifted_time_s"],np.asarray(c["time_s"])/c["shift_factor"])
        assert c["modulus"][0] == 1
    gap_pair=next(v for v in report["overlaps"] if v["run_a"]==runs[0] and v["run_b"]==runs[1])
    assert gap_pair["supported_fraction"] < .9
    assert gap_pair["relative_rmse"] < 1e-5
    assert len(report["master_time_s"]) == sum(s["retained_points"] for s in report["sources"])
    assert np.all(np.diff(report["master_time_s"]) >= 0)
    absolute = build_tts(store,runs,runs[1],"absolute")
    for curve, meta in zip(absolute["curves"],absolute["sources"]):
        data=store.get_curve_revision(meta["curve_id"],meta["revision_id"])
        assert curve["modulus"] == np.asarray(data["modulus_mpa"])[data["mask"]].tolist()
    assert absolute["overlaps"][0]["relative_rmse"] > .1
    json.dumps(report, allow_nan=False)


def test_tts_input_rejections_are_not_silent(tmp_path):
    store, ids, runs = dataset(tmp_path)
    with pytest.raises(ValueError,match="distinct saved"):
        build_tts(store,[runs[0], runs[0]],runs[0])
    with pytest.raises(ValueError,match="explicit reference"):
        build_tts(store,runs[:2],runs[3])
    with pytest.raises(ValueError,match="distinct temperatures"):
        build_tts(store,[runs[1],runs[3]],runs[1])
    duplicate=fit_saved_curve(store,ids[0],"Maxwell")["run_id"]
    with pytest.raises(ValueError,match="one analysis run"):
        build_tts(store,[runs[0],runs[1],duplicate],runs[0])
    other_model=fit_saved_curve(store,ids[1],"Single_KWW")["run_id"]
    with pytest.raises(ValueError,match="same model"):
        build_tts(store,[runs[0],other_model],runs[0])
    other_plateau=fit_saved_curve(store,ids[1],"Maxwell","Fit")["run_id"]
    with pytest.raises(ValueError,match="plateau policy"):
        build_tts(store,[runs[0],other_plateau],runs[0])
    src=store.get_analysis(runs[1])
    bad=store.save_analysis(ids[1],src["model"],src["tau_definition"],src["config"],
                            {**src["results"],"flag_codes":["tau_outside_window"]})
    with pytest.raises(ValueError,match="in-window tau"):
        build_tts(store,[runs[0],bad],runs[0])
    # A different sample is never implicitly combined.
    sample = store.create_sample(store.list_projects()[0]["id"],"Other material")
    data=store.get_curve(ids[0])
    other=store.import_experiment(sample,"other.csv",b"other",
        [{"source_curve_id":"other","temperature_c":180,
          "time_s":data["time_s"],"modulus_mpa":data["modulus_mpa"]}])["curve_ids"][0]
    different=fit_saved_curve(store,other,"Maxwell")["run_id"]
    with pytest.raises(ValueError,match="one sample"):
        build_tts(store,[runs[0],different],runs[0])


def test_overlap_no_extrapolation_and_no_interpolation_across_masks():
    i=np.arange(3)
    a=(np.array([1.,2.,3.]),np.array([1.,.8,.5]),i)
    b=(np.array([4.,5.,8.]),np.array([1.,.8,.5]),i)
    assert _overlap(a,b)["relative_rmse"] is None
    c=(a[0],a[1],np.array([0,2,4]))  # all isolated points: no supported interval
    assert _overlap(a,c)["relative_rmse"] is None


def test_spectrum_mpa_reconstruction_nonnegative_and_regularization(tmp_path):
    store, ids, runs = dataset(tmp_path)
    primary=store.get_analysis(runs[1])
    report=build_spectrum(store,runs[1],80,.0001)
    assert report["schema"]=="v2-spectrum-1"
    assert len(report["tau_s"])==80
    assert min(report["modal_weights_mpa"])>=0
    assert report["estimated_plateau_mpa"]==0
    assert report["relative_rmse"] < .005
    assert report["settings"]["solver"] == "scipy_nnls_augmented_v1"
    assert report["solver_diagnostics"]["relative_kkt_violation"] <= report["solver_diagnostics"]["kkt_tolerance"]
    assert report["weighted_geometric_tau_s"]==pytest.approx(100,rel=.12)
    t=np.array(report["time_s"]); tau=np.array(report["tau_s"])
    predicted=np.exp(-t[:,None]/tau[None,:]) @ report["modal_weights_mpa"]
    np.testing.assert_allclose(predicted,report["reconstructed_mpa"],rtol=1e-10)
    np.testing.assert_allclose(np.array(report["observed_mpa"])-predicted,report["residual_mpa"])
    assert report["total_modal_weight_mpa"]==pytest.approx(2,rel=.02)
    assert any(report["within_observed_time_window"]) and not all(report["within_observed_time_window"])
    alternate=build_spectrum(store,runs[1],40,.01,True)
    assert alternate["estimated_plateau_mpa"]>0
    assert len(alternate["modal_weights_mpa"])==40
    assert store.get_analysis(runs[1])==primary
    json.dumps(report,allow_nan=False)


def test_api_sessions_csv_stale_pinned_backup(tmp_path):
    store, ids, runs = dataset(tmp_path)
    primary=[store.get_analysis(r) for r in runs]
    app.dependency_overrides[get_store]=lambda:store
    try:
        with TestClient(app) as client:
            base="/api/advanced-relaxation"
            assert client.get(base).json()==[]
            body={"name":"Synthetic TTS","run_ids":runs,"reference_run_id":runs[1]}
            response=client.post(base+"/tts",json=body)
            assert response.status_code==201,response.text
            tts=response.json()
            assert tts["stale_run_ids"]==[]
            assert client.post(base+"/tts",json={**body,"reference_run_id":"missing"}).status_code==422
            response=client.post(base+"/spectrum",json={"name":"Spectrum","run_id":runs[1],"alpha":.001,"modes":40})
            assert response.status_code==201,response.text
            spec=response.json()
            assert len(client.get(base).json())==2
            assert "report" not in client.get(base).json()[0]
            assert client.get(base+"/absent").status_code==404
            for session,sections in [(tts,["points","overlap"]),(spec,["points","weights"])]:
                for section in sections:
                    url=base+"/"+session["id"]+"/csv?section="+section
                    result=client.get(url)
                    assert result.status_code==200
                    assert result.text==advanced_csv(session,section)
                    assert len(list(csv.DictReader(io.StringIO(result.text))))>0
                assert client.get(base+"/"+session["id"]+"/csv?section=other").status_code==422
            assert [store.get_analysis(r) for r in runs]==primary
            store.apply_region(ids[1],"keep",1,500)
            for session in [tts,spec]:
                reopened=client.get(base+"/"+session["id"]).json()
                assert reopened["stale_run_ids"]==[runs[1]]
                assert reopened["report"]==session["report"]
            assert build_tts(store,runs,runs[1])==tts["report"]
            assert build_spectrum(store,runs[1],40,.001)==spec["report"]
    finally:
        app.dependency_overrides.clear()
    with ZipFile(io.BytesIO(store.export_backup_bytes())) as archive:
        archive.extractall(tmp_path/"restored")
    restored=VitriFitStore(tmp_path/"restored")
    for session in [tts,spec]:
        assert restored.get_advanced_relaxation(session["id"])["report"]==session["report"]
        assert restored.get_advanced_relaxation(session["id"])["stale_run_ids"]==[runs[1]]


def test_tts_zero_time_and_provenance_mismatch(tmp_path):
    store = VitriFitStore(tmp_path/"library")
    sample = store.create_sample(store.create_project("Synthetic"),"Zero time")
    t=np.r_[0.,np.geomspace(.02,200.,160)]
    ids=store.import_experiment(sample,"zero.csv",b"zero",
        [{"source_curve_id":str(i),"temperature_c":temp,"time_s":t.tolist(),
          "modulus_mpa":np.exp(-t/tau).tolist()}
         for i,(temp,tau) in enumerate([(100,20),(120,5)])])["curve_ids"]
    runs=[fit_saved_curve(store,c,"Maxwell")["run_id"] for c in ids]
    result=build_tts(store,runs,runs[0])
    assert result["curves"][0]["shifted_time_s"][0]==0
    assert result["curves"][1]["shifted_time_s"][0]==0
    assert result["master_time_s"][:2]==[0,0]
    assert build_spectrum(store,runs[0],30,.01)["time_s"][0]==0
    original=store.get_analysis(runs[1])
    bad_result={**original["results"]}
    bad_result["fit_normalized_observed"]=list(bad_result["fit_normalized_observed"])
    bad_result["fit_normalized_observed"][5]+=.01
    bad=store.save_analysis(ids[1],"Maxwell",original["tau_definition"],original["config"],bad_result)
    with pytest.raises(ValueError,match="observations do not match"):
        build_tts(store,[runs[0],bad],runs[0])
    with pytest.raises(ValueError, match="10–100"):
        build_spectrum(store,runs[0],2,.001)
    with pytest.raises(ValueError, match="regularization"):
        build_spectrum(store,runs[0],30,0)


def test_tts_total_point_budget_rejects_without_mutation(tmp_path,monkeypatch):
    from vitrifit2 import advanced_relaxation
    store,ids,runs=dataset(tmp_path)
    before=[store.get_analysis(r) for r in runs]
    monkeypatch.setattr(advanced_relaxation,"MAX_TTS_TOTAL_POINTS",500)
    with pytest.raises(ValueError,match="500 retained points"):
        build_tts(store,runs,runs[1])
    assert store.list_advanced_relaxation()==[]
    assert [store.get_analysis(r) for r in runs]==before
