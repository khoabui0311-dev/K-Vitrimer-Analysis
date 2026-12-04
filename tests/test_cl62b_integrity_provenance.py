"""CL-62B: data integrity (CL-51 G4) and provenance (owner decisions D-2, D-5).

G4  SQLite refuses UPDATE/DELETE on measurement files and saved analyses; new rows still work;
    an older library gains the protection on first use without any row changing; backups
    restore with the protection in place.
D-2 Assumed relaxation units need explicit acknowledgement on every import path. The
    acknowledgement and the exact assumptions are persisted, survive reopen and backup/restore.
D-5 Provenance notices are derived only from recorded fields, never stored, never recalculate
    or block anything; records that do not record their unit handling get no claim.
Synthetic data only.
"""
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from tests.out_of_band import edited_outside_the_app
from tests.test_cl50_rheology_tensile_safety import (FREQ_COLS, GEOMETRY, LEGACY_RHEO_KEYS, LEGACY_TENSILE_KEYS,
                                                     raw)
from vitrifit2.api import app, get_store
from vitrifit2.backup_verify import verify_backup_bytes
from vitrifit2.import_adapter import preview_relaxation_upload
from vitrifit2.record_immutability import TRIGGER_NAMES
from vitrifit2.record_provenance import measurement_analysis_provenance, relaxation_import_provenance
from vitrifit2.sample_profile import create_measurement, create_specimen

V2 = "/api/v2"
TABLES = ("v2_measurement_files", "v2_measurement_analyses")
DMA_COLS = {"temperature_c": "T", "storage_modulus": "Ep", "loss_modulus": "Epp"}
DMA_CSV = ("T,Ep,Epp\n" + "\n".join(f"{t},{2000 - 10 * t},{100 + t}" for t in range(20, 120, 2)) + "\n").encode()
UNITLESS = b"150.0,\nTime,Modulus\n1,2.0\n2,1.8\n4,1.62\n8,1.458\n16,1.3122\n"
DECLARED = b"150.0,\nTime (s),Modulus (MPa)\n1,2.0\n2,1.8\n4,1.62\n8,1.458\n16,1.3122\n"


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(tmp_path / "ws"))
    c, store = TestClient(app), get_store()
    sample = store.create_sample(store.create_project("Synthetic"), "Material A")
    spec = create_specimen(store, sample, "S1")
    m = lambda tech, method: create_measurement(store, spec, tech, method, {"frequency_hz": 1})

    def ok(r, code=201):
        assert r.status_code == code, r.text[:400]
        return r.json()

    ids = {
        "dma": ok(c.post(f"{V2}/measurements/{m('DMA', 'temperature_ramp')}/thermal/import",
                         files={"file": ("dma.csv", DMA_CSV, "text/csv")},
                         data={"method": "temperature_ramp", "columns_json": json.dumps(DMA_COLS),
                               "modulus_unit": "MPa"}))["analysis_id"],
        "rheo": ok(c.post(f"{V2}/measurements/{m('Rheology', 'frequency_sweep')}/rheology/import",
                          files={"file": ("f.csv", raw("freq_maxwell_hz.csv"), "text/csv")},
                          data={"method": "frequency_sweep", "columns_json": json.dumps(FREQ_COLS("f_Hz")),
                                "frequency_unit": "Hz", "modulus_unit": "Pa"}))["analysis_id"],
        "tensile": ok(c.post(f"{V2}/measurements/{m('Tensile', 'tensile_test')}/tensile/import",
                             files={"file": ("t.csv", raw("tensile_linear_n_mm.csv"), "text/csv")},
                             data={"columns_json": json.dumps({"displacement_mm": "extension_mm", "force_n": "load_N"}),
                                   **GEOMETRY}))["analysis_id"],
    }
    return c, store, sample, ids


def rows(store, table):
    with store._db() as db:
        return [tuple(r) for r in db.execute(f"SELECT * FROM {table} ORDER BY id")]


def triggers(store):
    with store._db() as db:
        return {n for (n,) in db.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}


def data_dump(store):
    with store._db() as db:
        return [line for line in db.iterdump() if not line.startswith("CREATE TRIGGER")]


