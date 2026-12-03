"""CL-51 Stage 3: realistic synthetic laboratory workflow, end to end through the local HTTP API.

Three polymer systems (A, B, C), five synthesis batches, two specimens per batch, repeated DMA,
DSC heat/cool/reheat, tensile, stress relaxation at four temperatures and Arrhenius fitting.
Fixtures: docs/v2/acceptance/fixtures/cl51 (closed-form, regenerate with make_fixtures.py).

Steps 1-12 follow the CL-51 brief. A step that the product cannot do is NOT passed: it is a
strict-xfail in section G, or recorded as a workaround in the doc (§4).
"""
import csv
import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vitrifit2.api import app

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "docs" / "v2" / "acceptance" / "fixtures" / "cl51"
MAN = json.loads((FIX / "manifest.json").read_text(encoding="utf-8"))
SYSTEMS = MAN["systems"]
DMA_COLS = {"temperature_c": "T (C)", "storage_modulus": "Ep (MPa)", "loss_modulus": "Epp (MPa)"}
DSC_COLS = {"temperature_c": "T (C)", "heat_flow": "Heat flow (mW)"}


def raw(name):
    return (FIX / name).read_bytes()


def ok(response, code=(200, 201)):
    assert response.status_code in ((code,) if isinstance(code, int) else code), response.text[:600]
    return response.json() if "json" in response.headers.get("content-type", "") else response


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    """Steps 1-8 build one project; later tests inspect, revise, export, back up and reopen it."""
    data_dir = tmp_path_factory.mktemp("lab") / "workspace"
    mp = pytest.MonkeyPatch()
    mp.setenv("VITRIFIT2_DATA_DIR", str(data_dir))
    c = TestClient(app)
    L = {"dir": data_dir, "client": c, "batches": {}, "specimens": {}, "dma": {}, "dsc": {}, "tensile": {}, "runs": {}}

    # 1. project
    L["project"] = ok(c.post("/api/projects", json={"name": "Synthetic vitrimer programme"}))["id"]
    # 2. materials and batches: no material level exists (G1); convention "System X / Batch n", one sample per batch
    for sys, spec in SYSTEMS.items():
        for batch, actual_eq in spec["batches"].items():
            sid = ok(c.post(f"/api/projects/{L['project']}/samples", json={"name": f"System {sys} / Batch {batch}"}))["id"]
            L["batches"][(sys, batch)] = sid
            # 3. formulation: theoretical vs actual kept as structured specimen metadata (no formulation record, G2)
            for k in (1, 2):
                meta = {"material_system": sys, "batch": batch,
                        "formulation": {"theoretical": {"hardener_eq": 1.00}, "actual": {"hardener_eq": actual_eq}},
                        "geometry_mm": {"gauge_length": 20, "width": 4, "thickness": 2}}
                L["specimens"][(sys, batch, k)] = ok(c.post(f"/api/v2/samples/{sid}/specimens",
                                                            json={"label": f"{sys}{batch}-{k}", "metadata": meta}))["id"]
    # 4-7. import, confirm mapping/units, select windows, analyse (batch 1 specimen 1 of each system)
    for sys in SYSTEMS:
        spec = L["specimens"][(sys, "1", 1)]
        meas = lambda t, m, cond: ok(c.post(f"/api/v2/specimens/{spec}/measurements",
                                            json={"technique": t, "method": m, "conditions": cond}))["id"]
        dma_cond = {"frequency_hz": 1, "deformation_mode": "tension", "heating_rate_c_min": 3, "strain_percent": 0.05}
        for tag in ("", "_repeat"):                               # repeated DMA = two measurements, never merged
            mid = meas("DMA", "temperature_ramp", dma_cond)
            base = f"/api/v2/measurements/{mid}/thermal/workspace"
            fid = ok(c.post(base + "/files", files={"file": (f"dma_{sys}{tag}.csv", raw(f"dma_{sys}{tag}.csv"), "text/csv")}))["file_id"]
            trace = ok(c.post(base + "/trace", json={"file_id": fid, "columns": DMA_COLS, "reversal_threshold_c": 5}))
            assert [s["direction"] for s in trace["segments"]] == ["heating", "cooling"]
            rec = ok(c.post(base + "/analyses", json={"file_id": fid, "columns": DMA_COLS, "reversal_threshold_c": 5,
                     "modulus_unit": "MPa", "window": {"row_start": 0, "row_end": 140, "direction": "heating"},
                     "label": "first heating"}), 201)
            L["dma"].setdefault(sys, []).append((mid, fid, rec))
        mid = meas("DSC", "calorimetry", {"heating_rate_c_min": 10})
        base = f"/api/v2/measurements/{mid}/thermal/workspace"
        fid = ok(c.post(base + "/files", files={"file": (f"dsc_{sys}.csv", raw(f"dsc_{sys}.csv"), "text/csv")}))["file_id"]
        trace = ok(c.post(base + "/trace", json={"file_id": fid, "columns": DSC_COLS, "reversal_threshold_c": 5}))
        L["dsc_segments"] = [(s["direction"], s["row_start"], s["row_end"]) for s in trace["segments"]]
        heat2 = [s for s in trace["segments"] if s["direction"] == "heating"][-1]
        rs, re_ = heat2["row_start"], heat2["row_end"]
        L["dsc"][sys] = ok(c.post(base + "/analyses", json={"file_id": fid, "columns": DSC_COLS, "reversal_threshold_c": 5,
                           "heat_flow_unit": "mW", "scan_rate_c_min": 10, "label": "second heating",
                           "window": {"row_start": rs, "row_end": re_, "direction": "heating"},
                           "midpoint_windows": {"pre": {"row_start": rs, "row_end": rs + 25},
                                                "post": {"row_start": re_ - 25, "row_end": re_}}}), 201)
        mid = meas("Tensile", "tensile_test", {"temperature_c": 25, "crosshead_mm_min": 1})
        L["tensile"][sys] = ok(c.post(f"/api/v2/measurements/{mid}/tensile/import",
                               files={"file": (f"tensile_{sys}.csv", raw(f"tensile_{sys}.csv"), "text/csv")},
                               data={"columns_json": json.dumps({"displacement_mm": "extension_mm", "force_n": "load_N"}),
                                     "gauge_length_mm": "20", "width_mm": "4", "thickness_mm": "2"}), 201)
        # stress relaxation: legacy path is sample-scoped (G6); one experiment per temperature file
        for tc in MAN["relaxation_temperatures_c"]:
            name = f"relax_{sys}_{int(tc)}C.csv"
            exp = ok(c.post(f"/api/samples/{L['batches'][(sys, '1')]}/experiments",
                            files={"file": (name, raw(name), "text/csv")}), 201)
            cid = ok(c.get(f"/api/experiments/{exp['experiment_id']}/curves"))[0]["id"]
            run = ok(c.post(f"/api/curves/{cid}/fit", json={"model": "Single_KWW", "component": "characteristic"}), 201)
            L["runs"].setdefault(sys, []).append((tc, cid, run))
    yield L
    mp.undo()


