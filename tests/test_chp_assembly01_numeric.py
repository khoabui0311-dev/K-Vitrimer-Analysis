"""CHP-ASSEMBLY-01 (M1): generic numeric dataset input, save/reopen, CSV, backup v3 and alpha route isolation."""
import io
import json
import sqlite3
import zipfile

import pytest
from fastapi.testclient import TestClient

from vitrifit2 import numeric_dataset as nd
from vitrifit2.api import ALPHA_ROUTES, app
from vitrifit2.backup_restore import restore_backup_bytes
from vitrifit2.backup_verify import verify_backup_bytes
from vitrifit2.persistence import VitriFitStore

PASTE = "Time\tSignal A\tRatio\r\ns\tmV\t1\r\n0\t1.5\t-2\r\n2\t-1.7e-3\t3\r\n1\t.5\t0\r\n"
TEMPLATE = b"#vitrifit-numeric-template,v1\nTime,Signal A,Ratio\ns,mV,1\n0,1.5,-2\n2,-1.7e-3,3\n1,.5,0\n"
MANUAL = {"names": ["Time", "Signal A", "Ratio"], "units": ["s", "mV", "1"],
          "cells": [["0", "1.5", "-2"], ["2", "-1.7e-3", "3"], ["1", ".5", "0"]]}
ROWS = [[0.0, 1.5, -2.0], [2.0, -0.0017, 3.0], [1.0, 0.5, 0.0]]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(tmp_path / "lib"))
    monkeypatch.setenv("VITRIFIT2_PROFILE", "alpha")
    return TestClient(app)


def _sample(c):
    project = c.post("/api/projects", json={"name": "P"}).json()["id"]
    return c.post(f"/api/projects/{project}/samples", json={"name": "S"}).json()["id"]


def _save_all(c, sample):
    a = c.post(f"/api/v2/numeric/samples/{sample}/datasets",
               json={"kind": "paste", "text": PASTE, "request_id": "paste-0001", "title": "pasted"})
    b = c.post(f"/api/v2/numeric/samples/{sample}/datasets/template", files={"file": ("run 1.csv", TEMPLATE)},
               data={"request_id": "tmpl-0001", "title": "template"})
    m = c.post(f"/api/v2/numeric/samples/{sample}/datasets",
               json={"kind": "manual", "manual": MANUAL, "request_id": "manu-0001", "title": "manual"})
    assert (a.status_code, b.status_code, m.status_code) == (201, 201, 201), (a.text, b.text, m.text)
    return a.json(), b.json(), m.json()


# ---------------------------------------------------------------- contract
def test_three_input_routes_give_one_dataset_in_source_order():
    datasets = [nd.build_dataset(*nd.parse_input(k, text=PASTE, template=TEMPLATE, manual=MANUAL)[:2])
                for k in nd.KINDS]
    assert datasets[0] == datasets[1] == datasets[2]
    ds = datasets[0]
    assert ds["columns"] == [{"id": "c1", "name": "Time", "unit": "s"}, {"id": "c2", "name": "Signal A", "unit": "mV"},
                             {"id": "c3", "name": "Ratio", "unit": "1"}]
    assert ds["rows"] == ROWS                         # unsorted X, negatives and zeros kept exactly
    assert ds["display"] == {"x": "c1", "y1": "c2", "y2": "c3"}


def test_comma_paste_and_two_columns_without_y2():
    ds = nd.build_dataset(*nd.parse_paste("a,b\nK,Pa\n1,2\n")[:2])
    assert ds["display"] == {"x": "c1", "y1": "c2", "y2": None} and ds["rows"] == [[1.0, 2.0]]


