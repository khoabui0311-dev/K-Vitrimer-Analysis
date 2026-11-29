"""Read-only material panels from pinned specimen analyses, actual export + backup."""
import io
from zipfile import ZipFile

import numpy as np
import pytest
from PIL import Image
from fastapi.testclient import TestClient

from vitrifit2.api import app,get_store
from vitrifit2.figure_composer import render_composition
from vitrifit2.material_publication import load_material_source,material_panel,list_material_sources
from vitrifit2.persistence import VitriFitStore
from vitrifit2.sample_profile import create_measurement,create_specimen
from vitrifit2.thermal_workflow import import_thermal_csv
from vitrifit2.tensile_workflow import import_tensile_csv


def csv_bytes(headers, *cols):
    return (",".join(headers)+"\n"+"\n".join(",".join(str(v) for v in row) for row in zip(*cols))).encode()


@pytest.fixture
def library(tmp_path):
    store=VitriFitStore(tmp_path/"workspace")
    project=store.create_project("Synthetic")
    records=[]
    for i,name in enumerate(["Material A","Material B"]):
        sample=store.create_sample(project,name)
        specimen=create_specimen(store,sample,"Specimen 1")
        dma=create_measurement(store,specimen,"DMA","temperature_ramp",{"frequency_hz":1,"heating_rate_c_min":3})
        dsc=create_measurement(store,specimen,"DSC","calorimetry",{"heating_rate_c_min":3})
        tens=create_measurement(store,specimen,"Tensile","tensile_test",{"temperature_c":25})
        t=np.linspace(-30,180,70)
        ep=(1+i)*(.8+900/(1+np.exp((t-40-i*10)/10)))
        epp=ep*.6*np.exp(-((t-50-i*10)/20)**2)
        q=(.08+.05*np.tanh((t-40-i*10)/5))*(1+i)
        x=np.linspace(0,10,70);f=(1+i)*1.5*x
        aid=import_thermal_csv(store,dma,"dma.csv",csv_bytes(["T","Ep","Epp"],t,ep,epp),
                   method="temperature_ramp",columns={"temperature_c":"T","storage_modulus":"Ep","loss_modulus":"Epp"},modulus_unit="MPa")
        did=import_thermal_csv(store,dsc,"dsc.csv",csv_bytes(["T","Q"],t,q if i==0 else q/1000),
                   method="calorimetry",columns={"temperature_c":"T","heat_flow":"Q"},
                   heat_flow_unit="mW" if i==0 else "W",heating_rate_c_min=3)
        tid=import_tensile_csv(store,tens,"tensile.csv",csv_bytes(["x","F"],x,f),
                   columns={"displacement_mm":"x","force_n":"F"},gauge_length_mm=20,width_mm=2,thickness_mm=.5)
        records.append({"dma":aid,"dsc":did,"tensile":tid,"dsc_measurement":dsc,"tensile_measurement":tens,
                        "dsc_raw":csv_bytes(["T","Q"],t,q)})
    return store,records


def test_material_units_and_scientific_axis_semantics(library):
    store,rows=library
    sources=[load_material_source(store,r["dma"]) for r in rows]
    storage=material_panel("dma_storage",sources)
    assert storage["yscale"]=="log"
    np.testing.assert_allclose(storage["ys"][0],np.array(sources[0]["results"]["storage_modulus_pa"])/1e6)
    assert storage["conversions"][0]["factor"]==1e-6
    loss=material_panel("dma_loss",sources)
    np.testing.assert_allclose(loss["ys"][1],np.array(sources[1]["results"]["loss_modulus_pa"])/1e6)
    tan=material_panel("dma_tan_delta",sources)
    assert tan["yscale"]=="linear"
    np.testing.assert_allclose(tan["ys"][0],sources[0]["results"]["tan_delta"])
    dsc_sources=[load_material_source(store,r["dsc"]) for r in rows]
    heat=material_panel("dsc_heat_flow",dsc_sources)
    assert heat["ylabel"]=="Heat flow (mW)"
    np.testing.assert_allclose(heat["ys"][1],np.array(dsc_sources[1]["results"]["heat_flow"])*1000)
    assert heat["conversions"][1]["factor"]==1000
    tensile=[load_material_source(store,r["tensile"]) for r in rows]
    eng=material_panel("tensile_engineering",tensile)
    true=material_panel("tensile_true",tensile)
    assert eng["xs"][0][-1]==pytest.approx(50)
    assert true["xs"][0][-1]==pytest.approx(100*np.log1p(.5))
    assert true["ys"][0][-1]==pytest.approx(22.5)
    assert "Estimated" in true["xlabel"] and "conditional" in true["limitations"][-1]
    with pytest.raises(ValueError,match="non-positive"):
        material_panel("tensile_engineering",tensile,"log")
    with pytest.raises(ValueError,match="requires saved DMA"):
        material_panel("dma_storage",tensile)


