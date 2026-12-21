"""CX-52: tagged immutable thermal windows in multi-panel publication."""
import hashlib
import io
from copy import deepcopy

import numpy as np
import pytest
from PIL import Image
from fastapi.testclient import TestClient

from vitrifit2.api import app, get_store
from vitrifit2.material_publication import (
    WORKSPACE_SOURCE_PREFIX, list_material_sources, load_material_source, material_panel,
)
from vitrifit2.persistence import VitriFitStore
from vitrifit2.sample_profile import create_measurement, create_specimen
from vitrifit2.thermal_workflow import (
    attach_thermal_workspace_file, create_thermal_workspace_analysis, import_thermal_csv,
)


def tag(record):
    return WORKSPACE_SOURCE_PREFIX + record["analysis_id"]


@pytest.fixture
def workspace(tmp_path):
    store = VitriFitStore(tmp_path/"library")
    project = store.create_project("Synthetic")
    specimens = [create_specimen(store, store.create_sample(project, name), "Film")
                 for name in ("A", "B")]
    dma, dma_other = [create_measurement(store, spec, "DMA", "temperature_ramp")
                      for spec in specimens]
    dsc, dsc_other = [create_measurement(store, spec, "DSC", "calorimetry")
                      for spec in specimens]
    # DMA is allowed to contain small reversals/repeated temperatures; preserve them.
    temperatures = [120, 110, 110, 111, 100, 90, 80, 70, 60]
    raw = ("T,E,L\n"+"\n".join(f"{t},{i+1},{i}" for i,t in enumerate(temperatures))).encode()
    cols = dict(temperature_c="T", storage_modulus="E", loss_modulus="L")
    file = attach_thermal_workspace_file(store, dma, "cooling.csv", raw)["file_id"]
    cfg = dict(columns=cols, reversal_threshold_c=5, modulus_unit="GPa")
    cooling = create_thermal_workspace_analysis(store, dma, file, **cfg, label="Cooling window",
                 window=dict(row_start=0,row_end=8,direction="cooling"))
    child = create_thermal_workspace_analysis(store, dma, file, **cfg, parent_id=cooling["analysis_id"],
                 window=dict(row_start=1,row_end=7,direction="cooling"))
    heating_raw = b"T,E,L\n20,1,0.2\n30,2,0.2\n40,3,0.2\n50,4,0.2\n60,5,0.2\n70,6,0.2\n80,7,0.2\n"
    legacy = import_thermal_csv(store, dma_other, "heating.csv", heating_raw, method="temperature_ramp",
                               columns=cols, modulus_unit="MPa")
    dsc_raw = b"T,Q\n120,-1\n110,-2\n100,-3\n90,-4\n80,-5\n70,-6\n60,-7\n"
    dcols = dict(temperature_c="T",heat_flow="Q")
    dfile = attach_thermal_workspace_file(store, dsc, "dsc-cool.csv", dsc_raw)["file_id"]
    heat = create_thermal_workspace_analysis(store,dsc,dfile,columns=dcols,reversal_threshold_c=5,
            heat_flow_unit="W",window=dict(row_start=0,row_end=6,direction="cooling"))
    dfile2 = attach_thermal_workspace_file(store,dsc_other,"dsc-mass.csv",dsc_raw)["file_id"]
    mass = create_thermal_workspace_analysis(store,dsc_other,dfile2,columns=dcols,reversal_threshold_c=5,
            heat_flow_unit="mW/mg",window=dict(row_start=0,row_end=6,direction="cooling"))
    return store, cooling, child, legacy, heat, mass, raw


def test_native_units_order_and_namespace(workspace):
    store, cooling, child, legacy, heat, mass, _ = workspace
    assert [r["analysis_id"] for r in list_material_sources(store)] == [legacy]
    catalog = list_material_sources(store, include_workspace=True)
    by_id = {r["analysis_id"]:r for r in catalog}
    assert set(by_id) == {legacy, tag(cooling), tag(child), tag(heat), tag(mass)}
    assert by_id[tag(child)]["parent_id"] == cooling["analysis_id"]
    assert by_id[tag(cooling)]["label"] == "Cooling window"
    assert all("results" not in r and "config_json" not in r for r in catalog)
    with pytest.raises(KeyError):
        load_material_source(store,cooling["analysis_id"])
    with pytest.raises(KeyError):
        load_material_source(store,WORKSPACE_SOURCE_PREFIX+legacy)
    src = load_material_source(store,tag(cooling))
    assert src["workspace_analysis_id"] == cooling["analysis_id"]
    assert src["physical_rows"] == list(range(2,11))
    for kind,key,factor in [("dma_storage","storage_modulus_pa",1e-6),
                            ("dma_loss","loss_modulus_pa",1e-6),("dma_tan_delta","tan_delta",1)]:
        out = material_panel(kind,[src,load_material_source(store,legacy)])
        np.testing.assert_array_equal(out["xs"][0],cooling["results"]["temperature_c"])
        np.testing.assert_array_equal(out["ys"][0],np.array(cooling["results"][key])*factor)
        assert any("no sorting" in s for s in out["limitations"])
    assert material_panel("dma_loss",[src])["yscale"] == "linear"
    with pytest.raises(ValueError,match="non-positive"):
        material_panel("dma_loss",[src],"log")
    with pytest.raises(ValueError,match="one saved analysis"):
        material_panel("dma_storage",[src,load_material_source(store,tag(child))])
    q = load_material_source(store,tag(heat))
    qs = material_panel("dsc_heat_flow",[q])
    np.testing.assert_array_equal(qs["xs"][0],heat["results"]["temperature_c"])
    np.testing.assert_array_equal(qs["ys"][0],np.array(heat["results"]["heat_flow"])*1000)
    assert qs["ylabel"] == "Heat flow (mW)"
    m = load_material_source(store,tag(mass))
    assert material_panel("dsc_heat_flow",[m])["ylabel"] == "Heat flow (W/g)"
    with pytest.raises(ValueError, match="mass-normalized"):
        material_panel("dsc_heat_flow",[q,m])
    with pytest.raises(ValueError, match="requires saved DMA"):
        material_panel("dma_storage",[q])


