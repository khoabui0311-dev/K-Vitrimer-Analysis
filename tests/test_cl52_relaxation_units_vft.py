"""CL-52: relaxation unit disclosure (X-P1-1), millipascal refusal (X-P2-1), VFT boundary flag (X-P2-2).

Numbers are never changed by these fixes: only warnings and flags are added, or an ambiguous unit is refused.
"""
import numpy as np
import pytest
from fastapi.testclient import TestClient

from can_relax.core.kinetics import KineticsEngine
from can_relax.io.parser import parse_curve_records
from vitrifit2.api import app, get_store
from vitrifit2.import_adapter import import_relaxation_upload, preview_relaxation_upload

TIMES = (1, 2, 4, 8, 16, 32)


def triplet(header, times=TIMES, temp=150, fmt="{}"):
    rows = "\n".join(f"{temp},{fmt.format(t)},{2.0 * 0.9 ** i}" for i, t in enumerate(times))
    return (header + "\n" + rows + "\n").encode()


def pairs(time_label, modulus_label):
    rows = "\n".join(f"{t},{2.0 * 0.9 ** i}" for i, t in enumerate(TIMES))
    return f"150.0,\n{time_label},{modulus_label}\n{rows}\n".encode()


# ------------------------------------------------------------------ X-P1-1
@pytest.mark.parametrize("raw, assumed", [
    (triplet("Temp (C),Time,Modulus"), {"Time": "s", "Modulus": "MPa"}),
    (triplet("Temp (C),Time (s),Modulus"), {"Modulus": "MPa"}),
    (triplet("Temp (C),Time,Modulus (kPa)"), {"Time": "s"}),
    (pairs("Time", "Modulus"), {"Time": "s", "Modulus": "MPa"}),
])
def test_undeclared_units_are_disclosed_and_require_review(raw, assumed):
    preview = preview_relaxation_upload("r.csv", raw)
    curve = preview["curves"][0]
    assert curve["assumed_units"] == assumed
    assert preview["needs_review"] is True
    text = " ".join(curve["warnings"])
    assert "no unit declared" in text and all(f"{k} as {v}" in text for k, v in assumed.items())


@pytest.mark.parametrize("raw", [
    triplet("Temp (C),Time (s),Modulus (MPa)"), triplet("Temp (C),Time_min,Modulus_kPa"),
    pairs("Time (s)", "Modulus (MPa)"), pairs("Time [min]", "Modulus [Pa]"),
])
def test_declared_units_carry_no_assumption(raw):
    preview = preview_relaxation_upload("r.csv", raw)
    assert preview["curves"][0]["assumed_units"] == {} and not preview["warnings"]


def test_inline_value_units_count_as_declared():
    raw = ("Temp (C),Time,Modulus\n" + "\n".join(f"150,{t} s,{2.0 * 0.9 ** i} MPa" for i, t in enumerate(TIMES))).encode()
    assert preview_relaxation_upload("r.csv", raw)["curves"][0]["assumed_units"] == {}


def test_values_are_unchanged_by_the_disclosure(tmp_path):
    declared, undeclared = tmp_path / "a.csv", tmp_path / "b.csv"
    declared.write_bytes(triplet("Temp (C),Time (s),Modulus (MPa)"))
    undeclared.write_bytes(triplet("Temp (C),Time,Modulus"))
    a, b = parse_curve_records(declared)[0], parse_curve_records(undeclared)[0]
    assert a["Data"].equals(b["Data"]) and a["Temp"] == b["Temp"]


def test_guided_import_refuses_without_acknowledgement_and_persists_the_assumption(tmp_path, monkeypatch):
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(tmp_path / "ws"))
    store = get_store()
    sample = store.create_sample(store.create_project("P"), "A")
    raw = triplet("Temp (C),Time,Modulus")
    preview = preview_relaxation_upload("r.csv", raw)
    meta = {"preview_sha256": preview["file_sha256"], "preview_curve_count": 1}
    with pytest.raises(ValueError, match="acknowledge"):
        import_relaxation_upload(store, sample, "r.csv", raw, meta, request_id="req-1")
    import_relaxation_upload(store, sample, "r.csv", raw, {**meta, "review_warnings_acknowledged": True},
                             request_id="req-2")
    client = TestClient(app)
    experiments = client.get(f"/api/samples/{sample}/experiments").json()
    text = str(experiments)
    assert "no unit declared" in text and "assumed_units" in text