# ------------------------------------------------------------------ steps 1-3
def test_w01_w02_w03_project_batches_specimens_and_formulations(lab):
    c = lab["client"]
    samples = ok(c.get(f"/api/projects/{lab['project']}/samples"))
    assert len(samples) == 5 and {s["name"].split(" / ")[0] for s in samples} == {"System A", "System B", "System C"}
    profile = ok(c.get(f"/api/v2/samples/{lab['batches'][('A', '2')]}/profile"))
    meta = {sp["label"]: sp["metadata"] for sp in profile["specimens"]}
    assert meta["A2-1"]["formulation"] == {"theoretical": {"hardener_eq": 1.0}, "actual": {"hardener_eq": 0.96}}


# ------------------------------------------------------------------ steps 4-7
def test_w04_repeated_measurements_are_separate_and_traceable(lab):
    for sys, recs in lab["dma"].items():
        (m1, f1, r1), (m2, f2, r2) = recs
        assert m1 != m2 and f1 != f2 and r1["analysis_id"] != r2["analysis_id"]
        assert r1["source_sha256"] != r2["source_sha256"]                    # different raw files


def test_w05_mapping_units_and_scan_segments_are_explicit(lab):
    assert [d for d, *_ in lab["dsc_segments"]] == ["heating", "cooling", "heating"]
    rec = lab["dma"]["A"][0][2]
    assert rec["config"]["modulus_unit"] == "MPa" and rec["config"]["columns"] == DMA_COLS


