"""Focused RHEO-01 workbook API, source, condition and revision regressions."""
import base64
import hashlib
import json
import math
from pathlib import Path
import sqlite3

import pytest
from fastapi.testclient import TestClient

from vitrifit2.api import app, get_store
from vitrifit2.backup_restore import restore_backup_bytes
from vitrifit2.numeric_dataset import FORMAT, get_source
from vitrifit2.numeric_rheology import TABLE, get_run
from vitrifit2.persistence import VitriFitStore
from vitrifit2.rheology_vendor import ENGINE
from vitrifit2.sample_profile import create_specimen

API = "/api/v2/numeric/rheology"


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(tmp_path / "current"))
    store = get_store()
    sample = store.create_sample(store.create_project("Synthetic"), "A")
    specimen = create_specimen(store, sample, "A-1")
    return TestClient(app), store, sample, specimen


def sweep(specimen, *, frequency=True, temperature=40):
    rows = ([[1, 1, 1], [2, 1, 2], [4, 1, 1], [8, 1, .2]] if frequency else
            [[.01, 1, .08], [.02, 1, .08], [.03, 1, .08], [.04, .99, .1], [.05, .90, .15]])
    x_unit, quantity = ("Hz", "Frequency") if frequency else ("%", "Strain")
    ds = dict(format=FORMAT, workbook=dict(id="sheet"), display=dict(x="x", y1="a", y2="b"),
              rows=rows, columns=[dict(id="x", name=quantity, quantity=quantity, unit=x_unit),
                                  dict(id="a", name="G′", quantity="Storage modulus", unit="kPa"),
                                  dict(id="b", name="G″", quantity="Loss modulus", unit="kPa")])
    config = dict(method="frequency_sweep" if frequency else "amplitude_sweep", x="x", storage="a",
                  loss="b", x_unit=x_unit, modulus_unit="kPa", first_row=1, last_row=len(rows),
                  conditions=dict(temperature_c=temperature, strain_percent=.025 if frequency else None,
                                  frequency_hz=None if frequency else 1, geometry_id="pp-8",
                                  material_state_id="cured", specimen_id=specimen))
    if not frequency:
        config.update(plateau_start_row=1, plateau_end_row=3)
    return dict(title=quantity, dataset=ds, config=config)


def post(client, route, payload, expected=200):
    response = client.post(API + route, json=payload)
    assert response.status_code == expected, response.text
    return response.json()


def test_quick_units_and_masked_equality(env):
    client, _, _, specimen = env
    data = sweep(specimen)
    data["config"]["excluded_rows"] = [3]
    hz = post(client, "/preview", data)
    assert not hz["id"] and not hz["dataset_id"]
    assert hz["engine"] == ENGINE
    assert hz["results"]["complex_viscosity_pa_s"][0] == pytest.approx(225.079, abs=.001)
    assert hz["results"]["tan_delta"][0] == 1
    assert hz["results"]["masked_brackets"] == [[2, 4]]
    assert hz["results"]["crossover_frequency_hz"] == [1]
    assert hz["results"]["crossovers"][0]["kind"] == "observed"
    data["dataset"]["columns"][0]["unit"] = data["config"]["x_unit"] = "rad/s"
    for row in data["dataset"]["rows"]:
        row[0] *= math.tau
    assert post(client, "/preview", data)["results"] == hz["results"]
    assert client.get(API + "/runs").json() == []


@pytest.mark.parametrize("bad", ["zero", "invalid_unit", "tensile", "unit_conflict", "overflow",
                                 "missing", "absolute_zero", "duplicate", "bad_mask", "wrong_role"])
