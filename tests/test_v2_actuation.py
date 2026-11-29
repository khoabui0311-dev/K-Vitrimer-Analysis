"""Synthetic, hand-checkable LCE cycles and raw source/persistence contracts."""
import csv
import io
import json
import sqlite3
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from vitrifit2.actuation import (
    actuation_csv, actuation_trace, attach_actuation_source, build_actuation_report,
    get_actuation_report, inspect_actuation_source, list_actuation_measurements,
    list_actuation_reports, propose_cycles, save_actuation_report,
)
from vitrifit2.api import app, get_store
from vitrifit2.backup_verify import verify_backup_bytes
from vitrifit2.persistence import VitriFitStore
from vitrifit2.sample_profile import create_measurement, create_specimen


# Two complete cycles, followed by one incomplete excursion. Cycle 1 contracts
# 4 mm from 20 mm; cycle 2 contracts 3 mm from 20 mm.
ROWS = [(0,25,20),(10,60,18),(20,100,16),(30,60,18),(40,25,20),
        (50,60,18.5),(60,100,17),(70,60,19),(80,25,20.2),(90,100,16)]
HEADER = ("Time", "Temperature", "Length")


def csv_bytes(rows=ROWS, delimiter=",", headers=HEADER):
    b=io.StringIO(newline="")
    writer=csv.writer(b,delimiter=delimiter)
    writer.writerow(headers)
    writer.writerows(rows)
    return b.getvalue().encode()


@pytest.fixture
def lab(tmp_path):
    store=VitriFitStore(tmp_path/"store")
    project=store.create_project("LCE")
    sample=store.create_sample(project,"=IPN")
    specimen=create_specimen(store,sample,"Film")
    measurement=create_measurement(store,specimen,"DMA","other",{"force_n":.01,"direction":"director"})
    return store,measurement,specimen


def attach(lab, raw=None, filename="actuation.csv"):
    store,measurement,_=lab
    return attach_actuation_source(store,measurement,filename,csv_bytes() if raw is None else raw)["file_id"]


def mapping(n=len(ROWS),**kwargs):
    return {**dict(sheet=None,delimiter=",",decimal=".",first_row=2,last_row=n+1,
                  time_column=1,temperature_column=2,length_column=3,
                  time_unit="s",temperature_unit="C",length_unit="mm"),**kwargs}


def setup(lab, raw=None, filename="actuation.csv", **kwargs):
    store,_,_=lab
    fid=attach(lab,raw,filename)
    m=mapping(**kwargs)
    trace=actuation_trace(store,fid,**m)
    return fid,m,trace


def draft(lab,**kwargs):
    fid,m,t=setup(lab)
    cycles=propose_cycles(t["points"],25,100)["cycles"]
    return {"file_id":fid,"mapping":m,"expected_trace_digest":t["trace_digest"],
            "series_kind":"continuous_cycles","cycles":cycles,**kwargs}


def save(store,d,**kwargs):
    p=build_actuation_report(store,**d)
    return save_actuation_report(store,**d,**{"name":"@Actuation","expected_preview_digest":p["preview_digest"],
                        "confirmed":True,"warnings_acknowledged":True,**kwargs})


def test_cycle_ground_truth_two_denominators_and_retention(lab):
    store,_,_=lab
    d=draft(lab)
    p=build_actuation_report(store,**d)
    a,b=p["cycles"]
    assert [a["start"],a["hot"],a["end"]]==[1,3,5]
    assert [b["start"],b["hot"],b["end"]]==[5,7,9]
    assert a["cold_reference_contraction_pct"]==pytest.approx(20)
    assert a["hot_reference_amplitude_pct"]==pytest.approx(25)
    assert b["cold_reference_contraction_pct"]==pytest.approx(15)
    assert b["hot_reference_amplitude_pct"]==pytest.approx(300/17)
    assert a["cold_end_drift_pct"]==pytest.approx(0)
    assert b["cold_end_drift_pct"]==pytest.approx(1)
    assert (a["retention_pct"],b["retention_pct"])==pytest.approx((100,75))
    assert p["summary"]["mean_cold_reference_contraction_pct"]==pytest.approx(17.5)
    assert b["duration_s"]==40
    assert a["hot_endpoint"]["source_row"]==4
    proposed=propose_cycles(p["trace"]["points"],25,100)
    assert proposed["unfinished_excursion"] is True
    assert len(proposed["cycles"])==2
    assert list_actuation_reports(store)==[]


