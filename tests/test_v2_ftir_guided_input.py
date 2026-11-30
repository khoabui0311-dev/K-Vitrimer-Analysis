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
        assert post("suggest",source=raw.replace(b"XYDATA",b"HEADER")).status_code == 422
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
    print("PASS FTIR strict Windows-1252, explicit XYDATA suggestion, footer diagnostics, raw binding")


if __name__ == "__main__":
    test_ftir_guided_input()
