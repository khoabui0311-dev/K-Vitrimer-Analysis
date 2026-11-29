"""Actual API and hand-calculated synthetic LCE cycle comparison oracles.

Run from repo root: python -m validation.actuation_cycle_comparison_smoke
No private research data or optional pytest dependency.
"""
import csv
import io
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from vitrifit2.actuation import (actuation_trace, attach_actuation_source,
    build_actuation_report, save_actuation_report, get_actuation_report)
from vitrifit2.actuation_comparison import compare_cycles
from vitrifit2.api import app, get_store
from vitrifit2.persistence import VitriFitStore
from vitrifit2.sample_profile import create_measurement, create_specimen


def make_report(store, label, lengths, *, kind="continuous_cycles", excluded=False):
    proj=store.create_project("Synthetic comparison " + label)
    sample=store.create_sample(proj, "Generated " + label)
    specimen=create_specimen(store,sample,"Generated strip")
    # Deliberately no load or geometry in metadata.
    measurement=create_measurement(store,specimen,"DMA","other",{"synthetic":True})
    rows=[(i*17,t,l) for i,(t,l) in enumerate(zip((24,65,110,72,24,50,110,73,24),lengths))]
    raw=("Time,Temperature,Length\n"+"\n".join(",".join(map(str,r)) for r in rows)+"\n").encode()
    fid=attach_actuation_source(store,measurement,"synthetic.csv",raw)["file_id"]
    mapping=dict(sheet=None,delimiter=",",decimal=".",first_row=2,last_row=len(rows)+1,
                 time_column=1,temperature_column=2,length_column=3,time_unit="s",temperature_unit="C",length_unit="mm")
    trace=actuation_trace(store,fid,**mapping)
    cycles=[dict(number=n,start=start,hot=start+2,end=start+4,included=not(excluded and n==3),
                 reason="synthetic exclusion" if excluded and n==3 else "",
                 cumulative_hold_h=(0 if n==3 else 8) if kind=="thermal_stability" else None)
            for n,start in ((3,1),(9,5))]
    draft=dict(file_id=fid,mapping=mapping,expected_trace_digest=trace["trace_digest"],series_kind=kind,cycles=cycles)
    preview=build_actuation_report(store,**draft)
    saved=save_actuation_report(store,name="=synthetic-" + label,expected_preview_digest=preview["preview_digest"],
                                confirmed=True,warnings_acknowledged=True,**draft)
    return saved,draft


def select(report, number, load=None):
    return dict(report_id=report["id"],cycle_number=number,snapshot_digest=report["snapshot_digest"],
                load=load if load is not None else {"mode":"none"})


def close(a,b):
    assert math.isclose(a,b,rel_tol=1e-12,abs_tol=1e-12),(a,b)


