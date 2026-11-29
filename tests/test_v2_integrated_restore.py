"""Acceptance regression for the combined thermal, actuation and publication tree.

Uses synthetic acquisitions only. Restore into a new temporary workspace;
never overwrite an existing user's workspace or infer measurement order.
"""
import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from openpyxl import Workbook
from PIL import Image

from vitrifit2.actuation import (
    actuation_trace, attach_actuation_source, build_actuation_report,
    get_actuation_report, save_actuation_report,
)
from vitrifit2.actuation_stability import (
    build_stability_series, get_stability_series, save_stability_series,
)
from vitrifit2.backup_verify import verify_backup_bytes
from vitrifit2.figure_composer import render_composition
from vitrifit2.material_publication import list_material_sources, load_material_source
from vitrifit2.persistence import VitriFitStore
from vitrifit2.sample_profile import create_measurement, create_specimen, get_measurement_file
from vitrifit2.thermal_workflow import (
    attach_thermal_workspace_file, create_thermal_workspace_analysis,
    get_thermal_analysis, get_thermal_workspace_analysis, import_thermal_csv,
    verify_thermal_workspace_analysis,
)


class IntegratedRestoreTest(unittest.TestCase):
    def test_mixed_workspace_restore_preserves_pins_and_refusals(self):
        with tempfile.TemporaryDirectory(prefix="vitrifit-mixed-restore-") as tmp:
            root = Path(tmp)
            source = VitriFitStore(root / "source")
            project = source.create_project("Synthetic acceptance")
            sample = source.create_sample(project, "Synthetic network")
            specimen = create_specimen(source, sample, "One physical film")
            dsc = create_measurement(source, specimen, "DSC", "calorimetry")
            act = create_measurement(source, specimen, "DMA", "other", {"mode": "tension"})

            # One DSC acquisition, two explicitly distinct analysis definitions.
            raw = ("T,q\n" + "\n".join(
                f"{t},{1 if t < 60 else 3 if t > 80 else 1+(t-60)/10}"
                for t in range(20, 121)) + "\n").encode()
            columns = {"temperature_c": "T", "heat_flow": "q"}
            legacy_id = import_thermal_csv(
                source, dsc, "legacy.csv", raw, method="calorimetry",
                columns=columns, heat_flow_unit="mW", heating_rate_c_min=10)
            legacy = get_thermal_analysis(source, legacy_id)
            attached = attach_thermal_workspace_file(source, dsc, "workspace.csv", raw)
            thermal = create_thermal_workspace_analysis(
                source, dsc, attached["file_id"], columns=columns,
                reversal_threshold_c=5, heat_flow_unit="mW", scan_rate_c_min=10,
                window={"row_start": 0, "row_end": 100, "direction": "heating"},
                midpoint_windows={"pre": {"row_start": 0, "row_end": 30},
                                  "post": {"row_start": 70, "row_end": 100}})
            self.assertAlmostEqual(thermal["results"]["dsc_midpoint"]["midpoint_temperature_c"], 70.0)
            self.assertEqual(legacy["source_sha256"], thermal["source_sha256"])
            self.assertEqual(get_thermal_analysis(source, legacy_id), legacy)
            self.assertTrue(verify_thermal_workspace_analysis(source, thermal["analysis_id"])["reproduced"])

            # Two reviewed workbook sheets, deliberately not alphabetical.
            book = Workbook()
            book.remove(book.active)
            names = ["z_first", "a_second"]
            for i, name in enumerate(names):
                sheet = book.create_sheet(name)
                sheet.append(["Time", "Temperature", "Length"])
                for j, (temp, length) in enumerate([(25, 20), (100, 16 + 2*i), (25, 20)]):
                    sheet.append([3*i+j, temp, length])
            buf = io.BytesIO()
            book.save(buf)
            book.close()
            workbook = buf.getvalue()
            file_id = attach_actuation_source(source, act, "cycles.xlsx", workbook)["file_id"]
            mapping = dict(sheet=None, delimiter=",", decimal=".", first_row=2,
                           last_row=4, time_column=1, temperature_column=2,
                           length_column=3, time_unit="s", temperature_unit="C",
                           length_unit="mm", sheet_ranges=[
                               {"sheet": name, "first_row": 2, "last_row": 4}
                               for name in names])
            trace = actuation_trace(source, file_id, **mapping)
            cycles = [dict(number=100+i, start=3*i+1, hot=3*i+2, end=3*i+3,
                           included=True, reason="", cumulative_hold_h=None)
                      for i in range(2)]
            report_draft = dict(file_id=file_id, mapping=mapping,
                                expected_trace_digest=trace["trace_digest"],
                                series_kind="continuous_cycles", cycles=cycles)
            preview = build_actuation_report(source, **report_draft)
            report = save_actuation_report(
                source, name="Synthetic actuation", confirmed=True,
                warnings_acknowledged=True, expected_preview_digest=preview["preview_digest"],
                **report_draft)
            entries = [dict(report_id=report["id"], cycle_number=100+i,
                            hold_value=10*i, included=True, reason="")
                       for i in range(2)]
            stability_draft = dict(entries=entries, exposure_kind="incremental", exposure_unit="min")
            preview = build_stability_series(source, **stability_draft)
            stability = save_stability_series(
                source, name="Synthetic stability", confirmed=True,
                warnings_acknowledged=True, expected_preview_digest=preview["preview_digest"],
                **stability_draft)
            self.assertAlmostEqual(stability["entries"][1]["retention_pct"], 50.0)

            # Existing Publication catalog must not silently reinterpret a new workspace ID.
            self.assertEqual([r["analysis_id"] for r in list_material_sources(source)], [legacy_id])
            with self.assertRaises(KeyError):
                load_material_source(source, thermal["analysis_id"])
            design = {"columns": 1, "panels": [
                {"kind": "dsc_heat_flow", "measurement_analysis_ids": [legacy_id]}],
                "style": {"pub_relfont_family": "DejaVu Sans"}}
            png, _, frozen, provenance = render_composition(source, design)
            saved_figure = source.save_figure_composition("Pinned DSC", frozen, provenance)
            self.assertEqual(provenance["measurement_analysis_ids"], [legacy_id])

            # Old relaxation data and its pinned fit state coexist with specimen data.
            experiment = source.import_experiment(sample, "relax.csv", b"synthetic relaxation\n", [
                {"source_curve_id": "100C", "temperature_c": 100,
                 "time_s": [.01, 1, 2, 3, 4, 5], "modulus_mpa": [1, .8, .6, .4, .3, .2]}])
            curve_id = experiment["curve_ids"][0]
            fit_id = source.save_analysis(curve_id, "KWW", "KWW_tau", {}, {"tau_s": 30})
            revision = source.apply_region(curve_id, "keep", 1, 4)
            fit = source.get_analysis(fit_id)
            self.assertFalse(fit["is_current"])

            backup = source.export_backup_bytes()
            verification = verify_backup_bytes(backup)
            self.assertEqual(verification["status"], "verified")
            self.assertEqual(verification["raw_blob_count"], 3)  # shared DSC bytes deduplicated
            destination = root / "restored"
            destination.mkdir()
            with ZipFile(io.BytesIO(backup)) as archive:
                # The verifier just checked every entry name and content hash.
                for name in archive.namelist():
                    path = destination / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(archive.read(name))
            restored = VitriFitStore(destination)
            self.assertEqual(get_measurement_file(restored, attached["file_id"]), raw)
            self.assertEqual(get_measurement_file(restored, file_id), workbook)
            self.assertEqual(get_thermal_analysis(restored, legacy_id), legacy)
            self.assertEqual(get_thermal_workspace_analysis(restored, thermal["analysis_id"]), thermal)
            self.assertTrue(verify_thermal_workspace_analysis(restored, thermal["analysis_id"])["reproduced"])
            self.assertEqual(get_actuation_report(restored, report["id"]), report)
            self.assertEqual(get_stability_series(restored, stability["id"]), stability)
            self.assertEqual(restored.get_analysis(fit_id), fit)
            self.assertEqual(restored.get_curve_revision(curve_id, revision), source.get_curve_revision(curve_id, revision))
            self.assertEqual(restored.get_figure_composition(saved_figure["id"]), saved_figure)
            restored_png, _, _, restored_provenance = render_composition(restored, saved_figure["design"])
            self.assertEqual(restored_provenance, provenance)
            with Image.open(io.BytesIO(png)) as a, Image.open(io.BytesIO(restored_png)) as b:
                np.testing.assert_array_equal(np.asarray(a), np.asarray(b))
            with restored._db() as db:
                self.assertEqual(list(db.execute("PRAGMA foreign_key_check")), [])
            self.assertEqual(verify_backup_bytes(restored.export_backup_bytes())["status"], "verified")

            # Corrupt only a synthetic restored raw blob; all dependent reads must fail closed.
            (restored.blobs / hashlib.sha256(raw).hexdigest()).write_bytes(b"tampered")
            with self.assertRaises(IOError):
                get_thermal_workspace_analysis(restored, thermal["analysis_id"])
            with self.assertRaises(IOError):
                get_thermal_analysis(restored, legacy_id)
            with self.assertRaises(IOError):
                render_composition(restored, saved_figure["design"])
            with self.assertRaises(IOError):
                restored.export_backup_bytes()
            # Independent actuation records remain accessible.
            self.assertEqual(get_stability_series(restored, stability["id"]), stability)


if __name__ == "__main__":
    unittest.main()
