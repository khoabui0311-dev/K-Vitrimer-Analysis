"""CHP-ASSEMBLY-02 (M2): existing stress-relaxation fit through the shared numeric workspace (synthetic data only)."""
import csv
import io

import numpy as np
import pytest
from fastapi.testclient import TestClient

from vitrifit2 import numeric_dataset as nd
from vitrifit2 import numeric_relaxation as nr
from vitrifit2.api import app
from vitrifit2.backup_restore import restore_backup_bytes
from vitrifit2.persistence import VitriFitStore
from vitrifit2.science import fit_selected

# Analytic reference (audit #7655762195): 181 points, G = 1.25 exp(-t/45) MPa at 100 °C, fit window 0-150 s.
T = np.linspace(0.0, 180.0, 181)
G = 1.25 * np.exp(-T / 45.0)
PASTE = "Time\tG(t)\tOven\ns\tMPa\t°C\n" + "\n".join(f"{float(a)!r}\t{float(b)!r}\t100" for a, b in zip(T, G)) + "\n"
MAP = {"time": "c1", "modulus": "c2", "temperature_c": 100, "start_s": 0, "end_s": 150, "model": "Single_KWW",
       "plateau_mode": "Zero"}
TAU_TOL, BETA_TOL = 1e-3, 1e-3          # relative tolerance on tau, absolute on beta


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(tmp_path / "lib"))
    monkeypatch.setenv("VITRIFIT2_PROFILE", "alpha")
    return TestClient(app)


def _dataset():
    return nd.build_dataset(*nd.parse_paste(PASTE)[:2])


def _saved(c):
    project = c.post("/api/projects", json={"name": "P"}).json()["id"]
    sample = c.post(f"/api/projects/{project}/samples", json={"name": "S"}).json()["id"]
    r = c.post(f"/api/v2/numeric/samples/{sample}/datasets",
               json={"kind": "paste", "text": PASTE, "request_id": "relax-ds-01", "title": "synthetic KWW"})
    assert r.status_code == 201, r.text
    return r.json()


def test_kww_reference_recovered_and_equals_existing_engine(client):
    r = client.post("/api/v2/numeric/relaxation/preview", json={"dataset": _dataset(), "mapping": MAP})
    assert r.status_code == 200, r.text
    fit = r.json()
    res = fit["results"]
    assert abs(res["tau_s"] / 45 - 1) < TAU_TOL and abs(res["beta"] - 1) < BETA_TOL and res["r2"] > 0.999999
    assert fit["selection"]["count"] == 151 == res["retained_points"] and fit["selection"]["rows"] == list(range(1, 152))
    assert res["reference_modulus_mpa"] == pytest.approx(1.25) and fit["saved"] is False
    assert fit["config"]["scientific_engine"] == "can_relax.CurveAnalyzer"
    # identical to the existing saved-fit computation on the same selected points
    _, direct, _ = fit_selected(T[:151], G[:151], 100.0, "Single_KWW")
    assert res["tau_s"] == direct["tau_s"] and res["parameters"] == direct["parameters"]


def test_maxwell_reference_and_saved_path_parity(client, tmp_path):
    fit = client.post("/api/v2/numeric/relaxation/preview",
                      json={"dataset": _dataset(), "mapping": {**MAP, "model": "Maxwell"}}).json()
    assert abs(fit["results"]["tau_s"] / 45 - 1) < TAU_TOL and fit["results"]["beta"] is None
    # the legacy curve path (import -> region -> fit_saved_curve) gives the same numbers
    from vitrifit2.science import fit_saved_curve
    store = VitriFitStore(tmp_path / "legacy")
    sample = store.create_sample(store.create_project("p"), "s")
    cid = store.import_experiment(sample, "x.txt", b"x", [{"source_curve_id": "a", "temperature_c": 100,
                                  "time_s": T.tolist(), "modulus_mpa": G.tolist()}])["curve_ids"][0]
    store.apply_region(cid, "keep", 0, 150)
    for model, preview in (("Maxwell", fit), ("Single_KWW", None)):
        legacy = fit_saved_curve(store, cid, model=model)["results"]
        preview = preview or client.post("/api/v2/numeric/relaxation/preview",
                                         json={"dataset": _dataset(), "mapping": MAP}).json()
        assert legacy["tau_s"] == preview["results"]["tau_s"] and legacy["parameters"] == preview["results"]["parameters"]


