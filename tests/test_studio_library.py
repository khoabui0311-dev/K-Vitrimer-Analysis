"""DMA & Tensile Studio projects in the research library: save, back up, restore, reopen. Synthetic data only."""
import io
import json
import sqlite3
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from fastapi.testclient import TestClient

from tests.test_dma_protocols import full_ws
from vitrifit2 import studio_library
from vitrifit2.api import app
from vitrifit2.backup_restore import restore_backup_bytes
from vitrifit2.backup_verify import verify_backup_bytes
from vitrifit2.persistence import VitriFitStore
from vitrifit_dma.asgi import create_studio
from vitrifit_dma.workspace import Workspace

API = "/api/mechanical-studio/api"
FIXTURES = Path(__file__).parent / "fixtures"
FILES = ["dma_protocols_baseline/baseline_45.vdma", "tensile_v45_demo.vdma"]


def plain(project):
    return {k: v for k, v in project.items() if k != "saved_at"}


def full_project():
    """Ramps, protocols, tensile specimens with a correction, and cyclic tests in one project."""
    ws = full_ws()
    ws.tensile.load_demo()
    ws.tensile.cyclic.load_demo()
    ws.tensile.set_mechanics("Film A-1", {"corrections": {"strain_zero": {"value": .1, "unit": "%"}}})
    return json.loads(json.dumps(ws.to_project()))


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(tmp_path / "lib"))
    c = TestClient(app)
    assert c.post(f"{API}/new", json={}).status_code == 200
    yield c
    c.post(f"{API}/new", json={})


def save(c, name="Films", **more):
    r = c.post(f"{API}/library/save", json={"name": name, **more})
    assert r.status_code == 200, r.text
    return r.json()["entry"]


def open_file(c, project):
    r = c.post(f"{API}/project", json=project)
    assert r.status_code == 200, r.text


def rewrite(payload, change):
    out = io.BytesIO()
    with ZipFile(io.BytesIO(payload)) as src, ZipFile(out, "w", ZIP_DEFLATED) as dst:
        for name in src.namelist():
            data = change(name, src.read(name))
            if data is not None:
                dst.writestr(name, data)
    return out.getvalue()


def relabel(version):
    return lambda name, data: json.dumps({**json.loads(data), "format": f"vitrifit2-backup-{version}"}).encode() if name == "manifest.json" else data


def test_save_backup_restore_and_reopen_keep_the_whole_project(client, tmp_path, monkeypatch):
    open_file(client, full_project())
    entry = save(client)
    assert entry["version"] == 1 and all(entry["contents"].values())
    before, state = plain(client.get(f"{API}/project").json()), client.get(f"{API}/state").json()
    protocols = client.get(f"{API}/protocols/state").json()

    payload = client.get("/api/backup").content
    manifest = json.loads(ZipFile(io.BytesIO(payload)).read("manifest.json"))
    assert manifest["format"] == "vitrifit2-backup-v4" and len(manifest["original_file_hashes"]) == 1
    checked = client.post("/api/v2/backup/verify", files={"file": ("b.zip", payload)}).json()
    assert checked["studio_project_count"] == 1 and checked["status"] == "verified"
    target = tmp_path / "restored"
    done = client.post("/api/v2/backup/restore", files={"file": ("b.zip", payload)}, data={"target_dir": str(target)})
    assert done.status_code == 201 and done.json()["studio_project_count"] == 1

    # Another library and another open project: everything below comes from the restored folder.
    client.post(f"{API}/new", json={})
    (tmp_path / "lib").rename(tmp_path / "gone")
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(target))
    (found,) = client.get(f"{API}/library").json()["projects"]
    opened = client.post(f"{API}/library/open", json={"id": found["id"]}).json()
    assert opened["report"] and all(r["data_identical"] for r in opened["report"])
    assert plain(client.get(f"{API}/project").json()) == before
    again = client.get(f"{API}/state").json()
    assert {**again, "project_token": None} == {**state, "project_token": None}
    assert client.get(f"{API}/protocols/state").json() == protocols
    assert verify_backup_bytes(client.get("/api/backup").content)["studio_project_count"] == 1


@pytest.mark.parametrize("name", FILES)
def test_existing_files_open_can_be_kept_and_are_stored_unchanged(client, name):
    project = json.loads((FIXTURES / name).read_text("utf-8"))
    open_file(client, project)
    entry = save(client, project["name"])
    stored, _ = studio_library.load(VitriFitStore(client_root()), entry["id"])
    assert plain(stored) == plain(project)
    # The stored bytes are a .vdma file by themselves.
    assert Workspace().load_project(stored)


def client_root():
    import os
    return os.environ["VITRIFIT2_DATA_DIR"]