def test_exclusion_preserves_original_cycle_and_changes_baseline(lab):
    store,_,_=lab
    d=draft(lab)
    d["cycles"][0].update(included=False,reason="conditioning")
    d["cycles"][1]["number"]=11
    p=build_actuation_report(store,**d)
    assert p["summary"]["first_included_cycle"]==11
    assert p["summary"]["included_count"]==p["summary"]["excluded_count"]==1
    assert p["cycles"][0]["retention_pct"] is None
    assert p["cycles"][1]["retention_pct"]==100
    assert p["cycles"][0]["cold_reference_contraction_pct"]==20


def test_stability_hours_distinct_from_elapsed_time(lab):
    store,_,_=lab
    d=draft(lab,series_kind="thermal_stability")
    d["cycles"][0]["cumulative_hold_h"]=0
    d["cycles"][1]["cumulative_hold_h"]=6
    p=build_actuation_report(store,**d)
    assert p["cycles"][1]["cumulative_hold_h"]==6
    assert p["cycles"][1]["duration_s"]==40
    d["cycles"][1]["cumulative_hold_h"]=0
    with pytest.raises(ValueError,match="hold hours"):
        build_actuation_report(store,**d)
    d["cycles"][1]["cumulative_hold_h"]=6
    d["series_kind"]="continuous_cycles"
    with pytest.raises(ValueError,match="must not contain"):
        build_actuation_report(store,**d)


@pytest.mark.parametrize("change",[
    {"start":0},{"hot":1},{"end":3},{"end":11},{"number":0},
    {"included":False},{"included":1},{"start":True},{"cumulative_hold_h":5},
])
def test_invalid_cycle_rejected(lab,change):
    store,_,_=lab
    d=draft(lab)
    d["cycles"][0].update(change)
    with pytest.raises(ValueError):
        build_actuation_report(store,**d)


def test_overlap_nonwarming_and_no_inclusions(lab):
    store,_,_=lab
    d=draft(lab)
    d["cycles"][1]["start"]=4
    with pytest.raises(ValueError,match="overlap"):
        build_actuation_report(store,**d)
    d["cycles"][1]["start"]=5
    d["cycles"][0].update(start=3,hot=4)
    with pytest.raises(ValueError,match="warmer"):
        build_actuation_report(store,**d)
    d["cycles"][0].update(start=1,hot=3,included=False,reason="bad")
    d["cycles"][1].update(included=False,reason="bad")
    with pytest.raises(ValueError,match="Include"):
        build_actuation_report(store,**d)


def test_expansion_signed_noncontracting_baseline(lab):
    store,_,_=lab
    rows=[(0,25,10),(1,100,12),(2,30,11)]
    fid,m,t=setup(lab,csv_bytes(rows),n=3)
    cycles=[dict(number=1,start=1,hot=2,end=3,included=True,reason="",cumulative_hold_h=None)]
    d=dict(file_id=fid,mapping=m,expected_trace_digest=t["trace_digest"],series_kind="continuous_cycles",cycles=cycles)
    p=build_actuation_report(store,**d)
    c=p["cycles"][0]
    assert c["cold_reference_contraction_pct"]==-20
    assert c["hot_reference_amplitude_pct"]==pytest.approx(-100/6)
    assert c["cold_end_drift_pct"]==10
    assert c["retention_pct"] is None
    assert len(p["warnings"])==2
    with pytest.raises(ValueError,match="acknowledge"):
        save(store,d,warnings_acknowledged=False)


