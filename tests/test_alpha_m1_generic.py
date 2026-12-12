"""CHP-ASSEMBLY-01 (Structural Alpha M1): generic numeric datasets and alpha route isolation."""
import importlib
import io
import json
import subprocess
import zipfile

import pytest
from fastapi.testclient import TestClient

CSV = ("format,vitrifit-numeric-table-v1\ncolumn_id,t,g\nname,Time,Modulus\nunit,s,MPa\ndata\n"
       "0,1.25\n10,1.0\n20,0.8\n")
COLS = [{"id": "t", "name": "Time", "unit": "s"}, {"id": "g", "name": "Modulus", "unit": "MPa"}]


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(tmp_path / "lib"))
    import vitrifit2.alpha as alpha
    c = TestClient(importlib.reload(alpha).app)
    p = c.post("/api/projects", json={"name": "P"}).json()["id"]
    c.sample = c.post(f"/api/projects/{p}/samples", json={"name": "S"}).json()["id"]
    return c


def preview(c, source):
    return c.post("/api/generic-datasets/preview", json={"source": source})


def test_three_input_routes_give_identical_payload_and_save_is_immutable(client):
    sources = [{"kind": "csv_template", "csv_text": CSV, "filename": "a.csv"},
               {"kind": "paste", "columns": COLS, "text": "0\t1.25\n10\t1.0\n20\t0.8\n"},
               {"kind": "manual", "columns": COLS, "cells": [["0", "1.25"], ["10", "1.0"], ["20", "0.8"]]}]
    hashes = {preview(client, s).json()["payload_sha256"] for s in sources}
    assert len(hashes) == 1
    saved = client.post("/api/generic-datasets", json={"sample_id": client.sample, "name": "d", "source": sources[0]}).json()
    assert saved["payload_sha256"] in hashes
    assert client.get(f"/api/generic-datasets/{saved['id']}/source").content == CSV.encode()
    exported = client.get(f"/api/generic-datasets/{saved['id']}/export.csv").text
    assert preview(client, {"kind": "csv_template", "csv_text": exported}).json()["payload_sha256"] in hashes
    import sqlite3, os
    db = sqlite3.connect(os.path.join(os.environ["VITRIFIT2_DATA_DIR"], "vitrifit.sqlite3"))
    for sql in ("UPDATE generic_datasets SET name='x'", "DELETE FROM generic_datasets"):
        with pytest.raises(sqlite3.DatabaseError, match="immutable"):
            db.execute(sql)


@pytest.mark.parametrize("bad", [
    CSV.replace("table-v1", "table-v2"), CSV.replace("unit,s,MPa", "unit,s,"), CSV.replace("10,1.0", "10,"),
    CSV.replace("10,1.0", "10,nan"), CSV.replace("10,1.0", "10,1_0"), CSV + "30\n", CSV.replace("column_id,t,g", "column_id,t,t")])
def test_invalid_template_refused_without_repair(client, bad):
    assert preview(client, {"kind": "csv_template", "csv_text": bad}).status_code == 422


def test_scientific_routes_not_reachable(client):
    for method, url in [("POST", "/api/curves/x/fit"), ("GET", "/api/analyses"), ("POST", "/api/tga/analyze"),
                        ("POST", "/api/samples/x/experiments"), ("GET", "/api/v2/projects/x/hierarchy")]:
        assert client.request(method, url).status_code == 404
    paths = client.get("/api/openapi.json").json()["paths"]
    assert all(p.startswith(("/api/generic-datasets", "/api/projects", "/api/backup", "/api/v2/backup/", "/api/health"))
               for p in paths)


def test_alpha_refuses_default_library(monkeypatch):
    monkeypatch.delenv("VITRIFIT2_DATA_DIR", raising=False)
    import vitrifit2.alpha as alpha
    with pytest.raises(RuntimeError, match="disposable"):
        importlib.reload(alpha)


def test_backup_v3_verifies_and_cl68_reader_refuses(client):
    client.post("/api/generic-datasets", json={"sample_id": client.sample, "name": "d",
                                               "source": {"kind": "csv_template", "csv_text": CSV}})
    archive = client.get("/api/backup").content
    manifest = json.loads(zipfile.ZipFile(io.BytesIO(archive)).read("manifest.json"))
    assert manifest["format"] == "vitrifit2-backup-v3-alpha-generic" and manifest["generic_dataset_count"] == 1
    assert client.post("/api/v2/backup/verify", files={"file": ("b.zip", archive)}).json()["generic_dataset_count"] == 1
    old = subprocess.run(["git", "show", "03f726bbd4d91218ddd190e3327e87047784afac:vitrifit2/backup_verify.py"],
                         capture_output=True, text=True)
    if old.returncode:
        pytest.skip("CL68 baseline object not available in this checkout")
    namespace = {}
    exec(compile(old.stdout, "cl68_backup_verify", "exec"), namespace)
    with pytest.raises(ValueError, match="Unsupported backup format"):
        namespace["verify_backup_bytes"](archive)