def test_dimensionally_incompatible_dsc_and_alternative_analyses_rejected(library):
    store,rows=library
    new_id=import_thermal_csv(store,rows[1]["dsc_measurement"],"dsc-mass.csv",rows[1]["dsc_raw"],
         method="calorimetry",columns={"temperature_c":"T","heat_flow":"Q"},heat_flow_unit="W/g")
    args=[load_material_source(store,rows[0]["dsc"]),load_material_source(store,new_id)]
    with pytest.raises(ValueError,match="mass-normalized"):
        material_panel("dsc_heat_flow",args)
    mass=material_panel("dsc_heat_flow",[args[1]])
    assert mass["ylabel"]=="Heat flow (W/g)"
    duplicate=[load_material_source(store,rows[1]["dsc"]),args[1]]
    with pytest.raises(ValueError,match="one saved analysis"):
        material_panel("dsc_heat_flow",duplicate)


def six_panels(rows):
    return {"columns":2,"panels":[{"kind":kind,"measurement_analysis_ids":[r[source] for r in rows]}
        for kind,source in [("dma_storage","dma"),("dma_loss","dma"),("dma_tan_delta","dma"),
                            ("dsc_heat_flow","dsc"),("tensile_engineering","tensile"),("tensile_true","tensile")]],
        "style":{"pub_relfont_family":"DejaVu Sans","pub_rel_ms":2}}


def test_publication_api_catalog_export_backup_and_frozen_sources(library,tmp_path):
    store,rows=library;cfg=six_panels(rows)
    catalog=list_material_sources(store)
    assert len(catalog)==6 and "results" not in catalog[0]
    source_before=[load_material_source(store,c["analysis_id"]) for c in catalog]
    app.dependency_overrides[get_store]=lambda:store
    try:
        with TestClient(app) as client:
            base="/api/figure-compositions"
            assert client.get(base+"/material-sources").json()==catalog
            preview=client.post(base+"/preview",json=cfg)
            assert preview.status_code==200,preview.text[:400]
            response=client.post(base,json={**cfg,"name":"Six material panels"})
            assert response.status_code==201,response.text[:400]
            saved=response.json();fid=saved["id"]
            assert len(saved["provenance"]["measurement_analysis_ids"])==6
            assert len(saved["provenance"]["panels"])==6
            manifest=saved["provenance"]["panels"][0]["sources"][0]
            assert len(manifest["source_sha256"])==64 and manifest["measurement_conditions"]["frequency_hz"]==1
            assert "results" not in manifest
            svg=client.get(base+"/"+fid+"/export?fmt=svg")
            assert svg.status_code==200
            for text in ["Storage modulus","Loss modulus","Heat flow","Engineering strain","Estimated true strain"]:
                assert text.encode() in svg.content
            original=client.get(base+"/"+fid+"/export?fmt=png")
            assert original.status_code==200
            # New analysis cannot overwrite saved references.
            import_thermal_csv(store,rows[1]["dsc_measurement"],"new.csv",rows[1]["dsc_raw"],
                 method="calorimetry",columns={"temperature_c":"T","heat_flow":"Q"},heat_flow_unit="mW")
            again=client.get(base+"/"+fid+"/export?fmt=png")
            with Image.open(io.BytesIO(original.content)) as a,Image.open(io.BytesIO(again.content)) as b:
                np.testing.assert_array_equal(np.array(a),np.array(b))
            assert client.get(base+"/"+fid).json()==saved
            assert source_before==[load_material_source(store,c["analysis_id"]) for c in catalog]
            # Mixed-source payload is rejected, not silently ignored.
            bad={**cfg,"panels":[{"kind":"dma_storage","measurement_analysis_ids":[rows[0]["dma"]],"run_ids":["bogus"]}],
                 "columns":1}
            assert client.post(base+"/preview",json=bad).status_code==422
    finally:
        app.dependency_overrides.clear()
    with ZipFile(io.BytesIO(store.export_backup_bytes())) as archive:
        archive.extractall(tmp_path/"restored")
    restored=VitriFitStore(tmp_path/"restored")
    assert restored.get_figure_composition(fid)==saved
    with restored._db() as db:
        assert db.execute("SELECT count(*) FROM figure_composition_measurements").fetchone()[0]==6
        assert list(db.execute("PRAGMA foreign_key_check"))==[]
    assert len(render_composition(restored,saved["design"])[0])>1000