def test_hot_plateau_last_point_not_length_extreme():
    p=[{"index":i+1,"temperature_c":t} for i,t in enumerate([25,25,50,100,101,100,90,25,25,80,100])]
    r=propose_cycles(p,25,100)
    assert [(x["start"],x["hot"],x["end"]) for x in r["cycles"]]==[(2,6,8)]
    assert r["unfinished_excursion"]
    with pytest.raises(ValueError,match="thresholds"):
        propose_cycles(p,100,25)


def test_explicit_units_blank_row_source_coordinates_semicolon_decimal(lab):
    store,_,_=lab
    raw=b"Instrument metadata\nT;L;Time\n298,15;2,0;0\n\n373,15;1,6;0,5\n298,15;2,0;1\nFooter\n"
    fid=attach(lab,raw,"test.csv")
    inspect=inspect_actuation_source(store,fid,delimiter=";",from_row=2)
    assert inspect["last_row"]==7
    assert inspect["rows"][0]["cells"]==["T","L","Time"]
    m=mapping(first_row=3,last_row=6,delimiter=";",decimal=",",time_column=3,temperature_column=1,
              length_column=2,time_unit="min",temperature_unit="K",length_unit="cm")
    t=actuation_trace(store,fid,**m)
    assert t["skipped_blank_rows"]==[4]
    assert [p["source_row"] for p in t["points"]]==[3,5,6]
    assert [p["time_s"] for p in t["points"]]==[0,30,60]
    assert [p["temperature_c"] for p in t["points"]]==pytest.approx([25,100,25])
    assert [p["length_mm"] for p in t["points"]]==[20,16,20]
    assert len(list_actuation_measurements(store))==1


@pytest.mark.parametrize("ext",["xls","xlsx"])
def test_real_excel_multisheet_explicit_sheet_and_units(lab,ext):
    buf=io.BytesIO()
    if ext=="xls":
        import xlwt
        book=xlwt.Workbook()
        book.add_sheet("Metadata").write(0,0,"Operator")
        sheet=book.add_sheet("Trace")
        for i,row in enumerate([HEADER,*ROWS]):
            for j,v in enumerate(row):
                sheet.write(i,j,v)
        book.save(buf)
    else:
        from openpyxl import Workbook
        book=Workbook()
        book.active.title="Metadata"
        book.active["A1"]="Operator"
        sheet=book.create_sheet("Trace")
        for row in [HEADER,*ROWS]:
            sheet.append(row)
        book.save(buf)
    store,_,_=lab
    fid=attach(lab,buf.getvalue(),"trace."+ext)
    p=inspect_actuation_source(store,fid)
    assert p["sheets"]==["Metadata","Trace"]
    assert p["sheet"]=="Metadata"
    p=inspect_actuation_source(store,fid,"Trace")
    assert p["rows"][0]["cells"]==list(HEADER)
    t=actuation_trace(store,fid,**mapping(sheet="Trace"))
    assert [p["length_mm"] for p in t["points"]]==[r[2] for r in ROWS]
    with pytest.raises(ValueError,match="sheet"):
        actuation_trace(store,fid,**mapping(sheet="Wrong"))


@pytest.mark.parametrize("rows",[
    [(0,25,20),(0,100,16),(2,25,20)],
    [(0,25,20),(2,100,16),(1,25,20)],
    [(0,25,20),(1,100,0),(2,25,20)],
    [(0,25,20),(1,-274,16),(2,25,20)],
    [(0,25,20),(1,100,"NaN"),(2,25,20)],
    [(0,25,20),(1,100,""),(2,25,20)],
    [(0,25,20),(1,100),(2,25,20)],
])
def test_bad_source_rows_not_silently_removed(lab,rows):
    with pytest.raises(ValueError,match="Row"):
        setup(lab,csv_bytes(rows),n=3)