@pytest.mark.parametrize("change, message", [
    ({"time": "c3"}, "must be elapsed time in 's'"),
    ({"modulus": "c3"}, "absolute relaxation modulus in 'MPa'"),
    ({"modulus": "c1"}, "different columns"),
    ({"time": "c9"}, "unknown column"),
    ({"model": "Dual_KWW"}, "not available here"),
    ({"model": "Prony"}, "not available here"),
    ({"plateau_mode": "Fit"}, "plateau mode Zero"),
    ({"temperature_c": -300}, "absolute zero"),
    ({"start_s": 100, "end_s": 10}, "start must not be after"),
    ({"start_s": 1000, "end_s": 2000}, "fewer than two rows"),
    ({"start_s": 0, "end_s": 4}, "eight measured points"),
])
def test_invalid_mapping_refused(client, change, message):
    r = client.post("/api/v2/numeric/relaxation/preview", json={"dataset": _dataset(), "mapping": {**MAP, **change}})
    assert r.status_code == 422 and message in r.json()["detail"], r.text


@pytest.mark.parametrize("change", [{"temperature_c": True}, {"start_s": "0"}, {"end_s": None}, {"extra": 1}, {"time": 1}])
def test_non_numeric_or_unknown_fields_refused(client, change):
    r = client.post("/api/v2/numeric/relaxation/preview", json={"dataset": _dataset(), "mapping": {**MAP, **change}})
    assert r.status_code == 422


def test_bad_data_and_tampered_dataset_refused(client):
    neg = nd.build_dataset(*nd.parse_paste("t\tG\ns\tMPa\n" + "\n".join(f"{i}\t{1 - i / 5}" for i in range(12)))[:2])
    r = client.post("/api/v2/numeric/relaxation/preview", json={"dataset": neg, "mapping": {**MAP, "start_s": 0, "end_s": 20}})
    assert r.status_code == 422 and "non-positive modulus" in r.json()["detail"]
    dup = nd.build_dataset(*nd.parse_paste("t\tG\ns\tMPa\n" + "\n".join(f"{i // 2}\t{2 - i / 20}" for i in range(12)))[:2])
    r = client.post("/api/v2/numeric/relaxation/preview", json={"dataset": dup, "mapping": {**MAP, "start_s": 0, "end_s": 20}})
    assert r.status_code == 422 and "strictly increasing" in r.json()["detail"]
    bad = {**_dataset(), "rows": [[0, "1", 1]]}
    assert client.post("/api/v2/numeric/relaxation/preview", json={"dataset": bad, "mapping": MAP}).status_code == 422


def test_preview_and_unsaved_export_write_nothing(client, tmp_path):
    _saved(client)
    store = VitriFitStore(tmp_path / "lib")
    before = (store.list_analysis_runs(), sorted(p.name for p in store.blobs.iterdir()))
    text = client.post("/api/v2/numeric/relaxation/export.csv", json={"dataset": _dataset(), "mapping": MAP}).text
    assert "# run_id,unsaved" in text
    assert (store.list_analysis_runs(), sorted(p.name for p in store.blobs.iterdir())) == before


def test_save_reopen_restart_csv_idempotency_and_pins(client, tmp_path):
    ds = _saved(client)
    r = client.post(f"/api/v2/numeric/datasets/{ds['id']}/relaxation-fits", json={"request_id": "relax-fit-01", "mapping": MAP})
    assert r.status_code == 201, r.text
    saved = r.json()
    preview = client.post("/api/v2/numeric/relaxation/preview", json={"dataset": ds["dataset"], "mapping": MAP}).json()
    for k in ("tau_s", "beta", "r2", "parameters", "fit_normalized_prediction"):
        assert saved["results"][k] == preview["results"][k]
    assert saved["dataset_sha256"] == ds["dataset_sha256"] and saved["source_sha256"] == ds["source_sha256"]
    assert saved["results"]["revision_id"] == saved["revision_id"] and saved["selection"] == preview["selection"]
    assert saved["config"]["engine_identity"] and saved["config"]["dataset_id"] == ds["id"]
    # same request again -> same run; same request ID, other settings -> 409
    again = client.post(f"/api/v2/numeric/datasets/{ds['id']}/relaxation-fits", json={"request_id": "relax-fit-01", "mapping": MAP})
    assert again.status_code == 201 and again.json()["run_id"] == saved["run_id"]
    other = client.post(f"/api/v2/numeric/datasets/{ds['id']}/relaxation-fits",
                        json={"request_id": "relax-fit-01", "mapping": {**MAP, "model": "Maxwell"}})
    assert other.status_code == 409
    # restart: new client, new store instance
    c2 = TestClient(app)
    reopened = c2.get(f"/api/v2/numeric/relaxation-fits/{saved['run_id']}").json()
    assert reopened == saved
    assert [f["run_id"] for f in c2.get(f"/api/v2/numeric/datasets/{ds['id']}/relaxation-fits").json()] == [saved["run_id"]]
    exported = c2.get(f"/api/v2/numeric/relaxation-fits/{saved['run_id']}/export.csv").text
    rows = list(csv.reader(io.StringIO(exported)))
    head = {r[0]: r[1] for r in rows if r[0].startswith("#")}
    assert float(head["# tau_s"]) == saved["results"]["tau_s"] and head["# run_id"] == saved["run_id"]
    table = rows[rows.index(["row", "time_s", "modulus_mpa", "selected", "fit_modulus_mpa"]) + 1:]
    assert len(table) == 181 and sum(int(r[3]) for r in table) == 151
    assert [float(r[2]) for r in table] == G.tolist() and all(r[4] == "" for r in table[151:])
    assert float(table[10][4]) == pytest.approx(G[10], rel=1e-4)
    # original input bytes preserved and shared with the canonical relaxation experiment
    store = VitriFitStore(tmp_path / "lib")
    assert store.get_original_file(saved["experiment_id"]) == PASTE.encode() == nd.get_source(store, ds["id"])[0]


