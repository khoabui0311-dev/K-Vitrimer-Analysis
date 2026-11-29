"""Ground-truth property matrix, immutable records, API and export safeguards."""
import csv
import io
import sqlite3
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from vitrifit2.api import app, get_store
from vitrifit2.material_matrix import create_material_matrix, get_material_matrix, list_material_matrices
from vitrifit2.persistence import VitriFitStore
from vitrifit2.sample_profile import create_measurement, create_specimen
from vitrifit2.thermal_workflow import import_thermal_csv
from vitrifit2.tensile_workflow import import_tensile_csv


@pytest.fixture
def material(tmp_path):
    store = VitriFitStore(tmp_path / "store")
    project = store.create_project("Research")
    sample = store.create_sample(project, "=1+1")
    specimen = create_specimen(store, sample, "Film A")
    dma = create_measurement(store, specimen, "DMA", "temperature_ramp",
                             {"frequency_hz": 1, "heating_rate_c_min": 3})
    dsc = create_measurement(store, specimen, "DSC", "calorimetry",
                             {"heating_rate_c_min": 5})
    tensile = create_measurement(store, specimen, "Tensile", "tensile_test",
                                 {"temperature_c": 25})
    raw = b"T,E,L\n20,1000,10\n24,800,160\n26,500,250\n30,100,10\n"
    def dma_import():
        return import_thermal_csv(store, dma, "dma.csv", raw,
                   method="temperature_ramp", columns={"temperature_c": "T",
                   "storage_modulus": "E", "loss_modulus": "L"}, modulus_unit="MPa")
    dma_id = dma_import()
    dsc_id = import_thermal_csv(store, dsc, "dsc.csv",
            b"T,Q\n20,0\n24,1\n26,5\n30,6\n", method="calorimetry",
            columns={"temperature_c": "T", "heat_flow": "Q"}, heat_flow_unit="mW",
            heating_rate_c_min=5)
    tensile_id = import_tensile_csv(store, tensile, "tensile.csv",
            b"x,F\n0,0\n0.02,1\n0.04,2\n0.06,3\n0.5,12\n1,12\n2,8\n",
            columns={"displacement_mm": "x", "force_n": "F"}, gauge_length_mm=20,
            width_mm=2, thickness_mm=.5)
    return store, [dma_id, dsc_id, tensile_id], dma_import


def lookup(report, metric, target=None):
    return next(row for row in report["rows"]
                if row["metric"] == metric and row["target_temperature_c"] == target)


def test_matrix_measured_values_and_missing_reason(material):
    store, ids, _ = material
    report = create_material_matrix(store, "Properties", ids, [24, 25, 26.5, 100], 1)
    row = lookup(report, "dma_storage", 24)
    assert row["value"] == 800 and row["observation_index"] == 1
    assert lookup(report, "dma_loss", 24)["value"] == 160
    assert lookup(report, "dma_tan_delta", 24)["value"] == pytest.approx(.2)
    row = lookup(report, "dma_storage", 25)
    assert row["status"] == "ambiguous_nearest" and row["value"] is None
    row = lookup(report, "dma_storage", 26.5)
    assert row["value"] == 500 and row["actual_temperature_c"] == 26
    assert row["temperature_offset_c"] == -.5
    assert lookup(report, "dma_storage", 100)["status"] == "outside_tolerance"
    assert lookup(report, "dma_alpha_candidate")["value"] == 26
    assert lookup(report, "dsc_slope_temperature")["value"] in (24, 26)
    for prop in ("dsc_tg_onset", "dsc_enthalpy"):
        assert lookup(report, prop)["status"] == "not_determined"
        assert lookup(report, prop)["value"] is None
    assert lookup(report, "tensile_modulus")["value"] == pytest.approx(1000)
    assert lookup(report, "tensile_max_stress")["value"] == 12
    assert lookup(report, "tensile_strain_at_max")["status"] == "ambiguous_peak"
    assert lookup(report, "tensile_last_strain")["value"] == pytest.approx(10)
    assert "not necessarily fracture" in lookup(report, "tensile_last_strain")["detail"]
    assert all("results" not in s for s in report["sources"])
    assert report["sources"][0]["measurement_conditions"]["frequency_hz"] == 1
    assert len(report["sources"][0]["source_sha256"]) == 64


