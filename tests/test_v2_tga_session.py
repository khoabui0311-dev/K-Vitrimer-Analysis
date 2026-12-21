"""Portable TGA sessions: raw bytes, explicit selection and fresh HTTP replay."""
import base64
import copy
import hashlib
import json
import unittest
from fractions import Fraction
from unittest.mock import patch

from fastapi.testclient import TestClient

from vitrifit2.api import app
from vitrifit2 import tga_workspace
from vitrifit2.tga_workspace import MAX_BYTES, MAX_SESSION_BYTES


class TGASessionTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.cfg = dict(encoding="windows-1252", delimiter=";", decimal_mark=",",
                        header_rows=1, temperature_unit="K", mass_unit="percent",
                        reference_mass_mg="10", gas_mode="column", gas="",
                        columns=dict(column_count=5, temperature=3, mass=4, gas=2))
        masses = [100, 100, 100, 100, 100, 99, 95, 70, 55, 52, 51]
        self.raw = ("temps;gaz;température;masse;note\r\n" + "".join(
            f"{i};azoté;{273+i*10},15;{m};ignoré\r\n"
            for i, m in enumerate(masses))).encode("cp1252")
        preview = self.send("preview")
        self.assertEqual(preview.status_code, 200, preview.text)
        self.token = preview.json()["source_token"]
        self.selection = dict(source_token=self.token, method="max_dtg_onset",
                              baseline=[0, 3], dtg_window=[4, 10],
                              relative_tolerance="0", bounds_policy="after_baseline_end_before_peak")

    def send(self, path, selection=None, raw=None, cfg=None):
        form = {"settings": json.dumps(self.cfg if cfg is None else cfg)}
        if selection is not None:
            form["selection"] = json.dumps(selection)
        return self.client.post("/api/tga/" + path,
                                files={"file": ("synthetic.txt", self.raw if raw is None else raw)},
                                data=form)

    def restore(self, bundle, path="restore", **form):
        raw = bundle if isinstance(bundle, bytes) else json.dumps(bundle).encode()
        return self.client.post("/api/tga/session/" + path, data=form,
                                files={"file": ("session.json", raw, "application/json")})

    def export(self, selection=None):
        response = self.send("session/export", self.selection if selection is None else selection)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_roundtrip_all_analysis_methods_and_legacy_policy(self):
        for fields in [
            dict(method="steps", windows=[[0, 4], [5, 10]]),
            dict(method="dtg", window=[4, 10], relative_tolerance="0"),
            dict(method="onset", baseline=[0, 3], loss=[5, 8],
                 bounds_policy="after_baseline_end_to_loss_end"),
            dict(method="onset", baseline=[0, 3], loss=[5, 8],
                 bounds_policy="legacy_baseline_start_to_loss_end"),
            dict(method="max_dtg_onset", baseline=[0, 3], dtg_window=[4, 10],
                 relative_tolerance="0", bounds_policy="after_baseline_end_before_peak"),
            dict(method="max_dtg_onset", baseline=[0, 3], dtg_window=[4, 10],
                 relative_tolerance="0", bounds_policy="baseline_start_before_peak"),
        ]:
            with self.subTest(fields=fields):
                selection = dict(source_token=self.token, **fields)
                live = self.send("analyze", selection)
                self.assertEqual(live.status_code, 200, live.text)
                bundle = self.export(selection)
                self.assertEqual(set(bundle), {"schema", "raw_sha256", "raw_base64", "settings", "selection",
                                               "definition_id", "algorithm_version", "input_sha256", "result_sha256"})
                self.assertEqual(bundle["schema"], "vitrifit-tga-session-v2")
                self.assertEqual(bundle["raw_sha256"], hashlib.sha256(self.raw).hexdigest())
                self.assertEqual(base64.b64decode(bundle["raw_base64"]), self.raw)
                self.assertEqual(bundle["settings"], self.cfg)
                self.assertEqual(bundle["selection"], selection)
                self.assertEqual(bundle["definition_id"], live.json()["result"]["definition_id"])
                self.assertEqual(bundle["algorithm_version"], live.json()["result"]["algorithm_version"])
                restored = self.restore(bundle)
                self.assertEqual(restored.status_code, 200, restored.text)
                self.assertEqual(restored.json(), live.json())
                self.assertEqual(self.export(restored.json()["selection"]), bundle)
                if fields["method"] == "max_dtg_onset":
                    self.assertEqual(Fraction(restored.json()["result"]["onset_temperature_c"]), 55)

    def legacy_bundle(self):
        bundle = self.export()
        bundle["schema"] = "vitrifit-tga-session-v1"
        del bundle["input_sha256"], bundle["result_sha256"]
        return bundle

    def test_valid_modified_windows_and_policy_are_refused_before_replay(self):
        cases = [
            (self.selection, {**self.selection, "baseline": [0, 4], "dtg_window": [5, 10]}),
            (self.selection, {**self.selection, "dtg_window": [5, 10]}),
            (self.selection, {**self.selection, "bounds_policy": "baseline_start_before_peak"}),
            (dict(source_token=self.token, method="steps", windows=[[0, 4], [5, 10]]),
             dict(source_token=self.token, method="steps", windows=[[0, 3], [4, 10]])),
        ]
        for original, changed in cases:
            with self.subTest(changed=changed):
                self.assertEqual(self.send("analyze", changed).status_code, 200)
                bundle = self.export(original)
                bundle["selection"] = changed
                with patch.object(tga_workspace, "analyze_source", side_effect=AssertionError("must refuse first")):
                    response = self.restore(bundle)
                self.assertEqual(response.status_code, 422, response.text)
                self.assertIn("input integrity mismatch", response.text)

    def test_changed_settings_with_fresh_source_token_still_refused(self):
        bundle = self.export()
        cfg = {**self.cfg, "reference_mass_mg": "11"}
        preview = self.send("preview", cfg=cfg).json()
        bundle["settings"] = cfg
        bundle["selection"]["source_token"] = preview["source_token"]
        response = self.restore(bundle)
        self.assertEqual(response.status_code, 422, response.text)
        self.assertIn("input integrity mismatch", response.text)

    def test_drift_with_unchanged_version_and_below_float_precision_is_refused(self):
        bundle = self.export()
        original = tga_workspace.tga_onset_at_max_dtg
        for delta in (Fraction(1), Fraction(1, 10**400)):
            with self.subTest(delta=str(delta)):
                def drift(*args, **kwargs):
                    result = original(*args, **kwargs)
                    result["onset_temperature_c"] += delta
                    return result
                with patch.object(tga_workspace, "tga_onset_at_max_dtg", side_effect=drift):
                    response = self.restore(bundle)
                self.assertEqual(response.status_code, 422, response.text)
                self.assertIn("exact-result integrity mismatch", response.text)

    def test_plot_projection_changes_do_not_invalidate_exact_replay(self):
        bundle = self.export()
        with patch.object(tga_workspace, "analysis_plot", return_value=([], ["Display unavailable"])):
            response = self.restore(bundle)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["plot"], [])
        self.assertEqual(response.json()["result"], self.send("analyze", self.selection).json()["result"])

    def test_canonical_json_order_whitespace_and_unicode_escaping(self):
        bundle = self.export()
        reordered = dict(reversed(list(bundle.items())))
        reordered["settings"] = dict(reversed(list(bundle["settings"].items())))
        reordered["selection"] = dict(reversed(list(bundle["selection"].items())))
        # Unicode gas labels are in the exact result; JSON formatting is not evidence.
        response = self.restore(json.dumps(reordered, ensure_ascii=False, indent=3).encode())
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.export(), bundle)

    def test_missing_malformed_or_modified_digests_cannot_fall_back_to_legacy(self):
        for key in ("input_sha256", "result_sha256"):
            for value in (None, "0" * 64, "bad", 123, True):
                with self.subTest(key=key, value=value):
                    bundle = self.export()
                    if value is None:
                        del bundle[key]
                    else:
                        bundle[key] = value
                    response = self.restore(bundle)
                    self.assertEqual(response.status_code, 422, response.text)
                    self.assertEqual(self.restore(bundle, "reanalyze-legacy",
                        confirmation="reanalyze-with-current-algorithm").status_code, 422)

    def test_legacy_restore_refuses_with_actionable_reanalysis_reason(self):
        response = self.restore(self.legacy_bundle())
        self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual(response.json()["detail"]["code"], "legacy_session_requires_reanalysis")
        self.assertIn("original result cannot be verified", response.text)
        self.assertIn("reanalyze-legacy", response.text)

    def test_legacy_reanalysis_requires_specific_confirmation(self):
        for form in ({}, {"confirmation": "true"}, {"confirmation": ""}, {"confirmation": "false"}):
            with self.subTest(form=form):
                self.assertEqual(self.restore(self.legacy_bundle(), "reanalyze-legacy", **form).status_code, 422)

    def test_explicit_legacy_reanalysis_preserves_source_and_marks_new_result(self):
        bundle = self.legacy_bundle()
        bundle["algorithm_version"] = "old-version"
        response = self.restore(bundle, "reanalyze-legacy", confirmation="reanalyze-with-current-algorithm")
        self.assertEqual(response.status_code, 200, response.text)
        recovered = response.json()
        self.assertFalse(recovered["replay_verified"])
        self.assertIn("cannot be verified", recovered["warning"])
        self.assertEqual(recovered["previous_algorithm_version"], "old-version")
        self.assertEqual(recovered["analysis"], self.send("analyze", self.selection).json())
        self.assertEqual(recovered["session"], self.export())
        self.assertEqual(base64.b64decode(recovered["session"]["raw_base64"]), self.raw)
        self.assertEqual(self.restore(recovered["session"]).json(), recovered["analysis"])

    def test_legacy_reanalysis_still_enforces_source_settings_and_selection(self):
        for field, value in (("raw_sha256", "0"*64),
                             ("settings", {**self.cfg, "reference_mass_mg": "11"}),
                             ("selection", {**self.selection, "baseline": [0, 100]})):
            with self.subTest(field=field):
                bundle = self.legacy_bundle()
                bundle[field] = value
                response = self.restore(bundle, "reanalyze-legacy", confirmation="reanalyze-with-current-algorithm")
                self.assertEqual(response.status_code, 422, response.text)

    def test_v2_cannot_use_legacy_route_even_with_confirmation(self):
        response = self.restore(self.export(), "reanalyze-legacy", confirmation="reanalyze-with-current-algorithm")
        self.assertEqual(response.status_code, 422, response.text)
        self.assertIn("Only undigested v1", response.text)

    def test_session_operations_do_not_open_or_write_a_library(self):
        with patch("vitrifit2.api.get_store", side_effect=AssertionError("session is stateless")):
            bundle = self.export()
            self.assertEqual(self.restore(bundle).status_code, 200)
            legacy = self.legacy_bundle()
            recovered = self.restore(legacy, "reanalyze-legacy", confirmation="reanalyze-with-current-algorithm")
            self.assertEqual(recovered.status_code, 200, recovered.text)
        self.assertEqual(base64.b64decode(bundle["raw_base64"]), self.raw)

    def test_refuses_stale_or_invalid_exports(self):
        for selection, raw, cfg in [
            (self.selection, self.raw + b"\r\n", self.cfg),
            (self.selection, self.raw, {**self.cfg, "reference_mass_mg": "11"}),
            ({**self.selection, "baseline": [0, 100]}, self.raw, self.cfg),
            ({**self.selection, "bounds_policy": ""}, self.raw, self.cfg),
        ]:
            with self.subTest(selection=selection):
                response = self.send("session/export", selection, raw, cfg)
                self.assertEqual(response.status_code, 422, response.text)

    def test_refuses_tampering_and_untrusted_result_fields(self):
        bundle = self.export()
        changes = [
            ("schema", "future-format"),
            ("definition_id", "future-definition"),
            ("algorithm_version", "future-version"),
            ("raw_sha256", "0" * 64),
            ("raw_base64", base64.b64encode(self.raw + b"\r\n").decode()),
            ("raw_base64", "!!!!"),
            ("raw_base64", "YR=="),  # noncanonical encoding of b"a"
            ("settings", {**self.cfg, "reference_mass_mg": "11"}),
            ("settings", {**self.cfg, "header_rows": True}),
            ("selection", {**self.selection, "source_token": "0"*64}),
            ("selection", {**self.selection, "dtg_window": [True, 10]}),
            ("selection", {**self.selection, "baseline": [0, 100]}),
            ("selection", {**self.selection, "bounds_policy": ""}),
            ("result", {"onset_temperature_c": "999"}),
        ]
        for key, value in changes:
            with self.subTest(key=key):
                invalid = copy.deepcopy(bundle)
                invalid[key] = value
                response = self.restore(invalid)
                self.assertEqual(response.status_code, 422, response.text)
        for bad in [b"{}", b"{", b"\xff", b"[]", b'{"schema":"x","schema":"y"}',
                    b"["*3000 + b"]"*3000]:
            self.assertEqual(self.restore(bad).status_code, 422)

    def test_refuses_oversized_raw_and_session(self):
        bundle = self.export()
        oversized = b"x" * (MAX_BYTES + 1)
        self.assertEqual(self.send("session/export", self.selection, oversized).status_code, 422)
        bundle["raw_base64"] = base64.b64encode(oversized).decode()
        bundle["raw_sha256"] = hashlib.sha256(oversized).hexdigest()
        self.assertEqual(self.restore(bundle).status_code, 422)
        self.assertEqual(self.restore(b" " * (MAX_SESSION_BYTES + 1)).status_code, 422)


if __name__ == "__main__":
    unittest.main()
