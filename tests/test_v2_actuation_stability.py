"""Independent-source stability: explicit baseline and cumulative protocol exposure."""
import csv
import io
import json
import sqlite3
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from vitrifit2.actuation import attach_actuation_source, actuation_trace, build_actuation_report, save_actuation_report
from vitrifit2.actuation_stability import (
    stability_source, build_stability_series, save_stability_series, list_stability_series,
    get_stability_series, stability_series_csv,
)
from vitrifit2.api import app,get_store
from vitrifit2.persistence import VitriFitStore
from vitrifit2.sample_profile import create_specimen,create_measurement
from vitrifit2.backup_verify import verify_backup_bytes


@pytest.fixture
def lab(tmp_path):
    s=VitriFitStore(tmp_path/"store")
    p=s.create_project("Lab")
    sample=s.create_sample(p,"@sample")
    specimen=create_specimen(s,sample,"Film")
    return s,sample,specimen


def make_report(lab,number,cold,hot,end=None,*,specimen=None,conditions=None,temperature=100,
                hold=None,source_excluded=False,existing_file=None):
    store,_,default_specimen=lab
    if end is None:
        end=cold
    m=create_measurement(store,specimen or default_specimen,"DMA","other",
                         {"mode":"tension","force_n":.01} if conditions is None else conditions)
    raw=f"Time,Temperature,Length\n0,25,{cold}\n1,{temperature},{hot}\n2,25,{end}\n".encode()
    if source_excluded:
        raw+=f"3,{temperature},{hot}\n4,25,{end}\n".encode()
    fid=existing_file or attach_actuation_source(store,m,"=trace.csv",raw)["file_id"]
    mp=dict(sheet=None,delimiter=",",decimal=".",first_row=2,last_row=6 if source_excluded else 4,
            time_column=1,temperature_column=2,length_column=3,time_unit="s",temperature_unit="C",length_unit="mm")
    trace=actuation_trace(store,fid,**mp)
    cycles=[dict(number=number,start=1,hot=2,end=3,included=not source_excluded,
                 reason="conditioning" if source_excluded else "",cumulative_hold_h=hold)]
    kind="thermal_stability" if hold is not None else "continuous_cycles"
    if source_excluded:
        cycles.append(dict(number=number+1,start=3,hot=4,end=5,included=True,reason="",
                           cumulative_hold_h=hold+1 if hold is not None else None))
    draft=dict(file_id=fid,mapping=mp,expected_trace_digest=trace["trace_digest"],series_kind=kind,cycles=cycles)
    preview=build_actuation_report(store,**draft)
    return save_actuation_report(store,**draft,name="=report",confirmed=True,warnings_acknowledged=True,
                                 expected_preview_digest=preview["preview_digest"])


def entry(report,number,value,included=True,reason=""):
    return dict(report_id=report["id"],cycle_number=number,hold_value=value,included=included,reason=reason)


def series(lab):
    reports=[make_report(lab,20,20,16),make_report(lab,21,20,17),
             make_report(lab,22,19,16.5),make_report(lab,23,18,16)]
    entries=[entry(r,n,v,i!=2,"unstable contact" if i==2 else "") for i,(r,n,v) in enumerate(zip(reports,range(20,24),[0,10,30,60]))]
    return reports,dict(entries=entries,exposure_kind="incremental",exposure_unit="min")


def save(store,d,**kwargs):
    p=build_stability_series(store,**d)
    return save_stability_series(store,**d,**{"name":"@series","expected_preview_digest":p["preview_digest"],
                           "confirmed":True,"warnings_acknowledged":True,**kwargs})


def test_independent_time_resets_incremental_dwell_and_exclusions(lab):
    store,_,_=lab
    reports,d=series(lab)
    p=build_stability_series(store,**d)
    assert [e["cumulative_hold_value"] for e in p["entries"]]==[0,10,40,100]
    assert [e["cumulative_hold_h"] for e in p["entries"]]==pytest.approx([0,1/6,2/3,5/3])
    assert [e["cold_start"]["time_s"] for e in p["entries"]]==[0]*4
    assert p["entries"][0]["retention_pct"]==100
    assert p["entries"][1]["retention_pct"]==75
    assert p["entries"][2]["retention_pct"] is None
    assert p["entries"][3]["retention_pct"]==pytest.approx(100*(2/18)/(4/20))
    assert p["entries"][3]["cold_start_length_change_pct"]==pytest.approx(-10)
    assert p["summary"]["baseline_cycle_number"]==20
    assert p["summary"]["included_count"]==3 and p["summary"]["excluded_count"]==1
    assert p["summary"]["source_report_count"]==4
    assert len({r["report_snapshot_digest"] for r in p["entries"]})==4
    assert list_stability_series(store)==[]