def test_versions_add_up_and_earlier_ones_stay(client):
    client.post(f"{API}/demo", json={})
    first = save(client)
    assert save(client)["unchanged"] and save(client)["version"] == 1
    client.post(f"{API}/sample/Film A-1/meta", json={"label": "Renamed"})
    second = save(client, "Films, checked")
    assert (second["project_id"], second["version"], second["unchanged"]) == (first["project_id"], 2, False)
    copy = save(client, "Copy", as_new=True)
    assert copy["project_id"] != first["project_id"] and copy["version"] == 1
    listed = client.get(f"{API}/library").json()
    assert [(p["name"], [v["version"] for v in p["versions"]]) for p in listed["projects"]] == [("Copy", [1]), ("Films, checked", [2, 1])]
    assert listed["open"]["id"] == copy["id"]

    # Version 1 is as it was. It cannot silently become the newest one.
    r = client.post(f"{API}/library/open", json={"id": first["id"]}).json()
    assert r["state"]["name"] == "Films" and r["state"]["samples"][0]["label"] == "Film A-1"
    refused = client.post(f"{API}/library/save", json={"name": "Films"})
    assert refused.status_code == 400 and "version 2" in refused.json()["error"]
    assert save(client, "From version 1", as_new=True)["version"] == 1


def test_a_new_or_opened_file_is_not_a_version_of_the_last_project(client):
    client.post(f"{API}/demo", json={})
    first = save(client)
    for start in (lambda: client.post(f"{API}/new", json={}), lambda: open_file(client, full_project()), lambda: client.post(f"{API}/demo", json={})):
        start()
        assert client.get(f"{API}/library").json()["open"] is None
    assert save(client)["project_id"] != first["project_id"]


def test_a_page_of_another_project_saves_nothing(client):
    old = client.get(f"{API}/state").json()["project_token"]
    client.post(f"{API}/demo", json={})
    r = client.post(f"{API}/library/save", json={"name": "Wrong"}, headers={"X-VitriFit-Project": old})
    assert r.status_code == 409 and client.get(f"{API}/library").json()["projects"] == []


def test_a_failed_open_or_save_keeps_the_open_project(client):
    client.post(f"{API}/demo", json={})
    entry, store = save(client), VitriFitStore(client_root())
    token = client.get(f"{API}/state").json()["project_token"]
    assert client.post(f"{API}/library/save", json={"name": "  "}).status_code == 400
    assert client.post(f"{API}/library/open", json={"id": "nothing"}).status_code == 400
    (blob,) = [p for p in store.blobs.iterdir()]
    good = blob.read_bytes()
    blob.write_bytes(good.replace(b"Film A-1", b"Film X-1", 1))
    assert "SHA-256" in client.post(f"{API}/library/open", json={"id": entry["id"]}).json()["error"]
    blob.unlink()
    assert "missing" in client.post(f"{API}/library/open", json={"id": entry["id"]}).json()["error"]
    assert client.get(f"{API}/state").json()["project_token"] == token


def test_a_library_without_studio_projects_keeps_its_format(client, tmp_path):
    assert client.get(f"{API}/library").json() == {"available": True, "projects": [], "open": None}
    payload = client.get("/api/backup").content
    snapshot = tmp_path / "s.sqlite3"
    snapshot.write_bytes(ZipFile(io.BytesIO(payload)).read("vitrifit.sqlite3"))
    db = sqlite3.connect(snapshot)
    assert not studio_library.has_table(db)
    db.close()
    for version in ("v1", "v2"):  # older backups still verify and restore
        older = rewrite(payload, relabel(version))
        assert verify_backup_bytes(older)["studio_project_count"] == 0
        assert restore_backup_bytes(older, str(tmp_path / version), Path(client_root()))["status"] == "restored"
    with pytest.raises(ValueError, match="must carry its saved studio projects"):
        verify_backup_bytes(rewrite(payload, relabel("v4")))


@pytest.mark.parametrize("version", ["v2", "v3"])
def test_a_backup_that_would_lose_studio_projects_is_refused(client, version):
    client.post(f"{API}/demo", json={})
    save(client)
    payload = client.get("/api/backup").content
    with pytest.raises(ValueError, match="lacks the files"):
        verify_backup_bytes(rewrite(payload, relabel(version)))

    def without(name, data):
        if name == "manifest.json":
            return json.dumps({**json.loads(data), "original_file_hashes": []}).encode()
        return None if name.startswith("raw_blobs/") else data
    with pytest.raises(ValueError, match="lost its file"):
        verify_backup_bytes(rewrite(payload, without))


def test_datasets_and_studio_projects_share_one_backup(client):
    from tests.test_chp_assembly01_numeric import _sample, _save_all
    _save_all(client, _sample(client))
    client.post(f"{API}/demo", json={})
    save(client)
    report = verify_backup_bytes(client.get("/api/backup").content)
    assert (report["format"], report["numeric_dataset_count"], report["studio_project_count"]) == ("vitrifit2-backup-v4", 3, 1)


def test_the_standalone_studio_has_no_library():
    alone = TestClient(create_studio())
    assert alone.get("/api/library").json()["available"] is False
    assert alone.post("/api/library/save", json={"name": "x"}).status_code == 404
