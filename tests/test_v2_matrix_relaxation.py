"""Mixed material matrices: real fits, known kinetics, revision and export safety."""
import csv
import io
import math
from zipfile import ZipFile

import numpy as np
import pytest
from fastapi.testclient import TestClient

from can_relax.core.kinetics import R_GAS
from vitrifit2.api import app, get_store
from vitrifit2.material_matrix import create_material_matrix, get_material_matrix, list_material_matrices, material_matrix_csv
from vitrifit2.material_relaxation import relaxation_catalog
from vitrifit2.persistence import VitriFitStore
from vitrifit2.science import fit_saved_curve
from vitrifit2.sample_profile import create_specimen, create_measurement
from vitrifit2.thermal_workflow import import_thermal_csv


@pytest.fixture
def workspace(tmp_path):
    store=VitriFitStore(tmp_path/"data")
    sample=store.create_sample(store.create_project("Study"), "Film")
    return store,sample


def make_fit(store,sample,temp,*,model="Single_KWW",metadata=None,scale=1.,tau=None):
    if tau is None:
        tau=100*math.exp(80000/R_GAS*(1/(temp+273.15)-1/393.15))
    t=np.geomspace(.01,2000,90)
    g=scale*np.exp(-(t/tau)**(.8 if model=="Single_KWW" else 1.))
    exp=store.import_experiment(sample,f"run-{temp}.csv",f"{temp},{tau},{scale},{model}".encode(),
        [{"source_curve_id":"curve","temperature_c":temp,"time_s":t.tolist(),"modulus_mpa":g.tolist()}],
        metadata={"strain":.001,"mode":"tension"} if metadata is None else metadata)
    run=fit_saved_curve(store,exp["curve_ids"][0],model=model)
    return run["run_id"]


def create(store, ids, *, derive=True, specimen_ids=()):
    return create_material_matrix(store,"Kinetics",list(specimen_ids),[25],1,
                                  relaxation_run_ids=ids,derive_arrhenius=derive)


def tau_rows(report):
    return [r for r in report["rows"] if r["metric"].startswith("relax_fit_tau:")]


def test_real_kww_known_arrhenius_and_exact_temperature_mean_policy(workspace):
    store,sample=workspace
    ids=[make_fit(store,sample,t) for t in [100,110,120,140]]
    ids.append(make_fit(store,sample,120,scale=2.))
    m=create(store,ids)
    assert m["format"]=="vitrifit2-material-matrix-v2"
    assert all(r["status"]=="available" for r in tau_rows(m))
    assert all(s["kinetic_eligibility"]["eligible"] for s in m["sources"])
    assert len(m["kinetic_groups"])==1
    k=m["kinetic_groups"][0]
    assert k["n_distinct_temperatures"]==4 and len(k["included"])==5
    assert k["temperature_means"][2]["n_replicates"]==2
    assert k["ea_kj_mol"]==pytest.approx(80,rel=1e-5)
    assert k["r2_regression"]==pytest.approx(1)
    assert k["ea_ci95_kj_mol"][0] <= k["ea_kj_mol"] <= k["ea_ci95_kj_mol"][1]
    assert m["sources"][0]["specimen_id"] is None
    assert m["sources"][0]["measurement_conditions"]["mode"]=="tension"
    assert len(m["sources"][0]["run_sha256"])==64
    assert tau_rows(m)[0]["target_temperature_c"] is None
    assert tau_rows(m)[0]["actual_temperature_c"]==100
    # Fit tau is not a crossing relative to a truncated initial observation.
    raw=next(r for r in m["rows"] if r["metric"]=="relax_raw_1e")
    assert raw["value"] is not None and raw["value"] != tau_rows(m)[0]["value"]
    assert get_material_matrix(store,m["id"])==m


