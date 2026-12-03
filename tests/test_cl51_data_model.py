"""CL-51 Stage 1: research data-model acceptance (test/docs only, synthetic data, no schema change).

Required hierarchy: Project > Material/System > Synthesis Batch > Specimen > Measurement > Raw / Analysis / Revision.
Implemented today: Project > Sample > Specimen > Measurement > File / Analysis (+ thermal parent_id revisions).

  H  hierarchy behaviour that exists and must not regress
  G  strict-xfail capability gaps (no schema is proposed here; each needs an owner decision)
See docs/v2/proposals/CL51_BETA_READINESS.md §2.
"""
import hashlib
import json
import sqlite3
from io import BytesIO
from zipfile import ZipFile

import numpy as np
import pytest
from fastapi.testclient import TestClient

from vitrifit2.api import app, get_store
from vitrifit2.backup_verify import verify_backup_bytes
from vitrifit2.material_matrix import create_material_matrix
from vitrifit2.sample_profile import (attach_measurement_file, create_measurement, create_specimen,
                                      get_measurement_file)
from vitrifit2.tensile_workflow import import_tensile_csv
from vitrifit2.thermal_workflow import (attach_thermal_workspace_file, create_thermal_workspace_analysis,
                                        get_thermal_workspace_analysis, import_thermal_csv)


def _csv(headers, *cols):
    return (",".join(headers) + "\n" + "\n".join(",".join(repr(float(v)) for v in r) for r in zip(*cols)) + "\n").encode()


T = np.linspace(-20, 160, 61)
EP = 5 + 2000 / (1 + np.exp((T - 60) / 8))
EPP = EP * .5 * np.exp(-((T - 65) / 15) ** 2)
DMA = _csv(["T", "Ep", "Epp"], T, EP, EPP)
X = np.linspace(0, 2, 30)
TENSILE = _csv(["d", "F"], X, 40 * X)


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(tmp_path / "ws"))
    return TestClient(app), get_store()


def _dma_analysis(store, specimen, raw=DMA, conditions=None):
    m = create_measurement(store, specimen, "DMA", "temperature_ramp", conditions or {"frequency_hz": 1})
    return m, import_thermal_csv(store, m, "dma.csv", raw, method="temperature_ramp",
                                 columns={"temperature_c": "T", "storage_modulus": "Ep", "loss_modulus": "Epp"},
                                 modulus_unit="MPa")


# ============================================================ H. implemented behaviour
def test_h1_one_project_holds_several_material_systems(env):
    client, store = env
    pid = client.post("/api/projects", json={"name": "Synthetic project"}).json()["id"]
    names = ["System A", "System B", "System C"]
    for n in names:
        assert client.post(f"/api/projects/{pid}/samples", json={"name": n}).status_code == 201
    assert [s["name"] for s in client.get(f"/api/projects/{pid}/samples").json()] == names


def test_h2_repeated_same_technique_measurements_on_one_specimen_stay_distinct(env):
    _, store = env
    sample = store.create_sample(store.create_project("P"), "System A")
    spec = create_specimen(store, sample, "Specimen 1")
    a = _dma_analysis(store, spec)
    b = _dma_analysis(store, spec)                              # identical bytes, second acquisition
    assert a[0] != b[0] and a[1] != b[1]
    with store._db() as db:
        files = db.execute("SELECT id, measurement_id, sha256 FROM v2_measurement_files").fetchall()
    assert len(files) == 2 and len({f["id"] for f in files}) == 2
    assert len({f["sha256"] for f in files}) == 1               # one content-addressed blob, two file records
    assert {f["measurement_id"] for f in files} == {a[0], b[0]}


def test_h3_specimens_need_not_share_techniques(env):
    client, store = env
    sample = store.create_sample(store.create_project("P"), "System A")
    s1, s2 = create_specimen(store, sample, "S1"), create_specimen(store, sample, "S2")
    _dma_analysis(store, s1)
    create_measurement(store, s2, "Tensile", "tensile_test", {"temperature_c": 25})
    profile = client.get(f"/api/v2/samples/{sample}/profile").json()
    techniques = {sp["label"]: sorted(m["technique"] for m in sp["measurements"]) for sp in profile["specimens"]}
    assert techniques == {"S1": ["DMA"], "S2": ["Tensile"]}


def test_h4_missing_measurements_are_absent_not_zero(env):
    _, store = env
    sample = store.create_sample(store.create_project("P"), "System A")
    s1, s2 = create_specimen(store, sample, "S1"), create_specimen(store, sample, "S2")
    _, dma = _dma_analysis(store, s1)
    tm = create_measurement(store, s2, "Tensile", "tensile_test", {})
    ten = import_tensile_csv(store, tm, "t.csv", TENSILE, columns={"displacement_mm": "d", "force_n": "F"},
                             gauge_length_mm=20, width_mm=4, thickness_mm=2)
    from vitrifit2.material_matrix import get_material_matrix
    created = create_material_matrix(store, "m", [dma, ten], [25.0], 2.0)
    snap = get_material_matrix(store, created["id"] if isinstance(created, dict) else created)
    rows = snap["snapshot"]["rows"] if "snapshot" in snap else snap["rows"]
    by_source = {}
    for r in rows:
        by_source.setdefault(r["analysis_id"], set()).add(r["metric"])
    assert not any(m.startswith("tensile") for m in by_source[dma]), "DMA specimen gets no tensile rows"
    assert not any(m.startswith("dma") for m in by_source[ten]), "tensile specimen gets no DMA rows"
    assert all(r["value"] is None for r in rows if r["status"] != "available")
    assert not any(r["value"] == 0 and r["status"] != "available" for r in rows)


