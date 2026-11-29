"""Portable layout templates are data-free and can be rebound to new sources."""
import io
import json
from zipfile import ZipFile

import numpy as np
import pytest
from fastapi.testclient import TestClient
from vitrifit2.api import app,get_store
from vitrifit2.figure_composer import normalize_design,render_composition
from vitrifit2.persistence import VitriFitStore
from vitrifit2.science import fit_saved_curve


def test_portable_template_strips_source_data_validates_and_roundtrips(tmp_path):
    store=VitriFitStore(tmp_path/"workspace")
    design={"columns":2,"panels":[
        {"kind":"kinetics","run_ids":["PRIVATE_RUN"],"windows":{"PRIVATE_SAMPLE":[90,120]},
         "legend_position":"lower left"},
        {"kind":"tts","session_ids":["PRIVATE_SESSION"],"legend":False},
        {"kind":"dma_storage","measurement_analysis_ids":["PRIVATE_MEASUREMENT"],"material_yscale":"log"},
        {"kind":"tensile_engineering"}],
        "style":{"pub_preset":"ACS/RSC Double-Column (170 x 140 mm)",
                 "pub_relfont_family":"DejaVu Sans","pub_rel_lbl_sz":10,
                 "private_sample_name":"PRIVATE_NAME"}}
    app.dependency_overrides[get_store]=lambda:store
    try:
        with TestClient(app) as client:
            base="/api/figure-templates"
            assert client.get(base).json()==[]
            response=client.post(base,json={**design,"name":"Reusable thermal layout"})
            assert response.status_code==201,response.text
            item=response.json()
            assert item["design"]["panels"][0]["legend_position"]=="lower left"
            assert item["design"]["panels"][2]["material_yscale"]=="log"
            assert item["design"]["style"]["pub_rel_lbl_sz"]==10
            assert "PRIVATE" not in json.dumps(item)
            for panel in item["design"]["panels"]:
                assert panel["run_ids"]==panel["session_ids"]==panel["measurement_analysis_ids"]==[]
                assert panel["windows"]=={}
            exported=client.get(base+"/"+item["id"]+"/export")
            assert exported.status_code==200
            assert exported.headers["content-disposition"].startswith("attachment")
            payload=exported.json()
            assert payload["format"]=="vitrifit-layout-template" and payload["version"]==1
            assert set(payload)=={"format","version","name","design"}
            imported=client.post(base+"/import",json=payload)
            assert imported.status_code==201
            assert imported.json()["id"]!=item["id"] and imported.json()["design"]==item["design"]
            assert client.post(base+"/import",json={**payload,"version":99}).status_code==422
            assert client.post(base+"/import",json={**payload,"format":"vitrifit-analysis-manifest"}).status_code==422
            assert client.post(base,json={**design,"name":"bad","columns":3,
                       "panels":[{"kind":"kinetics"}]}).status_code==422
            assert len(client.get(base).json())==2
            assert "design" not in client.get(base).json()[0]
            assert client.get(base+"/missing").status_code==404
            # Applying a source-free template is intentionally not renderable
            # until new measured sources are explicitly selected.
            assert client.post("/api/figure-compositions/preview",json=item["design"]).status_code==422
    finally:
        app.dependency_overrides.clear()
    with ZipFile(io.BytesIO(store.export_backup_bytes())) as archive:
        archive.extractall(tmp_path/"restored")
    restored=VitriFitStore(tmp_path/"restored")
    assert restored.get_figure_template(item["id"])==item


def test_template_rebind_and_render_independent_source(tmp_path):
    store=VitriFitStore(tmp_path/"workspace")
    template=store.save_figure_template("One panel",
       {"columns":1,"panels":[{"kind":"relaxation","run_ids":["old-private-run"],
                              "modulus":"absolute","legend":False}],
        "style":{"pub_preset":"ACS/RSC Single-Column (85 x 75 mm)"}})
    assert template["design"]["panels"][0]["run_ids"]==[]
    sample=store.create_sample(store.create_project("New project"),"New material")
    t=np.geomspace(.02,200,60)
    cs=store.import_experiment(sample,"synthetic.csv",b"synthetic",
        [{"source_curve_id":"new","temperature_c":120,"time_s":t.tolist(),
          "modulus_mpa":(2*np.exp(-t/20)).tolist()}])["curve_ids"]
    run=fit_saved_curve(store,cs[0],"Maxwell")["run_id"]
    design=template["design"]
    design["panels"][0]["run_ids"]=[run]
    png,_,_,manifest=render_composition(store,design)
    assert len(png)>1000 and manifest["run_ids"]==[run]
    assert store.get_figure_template(template["id"])["design"]["panels"][0]["run_ids"]==[]
    # Normal, non-template design validation continues to enforce real IDs.
    with pytest.raises(ValueError,match="distinct sources"):
        normalize_design(store.get_figure_template(template["id"])["design"])