def test_groups_separate_model_condition_and_sample(workspace):
    store,sample=workspace
    other=store.create_sample(store.list_projects()[0]["id"],"Other")
    ids=[make_fit(store,sample,t) for t in (100,110,120)]
    ids.extend([make_fit(store,sample,130,model="Maxwell"),
                make_fit(store,sample,140,metadata={"strain":.01,"mode":"shear"}),
                make_fit(store,other,150)])
    m=create(store,ids)
    assert sorted([g["n_distinct_temperatures"] for g in m["kinetic_groups"]])==[1,1,1,3]
    assert sum(g["status"]=="available" for g in m["kinetic_groups"])==1
    assert len({r["metric"] for r in tau_rows(m)})==2
    m2=create(store,ids,derive=False)
    assert m2["kinetic_groups"]==[] and not m2["derive_arrhenius"]


def test_stale_outside_and_legacy_are_explicitly_excluded(workspace):
    store,sample=workspace
    ids=[make_fit(store,sample,t) for t in (100,110,120,130)]
    stale=ids[-1]
    store.apply_region(store.get_analysis(stale)["curve_id"],"exclude",.01,.015)
    outside=make_fit(store,sample,140,tau=10000)
    original=store.get_analysis(make_fit(store,sample,150))
    legacy=store.save_analysis(original["curve_id"],"Single_KWW",original["tau_definition"],{},
                               {"tau_s":20.,"r2":.98})
    m=create(store,ids+[outside,legacy])
    by_id={s["analysis_id"]:s for s in m["sources"]}
    assert by_id[stale]["kinetic_eligibility"]["reason"]=="stale_revision"
    assert by_id[outside]["kinetic_eligibility"]["reason"]=="tau_outside_window"
    assert by_id[legacy]["kinetic_eligibility"]["reason"]=="unverified_model_component"
    assert all(r["value"] is not None and r["status"]=="kinetic_excluded" for r in tau_rows(m) if r["analysis_id"] in (stale,outside,legacy))
    assert sum(len(g["included"]) for g in m["kinetic_groups"])==3
    assert sum(len(g["excluded"]) for g in m["kinetic_groups"])==3
    assert sum(g["status"]=="available" for g in m["kinetic_groups"])==1
    assert next(r for r in m["rows"] if r["analysis_id"]==outside and r["metric"]=="relax_raw_1e")["value"] is None


def test_snapshot_reopens_after_retrim_and_refit_but_detects_tampering(workspace):
    store,sample=workspace
    run=make_fit(store,sample,120)
    report=create(store,[run])
    curve=store.get_analysis(run)["curve_id"]
    store.apply_region(curve,"exclude",.01,.015)
    fit_saved_curve(store,curve)
    assert get_material_matrix(store,report["id"])==report
    m2=create(store,[run])
    assert m2["sources"][0]["kinetic_eligibility"]["reason"]=="stale_revision"
    with store._db() as db:
        db.execute("UPDATE analysis_runs SET tau_definition='changed' WHERE id=?",(run,))
    with pytest.raises(IOError,match="integrity"):
        get_material_matrix(store,report["id"])


def test_fit_revision_observations_mismatch_excluded(workspace):
    store,sample=workspace
    run=store.get_analysis(make_fit(store,sample,120))
    r=run["results"];r["fit_normalized_observed"][2]*=.5
    alternate=store.save_analysis(run["curve_id"],run["model"],run["tau_definition"],run["config"],r)
    m=create(store,[alternate])
    assert m["sources"][0]["kinetic_eligibility"]["reason"]=="fit_revision_mismatch"


def test_duplicate_curve_no_write(workspace):
    store,sample=workspace
    run=make_fit(store,sample,120)
    original=store.get_analysis(run)
    alternate=store.save_analysis(original["curve_id"],original["model"],original["tau_definition"],original["config"],original["results"])
    with pytest.raises(ValueError,match="one saved fit per measured relaxation curve"):
        create(store,[run,alternate])
    assert list_material_matrices(store)==[]