# ============================================================ G4. database-level immutability
@pytest.mark.parametrize("table", TABLES)
@pytest.mark.parametrize("statement", ["UPDATE {t} SET created_at='tampered'", "UPDATE {t} SET id=id",
                                       "DELETE FROM {t}"])
def test_g4_files_and_analyses_refuse_update_and_delete(lab, table, statement):
    _, store, _, _ = lab
    before = rows(store, table)
    assert len(before) == 3
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        with store._db() as db:
            db.execute(statement.format(t=table))
    assert rows(store, table) == before


def test_g4_new_rows_and_revisions_still_work(lab):
    c, store, _, _ = lab
    mid = create_measurement(store, create_specimen(store, store.create_sample(store.create_project("Q"), "B"), "S2"),
                             "Rheology", "amplitude_sweep", {"frequency_hz": 1})
    first = c.post(f"{V2}/measurements/{mid}/rheology/import",
                   files={"file": ("a.csv", raw("amp_lvr_percent.csv"), "text/csv")},
                   data={"method": "amplitude_sweep", "modulus_unit": "Pa", "strain_unit": "%",
                         "columns_json": json.dumps({"strain_percent": "strain_pct", "storage_modulus": "Gp"})})
    assert first.status_code == 201, first.text
    before = {t: rows(store, t) for t in TABLES}
    new = c.post(f"{V2}/rheology/analyses/{first.json()['analysis_id']}/reanalyze", json={"departure_fraction": 0.2})
    assert new.status_code == 201, new.text                      # a revision is a new row, never an edit
    after = rows(store, "v2_measurement_analyses")
    assert set(before["v2_measurement_analyses"]) < set(after) and len(after) == len(before["v2_measurement_analyses"]) + 1
    assert rows(store, "v2_measurement_files") == before["v2_measurement_files"]


def test_g4_older_library_gains_protection_without_any_row_changing(lab):
    c, store, _, ids = lab
    with store._db() as db:                      # as a library written before CL-62B: no triggers
        for name in TRIGGER_NAMES:
            db.execute(f"DROP TRIGGER {name}")
    assert not set(TRIGGER_NAMES) & triggers(store)
    snapshot = data_dump(store)
    assert c.get(f"{V2}/rheology/analyses/{ids['rheo']}").status_code == 200     # ordinary first use
    assert set(TRIGGER_NAMES) <= triggers(store)
    assert data_dump(store) == snapshot
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        with store._db() as db:
            db.execute("DELETE FROM v2_measurement_files")


def test_g4_backup_restores_with_protection_and_identical_rows(lab, tmp_path, monkeypatch):
    c, store, _, _ = lab
    payload = c.get("/api/backup").content
    assert verify_backup_bytes(payload)["status"] == "verified"
    target = tmp_path / "restored"
    r = c.post(f"{V2}/backup/restore", files={"file": ("b.zip", payload, "application/zip")},
               data={"target_dir": str(target)})
    assert r.status_code == 201, r.text
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(target))
    restored = get_store()
    assert set(TRIGGER_NAMES) <= triggers(restored)
    for t in TABLES:
        assert rows(restored, t) == rows(store, t)
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            with restored._db() as db:
                db.execute(f"UPDATE {t} SET created_at='x'")


# ============================================================ D-2. assumed relaxation units
def test_d2_plain_import_refuses_assumed_units_without_acknowledgement_and_saves_nothing(lab):
    c, store, sample, _ = lab
    blobs = sorted(store.blobs.glob("*"))
    r = c.post(f"/api/samples/{sample}/experiments", files={"file": ("r.csv", UNITLESS, "text/csv")})
    assert r.status_code == 422
    assert "Time as s" in r.text and "Modulus as MPa" in r.text and "acknowledge" in r.text
    assert c.get(f"/api/samples/{sample}/experiments").json() == []
    assert sorted(store.blobs.glob("*")) == blobs


def test_d2_guided_import_still_refuses_without_acknowledgement(lab):
    c, _, sample, _ = lab
    preview = preview_relaxation_upload("r.csv", UNITLESS)
    assert preview["assumed_units"] == {preview["curves"][0]["source_curve_id"]: {"Time": "s", "Modulus": "MPa"}}
    meta = {"preview_sha256": preview["file_sha256"], "preview_curve_count": 1}
    r = c.post(f"/api/samples/{sample}/experiments", files={"file": ("r.csv", UNITLESS, "text/csv")},
               data={"metadata": json.dumps(meta), "request_id": "6f1d2c3b-0000-4000-8000-000000000001"})
    assert r.status_code == 422 and "acknowledge" in r.text


