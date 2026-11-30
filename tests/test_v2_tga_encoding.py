"""TGA explicit Windows-1252, strict refusal and immutable source binding."""
from fractions import Fraction
import hashlib
import json

import pytest
from fastapi.testclient import TestClient
from vitrifit2.api import app

CFG = dict(encoding="windows-1252", delimiter=";", decimal_mark=",", header_rows=2,
           temperature_unit="C", mass_unit="mg", reference_mass_mg="10",
           gas_mode="column", gas="")
TEXT = ("Échantillon – opérateur\r\nTempérature °C;masse;gaz\r\n"
        "30;10,0;azoté\r\n40;9,5;azoté\r\n50;9,0;azoté\r\n"
        "60;8,5;azoté\r\n70;8,0;azoté\r\n")
CP = TEXT.encode("cp1252")


def send(client, path, raw, settings=CFG, selection=None):
    form = {"settings": json.dumps(settings)}
    if selection is not None:
        form["selection"] = json.dumps(selection)
    return client.post("/api/tga/" + path,
                       files={"file": ("synthetic.txt", raw, "text/plain")}, data=form)


def test_tga_windows_1252_exact_values_and_provenance():
    with TestClient(app) as client:
        response = send(client, "preview", CP)
        assert response.status_code == 200, response.text
        p = response.json()
        assert p["settings"]["encoding"] == "windows-1252"
        assert p["raw_sha256"] == hashlib.sha256(CP).hexdigest()
        assert p["raw_byte_length"] == len(CP)
        assert p["physical_lines"] == [3, 4, 5, 6, 7]
        assert p["temperature_c"] == [30, 40, 50, 60, 70]
        assert p["mass"] == [10, 9.5, 9, 8.5, 8]
        assert p["gas"] == ["azoté"] * 5
        selection = dict(source_token=p["source_token"], method="steps", windows=[[0, 4]])
        r = send(client, "analyze", CP, selection=selection)
        assert r.status_code == 200, r.text
        result = r.json()
        assert result["source_token"] == p["source_token"]
        assert result["selected_physical_line_bounds"] == [[3, 7]]
        assert Fraction(result["result"]["steps"][0]["loss_mg"]) == 2
        assert Fraction(result["result"]["steps"][0]["loss_percent_of_reference"]) == 20
        assert result["result"]["steps"][0]["gas"] == "azoté"
        # Identical logical observations re-encoded as UTF-8 must bind a new source.
        u = send(client, "preview", TEXT.encode("utf-8"), {**CFG, "encoding": "utf-8"})
        assert u.status_code == 200
        assert u.json()["source_token"] != p["source_token"]
        assert u.json()["mass"] == p["mass"]
        bom = send(client, "preview", TEXT.encode("utf-8-sig"), {**CFG, "encoding": "utf-8-sig"})
        assert bom.status_code == 200
        assert bom.json()["mass"] == p["mass"] and bom.json()["gas"] == p["gas"]
        assert bom.json()["physical_lines"] == p["physical_lines"]
        assert send(client, "analyze", TEXT.encode("utf-8"),
                    {**CFG, "encoding": "utf-8"}, selection).status_code == 422
        assert send(client, "analyze", CP + b"\r\n", selection=selection).status_code == 422
        # The same ASCII bytes decoded identically under different explicit settings
        # still require a fresh preview (encoding itself is part of the token).
        raw = b"header\r\nT;mass;gas\r\n30;10;N2\r\n40;9;N2\r\n"
        a = send(client, "preview", raw).json()
        b = send(client, "preview", raw, {**CFG, "encoding": "ascii"}).json()
        assert a["source_token"] != b["source_token"]
        assert send(client, "analyze", raw, {**CFG, "encoding": "ascii"},
                    dict(source_token=a["source_token"], method="steps", windows=[[0, 1]])).status_code == 422


@pytest.mark.parametrize("bad_byte", [0x81, 0x8D, 0x8F, 0x90, 0x9D])
def test_undefined_cp1252_byte_refused_even_in_header(bad_byte):
    with TestClient(app) as client:
        response = send(client, "preview", bytes([bad_byte]) + CP)
        assert response.status_code == 422
        assert "Cannot decode under the declared encoding" in response.text


@pytest.mark.parametrize(("raw", "encoding", "detail"), [
    (CP, "utf-8", "Cannot decode"),
    (CP, "ascii", "Cannot decode"),
    (b"\xef\xbb\xbf" + TEXT.encode("utf-8"), "windows-1252", "UTF-8 BOM"),
    (TEXT.encode("utf-16"), "windows-1252", "UTF-16/NUL"),
    (b"\x00" + CP, "windows-1252", "UTF-16/NUL"),
])
def test_wrong_encoding_refused(raw, encoding, detail):
    with TestClient(app) as client:
        response = send(client, "preview", raw, {**CFG, "encoding": encoding})
        assert response.status_code == 422
        assert detail in response.text
