"""Opt-in actual FastAPI regression for declared thermal input source choices.

All data are generated, in a temporary local store. No real data, network,
browser or pytest. Run from the repository root; assertions must be enabled.
"""
from __future__ import annotations

import math
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vitrifit2.api import app


def main():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    with tempfile.TemporaryDirectory(prefix="vitrifit-unit-binding-") as temp:
        with patch.dict(os.environ, {"VITRIFIT2_DATA_DIR": temp}), TestClient(app) as client:
            def post(path, data, expected=201):
                r = client.post(path, json=data)
                assert r.status_code == expected, (path, r.status_code, r.text)
                return r.json()

            def get(path):
                r = client.get(path)
                r.raise_for_status()
                return r.json()

            p = post("/api/projects", {"name": "Synthetic project"})["id"]
            s = post(f"/api/projects/{p}/samples", {"name": "Synthetic network"})["id"]
            spec = post(f"/api/v2/samples/{s}/specimens", {"label": "Synthetic specimen"})["id"]
            for technique, method in (("DSC", "calorimetry"), ("DMA", "temperature_ramp")):
                m = post(f"/api/v2/specimens/{spec}/measurements",
                         {"technique": technique, "method": method})["id"]
                base = f"/api/v2/measurements/{m}/thermal/workspace"

                def raw(offset):
                    if technique == "DSC":
                        return ("T,q\n" + "\n".join(
                            f"{t+offset:.8f},{1 if t < 60 else 3 if t > 80 else 1+(t-60)/10}"
                            for t in range(20, 121)) + "\n").encode()
                    return ("T,Ep,Epp\n" + "\n".join(
                        f"{t+offset:.8f},100,{50-abs(t-90)}" for t in range(60, 121, 5)) + "\n").encode()

                def upload(name, content):
                    r = client.post(base+"/files", files={"file": (name, content, "text/csv")})
                    assert r.status_code == 201, r.text
                    fid = r.json()["file_id"]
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
                    value = lambda r: r["results"]["dsc_midpoint"]["midpoint_temperature_c"]
                    padding = b"500,\n501,\n"
                    nonfinite = b"1e999,\n"
                    internal = b"50,\n"
                else:
                    cols = {"temperature_c": "T", "storage_modulus": "Ep", "loss_modulus": "Epp"}
                    config = {"modulus_unit": "MPa",
                              "window": {"row_start": 0, "row_end": 12, "direction": "heating"}}
                    target = 90
                    value = lambda r: r["results"]["tan_delta_peak"]["temperature_c"]
                    padding = b"500,100,\n501,100,\n"
                    nonfinite = b"1e999,100,\n"
                    internal = b"75,100,\n"

                def req(fid):
                    return {"file_id": fid, "columns": cols, "reversal_threshold_c": 5}
                cc, ck = req(fc), req(fk)
                tc = post(base+"/trace", {**cc, "temperature_unit": "C"}, 200)
                tk = post(base+"/trace", {**ck, "temperature_unit": "K"}, 200)
                legacy_trace = post(base+"/trace", cc, 200)
                assert tc["input_temperature_unit"] == "C" and tc["temperature_conversion"] == "identity_C"
                assert tk["input_temperature_unit"] == "K" and tk["temperature_conversion"] == "K_to_C_subtract_273.15"
                assert legacy_trace["input_temperature_unit"] is None and legacy_trace["temperature_conversion"] is None
                assert legacy_trace["trace"] == tc["trace"]
                assert tc["csv_line"] == tk["csv_line"] and tc["row_index"] == tk["row_index"]
                assert all(math.isclose(x, y, abs_tol=1e-9) for x, y in zip(
                    tc["trace"]["temperature_c"], tk["trace"]["temperature_c"]))
                assert get(base+"/analyses") == []

                old = post(base+"/analyses", {**cc, **config})
                c = post(base+"/analyses", {**cc, **config, "temperature_unit": "C"})
                k = post(base+"/analyses", {**ck, **config, "temperature_unit": "K"})
                assert "temperature_unit" not in old["config"] and "temperature_conversion" not in old["config"]
                assert c["config"]["temperature_unit"] == "C" and c["config"]["temperature_conversion"] == "identity_C"
                assert k["config"]["temperature_unit"] == "K"
                assert k["config"]["temperature_conversion"] == "K_to_C_subtract_273.15"
                assert c["results"] == old["results"]
                assert math.isclose(value(k), target, abs_tol=1e-9)
                assert math.isclose(value(c), target, abs_tol=1e-9)
                before = len(get(base+"/analyses"))
                for rec, body in ((c, cc), (k, ck)):
                    post(base+"/analyses", {**body, **config, "parent_id": rec["analysis_id"]}, 422)
                for unit in ("F", "c", None, 42, [], {}):
                    post(base+"/trace", {**ck, "temperature_unit": unit}, 422)
                    post(base+"/analyses", {**ck, **config, "temperature_unit": unit}, 422)
                assert len(get(base+"/analyses")) == before
                # Exact explicit K revision stays K; explicit correction is a new immutable record.
                child = post(base+"/analyses", {**ck, **config, "temperature_unit": "K", "parent_id": k["analysis_id"]})
                assert child["parent_id"] == k["analysis_id"] and child["results"] == k["results"]
                correction = post(base+"/analyses", {**ck, **config, "temperature_unit": "C", "parent_id": k["analysis_id"]})
                assert math.isclose(value(correction)-target, 273.15, abs_tol=1e-6)
                assert correction["config"]["temperature_unit"] == "C"

                # Explicit trailing exclusion is reflected in both trace and saved revision, not raw bytes.
                pad_raw = raw(273.15)+padding
                fp = upload("padding.csv", pad_raw)
                xp = {**req(fp), "temperature_unit": "K"}
                before = len(get(base+"/analyses"))
                post(base+"/trace", xp, 422)
                post(base+"/analyses", {**xp, **config}, 422)
                pad_trace = post(base+"/trace", {**xp, "trailing_empty": "exclude"}, 200)
                assert pad_trace["trace"] == tk["trace"]
                assert pad_trace["excluded_trailing_rows"]["count"] == 2
                pad = post(base+"/analyses", {**xp, **config, "trailing_empty": "exclude"})
                assert pad["config"]["excluded_trailing_rows"] == pad_trace["excluded_trailing_rows"]
                assert pad["results"] == k["results"]
                pad_child = post(base+"/analyses", {**xp, **config, "trailing_empty": "exclude",
                                                    "parent_id": pad["analysis_id"]})
                assert pad_child["config"] == pad["config"] and pad_child["results"] == pad["results"]
                assert client.get(f"/api/v2/files/{fp}/raw").content == pad_raw
                # An internal gap or a nonfinite value may NOT disappear as padding.
                original = raw(273.15)
                pos = original.index(b"\n")+1
                for name, malformed in (("internal.csv", original[:pos]+internal+original[pos:]),
                                        ("nonfinite.csv", original+nonfinite)):
                    bad = {**req(upload(name, malformed)), "temperature_unit": "K", "trailing_empty": "exclude"}
                    post(base+"/trace", bad, 422)
                    post(base+"/analyses", {**bad, **config}, 422)
                assert len(get(base+"/analyses")) == before+2

                for rec in (old, c, k, child, correction, pad, pad_child):
                    url = f"/api/v2/thermal/workspace/analyses/{rec['analysis_id']}"
                    assert get(url) == rec, "stored immutable record changed"
                    assert get(url+"/verify")["reproduced"] is True
                print(f"PASS {technique}: declared vs omitted, C/K parity, explicit parent revisions, exclusion, invalid requests, raw bytes, 7 immutable records")
    print("PASS: actual FastAPI source-binding regression; no browser acceptance claimed")


if __name__ == "__main__":
    main()