@pytest.mark.parametrize("text, message", [
    ("a\tb\ns\tmV\n1\t\n", "Row 3, column 2"),
    ("a\tb\ns\tmV\n1\tNaN\n", "not a finite"),
    ("a\tb\ns\tmV\n1\tinf\n", "not a finite"),
    ("a\tb\ns\tmV\n1\t1e999\n", "finite number range"),
    ("a\tb\ns\tmV\n1\t1,5\n", "not a finite"),
    ("a\tb\ns\tmV\n1\t2 mV\n", "not a finite"),
    ("a\tb\ns\tmV\n1\t2\t3\n", "Row 3 has 3 cells"),
    ("a\tb\ns\tmV\n1\n", "Row 3 has 1 cells"),
    ("a\tb\ns\t\n1\t2\n", "explicit unit"),
    ("a\t\ns\tmV\n1\t2\n", "needs a name"),
    ("a\ta\ns\tmV\n1\t2\n", "unique"),
    ("a\nmV\n1\n", "2 to 32 columns"),
    ("a\tb\ns\tmV\n1\t2\n\n3\t4\n", "Line 4 is blank"),
    ("a\tb\ns\tmV\n", "names line, a units line and at least one data line"),
])
def test_invalid_paste_is_refused_with_location(text, message):
    with pytest.raises(ValueError, match=message):
        nd.parse_paste(text)


@pytest.mark.parametrize("data, message", [
    (b"Time,Signal\ns,mV\n1,2\n", "Not a VitriFit numeric template"),
    (b"#vitrifit-numeric-template,v2\nT,S\ns,mV\n1,2\n", "Unsupported template version"),
    (b"#vitrifit-numeric-template,v1\nT,S\ns,mV\n", "at least one data line"),
    (b"#vitrifit-numeric-template,v1\nT,S\ns,mV\n1,\xff\n", "UTF-8"),
    (b"#vitrifit-numeric-template,v1\nT,S\ns,mV\n1,2,3\n", "Row 4 has 3 cells"),
])
def test_invalid_template_is_refused(data, message):
    with pytest.raises(ValueError, match=message):
        nd.parse_template(data)


def test_display_mapping_is_separate_and_strict():
    columns, rows, _ = nd.parse_paste(PASTE)
    assert nd.build_dataset(columns, rows, {"x": "c3", "y1": "c1", "y2": None})["rows"] == ROWS
    for bad in ({"x": "c1", "y1": "c1", "y2": None}, {"x": "c1", "y1": "c9", "y2": None}, {"x": "c1", "y1": "c2"}):
        with pytest.raises(ValueError):
            nd.build_dataset(columns, rows, bad)


def test_csv_export_is_template_v1_and_reimports_equal():
    ds = nd.build_dataset(*nd.parse_paste(PASTE)[:2])
    again = nd.build_dataset(*nd.parse_template(nd.dataset_csv(ds).encode())[:2])
    assert again == ds and nd.dataset_csv(ds).startswith("#vitrifit-numeric-template,v1\nTime,Signal A,Ratio\ns,mV,1\n")


# ---------------------------------------------------------------- save / reopen / immutability
def test_save_reopen_restart_original_bytes_and_immutability(client, tmp_path):
    sample = _sample(client)
    pasted, template, manual = _save_all(client, sample)
    assert pasted["dataset"] == template["dataset"] == manual["dataset"]
    assert template["source_name"] == "run 1.csv"
    fresh = TestClient(app)                          # new client and store objects on the same directory
    assert [d["title"] for d in fresh.get(f"/api/v2/numeric/samples/{sample}/datasets").json()] == \
        ["pasted", "template", "manual"]
    assert fresh.get(f"/api/v2/numeric/datasets/{pasted['id']}").json()["dataset"]["rows"] == ROWS
    assert fresh.get(f"/api/v2/numeric/datasets/{pasted['id']}/source").content == PASTE.encode()   # CRLF kept
    assert fresh.get(f"/api/v2/numeric/datasets/{template['id']}/source").content == TEMPLATE
    assert json.loads(fresh.get(f"/api/v2/numeric/datasets/{manual['id']}/source").content) == MANUAL
    db = sqlite3.connect(tmp_path / "lib" / "vitrifit.sqlite3")
    for sql in ("UPDATE v2_generic_datasets SET title='x'", "DELETE FROM v2_generic_datasets"):
        with pytest.raises(sqlite3.DatabaseError, match="immutable"):
            db.execute(sql)
    # the generic catalog never appears as a relaxation experiment
    assert db.execute("SELECT COUNT(*) FROM experiments").fetchone()[0] == 0


