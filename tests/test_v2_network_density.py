"""Ground truth for apparent rubber elasticity, conservative screen and provenance."""
import csv
import io
import json
import sqlite3
from zipfile import ZipFile

import numpy as np
import pytest
from fastapi.testclient import TestClient

from vitrifit2.api import app, get_store
from vitrifit2.network_density import (R, build_network_estimate, get_network_estimate,
    list_network_estimates, list_network_sources, network_estimate_csv, network_trace, save_network_estimate)
from vitrifit2.persistence import VitriFitStore
from vitrifit2.rheology_workflow import analyze_rheology_csv
from vitrifit2.sample_profile import create_measurement, create_specimen
from vitrifit2.thermal_workflow import import_thermal_csv
from tests.out_of_band import edited_outside_the_app


def csv_bytes(headers, *columns):
    return (",".join(headers)+"\n"+"\n".join(",".join(str(v) for v in row) for row in zip(*columns))).encode()


@pytest.fixture
def lab(tmp_path):
    store=VitriFitStore(tmp_path/"store")
    project=store.create_project("Polymer study")
    sample=store.create_sample(project,"=sample")
    specimen=create_specimen(store,sample,"Film")
    return store,specimen


def dma(lab, *, nu=250., variation=None, loss_ratio=None, conditions=None):
    store,specimen=lab
    m=create_measurement(store,specimen,"DMA","temperature_ramp",
                         {"frequency_hz":1,"strain_percent":.1,"mode":"tension"} if conditions is None else conditions)
    temp=np.arange(80,151,10,dtype=float)
    storage=3*R*(temp+273.15)*nu/1e6
    if variation is not None:
        storage*=variation
    loss=storage*(.1 if loss_ratio is None else loss_ratio)
    aid=import_thermal_csv(store,m,"dma.csv",csv_bytes(["T","Ep","Epp"],temp,storage,loss),
        method="temperature_ramp",columns={"temperature_c":"T","storage_modulus":"Ep","loss_modulus":"Epp"},modulus_unit="MPa")
    return aid


def rheology(lab, *, nu=250., conditions=None, descending=True):
    store,specimen=lab
    m=create_measurement(store,specimen,"Rheology","frequency_sweep",
                         {"temperature_c":120,"strain_percent":.1,"mode":"shear"} if conditions is None else conditions)
    f=np.array([.1,1,10,100,1000])
    if descending:
        f=f[::-1]
    gp=np.full(len(f),R*(120+273.15)*nu/1e3)
    return analyze_rheology_csv(store,m,"rheology.csv",csv_bytes(["f","Gp","Gpp"],f,gp,.1*gp),
        method="frequency_sweep",columns={"frequency":"f","storage_modulus":"Gp","loss_modulus":"Gpp"},
        frequency_unit="Hz",modulus_unit="kPa")


def save(store,aid,lower,upper,**kwargs):
    preview=build_network_estimate(store,aid,lower,upper,**kwargs)
    return save_network_estimate(store,"@estimate",aid,lower,upper,
        expected_preview_digest=preview["preview_digest"],physically_confirmed=True,warnings_acknowledged=True,**kwargs)


def test_dma_uses_each_temperature_kelvin_and_shear_matches(lab):
    store,_=lab
    a,b=dma(lab),rheology(lab)
    p=build_network_estimate(store,a,90,140,density_g_cm3=1.2)
    trace=network_trace(store,b)
    q=build_network_estimate(store,b,trace["x"][0],trace["x"][-1],density_g_cm3=1.2)
    assert p["screen"]["status"]==q["screen"]["status"]=="candidate"
    assert p["settings"]["factor"]==3 and q["settings"]["factor"]==1
    assert p["summary"]["median_nu_mol_m3"]==pytest.approx(250)
    assert q["summary"]["median_nu_mol_m3"]==pytest.approx(250)
    assert p["summary"]["median_mc_g_mol"]==pytest.approx(4800)
    assert q["summary"]["median_mc_g_mol"]==pytest.approx(4800)
    assert [r["temperature_c"] for r in p["points"]]==list(range(90,141,10))
    assert [r["analysis_observation_index"] for r in p["points"]]==list(range(1,7))
    assert [r["temperature_c"] for r in q["points"]]==[120.]*5
    assert q["settings"]["temperature_origin"]=="recorded_measurement_conditions"
    assert [r["axis_value"] for r in q["points"]]==pytest.approx([.1,1,10,100,1000])
    assert len(list_network_sources(store))==2