def test_failed_fit_writes_nothing(client, tmp_path):
    ds = _saved(client)
    r = client.post(f"/api/v2/numeric/datasets/{ds['id']}/relaxation-fits",
                    json={"request_id": "relax-fit-02", "mapping": {**MAP, "time": "c3"}})
    assert r.status_code == 422
    store = VitriFitStore(tmp_path / "lib")
    assert store.list_analysis_runs() == [] and store.list_experiments(ds["sample_id"]) == []


def test_backup_restore_round_trip_keeps_fit(client, tmp_path):
    ds = _saved(client)
    saved = client.post(f"/api/v2/numeric/datasets/{ds['id']}/relaxation-fits",
                        json={"request_id": "relax-fit-03", "mapping": MAP}).json()
    payload = client.get("/api/backup").content
    report = client.post("/api/v2/backup/verify", files={"file": ("b.zip", payload)}).json()
    assert report["format"] == "vitrifit2-backup-v3" and report["numeric_dataset_count"] == 1
    restore_backup_bytes(payload, str(tmp_path / "restored"), tmp_path / "lib")
    again = VitriFitStore(tmp_path / "restored")
    assert nr.get_fit(again, saved["run_id"]) == saved


def test_reopen_refuses_damaged_or_foreign_runs(client, tmp_path):
    ds = _saved(client)
    saved = client.post(f"/api/v2/numeric/datasets/{ds['id']}/relaxation-fits",
                        json={"request_id": "relax-fit-04", "mapping": MAP}).json()
    store = VitriFitStore(tmp_path / "lib")
    sample = ds["sample_id"]
    cid = store.import_experiment(sample, "y.txt", b"y", [{"source_curve_id": "a", "temperature_c": 100,
                                  "time_s": T.tolist(), "modulus_mpa": G.tolist()}])["curve_ids"][0]
    from vitrifit2.science import fit_saved_curve
    foreign = fit_saved_curve(store, cid)["run_id"]
    assert client.get(f"/api/v2/numeric/relaxation-fits/{foreign}").status_code == 404
    (store.blobs / ds["source_sha256"]).write_bytes(b"damaged")
    with pytest.raises(IOError):
        nr.get_fit(store, saved["run_id"])


@pytest.mark.parametrize("method, path", [
    ("POST", "/api/curves/x/fit"), ("GET", "/api/analyses/x"), ("POST", "/api/analyses/model-comparison"),
    ("POST", "/api/advanced-relaxation/tts"), ("GET", "/api/v2/numeric/relaxation-fits/x/source"),
])
def test_alpha_keeps_unqualified_relaxation_routes_unreachable(client, method, path):
    assert client.request(method, path).status_code == 404


# ---------------------------------------------------------------- CHP-ASSEMBLY-02-R: native-run provenance only
def _native_kww(client):
    ds = _saved(client)
    saved = client.post(f"/api/v2/numeric/datasets/{ds['id']}/relaxation-fits",
                        json={"request_id": "relax-nat-01", "mapping": MAP}).json()
    return ds, saved


