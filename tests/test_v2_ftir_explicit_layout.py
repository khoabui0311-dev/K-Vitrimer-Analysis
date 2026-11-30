"""CX-37 exact API acceptance; synthetic only, callable without pytest."""
import hashlib
import json
from fastapi.testclient import TestClient
from vitrifit2.api import app
from vitrifit2.ftir_import_probe import parse_ftir_text, verify_ftir_probe

BASE = dict(encoding="utf-8", delimiter=";", decimal_mark=",", header_rows=1,
            axis_unit="cm-1", signal_type="absorbance")
LAYOUT = dict(footer_rows=2, column_count=4, axis_column=3, signal_column=2)


def test_explicit_layout():
    raw = ("time;abs;axis;status\r\n" + "\r\n".join(
        f"{i};{s};{100+i};ok" for i, s in enumerate(
            ["0,1", "0,1", "0,7", "0,1", "0,1", "0,1", "0,5", "0,1", "0,1"]))
        + "\r\nEND\r\nResolution;4\r\n\r\n").encode()
    cfg = {**BASE, "layout": LAYOUT}
    probe = parse_ftir_text(raw, **cfg)
    assert verify_ftir_probe(raw, probe)
    assert not verify_ftir_probe(raw+b"\r\n", probe)
    with TestClient(app) as client:
        def post(path, settings=cfg, selection=None, source=raw):
            data = {"settings": json.dumps(settings)}
            if selection is not None:
                data["selection"] = json.dumps(selection)
            return client.post("/api/ftir/"+path, data=data, files={"file": ("synthetic.txt", source)})

        p = post("preview").raise_for_status().json()
        assert p["settings"] == cfg
        assert p["raw_sha256"] == hashlib.sha256(raw).hexdigest()
        assert p["physical_lines"] == list(range(2, 11))
        assert p["axis"] == list(range(100, 109))
        sel = dict(source_token=p["source_token"], anchors=[0,4], band=[0,4], relative_tolerance="0")
        band = post("band", selection=sel).raise_for_status().json()
        assert band["result"]["peak_height"]["exact"] == "3/5"
        assert band["result"]["signed_area"]["exact"] == "3/5"
        ratio_sel = dict(source_token=p["source_token"], target={"anchors":[0,4],"band":[0,4]},
                         reference={"anchors":[5,8],"band":[5,8]}, relative_tolerance="0")
        for quantity in ("height", "area"):
            ratio = post("ratio", selection={**ratio_sel, "quantity": quantity}).raise_for_status().json()
            assert ratio["result"]["ratio"]["exact"] == "3/2"
            assert ratio["physical_lines"]["target"]["peak"] == 4
            assert ratio["physical_lines"]["reference"]["peak"] == 8
        for bad in ({"footer_rows":1}, {"footer_rows":1000}, {"column_count":3},
                    {"axis_column":2}, {"axis_column":5}, {"column_count":65},
                    {"axis_column":True}, {"footer_rows":-1}, {"footer_rows":"2"}, {"unknown":0}):
            assert post("preview", {**BASE, "layout": {**LAYOUT, **bad}}).status_code == 422, bad
        assert post("preview", BASE).status_code == 422
        assert post("preview", source=raw.replace(b"4;0,1;104;ok", b"4;0,1;104")).status_code == 422
        assert post("preview", source=raw.replace(b"4;0,1;104;ok", b"")).status_code == 422
        assert post("preview", source=raw.replace(b"4;0,1;104;ok", b'4;0,1;104;"ok"')).status_code == 422
        assert post("band", selection=sel, source=raw.replace(b"Resolution;4",b"Resolution;5")).status_code == 422
        # Legacy six-field token is identical to CX-35 (known formula).
        oldraw = b"axis;abs\n100;0,1\n101;0,2\n102;0,1\n"
        legacy = post("preview", BASE, source=oldraw).raise_for_status().json()
        canonical = json.dumps(BASE, sort_keys=True, separators=(",", ":")).encode()
        expected = hashlib.sha256(b"ftir-workspace-v1\0"+hashlib.sha256(oldraw).digest()+canonical).hexdigest()
        assert legacy["source_token"] == expected and legacy["settings"] == BASE
        identity = {**BASE,"layout":dict(footer_rows=0,column_count=2,axis_column=1,signal_column=2)}
        new = post("preview",identity,source=oldraw).raise_for_status().json()
        assert new["axis"]==legacy["axis"] and new["source_token"] != expected
        assert post("band",identity,selection=dict(source_token=expected,anchors=[0,2],band=[0,2],relative_tolerance="0"),source=oldraw).status_code==422
    print("PASS: exact mapped FTIR band/ratio, footer and line evidence, legacy token, 16 refusals")


if __name__ == "__main__":
    test_explicit_layout()
