"""WB-02 focused boundary checks. Synthetic data only, isolated in a temporary library."""
import base64
import hashlib
import math
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vitrifit2 import numeric_dataset as nd
from vitrifit2 import numeric_relaxation as nr
from vitrifit2.api import app
from vitrifit2.backup_restore import restore_backup_bytes
from vitrifit2.persistence import VitriFitStore


def table(minutes=False):
    return {"format": nd.FORMAT, "workbook": {"id": "series-A" if not minutes else "series-B"},
            "columns": [{"id": "elapsed", "quantity": "Time", "unit": "min" if minutes else "s", "name": "Time"},
                        {"id": "absolute", "quantity": "Relaxation modulus", "unit": "Pa" if minutes else "MPa",
                         "name": "G(t)"}, {"id": "notes", "unit": "", "name": ""}],
            "rows": [[i / 10 if minutes else i * 6, (2000000 if minutes else 2) * math.exp(-i / 10),
                      "annotation" if i == 2 else None] for i in range(31)],
            "display": {"x": "elapsed", "y1": "absolute", "y2": None}}


def mapping(minutes=False):
    return {"time": "elapsed", "modulus": "absolute", "temperature": 433.15 if minutes else 160,
            "temperature_unit": "K" if minutes else "°C", "first_row": 1, "last_row": 31,
            "start_s": 0, "end_s": 150, "model": "Single_KWW", "plateau_mode": "Zero"}


@pytest.mark.parametrize("model", ["Maxwell", "Single_KWW"])
def test_origin_and_engine_equivalence(model):
    a, b = table(), table(True)
    before = deepcopy((a, b))
    # Display mapping does not choose the scientific columns.
    b["display"] = {"x": "absolute", "y1": "notes", "y2": None}
    fa, fb = (nr.preview(ds, dict(mapping(m), model=model)) for m, ds in enumerate((a, b)))
    assert a == before[0] and b["rows"] == before[1]["rows"] and b["columns"] == before[1]["columns"]
    assert fa["selection"] == fb["selection"] and fa["selection"]["rows"] == list(range(1, 27))
    assert fa["mapping"]["temperature_c"] == fb["mapping"]["temperature_c"] == 160
    for field in ("time_s", "modulus_mpa"):
        assert fa[field] == pytest.approx(fb[field], rel=1e-12, abs=1e-12)
    tau = fa["results"]["tau_s"]
    assert tau == pytest.approx(60, rel=1e-3)
    assert fb["results"]["tau_s"] == pytest.approx(tau, rel=1e-6)


@pytest.mark.parametrize("quantity,unit,value,want", [
    ("Time", "h", 1, 3600), ("Relaxation modulus", "GPa", 1, 1000),
    ("Relaxation modulus", "kPa", 1, .001), ("Strain", "%", 20, .2),
    ("Dimensionless", "1", .2, .2), ("Temperature", "K", 273.15, 0)])
def test_conversions(quantity, unit, value, want):
    assert nd.convert_value(value, nd.conversion(quantity, unit), "test") == pytest.approx(want)


@pytest.mark.parametrize("quantity", [None, "Storage modulus", "Shear modulus", "Tensile modulus", "Normalized modulus"])
def test_quantity_not_just_dimensions(quantity):
    ds = table()
    c = ds["columns"][1]
    if quantity:
        c["quantity"] = quantity
    else:
        del c["quantity"]
    assert nd.check_dataset(ds) is ds
    with pytest.raises(ValueError, match="requires Relaxation modulus"):
        nr.preview(ds, mapping())


def test_conflicting_declarations():
    ds = table(True)
    with pytest.raises(ValueError, match="Conflicting"):
        nr.preview(ds, dict(mapping(True), temperature_c=140))
    with pytest.raises(ValueError, match="absolute zero"):
        nr.preview(ds, dict(mapping(True), temperature=0))
    ds["columns"][0]["name"] = "Time (s)"
    with pytest.raises(ValueError, match="conflicts"):
        nr.preview(ds, mapping(True))
    ds["columns"][0].update(name="Time", unit="MPa")
    with pytest.raises(ValueError, match="incompatible"):
        nr.preview(ds, mapping(True))


def test_inclusive_minute_endpoint_round_trip():
    ds = table(True)
    ds["rows"][5][0] = 31 / 60
    _, seconds, _, _ = nr.check_mapping(dict(mapping(True), end_s=31), ds)
    assert seconds[-1] == 31
    ds["rows"][5][0] = math.nextafter(31 / 60, math.inf)
    _, seconds, _, _ = nr.check_mapping(dict(mapping(True), end_s=31), ds)
    assert seconds[-1] == 24


def test_narrow_selection_never_imputes_or_filters():
    ds = table()
    ds["rows"][0][0] = None
    ds["rows"][-1][1] = None
    with pytest.raises(ValueError, match="Row 1, time"):
        nr.preview(ds, mapping())
    req = dict(mapping(), first_row=2)
    # A missing modulus outside the time interval is immaterial.
    assert nr.preview(ds, req)["selection"]["rows"] == list(range(2, 27))
    for value in (None, "missing"):
        ds["rows"][12][1] = value
        with pytest.raises(ValueError, match="Row 13, relaxation modulus"):
            nr.preview(ds, req)
    with pytest.raises(ValueError, match="JSON"):
        nd.dataset_csv(ds)