def test_lack_of_density_is_not_assumed(lab):
    store,_=lab;aid=dma(lab,loss_ratio=0.)
    p=build_network_estimate(store,aid,80,150)
    assert p["summary"]["median_mc_g_mol"] is None
    assert any("No unique interior tan δ peak" in w for w in p["screen"]["warnings"])
    assert p["summary"]["mc_range_g_mol"] is None
    assert all(r["apparent_mc_g_mol"] is None for r in p["points"])


@pytest.mark.parametrize("lower,upper,kwargs",[
    (70,150,{}),(80,160,{}),(80,90,{}),(90,80,{}),(90,90,{}),
    (float("nan"),150,{}),(True,150,{}),(80,150,{"isothermal_temperature_c":120}),
    (80,150,{"density_g_cm3":0}),(80,150,{"density_g_cm3":float("inf")}),
    (80,150,{"density_g_cm3":True}),(80,150,{"density_g_cm3":100})
])
def test_invalid_window_density_or_temperature_override(lab,lower,upper,kwargs):
    store,_=lab;aid=dma(lab)
    with pytest.raises(ValueError):
        build_network_estimate(store,aid,lower,upper,**kwargs)


def test_isothermal_temperature_explicit_and_not_overridden(lab):
    store,_=lab;aid=rheology(lab,conditions={})
    trace=network_trace(store,aid);lo,hi=trace["x"][0],trace["x"][-1]
    with pytest.raises(ValueError,match="actual isothermal"):
        build_network_estimate(store,aid,lo,hi)
    p=build_network_estimate(store,aid,lo,hi,isothermal_temperature_c=120)
    assert p["settings"]["temperature_origin"]=="operator_supplied_not_in_source"
    assert p["screen"]["warnings"] and p["summary"]["median_nu_mol_m3"]==pytest.approx(250)
    aid2=rheology(lab)
    with pytest.raises(ValueError,match="override"):
        build_network_estimate(store,aid2,lo,hi,isothermal_temperature_c=130)


def test_block_loss_dominance_or_nonflat_apparent_strand_concentration(lab):
    store,_=lab
    for aid,code in [(dma(lab,loss_ratio=.1+np.array([0,0,0,1,0,0,0,0])),"loss_dominates"),
                     (dma(lab,variation=np.linspace(.5,1.5,8)),"window_variation")]:
        p=build_network_estimate(store,aid,80,150)
        assert p["screen"]["status"]=="review_required"
        assert any(w.startswith(code) for w in p["screen"]["blockers"])
        with pytest.raises(ValueError,match="fails the numerical screen"):
            save_network_estimate(store,"bad",aid,80,150,expected_preview_digest=p["preview_digest"],
                                  physically_confirmed=True,warnings_acknowledged=True)
    assert not list_network_estimates(store)


def test_settings_digest_and_explicit_confirmation(lab):
    store,_=lab;aid=dma(lab,conditions={})
    p=build_network_estimate(store,aid,80,150,density_g_cm3=1.2)
    args={"expected_preview_digest":p["preview_digest"],"physically_confirmed":True,"density_g_cm3":1.2}
    with pytest.raises(ValueError,match="acknowledge"):
        save_network_estimate(store,"test",aid,80,150,**args)
    with pytest.raises(ValueError,match="Confirm"):
        save_network_estimate(store,"test",aid,80,150,**{**args,"physically_confirmed":False})
    with pytest.raises(ValueError,match="settings changed"):
        save_network_estimate(store,"test",aid,90,150,**args,warnings_acknowledged=True)
    with pytest.raises(ValueError,match="settings changed"):
        save_network_estimate(store,"test",aid,80,150,**{**args,"density_g_cm3":1.1},warnings_acknowledged=True)
    assert not list_network_estimates(store)
    report=save_network_estimate(store,"test",aid,80,150,**args,warnings_acknowledged=True)
    assert report["confirmation"]["warnings_acknowledged"]


def test_snapshot_tamper_and_immutability(lab):
    store,_=lab;aid=dma(lab)
    report=save(store,aid,80,150)
    assert get_network_estimate(store,report["id"])==report
    with pytest.raises(sqlite3.IntegrityError,match="immutable"):
        with store._db() as db:
            db.execute("UPDATE v2_network_estimates SET name='wrong' WHERE id=?",(report["id"],))
    with pytest.raises(sqlite3.IntegrityError,match="immutable"):
        with store._db() as db:
            db.execute("DELETE FROM v2_network_estimates WHERE id=?",(report["id"],))
    with store._db() as db:
        data=json.loads(store._require(db,"v2_measurement_analyses",aid)["results_json"])
        data["storage_modulus_pa"][2]*=1.01
        with edited_outside_the_app(db,"v2_measurement_analyses"):
            db.execute("UPDATE v2_measurement_analyses SET results_json=? WHERE id=?",(json.dumps(data),aid))
    with pytest.raises(IOError,match="integrity"):
        get_network_estimate(store,report["id"])


