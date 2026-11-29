"""DESIGN acceptance probe against actual synthetic API records in an explicit checkout.

Run from the selected runtime checkout (integrated #26 or CX-13 review candidate):
    PYTHONPATH=. python /path/to/check_thermal_mapping.py
    PYTHONPATH=. python /path/to/check_thermal_mapping.py --declared-unit

No production adapter, persistent project data, network, migration or browser.
The API creates ordinary records in an isolated temporary store. The probe
checks the proposed projection of their result locators and config evidence.
"""
import argparse
import copy
import hashlib
import os
import tempfile
from unittest.mock import patch

from fastapi.testclient import TestClient
from vitrifit2.api import app
from vitrifit2.persistence import _json

from check_contract import CONFIG_PATHS, strict_json, validate

FIXTURES = strict_json("fixtures.json")["records"]
UNKNOWN = dict(status="unknown", value=None, unit=None, provenance="unknown", evidence_ref=None)


def locator(technique, result, availability):
    """Check selector against actual parsed-row-to-physical-line map, never line arithmetic."""
    rowmap = dict(zip(result["row_index"], result["csv_line"], strict=True))
    observed = None
    if availability != "available":
        lo, hi = result["window"]["row_start"], result["window"]["row_end"]
        mode = "analysis_window"
    elif technique == "dsc":
        mid = result["dsc_midpoint"]
        lo, hi = mid["crossing_between_rows"]
        observed = mid["midpoint_on_observed_row"]
        mode = "observed_row" if observed is not None else "bracket_interpolated"
    else:
        peak = result["tan_delta_peak"]
        lo = hi = observed = peak["row_index"]
        mode = "observed_row"
        assert rowmap[observed] == peak["csv_line"]
    lines = [rowmap[i] for i in range(lo, hi + 1)]
    return dict(kind="csv_data_rows", sheet=None, row_start=lo, row_end=hi, csv_line_first=lines[0],
                csv_line_last=lines[-1], csv_lines=lines, mode=mode, observed_row=observed)


def project_probe(technique, record, ids):
    """One intentionally non-production envelope, only for mapping acceptance."""
    result, config = record["results"], record["config"]
    digest = hashlib.sha256(_json(config).encode()).hexdigest()
    if technique == "dsc":
        mid = result.get("dsc_midpoint")
        availability = "not_applicable" if mid is None else "available" if mid["valid"] else "invalid"
        value = mid["midpoint_temperature_c"] if availability == "available" else None
        reason = None if availability == "available" else "midpoint_not_computed" if mid is None else "invalid_midpoint"
    else:
        peak = result["tan_delta_peak"]
        availability = "available" if peak["is_interior"] and peak["is_unique"] else "unavailable"
        value = peak["temperature_c"] if availability == "available" else None
        reason = None if availability == "available" else "peak_not_unique_interior"
    envelope = copy.deepcopy(FIXTURES[f"{technique}_a"])
    envelope.update(quantity_id=record["analysis_id"], sample_id=ids["sample_id"], specimen_id=ids["specimen_id"],
                    value=value, availability=availability, reason_code=reason,
                    review_state="unreviewed", review_evidence_id=None)
    for key, cond in envelope["conditions"].items():
        v = config
        for part in CONFIG_PATHS[technique].get(key, ("__missing__",)):
            v = v.get(part) if isinstance(v, dict) else None
        if v is None:
            envelope["conditions"][key] = UNKNOWN.copy()
        else:
            envelope["conditions"][key] = dict(status="recorded", value=v, unit=cond["unit"],
                                                 provenance="pinned_analysis_config", evidence_ref=digest)
    envelope["sources"][0].update(record_id=record["analysis_id"], parent_record_id=record["parent_id"],
                                  config_sha256=digest, raw_sha256=record["source_sha256"],
                                  file_id=record["file_id"], **ids, locator=locator(technique, result, availability))
    validate(envelope)
    return envelope