# ------------------------------------------------------------------ X-P2-1
@pytest.mark.parametrize("raw", [
    triplet("Temp (C),Time (s),Modulus (mPa)"), triplet("Temp (C),Time (s),Modulus [mPa]"),
    triplet("Temp (C),Time (s),Modulus_mPa"), pairs("Time (s)", "Modulus (mPa)"),
    ("Temp (C),Time (s),Modulus\n" + "\n".join(f"150,{t},{2.0 * 0.9 ** i} mPa" for i, t in enumerate(TIMES))).encode(),
])
def test_millipascal_is_refused_not_read_as_megapascal(raw):
    with pytest.raises(ValueError, match="millipascal"):
        preview_relaxation_upload("r.csv", raw)


@pytest.mark.parametrize("label, factor", [("MPa", 1.0), ("mpa", 1.0), ("MPA", 1.0), ("kPa", 1e-3), ("KPa", 1e-3), ("Pa", 1e-6)])
def test_existing_modulus_unit_spellings_keep_their_meaning(label, factor):
    curve = preview_relaxation_upload("r.csv", triplet(f"Temp (C),Time (s),Modulus ({label})"))["curves"][0]
    assert curve["first_modulus_mpa"] == pytest.approx(2.0 * factor)


# ------------------------------------------------------------------ X-P2-2
def test_vft_lower_bound_is_flagged_and_parameters_unchanged():
    T = np.array([100, 110, 120, 130, 140.])
    fit = KineticsEngine().fit_vft(T, np.exp(-20 + 12000 / (T + 273.15)))
    assert fit["T0_at_bound"] == "lower" and fit["Params"]["T0"] == pytest.approx(0, abs=1e-6)
    assert "bound" in fit["Warning"]


def test_vft_interior_solution_is_not_flagged():
    T = np.array([80, 95, 110, 125, 140, 155.])
    fit = KineticsEngine().fit_vft(T, np.exp(-8 + 900 / (T + 273.15 - 250)))
    assert fit["T0_at_bound"] is None and "Warning" not in fit
    assert fit["Params"]["T0"] == pytest.approx(250, abs=1)


def test_saved_vft_comparison_reports_the_boundary(tmp_path, monkeypatch):
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(tmp_path / "ws"))
    client = TestClient(app)
    pid = client.post("/api/projects", json={"name": "P"}).json()["id"]
    sid = client.post(f"/api/projects/{pid}/samples", json={"name": "A"}).json()["id"]
    run_ids = []
    for tc in (100, 110, 120, 130, 140):
        tau = float(np.exp(-20 + 12000 / (tc + 273.15)))
        t = np.geomspace(tau / 100, tau * 20, 60)
        body = f"{tc},\nTime (s),Modulus (MPa)\n" + "\n".join(f"{float(x)!r},{float(2 * np.exp(-x / tau))!r}" for x in t) + "\n"
        exp = client.post(f"/api/samples/{sid}/experiments", files={"file": (f"r{tc}.csv", body.encode(), "text/csv")}).json()
        curve = client.get(f"/api/experiments/{exp['experiment_id']}/curves").json()[0]
        fit = client.post(f"/api/curves/{curve['id']}/fit", json={"model": "Single_KWW", "component": "characteristic"})
        assert fit.status_code in (200, 201), fit.text
        run_ids.append(fit.json()["run_id"])
    saved = client.post("/api/compare", json={"run_ids": run_ids, "mode": "kinetics", "kinetic_model": "VFT"})
    assert saved.status_code == 200, saved.text
    entry = saved.json()["samples"][0]
    assert entry["t0_at_bound"] == "lower" and "bound" in entry["warning"]
