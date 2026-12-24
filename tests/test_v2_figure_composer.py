"""Publication composition: real rendering, scientific compatibility, frozen sources."""
import io
from zipfile import ZipFile

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from vitrifit2.advanced_relaxation import build_spectrum, build_tts
from vitrifit2.api import app, get_store
from vitrifit2.figure_composer import render_composition, normalize_design
from vitrifit2.persistence import VitriFitStore
from vitrifit2.science import fit_saved_curve


@pytest.fixture
def fixture(tmp_path):
    store=VitriFitStore(tmp_path/"library")
    project=store.create_project("Synthetic")
    runs=[]; curves=[]; sessions=[]
    for sample_name, multiplier in [("Material A",1.),("Material B",1.5)]:
        sample=store.create_sample(project,sample_name)
        t=np.geomspace(.02,300,160)
        ids=store.import_experiment(sample,sample_name+".csv",sample_name.encode(),
            [{"source_curve_id":str(i),"temperature_c":temp,"time_s":t.tolist(),
              "modulus_mpa":(multiplier*np.exp(-t/(tau*multiplier))).tolist()}
             for i,(temp,tau) in enumerate([(100,45),(120,15),(140,5)])])["curve_ids"]
        these=[fit_saved_curve(store,c,"Maxwell")["run_id"] for c in ids]
        runs.append(these);curves.append(ids)
        tts=store.save_advanced_relaxation(sample_name+" TTS","tts",build_tts(store,these,these[1]))
        spectrum=store.save_advanced_relaxation(sample_name+" spectrum","spectrum",build_spectrum(store,these[1],40,.001))
        sessions.append((tts["id"],spectrum["id"]))
    return store,runs,curves,sessions


def design(fixture):
    _,runs,_,sessions=fixture
    return {"columns":2,"style":{"pub_relfont_family":"DejaVu Sans","pub_rel_ms":2.5},
            "panels":[{"kind":"relaxation","run_ids":[runs[0][1],runs[1][1]]},
                      {"kind":"kinetics","run_ids":runs[0]+runs[1]},
                      {"kind":"tts","session_ids":[sessions[0][0]],"legend":True},
                      {"kind":"spectrum","session_ids":[s[1] for s in sessions],"legend":True}]}


def test_four_panel_render_dimensions_and_provenance(fixture):
    store,runs,_,sessions=fixture
    png,mime,frozen,manifest=render_composition(store,design(fixture),fmt="png")
    assert mime=="image/png"
    with Image.open(io.BytesIO(png)) as image:
        assert abs(image.width-round(17/2.54*300))<=1
        assert abs(image.height-round(14/2.54*300))<=1
        pixels=np.asarray(image)[:,:,:3]
        # Each quadrant actually contains ink, not an unused panel.
        for row in np.array_split(pixels,2,axis=0):
            for q in np.array_split(row,2,axis=1):
                assert np.mean(np.any(q<220,axis=-1))>.005
    assert [p["panel"] for p in manifest["panels"]]==list("abcd")
    assert set(manifest["run_ids"])==set(runs[0]+runs[1])
    assert set(manifest["session_ids"])=={sessions[0][0],sessions[0][1],sessions[1][1]}
    assert manifest["panels"][1]["eligibility"]["included_run_ids"]
    assert manifest["panels"][2]["limitations"]
    svg,mime,_,_=render_composition(store,frozen,"svg")
    assert mime=="image/svg+xml" and b"<svg" in svg
    assert b"TTS candidate" in svg and b"Discrete modal weight" in svg
    assert b"(a)" in svg and b"(d)" in svg
    pdf,mime,_,_=render_composition(store,frozen,"pdf")
    assert mime=="application/pdf" and pdf.startswith(b"%PDF")


@pytest.mark.parametrize("name, family, able", [("漢", "DejaVu Sans", None), ("⋒", "STIXGeneral", "DejaVu Sans"),
                                                ("$⋒$", "STIXGeneral", None), ("$漢$", "DejaVu Sans", None)])