def test_inputs_are_never_silently_reinterpreted(env, bad):
    client, _, _, specimen = env
    data = sweep(specimen)
    rows, cols, config = data["dataset"]["rows"], data["dataset"]["columns"], data["config"]
    if bad == "zero":
        rows[0][0] = 0
    elif bad == "invalid_unit":
        cols[0]["unit"] = config["x_unit"] = "rpm"
    elif bad == "tensile":
        cols[1]["name"] = "E′"
    elif bad == "unit_conflict":
        cols[2]["name"] = "G″ (MPa)"
    elif bad == "overflow":
        rows[0][1] = 1e308
    elif bad == "missing":
        rows[2][2] = None
    elif bad == "absolute_zero":
        config["conditions"]["temperature_c"] = -273.15
    elif bad == "duplicate":
        config["loss"] = "a"
    elif bad == "bad_mask":
        config["excluded_rows"] = [5]
    elif bad == "wrong_role":
        cols[1]["quantity"] = "Loss modulus"
    post(client, "/preview", data, 422)


def test_quick_condition_checks_are_pointwise(env):
    client, _, _, specimen = env
    a = sweep(specimen, frequency=False)
    f = sweep(specimen)
    def check():
        r = post(client, "/compatibility", {"amplitude": a, "frequency": f})
        assert not r["step_strain_verified"] and not r["whole_frequency_sweep_verified"]
        assert all(row["status"] == "not_directly_verified" for row in r["rows"][1:])
        return r["rows"][0]["status"]
    assert check() == "verified_oscillatory_lvr"
    f["config"]["conditions"]["temperature_c"] = 100
    for temp in (40, 180):
        a["config"]["conditions"]["temperature_c"] = temp
        assert check() == "not_directly_verified"
    a["config"]["conditions"]["temperature_c"] = 100
    a["config"]["quality_flags"] = ["slip"]
    assert check() == "not_directly_verified"
    assert post(client, "/preview", a)["results"]["status"] == "indeterminate"
    a["config"]["quality_flags"] = []
    a["config"]["conditions"]["geometry_id"] = "cone"
    assert check() == "not_directly_verified"


def test_revisions_reopen_and_restore_original_bytes(env, tmp_path):
    client, store, sample, specimen = env
    a = sweep(specimen, frequency=False)
    original = ("strain,Gp,Gpp\n" + "".join(",".join(map(str, r))+"\n"
                                             for r in a["dataset"]["rows"])).encode()
    a["dataset"]["workbook"]["source"] = dict(name="a.csv", sheet=None,
                                               sha256=hashlib.sha256(original).hexdigest())
    draft = post(client, "/preview", a)
    ds = client.post(f"/api/v2/numeric/samples/{sample}/datasets", json=dict(
        kind="workbook", request_id="save-sheet", title="A", dataset=a["dataset"],
        source_base64=base64.b64encode(original).decode())).json()
    req = dict(dataset_id=ds["id"], title=a["title"], config=draft["config"], digest=draft["digest"],
               request_id="revision-a")
    saved = post(client, "/save", req, 201)
    assert saved == post(client, "/save", req, 201)
    assert saved["results"] == draft["results"] and saved["results"]["status"] == "departure_detected"
    assert saved["source_sha256"] == hashlib.sha256(original).hexdigest()
    a["config"]["departure_fraction"] = .15
    req.update(config=a["config"], request_id="revision-b")
    post(client, "/save", req, 409)
    req.update(digest=post(client, "/preview", a)["digest"])
    second = post(client, "/save", req, 201)
    assert second["id"] != saved["id"] and second["results"]["status"] == "no_departure_in_measured_range"
    history = client.get(API + "/runs", params={"sample_id": sample}).json()
    assert [r["id"] for r in history] == [second["id"], saved["id"]]
    assert client.get(API + "/runs/" + saved["id"]).json() == saved
    comparison = post(client, "/compatibility", dict(frequency=sweep(specimen), amplitude={"id": saved["id"]}))
    assert comparison["rows"][0]["status"] == "verified_oscillatory_lvr"
    other = store.create_sample(store.create_project("Other"), "B")
    a["config"]["conditions"]["specimen_id"] = create_specimen(store, other, "B-1")
    req.update(request_id="revision-c", digest=post(client, "/preview", a)["digest"])
    post(client, "/save", req, 422)
    for statement in (f"UPDATE {TABLE} SET report='{{}}'", f"DELETE FROM {TABLE}"):
        with pytest.raises(sqlite3.IntegrityError, match="immutable"), store._db() as db:
            db.execute(statement)
    dest = tmp_path / "restored"
    restore_backup_bytes(store.export_backup_bytes(), str(dest), store.root)
    restored = VitriFitStore(dest)
    assert get_run(restored, saved["id"]) == saved
    assert get_run(restored, second["id"]) == second
    assert get_source(restored, ds["id"])[0] == original