def test_w06_w07_dsc_second_heating_midpoint_and_tensile_modulus(lab):
    for sys, rec in lab["dsc"].items():
        mid = rec["results"]["dsc_midpoint"]
        assert mid["valid"] and mid["midpoint_temperature_c"] == pytest.approx(SYSTEMS[sys]["tg_dsc"], abs=0.3)
        win = rec["config"]["window"]
        assert win["direction"] == "heating" and win["row_start"] > 300          # the SECOND heating segment
    for sys, rec in lab["tensile"].items():
        assert rec["results"]["youngs_modulus_mpa"] == pytest.approx(SYSTEMS[sys]["e_mpa"], rel=1e-9)


def test_w07_relaxation_fits_recover_tau(lab):
    taus = {(v["system"], v["temperature_c"]): v["tau_s"] for v in MAN["files"].values()}
    for sys, runs in lab["runs"].items():
        for tc, _, run in runs:
            assert run["results"]["tau_s"] == pytest.approx(taus[(sys, tc)], rel=0.02), (sys, tc)


# ------------------------------------------------------------------ step 8: compare compatible specimens
def test_w08_arrhenius_comparison_recovers_activation_energies_without_extrapolation(lab):
    c = lab["client"]
    run_ids = [run["run_id"] for runs in lab["runs"].values() for _, _, run in runs]
    out = ok(c.post("/api/compare", json={"run_ids": run_ids, "mode": "kinetics", "kinetic_model": "Arrhenius"}))
    ea = {s["sample"].split(" / ")[0][-1]: s["Ea_kj_mol"] for s in out["samples"]}
    for sys, spec in SYSTEMS.items():
        assert ea[sys] == pytest.approx(spec["ea"], rel=0.03)
    assert all(s["fitted_curve"]["extrapolated"] is False for s in out["samples"])
    lab["comparison"] = ok(c.post("/api/comparisons", json={"name": "Arrhenius A-C", "mode": "kinetics",
                                                            "run_ids": run_ids, "settings": {"kinetic_model": "Arrhenius"}}), 201)["id"]


def test_w08b_material_matrix_keeps_repeats_as_separate_columns(lab):
    c = lab["client"]
    ids = [lab["tensile"][s]["analysis_id"] for s in SYSTEMS]
    mat = ok(c.post("/api/material-matrices", json={"name": "Tensile A-C", "analysis_ids": ids,
                                                    "target_temperatures_c": [25.0], "tolerance_c": 1.0}), 201)
    lab["matrix"] = mat["id"]
    rows = [r for r in mat.get("snapshot", mat)["rows"] if r["metric"] == "tensile_modulus"]
    assert sorted(round(r["value"]) for r in rows) == sorted(round(s["e_mpa"]) for s in SYSTEMS.values())


# ------------------------------------------------------------------ steps 9-10: figures and exports
def test_w09_w10_customised_figure_and_data_exports(lab):
    c = lab["client"]
    sources = ok(c.get("/api/figure-compositions/material-sources"))
    dma_ids = [s["analysis_id"] for s in sources if s.get("kind", s.get("technique")) in ("DMA", "dma") or "dma" in json.dumps(s).lower()]
    wanted = {r[2]["analysis_id"] for recs in lab["dma"].values() for r in recs[:1]}
    chosen = [i for i in dma_ids if any(w in i for w in wanted)]
    assert len(chosen) == 3, chosen
    design = {"columns": 1, "panels": [{"kind": "dma_storage", "measurement_analysis_ids": chosen, "material_yscale": "log"}],
              "style": {"pub_relfont_family": "DejaVu Sans", "pub_rel_ms": 3}}
    fig = ok(c.post("/api/figure-compositions", json={**design, "name": "E' of A-C"}), 201)
    svg = c.get(f"/api/figure-compositions/{fig['id']}/export?fmt=svg")
    assert svg.status_code == 200 and b"Storage modulus" in svg.content
    csv_text = c.get(f"/api/material-matrices/{lab['matrix']}/export.csv").content.decode("utf-8-sig")
    assert "tensile_modulus" in csv_text or "Young" in csv_text
    kin = c.get(f"/api/comparisons/{lab['comparison']}/kinetics.csv")
    assert kin.status_code == 200 and len(list(csv.reader(io.StringIO(kin.content.decode("utf-8-sig"))))) > 3