def test_api_export_backup_corruption_and_strict_types(lab,tmp_path):
    store,_=lab;aid=dma(lab)
    app.dependency_overrides[get_store]=lambda:store
    try:
        with TestClient(app) as client:
            base="/api/network-estimates"
            assert client.get(base+"/sources").json()[0]["analysis_id"]==aid
            trace=client.get(base+"/sources/"+aid).json()
            assert trace["x"]==list(range(80,151,10))
            payload={"analysis_id":aid,"lower":80,"upper":150,"density_g_cm3":1.2}
            r=client.post(base+"/preview",json=payload)
            assert r.status_code==200,r.text
            preview=r.json()
            assert client.get(base).json()==[]
            request={**payload,"expected_preview_digest":preview["preview_digest"],
                     "physically_confirmed":True,"warnings_acknowledged":True,"name":"@estimate"}
            assert client.post(base,json={**request,"physically_confirmed":"true"}).status_code==422
            assert client.post(base,json={**request,"lower":True}).status_code==422
            assert client.post(base,json={**request,"upper":140}).status_code==422
            r=client.post(base,json=request);assert r.status_code==201,r.text
            saved=r.json();path=base+"/"+saved["id"]
            assert client.get(path+"/export.json").json()==saved
            response=client.get(path+"/export.csv")
            assert response.status_code==200 and "attachment" in response.headers["content-disposition"]
            rows=list(csv.DictReader(io.StringIO(response.text)))
            assert len(rows)==8 and all(None not in r for r in rows)
            assert rows[0]["sample"]=="'=sample" and rows[0]["estimate_name"]=="'@estimate"
            assert float(rows[0]["apparent_nu_mol_m3"])==pytest.approx(250)
            with ZipFile(io.BytesIO(store.export_backup_bytes())) as z:
                z.extractall(tmp_path/"restored")
            assert get_network_estimate(VitriFitStore(tmp_path/"restored"),saved["id"])==saved
            (store.blobs/saved["source"]["source_sha256"]).write_bytes(b"corrupt")
            for suffix in ("","/export.csv","/export.json"):
                assert client.get(path+suffix).status_code==409
            assert client.post(base,json=request).status_code==409
    finally:
        app.dependency_overrides.clear()


def test_explicit_contradictory_deformation_mode_blocks_estimate(lab):
    store,_=lab
    aid=dma(lab,conditions={"mode":"shear"})
    with pytest.raises(ValueError,match="extensional"):
        network_trace(store,aid)
    aid=rheology(lab,conditions={"mode":"tension","temperature_c":120})
    with pytest.raises(ValueError,match="shear"):
        network_trace(store,aid)


def test_preview_at_observed_peak_requires_acknowledgement(lab):
    store,_=lab
    aid=dma(lab,loss_ratio=np.array([.01,.02,.1,.4,.1,.02,.01,.01]))
    preview=build_network_estimate(store,aid,80,150)
    assert preview["screen"]["status"]=="candidate"
    assert any("tan δ peak" in w for w in preview["screen"]["warnings"])
    with pytest.raises(ValueError,match="acknowledge"):
        save_network_estimate(store,"test",aid,80,150,expected_preview_digest=preview["preview_digest"],physically_confirmed=True)


@pytest.mark.parametrize("mode",["DMA shear sandwich","DMA_shear_sandwich","torsion rectangular","TORSIONAL oscillation",
                                 "clamp: shear, tension","twisting mode"])
def test_review_composite_dma_shear_modes_block_affine_E(lab,mode):
    store,_=lab
    aid=dma(lab,conditions={"mode":mode})
    with pytest.raises(ValueError,match="extensional"):
        network_trace(store,aid)


@pytest.mark.parametrize("mode",["uniaxial tension test","3-point bending fixture","compressive oscillation",
                                 "shear and extensional","TENSILE mode","flexural fixture"])
def test_review_composite_rheology_nonshear_modes_block_G(lab,mode):
    store,_=lab
    aid=rheology(lab,conditions={"mode":mode,"temperature_c":120})
    with pytest.raises(ValueError,match="shear"):
        network_trace(store,aid)


@pytest.mark.parametrize("mode",["custom clamp",["shear"],"unknown"])
def test_unrecognized_mode_requires_review(lab,mode):
    store,_=lab
    aid=dma(lab,conditions={"mode":mode})
    p=build_network_estimate(store,aid,80,150)
    assert any("unrecognized" in w for w in p["screen"]["warnings"])
    with pytest.raises(ValueError,match="acknowledge"):
        save_network_estimate(store,"review",aid,80,150,expected_preview_digest=p["preview_digest"],physically_confirmed=True)