def test_request_id_is_idempotent_and_conflicts_are_refused(client):
    sample = _sample(client)
    body = {"kind": "paste", "text": PASTE, "request_id": "same-0001", "title": "t"}
    first = client.post(f"/api/v2/numeric/samples/{sample}/datasets", json=body).json()
    assert client.post(f"/api/v2/numeric/samples/{sample}/datasets", json=body).json()["id"] == first["id"]
    clash = client.post(f"/api/v2/numeric/samples/{sample}/datasets", json={**body, "title": "other"})
    assert clash.status_code == 409
    assert len(client.get(f"/api/v2/numeric/samples/{sample}/datasets").json()) == 1


def test_invalid_input_saves_nothing(client):
    sample = _sample(client)
    for body in ({"kind": "paste", "text": "a\tb\ns\tmV\n1\tx\n"}, {"kind": "manual", "manual": {**MANUAL, "units": ["s", "", "1"]}},
                 {"kind": "paste", "text": PASTE, "manual": MANUAL}):
        r = client.post(f"/api/v2/numeric/samples/{sample}/datasets", json={**body, "request_id": "bad-00001", "title": "t"})
        assert r.status_code == 422, r.text
    assert client.post("/api/v2/numeric/samples/nope/datasets",
                       json={"kind": "paste", "text": PASTE, "request_id": "bad-00002", "title": "t"}).status_code == 404
    assert client.get(f"/api/v2/numeric/samples/{sample}/datasets").json() == []


def test_reopen_detects_a_damaged_original(client, tmp_path):
    sample = _sample(client)
    saved = _save_all(client, sample)[0]
    (tmp_path / "lib" / "raw_blobs" / saved["source_sha256"]).write_bytes(b"changed")
    with pytest.raises(IOError, match="missing or corrupt"):
        nd.get_dataset(VitriFitStore(tmp_path / "lib"), saved["id"])


def test_preview_and_unsaved_export_write_nothing(client, tmp_path):
    preview = client.post("/api/v2/numeric/preview", json={"kind": "paste", "text": PASTE})
    assert preview.status_code == 200 and preview.json()["rows"] == ROWS
    assert client.post("/api/v2/numeric/preview/template", files={"file": ("t.csv", TEMPLATE)}).json() == preview.json()
    csv = client.post("/api/v2/numeric/export.csv", json={"kind": "manual", "manual": MANUAL})
    assert csv.text == nd.dataset_csv(preview.json())
    assert not (tmp_path / "lib" / "raw_blobs").exists() or not any((tmp_path / "lib" / "raw_blobs").iterdir())


# ---------------------------------------------------------------- backup
def _rewrite(payload, change):
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(payload)) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for name in src.namelist():
            data = change(name, src.read(name))
            if data is not None:
                dst.writestr(name, data)
    return out.getvalue()


def test_library_without_generic_data_stays_v2(tmp_path):
    store = VitriFitStore(tmp_path)
    store.create_sample(store.create_project("P"), "S")
    nd.ensure_schema(store)                          # an empty catalog does not change the archive format
    assert verify_backup_bytes(store.export_backup_bytes())["format"] == "vitrifit2-backup-v2"


def test_backup_v3_verify_restore_and_reopen(client, tmp_path):
    sample = _sample(client)
    saved = _save_all(client, sample)
    payload = client.get("/api/backup").content
    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        assert json.loads(z.read("manifest.json"))["format"] == "vitrifit2-backup-v3"
    report = client.post("/api/v2/backup/verify", files={"file": ("b.zip", payload)}).json()
    assert report["format"] == "vitrifit2-backup-v3" and report["numeric_dataset_count"] == 3
    restored = restore_backup_bytes(payload, str(tmp_path / "restored"), tmp_path / "lib")
    assert restored["numeric_dataset_count"] == 3
    again = VitriFitStore(tmp_path / "restored")
    for rec in saved:
        reopened = nd.get_dataset(again, rec["id"])
        assert reopened["dataset"] == rec["dataset"] and reopened["source_sha256"] == rec["source_sha256"]
    assert nd.get_source(again, saved[0]["id"])[0] == PASTE.encode()


