"""CL-61: one synthetic end-to-end research workflow on the integrated beta branch.

project -> material -> batches -> theoretical/actual formulations -> samples (explicit batch links)
-> specimens -> DMA measurements -> saved DMA analyses -> DMA comparison
-> relaxation import with declared units (CL-52) -> fits -> Arrhenius comparison
-> backup -> verify -> restore into a new library -> everything reproduced from the restored copy.

Synthetic data only. No assertion here relaxes any existing scientific contract.
"""
import math
import os

import numpy as np
import pytest
from fastapi.testclient import TestClient

from vitrifit2.api import app
from vitrifit2.backup_verify import verify_backup_bytes
from vitrifit2.material_publication import WORKSPACE_SOURCE_PREFIX

V2 = "/api/v2"
R = 8.314462618
EA_TRUE_J_MOL = 12000 * R               # synthetic tau = exp(-20 + 12000 / T)
CONDITIONS = {"frequency_hz": 1.0, "deformation_mode": "tension", "heating_rate_c_min": 3.0, "strain_amplitude_percent": 0.1}
DMA_COLS = {"temperature_c": "T", "storage_modulus": "Ep", "loss_modulus": "Epp"}


def _dma_csv(peak_c):
    rows = ["T,Ep,Epp"] + [f"{t},{5 + 2000 / (1 + math.exp((t - peak_c + 5) / 8))},{100 + 400 * math.exp(-((t - peak_c) / 10) ** 2)}"
                           for t in range(0, 141)]
    return "\n".join(rows).encode()


def _relaxation_csv(tc):
    tau = float(np.exp(-20 + 12000 / (tc + 273.15)))
    t = np.geomspace(tau / 100, tau * 20, 60)
    return (f"{tc},\nTime (s),Modulus (MPa)\n" + "\n".join(f"{float(x)!r},{float(2 * np.exp(-x / tau))!r}" for x in t) + "\n").encode()


def _ok(r, code=None):
    assert r.status_code < 300 if code is None else r.status_code == code, r.text[:400]
    return r.json()


def _state(c, pid, bids, sids, dma_ids, run_ids):
    """Everything the workflow produced, read back through the public API."""
    return {
        "hierarchy": _ok(c.get(f"{V2}/projects/{pid}/hierarchy")),
        "formulations": [_ok(c.get(f"{V2}/batches/{b}/formulations")) for b in bids],
        "links": [_ok(c.get(f"{V2}/samples/{s}/batch-link")) for s in sids],
        "profiles": [_ok(c.get(f"{V2}/samples/{s}/profile")) for s in sids],
        "dma": _ok(c.post("/api/dma-comparison/preview", json={"analysis_ids": dma_ids, "target_c": 25.0, "tolerance_c": 1.0})),
        "arrhenius": _ok(c.post("/api/compare", json={"run_ids": run_ids, "mode": "kinetics", "kinetic_model": "Arrhenius"})),
    }