def test_calculated_panels_check_the_drawn_names(fixture, name, family, able):
    store,runs,_,_=fixture
    t=np.geomspace(.02,300,160)
    curve=store.import_experiment(store.create_sample(store.create_project("Names"),name),"n.csv",b"n",
        [{"source_curve_id":"0","temperature_c":120,"time_s":t.tolist(),"modulus_mpa":np.exp(-t/9).tolist()}])["curve_ids"][0]
    panel={"kind":"relaxation","run_ids":[fit_saved_curve(store,curve,"Maxwell")["run_id"],runs[1][1]],"legend":True}
    cfg={"columns":1,"style":{"pub_relfont_family":family},"panels":[panel]}
    formats=("svg","pdf","png","tiff")
    if name=="$⋒$":  # The formula font of older figures is DejaVu Sans, whatever the text font.
        assert not render_composition(store,cfg,"png",preview=True)[3]["panels"][0].get("disclosures")
        return
    symbol=name.strip("$")
    for fmt in formats:
        with pytest.raises(ValueError,match=f"{family} cannot draw {symbol} correctly") as error:
            render_composition(store,cfg,fmt)
        assert ("Choose "+able in str(error.value)) if able else "No available font can" in str(error.value)
    # Preview and saving go on, with a notice.
    notes=render_composition(store,cfg,"png",preview=True)[3]["panels"][0]["disclosures"]
    assert len(notes)==1 and "export is refused" in notes[0]
    panel["legend"]=False
    for fmt in formats:
        assert "disclosures" not in render_composition(store,cfg,fmt)[3]["panels"][0]


def test_shift_and_reconstruction_panels_and_cmyk(fixture):
    store,_,_,sessions=fixture
    cfg={"columns":2,"style":{"pub_colorspace":"CMYK"},
         "panels":[{"kind":"shift_factors","session_ids":[s[0] for s in sessions]},
                   {"kind":"reconstruction","session_ids":[s[1] for s in sessions]}]}
    tiff,mime,_,_=render_composition(store,cfg,"tiff",300)
    assert mime=="image/tiff"
    with Image.open(io.BytesIO(tiff)) as image:
        assert image.mode=="CMYK"
        assert image.info["dpi"][0]==pytest.approx(300,abs=3)
    png,_,_,_=render_composition(store,cfg,"png",preview=True)
    with Image.open(io.BytesIO(png)) as image:
        assert image.mode in ("RGB","RGBA")
    with pytest.raises(ValueError,match="CMYK"):
        render_composition(store,cfg,"svg")
    with pytest.raises(ValueError,match="40 megapixels"):
        render_composition(store,cfg,"tiff",1200)


def test_incompatible_sources_rejected(fixture):
    store,runs,_,sessions=fixture
    def render(kind,sids):
        return render_composition(store,{"columns":1,"panels":[{"kind":kind,"session_ids":sids}]})
    with pytest.raises(ValueError,match="saved TTS"):
        render("tts",[sessions[0][1]])
    different=store.save_advanced_relaxation("Different ref","tts",build_tts(store,runs[0],runs[0][0]))["id"]
    with pytest.raises(ValueError,match="identical reference"):
        render("tts",[sessions[0][0],different])
    altered=store.save_advanced_relaxation("Different alpha","spectrum",build_spectrum(store,runs[0][1],50,.01))["id"]
    with pytest.raises(ValueError,match="identical tau grid"):
        render("spectrum",[sessions[0][1],altered])
    with pytest.raises(ValueError,match="at least 50"):
        normalize_design({"columns":2,"panels":[{"kind":"tts","session_ids":["a"]}]*2,
                          "style":{"pub_preset":"ACS/RSC Single-Column (85 x 75 mm)"}})
    with pytest.raises(ValueError,match="distinct sources"):
        normalize_design({"columns":1,"panels":[{"kind":"relaxation","run_ids":["a","a"]}]})
    with pytest.raises(ValueError,match="correct kind"):
        normalize_design({"columns":1,"panels":[{"kind":"spectrum","run_ids":["a"]}]})


