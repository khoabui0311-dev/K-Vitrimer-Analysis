"""Synthetic HTTP checks, independent arithmetic, no lab data."""
from fractions import Fraction as F
import hashlib
import json
from fastapi.testclient import TestClient
from vitrifit2.api import app

def main():
    cfg=dict(encoding="utf-8",delimiter=",",decimal_mark=".",header_rows=1,
             temperature_unit="C",mass_unit="mg",reference_mass_mg="10",gas_mode="constant",gas="N2")
    masses=[10,10,10,10,10,9,8,7,6,5,5,5,5,5]
    with TestClient(app) as c:
        def send(path, raw, settings, selection=None):
            form={"settings":json.dumps(settings)}
            if selection is not None: form["selection"]=json.dumps(selection)
            return c.post("/api/tga/"+path,files={"file":("synthetic.txt",raw,"text/plain")},data=form)
        def source(m,settings=cfg,gases=None):
            delim=settings["delimiter"]
            def fmt(x): return str(x).replace(".",settings["decimal_mark"])
            return ("header\n"+"\n".join(delim.join([fmt(i*10+(273.15 if settings["temperature_unit"]=="K" else 0)),
               fmt(v*(10 if settings["mass_unit"]=="percent" else 1))]+([gases[i]] if gases else [])) for i,v in enumerate(m))+"\n").encode()
        def preview(raw,settings):
            p=send("preview",raw,settings)
            assert p.status_code==200,p.text
            p=p.json()
            assert p["raw_sha256"]==hashlib.sha256(raw).hexdigest()
            assert p["physical_lines"]==list(range(2,2+p["point_count"]))
            return p
        def analyze(raw,settings,**selection):
            p=preview(raw,settings)
            r=send("analyze",raw,settings,dict(source_token=p["source_token"],**selection))
            assert r.status_code==200,r.text
            payload=r.json()
            json.dumps(payload,allow_nan=False)
            return payload
        for unit, mass_unit, delim, dec in [("C","mg",",","."),("K","percent",";",","),("C","percent","\t",".")]:
            s={**cfg,"temperature_unit":unit,"mass_unit":mass_unit,"delimiter":delim,"decimal_mark":dec}
            raw=source(masses,s)
            p=analyze(raw,s,method="steps",windows=[[3,5],[6,8]])
            r=p["result"]
            assert [F(v["loss_mg"]) for v in r["steps"]]==[1,2]
            assert F(r["summary"]["total_loss_to_last_window_end_mg"])==4
            assert F(r["summary"]["loss_outside_windows_mg"])==1
            assert p["selected_physical_line_bounds"]==[[5,7],[8,10]]
            p=analyze(raw,s,method="onset",baseline=[0,3],loss=[5,8],bounds_policy="after_baseline_end_to_loss_end")
            assert F(p["result"]["onset_temperature_c"])==40
            d=source([10,9.9,9.5,7,5.5,5.2,5.1],s)
            p=analyze(d,s,method="dtg",window=[0,6],relative_tolerance="0")
            assert p["result"]["peak_row"]==3
            assert F(p["result"]["dtg_min"])==F(-1,5)*(10 if mass_unit=="percent" else 1)
        raw=source(masses)
        token=preview(raw,cfg)["source_token"]
        sel=dict(source_token=token,method="steps",windows=[[3,5],[6,8]])
        for r in [
            send("analyze",raw+b"\n",cfg,sel),
            send("analyze",raw,{**cfg,"encoding":"ascii"},sel),
            send("analyze",raw,cfg,{**sel,"windows":[[True,5]]}),
            send("analyze",raw,cfg,{**sel,"windows":[[3,6],[5,8]]}),
            send("analyze",raw,cfg,dict(source_token=token,method="onset",baseline=[0,3],loss=[5,8])),
            send("preview",raw,{**cfg,"decimal_mark":","}),
            send("preview",raw,{**cfg,"reference_mass_mg":"0"}),
            send("preview",source([10,-1]),cfg),
            send("preview",raw,{**cfg,"gas":""}),
            send("preview",raw,{**cfg,"header_rows":True}),
        ]:
            assert r.status_code==422,r.text
        gs={**cfg,"gas_mode":"column","gas":""}
        switched=source(masses,gs,["N2"]*4+["air"]*10)
        switched_token=preview(switched,gs)["source_token"]
        assert send("analyze",switched,gs,{**sel,"source_token":switched_token}).status_code==422
        flat=source([10,9,8,7,6,5,4])
        flat_token=preview(flat,cfg)["source_token"]
        assert send("analyze",flat,cfg,dict(source_token=flat_token,method="dtg",window=[0,6],relative_tolerance="0")).status_code==422
        gain=analyze(source([10,11,12]),cfg,method="steps",windows=[[0,2]])
        assert gain["result"]["steps"][0]["mass_gain"] is True
        assert F(gain["result"]["steps"][0]["loss_mg"])==-2
    print("PASS: 10 synthetic TGA real HTTP analyses, 12 refusal checks, exact results, source/line evidence")

if __name__=="__main__": main()
