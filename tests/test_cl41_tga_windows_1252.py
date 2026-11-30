"""CL-41: explicit, strict Windows-1252 decoding for TGA text exports (synthetic only)."""
from __future__ import annotations

import hashlib
import json

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from vitrifit2.api import app  # noqa: E402

ROWS = [(30, "10,000"), (60, "9,950"), (90, "9,860"), (120, "9,800"), (150, "9,800"), (200, "9,795"),
        (250, "9,780"), (275, "9,600"), (300, "9,200"), (325, "8,400"), (350, "7,000")]
HEADER = "Température (°C);Masse (mg) – échantillon"


def export(encoding="cp1252", header=HEADER):
    text = header + "\r\n" + "".join(f"{t};{m}\r\n" for t, m in ROWS)
    return text.encode(encoding)


def cfg(**over):
    c = dict(encoding="windows-1252", delimiter=";", decimal_mark=",", header_rows=1, temperature_unit="C",
             mass_unit="mg", reference_mass_mg="10", gas_mode="constant", gas="N2")
    c.update(over)
    return c


@pytest.fixture(scope="module")
def client():
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def call(client, path, raw, settings, selection=None):
    data = {"settings": json.dumps(settings)}
    if selection is not None:
        data["selection"] = json.dumps(selection)
    return client.post("/api/tga/" + path, files={"file": ("tga.csv", raw, "text/csv")}, data=data)


def steps(client, raw, settings):
    p = call(client, "preview", raw, settings)
    assert p.status_code == 200, p.text
    sel = dict(source_token=p.json()["source_token"], method="steps", windows=[[0, 4], [6, 10]])
    r = call(client, "analyze", raw, settings, sel)
    assert r.status_code == 200, r.text
    return p.json(), r.json()["result"]


def test_cp1252_export_matches_utf8_twin_exactly(client):
    p1, r1 = steps(client, export("cp1252"), cfg())
    p2, r2 = steps(client, export("utf-8"), cfg(encoding="utf-8"))
    assert r1 == r2
    assert [s["loss_mg"] for s in r1["steps"]] == ["1/5", "139/50"]
    assert p1["temperature_c"] == p2["temperature_c"] and p1["physical_lines"] == list(range(2, 13))
    assert "import_warnings" not in p1 and "import_warnings" not in p2
    assert p1["settings"]["encoding"] == "windows-1252"
    assert p1["source_token"] != p2["source_token"]                       # declared encoding is bound


def test_utf8_declared_as_cp1252_warns_but_never_rewrites_numbers(client):
    raw = export("utf-8")
    p, r = steps(client, raw, cfg())
    assert any("also decode as UTF-8" in w for w in p["import_warnings"])
    assert [s["loss_mg"] for s in r["steps"]] == ["1/5", "139/50"]


@pytest.mark.parametrize("byte", [0x81, 0x8D, 0x8F, 0x90, 0x9D])
def test_undefined_cp1252_bytes_refused(client, byte):
    raw = export("cp1252").replace("é".encode("cp1252"), bytes([byte]), 1)
    r = call(client, "preview", raw, cfg())
    assert r.status_code == 422 and "Cannot decode" in r.text


def test_bom_declared_as_cp1252_refused(client):
    raw = b"\xef\xbb\xbf" + export("utf-8")
    r = call(client, "preview", raw, cfg())
    assert r.status_code == 422 and "utf-8-sig" in r.text


def test_cp1252_bytes_under_utf8_still_refused(client):
    r = call(client, "preview", export("cp1252"), cfg(encoding="utf-8"))
    assert r.status_code == 422 and "Cannot decode" in r.text


def test_legacy_utf8_token_formula_unchanged(client):
    raw = export("utf-8", header="T;m")
    settings = cfg(encoding="utf-8")
    p = call(client, "preview", raw, settings).json()
    dumped = {**settings, "columns": None}
    canonical = json.dumps(dumped, sort_keys=True, separators=(",", ":")).encode()
    expected = hashlib.sha256(b"tga-workspace-v2\0" + hashlib.sha256(raw).digest() + canonical).hexdigest()
    assert p["source_token"] == expected
    assert set(p) == {"schema", "source_token", "raw_sha256", "raw_byte_length", "settings", "point_count",
                      "temperature_c", "mass", "gas", "physical_lines"}


@pytest.mark.parametrize("bad", ["cp1252", "latin-1", "WINDOWS-1252", "iso-8859-1"])
def test_only_the_exact_literal_is_accepted(client, bad):
    assert call(client, "preview", export("cp1252"), cfg(encoding=bad)).status_code == 422
