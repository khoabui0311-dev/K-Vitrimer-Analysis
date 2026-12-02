"""Portable TGA sessions: raw bytes, explicit selection and fresh HTTP replay."""
import base64
import copy
import hashlib
import json
import unittest
from fractions import Fraction

from fastapi.testclient import TestClient

from vitrifit2.api import app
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

    def restore(self, bundle):
        raw = bundle if isinstance(bundle, bytes) else json.dumps(bundle).encode()
        return self.client.post("/api/tga/session/restore",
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
                                               "definition_id", "algorithm_version"})
                self.assertEqual(bundle["raw_sha256"], hashlib.sha256(self.raw).hexdigest())
                self.assertEqual(base64.b64decode(bundle["raw_base64"]), self.raw)
                self.assertEqual(bundle["settings"], self.cfg)
                self.assertEqual(bundle["selection"], selection)
                self.assertEqual(bundle["definition_id"], live.json()["result"]["definition_id"])
                self.assertEqual(bundle["algorithm_version"], live.json()["result"]["algorithm_version"])
                restored = self.restore(bundle)
                self.assertEqual(restored.status_code, 200, restored.text)
                self.assertEqual(restored.json(), live.json())
                if fields["method"] == "max_dtg_onset":
                    self.assertEqual(Fraction(restored.json()["result"]["onset_temperature_c"]), 55)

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
