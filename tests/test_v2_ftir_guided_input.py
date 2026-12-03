"""Synthetic guided XYDATA acceptance and strict source binding."""
import hashlib
import json
from fastapi.testclient import TestClient
from vitrifit2.api import app
from vitrifit2.ftir_import_probe import suggest_xydata_settings, parse_ftir_text, verify_ftir_probe


def test_ftir_guided_input():
    raw = ("Instrument;Équipement\r\nNPOINTS;6\r\nXYDATA\r\n"
           + "\r\n".join(f"{i};0,{i%10}" for i in range(100,94,-1))
           + "\r\n\r\nEND\r\n").encode("cp1252")
    with TestClient(app) as c:
        def post(path, source=raw, settings=None, selection=None):
            data = {}
            if settings is not None:
                data["settings"] = json.dumps(settings)
            if selection is not None:
                data["selection"] = json.dumps(selection)
            return c.post("/api/ftir/"+path, files={"file":("synthetic.csv",source)},data=data)
        proposal = post("suggest").raise_for_status().json()
        assert proposal["settings"] == dict(encoding="windows-1252", delimiter=";", decimal_mark=",", header_rows=3,
                                            layout=dict(footer_rows=2,column_count=2,axis_column=1,signal_column=2))
        assert proposal["point_count"] == 6 and proposal["first_line"] == 4 and proposal["last_line"] == 9
        assert proposal["warnings"]
        assert post("preview",settings=proposal["settings"]).status_code == 422
        cfg = {**proposal["settings"],"axis_unit":"cm-1","signal_type":"absorbance"}
        p = post("preview",settings=cfg).raise_for_status().json()
        assert p["axis"] == list(range(100,94,-1))
        assert p["physical_lines"] == list(range(4,10))
        assert p["raw_sha256"] == hashlib.sha256(raw).hexdigest()
        assert verify_ftir_probe(raw,parse_ftir_text(raw,**cfg))
        assert post("preview",settings={**cfg,"encoding":"utf-8"}).status_code == 422
        assert post("suggest",source=raw.replace(b"END",b"\x81")).status_code == 422
        assert post("suggest",source=raw.replace(b"XYDATA",b"HEADER")).status_code == 422  # numeric metadata makes generic extent ambiguous
        assert post("suggest",source=raw.replace(b"XYDATA",b"XYDATA\nXYDATA")).status_code == 422
        assert post("suggest",source=b"XYDATA\n100;1\n99;2\n").status_code == 422
        # A numeric footer is never automatically dropped. Explicit warnings
        # report mismatch and unusually large terminal step, without changing points.
        numeric = raw.replace(b"\r\n\r\nEND",b"\r\n4;16")
        q = post("suggest",source=numeric).raise_for_status().json()
        assert q["point_count"] == 7
        assert any("NPOINTS" in w for w in q["warnings"])
        assert any("Final XYDATA axis step" in w for w in q["warnings"])
        utf = raw.decode("cp1252").encode("utf-8")
        q = post("preview",source=utf,settings=cfg).raise_for_status().json()
        assert any("also decode as UTF-8" in w for w in q["import_warnings"])
        assert q["source_token"] != p["source_token"]
        # Footer even without NPOINTS and under the former 5x median threshold.
        synthetic = b"FIRSTX;100,00\nLASTX;95,00\nDELTAX;-1,00\nXYDATA\n" + b"\n".join(
            f"{i},00;0,{i%10}".encode() for i in range(100,94,-1))
        ok = post("suggest",source=synthetic).raise_for_status().json()
        assert ok["point_count"]==6 and ok["first_axis"]==100 and ok["last_axis"]==95
        assert not any("disagrees" in w for w in ok["warnings"])
        for tail in (b"\n94,9;0,1",b"\n91;0,1"):
            bad = post("suggest",source=synthetic+tail).raise_for_status().json()
            assert bad["point_count"]==7
            assert any("LASTX disagrees" in w for w in bad["warnings"])
            assert any("DELTAX disagrees" in w for w in bad["warnings"])
            q=post("preview",source=synthetic+tail,settings={**bad["settings"],"axis_unit":"cm-1","signal_type":"absorbance"}).raise_for_status().json()
            assert q["point_count"]==7 and any("LASTX disagrees" in w for w in q["import_warnings"])
        # Realistic rounded instrument coordinates and independently rounded metadata.
        for digits in (1, 2):
            axis = [1000 - i * 0.964233 for i in range(200)]
            rounded = ("FIRSTX;1000,00\nLASTX;" + f"{axis[-1]:.2f}".replace(".", ",")
                       + "\nDELTAX;-0,96\nXYDATA\n"
                       + "\n".join(f"{v:.{digits}f}".replace(".", ",") + ";0,1" for v in axis)).encode()
            ok = post("suggest",source=rounded).raise_for_status().json()
            assert ok["point_count"] == 200 and not any("disagrees" in w for w in ok["warnings"])
            bad = post("suggest",source=rounded+b"\n800,00;0,1").raise_for_status().json()
            assert bad["point_count"] == 201 and any("DELTAX disagrees" in w for w in bad["warnings"])
            assert any("LASTX disagrees" in w for w in bad["warnings"])
        # Without DELTAX the coarse endpoint could conceal a close numeric footer.
        coarse=b"FIRSTX;100,0\nLASTX;98,0\nXYDATA\n100,0;0,1\n99,0;0,7\n98,0;0,1\n97,9;0,1\n"
        q=post("suggest",source=coarse).raise_for_status().json()
        assert q["point_count"]==4 and any("LASTX" in w and "ambiguous at printed precision" in w for w in q["warnings"])
        v=post("preview",source=coarse,settings={**q["settings"],"axis_unit":"cm-1","signal_type":"absorbance"}).raise_for_status().json()
        assert v["axis"]==[100,99,98,97.9] and any("ambiguous at printed precision" in w for w in v["import_warnings"])
        q=post("suggest",source=coarse.rsplit(b"97,9;0,1",1)[0]).raise_for_status().json()
        assert not any("ambiguous at printed precision" in w for w in q["warnings"])
        no_last = synthetic.replace(b"LASTX;95,00\n",b"")+b"\n94;0,1"
        bad=post("suggest",source=no_last).raise_for_status().json()
        assert any("no usable LASTX" in w for w in bad["warnings"])
        duplicate=synthetic.replace(b"FIRSTX;100,00",b"FIRSTX;100,00\nFIRSTX;101,0")
        assert any("FIRSTX is repeated" in w for w in post("suggest",source=duplicate).raise_for_status().json()["warnings"])
        invalid=synthetic.replace(b"DELTAX;-1,00",b"DELTAX;0")
        assert any("DELTAX is not valid" in w for w in post("suggest",source=invalid).raise_for_status().json()["warnings"])
        mismatched=synthetic.replace(b"FIRSTX;100,00",b"FIRSTX;101,0")
        assert any("FIRSTX disagrees" in w for w in post("suggest",source=mismatched).raise_for_status().json()["warnings"])
    print("PASS FTIR strict Windows-1252, explicit XYDATA suggestion, footer diagnostics, raw binding")


if __name__ == "__main__":
    test_ftir_guided_input()
