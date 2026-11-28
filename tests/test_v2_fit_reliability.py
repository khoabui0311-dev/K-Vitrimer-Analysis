"""Versioned fit evidence, pinned reviews, immutable primary fits."""
import io
import json
from zipfile import ZipFile

import numpy as np
import pytest
from fastapi.testclient import TestClient

from can_relax.core.models import PRONY
from vitrifit2.api import app, get_store
from vitrifit2.fit_reliability import EVIDENCE_VERSION, ENGINE_POLICY, review_saved_fit
from vitrifit2.persistence import VitriFitStore
from vitrifit2.science import fit_saved_curve


def make_curve(tmp_path, mode="Zero", n=400):
    store = VitriFitStore(tmp_path / "store")
    sample = store.create_sample(store.create_project("Synthetic"), "Prony")
    t = np.geomspace(.02, 800, n)
    g = 1.2*np.exp(-t/4)+.6*np.exp(-t/68)+(0.35 if mode!="Zero" else 0)
    exp = store.import_experiment(sample, "synthetic.csv", b"synthetic",
        [{"source_curve_id": "test", "temperature_c": 130,
          "time_s": t.tolist(), "modulus_mpa": g.tolist()}])
    curve = exp["curve_ids"][0]
    store.apply_region(curve, "exclude", float(t[10]), float(t[12]))
    return store, curve


@pytest.mark.parametrize("mode", ["Zero","Fixed","Fit"])
def test_evidence_and_sensitivity_preserve_primary_and_reference(tmp_path, mode):
    store, curve = make_curve(tmp_path,mode)
    fit = fit_saved_curve(store,curve,PRONY,mode,.35 if mode=="Fixed" else 0,"slow")
    run_id=fit["run_id"]
    before=store.get_analysis(run_id)
    evidence=before["results"]["reliability"]
    assert evidence["schema"]==EVIDENCE_VERSION and evidence["engine"]["policy"]==ENGINE_POLICY
    assert before["config"]["engine_identity"]==evidence["engine"]
    assert evidence["optimizer"]["attempted_starts"]==(25 if mode=="Fit" else 13)
    assert len(evidence["covariance"])==(4 if mode=="Fit" else 3)
    assert len(evidence["covariance_parameter_names"])==len(evidence["local_standard_errors"])==len(evidence["covariance"])
    assert evidence["preprocessing"]["automatic_preprocessing"] is False
    assert evidence["preprocessing"]["retained_points_before_downsampling"]==397
    np.testing.assert_allclose(before["results"]["parameters"],[2/3,4.,68.],rtol=1e-4)
    np.testing.assert_allclose(evidence["residuals_normalized"],
        np.array(before["results"]["fit_normalized_observed"])-before["results"]["fit_normalized_prediction"])
    json.dumps(before,allow_nan=False)
    review=review_saved_fit(store,run_id)
    assert review["revision_id"]==before["revision_id"]
    assert review["run_id"]==run_id and len(review["rows"])==4
    assert review["rows"][1]["Points"]>review["rows"][0]["Points"]
    for row in review["rows"]:
        assert row["Status"]=="Fitted"
        assert row["Reference time (s)"]==before["results"]["reference_time_s"]
        assert row["Reference modulus (MPa)"]==before["results"]["reference_modulus_mpa"]
        assert row["Plateau policy"]==mode
        assert row["Tau slow (s)"]==pytest.approx(68.,rel=1e-4)
    assert store.get_analysis(run_id)==before
    assert store.list_fit_reliability_reviews(run_id)==[review]


def test_stale_review_uses_pinned_mask_and_survives_restart_and_backup(tmp_path):
    store, curve=make_curve(tmp_path)
    fit=fit_saved_curve(store,curve,PRONY,component="slow")
    run_id=fit["run_id"]
    first=review_saved_fit(store,run_id)
    store.apply_region(curve,"keep",1.0,100.)
    active=store.get_curve(curve)["active_revision_id"]
    assert not store.get_analysis(run_id)["is_current"]
    second=review_saved_fit(store,run_id)
    assert first["rows"]==second["rows"]
    assert store.get_curve(curve)["active_revision_id"]==active
    assert first["id"]!=second["id"]
    reopened=VitriFitStore(store.root)
    assert reopened.list_fit_reliability_reviews(run_id)==[second,first]
    with ZipFile(io.BytesIO(reopened.export_backup_bytes())) as archive:
        archive.extractall(tmp_path/"backup")  # own generated archive, not user supplied
    restored=VitriFitStore(tmp_path/"backup")
    assert restored.list_fit_reliability_reviews(run_id)==[second,first]
    assert restored.get_analysis(run_id)["results"]==reopened.get_analysis(run_id)["results"]


def test_api_review_rejects_historical_and_non_prony_without_rewriting(tmp_path):
    store,curve=make_curve(tmp_path)
    old=store.save_analysis(curve,PRONY,"fit:"+PRONY+":slow",{},{"tau_s":68.})
    single=fit_saved_curve(store,curve,"Maxwell")["run_id"]
    new=fit_saved_curve(store,curve,PRONY,component="slow")["run_id"]
    app.dependency_overrides[get_store]=lambda:store
    try:
        with TestClient(app) as client:
            assert client.get(f"/api/analyses/{old}/reliability").json()==[]
            response=client.post(f"/api/analyses/{old}/reliability")
            assert response.status_code==422 and "Historical run" in response.json()["detail"]
            response=client.post(f"/api/analyses/{single}/reliability")
            assert response.status_code==422 and "Two-Maxwell" in response.json()["detail"]
            assert client.post("/api/analyses/missing/reliability").status_code==404
            assert client.get(f"/api/analyses/{new}").json()["results"]["reliability"]["schema"]==EVIDENCE_VERSION
            response=client.post(f"/api/analyses/{new}/reliability")
            assert response.status_code==201
            assert client.get(f"/api/analyses/{new}/reliability").json()==[response.json()]
    finally:
        app.dependency_overrides.clear()
    assert store.get_analysis(old)["results"]=={"tau_s":68.}
    assert store.list_fit_reliability_reviews(old)==[]


def test_evidence_nonfinite_covariance_becomes_null():
    from vitrifit2.fit_reliability import fit_evidence
    fit={"full_covariance":np.array([[np.inf]]),"residuals":np.array([0.]),
         "G_inf":0.,"G_inf_std":None,"plateau_mode":"Zero"}
    evidence=fit_evidence("Maxwell",{"Preprocessing":{}},fit)
    assert evidence["covariance"]==[[None]]
    assert evidence["local_standard_errors"]==[None]
    json.dumps(evidence,allow_nan=False)