def test_unrecognized_format_and_wrong_measurement(lab):
    store,_,specimen=lab
    with pytest.raises(ValueError,match="workbook"):
        attach(lab,csv_bytes(),"fake.xls")
    with pytest.raises(ValueError,match="Select"):
        attach(lab,b"something","test.pdf")
    wrong=create_measurement(store,specimen,"DSC","other")
    with pytest.raises(ValueError,match="DMA / other"):
        attach_actuation_source(store,wrong,"actuation.csv",csv_bytes())
    assert list_actuation_measurements(store)[0]["files"]==[]


def test_exact_preview_and_source_binding(lab):
    store,_,_=lab
    d=draft(lab)
    p=build_actuation_report(store,**d)
    with pytest.raises(ValueError,match="confirmation"):
        save(store,d,confirmed=False)
    with pytest.raises(ValueError,match="settings changed"):
        save(store,d,expected_preview_digest="wrong")
    changed={**d,"mapping":{**d["mapping"],"length_unit":"cm"}}
    with pytest.raises(ValueError,match="mapping changed"):
        build_actuation_report(store,**changed)
    changed={**d,"file_id":attach(lab)}
    with pytest.raises(ValueError,match="mapping changed"):
        build_actuation_report(store,**changed)
    d["cycles"][0]["hot"]=2
    with pytest.raises(ValueError,match="settings changed"):
        save(store,d,expected_preview_digest=p["preview_digest"])
    assert list_actuation_reports(store)==[]


def test_immutable_snapshot_backup_and_csv_injection(lab,tmp_path):
    store,_,_=lab
    d=draft(lab)
    d["cycles"][0].update(included=False,reason="=BAD()")
    r=save(store,d)
    assert get_actuation_report(store,r["id"])==r
    for sql in ("UPDATE v2_actuation_reports SET name='changed'", "DELETE FROM v2_actuation_reports"):
        with pytest.raises(sqlite3.IntegrityError,match="immutable"):
            with store._db() as db:
                db.execute(sql)
    rows=list(csv.DictReader(io.StringIO(actuation_csv(r).decode())))
    assert rows[0]["sample"]=="'=IPN" and rows[0]["report_name"]=="'@Actuation" and rows[0]["reason"]=="'=BAD()"
    assert float(rows[1]["cold_reference_contraction_pct"])==15
    assert len(list(csv.DictReader(io.StringIO(actuation_csv(r,points=True).decode()))))==len(ROWS)
    backup=store.export_backup_bytes()
    assert verify_backup_bytes(backup)["status"]=="verified"
    with ZipFile(io.BytesIO(backup)) as z:
        z.extractall(tmp_path/"restored")
    assert get_actuation_report(VitriFitStore(tmp_path/"restored"),r["id"])==r
    (store.blobs/r["trace"]["source"]["sha256"]).write_bytes(b"corrupted")
    with pytest.raises(IOError,match="integrity"):
        get_actuation_report(store,r["id"])


def test_api_end_to_end(lab):
    store,measurement,_=lab
    app.dependency_overrides[get_store]=lambda:store
    try:
        with TestClient(app) as c:
            root="/api/actuation"
            r=c.post(root+"/measurements/"+measurement+"/files",files={"file":("test.csv",csv_bytes(),"text/csv")})
            assert r.status_code==201,r.text
            fid=r.json()["file_id"]
            assert c.get(root+"/measurements").json()[0]["files"][0]["file_id"]==fid
            assert c.get(root+"/files/"+fid+"/inspect").json()["last_row"]==11
            trace_request={"file_id":fid,"mapping":mapping()}
            trace=c.post(root+"/trace",json=trace_request)
            assert trace.status_code==200,trace.text
            body={**trace_request,"expected_trace_digest":trace.json()["trace_digest"]}
            proposal=c.post(root+"/propose",json={**body,"cold_threshold_c":25,"hot_threshold_c":100})
            assert proposal.status_code==200,proposal.text
            draft_body={**body,"cycles":proposal.json()["cycles"],"series_kind":"continuous_cycles"}
            preview=c.post(root+"/preview",json=draft_body)
            assert preview.status_code==200,preview.text
            req={**draft_body,"name":"LCE","expected_preview_digest":preview.json()["preview_digest"],
                 "confirmed":True,"warnings_acknowledged":True}
            assert c.post(root+"/reports",json={**req,"confirmed":"true"}).status_code==422
            assert c.post(root+"/preview",json={**draft_body,"cycles":[{**draft_body["cycles"][0],"hot":True}]}).status_code==422
            assert c.get(root+"/reports").json()==[]
            result=c.post(root+"/reports",json=req)
            assert result.status_code==201,result.text
            report=result.json()
            path=root+"/reports/"+report["id"]
            assert c.get(path).json()==report
            assert c.get(path+"/export.json").json()==report
            assert len(list(csv.DictReader(io.StringIO(c.get(path+"/export.csv").text))))==2
            assert len(list(csv.DictReader(io.StringIO(c.get(path+"/export.trace.csv").text))))==10
            assert c.get(path+"/export.exe").status_code==422
            (store.blobs/report["trace"]["source"]["sha256"]).write_bytes(b"bad")
            assert c.get(path).status_code==409
            assert c.get(path+"/export.csv").status_code==409
    finally:
        app.dependency_overrides.clear()