def main():
    with TemporaryDirectory() as tmp:
        store=VitriFitStore(Path(tmp)/"store")
        a,draft=make_report(store,"A",[25,23,20.5,22,24.5,22,21,23,24])
        b,_=make_report(store,"B",[12,12.5,13.5,13,12,12.3,11,11.4,12.2],kind="thermal_stability",excluded=True)
        force=dict(mode="constant_force_cold_area",confirmed=True,force_n=2.5,cold_area_mm2=2)
        stress=dict(mode="constant_nominal_stress_cold_area",confirmed=True,stress_mpa=.8)
        entries=[select(a,3,force),select(b,9,stress),select(a,9)]
        app.dependency_overrides[get_store]=lambda:store
        try:
            with TestClient(app) as client:
                base="/api/actuation"
                def send(entries):
                    return client.post(base+"/compare-cycles",json={"entries":entries})
                catalog=client.get(base+"/reports/"+b["id"]+"/cycle-catalog")
                assert catalog.status_code==200,catalog.text
                assert [c["included"] for c in catalog.json()["cycles"]]==[False,True]
                res=send(entries)
                assert res.status_code==200,res.text
                report=res.json()
                x,y,z=report["entries"]
                assert report["plotted_rows"]==18
                assert any("Mixed" in w for w in report["warnings"])
                assert x["work"]["stress_mpa"]==1.25
                # Independent laboratory-unit arithmetic: N mm = mJ;
                # cold volume 2*25=50 mm³; mJ/mm³ ×1000 = kJ/m³.
                for key,expected in {"heating_work_mj":11.25,"cooling_work_mj":-10,"net_work_mj":1.25,
                    "heating_density_kj_m3":225,"cooling_density_kj_m3":-200,"net_density_kj_m3":25}.items():
                    close(x["work"][key],expected)
                close(y["work"]["heating_density_kj_m3"],800*1/12)
                close(y["work"]["cooling_density_kj_m3"],800*(-1.2)/12)
                close(y["work"]["net_density_kj_m3"],800*(-.2)/12)
                assert y["work"]["heating_work_mj"] is None and y["work"]["force_n"] is None
                assert all(v is None for k,v in z["work"].items() if k not in ("mode","confirmed"))
                assert x["legs"]["cold_to_hot"][-1]==x["legs"]["hot_to_cold"][0]
                for r in report["entries"]:
                    frozen=get_actuation_report(store,r["report_id"])
                    for leg,points in r["legs"].items():
                        for p in points:
                            src=frozen["trace"]["points"][p["index"]-1]
                            for k in ("source_row","time_s","temperature_c","length_mm"):
                                assert p[k]==src[k]
                            close(p["contraction_pct"],100*(r["cold_start"]["length_mm"]-p["length_mm"])/r["cold_start"]["length_mm"])
                export=client.post(base+"/compare-cycles.csv",json={"entries":entries})
                assert export.status_code==200 and export.headers["cache-control"]=="no-store"
                records=list(csv.DictReader(io.StringIO(export.content.decode("utf-8-sig"))))
                assert len(records)==report["plotted_rows"]
                for row,(r,leg,p) in zip(records,((r,leg,p) for r in report["entries"] for leg,ps in r["legs"].items() for p in ps)):
                    assert row["report_id"]==r["report_id"] and row["report_name"].startswith("'=")
                    assert row["snapshot_digest"]==r["snapshot_digest"] and row["source_sha256"]==r["source"]["sha256"]
                    assert row["leg"]==leg and int(row["index"])==p["index"] and int(row["source_row"])==p["source_row"]
                    for key in ("time_s","temperature_c","length_mm","contraction_pct"):
                        assert float(row[key])==p[key]
                    for k,v in r["work"].items():
                        if k.endswith(("_mj","_kj_m3")):
                            assert row[k]=="" if v is None else float(row[k])==v
                # Negative contraction: select a separate included extension cycle.
                c,_=make_report(store,"C",[12,12.5,13.5,13,12,12,11,11.4,12],kind="continuous_cycles")
                neg=send([select(c,3,stress),select(a,3)]).json()["entries"][0]
                close(neg["hot_endpoint"]["contraction_pct"],-12.5)
                close(neg["work"]["heating_density_kj_m3"],-100)
                close(neg["work"]["cooling_density_kj_m3"],100)
                close(neg["work"]["net_density_kj_m3"],0)
                dup=save_actuation_report(store,name="duplicate synthetic snapshot",
                    expected_preview_digest=build_actuation_report(store,**draft)["preview_digest"],
                    confirmed=True,warnings_acknowledged=True,**draft)
                assert any("overlapping raw" in w for w in send([select(a,3),select(dup,3)]).json()["warnings"])
                bad=[
                    [entries[0]], [entries[0],entries[0]], [entries[0],select(b,3)],
                    [entries[0],select(b,100)], [entries[0],entries[1] | {"snapshot_digest":"stale"}],
                    [entries[0],entries[1] | {"cycle_number":True}],
                    [entries[0],entries[1] | {"cycle_number":"9"}],
                    [entries[0],select(b,9,force | {"confirmed":False})],
                    [entries[0],select(b,9,force | {"force_n":True})],
                    [entries[0],select(b,9,force | {"force_n":"2.5"})],
                    [entries[0],select(b,9,force | {"force_n":0})],
                    [entries[0],select(b,9,force | {"cold_area_mm2":-1})],
                    [entries[0],select(b,9,force | {"force_n":10**400})],
                    [entries[0],select(b,9,force | {"force_n":1e308,"cold_area_mm2":1e-308})],
                    [entries[0],select(b,9,{"mode":"none","stress_mpa":1})],
                    [entries[0],select(b,9,stress | {"stress_mpa":None})],
                    [entries[0],select(b,9,{"mode":"anything","confirmed":True})],
                    [entries[0],entries[1] | {"extra":True}],
                    [entries[0],select(b,9,stress | {"stress_mpa":5e-324})],
                ]
                for invalid in bad:
                    assert send(invalid).status_code==422
                for value in (float("nan"),float("inf"),-float("inf")):
                    try:
                        compare_cycles(store,[entries[0],select(b,9,stress | {"stress_mpa":value})])
                    except ValueError:
                        pass
                    else:
                        raise AssertionError("nonfinite load accepted")
                # Verify reopening/no mutation of source snapshot.
                assert get_actuation_report(store,a["id"])==a
                (store.blobs/b["trace"]["source"]["sha256"]).write_bytes(b"synthetic corruption")
                assert send(entries).status_code==409
                assert client.post(base+"/compare-cycles.csv",json={"entries":entries}).status_code==409
                print("PASS: catalog, 3-cycle exact rows, work by hand, stress-only/none, extension, duplicate-source warning, CSV, 19 invalid HTTP requests, 3 nonfinite direct refusals, immutable reopen, corrupt source refused in JSON and CSV")
        finally:
            app.dependency_overrides.pop(get_store,None)


if __name__=="__main__":
    main()