def test_api_frozen_export_after_retrim_and_backup(fixture,tmp_path):
    store,runs,curves,sessions=fixture
    app.dependency_overrides[get_store]=lambda:store
    try:
        with TestClient(app) as client:
            base="/api/figure-compositions"
            cfg=design(fixture)
            assert client.get(base).json()==[]
            response=client.post(base+"/preview",json=cfg)
            assert response.status_code==200,response.text[:200]
            assert client.get(base).json()==[]
            response=client.post(base,json={**cfg,"name":"Figure 4"})
            assert response.status_code==201,response.text[:200]
            saved=response.json()
            fid=saved["id"]
            assert saved["stale_run_ids"]==[]
            assert len(client.get(base).json())==1
            assert "design" not in client.get(base).json()[0]
            original=client.get(base+"/"+fid+"/export?fmt=png").content
            store.apply_region(curves[0][1],"keep",1,200)
            after=client.get(base+"/"+fid).json()
            assert after["stale_run_ids"]==[runs[0][1]]
            assert after["design"]==saved["design"] and after["provenance"]==saved["provenance"]
            second=client.get(base+"/"+fid+"/export?fmt=png")
            assert second.status_code==200
            with Image.open(io.BytesIO(original)) as a, Image.open(io.BytesIO(second.content)) as b:
                np.testing.assert_array_equal(np.asarray(a),np.asarray(b))
            assert client.post(base,json={**cfg,"name":"invalid","columns":3,
                "panels":[{"kind":"relaxation","run_ids":[]}]}).status_code==422
            assert len(client.get(base).json())==1
            assert client.get(base+"/missing").status_code==404
    finally:
        app.dependency_overrides.clear()
    with ZipFile(io.BytesIO(store.export_backup_bytes())) as archive:
        archive.extractall(tmp_path/"restored")
    restored=VitriFitStore(tmp_path/"restored")
    assert restored.get_figure_composition(saved["id"])==after
    assert restored.list_analysis_runs()==store.list_analysis_runs()


def test_reject_crowded_legend_instead_of_spilling_into_other_panels(fixture):
    store,runs,_,_=fixture
    cfg={"columns":2,"style":{"pub_rellegfont":16},
         "panels":[{"kind":"kinetics","run_ids":runs[0]+runs[1]},
                   {"kind":"relaxation","run_ids":[runs[0][1]]}]}
    with pytest.raises(ValueError,match="legend does not fit"):
        render_composition(store,cfg)
    cfg["panels"][0]["legend"]=False
    assert len(render_composition(store,cfg)[0])>1000


def test_reconstruction_distinguishes_same_source_with_different_alpha(fixture):
    store,runs,_,sessions=fixture
    new=store.save_advanced_relaxation("Alternate regularization","spectrum",
         build_spectrum(store,runs[0][1],30,.01))["id"]
    cfg={"columns":1,"panels":[{"kind":"reconstruction","session_ids":[sessions[0][1],new]}]}
    svg,_,_,_=render_composition(store,cfg,"svg")
    assert b"0.001, n=40, tail off" in svg
    assert b"0.01, n=30, tail off" in svg


def test_legacy_spectrum_is_not_recomputed_or_silently_overlaid(fixture):
    store,runs,_,sessions=fixture
    new=store.get_advanced_relaxation(sessions[0][1])
    legacy=dict(new["report"])
    legacy["settings"]={k:v for k,v in legacy["settings"].items() if k!="solver"}
    legacy.pop("solver_diagnostics")
    # Model the previous saved-record shape, not a re-analysis of the old record.
    old=store.save_advanced_relaxation("Historical spectrum","spectrum",legacy)
    assert store.get_advanced_relaxation(old["id"])["report"]==legacy
    def render(kind,ids):
        return render_composition(store,{"columns":1,"panels":[{"kind":kind,"session_ids":ids}]},"svg")
    assert b"NNLS" not in render("reconstruction",[old["id"]])[0]
    assert b"NNLS" in render("reconstruction",[new["id"]])[0]
    with pytest.raises(ValueError,match="solver"):
        render("spectrum",[old["id"],new["id"]])
    assert store.get_advanced_relaxation(old["id"])["report"]==legacy