def test_h5_raw_blob_tampering_is_detected_on_read(env):
    _, store = env
    spec = create_specimen(store, store.create_sample(store.create_project("P"), "A"), "S1")
    m = create_measurement(store, spec, "DMA", "temperature_ramp", {})
    fid = attach_measurement_file(store, m, "dma.csv", DMA)
    assert get_measurement_file(store, fid) == DMA
    (store.blobs / hashlib.sha256(DMA).hexdigest()).write_bytes(DMA.replace(b"T,", b"X,"))
    with pytest.raises((IOError, ValueError)):
        get_measurement_file(store, fid)


def test_h6_thermal_revision_appends_and_database_refuses_rewrites(env):
    _, store = env
    spec = create_specimen(store, store.create_sample(store.create_project("P"), "A"), "S1")
    m = create_measurement(store, spec, "DMA", "temperature_ramp", {"frequency_hz": 1})
    fid = attach_thermal_workspace_file(store, m, "dma.csv", DMA)["file_id"]
    kw = dict(columns={"temperature_c": "T", "storage_modulus": "Ep", "loss_modulus": "Epp"},
              reversal_threshold_c=5, modulus_unit="MPa")
    first = create_thermal_workspace_analysis(store, m, fid, window={"row_start": 0, "row_end": 60, "direction": "heating"}, **kw)["analysis_id"]
    before = get_thermal_workspace_analysis(store, first)
    second = create_thermal_workspace_analysis(store, m, fid, window={"row_start": 10, "row_end": 50, "direction": "heating"},
                                               parent_id=first, **kw)["analysis_id"]
    assert get_thermal_workspace_analysis(store, first) == before
    assert get_thermal_workspace_analysis(store, second)["parent_id"] == first
    with store._db() as db, pytest.raises(sqlite3.DatabaseError):
        db.execute("UPDATE v2_thermal_workspace_analyses SET results_json='{}' WHERE id=?", (first,))


def test_h7_backup_contains_every_measurement_blob_and_verifies(env):
    client, store = env
    spec = create_specimen(store, store.create_sample(store.create_project("P"), "A"), "S1")
    _dma_analysis(store, spec)
    tm = create_measurement(store, spec, "Tensile", "tensile_test", {})
    import_tensile_csv(store, tm, "t.csv", TENSILE, columns={"displacement_mm": "d", "force_n": "F"},
                       gauge_length_mm=20, width_mm=4, thickness_mm=2)
    payload = client.get("/api/backup").content
    with ZipFile(BytesIO(payload)) as z:
        names = set(z.namelist())
    for raw in (DMA, TENSILE):
        assert any(n.endswith(hashlib.sha256(raw).hexdigest()) for n in names)
    report = verify_backup_bytes(payload)
    assert report.get("status", report.get("ok", True)) not in ("failed", False)


def test_h8_no_route_deletes_or_rewrites_scientific_records():
    for path, methods in app.openapi()["paths"].items():
        assert "delete" not in methods, path
        if "put" in methods or "patch" in methods:
            assert path == "/api/samples/{sample_id}/notes", path    # the only mutable record (see G3)


# ============================================================ G. capability gaps (strict xfail)
xfail = lambda reason: pytest.mark.xfail(strict=True, reason=reason)
PATHS = lambda: "\n".join(app.openapi()["paths"])


@xfail("G1: no Material/System level distinct from Synthesis Batch; 'sample' must stand for one of them")
def test_g1_material_and_batch_are_distinct_levels():
    assert "batch" in PATHS().lower() and "material" in PATHS().replace("material-matrices", "").replace("material-sources", "").lower()


@xfail("G2: no structured theoretical vs actual formulation record (only free-text sample notes / specimen metadata)")
def test_g2_formulation_record_exists():
    assert "formulation" in PATHS().lower()


@xfail("G3: sample notes are overwritten in place; earlier text (e.g. a recorded formulation) is not retrievable")
def test_g3_sample_note_history_is_retained(env):
    client, store = env
    sid = store.create_sample(store.create_project("P"), "A")
    client.put(f"/api/samples/{sid}/notes", json={"text": "theoretical: 1.00 eq", "revision": 0})
    client.put(f"/api/samples/{sid}/notes", json={"text": "actual: 0.97 eq", "revision": 1})
    with store._db() as db:
        texts = [r[0] for r in db.execute("SELECT * FROM sqlite_master WHERE name LIKE '%note%histor%'")]
    assert texts, "previous note revision must remain retrievable"


@xfail("G4: raw-file and analysis rows rely on application code only; no DB trigger refuses UPDATE/DELETE")
@pytest.mark.parametrize("table", ["v2_measurement_files", "v2_measurement_analyses"])
def test_g4_raw_and_analysis_rows_are_immutable_at_database_level(env, table):
    _, store = env
    spec = create_specimen(store, store.create_sample(store.create_project("P"), "A"), "S1")
    _dma_analysis(store, spec)
    with store._db() as db, pytest.raises(sqlite3.DatabaseError):
        db.execute(f"UPDATE {table} SET created_at='tampered'")


@xfail("G5: TGA and FTIR analyses are stateless; they are not linked to specimens/measurements or in the backup")
@pytest.mark.parametrize("technique", ["tga", "ftir"])
def test_g5_tga_ftir_results_are_saved_in_the_hierarchy(technique):
    assert any(p.startswith(f"/api/v2/measurements/{{measurement_id}}/{technique}") for p in app.openapi()["paths"])


@xfail("G6: stress-relaxation experiments hang off samples (legacy), not specimens; cannot sit beside DMA/tensile of the same specimen")
def test_g6_relaxation_is_specimen_scoped():
    assert any("specimen" in p and "relax" in p or "/v2/measurements/{measurement_id}/relaxation" in p
               for p in app.openapi()["paths"])