def test_vendor_git_blobs():
    root = Path(__file__).resolve().parents[1]
    pins = json.loads((root / "vitrifit2/rheology_vendor/pins.json").read_text())
    assert pins["RHEO-01"] == ENGINE
    for key, pin in pins.items():
        assert pin["tool_id"] == key and pin["commit"] == ENGINE["commit"]
        raw = (root / pin["local"]).read_bytes()
        assert hashlib.sha1(f"blob {len(raw)}\0".encode()+raw).hexdigest() == pin["blob"]


def test_optional_ols_diagnostic_does_not_change_departure(env):
    client, _, _, specimen = env
    data = sweep(specimen, frequency=False)
    data["dataset"]["rows"][1][1] = .999
    data["dataset"]["rows"][2][1] = .998
    base = post(client, "/preview", data)["results"]
    data["config"]["reference_trend"] = True
    result = post(client, "/preview", data)["results"]
    trend = result.pop("reference_trend")
    assert result == base
    assert trend["source_rows"] == [1, 2, 3] and trend["tool_id"] == "ANA-OLS-01"
    assert trend["slope_unit"] == "Pa/%"
    assert trend["parameters"]["slope"] == pytest.approx(-100)


@pytest.mark.parametrize("header", ["G′ (psi)", "E' (kPa)", "G″", "Loss modulus"])
def test_shear_mapping_rejects_mislabeled_storage(env, header):
    client, _, _, specimen = env
    data = sweep(specimen)
    data["dataset"]["columns"][1]["name"] = header
    post(client, "/preview", data, 422)


@pytest.mark.parametrize("name,quantity,unit,status", [
    ("x", "Angular frequency", "Hz", 422), ("omega (rad s-1)", "Frequency", "Hz", 422),
    ("Frequency (mHz)", "Frequency", "Hz", 422), ("x", "Angular frequency", "rad/s", 200),
    ("omega (rad s-1)", "Angular frequency", "rad/s", 200), ("x", "Frequency", "rad/s", 200),
])
def test_contradictory_frequency_declarations(env, name, quantity, unit, status):
    client, _, _, specimen = env
    data = sweep(specimen)
    data["dataset"]["columns"][0].update(name=name, quantity=quantity, unit=unit)
    data["config"]["x_unit"] = unit
    post(client, "/preview", data, status)


def test_underflowing_text_is_refused(env):
    client, _, _, specimen = env
    data = sweep(specimen)
    data["dataset"]["rows"][1][2] = "1e-400"
    post(client, "/preview", data, 422)
    data["dataset"]["rows"][1][2] = "0.0"
    assert post(client, "/preview", data)["results"]["loss_modulus_pa"][1] == 0


@pytest.mark.parametrize("unit,strain", [("%", [1, 2, 3, 29, 50]), ("fraction", [.01, .02, .03, .29, .5])])
def test_strain_unit_does_not_change_the_evidence(env, unit, strain):
    client, _, _, specimen = env
    f, a = sweep(specimen), sweep(specimen, frequency=False)
    f["config"]["conditions"]["strain_percent"] = 29
    a["dataset"]["rows"] = [[x, g, .1] for x, g in zip(strain, [1, 1, 1, 1, .5])]
    a["dataset"]["columns"][0]["unit"] = a["config"]["x_unit"] = unit
    rows = post(client, "/compatibility", dict(frequency=f, amplitude=a))["rows"]
    assert [r["status"] for r in rows] == ["verified_oscillatory_lvr"] + ["not_directly_verified"]*3