def test_exact_temperature_zero_tolerance(material):
    store, ids, _ = material
    report = create_material_matrix(store, "Exact", ids[:1], [24, 24.000001], 0)
    assert lookup(report, "dma_storage", 24)["value"] == 800
    assert lookup(report, "dma_storage", 24.000001)["status"] == "outside_tolerance"


@pytest.mark.parametrize("targets,tolerance", [
    ([],1), ([25,25],1), ([float("nan")],1), ([float("inf")],1), ([-273.15],1),
    ([1,2,3,4,5],1), ([25],-1), ([25],6), ([25],float("nan")), ([True],1), ([25],True)
])
def test_invalid_settings_no_partial_write(material, targets, tolerance):
    store, ids, _ = material
    with pytest.raises(ValueError):
        create_material_matrix(store, "bad", ids, targets, tolerance)
    assert not list_material_matrices(store)


def test_duplicate_measurement_no_partial_write(material):
    store, ids, dma_import = material
    new_id = dma_import()
    with pytest.raises(ValueError, match="one saved analysis per measurement"):
        create_material_matrix(store, "bad", [ids[0], new_id], [24], 1)
    assert not list_material_matrices(store)


def test_api_freeze_export_and_backup(material, tmp_path):
    store, ids, dma_import = material
    app.dependency_overrides[get_store] = lambda: store
    try:
        with TestClient(app) as client:
            base = "/api/material-matrices"
            payload = {"name": "@formula", "analysis_ids": ids,
                       "target_temperatures_c": [24, 25], "tolerance_c": 1}
            response = client.post(base, json=payload)
            assert response.status_code == 201, response.text
            report = response.json()
            route = base + "/" + report["id"]
            assert client.get(base).json()[0]["id"] == report["id"]
            dma_import()
            assert client.get(route).json() == report
            exported = client.get(route + "/export.json")
            assert exported.json() == report and "attachment" in exported.headers["content-disposition"]
            csv_response = client.get(route + "/export.csv")
            rows = list(csv.DictReader(io.StringIO(csv_response.text)))
            assert len(rows) == len(report["rows"])
            assert rows[0]["matrix_name"] == "'@formula"
            assert rows[0]["sample_name"] == "'=1+1"
            assert rows[0]["value"] == "800.0"
            assert rows[0]["source_sha256"] == report["sources"][0]["source_sha256"]
            assert client.get(base + "/missing").status_code == 404
            assert client.post(base, json={**payload, "analysis_ids": [ids[0],ids[0]]}).status_code == 422
            assert client.post(base, json={**payload, "target_temperatures_c": [True]}).status_code == 422
            assert client.post(base, json={**payload, "tolerance_c": True}).status_code == 422
            assert len(client.get(base).json()) == 1
            with pytest.raises(sqlite3.IntegrityError, match="immutable"):
                with store._db() as db:
                    db.execute("UPDATE v2_material_matrices SET name='changed' WHERE id=?", (report["id"],))
            with pytest.raises(sqlite3.IntegrityError, match="immutable"):
                with store._db() as db:
                    db.execute("DELETE FROM v2_material_matrices WHERE id=?", (report["id"],))
            with ZipFile(io.BytesIO(store.export_backup_bytes())) as z:
                z.extractall(tmp_path / "restored")
            restored = VitriFitStore(tmp_path / "restored")
            assert get_material_matrix(restored, report["id"]) == report
            (store.blobs / report["sources"][0]["source_sha256"]).write_bytes(b"corrupt")
            for suffix in ("", "/export.json", "/export.csv"):
                assert client.get(route + suffix).status_code == 409
            assert client.post(base, json=payload).status_code == 409
            assert len(client.get(base).json()) == 1
    finally:
        app.dependency_overrides.clear()