def test_save_fit_reopen_source_and_archive(tmp_path, monkeypatch):
    folder = tmp_path / "synthetic"
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(folder))
    monkeypatch.setenv("VITRIFIT2_PROFILE", "alpha")
    api = TestClient(app)
    url = "/api/v2/numeric"
    project = api.post("/api/projects", json={"name": "Demo"}).json()["id"]
    sample = api.post(f"/api/projects/{project}/samples", json={"name": "B"}).json()["id"]
    dest = f"{url}/samples/{sample}/datasets"
    raw = (Path(__file__).parents[1] / "examples/workbook/wb02_minutes_pa.csv").read_bytes()
    name = "wb02_minutes_pa.csv"
    read = api.post(f"{url}/workbook/read", files={"file": (name, raw)}).json()
    assert read["sha256"] == hashlib.sha256(raw).hexdigest()
    ds = table(True)
    ds["workbook"]["source"] = {"name": name, "sheet": None, "sha256": read["sha256"]}
    body = {"kind": "workbook", "title": "B", "dataset": ds, "request_id": "wb02-save",
            "source_base64": base64.b64encode(raw).decode()}
    assert api.post(dest, json=dict(body, source_base64="YQ==")).status_code == 422
    saved = api.post(dest, json=body)
    assert saved.status_code == 201, saved.text
    rec = saved.json()
    path = f"{url}/datasets/{rec['id']}"
    assert api.get(path).json()["dataset"] == ds
    assert api.get(path + "/source").content == raw
    assert api.get(path + "/export.csv").status_code == 422
    payload = {"request_id": "wb02-fit", "mapping": mapping(True)}
    r = api.post(path + "/relaxation-fits", json=payload)
    assert r.status_code == 201, r.text
    fit = r.json()
    assert fit["source_sha256"] == read["sha256"] and fit["dataset_sha256"] == rec["dataset_sha256"]
    assert fit["dataset_id"] == rec["id"] and fit["revision_id"] == fit["results"]["revision_id"]
    rules = fit["mapping"]["conversions"]
    assert rules["time"]["from"] == "min" and rules["modulus"]["factor"] == 1e-6
    assert rules["temperature"]["value"] == 433.15 and rules["temperature"]["from"] == "K"
    assert fit["selection"]["rows"] == list(range(1, 27))
    # A new workbook revision reuses the verified upload. The saved run retains the old values.
    del body["source_base64"]
    ds["rows"][4][1] = None
    updated = api.post(dest, json=dict(body, request_id="wb02-edit", source_dataset_id=rec["id"])).json()
    assert updated["source_sha256"] == rec["source_sha256"] and updated["dataset_sha256"] != rec["dataset_sha256"]
    assert updated["id"] != rec["id"] and updated["dataset"]["workbook"] == ds["workbook"]
    assert api.post(f"{url}/datasets/{updated['id']}/relaxation-fits", json=payload).status_code == 422
    run = f"{url}/relaxation-fits/{fit['run_id']}"
    assert TestClient(app).get(run).json() == fit
    assert "# temperature,433.15,Temperature,K,°C" in api.get(run + "/export.csv").text
    restore_backup_bytes(api.get("/api/backup").content, str(tmp_path / "restored"), folder)
    assert nr.get_fit(VitriFitStore(tmp_path / "restored"), fit["run_id"]) == fit


def test_pre_workbook_contract_and_reopen(tmp_path):
    store = VitriFitStore(tmp_path / "legacy")
    sample = store.create_sample(store.create_project("P"), "S")
    text = "Time\tG\ns\tMPa\n" + "\n".join(f"{r[0]}\t{r[1]}" for r in table()["rows"])
    saved = nd.save_dataset(store, sample, request_id="legacy-test", title="Previous", kind="paste", text=text)
    assert nd.get_source(store, saved["id"])[0] == text.encode()
    legacy = {"time": "c1", "modulus": "c2", "model": "Maxwell", "plateau_mode": "Zero",
              "temperature_c": 160, "start_s": 0, "end_s": 150}
    result = nr.save_fit(store, saved["id"], mapping=legacy, request_id="legacy-fit")
    assert nr.get_fit(store, result["run_id"]) == result
    assert len(result["time_s"]) == 31 and result["selection"]["count"] == 26


def test_xlsx_source_and_sheet_survive_edit(tmp_path):
    store = VitriFitStore(tmp_path / "synthetic")
    sample = store.create_sample(store.create_project("P"), "S")
    name = "dma_temperature_sweep.xlsx"
    original = (Path(__file__).parents[1] / "examples/workbook" / name).read_bytes()
    source = {"name": name, "sheet": "DMA sweep", "sha256": hashlib.sha256(original).hexdigest()}
    grid = nd.read_sheet(name, original, source["sheet"])["cells"]
    ds = {"format": nd.FORMAT, "workbook": {"id": "dma", "source": source},
          "columns": [{"id": f"k{j}", "name": label, "unit": grid[1][j]} for j, label in enumerate(grid[0])],
          "rows": [[float(v) for v in row] for row in grid[2:]],
          "display": {"x": "k0", "y1": "k1", "y2": None}}
    ds["rows"][0][2] = None
    saved = nd.save_dataset(store, sample, request_id="xlsx-save-01", title="Edited", kind="workbook",
                            dataset=ds, upload=original)
    raw, rec = nd.get_source(store, saved["id"])
    assert raw == original and rec["source_name"] == name
    assert rec["dataset"]["workbook"]["source"] == source and rec["dataset"]["rows"][0][2] is None