@pytest.mark.parametrize("refit", [
    ({"mode": "keep", "start_s": 0, "end_s": 120}, {"model": "Maxwell", "plateau_mode": "Zero"}),   # Codex repro
    (None, {"model": "Single_KWW", "plateau_mode": "Zero"}),                 # same curve, same settings, same window
    ({"mode": "keep", "start_s": 0, "end_s": 150}, {"model": "Single_KWW", "plateau_mode": "Zero"}),  # same window again
])
def test_later_full_profile_refit_is_never_labelled_as_numeric_fit(client, monkeypatch, tmp_path, refit):
    ds, saved = _native_kww(client)
    original_csv = client.get(f"/api/v2/numeric/relaxation-fits/{saved['run_id']}/export.csv").content
    monkeypatch.setenv("VITRIFIT2_PROFILE", "full")
    region, fit = refit
    if region:
        assert client.post(f"/api/curves/{saved['curve_id']}/region", json=region).status_code == 200
    later = client.post(f"/api/curves/{saved['curve_id']}/fit", json=fit)
    assert later.status_code == 201, later.text
    foreign = later.json()["run_id"]
    full_before = client.get(f"/api/analyses/{foreign}").json()
    monkeypatch.setenv("VITRIFIT2_PROFILE", "alpha")
    listed = client.get(f"/api/v2/numeric/datasets/{ds['id']}/relaxation-fits").json()
    assert [f["run_id"] for f in listed] == [saved["run_id"]]
    assert client.get(f"/api/v2/numeric/relaxation-fits/{foreign}").status_code == 404
    assert client.get(f"/api/v2/numeric/relaxation-fits/{foreign}/export.csv").status_code == 404
    reopened = client.get(f"/api/v2/numeric/relaxation-fits/{saved['run_id']}").json()
    assert {**reopened, "is_current": None} == {**saved, "is_current": None}       # original pinned result unchanged
    assert client.get(f"/api/v2/numeric/relaxation-fits/{saved['run_id']}/export.csv").content == original_csv
    monkeypatch.setenv("VITRIFIT2_PROFILE", "full")                                 # full path unchanged
    assert client.get(f"/api/analyses/{foreign}").json() == full_before
    assert {r["id"] for r in client.get("/api/analyses").json()} >= {saved["run_id"], foreign}


def test_native_maxwell_save_restart_and_restore_keep_only_native_runs(client, monkeypatch, tmp_path):
    ds, kww = _native_kww(client)
    mx = client.post(f"/api/v2/numeric/datasets/{ds['id']}/relaxation-fits",
                     json={"request_id": "relax-nat-02", "mapping": {**MAP, "model": "Maxwell"}}).json()
    assert client.post(f"/api/v2/numeric/datasets/{ds['id']}/relaxation-fits",            # idempotent retry
                       json={"request_id": "relax-nat-02", "mapping": {**MAP, "model": "Maxwell"}}).json()["run_id"] == mx["run_id"]
    monkeypatch.setenv("VITRIFIT2_PROFILE", "full")
    client.post(f"/api/curves/{mx['curve_id']}/region", json={"mode": "keep", "start_s": 0, "end_s": 100})
    client.post(f"/api/curves/{mx['curve_id']}/fit", json={"model": "Maxwell", "plateau_mode": "Zero"})
    monkeypatch.setenv("VITRIFIT2_PROFILE", "alpha")
    c2 = TestClient(app)                                                               # restart
    assert [f["run_id"] for f in c2.get(f"/api/v2/numeric/datasets/{ds['id']}/relaxation-fits").json()] == [kww["run_id"], mx["run_id"]]
    payload = c2.get("/api/backup").content
    restore_backup_bytes(payload, str(tmp_path / "restored"), tmp_path / "lib")
    again = VitriFitStore(tmp_path / "restored")
    assert [f["run_id"] for f in nr.list_fits(again, ds["id"])] == [kww["run_id"], mx["run_id"]]
    assert nr.get_fit(again, mx["run_id"])["mapping"]["model"] == "Maxwell"
    assert nr.get_fit(again, mx["run_id"])["selection"]["count"] == 151


def test_runs_without_native_identity_fail_closed(client, tmp_path):
    ds, saved = _native_kww(client)
    store = VitriFitStore(tmp_path / "lib")
    import json as _json
    with store._db() as db:                                    # a run whose config lost its payload pin
        db.execute("UPDATE analysis_runs SET config_json=? WHERE id=?",
                   (_json.dumps({**saved["config"], "payload_sha256": "0" * 64}), saved["run_id"]))
    assert client.get(f"/api/v2/numeric/relaxation-fits/{saved['run_id']}").status_code == 404
    assert client.get(f"/api/v2/numeric/datasets/{ds['id']}/relaxation-fits").json() == []