def _import(c, sample, raw_bytes, ack):
    meta = {"review_warnings_acknowledged": True} if ack else {}
    r = c.post(f"/api/samples/{sample}/experiments", files={"file": ("r.csv", raw_bytes, "text/csv")},
               data={"metadata": json.dumps(meta)})
    assert r.status_code == 201, r.text
    return r.json()["experiment_id"]


def test_d2_acknowledgement_and_assumptions_persist_through_reopen_and_restore(lab, tmp_path, monkeypatch):
    c, store, sample, _ = lab
    eid = _import(c, sample, UNITLESS, ack=True)
    (exp,) = c.get(f"/api/samples/{sample}/experiments").json()
    record = exp["metadata"]["unit_assumptions"]
    curve = exp["metadata"]["curve_quality"][0]["source_curve_id"]
    assert record["assumed_units"] == {curve: {"Time": "s", "Modulus": "MPa"}}
    assert record["acknowledgement_required"] is True and record["acknowledged"] is True
    assert isinstance(record["acknowledged_at"], str) and record["acknowledged_at"]
    assert exp["provenance"]["units_status"] == "assumed_acknowledged" and exp["provenance"]["notices"] == []
    reopened = TestClient(app).get(f"/api/samples/{sample}/experiments").json()
    assert reopened[0]["metadata"]["unit_assumptions"] == record
    target = tmp_path / "restored"
    assert c.post(f"{V2}/backup/restore", files={"file": ("b.zip", c.get("/api/backup").content, "application/zip")},
                  data={"target_dir": str(target)}).status_code == 201
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(target))
    restored = TestClient(app).get(f"/api/samples/{sample}/experiments").json()
    assert restored[0]["id"] == eid and restored[0]["metadata"]["unit_assumptions"] == record


def test_d2_declared_units_need_no_acknowledgement_and_values_are_identical(lab):
    c, store, sample, _ = lab
    declared = _import(c, sample, DECLARED, ack=False)
    assumed = _import(c, sample, UNITLESS, ack=True)
    exps = {e["id"]: e for e in c.get(f"/api/samples/{sample}/experiments").json()}
    assert exps[declared]["metadata"]["unit_assumptions"] == {
        "assumed_units": {}, "acknowledgement_required": False, "acknowledged": None, "acknowledged_at": None}
    assert exps[declared]["provenance"] == {"units_status": "declared", "units_verified": True, "notices": [],
                                            "basis": "unit_assumptions"}
    curves = [c.get(f"/api/curves/{c.get(f'/api/experiments/{e}/curves').json()[0]['id']}").json()
              for e in (declared, assumed)]
    for key in ("time_s", "modulus_mpa"):
        assert key in curves[0] and curves[0][key] == curves[1][key]       # acknowledgement never changes numbers


# ============================================================ D-5. provenance notices
def _rewrite_experiment(store, eid, mutate):
    with store._db() as db:
        meta = json.loads(db.execute("SELECT metadata_json FROM experiments WHERE id=?", (eid,)).fetchone()[0])
        mutate(meta)
        db.execute("UPDATE experiments SET metadata_json=? WHERE id=?", (json.dumps(meta), eid))


def _strip_cl52(meta):
    meta.pop("unit_assumptions")
    for q in meta["curve_quality"]:
        q.pop("assumed_units")


def _strip_cl62b(meta):
    meta.pop("unit_assumptions")


def _no_audit(meta):
    meta.clear()