def test_tagged_figure_api_links_frozen_exports_and_refusal(workspace):
    store, cooling, child, legacy, heat, _, raw = workspace
    design = {"columns":2,"panels":[
        {"kind":"dma_storage","measurement_analysis_ids":[tag(cooling),legacy]},
        {"kind":"dsc_heat_flow","measurement_analysis_ids":[tag(heat)]}]}
    old_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_store] = lambda: store
    try:
        with TestClient(app) as client:
            base = "/api/figure-compositions"
            catalog = client.get(base+"/material-sources").json()
            assert tag(cooling) in {s["analysis_id"] for s in catalog}
            matrix = client.get("/api/material-matrices/sources").json()
            assert tag(cooling) not in {s.get("analysis_id") for s in matrix}
            assert client.post(base+"/preview",json=design).status_code == 200
            res = client.post(base,json={**design,"name":"Cooling and heating"})
            assert res.status_code == 201,res.text[:1000]
            saved = res.json()
            fid = saved["id"]
            assert saved["design"]["panels"][0]["measurement_analysis_ids"] == [tag(cooling),legacy]
            assert saved["provenance"]["panels"][0]["sources"][0]["window"] == cooling["results"]["window"]
            assert saved["provenance"]["panels"][0]["sources"][0]["source_sha256"] == hashlib.sha256(raw).hexdigest()
            with store._db() as db:
                assert {r[0] for r in db.execute("SELECT analysis_id FROM figure_composition_thermal_windows WHERE figure_id=?",(fid,))} == {cooling["analysis_id"],heat["analysis_id"]}
                assert [r[0] for r in db.execute("SELECT analysis_id FROM figure_composition_measurements WHERE figure_id=?",(fid,))] == [legacy]
                assert list(db.execute("PRAGMA foreign_key_check")) == []
            before = client.get(base+f"/{fid}/export?fmt=png")
            assert before.status_code == 200
            svg = client.get(base+f"/{fid}/export?fmt=svg")
            assert svg.status_code == 200 and b"cooling" in svg.content
            # A further immutable child does not change the pinned figure.
            cfg = deepcopy(cooling["config"])
            new = create_thermal_workspace_analysis(store,cooling["measurement_id"],cooling["file_id"],
                 columns=cfg["columns"], reversal_threshold_c=5,modulus_unit="GPa",
                 parent_id=child["analysis_id"],window=dict(row_start=2,row_end=8,direction="cooling"))
            assert new["analysis_id"] != child["analysis_id"]
            again = client.get(base+f"/{fid}/export?fmt=png")
            with Image.open(io.BytesIO(before.content)) as a, Image.open(io.BytesIO(again.content)) as b:
                np.testing.assert_array_equal(np.asarray(a),np.asarray(b))
            assert client.get(base+f"/{fid}").json() == saved
            template=store.save_figure_template("No sources",saved["design"])
            assert all(p["measurement_analysis_ids"] == [] for p in template["design"]["panels"])
            bad = {"columns":1,"panels":[{"kind":"dma_storage","measurement_analysis_ids":[tag(cooling),tag(child)]}]}
            assert client.post(base,json={**bad,"name":"Bad"}).status_code == 422
            bad["panels"][0]["measurement_analysis_ids"] = [cooling["analysis_id"]]
            assert client.post(base+"/preview",json=bad).status_code == 404
            (store.blobs/hashlib.sha256(raw).hexdigest()).write_bytes(b"tampered")
            assert client.get(base+f"/{fid}/export?fmt=png").status_code == 409
            assert client.post(base+"/preview",json=design).status_code == 409
            assert client.post(base,json={**design,"name":"Corrupt"}).status_code == 409
            assert len(client.get(base).json()) == 1
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(old_overrides)