def test_v3_archive_is_refused_by_a_v1_v2_reader_and_damage_is_refused(client):
    sample = _sample(client)
    saved = _save_all(client, sample)
    payload = client.get("/api/backup").content
    # A reader that knows only v1/v2 (CL68 and earlier) refuses on the format before reading data.
    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        assert json.loads(z.read("manifest.json"))["format"] not in ("vitrifit2-backup-v1", "vitrifit2-backup-v2")

    def relabel(name, data):
        if name == "manifest.json":
            return json.dumps({**json.loads(data), "format": "vitrifit2-backup-v2"}).encode()
        return data
    with pytest.raises(ValueError, match="require a vitrifit2-backup-v3"):
        verify_backup_bytes(_rewrite(payload, relabel))

    source = saved[0]["source_sha256"]

    def drop(name, data):
        if name == "manifest.json":
            m = json.loads(data)
            return json.dumps({**m, "original_file_hashes": [h for h in m["original_file_hashes"] if h != source]}).encode()
        return None if name == "raw_blobs/" + source else data
    with pytest.raises(ValueError, match="do not match|lost its original"):
        verify_backup_bytes(_rewrite(payload, drop))

    def tamper(name, data):
        if name != "vitrifit.sqlite3":
            return data
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "db"
            f.write_bytes(data)
            db = sqlite3.connect(f)
            db.execute("DROP TRIGGER v2_generic_datasets_immutable_u")
            db.execute("UPDATE v2_generic_datasets SET dataset_json=replace(dataset_json,'1.5','1.6')")
            db.commit()
            db.close()
            return f.read_bytes()
    with pytest.raises(ValueError, match="Invalid or incomplete|digest"):
        verify_backup_bytes(_rewrite(payload, tamper))


def test_v3_without_generic_rows_is_refused(tmp_path):
    store = VitriFitStore(tmp_path)
    store.create_sample(store.create_project("P"), "S")

    def relabel(name, data):
        if name == "manifest.json":
            return json.dumps({**json.loads(data), "format": "vitrifit2-backup-v3"}).encode()
        return data
    with pytest.raises(ValueError, match="must carry"):
        verify_backup_bytes(_rewrite(store.export_backup_bytes(), relabel))


# ---------------------------------------------------------------- alpha route isolation
@pytest.mark.parametrize("method, path", [
    ("GET", "/api/analyses"), ("GET", "/api/openapi.json"), ("GET", "/api/docs"), ("POST", "/api/compare"),
    ("POST", "/api/curves/x/fit"), ("GET", "/api/v2/projects/x/hierarchy"), ("POST", "/api/v2/ftir/preview"),
    ("GET", "/api/v2/tga/x"), ("POST", "/api/experiments"), ("GET", "/api/figures"), ("GET", "/api/nonexistent"),
    ("GET", "/api/v2/numeric/datasets/../../analyses"), ("GET", "/redoc"), ("GET", "/docs/oauth2-redirect"),
])
def test_alpha_refuses_unqualified_routes(client, method, path):
    r = client.request(method, path)
    assert r.status_code == 404 and r.json()["detail"] == "Not available in the Structural Alpha"


@pytest.mark.parametrize("method, path", [
    ("DELETE", "/api/projects"), ("PUT", "/api/projects"), ("GET", "/api/v2/numeric/preview"),
    ("POST", "/api/backup"), ("POST", "/"), ("PUT", "/index.html"),
])
def test_alpha_refuses_unsupported_methods(client, method, path):
    assert client.request(method, path).status_code == 405


def test_alpha_routes_exist_and_profile_is_reported(client):
    assert client.get("/api/profile").json() == {"profile": "alpha"}
    assert client.get("/api/health").status_code == 200
    import re
    from vitrifit2.numeric_api import router as numeric_router
    from vitrifit2.sample_api import router as sample_router
    routes = [*app.routes, *sample_router.routes, *numeric_router.routes]   # included routers may be lazy
    real = {(m, r.path) for r in routes for m in getattr(r, "methods", ()) or ()}
    for method, rx in ALPHA_ROUTES:
        assert any(m == method and rx.fullmatch(re.sub(r"\{[^}]+\}", "abc123", p)) for m, p in real), rx.pattern


def test_full_profile_unchanged_and_unknown_profile_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("VITRIFIT2_PROFILE", raising=False)
    c = TestClient(app)
    assert c.get("/api/profile").json() == {"profile": "full"} and c.get("/api/analyses").status_code == 200
    monkeypatch.setenv("VITRIFIT2_PROFILE", "Alpha ")
    assert c.get("/api/health").status_code == 503 and c.get("/api/profile").status_code == 503