@pytest.mark.parametrize("mutate, ack, status, verified, phrase", [
    (_strip_cl52, True, "not_checked", False, "did not check whether the file declared its units"),
    (_strip_cl62b, True, "assumed_acknowledged", True, "acknowledged together with the other import warnings"),
    (_strip_cl62b, False, "assumed_unacknowledged", False, "assumed without acknowledgement"),
    (_no_audit, True, "not_recorded", None, None),
])
def test_d5_relaxation_notices_come_only_from_recorded_fields(lab, mutate, ack, status, verified, phrase):
    c, store, sample, _ = lab
    eid = _import(c, sample, UNITLESS, ack=True)

    def legacy(meta):
        mutate(meta)
        if not ack:
            meta.pop("review_warnings_acknowledged", None)
    _rewrite_experiment(store, eid, legacy)
    (exp,) = c.get(f"/api/samples/{sample}/experiments").json()
    p = exp["provenance"]
    assert p["units_status"] == status and p["units_verified"] is verified
    if phrase:
        assert len(p["notices"]) == 1 and phrase in p["notices"][0]
    else:
        assert p["notices"] == []                                  # nothing recorded: no claim at all


@pytest.mark.parametrize("kind, keys, phrase", [
    ("rheo", LEGACY_RHEO_KEYS, "did not require an explicit unit choice"),
    ("tensile", LEGACY_TENSILE_KEYS, "read force as N and displacement as mm"),
])
def test_d5_earlier_rheology_and_tensile_records_get_a_notice_and_are_not_recalculated(lab, kind, keys, phrase):
    c, store, _, ids = lab
    path = {"rheo": "rheology", "tensile": "tensile"}[kind]
    current = c.get(f"{V2}/{path}/analyses/{ids[kind]}").json()
    assert current["provenance"]["units_verified"] is True and current["provenance"]["notices"] == []
    with store._db() as db, edited_outside_the_app(db, "v2_measurement_analyses"):
        cfg = json.loads(db.execute("SELECT config_json FROM v2_measurement_analyses WHERE id=?",
                                    (ids[kind],)).fetchone()[0])
        db.execute("UPDATE v2_measurement_analyses SET config_json=? WHERE id=?",
                   (json.dumps({k: cfg[k] for k in keys}), ids[kind]))
    legacy = c.get(f"{V2}/{path}/analyses/{ids[kind]}").json()
    assert legacy["results"] == current["results"]                  # shown as saved, never recalculated
    assert legacy["provenance"]["units_verified"] is False and phrase in legacy["provenance"]["notices"][0]
    listed = c.get(f"{V2}/measurements/{current['measurement_id']}/{path}/analyses").json()
    assert listed[0]["provenance"] == legacy["provenance"]


def test_d5_dma_record_without_a_modulus_unit_is_flagged_without_a_version_claim(lab):
    c, store, _, ids = lab
    assert c.get(f"{V2}/thermal/analyses/{ids['dma']}").json()["provenance"]["units_status"] == "recorded"
    with store._db() as db, edited_outside_the_app(db, "v2_measurement_analyses"):
        cfg = json.loads(db.execute("SELECT config_json FROM v2_measurement_analyses WHERE id=?",
                                    (ids["dma"],)).fetchone()[0])
        db.execute("UPDATE v2_measurement_analyses SET config_json=? WHERE id=?",
                   (json.dumps({**cfg, "modulus_unit": ""}), ids["dma"]))
    p = c.get(f"{V2}/thermal/analyses/{ids['dma']}").json()["provenance"]
    assert p["units_verified"] is False and p["notices"] == ["No modulus unit is recorded for this saved result."]
    assert "version" not in p["notices"][0]


def test_d5_notices_are_never_stored_and_reading_changes_nothing(lab):
    c, store, sample, ids = lab
    _import(c, sample, UNITLESS, ack=True)
    before = data_dump(store)
    c.get(f"/api/samples/{sample}/experiments")
    for kind, path in (("rheo", "rheology"), ("tensile", "tensile"), ("dma", "thermal")):
        c.get(f"{V2}/{path}/analyses/{ids[kind]}")
    assert data_dump(store) == before
    assert "units_status" not in json.dumps(before)


@pytest.mark.parametrize("value", [None, [], "text", {"curve_quality": "x"}, {"curve_quality": [1, 2]},
                                   {"curve_quality": [{"assumed_units": {}}, {}]}])
def test_d5_malformed_or_partial_records_make_no_claim(value):
    assert relaxation_import_provenance(value) == {"units_status": "not_recorded", "units_verified": None,
                                                   "notices": []}


@pytest.mark.parametrize("method", ["calorimetry", "other", "", None])
def test_d5_methods_without_a_recorded_marker_make_no_claim(method):
    assert measurement_analysis_provenance(method, {"anything": 1})["notices"] == []