def test_end_to_end_research_workflow_survives_backup_and_restore(tmp_path, monkeypatch):
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(tmp_path / "ws"))
    c = TestClient(app)

    # Project, material, two synthesis batches.
    pid = _ok(c.post("/api/projects", json={"name": "Vitrimer study"}))["id"]
    mid = _ok(c.post(f"{V2}/projects/{pid}/materials", json={"name": "System A", "description": "synthetic epoxy vitrimer"}))["id"]
    bids = [_ok(c.post(f"{V2}/materials/{mid}/batches", json={"label": label, "synthesis_date": date, "notes": note}))["id"]
            for label, date, note in (("A-1", "2026-03-02", "cured 4 h at 150 °C"), ("A-2", "2026-03-09", ""))]

    # Theoretical and actual formulations, entered separately; one correction revision.
    theory = [{"name": "DGEBA", "role": "monomer", "amount": 10.0, "unit": "g"},
              {"name": "Glutaric anhydride", "role": "hardener", "amount": 0.9, "unit": "eq", "basis": "relative to epoxide groups"}]
    for b in bids:
        _ok(c.post(f"{V2}/batches/{b}/formulations", json={"kind": "theoretical", "components": theory}))
    first = _ok(c.post(f"{V2}/batches/{bids[0]}/formulations", json={"kind": "actual", "components": [
        {"name": "DGEBA", "role": "monomer", "amount": 10.03, "unit": "g"},
        {"name": "Glutaric anhydride", "role": "hardener", "amount": 3.212, "unit": "g"}]}))
    _ok(c.post(f"{V2}/batches/{bids[0]}/formulations", json={"kind": "actual", "parent_id": first["formulation_id"],
        "note": "transcription corrected", "components": [
            {"name": "DGEBA", "role": "monomer", "amount": 10.30, "unit": "g"},
            {"name": "Glutaric anhydride", "role": "hardener", "amount": 3.212, "unit": "g"}]}))
    assert _ok(c.get(f"{V2}/batches/{bids[1]}/formulations"))["actual"]["current"] is None   # never assumed

    # Samples: one per batch (explicit links) and one legacy sample left unassigned.
    sids = [_ok(c.post(f"/api/projects/{pid}/samples", json={"name": n}))["id"] for n in ("A-1 bar", "A-2 bar", "Legacy")]
    for s, b in zip(sids, bids):
        _ok(c.post(f"{V2}/samples/{s}/batch-link", json={"batch_id": b, "note": "weighed batch label"}), 201)

    # Specimens, DMA measurements with structured conditions, saved DMA analyses.
    dma_ids = []
    for s, peak in zip(sids[:2], (60, 64)):
        spec = _ok(c.post(f"{V2}/samples/{s}/specimens", json={"label": "bar-1"}))["id"]
        meas = _ok(c.post(f"{V2}/specimens/{spec}/measurements", json={"technique": "DMA", "method": "temperature_ramp",
                                                                       "conditions": CONDITIONS}))["id"]
        fid = _ok(c.post(f"{V2}/measurements/{meas}/thermal/workspace/files",
                         files={"file": ("dma.csv", _dma_csv(peak), "text/csv")}))["file_id"]
        saved = _ok(c.post(f"{V2}/measurements/{meas}/thermal/workspace/analyses", json={
            "file_id": fid, "columns": DMA_COLS, "reversal_threshold_c": 5, "modulus_unit": "MPa",
            "window": {"row_start": 0, "row_end": 140, "direction": "heating"}}))
        dma_ids.append(WORKSPACE_SOURCE_PREFIX + saved["analysis_id"])

    # Relaxation runs with declared units on the A-1 sample, fitted and compared (Arrhenius).
    run_ids = []
    for tc in (100, 110, 120, 130, 140):
        exp = _ok(c.post(f"/api/samples/{sids[0]}/experiments", files={"file": (f"r{tc}.csv", _relaxation_csv(tc), "text/csv")}))
        curve = _ok(c.get(f"/api/experiments/{exp['experiment_id']}/curves"))[0]
        run_ids.append(_ok(c.post(f"/api/curves/{curve['id']}/fit", json={"model": "Single_KWW", "component": "characteristic"}))["run_id"])

    before = _state(c, pid, bids, sids, dma_ids, run_ids)

    # Scientific checks on the live library (values the workflow must reproduce after restore).
    tree = {m["name"]: {b["label"]: [s["name"] for s in b["samples"]] for b in m["batches"]} for m in before["hierarchy"]["materials"]}
    assert tree == {"System A": {"A-1": ["A-1 bar"], "A-2": ["A-2 bar"]}}
    assert [s["name"] for s in before["hierarchy"]["unassigned_samples"]["samples"]] == ["Legacy"]
    assert before["formulations"][0]["actual"]["current"]["components"][0]["amount"] == 10.30
    assert [h["revision"] for h in before["formulations"][0]["actual"]["history"]] == [1, 2]
    catalog = {s["analysis_id"] for s in _ok(c.get("/api/dma-comparison/sources"))}
    assert set(dma_ids) <= catalog                                                # guided records are comparable
    assert len(before["dma"]["peak"]["rows"]) == 2
    assert before["dma"]["aggregation"] == "disabled_pending_owner_criteria"        # D-3 still open
    assert before["dma"]["peak"]["summary"] is None
    assert not [n for n in before["dma"]["condition_notes"] if "Incompatible" in n or "Unknown" in n]
    entry = before["arrhenius"]["samples"][0]
    assert entry["Ea_kj_mol"] == pytest.approx(EA_TRUE_J_MOL / 1000, rel=0.03), entry     # 99.8 kJ/mol synthetic

    # Backup, verify, restore into a new library, reopen and reproduce.
    payload = c.get("/api/backup").content
    report = verify_backup_bytes(payload)
    assert report["status"] == "verified" and report["raw_blob_count"] == 2 + 5    # 2 DMA files + 5 relaxation files
    target = tmp_path / "restored"
    _ok(c.post(f"{V2}/backup/restore", files={"file": ("b.zip", payload, "application/zip")},
               data={"target_dir": str(target)}), 201)
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(target))
    restored = TestClient(app)
    after = _state(restored, pid, bids, sids, dma_ids, run_ids)
    assert after["hierarchy"] == before["hierarchy"]
    assert after["formulations"] == before["formulations"]
    assert after["links"] == before["links"]
    assert after["profiles"] == before["profiles"]
    assert after["dma"] == before["dma"]
    assert after["arrhenius"]["samples"] == before["arrhenius"]["samples"]
    assert verify_backup_bytes(restored.get("/api/backup").content)["status"] == "verified"
    assert os.path.realpath(target) != os.path.realpath(tmp_path / "ws")
