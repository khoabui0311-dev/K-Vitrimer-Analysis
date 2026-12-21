"""CX-51 acceptance: mixed-workspace restore of the current preview runtime.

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
from vitrifit2.material_publication import WORKSPACE_SOURCE_PREFIX, list_material_sources, load_material_source
from vitrifit2.persistence import VitriFitStore
from vitrifit2.science import fit_saved_curve
from fastapi.testclient import TestClient
from vitrifit2.api import app, get_store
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
            dma = create_measurement(source, specimen, "DMA", "temperature_ramp")
            notes = source.save_sample_notes(sample, "Synthetic specimen notes", 0)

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

            # Current guided formats: preserve exact CP1252 bytes and a child analysis,
            # and the selected sheet of a native workbook rather than an alphabetic guess.
            dma_raw = ("\r\n\r\nInstrument;Équipement DMA – synthétique\r\n"
                       "Température °C;E prime MPa;E double prime MPa\r\n" +
                       "".join(f"{t};{1000-8*(t-20)},0;10,0\r\n"
                               for t in range(20, 121))).encode("cp1252")
            dma_file = attach_thermal_workspace_file(source, dma, "guided-dma.txt", dma_raw)
            self.assertEqual(dma_file["encodings"], ["windows-1252"])
            dma_layout = dict(kind=".csv", sheet=None, first_row=5, last_row=105,
                              delimiter=";", decimal_mark=",", encoding="windows-1252")
            dma_config = dict(columns=dict(temperature_c="1", storage_modulus="2", loss_modulus="3"),
                              reversal_threshold_c=5, modulus_unit="MPa", layout=dma_layout)
            first = create_thermal_workspace_analysis(
                source, dma, dma_file["file_id"], **dma_config, label="Guided DMA",
                window=dict(row_start=0, row_end=100, direction="heating"))
            child = create_thermal_workspace_analysis(
                source, dma, dma_file["file_id"], **dma_config, label="Guided DMA revision",
                parent_id=first["analysis_id"], window=dict(row_start=10, row_end=90, direction="heating"))
            self.assertEqual(first["results"]["storage_modulus_pa"][0], 1e9)
            self.assertEqual(child["results"]["csv_line"], list(range(15, 96)))
            self.assertEqual(child["parent_id"], first["analysis_id"])

            dsc_book = Workbook()
            dsc_book.active.title = "Metadata"
            dsc_book.active.append(["Synthetic"])
            heating = dsc_book.create_sheet("Heating")
            heating.append(["Temperature", "Heat flow"])
            heating.append(["°C", "mW"])
            for t in range(20, 121):
                heating.append([t, 1 if t < 60 else 3 if t > 80 else 1 + (t - 60) / 10])
            dsc_book.create_sheet("Cooling").append(["unselected"])
            dsc_buf = io.BytesIO()
            dsc_book.save(dsc_buf)
            dsc_book.close()
            dsc_raw = dsc_buf.getvalue()
            dsc_file = attach_thermal_workspace_file(source, dsc, "guided-dsc.xlsx", dsc_raw)
            self.assertEqual(dsc_file["sheets"], ["Metadata", "Heating", "Cooling"])
            dsc_layout = dict(kind=".xlsx", sheet="Heating", first_row=3, last_row=103,
                              delimiter=",", decimal_mark=".")
            guided_dsc = create_thermal_workspace_analysis(
                source, dsc, dsc_file["file_id"], columns=dict(temperature_c="1", heat_flow="2"),
                reversal_threshold_c=5, heat_flow_unit="mW", scan_rate_c_min=10, layout=dsc_layout,
                window=dict(row_start=0, row_end=100, direction="heating"),
                midpoint_windows=dict(pre=dict(row_start=0, row_end=30),
                                      post=dict(row_start=70, row_end=100)))
            self.assertAlmostEqual(guided_dsc["results"]["dsc_midpoint"]["midpoint_temperature_c"],70)
            self.assertEqual(guided_dsc["results"]["csv_line"], list(range(3,104)))
            for saved in (first, child, guided_dsc):
                self.assertTrue(verify_thermal_workspace_analysis(source,saved["analysis_id"])["reproduced"])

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

            # Legacy matrix catalog remains unchanged. Bare guided IDs cannot
            # be reinterpreted as legacy IDs; the composer uses tagged references.
            self.assertEqual([r["analysis_id"] for r in list_material_sources(source)], [legacy_id])
            for unavailable in (thermal, first, child, guided_dsc):
                with self.assertRaises(KeyError):
                    load_material_source(source, unavailable["analysis_id"])

            guided_catalog = list_material_sources(source, include_workspace=True)
            guided_ids = [WORKSPACE_SOURCE_PREFIX + v["analysis_id"] for v in (thermal, first, child, guided_dsc)]
            self.assertEqual({r["analysis_id"] for r in guided_catalog}, {legacy_id, *guided_ids})
            guided_design = {"columns": 2, "panels": [
                {"kind": "dma_storage", "measurement_analysis_ids": [guided_ids[2]]},
                {"kind": "dsc_heat_flow", "measurement_analysis_ids": [guided_ids[3]]}],
                "style": {"pub_relfont_family": "DejaVu Sans"}}
            guided_png, _, guided_frozen, guided_provenance = render_composition(source, guided_design)
            guided_figure = source.save_figure_composition("Pinned guided windows", guided_frozen, guided_provenance)
            self.assertEqual(guided_provenance["panels"][0]["sources"][0]["physical_rows"], list(range(15,96)))
            self.assertEqual(guided_provenance["panels"][0]["sources"][0]["parent_id"], first["analysis_id"])
            self.assertEqual(guided_provenance["panels"][1]["sources"][0]["config"]["layout"]["sheet"], "Heating")

            # Real saved relaxation fits, comparison, notes and publication layout.
            times = np.geomspace(.02, 200, 80)
            experiment = source.import_experiment(sample, "relax.csv", b"synthetic relaxation\n", [
                {"source_curve_id": str(t), "temperature_c": t, "time_s": times.tolist(),
                 "modulus_mpa": np.exp(-times/tau).tolist()}
                for t, tau in ((100,30),(120,15))])
            curve_id, second_curve = experiment["curve_ids"]
            fit_id = fit_saved_curve(source, curve_id, "Maxwell")["run_id"]
            second_fit = fit_saved_curve(source, second_curve, "Maxwell")["run_id"]
            comparison_id = source.save_comparison("Synthetic overlay", "curves", [fit_id, second_fit])
            preset = source.save_figure_preset("Synthetic style", {"pub_relfont_family": "DejaVu Sans"})
            template = source.save_figure_template("Synthetic layout", {"columns": 2, "panels": [
                {"kind": "dsc_heat_flow"}, {"kind": "relaxation"}],
                "style": {"pub_relfont_family": "DejaVu Sans"}})
            design = {"columns": 2, "panels": [
                {"kind": "dsc_heat_flow", "measurement_analysis_ids": [legacy_id]},
                {"kind": "relaxation", "run_ids": [fit_id, second_fit]}],
                "style": {"pub_relfont_family": "DejaVu Sans"}}
            png, _, frozen, provenance = render_composition(source, design)
            saved_figure = source.save_figure_composition("Pinned DSC and relaxation", frozen, provenance)
            self.assertEqual(provenance["measurement_analysis_ids"], [legacy_id])
            self.assertEqual(set(provenance["run_ids"]), {fit_id,second_fit})
            revision = source.apply_region(curve_id, "keep", 1, 100)
            fit = source.get_analysis(fit_id)
            self.assertFalse(fit["is_current"])
            saved_figure = source.get_figure_composition(saved_figure["id"])
            self.assertEqual(saved_figure["stale_run_ids"], [fit_id])
            # Export and verify via the real local API, not only store methods.
            old_overrides = app.dependency_overrides.copy()
            app.dependency_overrides[get_store] = lambda: source
            try:
                with TestClient(app) as client:
                    response = client.get("/api/backup")
                    self.assertEqual(response.status_code, 200)
                    backup = response.content
                    verify_response = client.post("/api/v2/backup/verify", files={"file":(
                        "backup.zip", backup, "application/zip")})
                    self.assertEqual(verify_response.status_code, 200, verify_response.text)
                    self.assertEqual(verify_response.json()["status"], "verified")
            finally:
                app.dependency_overrides.clear()
                app.dependency_overrides.update(old_overrides)
            verification = verify_backup_bytes(backup)
            self.assertEqual(verification["status"], "verified")
            self.assertEqual(verification["raw_blob_count"], 5)  # deduped legacy/workspace DSC
            # A corrupted archive must fail verification before any extraction.
            tampered_archive = io.BytesIO()
            with ZipFile(io.BytesIO(backup)) as original, ZipFile(tampered_archive, "w") as corrupted:
                bad_name = "raw_blobs/" + hashlib.sha256(dma_raw).hexdigest()
                for name in original.namelist():
                    corrupted.writestr(name, b"tampered" if name == bad_name else original.read(name))
            with self.assertRaisesRegex(ValueError, "Corrupt raw blob"):
                verify_backup_bytes(tampered_archive.getvalue())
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
            self.assertEqual(get_measurement_file(restored, dma_file["file_id"]), dma_raw)
            self.assertEqual(get_measurement_file(restored, dsc_file["file_id"]), dsc_raw)
            for saved in (first, child, guided_dsc):
                self.assertEqual(get_thermal_workspace_analysis(restored,saved["analysis_id"]), saved)
                self.assertTrue(verify_thermal_workspace_analysis(restored,saved["analysis_id"])["reproduced"])
            self.assertEqual(restored.get_sample_notes(sample), notes)
            self.assertEqual(restored.get_comparison(comparison_id), source.get_comparison(comparison_id))
            self.assertEqual(restored.get_figure_preset(preset), source.get_figure_preset(preset))
            self.assertEqual(restored.get_figure_template(template["id"]), template)
            self.assertEqual(restored.get_original_file(experiment["experiment_id"]), b"synthetic relaxation\n")
            self.assertEqual(get_thermal_analysis(restored, legacy_id), legacy)
            self.assertEqual(get_thermal_workspace_analysis(restored, thermal["analysis_id"]), thermal)
            self.assertTrue(verify_thermal_workspace_analysis(restored, thermal["analysis_id"])["reproduced"])
            self.assertEqual(get_actuation_report(restored, report["id"]), report)
            self.assertEqual(get_stability_series(restored, stability["id"]), stability)
            self.assertEqual(restored.get_analysis(fit_id), fit)
            self.assertEqual(restored.get_curve_revision(curve_id, revision), source.get_curve_revision(curve_id, revision))
            self.assertEqual(restored.get_figure_composition(saved_figure["id"]), saved_figure)
            self.assertEqual(restored.get_figure_composition(guided_figure["id"]), guided_figure)
            again_png, _, _, again_provenance = render_composition(restored, guided_figure["design"])
            self.assertEqual(again_provenance, guided_provenance)
            with Image.open(io.BytesIO(guided_png)) as a, Image.open(io.BytesIO(again_png)) as b:
                np.testing.assert_array_equal(np.asarray(a), np.asarray(b))
            restored_png, _, _, restored_provenance = render_composition(restored, saved_figure["design"])
            self.assertEqual(restored_provenance, provenance)
            with Image.open(io.BytesIO(png)) as a, Image.open(io.BytesIO(restored_png)) as b:
                np.testing.assert_array_equal(np.asarray(a), np.asarray(b))
            app.dependency_overrides[get_store] = lambda: restored
            try:
                with TestClient(app) as client:
                    saved_export = client.get("/api/figure-compositions/"+saved_figure["id"]+"/export?fmt=png")
                    self.assertEqual(saved_export.status_code, 200, saved_export.text[:200])
                    with Image.open(io.BytesIO(png)) as a, Image.open(io.BytesIO(saved_export.content)) as b:
                        np.testing.assert_array_equal(np.asarray(a), np.asarray(b))
                    guided_export = client.get("/api/figure-compositions/"+guided_figure["id"]+"/export?fmt=png")
                    self.assertEqual(guided_export.status_code, 200)
                    with Image.open(io.BytesIO(guided_png)) as a, Image.open(io.BytesIO(guided_export.content)) as b:
                        np.testing.assert_array_equal(np.asarray(a), np.asarray(b))
            finally:
                app.dependency_overrides.clear()
                app.dependency_overrides.update(old_overrides)
            with restored._db() as db:
                self.assertEqual(list(db.execute("PRAGMA foreign_key_check")), [])
                self.assertEqual({r[0] for r in db.execute(
                    "SELECT analysis_id FROM figure_composition_thermal_windows WHERE figure_id=?",
                    (guided_figure["id"],))}, {child["analysis_id"], guided_dsc["analysis_id"]})
                self.assertEqual(db.execute("SELECT count(*) FROM figure_composition_measurements").fetchone()[0], 1)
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
            # The separately guided DMA source can fail without affecting DSC/actuation.
            (restored.blobs / hashlib.sha256(dma_raw).hexdigest()).write_bytes(b"tampered")
            for saved in (first, child):
                with self.assertRaises(IOError):
                    get_thermal_workspace_analysis(restored, saved["analysis_id"])
            self.assertEqual(get_thermal_workspace_analysis(restored,guided_dsc["analysis_id"]),guided_dsc)
            with self.assertRaises(IOError):
                render_composition(restored, guided_figure["design"])
            # Original source is untouched by restoring/corrupting the independent copy.
            self.assertEqual(get_measurement_file(source,dma_file["file_id"]), dma_raw)
            self.assertEqual(verify_backup_bytes(source.export_backup_bytes())["status"],"verified")


if __name__ == "__main__":
    unittest.main()
