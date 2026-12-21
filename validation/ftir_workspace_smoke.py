"""Run a real HTTP synthetic FTIR preview -> analysis gate without pytest."""
import hashlib
import json
from fractions import Fraction

from fastapi.testclient import TestClient
from vitrifit2.api import app


def main():
    with TestClient(app) as c:
        for descending in (False,True):
            for signal_type in ("absorbance","transmittance_fraction","transmittance_percent"):
                for delimiter,decimal in ((",","."),(";",","),("\t",".")):
                    # Independent triangular feature on a sloped baseline.
                    axis=[100,101,102,103,104]
                    baseline=[Fraction(1,10)+Fraction(i,100) for i in range(5)]
                    residual=[Fraction(0),Fraction(1,100),Fraction(2,100),Fraction(1,100),Fraction(0)]
                    sign=1 if signal_type=="absorbance" else -1
                    scale=100 if signal_type=="transmittance_percent" else 1
                    rows=list(zip(axis,[(b+sign*r)*scale for b,r in zip(baseline,residual)]))
                    if descending: rows.reverse()
                    raw=("axis"+delimiter+"signal\n"+"\n".join(
                        str(x)+delimiter+format(float(y),".2f").replace(".",decimal) for x,y in rows)+"\n").encode()
                    cfg=dict(encoding="utf-8",delimiter=delimiter,decimal_mark=decimal,header_rows=1,axis_unit="cm-1",signal_type=signal_type)
                    def send(path,raw=raw,cfg=cfg,selection=None):
                        form={"settings":json.dumps(cfg)}
                        if selection is not None: form["selection"]=json.dumps(selection)
                        return c.post("/api/ftir/"+path,files={"file":("synthetic.txt",raw,"text/plain")},data=form)
                    p=send("preview")
                    assert p.status_code==200,p.text
                    p=p.json()
                    assert p["raw_sha256"]==hashlib.sha256(raw).hexdigest()
                    assert p["physical_lines"]==[2,3,4,5,6]
                    assert p["axis_orientation"]==("descending" if descending else "ascending")
                    sel=dict(source_token=p["source_token"],anchors=[0,4],band=[0,4],relative_tolerance="0")
                    b=send("band",selection=sel)
                    assert b.status_code==200,b.text
                    payload=b.json()
                    json.dumps(payload,allow_nan=False)
                    b=payload["result"]
                    assert Fraction(b["peak_height"]["exact"])==Fraction(2*scale,100)
                    assert Fraction(b["signed_area"]["exact"])==Fraction(4*scale,100)
                    assert Fraction(b["peak_wavenumber_cm_inv"]["exact"])==102
                    assert b["row_labels"]["peak"]==4
                    assert payload["band_physical_lines"]==p["physical_lines"]
                    assert send("band",raw=raw+b"\n",selection=sel).status_code==422
                    # Settings can change without changing numeric data, still refuse.
                    assert send("band",cfg={**cfg,"encoding":"ascii"},selection=sel).status_code==422
                    assert send("band",selection={**sel,"relative_tolerance":0.0}).status_code==422
                    assert send("band",selection={**sel,"anchors":[0,3]}).status_code==422
        # Reject ambiguous locale, wavelength band, and non-declared/extra settings.
        assert send("preview",cfg={**cfg,"delimiter":",","decimal_mark":","}).status_code==422
        w=send("preview",cfg={**cfg,"axis_unit":"um"})
        assert w.status_code==200
        assert send("band",cfg={**cfg,"axis_unit":"um"},selection={**sel,"source_token":w.json()["source_token"]}).status_code==422
        assert send("preview",cfg={**cfg,"forged":True}).status_code==422
        assert send("preview",cfg={**cfg,"header_rows":True}).status_code==422
    print("PASS: 18 real API roundtrips + 76 source-binding/guard refusals; exact height/area and physical lines")


if __name__=="__main__":
    main()
