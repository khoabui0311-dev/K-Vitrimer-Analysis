"""Reviewed workbook order, not workbook tab-label or time-reset inference."""
import io
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook
from vitrifit2.actuation import (
    attach_actuation_source, actuation_trace, build_actuation_report, save_actuation_report,
)
from vitrifit2.actuation_stability import (
    build_stability_series, save_stability_series, get_stability_series,
)
from vitrifit2.persistence import VitriFitStore
from vitrifit2.sample_profile import create_specimen, create_measurement


class StabilityWorkbookOrderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = VitriFitStore(Path(self.tmp.name)/"store")
        project = self.store.create_project("Synthetic")
        sample = self.store.create_sample(project, "Film")
        specimen = create_specimen(self.store, sample, "One physical film")
        self.measurement = create_measurement(
            self.store, specimen, "DMA", "other", {"mode": "tension"})
        book = Workbook()
        book.remove(book.active)
        # Deliberately non-alphabetical names; order comes from mapping.
        self.names = ["z", "a", "p", "b"]
        for i, name in enumerate(self.names):
            ws = book.create_sheet(name)
            ws.append(["Time", "Temperature", "Length"])
            for j, (temp, length) in enumerate([(25,20), (100,16+i), (25,20)]):
                ws.append([3*i+j,temp,length])
        buf = io.BytesIO()
        book.save(buf)
        self.raw = buf.getvalue()
        self.file_id = attach_actuation_source(
            self.store, self.measurement, "synthetic.xlsx", self.raw)["file_id"]

    def report(self, indices, cycles=None, file_id=None):
        names = [self.names[i] for i in indices]
        mapping = dict(sheet=names[0] if len(names)==1 else None,
                       delimiter=",", decimal=".", first_row=2, last_row=4,
                       time_column=1, temperature_column=2, length_column=3,
                       time_unit="s", temperature_unit="C", length_unit="mm")
        if len(names)>1:
            mapping["sheet_ranges"] = [
                {"sheet":n,"first_row":2,"last_row":4} for n in names]
        fid = file_id or self.file_id
        trace = actuation_trace(self.store,fid,**mapping)
        cycles = indices if cycles is None else cycles
        spec = [dict(number=100+i,start=3*indices.index(i)+1,
                     hot=3*indices.index(i)+2,end=3*indices.index(i)+3,
                     included=True,reason="",cumulative_hold_h=None) for i in cycles]
        draft = dict(file_id=fid,mapping=mapping,expected_trace_digest=trace["trace_digest"],
                     series_kind="continuous_cycles",cycles=spec)
        p = build_actuation_report(self.store,**draft)
        return save_actuation_report(self.store,**draft,name="Synthetic report",
            expected_preview_digest=p["preview_digest"],confirmed=True,warnings_acknowledged=True)

    def draft(self,*selections):
        return dict(exposure_kind="incremental",exposure_unit="min",entries=[
            dict(report_id=report["id"],cycle_number=100+i,hold_value=0 if pos==0 else 10,
                 included=True,reason="") for pos,(report,i) in enumerate(selections)])

    def preview(self,*selections):
        return build_stability_series(self.store,**self.draft(*selections))

    def test_forward_and_reverse_same_multisheet_report(self):
        r = self.report([0,1,2,3])
        p = self.preview((r,0),(r,2),(r,3))
        self.assertEqual([e["source_cycle_number"] for e in p["entries"]],[100,102,103])
        self.assertAlmostEqual(p["entries"][1]["retention_pct"],50)
        with self.assertRaisesRegex(ValueError,"Same-workbook cycles are not in acquisition order"):
            self.preview((r,3),(r,0))

    def test_overlapping_mappings_join_order_across_reports_and_attachments(self):
        copied = attach_actuation_source(self.store,self.measurement,"duplicate.xlsx",self.raw)["file_id"]
        a = self.report([0,1],cycles=[0])
        b = self.report([1,2,3],cycles=[3],file_id=copied)
        forward = self.preview((a,0),(b,3))
        self.assertEqual([e["cumulative_hold_value"] for e in forward["entries"]],[0,10])
        with self.assertRaisesRegex(ValueError,"Same-workbook cycles are not in acquisition order"):
            self.preview((b,3),(a,0))

    def test_later_mapping_can_establish_order_for_preceding_single_sheet_reports(self):
        a = self.report([0])
        b = self.report([1])
        c = self.report([0,1,2],cycles=[2])
        # No global order evidence for two isolated single-sheet reads.
        self.assertEqual(self.preview((b,1),(a,0))["summary"]["included_count"],2)
        with self.assertRaisesRegex(ValueError,"Same-workbook cycles are not in acquisition order"):
            self.preview((b,1),(a,0),(c,2))

    def test_excluded_entry_must_obey_proven_order(self):
        r = self.report([0,1,2,3])
        d = self.draft((r,0),(r,2),(r,1),(r,3))
        d["entries"][2].update(included=False,reason="bad contact")
        with self.assertRaisesRegex(ValueError,"Same-workbook cycles are not in acquisition order"):
            build_stability_series(self.store,**d)

    def test_saved_forward_snapshot_is_immutable_and_reopens(self):
        r = self.report([0,1,2])
        d = self.draft((r,0),(r,2))
        p = build_stability_series(self.store,**d)
        saved = save_stability_series(self.store,**d,name="Synthetic stability",
            expected_preview_digest=p["preview_digest"],confirmed=True,warnings_acknowledged=True)
        self.assertEqual(get_stability_series(self.store,saved["id"]),saved)

if __name__ == "__main__":
    unittest.main()
