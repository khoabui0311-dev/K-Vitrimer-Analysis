"""Independent synthetic FTIR ratio HTTP acceptance (no private data)."""
from decimal import Decimal as D
from fractions import Fraction as F
import json
from fastapi.testclient import TestClient
from vitrifit2.api import app


def main():
    base=dict(encoding="utf-8",delimiter=",",decimal_mark=".",header_rows=1,axis_unit="cm-1",signal_type="absorbance")
    with TestClient(app) as client:
        def post(path,raw,cfg,selection=None):
            form={"settings":json.dumps(cfg)}
            if selection is not None: form["selection"]=json.dumps(selection)
            return client.post("/api/ftir/"+path,files={"file":("synthetic.csv",raw)},data=form)
        for descending in (False,True):
            for scale in (D(1),D(2)):
                x=[1000+2*i for i in range(30)]
                y=[scale*(D("0.1")+D("0.0005")*i) for i in range(30)]
                for start,h in ((5,D("0.6")),(18,D("0.4"))):
                    for j,v in enumerate((0,D("0.5"),1,D("0.5"),0)): y[start+j]+=scale*h*v
                if descending: x.reverse();y.reverse()
                raw=("wavenumber,absorbance\n"+"\n".join(f"{a},{b}" for a,b in zip(x,y))+"\n").encode()
                preview=post("preview",raw,base).raise_for_status().json()
                def rows(a,b): return [29-b,29-a] if descending else [a,b]
                spec=dict(source_token=preview["source_token"],target=dict(anchors=rows(4,10),band=rows(5,9)),
                    reference=dict(anchors=rows(17,23),band=rows(18,22)),relative_tolerance="0",quantity="height")
                for qty in ("height","area"):
                    r=post("ratio",raw,base,{**spec,"quantity":qty});assert r.status_code==200,r.text
                    out=r.json(); result=out["result"];assert F(result["ratio"]["exact"])==F(3,2)
                    assert F(result["target"]["peak_height"]["exact"])==F(D("0.6")*scale)
                    assert F(result["reference"]["signed_area"]["exact"])==F(D("1.6")*scale)
                    assert F(result["target"]["peak_wavenumber_cm_inv"]["exact"])==1014
                    assert F(result["reference"]["peak_wavenumber_cm_inv"]["exact"])==1040
                    assert out["physical_lines"]["target"]["peak"]==(24 if descending else 9)
                    assert out["physical_lines"]["reference"]["peak"]==(11 if descending else 22)
                    json.dumps(out,allow_nan=False)
        invalid=[
            post("ratio",raw+b"\n",base,spec),
            post("ratio",raw,{**base,"encoding":"ascii"},spec),
            post("ratio",raw,base,{**spec,"reference":spec["target"]}),
            post("ratio",raw,base,{**spec,"quantity":"peak"}),
            post("ratio",raw,base,{**spec,"relative_tolerance":0}),
            post("ratio",raw,base,{**spec,"target":{"anchors":[True,5],"band":[1,4]}}),
            post("ratio",raw,base,{**spec,"ratio":1.5}),
            post("ratio",raw,base,{**spec,"reference":{"anchors":[0,1000],"band":[1,4]}})]
        for format_ in ("transmittance_fraction","transmittance_percent"):
            cfg={**base,"signal_type":format_}
            p=post("preview",raw,cfg).raise_for_status().json()
            invalid.append(post("ratio",raw,cfg,{**spec,"source_token":p["source_token"]}))
        cfg={**base,"axis_unit":"um"}
        p=post("preview",raw,cfg).raise_for_status().json()
        invalid.append(post("ratio",raw,cfg,{**spec,"source_token":p["source_token"]}))
        assert all(r.status_code==422 for r in invalid),[(r.status_code,r.text) for r in invalid if r.status_code!=422]
    print("PASS: 8 exact FTIR ratio API cases, 11 source/unit/selection refusals")


if __name__=="__main__": main()
