"""Independent HTTP review of CL-10's optional temperature-unit proposal.

Run on exactly 054bb6c (plus this validation file). Uses FastAPI TestClient
and a temporary synthetic workspace; no user data, network or pytest.
PASS denotes a verified assertion; GAP denotes reproduced unsafe behavior,
not desired acceptance. Exit 1 if known gaps remain.
"""
from __future__ import annotations

import math
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient
from vitrifit2.api import app


def main():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    gaps = []
    with tempfile.TemporaryDirectory(prefix="vitrifit-thermal-unit-review-") as temp:
        with patch.dict(os.environ, {"VITRIFIT2_DATA_DIR": temp}), TestClient(app) as client:
            def post(path, body, status=201):
                res = client.post(path, json=body)
                assert res.status_code == status, (path, res.status_code, res.text)
                return res.json()

            def get(path):
                res = client.get(path)
                res.raise_for_status()
                return res.json()

            p = post("/api/projects", {"name": "Synthetic temperature review"})["id"]
            s = post(f"/api/projects/{p}/samples", {"name": "Synthetic network"})["id"]
            specimen = post(f"/api/v2/samples/{s}/specimens", {"label": "Film"})["id"]
            for technique, method in (("DSC", "calorimetry"), ("DMA", "temperature_ramp")):
                measurement = post(f"/api/v2/specimens/{specimen}/measurements",
                                   {"technique": technique, "method": method})["id"]
                base = f"/api/v2/measurements/{measurement}/thermal/workspace"
                def raw(offset):
                    if technique == "DSC":
                        return ("T,q\n" + "\n".join(
                            f"{t+offset:.8f},{1 if t < 60 else 3 if t > 80 else 1+(t-60)/10}"
                            for t in range(20, 121)) + "\n").encode()
                    return ("T,Ep,Epp\n" + "\n".join(
                        f"{t+offset:.8f},100,{50-abs(t-90)}"
                        for t in range(60, 121, 5)) + "\n").encode()

                def upload(name, content):
                    res = client.post(base+"/files", files={"file": (name, content, "text/csv")})
                    assert res.status_code == 201, res.text
                    fid = res.json()["file_id"]
                    assert client.get(f"/api/v2/files/{fid}/raw").content == content
                    return fid

                fc, fk = upload("c.csv", raw(0)), upload("k.csv", raw(273.15))
                if technique == "DSC":
                    cols = {"temperature_c": "T", "heat_flow": "q"}
                    config = {"heat_flow_unit": "mW", "scan_rate_c_min": 10,
                              "window": {"row_start": 0, "row_end": 100, "direction": "heating"},
                              "midpoint_windows": {"pre": {"row_start": 0, "row_end": 30},
                                                   "post": {"row_start": 70, "row_end": 100}}}
                    target = 70
                    def value(r):
                        return r["results"]["dsc_midpoint"]["midpoint_temperature_c"]
                else:
                    cols = {"temperature_c": "T", "storage_modulus": "Ep", "loss_modulus": "Epp"}
                    config = {"modulus_unit": "MPa",
                              "window": {"row_start": 0, "row_end": 12, "direction": "heating"}}
                    target = 90
                    def value(r):
                        return r["results"]["tan_delta_peak"]["temperature_c"]

                ck = {"file_id": fk, "columns": cols, "reversal_threshold_c": 5}
                cc = {**ck, "file_id": fc}
                trace_c = post(base+"/trace", {**cc, "temperature_unit": "C"}, 200)
                trace_k = post(base+"/trace", {**ck, "temperature_unit": "K"}, 200)
                assert trace_c["csv_line"] == trace_k["csv_line"]
                assert trace_c["row_index"] == trace_k["row_index"]
                assert all(math.isclose(x, y, abs_tol=1e-9) for x, y in zip(
                    trace_c["trace"]["temperature_c"], trace_k["trace"]["temperature_c"]))
                assert get(base+"/analyses") == []

                c = post(base+"/analyses", {**cc, **config, "temperature_unit": "C"})
                omitted = post(base+"/analyses", {**cc, **config})
                k = post(base+"/analyses", {**ck, **config, "temperature_unit": "K"})
                assert math.isclose(value(c), target, abs_tol=1e-9)
                assert math.isclose(value(k), target, abs_tol=1e-9)
                assert k["config"]["temperature_unit"] == "K"
                assert k["config"]["temperature_conversion"] == "K_to_C_subtract_273.15"
                if technique == "DMA":
                    assert c["results"]["tan_delta_peak"]["row_index"] == k["results"]["tan_delta_peak"]["row_index"] == 6
                for rec in (c, omitted, k):
                    address = f"/api/v2/thermal/workspace/analyses/{rec['analysis_id']}"
                    assert get(address) == rec
                    assert get(address+"/verify")["reproduced"] is True
                before = len(get(base+"/analyses"))
                for unit in ("F", "c", "kelvin", None, 42, [], {}):
                    post(base+"/trace", {**ck, "temperature_unit": unit}, 422)
                    post(base+"/analyses", {**ck, **config, "temperature_unit": unit}, 422)
                assert len(get(base+"/analyses")) == before
                assert client.get(f"/api/v2/files/{fk}/raw").content == raw(273.15)
                print(f"PASS {technique}: {target} C parity, line identity, raw bytes, pinned K config, verify, 14 invalid requests")

                if c["config"] == omitted["config"] and "temperature_unit" not in c["config"]:
                    gaps.append(f"{technique}: explicit C has no persisted declaration; indistinguishable from omitted")

                # Mirrors the existing frontend reanalyseFrom -> load -> saveBody:
                # neither the restored trace request nor child create sends unit.
                # This is an HTTP reproduction, not a browser execution.
                reopened = post(base+"/trace", ck, 200)
                delta = reopened["trace"]["temperature_c"][0] - trace_k["trace"]["temperature_c"][0]
                child = post(base+"/analyses", {**ck, **config, "parent_id": k["analysis_id"]})
                if math.isclose(delta, 273.15, abs_tol=1e-9) and math.isclose(value(child)-target, 273.15, abs_tol=1e-6):
                    assert get(f"/api/v2/thermal/workspace/analyses/{child['analysis_id']}/verify")["reproduced"] is True
                    assert get(f"/api/v2/thermal/workspace/analyses/{k['analysis_id']}") == k
                    gaps.append(f"{technique}: omitted unit on re-open/child changes temperature by +273.15 C; verify still true")
    for gap in gaps:
        print("GAP:", gap)
    print(f"Review: {len(gaps)} open findings; no browser or release acceptance")
    return int(bool(gaps))


if __name__ == "__main__":
    raise SystemExit(main())
