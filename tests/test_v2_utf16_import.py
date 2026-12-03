"""BOM-bound decoding, physical rows, immutable source and exact replay."""
import base64
import hashlib
import json
import math

import pytest
from fastapi.testclient import TestClient

from vitrifit2.api import app
from vitrifit2.text_encoding import decode_instrument_text


def encoded(text, endian):
    return (b"\xff\xfe" if endian == "le" else b"\xfe\xff") + text.encode("utf-16-" + endian)


@pytest.mark.parametrize("endian", ["le", "be"])
def test_tga_utf16_exact_session_replay(endian):
    cfg = dict(encoding="utf-16", delimiter=";", decimal_mark=",", header_rows=2,
               temperature_unit="C", mass_unit="mg", reference_mass_mg="10", gas_mode="column", gas="")
    raw = encoded("Échantillon 🧪\r\nT;masse;gaz\r\n30;10,0;azoté\r\n40;9,5;azoté\r\n50;8,0;azoté\r\n", endian)
    with TestClient(app) as c:
        def send(path, settings=cfg, selection=None):
            data = {"settings": json.dumps(settings)}
            if selection:
                data["selection"] = json.dumps(selection)
            return c.post("/api/tga/" + path, files={"file": ("synthetic.txt", raw)}, data=data)
        preview = send("preview").raise_for_status().json()
        assert preview["physical_lines"] == [3, 4, 5]
        assert preview["gas"] == ["azoté"] * 3
        assert preview["raw_sha256"] == hashlib.sha256(raw).hexdigest()
        assert preview["raw_byte_length"] == len(raw)
        selection = dict(source_token=preview["source_token"], method="steps", windows=[[0, 2]])
        result = send("analyze", selection=selection).raise_for_status().json()
        assert result["result"]["steps"][0]["loss_mg"] == "2"
        assert result["result"]["steps"][0]["loss_percent_of_reference"] == "20"
        session = send("session/export", selection=selection).raise_for_status().json()
        assert base64.b64decode(session["raw_base64"]) == raw
        replay = c.post("/api/tga/session/restore", files={"file": ("session.json", json.dumps(session))})
        assert replay.raise_for_status().json() == result
        assert send("preview", {**cfg, "encoding": "windows-1252"}).status_code == 422
        assert send("preview", {**cfg, "mass_unit": ""}).status_code == 422


@pytest.mark.parametrize("endian", ["le", "be"])
@pytest.mark.parametrize("technique,method", [("DMA", "temperature_ramp"), ("DSC", "calorimetry")])
def test_thermal_utf16_explicit_units_and_saved_replay(tmp_path, monkeypatch, endian, technique, method):
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(tmp_path))
    lines = []
    for t in range(20, 121):
        ep = 10 ** (3 - 2 / (1 + math.exp(-(t - 80) / 5)))
        epp = ep * (.1 + .3 * math.exp(-((t - 80) / 9) ** 2))
        q = 1 + .5 / (1 + math.exp(-(t - 70) / 4))
        values = [t, ep, epp] if technique == "DMA" else [t, q]
        lines.append(";".join(str(v).replace(".", ",") for v in values))
    raw = encoded("\r\nÉchantillon 🧪\r\nT;signal;signal\r\n" + "\r\n".join(lines) + "\r\n", endian)
    with TestClient(app) as c:
        pid = c.post("/api/projects", json={"name": "Synthetic"}).raise_for_status().json()["id"]
        sid = c.post(f"/api/projects/{pid}/samples", json={"name": "Synthetic"}).raise_for_status().json()["id"]
        spec = c.post(f"/api/v2/samples/{sid}/specimens", json={"label": "Synthetic"}).raise_for_status().json()["id"]
        mid = c.post(f"/api/v2/specimens/{spec}/measurements", json={"technique": technique, "method": method}).raise_for_status().json()["id"]
        base = f"/api/v2/measurements/{mid}/thermal/workspace"
        up = c.post(base + "/files", files={"file": ("synthetic.txt", raw)}).raise_for_status().json()
        assert up["encodings"] == ["utf-16"] and not up["encoding_ambiguous"]
        assert up["sha256"] == hashlib.sha256(raw).hexdigest()
        fid = up["file_id"]
        inspection = dict(file_id=fid, sheet=None, delimiter=";", from_row=1, encoding="utf-16")
        preview = c.post(base + "/inspect", json=inspection).raise_for_status().json()
        assert preview["preview"][:2] == [{"row": 1, "cells": []}, {"row": 2, "cells": ["Échantillon 🧪"]}]
        columns = {"temperature_c": "1", "storage_modulus": "2", "loss_modulus": "3"} if technique == "DMA" else {"temperature_c": "1", "heat_flow": "2"}
        layout = dict(kind=".csv", sheet=None, first_row=4, last_row=104, delimiter=";", decimal_mark=",", encoding="utf-16")
        body = dict(file_id=fid, columns=columns, layout=layout, reversal_threshold_c=5)
        trace = c.post(base + "/trace", json=body).raise_for_status().json()
        assert trace["csv_line"] == list(range(4, 105))
        assert trace["trace"]["temperature_c"] == list(range(20, 121))
        save = {**body, "window": {"row_start": 0, "row_end": 100, "direction": "heating"}}
        units = {"modulus_unit": "MPa"} if technique == "DMA" else {"heat_flow_unit": "W/g"}
        assert c.post(base + "/analyses", json={**save, **{key: "" for key in units}}).status_code == 422
        rec = c.post(base + "/analyses", json={**save, **units}).raise_for_status().json()
        assert rec["config"]["layout"] == layout and rec["source_sha256"] == up["sha256"]
        assert c.get(f"/api/v2/thermal/workspace/analyses/{rec['analysis_id']}/verify").raise_for_status().json()["reproduced"]
        assert c.get(f"/api/v2/files/{fid}/raw").content == raw
        assert c.post(base + "/inspect", json={**inspection, "encoding": "windows-1252"}).status_code == 422
        assert c.post(base + "/trace", json={**body, "layout": {**layout, "encoding": "utf-8-sig"}}).status_code == 422


@pytest.mark.parametrize("raw", [
    b"plain ASCII without BOM", "T;mass\n20;10".encode("utf-16-le"),
    "T;mass\n20;10".encode("utf-16-be"), b"\xff\xfeA", b"\xfe\xff\x00",
    b"\xff\xfe\x00\xd8", b"\xfe\xff\xdc\x00",  # unpaired surrogates
    b"\xff\xfeA\x00\x00\x00", b"\xfe\xff\x00A\x00\x00",  # decoded NUL
    "T;mass".encode("utf-32"), b"\x00\x00\xfe\xff\x00\x00\x00T",
])
def test_utf16_never_guesses_or_replaces_malformed_text(raw):
    with pytest.raises(ValueError):
        decode_instrument_text(raw, "utf-16")