def workbook_bytes(ext="xls", *, reset=False, wrong_temp=False, blank=False):
    """Synthetic workbook mirroring the *structure* of a DMA step export.
    No user experimental values, sample labels, or protocol files."""
    header=["Step time","Stress","Strain","Temperature","Time","Length","Position","Displacement","Force"]
    units=["s","MPa","%","°C","s","mm","mm","mm","N"]
    out=io.BytesIO()
    if ext=="xls":
        import xlwt
        book=xlwt.Workbook()
        def add(name, rows):
            ws=book.add_sheet(name)
            for i,row in enumerate(rows):
                for j,v in enumerate(row):
                    if v is not None: ws.write(i,j,v)
    else:
        from openpyxl import Workbook
        book=Workbook()
        book.remove(book.active)
        def add(name, rows):
            ws=book.create_sheet(name)
            for row in rows: ws.append(row)
    add("Details",[["Metadata","synthetic"]])
    pairs=[[(0,25,20),(1,100 if not wrong_temp else 20,16)],
           [(2,100,16),(3,25,20)],
           [(4,25,20),(5,100,17)],
           [(6,100,17),(7,25,20.2)]]
    for i,rows in enumerate(pairs,1):
        body=[[j,0,0,t,j if reset else time,length,length,0,.01] for j,(time,t,length) in enumerate(rows)]
        if blank and i==1:
            body.insert(1,[None]*9)
        add(f"Stage {i}",[[f"Stage {i}"],header,units,*body])
    book.save(out)
    return out.getvalue()


def workbook_draft(lab,ext="xls",**kwargs):
    from vitrifit2.actuation import actuation_workbook_layout,propose_sheet_pairs
    store,_,_=lab
    fid=attach(lab,workbook_bytes(ext,**kwargs),"steps."+ext)
    layout=actuation_workbook_layout(store,fid)["sheets"]
    assert len(layout)==5 and layout[1]["leading_rows"][1][3:6]==["Temperature","Time","Length"]
    m=mapping(first_row=4,last_row=layout[1]["last_row"],time_column=5,temperature_column=4,length_column=6,
        sheet_ranges=[{"sheet":s["sheet"],"first_row":4,"last_row":s["last_row"]} for s in layout[1:]])
    trace=actuation_trace(store,fid,**m)
    proposal=propose_sheet_pairs(trace,19)
    return fid,m,trace,proposal