# ------------------------------------------------------------------ step 11: save, reopen, revise
def test_w11_reopen_and_revise_without_overwriting(lab):
    c2 = TestClient(app)                                                   # a fresh client on the same workspace
    mid, fid, first = lab["dma"]["B"][0]
    assert ok(c2.get(f"/api/v2/thermal/workspace/analyses/{first['analysis_id']}")) == first
    base = f"/api/v2/measurements/{mid}/thermal/workspace"
    revised = ok(c2.post(base + "/analyses", json={"file_id": fid, "columns": DMA_COLS, "reversal_threshold_c": 5,
                         "modulus_unit": "MPa", "window": {"row_start": 10, "row_end": 130, "direction": "heating"},
                         "parent_id": first["analysis_id"], "label": "revised window"}), 201)
    assert revised["parent_id"] == first["analysis_id"]
    assert ok(c2.get(f"/api/v2/thermal/workspace/analyses/{first['analysis_id']}")) == first
    assert ok(c2.get(f"/api/v2/thermal/workspace/analyses/{first['analysis_id']}/verify"))["reproduced"] is True
    history = ok(c2.get(base + "/analyses"))
    assert {h["analysis_id"] for h in history} >= {first["analysis_id"], revised["analysis_id"]}
    # relaxation: a new region makes the old fit stale but keeps it
    tc, cid, run = lab["runs"]["C"][0]
    times = ok(c2.get(f"/api/curves/{cid}"))["time_s"]
    ok(c2.post(f"/api/curves/{cid}/region", json={"mode": "exclude", "start_s": times[-6], "end_s": times[-1]}))
    old = ok(c2.get(f"/api/analyses/{run['run_id']}"))
    assert old["is_current"] is False and old["results"] == run["results"]   # stale, never rewritten


# ------------------------------------------------------------------ step 12: backup integrity and restore
def test_w12_backup_verifies_and_restores_into_an_empty_workspace(lab, tmp_path, monkeypatch):
    c = lab["client"]
    payload = c.get("/api/backup").content
    report = ok(c.post("/api/v2/backup/verify", files={"file": ("b.zip", payload, "application/zip")}))
    assert report["status"] == "verified" and report["database_integrity"] == "ok"
    restored = tmp_path / "restored"
    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        z.extractall(restored)                     # the documented manual restore: extract into VITRIFIT2_DATA_DIR
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(restored))
    c3 = TestClient(app)
    assert [s["name"] for s in ok(c3.get(f"/api/projects/{lab['project']}/samples"))] == \
           [s["name"] for s in ok(c.get(f"/api/projects/{lab['project']}/samples"))]
    for sys, recs in lab["dma"].items():
        for mid, fid, rec in recs:
            assert hashlib.sha256(c3.get(f"/api/v2/files/{fid}/raw").content).hexdigest() == rec["source_sha256"]
            assert ok(c3.get(f"/api/v2/thermal/workspace/analyses/{rec['analysis_id']}/verify"))["reproduced"] is True


# ============================================================ G. workflow gaps (strict xfail)
xfail = lambda reason: pytest.mark.xfail(strict=True, reason=reason)


@xfail("WG-1: no in-app restore; a backup can only be restored by stopping the app and extracting the ZIP by hand")
def test_wg1_backup_can_be_restored_in_app():
    assert any("restore" in p and "backup" in p for p in app.openapi()["paths"])


@xfail("WG-2: an analysis revision cannot be labelled as superseding; history shows parent links only for thermal workspace")
def test_wg2_rheology_and_tensile_revisions_carry_parent_links(lab):
    rec = lab["tensile"]["A"]
    assert "parent_id" in rec


@xfail("WG-3: relaxation runs are not linked to the specimen whose metadata/formulation they belong to")
def test_wg3_relaxation_run_resolves_to_a_specimen(lab):
    run = lab["runs"]["A"][0][2]
    assert any("specimen" in k for k in ok(lab["client"].get(f"/api/analyses/{run['run_id']}")))
