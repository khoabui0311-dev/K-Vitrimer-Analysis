"""Additional CX-66 safety checks around the independent CL-47 acceptance table."""
import hashlib
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from vitrifit2.api import app
from vitrifit2.thermal_import_probe import suggest_thermal_layout
from tests.test_v2_thermal_guided_import import measurement

FIXTURES = Path(__file__).resolve().parents[1] / "docs/v2/acceptance/fixtures/cl47"


@pytest.mark.parametrize("unit", ["s", "sec", "seconds", "min", "minutes", "ms", "µs", "h", "hr", "days", "sec.", "min."])
def test_time_units_never_suggest_a_temperature_role(unit):
    raw = (f"t ({unit}),Ts,E',E''\n" + "\n".join(
        f"{i}.0,{20+i}.0,1000.0,100.0" for i in range(12))).encode()
    block = suggest_thermal_layout(raw)["blocks"][0]
    assert "temperature_c" not in block["role_suggestions"]
    assert block["header_unit_text"][0] == unit  # display text is preserved
    celsius = raw.replace(f"t ({unit})".encode(), b"T [C]")
    assert suggest_thermal_layout(celsius)["blocks"][0]["role_suggestions"]["temperature_c"] == 1


def test_bare_lowercase_t_is_not_a_temperature_hint():
    raw = ("t,T,Ep,Epp\n" + "\n".join(f"{i}.0,{20+i}.0,1000.0,100.0" for i in range(12))).encode()
    assert suggest_thermal_layout(raw)["blocks"][0]["role_suggestions"]["temperature_c"] == 2


@pytest.mark.parametrize("damaged", ["169O,50.0,5.0", "NaN,50.0,5.0", "bad,50.0,5.0"])
def test_damaged_numeric_boundary_is_an_issue_not_a_header(damaged):
    raw = ("T,Ep,Epp\n" + "\n".join(f"{i}.0,50.0,5.0" for i in range(10))
           + "\n" + damaged + "\n" + "\n".join(f"{i}.0,50.0,5.0" for i in range(11,21))).encode()
    result = suggest_thermal_layout(raw)
    assert len(result["blocks"]) == 2
    assert all(12 in b["issues"] for b in result["blocks"])
    assert result["blocks"][1]["header_line"] == 1


def test_stored_file_proposal_and_tan_delta_comparison_are_read_only(tmp_path, monkeypatch):
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(tmp_path / "library"))
    raw = (FIXTURES / "dma_heat_cool_reheat_utf16.txt").read_bytes()
    with TestClient(app) as client:
        mid = measurement(client, "DMA", "temperature_ramp")
        base = f"/api/v2/measurements/{mid}/thermal/workspace"
        upload = client.post(base + "/files", files={"file": ("Đo nhiệt.txt", raw)}).raise_for_status().json()
        fid = upload["file_id"]
        proposal = client.post(base + "/suggest", json={"file_id": fid}).raise_for_status().json()
        assert proposal == upload["suggestions"]
        block = proposal["blocks"][1]
        body = dict(file_id=fid, columns={"temperature_c":"2", "storage_modulus":"3", "loss_modulus":"4"},
                    reversal_threshold_c=5, compare_only_column="5",
                    layout=dict(kind=".csv", sheet=None, encoding="utf-16", delimiter="\t", decimal_mark=".",
                                first_row=block["first_line"], last_row=block["last_line"]))
        trace = client.post(base + "/trace", json=body).raise_for_status().json()
        comparison = trace["tan_delta_comparison"]
        assert comparison["max_absolute_difference"] < 5.1e-7  # fixture tan delta is rounded to six decimals
        assert comparison["n_points"] == 261
        assert trace["source_sha256"] == hashlib.sha256(raw).hexdigest()
        assert client.get(base + "/analyses").json() == []
        assert client.get(f"/api/v2/files/{fid}/raw").content == raw
        # Comparison never enters scientific inputs; the exact result is unchanged.
        save = {**body, "modulus_unit":"MPa", "window":{"row_start":0,"row_end":260,"direction":"heating"}}
        first = client.post(base + "/analyses", json=save).raise_for_status().json()
        del save["compare_only_column"]
        second = client.post(base + "/analyses", json=save).raise_for_status().json()
        assert first["results"] == second["results"]
        assert client.get(f"/api/v2/thermal/workspace/analyses/{first['analysis_id']}/verify").json()["reproduced"]
        other = measurement(client, "DMA", "temperature_ramp")
        assert client.post(f"/api/v2/measurements/{other}/thermal/workspace/suggest", json={"file_id":fid}).status_code == 422