def test_cumulative_not_summed_and_seconds_unit(lab):
    store,_,_=lab
    reports,d=series(lab)
    d["exposure_kind"]="cumulative"
    d["exposure_unit"]="s"
    for e,v in zip(d["entries"],[0,600,2400,6000]): e["hold_value"]=v
    p=build_stability_series(store,**d)
    assert [e["cumulative_hold_value"] for e in p["entries"]]==[0,600,2400,6000]
    assert p["summary"]["last_included_exposure_h"]==pytest.approx(5/3)


@pytest.mark.parametrize("change",[
    {"hold_value":0},{"hold_value":-1},{"hold_value":True},{"hold_value":float("nan")},
    {"hold_value":float("inf")},{"hold_value":1e99},{"included":False},{"included":"false"},
    {"cycle_number":999},
])
def test_invalid_entry(lab,change):
    store,_,_=lab
    _,d=series(lab)
    d["entries"][1].update(change)
    with pytest.raises(ValueError):
        build_stability_series(store,**d)


def test_nonzero_or_excluded_baseline_and_only_reference_rejected(lab):
    store,_,_=lab
    _,d=series(lab)
    d["entries"][0]["hold_value"]=1
    with pytest.raises(ValueError,match="zero-exposure"):
        build_stability_series(store,**d)
    d["entries"][0].update(hold_value=0,included=False,reason="bad")
    with pytest.raises(ValueError,match="included zero"):
        build_stability_series(store,**d)
    d["entries"][0]["included"]=True
    for e in d["entries"][1:]:
        e.update(included=False,reason="bad")
    with pytest.raises(ValueError,match="at least one"):
        build_stability_series(store,**d)


def test_nonincreasing_cumulative_and_source_exclusion(lab):
    store,_,_=lab
    _,d=series(lab)
    d["exposure_kind"]="cumulative"
    d["entries"][2]["hold_value"]=5
    with pytest.raises(ValueError,match="strictly increasing"):
        build_stability_series(store,**d)
    r=make_report(lab,25,24,18,source_excluded=True)
    d["entries"][2]=entry(r,25,30)
    with pytest.raises(ValueError,match="cannot be re-included"):
        build_stability_series(store,**d)
    d["entries"][2].update(included=False,reason="source exclusion")
    p=build_stability_series(store,**d)
    assert not p["entries"][2]["source_included"]


def test_different_specimen_and_duplicate_cycle_or_bytes_rejected(lab):
    store,sample,_=lab
    reports,d=series(lab)
    wrong=make_report(lab,22,25,15,specimen=create_specimen(store,sample,"Other film"))
    d["entries"][2]=entry(wrong,22,30)
    with pytest.raises(ValueError,match="same physical specimen"):
        build_stability_series(store,**d)
    d["entries"][2]=entry(reports[0],20,30)
    with pytest.raises(ValueError,match="at most once"):
        build_stability_series(store,**d)
    copied=make_report(lab,22,20,16)  # same raw bytes but distinct file/report ID
    d["entries"][2]=entry(copied,22,30)
    with pytest.raises(ValueError,match="overlap raw source"):
        build_stability_series(store,**d)
    same=make_report(lab,22,20,16,existing_file=reports[0]["trace"]["source"]["file_id"])
    d["entries"][2]=entry(same,22,30)
    with pytest.raises(ValueError,match="overlap raw source"):
        build_stability_series(store,**d)


def test_source_dwell_and_temp_condition_mismatches_acknowledged(lab):
    store,_,_=lab
    baseline=make_report(lab,20,20,16)
    post=make_report(lab,21,19,16,temperature=90,hold=2,conditions={"force_n":.2})
    d=dict(entries=[entry(baseline,20,0),entry(post,21,10)],exposure_kind="incremental",exposure_unit="min")
    p=build_stability_series(store,**d)
    assert len(p["warnings"])==3
    assert p["entries"][1]["source_cumulative_hold_h"]==2
    with pytest.raises(ValueError,match="Acknowledge"):
        save(store,d,warnings_acknowledged=False)
    assert save(store,d)["confirmation"]["warnings_acknowledged"]


def test_noncontracting_baseline_retention_unavailable(lab):
    store,_,_=lab
    a=make_report(lab,20,20,21)
    b=make_report(lab,21,19,16)
    p=build_stability_series(store,entries=[entry(a,20,0),entry(b,21,10)],
                             exposure_kind="incremental",exposure_unit="min")
    assert all(e["retention_pct"] is None for e in p["entries"])
    assert "non-contracting" in p["warnings"][0]


