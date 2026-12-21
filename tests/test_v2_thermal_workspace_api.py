"""HTTP-level thermal workspace coverage (runs in CI where FastAPI is installed)."""
import json

import numpy as np
from fastapi.testclient import TestClient

from vitrifit2.api import app

COLS = {"temperature_c": "T", "storage_modulus": "Ep", "loss_modulus": "Epp"}


def _raw():
    t = np.concatenate([np.arange(30.0, 151.0), np.arange(149.0, 29.0, -1.0)])
    ep = 10 ** (9 - 2.5 / (1 + np.exp(-(t - 110) / 4)))
    rows = [f"{float(a)!r},{float(b)!r},{float(b) * .1!r}" for a, b in zip(t, ep)]
    return ("T,Ep,Epp\n" + "\n".join(rows) + "\n").encode()


def _measurement(client, technique, method):
    project = client.post("/api/projects", json={"name": "P"}).json()["id"]
    sample = client.post(f"/api/projects/{project}/samples", json={"name": "VUGT"}).json()["id"]
    specimen = client.post(f"/api/v2/samples/{sample}/specimens", json={"label": "film"}).json()["id"]
    return client.post(f"/api/v2/specimens/{specimen}/measurements",
                       json={"technique": technique, "method": method}).json()["id"]


def test_workspace_http_flow_immutability_and_legacy_endpoints(tmp_path, monkeypatch):
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(tmp_path / "workspace"))
    client = TestClient(app)
    mid = _measurement(client, "DMA", "temperature_ramp")
    base = f"/api/v2/measurements/{mid}/thermal/workspace"
    raw = _raw()
    up = client.post(base + "/files", files={"file": ("cycle.csv", raw, "text/csv")})
    assert up.status_code == 201, up.text
    file_id = up.json()["file_id"]
    assert client.get(f"/api/v2/files/{file_id}/raw").content == raw
    trace = client.post(base + "/trace", json={"file_id": file_id, "columns": COLS, "reversal_threshold_c": 5})
    assert trace.status_code == 200, trace.text
    assert [s["direction"] for s in trace.json()["segments"]] == ["heating", "cooling"]
    assert client.get(base + "/analyses").json() == []          # a trace view creates no record
    body = {"file_id": file_id, "columns": COLS, "reversal_threshold_c": 5, "modulus_unit": "Pa",
            "window": {"row_start": 0, "row_end": 120, "direction": "heating"},
            "onset_windows": {"glassy": {"row_start": 0, "row_end": 40},
                              "transition": {"row_start": 76, "row_end": 84}}, "label": "heat 1"}
    first = client.post(base + "/analyses", json=body)
    assert first.status_code == 201, first.text
    a1 = first.json()
    assert a1["algorithm_version"] == "thermal_workspace_v1" and a1["results"]["storage_modulus_onset"]["valid"]
    second = client.post(base + "/analyses", json={**body, "parent_id": a1["analysis_id"],
                                                   "window": {"row_start": 121, "row_end": 240, "direction": "cooling"},
                                                   "onset_windows": None, "label": "cool 1"})
    assert second.status_code == 201, second.text
    assert second.json()["parent_id"] == a1["analysis_id"]
    assert [x["analysis_id"] for x in client.get(base + "/analyses").json()] == [a1["analysis_id"], second.json()["analysis_id"]]
    assert client.get(f"/api/v2/thermal/workspace/analyses/{a1['analysis_id']}").json() == a1
    assert client.get(f"/api/v2/thermal/workspace/analyses/{a1['analysis_id']}/verify").json()["reproduced"] is True
    # Legacy thermal history is not polluted by workspace records.
    assert client.get(f"/api/v2/measurements/{mid}/thermal/analyses").json() == []
    # Validation: reversal inside window, float row ids, unknown ids.
    assert client.post(base + "/analyses", json={**body, "window": {"row_start": 0, "row_end": 200, "direction": "heating"}}).status_code == 422
    assert client.post(base + "/analyses", json={**body, "window": {"row_start": 0.5, "row_end": 120, "direction": "heating"}}).status_code == 422
    assert client.post(base + "/trace", json={"file_id": "missing", "columns": COLS, "reversal_threshold_c": 5}).status_code == 404
    assert client.get("/api/v2/thermal/workspace/analyses/missing").status_code == 404
    assert len(client.get(base + "/analyses").json()) == 2


def test_dsc_midpoint_http_flow_and_scope(tmp_path, monkeypatch):
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(tmp_path / "workspace"))
    client = TestClient(app)
    mid = _measurement(client, "DSC", "calorimetry")
    base = f"/api/v2/measurements/{mid}/thermal/workspace"
    t = np.arange(20.0, 140.0)
    q = (1.0 + 0.002 * t) + ((1.6 - 0.001 * t) - (1.0 + 0.002 * t)) / (1 + np.exp(-(t - 78.3) / 2.0))
    raw = ("T,q\n" + "\n".join(f"{float(a)!r},{float(b)!r}" for a, b in zip(t, q)) + "\n").encode()
    file_id = client.post(base + "/files", files={"file": ("dsc.csv", raw, "text/csv")}).json()["file_id"]
    body = {"file_id": file_id, "columns": {"temperature_c": "T", "heat_flow": "q"}, "reversal_threshold_c": 5,
            "heat_flow_unit": "mW", "scan_rate_c_min": 10,
            "window": {"row_start": 0, "row_end": 119, "direction": "heating"},
            "midpoint_windows": {"pre": {"row_start": 0, "row_end": 29}, "post": {"row_start": 90, "row_end": 119}}}
    res = client.post(base + "/analyses", json=body)
    assert res.status_code == 201, res.text
    rec = res.json()
    assert rec["results"]["dsc_midpoint"]["valid"] is True
    assert abs(rec["results"]["dsc_midpoint"]["midpoint_temperature_c"] - 78.3) < 0.05
    assert client.get(f"/api/v2/thermal/workspace/analyses/{rec['analysis_id']}/verify").json()["reproduced"] is True
    bad = {**body, "midpoint_windows": {"pre": {"row_start": 0.5, "row_end": 29}, "post": body["midpoint_windows"]["post"]}}
    assert client.post(base + "/analyses", json=bad).status_code == 422          # float row ids are rejected
    swapped = {**body, "midpoint_windows": {"pre": body["midpoint_windows"]["post"], "post": body["midpoint_windows"]["pre"]}}
    assert client.post(base + "/analyses", json=swapped).status_code == 422      # pre must precede post
    assert len(client.get(base + "/analyses").json()) == 1
