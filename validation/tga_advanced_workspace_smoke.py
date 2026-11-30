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
    print("PASS: 3 advanced TGA HTTP analyses, 14 refusals; mapped K/percent and exact DTG/tangent overlays")


if __name__=="__main__": main()