def run(declared_unit):
    with tempfile.TemporaryDirectory(prefix="m1-mapping-synthetic-") as temp:
        with patch.dict(os.environ, {"VITRIFIT2_DATA_DIR": temp}), TestClient(app) as client:
            def post(url, data):
                response = client.post(url, json=data)
                assert response.status_code == 201, (url, response.status_code, response.text)
                return response.json()

            p = post("/api/projects", {"name": "Synthetic"})["id"]
            sample = post(f"/api/projects/{p}/samples", {"name": "Synthetic"})["id"]
            specimen = post(f"/api/v2/samples/{sample}/specimens", {"label": "Synthetic"})["id"]
            count = 0
            for technique, method in (("dsc", "calorimetry"), ("dma", "temperature_ramp")):
                measurement = post(f"/api/v2/specimens/{specimen}/measurements",
                                   {"technique": technique.upper(), "method": method})["id"]
                ids = dict(sample_id=sample, specimen_id=specimen, measurement_id=measurement)
                base = f"/api/v2/measurements/{measurement}/thermal/workspace"
                for case in (("observed", "interpolated", "window1", "ambiguous") if technique == "dsc"
                             else ("observed", "tie")):
                    if technique == "dsc":
                        temperatures = list(range(20, 121))
                        center = 70.3 if case == "interpolated" else 70
                        y = [min(3, max(1, 2+(t-center)/10)) for t in temperatures]
                        if case == "ambiguous":
                            y[49:52] = [2.1, 1.9, 2.1]
                        lines = [f"{t},{q:.10f}" for t, q in zip(temperatures, y)]
                        lines.insert(50, "")  # blank physical line immediately before the observed crossing
                        raw = ("T,q\n" + "\n".join(lines)+"\n").encode()
                        config = dict(columns=dict(temperature_c="T",heat_flow="q"), heat_flow_unit="mW",
                                      scan_rate_c_min=None if case == "window1" else 10,
                                      window=dict(row_start=0,row_end=100,direction="heating"))
                        if case != "window1":
                            config["midpoint_windows"] = dict(pre=dict(row_start=0,row_end=30),
                                                              post=dict(row_start=70,row_end=100))
                    else:
                        raw = ("T,Ep,Epp\n" + "\n".join(
                            f"{t},100,{50 if case == 'tie' else 50-abs(t-90)}"
                            for t in range(60, 121, 5))+"\n").encode()
                        config = dict(columns=dict(temperature_c="T",storage_modulus="Ep",loss_modulus="Epp"),
                                      modulus_unit="MPa",window=dict(row_start=0,row_end=12,direction="heating"))
                    response = client.post(base+"/files",files={"file":("synthetic.csv",raw,"text/csv")})
                    assert response.status_code == 201, response.text
                    request = dict(file_id=response.json()["file_id"], reversal_threshold_c=5, **config)
                    if declared_unit and case != "window1":
                        request["temperature_unit"] = "C"
                    saved = post(base+"/analyses", request)
                    url = "/api/v2/thermal/workspace/analyses/"+saved["analysis_id"]
                    rec = client.get(url).json()
                    assert rec == saved
                    assert client.get(url+"/verify").json()["reproduced"] is True
                    e = project_probe(technique, rec, ids)
                    loc = e["sources"][0]["locator"]
                    assert e["conditions"]["input_temperature_unit"]["status"] == (
                        "recorded" if declared_unit and case != "window1" else "unknown")
                    assert e["conditions"]["temperature_conversion"]["status"] == e["conditions"]["input_temperature_unit"]["status"]
                    for name in ("heating_cycle", "frequency", "heating_rate", "deformation_mode", "strain_amplitude"):
                        if name in e["conditions"]:
                            assert e["conditions"][name] == UNKNOWN
                    if case == "observed":
                        assert e["availability"] == "available" and loc["mode"] == "observed_row"
                        if technique == "dsc":
                            assert loc["observed_row"] == 50 and loc["csv_lines"] == [51,53,54], loc
                        else:
                            assert loc["observed_row"] == 6 and loc["csv_lines"] == [8], loc
                    elif case == "interpolated":
                        assert e["availability"] == "available" and loc["mode"] == "bracket_interpolated"
                        assert loc["observed_row"] is None and loc["csv_lines"] == [53,54], loc
                    elif case == "window1":
                        assert e["availability"] == "not_applicable" and e["value"] is None
                        assert e["conditions"]["scan_rate"] == UNKNOWN
                    elif case == "ambiguous":
                        assert e["availability"] == "invalid" and e["value"] is None
                    else:
                        assert e["availability"] == "unavailable" and e["value"] is None
                    print(f"PASS {technique}/{case}: {e['availability']} / {loc['mode']}")
                    count += 1
            print(f"PASS {count} actual persisted synthetic API records; no browser or runtime adapter acceptance.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--declared-unit", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    run(args.declared_unit)
