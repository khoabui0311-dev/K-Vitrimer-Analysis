"""Actual API tests, synthetic stress-relaxation data only."""
from copy import deepcopy
import csv
import hashlib
from io import StringIO
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vitrifit2.api import app, get_store
from vitrifit2.comparison_export import COLUMNS
from vitrifit2.comparison_points import POINT_COLUMNS
from vitrifit2.persistence import VitriFitStore
from vitrifit2.science import fit_saved_curve


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    with tempfile.TemporaryDirectory(prefix="comparison-points-synthetic-") as tmp:
        store = VitriFitStore(Path(tmp) / "workspace")
        project = store.create_project("=synthetic project")
        times = np.geomspace(.02, 500, 100)
        runs, curves, raw_sources = [], [], []
        for i, amplitude in enumerate((5., 50.)):
            sample = store.create_sample(project, f"@synthetic sample {i}")
            moduli = amplitude * np.exp(-times/80)
            # Negative measurement is a genuine excluded observation; it
            # must not be spreadsheet-escaped or converted into a blank.
            moduli[0] = -0.05
            raw = ("time_s,modulus_mpa\n" + "".join(f"{t},{g}\n" for t, g in zip(times, moduli))).encode()
            imported = store.import_experiment(sample, f"+synthetic{i}.csv", raw, [
                {"source_curve_id": "=curve", "temperature_c": 100,
                 "time_s": times.tolist(), "modulus_mpa": moduli.tolist()}])
            curve = imported["curve_ids"][0]
            store.apply_region(curve, "keep", float(times[4+i]), float(times[-1]))
            store.apply_region(curve, "exclude", float(times[30+i]), float(times[40+i]))
            runs.append(fit_saved_curve(store, curve, "Maxwell")["run_id"])
            curves.append(curve)
            raw_sources.append((imported["experiment_id"], raw))
        records = [store.get_analysis(r) for r in runs]
        original = [store.get_curve_revision(c, r["revision_id"]) for c, r in zip(curves, records)]
        with patch.dict(app.dependency_overrides, {get_store: lambda: store}), TestClient(app) as client:
            def save(ids, mode="curves", settings=None):
                result = client.post("/api/comparisons", json={
                    "run_ids": ids, "mode": mode, "name": "  -synthetic name",
                    "settings": settings or {}})
                assert result.status_code == 201, result.text
                return result.json()["id"]

            def export(key, expected=200):
                response = client.get(f"/api/comparisons/{key}/points.csv")
                assert response.status_code == expected, response.text[:1000]
                if expected != 200:
                    assert "text/csv" not in response.headers["content-type"]
                    assert "content-disposition" not in response.headers
                    return response.json()["detail"]
                assert response.content.startswith(b"\xef\xbb\xbf")
                assert response.headers["cache-control"] == "no-store"
                assert "vitrifit-comparison-points.csv" in response.headers["content-disposition"]
                reader = csv.DictReader(StringIO(response.content.decode("utf-8-sig")))
                assert tuple(reader.fieldnames) == POINT_COLUMNS
                return list(reader)

            primary = save(runs, settings={"curve_display": "absolute_mpa"})
            rows = export(primary)
            assert len(rows) == 200
            comparison = client.post("/api/compare", json={"run_ids": runs, "mode": "curves"})
            assert comparison.status_code == 200, comparison.text
            for i, (record, snapshot, raw_source, overlay) in enumerate(zip(
                records, original, raw_sources, comparison.json()["curves"]
            )):
                group = rows[i*100:(i+1)*100]
                assert [int(row["original_row_index"]) for row in group] == list(range(100))
                assert all(row["run_id"] == runs[i] and int(row["series_ordinal"]) == i+1 for row in group)
                assert all(row["revision_id"] == record["revision_id"] for row in group)
                assert all(row["experiment_id"] == raw_source[0] for row in group)
                assert all(row["source_sha256"] == hashlib.sha256(raw_source[1]).hexdigest() for row in group)
                assert all(row["is_current"] == "True" and row["temperature_c"] == "100.0" for row in group)
                assert [float(row["time_s"]) for row in group] == snapshot["time_s"]
                assert [float(row["observed_modulus_mpa"]) for row in group] == snapshot["modulus_mpa"]
                assert [row["included"] == "True" for row in group] == snapshot["mask"]
                first = snapshot["mask"].index(True)
                t0, g0 = snapshot["time_s"][first], snapshot["modulus_mpa"][first]
                assert all(float(row["reference_time_s"]) == t0 and float(row["reference_modulus_mpa"]) == g0 for row in group)
                np.testing.assert_allclose([float(row["normalized_modulus"]) for row in group],
                                           np.asarray(snapshot["modulus_mpa"])/g0, rtol=1e-14)
                retained = [row for row in group if row["included"] == "True"]
                excluded = [row for row in group if row["included"] == "False"]
                assert all(row["fit_absolute_status"] == "available" for row in group)
                assert all(row["fit_normalized_prediction"] == row["fit_absolute_prediction_mpa"] == "" for row in excluded)
                assert [float(row["fit_normalized_prediction"]) for row in retained] == record["results"]["fit_normalized_prediction"]
                np.testing.assert_allclose([float(row["fit_absolute_prediction_mpa"]) for row in retained],
                                           np.asarray(record["results"]["fit_normalized_prediction"])*g0, rtol=1e-14)
                assert [float(row["fit_absolute_prediction_mpa"]) for row in retained] == overlay["fit_absolute_prediction_mpa"]
                assert [float(row["normalized_modulus"]) for row in retained] == overlay["normalized_modulus"]
                assert group[0]["observed_modulus_mpa"] == "-0.05"
                assert group[0]["project_name"] == "'=synthetic project"
                assert group[0]["sample_name"] == f"'@synthetic sample {i}"
                assert group[0]["original_filename"] == f"'+synthetic{i}.csv"
                assert group[0]["source_curve_id"] == "'=curve"
                assert group[0]["comparison_name"] == "'  -synthetic name"

            summary = client.get(f"/api/comparisons/{primary}/export.csv")
            assert summary.status_code == 200
            reader = csv.DictReader(StringIO(summary.content.decode("utf-8-sig")))
            assert tuple(reader.fieldnames) == COLUMNS and len(list(reader)) == 2

            # Repeated run IDs/order are faithfully represented; no deduplication.
            duplicate = export(save([runs[1], runs[0], runs[1]]))
            assert [duplicate[i]["run_id"] for i in (0, 100, 200)] == [runs[1], runs[0], runs[1]]
            assert [duplicate[i]["series_ordinal"] for i in (0, 100, 200)] == ["1", "2", "3"]

            # Legacy/mismatched fit vectors must not be joined to raw points.
            for expected, mutate in [
                ("missing_reference_pin", lambda res: res.pop("reference_modulus_mpa")),
                ("fit_time_mismatch", lambda res: res["fit_time_s"].__setitem__(3, (res["fit_time_s"][3]+res["fit_time_s"][4])/2)),
                ("normalized_observation_mismatch", lambda res: res["fit_normalized_observed"].__setitem__(3, 123.)),
            ]:
                record = records[0]
                res = deepcopy(record["results"])
                mutate(res)
                legacy = store.save_analysis(curves[0], record["model"], record["tau_definition"],
                                             record["config"], res, revision_id=record["revision_id"])
                result = export(save([legacy, runs[1]]))
                assert len(result) == 200
                assert all(row["fit_absolute_status"] == expected and
                           row["fit_normalized_prediction"] == row["fit_absolute_prediction_mpa"] == ""
                           for row in result[:100])
                assert [float(row["observed_modulus_mpa"]) for row in result[:100]] == original[0]["modulus_mpa"]

            store.apply_region(curves[0], "keep", float(times[12]), float(times[-1]))
            retired = export(primary)
            assert all(row["is_current"] == "False" for row in retired[:100])
            assert retired[100:] == rows[100:]
            assert [{**row, "is_current": "True"} for row in retired[:100]] == rows[:100]
            # Reopen from disk, not a cached current curve.
            store = VitriFitStore(store.root)
            assert export(primary) == retired
            assert [store.get_analysis(r)["results"] for r in runs] == [r["results"] for r in records]
            assert [store.get_original_file(e) for e, _ in raw_sources] == [raw for _, raw in raw_sources]

            assert "only for saved curve" in export(save(runs, "kinetics"), 422)
            export("missing", 404)
            with patch("vitrifit2.comparison_points.MAX_EXPORT_ROWS", 199):
                assert "199 rows" in export(primary, 422)

            # Refuse the complete CSV when the second source is corrupt/missing.
            exp, original_bytes = raw_sources[1]
            blob = store.blobs / hashlib.sha256(original_bytes).hexdigest()
            try:
                blob.write_bytes(b"synthetic corrupted bytes")
                assert "integrity verification" in export(primary, 422)
                blob.unlink()
                assert "integrity verification" in export(primary, 422)
            finally:
                blob.write_bytes(original_bytes)
            assert export(primary) == retired
        print("PASS: 200 exact rows, units/trim/fit alignment, formula safety, pinned stale export/reopen, duplicate order, 3 fit refusals, old summary, wrong mode/missing/row limit/corrupt source safeguards")


if __name__ == "__main__":
    main()