def test_mixed_catalog_api_export_backup_and_integrity(workspace,tmp_path):
    store,sample=workspace
    specimen=create_specimen(store,sample,"Film")
    m=create_measurement(store,specimen,"DMA","temperature_ramp",{"frequency_hz":1})
    dma=import_thermal_csv(store,m,"dma.csv",b"T,E,L\n20,100,5\n25,80,10\n30,40,15\n40,10,1\n",
        method="temperature_ramp",columns={"temperature_c":"T","storage_modulus":"E","loss_modulus":"L"},modulus_unit="MPa")
    ids=[make_fit(store,sample,t) for t in (100,110,120)]
    catalog=relaxation_catalog(store)
    assert len(catalog)==3 and all("results" not in c for c in catalog)
    assert catalog[0]["measurement_conditions"]["mode"]=="tension"
    app.dependency_overrides[get_store]=lambda:store
    try:
        with TestClient(app) as client:
            base="/api/material-matrices"
            assert len(client.get(base+"/sources").json())==4
            payload={"name":"Mixed","analysis_ids":[dma],"relaxation_run_ids":ids,
                     "derive_arrhenius":True,"target_temperatures_c":[25],"tolerance_c":1}
            response=client.post(base,json=payload)
            assert response.status_code==201,response.text
            report=response.json();path=base+"/"+report["id"]
            assert len(report["sources"])==4
            assert client.get(path+"/export.json").json()==report
            rows=list(csv.DictReader(io.StringIO(client.get(path+"/export.csv").text)))
            tau=next(r for r in rows if r["metric"].startswith("relax_fit_tau:"))
            assert tau["source_kind"]=="relaxation" and tau["revision_id"]
            ea=next(r for r in rows if r["metric"]=="arrhenius_ea")
            assert float(ea["value"])==pytest.approx(80,rel=1e-5)
            assert ea["source_kind"]=="kinetic_group" and ea["kinetic_group_json"]
            assert all(None not in row for row in rows)
            assert client.post(base,json={**payload,"derive_arrhenius":"true"}).status_code==422
            assert client.post(base,json={**payload,"analysis_ids":[],"relaxation_run_ids":[]}).status_code==422
            assert len(client.get(base).json())==1
            with ZipFile(io.BytesIO(store.export_backup_bytes())) as archive:
                archive.extractall(tmp_path/"restored")
            assert get_material_matrix(VitriFitStore(tmp_path/"restored"),report["id"])==report
            raw=report["sources"][1]["source_sha256"]
            (store.blobs/raw).write_bytes(b"corrupt")
            assert client.get(path+"/export.csv").status_code==409
            assert client.post(base,json=payload).status_code==409
    finally:
        app.dependency_overrides.clear()


def test_unresolved_multimode_excluded_even_with_tau_in_window(workspace):
    store,sample=workspace
    run=store.get_analysis(make_fit(store,sample,120))
    r=run["results"]; config={**run["config"],"component":"fast"}
    r["parameters"]=[.01,100.,.8,120.,.8]
    r["tau_s"]=100.
    r["flags"]=["Dual-KWW component below 5% amplitude; its time may be unresolved."]
    alternate=store.save_analysis(run["curve_id"],"Dual_KWW","fit:Dual_KWW:fast",config,r)
    m=create(store,[alternate])
    assert m["sources"][0]["kinetic_eligibility"]["reason"]=="unresolved_multimode_fit"
    assert tau_rows(m)[0]["status"]=="kinetic_excluded"


def test_stale_change_during_snapshot_save_rejects_atomically(workspace,monkeypatch):
    import vitrifit2.material_matrix as module
    store,sample=workspace
    run=make_fit(store,sample,120)
    original=module.relaxation_rows
    def change(source,analysis,revision):
        rows=original(source,analysis,revision)
        store.apply_region(analysis["curve_id"],"exclude",.01,.015)
        return rows
    monkeypatch.setattr(module,"relaxation_rows",change)
    with pytest.raises(ValueError,match="revision changed while saving"):
        create(store,[run])
    assert list_material_matrices(store)==[]