def test_pin_exact_preview_and_immutable_integrity(lab,tmp_path):
    store,_,_=lab
    reports,d=series(lab)
    p=build_stability_series(store,**d)
    with pytest.raises(ValueError,match="confirm"):
        save(store,d,confirmed=False)
    with pytest.raises(ValueError,match="changed"):
        save(store,d,expected_preview_digest="wrong")
    changed={**d,"exposure_unit":"h"}
    with pytest.raises(ValueError,match="changed"):
        save(store,changed,expected_preview_digest=p["preview_digest"])
    r=save(store,d)
    assert get_stability_series(store,r["id"])==r
    for sql in ("UPDATE v2_actuation_stability_series SET name='changed'","DELETE FROM v2_actuation_stability_series"):
        with pytest.raises(sqlite3.IntegrityError,match="immutable"):
            with store._db() as db:
                db.execute(sql)
    out=list(csv.DictReader(io.StringIO(stability_series_csv(r).decode())))
    assert out[0]["series_name"]=="'@series" and out[0]["source_filename"]=="'=trace.csv"
    assert out[0]["sample"]=="'@sample" and out[0]["report_name"]=="'=report"
    assert float(out[-1]["cumulative_hold_value"])==100
    assert out[2]["retention_pct"]==""
    backup=store.export_backup_bytes()
    assert verify_backup_bytes(backup)["status"]=="verified"
    with ZipFile(io.BytesIO(backup)) as z:
        z.extractall(tmp_path/"restored")
    assert get_stability_series(VitriFitStore(tmp_path/"restored"),r["id"])==r
    (store.blobs/reports[1]["trace"]["source"]["sha256"]).write_bytes(b"damaged")
    with pytest.raises(IOError,match="integrity"):
        get_stability_series(store,r["id"])


def test_api_stability_source_preview_save_export(lab):
    store,_,_=lab
    reports,d=series(lab)
    app.dependency_overrides[get_store]=lambda:store
    try:
        with TestClient(app) as c:
            base="/api/actuation/stability"
            r=c.get(base+"/sources/"+reports[0]["id"])
            assert r.status_code==200 and r.json()["cycles"][0]["number"]==20
            r=c.post(base+"/preview",json=d)
            assert r.status_code==200,r.text
            assert c.get(base+"/series").json()==[]
            req={**d,"name":"stability","expected_preview_digest":r.json()["preview_digest"],
                 "confirmed":True,"warnings_acknowledged":True}
            assert c.post(base+"/series",json={**req,"confirmed":"true"}).status_code==422
            assert c.post(base+"/preview",json={**d,"entries":[{**d["entries"][0],"hold_value":True},*d["entries"][1:]]}).status_code==422
            s=c.post(base+"/series",json=req)
            assert s.status_code==201,s.text
            r=s.json()
            url=base+"/series/"+r["id"]
            assert c.get(url).json()==r and c.get(url+"/export.json").json()==r
            assert len(list(csv.DictReader(io.StringIO(c.get(url+"/export.csv").text))))==4
            (store.blobs/reports[0]["trace"]["source"]["sha256"]).write_bytes(b"bad")
            assert c.get(url).status_code==409
    finally:
        app.dependency_overrides.clear()


def test_same_raw_file_distinct_windows_share_boundary_but_not_overlap(lab):
    store,_,specimen=lab
    m=create_measurement(store,specimen,"DMA","other",{"mode":"tension"})
    fid=attach_actuation_source(store,m,"single.csv",
        b"Time,Temp,Length\n0,25,20\n1,100,16\n2,25,20\n3,100,17\n4,25,20\n")["file_id"]
    def report(number,first,last):
        mp=dict(sheet=None,delimiter=",",decimal=".",first_row=first,last_row=last,
                time_column=1,temperature_column=2,length_column=3,
                time_unit="s",temperature_unit="C",length_unit="mm")
        trace=actuation_trace(store,fid,**mp)
        cycles=[dict(number=number,start=1,hot=2,end=3,included=True,reason="",cumulative_hold_h=None)]
        d=dict(file_id=fid,mapping=mp,expected_trace_digest=trace["trace_digest"],series_kind="continuous_cycles",cycles=cycles)
        p=build_actuation_report(store,**d)
        return save_actuation_report(store,**d,name="segment",confirmed=True,warnings_acknowledged=True,
                                     expected_preview_digest=p["preview_digest"])
    a,b=report(19,2,4),report(20,4,6)
    d=dict(entries=[entry(a,19,0),entry(b,20,10)],exposure_kind="incremental",exposure_unit="min")
    p=build_stability_series(store,**d)
    assert p["entries"][1]["retention_pct"]==75
    d["entries"]=[entry(b,20,0),entry(a,19,10)]
    with pytest.raises(ValueError,match="acquisition order"):
        build_stability_series(store,**d)