@pytest.mark.parametrize("ext",["xls","xlsx"])
def test_multisheet_actual_format_preserves_sheet_row_and_pair_number(lab,ext):
    fid,m,t,p=workbook_draft(lab,ext,blank=True)
    store,_,_=lab
    assert [r["source_sheet"] for r in t["points"]]==[f"Stage {i}" for i in range(1,5) for _ in range(2)]
    assert [r["source_row"] for r in t["points"]]==[4,6,4,5,4,5,4,5]
    assert t["skipped_blank_locations"]==[{"sheet":"Stage 1","row":5}]
    assert [r["time_s"] for r in t["points"]]==list(range(8))
    assert [(c["number"],c["start"],c["hot"],c["end"]) for c in p["cycles"]]==[(19,1,2,4),(20,5,6,8)]
    d=dict(file_id=fid,mapping=m,expected_trace_digest=t["trace_digest"],series_kind="continuous_cycles",cycles=p["cycles"])
    saved=save(store,d)
    assert [c["cold_reference_contraction_pct"] for c in saved["cycles"]]==[20,15]
    assert saved["cycles"][1]["retention_pct"]==75
    cycles=list(csv.DictReader(io.StringIO(actuation_csv(saved).decode())))
    assert cycles[0]["cold_start_source_sheet"]=="Stage 1" and cycles[0]["hot_endpoint_source_row"]=="6"
    trace=list(csv.DictReader(io.StringIO(actuation_csv(saved,points=True).decode())))
    assert trace[-1]["source_sheet"]=="Stage 4" and "mapping_json" not in trace[-1]
    assert trace[-1]["preview_digest"]==saved["preview_digest"]
    assert get_actuation_report(store,saved["id"])==saved


def test_step_time_reset_rejected_across_sheets(lab):
    store,_,_=lab
    fid,m,t,p=workbook_draft(lab)
    with pytest.raises(ValueError,match="globally|global time"):
        actuation_trace(store,fid,**{**m,"time_column":1})


@pytest.mark.parametrize("alter",[
    lambda r:[r[1],r[0],*r[2:]],
    lambda r:[r[0],r[0]],
    lambda r:[r[0],r[2]],
    lambda r:[r[0],{**r[1],"sheet":"Missing"}],
    lambda r:[r[0],{**r[1],"last_row":999}],
])
def test_invalid_sheet_range_selection_rejected(lab,alter):
    store,_,_=lab
    fid,m,_,_=workbook_draft(lab)
    with pytest.raises(ValueError):
        actuation_trace(store,fid,**{**m,"sheet_ranges":alter(m["sheet_ranges"])})


def test_pair_validation_and_digest_reject_odd_or_changed_trace(lab):
    from vitrifit2.actuation import propose_sheet_pairs
    store,_,_=lab
    fid,m,t,p=workbook_draft(lab)
    shorter={**m,"sheet_ranges":m["sheet_ranges"][:3]}
    t2=actuation_trace(store,fid,**shorter)
    with pytest.raises(ValueError,match="even"):
        propose_sheet_pairs(t2)
    with pytest.raises(ValueError,match="mapping changed"):
        build_actuation_report(store,fid,shorter,t["trace_digest"],"continuous_cycles",p["cycles"])
    with pytest.raises(ValueError,match="incompatible endpoint"):
        workbook_draft(lab,wrong_temp=True)


def test_multisheet_api_bind_and_reopen(lab):
    store,_,_=lab
    fid,m,t,_=workbook_draft(lab)
    app.dependency_overrides[get_store]=lambda:store
    try:
        with TestClient(app) as c:
            base="/api/actuation"
            layout=c.get(base+"/files/"+fid+"/layout")
            assert layout.status_code==200 and len(layout.json()["sheets"])==5
            body={"file_id":fid,"mapping":m}
            r=c.post(base+"/trace",json=body)
            assert r.status_code==200,r.text
            assert r.json()==t
            pair={**body,"expected_trace_digest":t["trace_digest"],"first_cycle_number":19}
            r=c.post(base+"/propose-sheet-pairs",json=pair)
            assert r.status_code==200,r.text
            assert r.json()["cycles"][0]["number"]==19
            assert c.post(base+"/propose-sheet-pairs",json={**pair,"expected_trace_digest":"wrong"}).status_code==422
            p=c.post(base+"/preview",json={**body,"expected_trace_digest":t["trace_digest"],
                     "series_kind":"continuous_cycles","cycles":r.json()["cycles"]})
            assert p.status_code==200,p.text
    finally:
        app.dependency_overrides.clear()
