"""Independent synthetic HTTP checks for CX-32 overlays and explicit mapping."""
from fractions import Fraction as F
import hashlib
import json
from fastapi.testclient import TestClient
from vitrifit2.api import app


def main():
    cfg=dict(encoding="utf-8",delimiter=";",decimal_mark=",",header_rows=1,
             temperature_unit="K",mass_unit="percent",reference_mass_mg="10",
             gas_mode="column",gas="",columns=dict(column_count=5,temperature=3,mass=4,gas=2))
    masses=[100,100,100,100,100,99,95,70,55,52,51]
    raw=("time;gas;temperature;weight;note\n"+"\n".join(
        f"{i};N2;{273+i*10},15;{m};ignored" for i,m in enumerate(masses))+"\n \n\n").encode()
    with TestClient(app) as c:
        def call(path,source=raw,settings=cfg,selection=None):
            form={"settings":json.dumps(settings)}
            if selection is not None: form["selection"]=json.dumps(selection)
            return c.post("/api/tga/"+path,files={"file":("synthetic.txt",source,"text/plain")},data=form)
        p=call("preview")
        assert p.status_code==200,p.text
        p=p.json()
        assert p["temperature_c"]==list(range(0,101,10))
        assert p["mass"]==masses
        assert p["physical_lines"]==list(range(2,13))
        assert p["raw_sha256"]==hashlib.sha256(raw).hexdigest()
        policies=p["onset_policies"]
        for method, conservative, legacy in [
            ("onset", "after_baseline_end_to_loss_end", "legacy_baseline_start_to_loss_end"),
            ("max_dtg_onset", "after_baseline_end_before_peak", "baseline_start_before_peak"),
        ]:
            options=policies[method]["options"]
            assert policies[method]["default"]==conservative
            assert [(o["id"],o["legacy"]) for o in options]==[(conservative,False),(legacy,True)]
            assert options[0]["label"].startswith("Conservative (default):")
            assert options[1]["label"].startswith("Legacy:")
        request=dict(source_token=p["source_token"],method="max_dtg_onset",baseline=[0,3],
                     dtg_window=[4,10],relative_tolerance="0",bounds_policy="after_baseline_end_before_peak")
        for policy in ("after_baseline_end_before_peak","baseline_start_before_peak"):
            q=call("analyze",selection={**request,"bounds_policy":policy})
            assert q.status_code==200,q.text
            payload=q.json(); result=payload["result"]
            assert result["definition_id"]=="tga_onset_tangent_at_max_dtg_v1"
            # The independent central derivative at row 7 is (55-95)/(80-60)=-2.
            # Observed (70,70), y=100 baseline -> onset at 55.
            assert F(result["dtg_at_peak"])==-2 and F(result["onset_temperature_c"])==55
            assert result["peak_row"]==7 and result["dtg_unit"]=="percent per C"
            assert payload["selected_physical_line_bounds"]==[[2,5],[6,12]]
            plots={t["name"]:t for t in payload["plot"]}
            assert plots["Baseline fit / extrapolation"]["x"]==[0,55]
            assert plots["Baseline fit / extrapolation"]["y"]==[100,100]
            assert plots["Tangent at observed DTG minimum"]["x"]==[55,70]
            assert plots["Tangent at observed DTG minimum"]["y"]==[100,70]
            assert plots["Extrapolated onset"]["x"]==[55]
            assert plots["DTG minimum"]["y"]==[-2]
            assert plots["DTG (unsmoothed)"]["rows"]==[5,6,7,8,9]
            assert not payload["plot_warnings"]
            json.dumps(payload,allow_nan=False)
        # Exactly at baseline end: conservative rejects, legacy accepts; no fallback.
        # Baseline is 10 mg across 100..160 C, loss line y=10-0.005*(T-160).
        boundary_raw=b"T,mass\n100,10\n120,10\n140,10\n160,10\n200,9.8\n220,9.7\n240,9.6\n260,9.5\n"
        boundary_cfg={**cfg,"delimiter":",","decimal_mark":".","temperature_unit":"C",
                      "mass_unit":"mg","gas_mode":"constant","gas":"N2","columns":None}
        bp=call("preview",source=boundary_raw,settings=boundary_cfg)
        assert bp.status_code==200,bp.text
        boundary=dict(source_token=bp.json()["source_token"],method="onset",baseline=[0,3],loss=[4,7])
        def boundary_call(**kw):
            return call("analyze",source=boundary_raw,settings=boundary_cfg,selection={**boundary,**kw})
        rejected=boundary_call(bounds_policy=policies["onset"]["default"])
        assert rejected.status_code==422 and rejected.json()["detail"]["code"]=="onset_outside_windows",rejected.text
        accepted=boundary_call(bounds_policy="legacy_baseline_start_to_loss_end")
        assert accepted.status_code==200,accepted.text
        assert F(accepted.json()["result"]["onset_temperature_c"])==160
        assert accepted.json()["selection"]["bounds_policy"]=="legacy_baseline_start_to_loss_end"
        for kw in ({}, {"bounds_policy":""}, {"bounds_policy":"after_baseline_end_before_peak"}):
            assert boundary_call(**kw).status_code==422
        standalone=call("analyze",selection=dict(source_token=p["source_token"],method="dtg",window=[4,10],relative_tolerance="0"))
        assert standalone.status_code==200
        assert standalone.json()["plot"][0]["axis"]=="dtg"
        # Mapping tamper: even when same data, changed declaration invalidates old preview.
        modified={**cfg,"columns":{**cfg["columns"],"mass":3,"temperature":4}}
        wrong=[call("analyze",source=raw+b"\n",selection=request),
          call("analyze",selection={**request,"bounds_policy":"after_baseline_end_to_loss_end"}),
          call("analyze",selection={**request,"relative_tolerance":0}),
          call("analyze",selection={k:v for k,v in request.items() if k!="bounds_policy"}),
          call("analyze",selection={**request,"baseline":[0,4]}),
          call("analyze",settings=modified,selection=request),
          call("preview",settings={**cfg,"columns":{**cfg["columns"],"temperature":4}}),
          call("preview",settings={**cfg,"columns":{**cfg["columns"],"mass":6}}),
          call("preview",settings={**cfg,"columns":{**cfg["columns"],"gas":None}}),
          call("preview",settings={**cfg,"columns":{**cfg["columns"],"gas":True}}),
          call("preview",source=raw.replace(b"3;N2",b"\n3;N2")),
          call("preview",source=raw.replace(b";ignored",b"",1)),
          call("preview",settings={**cfg,"columns":None})]
        assert all(r.status_code==422 for r in wrong),[(r.status_code,r.text) for r in wrong if r.status_code!=422]
        changed=call("preview",source=raw.replace(b"4;N2",b"4;air"))
        assert changed.status_code==200
        assert call("analyze",source=raw.replace(b"4;N2",b"4;air"),selection={**request,"source_token":changed.json()["source_token"]}).status_code==422
    print("PASS: 4 advanced TGA HTTP analyses, 18 refusals; conservative policy metadata, exact boundary, mapped K/percent and DTG/tangent overlays")


if __name__=="__main__": main()
