"""CP15: the instrument header, not the display name, supports the frequency unit of every new result."""
import base64
import csv
import hashlib
import io
import json
import re

import pytest

from tests.test_rheology_frequency_headers import historical_csv, saved_rows
from tests.test_rheology_legacy_kpa import CONDITIONS, amplitude, specimen  # noqa: F401 (fixture)
from tests.test_v2_rheology_workbook import API, env, post, sweep  # noqa: F401 (fixture)
from vitrifit2 import numeric_dataset as nd
from vitrifit2 import unit_evidence as ue
from vitrifit2.network_density import build_network_estimate, network_trace, save_network_estimate
from vitrifit2.numeric_rheology import get_run
from vitrifit2.record_provenance import with_provenance
from vitrifit2.rheology_history import check_frequency_sweep_lvr, compare_rheology_analyses
from vitrifit2.rheology_manifest import build_rheology_manifest
from vitrifit2.rheology_workflow import analyze_rheology_csv, get_rheology_analysis
from vitrifit2.sample_profile import create_measurement

VERIFIED = "verified_oscillatory_lvr"


def file_bytes(rows, *head):
    out = io.StringIO()
    csv.writer(out).writerows([*head, *rows])
    return out.getvalue().encode()


def workbook(client, sample, data, number, head=None, headers=None, raw=None, status=201):
    """Save a dataset with its original file. Without headers it has the form every earlier version wrote."""
    ds = data["dataset"]
    ds["workbook"] = {"id": f"sheet-{number}"}
    body = dict(kind="workbook", request_id=f"evidence-{number}", title="A", dataset=ds)
    if head or raw:
        raw = raw or file_bytes(ds["rows"], *head)
        ds["workbook"]["source"] = dict(name="s.csv", sheet=None, sha256=hashlib.sha256(raw).hexdigest())
        body["source_base64"] = base64.b64encode(raw).decode()
    if headers is not None:
        ds["workbook"]["headers"] = headers
    r = client.post(f"/api/v2/numeric/samples/{sample}/datasets", json=body)
    assert r.status_code == status, r.text
    return r.json()


def revision(client, dataset_id, data, number, status=201):
    digest = post(client, "/preview", data)["digest"] if status == 201 else "0"*64
    return post(client, "/save", dict(dataset_id=dataset_id, title="A", config=data["config"], digest=digest,
                                      request_id=f"evidence-run-{number}"), status)


@pytest.fixture
def old():
    """Save as #45 did: no header rules and no unit evidence."""
    class Old:
        def __enter__(self):
            self.patch = pytest.MonkeyPatch()
            for module in ("numeric_rheology", "rheology_workflow"):
                self.patch.setattr(f"vitrifit2.{module}.shear_header", lambda *args: None)
            self.patch.setattr("vitrifit2.numeric_rheology.sweep_evidence", lambda *args: {"status": "stated"})

        def __exit__(self, *error):
            self.patch.undo()
    return Old


def strip_evidence(store, run_id):
    """Turn a revision into the record #45 wrote, which has no unit evidence."""
    from vitrifit2.numeric_rheology import TABLE, _digest
    report = get_run(store, run_id)
    del report["unit_evidence"]
    with store._db() as db:
        db.execute("DROP TRIGGER rheology_immutable_u")    # restored on the next schema check
        db.execute(f"UPDATE {TABLE} SET report=?,sha256=? WHERE id=?", (nd.canonical(report), _digest(report), run_id))
    return report


def compatibility(client, f, a):
    return post(client, "/compatibility", dict(frequency=f, amplitude=a))


CASES = [    # header rows of the original file, saved display name, evidence, LVR verified
    ([["f (pHz)", "G'", "G''"]], "Frequency", "contradictory", False),
    ([["f", "G'", "G''"], ["pHz", "kPa", "kPa"]], "f", "contradictory", False),
    ([["f", "G'", "G''"], ["[pHz]", "[kPa]", "[kPa]"]], "Frequency", "contradictory", False),
    ([["f (krev/min)", "G'", "G''"]], "Frequency", "contradictory", False),
    ([["f (Hz × 2)", "G'", "G''"]], "f", "contradictory", False),
    ([["omega (rad/s)", "G'", "G''"]], "Frequency", "contradictory", False),
    ([["Frequency (Hz)", "G' (MPa)", "G''"]], "Frequency", "contradictory", False),
    ([["Rheometer export", "", ""], ["f (kHz)", "G'", "G''"]], "Frequency", "contradictory", False),
    ([["f (Hz)", "G'", "G''"]], "Frequency", "stated", True),
    ([["Frequency", "G'", "G''"], ["Hz", "kPa", "kPa"]], "Frequency", "stated", True),
    ([["Rheometer export", "", ""], ["Frequency", "G'", "G''"], ["[Hz]", "[kPa]", "[kPa]"]], "f", "stated", True),
    ([["Frequency", "G'", "G''"], ["Hz", "kPa", "kPa"], ["PU at 40C", "", "PU"]], "f", "stated", True),
    ([["Frequency", "G'", "G''"]], "f", "declared", True),
    (None, "Frequency", "header_missing", True),
]


@pytest.mark.parametrize("number,case", enumerate(CASES))
def test_historical_workbook_uses_the_header_in_its_original_file(env, old, number, case):  # noqa: F811
    client, store, sample, specimen_id = env
    head, name, status, verified = case
    data = sweep(specimen_id)
    data["dataset"]["columns"][0]["name"] = name
    ds = workbook(client, sample, data, number, head)
    with old():
        run = revision(client, ds["id"], data, number)
    saved = strip_evidence(store, run["id"])
    before, source = saved_rows(store), nd.get_source(store, ds["id"])[0]
    result = compatibility(client, {"id": run["id"]}, sweep(specimen_id, frequency=False))
    evidence = result["unit_evidence"]["frequency"]
    assert evidence["status"] == status, evidence
    assert (result["rows"][0]["status"] == VERIFIED) is verified
    if not verified:
        assert {r["status"] for r in result["rows"]} == {"not_directly_verified"}
        assert evidence["original_header"] in result["rows"][0]["reason"] or "MPa" in evidence["message"]
    elif status != "stated":
        assert evidence["message"] in result["warning"]
    # Display only gains the evidence. The record, dataset and original bytes are unchanged.
    assert client.get(API + "/runs/" + run["id"]).json() == {**saved, "unit_evidence": evidence}
    assert get_run(store, run["id"]) == saved and saved_rows(store) == before
    assert nd.get_source(store, ds["id"])[0] == source
    # A new analysis of the same dataset follows the same evidence.
    data["dataset"] = nd.get_dataset(store, ds["id"])["dataset"]
    post(client, "/preview", data, 422 if status == "contradictory" else 200)


def test_old_dataset_with_deleted_or_changed_rows(env, old):  # noqa: F811
    client, store, sample, specimen_id = env
    head = [["f (pHz)", "G'", "G''"]]
    amp = sweep(specimen_id, frequency=False)
    for number, change, status in ((0, "delete", "contradictory"), (1, "edit", "unmatched")):
        data = sweep(specimen_id)
        rows = data["dataset"]["rows"]
        raw = file_bytes([[.5, 9, 1], *rows[:2], [3, 9, 1], *rows[2:]], *head)
        if change == "edit":
            rows[0][0] = 1.25
        ds = workbook(client, sample, data, number, raw=raw)
        with old():
            run = revision(client, ds["id"], data, number)
        strip_evidence(store, run["id"])
        amp["config"]["conditions"]["frequency_hz"] = rows[0][0]
        result = compatibility(client, {"id": run["id"]}, amp)
        assert result["unit_evidence"]["frequency"]["status"] == status
        assert result["rows"][0]["status"] == "not_directly_verified"


def test_same_values_under_different_headers_are_not_resolved_by_guessing(env):  # noqa: F811
    client, store, sample, specimen_id = env
    data = sweep(specimen_id)
    raw = file_bytes([[r[0], *r] for r in data["dataset"]["rows"]], ["f (Hz)", "f (kHz)", "G'", "G''"])
    ds = nd.get_dataset(store, workbook(client, sample, data, 0, raw=raw)["id"])["dataset"]
    assert ue.column_evidence(store, ds, "x", "Hz", "axis")["status"] == "unmatched"
    ds["columns"][0]["name"] = "f (Hz)"    # a display name does not decide it
    assert ue.column_evidence(store, ds, "x", "Hz", "axis")["status"] == "unmatched"


def review_sweeps(specimen_id):
    """The observations of the independent CP15 review."""
    f, a = sweep(specimen_id, temperature=38), sweep(specimen_id, frequency=False, temperature=38)
    f["dataset"]["rows"] = [[x, 900+x, 50+x] for x in (1, 3, 7, 9, 13)]
    a["dataset"]["rows"] = [[.01, 900, 60], [.02, 900, 60], [.03, 900, 60], [.04, 897, 62], [.06, 760, 82]]
    f["config"].update(last_row=5)
    f["config"]["conditions"]["strain_percent"] = .02
    return f, a


def table(columns):
    """CSV of named columns: x, g (storage), l (loss) or a function of x. Header cells come first."""
    values = {"x": lambda x: x, "g": lambda x: 900+x, "l": lambda x: 50+x}
    lines = [[c[0][i] if i < len(c[0]) else "" for c in columns] for i in range(max(len(c[0]) for c in columns))]
    return file_bytes([[values.get(c[1], c[1])(x) for c in columns] for x in (1, 3, 7, 9, 13)], *lines)


G, L = (["Gp"], "g"), (["Gpp"], "l")
AMBIGUOUS = {    # original columns, evidence whatever the saved display name is
    "generic sibling": ([(["f (pHz)"], "x"), (["Frequency"], "x"), G, L], "unmatched"),
    "generic sibling first": ([(["Frequency"], "x"), (["f (pHz)"], "x"), G, L], "unmatched"),
    "stated sibling": ([(["f (pHz)"], "x"), (["f (Hz)"], "x"), G, L], "unmatched"),
    "columns reordered": ([G, (["Frequency"], "x"), L, (["f (pHz)"], "x")], "unmatched"),
    "units row": ([(["Frequency", "pHz"], "x"), (["Frequency", "Hz"], "x"), G, L], "unmatched"),
    "sibling without a header": ([([""], "x"), (["f (pHz)"], "x"), G, L], "unmatched"),
    "generic and stated": ([(["f (Hz)"], "x"), (["Frequency"], "x"), G, L], "unmatched"),
    "all unsupported": ([(["f (pHz)"], "x"), (["f (krpm)"], "x"), G, L], "contradictory"),
    "all generic": ([(["Frequency"], "x"), (["f"], "x"), G, L], "declared"),
    "all stated": ([(["Frequency (Hz)"], "x"), (["f (Hz)"], "x"), G, L], "stated"),
    # The other saved columns show which rows, and so which column, the values came from.
    "different rows": ([(["Frequency (Hz)"], "x"), (["f (pHz)"], lambda x: {1: 0, 3: 1, 7: 3, 9: 7, 13: 9}[x]), G, L], "stated"),
}


@pytest.mark.parametrize("case", AMBIGUOUS)
@pytest.mark.parametrize("name", ["Frequency", "f (Hz)", "x"])
def test_display_name_never_resolves_an_ambiguous_source_column(env, old, case, name):  # noqa: F811
    client, store, sample, specimen_id = env
    columns, status = AMBIGUOUS[case]
    if name == "x":
        name = "Frequency (Hz)"
        columns = columns[::-1]
    f, a = review_sweeps(specimen_id)
    f["dataset"]["columns"][0]["name"] = name
    ds = workbook(client, sample, f, 0, raw=table(columns))
    with old():
        run = revision(client, ds["id"], f, 0)
    run = strip_evidence(store, run["id"])
    before = saved_rows(store)
    result = compatibility(client, {"id": run["id"]}, a)
    evidence = result["unit_evidence"]["frequency"]
    assert evidence["status"] == status, evidence
    assert (result["rows"][0]["status"] == VERIFIED) is (status in ("stated", "declared"))
    records, notices = ue.figure_notices(store, [t for p in figure(run)["panels"] for t in p["snapshot"]["traces"]], {})
    assert records[0]["status"] == status and bool(notices) is (status in ue.BLOCKING)
    if status == "unmatched":
        assert "several" in evidence["message"].lower() and evidence["original_header"] is None
    assert saved_rows(store) == before


@pytest.mark.parametrize("raw_rows,status", [
    ([["Frequency", "Gp", "Gpp"], ["pHz", "", ""]], "contradictory"),
    ([["Frequency", "Gp", "Gpp"], ["[pHz]", "", ""]], "contradictory"),
    ([["Frequency", "Gp", "Gpp"], ["pHz", "1", "1"]], "contradictory"),
    ([["Frequency", "Gp", "Gpp"], ["pHz", "", ""], ["", "", ""]], "contradictory"),
    ([["Frequency", "Gp", "Gpp"], ["", "", ""], ["pHz", "", ""]], "contradictory"),
    ([["Frequency", "Gp", "Gpp"], ["", "kPa", "kPa"], ["pHz", "", ""]], "contradictory"),
    ([["Rheometer export", "", ""], ["Frequency", "Gp", "Gpp"], ["krpm", "", ""]], "contradictory"),
    ([["Frequency (Hz)", "Gp", "Gpp"], ["pHz", "", ""]], "contradictory"),
    ([["f (pHz)", "", ""]], "contradictory"),
    ([["Frequency", "Gp", "Gpp"], ["Hz", "", ""]], "stated"),
    ([["Rheometer export", "", ""], ["Frequency", "Gp", "Gpp"], ["Hz", "", ""]], "stated"),
    ([["Frequency", "Gp", "Gpp"], ["", "kPa", "kPa"]], "declared"),
    ([["", "Gp", "Gpp"]], "header_missing"),
    ([], "header_missing"),
])
def test_sparse_units_row_is_part_of_the_header(env, old, raw_rows, status):  # noqa: F811
    client, store, sample, specimen_id = env
    f, a = review_sweeps(specimen_id)
    f["dataset"]["columns"][0]["name"] = "Frequency (Hz)"
    ds = workbook(client, sample, f, 0, raw=file_bytes(f["dataset"]["rows"], *raw_rows))
    with old():
        run = revision(client, ds["id"], f, 0)
    run = strip_evidence(store, run["id"])
    result = compatibility(client, {"id": run["id"]}, a)
    evidence = result["unit_evidence"]["frequency"]
    assert evidence["status"] == status, evidence
    assert (result["rows"][0]["status"] == VERIFIED) is (status not in ue.BLOCKING)
    assert nd.get_source(store, ds["id"])[0] == file_bytes(f["dataset"]["rows"], *raw_rows)


def test_repeated_tables_use_the_header_of_the_saved_block(env):  # noqa: F811
    client, store, sample, specimen_id = env
    f, _ = review_sweeps(specimen_id)
    rows = f["dataset"]["rows"]
    other = [[x, g*2, l*2] for x, g, l in rows]
    for number, (first, second, status) in enumerate([(rows, other, "stated"), (other, rows, "contradictory"),
                                                      (rows, rows, "unmatched")]):
        raw = file_bytes([*first, ["f (pHz)", "Gp", "Gpp"], *second], ["f (Hz)", "Gp", "Gpp"])
        ds = nd.get_dataset(store, workbook(client, sample, f, number, raw=raw)["id"])["dataset"]
        assert ue.column_evidence(store, ds, "x", "Hz", "axis")["status"] == status


def test_a_kept_header_cannot_leave_out_the_units_below_it(env):  # noqa: F811
    client, store, sample, specimen_id = env
    head = [["Frequency", "Gp", "Gpp"], ["pHz", "", ""]]
    f, a = review_sweeps(specimen_id)
    ds = workbook(client, sample, f, 0, head, {"x": ["Frequency"], "a": ["Gp"], "b": ["Gpp"]})["dataset"]
    assert ue.column_evidence(store, ds, "x", "Hz", "axis")["status"] == "contradictory"
    # The import keeps which column was read, so an identical sibling does not make a new dataset ambiguous.
    ds = workbook(client, sample, f, 1, raw=table([(["f (pHz)"], "x"), (["Frequency"], "x"), G, L]),
                  headers={"x": ["Frequency"], "a": ["Gp"], "b": ["Gpp"]})["dataset"]
    assert ue.column_evidence(store, ds, "x", "Hz", "axis")["status"] == "declared"


def test_appended_sheets_are_found_in_the_original_file():
    from openpyxl import Workbook
    book = Workbook()
    for name, values in (("A", (1, 2)), ("B", (4, 8))):
        ws = book.active if name == "A" else book.create_sheet(name)
        ws.title = name
        ws.append(["f (pHz)", "Gp"])
        for v in values:
            ws.append([v, 1])
    out = io.BytesIO()
    book.save(out)
    grid = nd.source_grid({"name": "s.xlsx", "sheet": "A [1–2] + B [3–4]"}, out.getvalue())
    assert [r[0] for r in grid] == ["f (pHz)", "1", "2", "4", "8"]
    with pytest.raises(ValueError, match="no sheet"):
        nd.source_grid({"name": "s.xlsx", "sheet": "C [1–2]"}, out.getvalue())


def test_new_dataset_keeps_the_imported_header_apart_from_the_display_name(env):  # noqa: F811
    client, store, sample, specimen_id = env
    head = [["f (pHz)", "G'", "G''"], ["", "kPa", "kPa"]]
    headers = {"x": ["f (pHz)"], "a": ["G'", "kPa"], "b": ["G''", "kPa"]}
    data = sweep(specimen_id)
    # Quick Analysis has no saved file, so the kept header alone refuses the renamed column.
    data["dataset"]["workbook"]["headers"] = headers
    assert "f (pHz)" in client.post(API + "/preview", json=data).json()["detail"]
    ds = workbook(client, sample, data, 0, head, headers)
    revision(client, ds["id"], data, 0, 422)
    # A header that is not in the file cannot be recorded, and an edited copy cannot drop or replace one.
    workbook(client, sample, data, 1, head, {**headers, "x": ["f (Hz)"]}, status=422)
    workbook(client, sample, data, 2, head, {"gone": ["f (pHz)"]}, status=422)
    edited = json.loads(json.dumps(ds["dataset"]))
    for number, kept in enumerate(({k: v for k, v in headers.items() if k != "x"}, {**headers, "x": ["f"]}, headers)):
        edited["workbook"]["headers"] = kept
        r = client.post(f"/api/v2/numeric/samples/{sample}/datasets", json=dict(
            kind="workbook", request_id=f"evidence-edit-{number}", title="B", dataset=edited, source_dataset_id=ds["id"]))
        assert r.status_code == (201 if kept is headers else 422), r.text
    # A converted copy in a new column is usable, but is not presented as an instrument header.
    data["dataset"] = json.loads(json.dumps(ds["dataset"]))
    data["dataset"]["columns"].append({"id": "hz", "name": "Frequency", "quantity": "Frequency", "unit": "Hz"})
    for row in data["dataset"]["rows"]:
        row.append(row[0] * 1e-12)
    data["config"]["x"] = "hz"
    assert post(client, "/preview", data)["unit_evidence"]["status"] == "header_missing"


def test_valid_new_dataset_states_its_evidence(env):  # noqa: F811
    client, store, sample, specimen_id = env
    for number, (head, headers, status) in enumerate([
            ([["f", "Gp", "Gpp"], ["Hz", "kPa", "kPa"]], {"x": ["f", "Hz"], "a": ["Gp", "kPa"], "b": ["Gpp", "kPa"]}, "stated"),
            ([["Frequency", "Gp", "Gpp"]], {"x": ["Frequency"], "a": ["Gp"], "b": ["Gpp"]}, "declared")]):
        data = sweep(specimen_id)
        ds = workbook(client, sample, data, number, head, headers)
        run = revision(client, ds["id"], data, number)
        assert run["unit_evidence"]["status"] == status and get_run(store, run["id"]) == run
        assert run["results"]["frequency_hz"] == [1, 2, 4, 8]
        result = compatibility(client, {"id": run["id"]}, sweep(specimen_id, frequency=False))
        assert result["rows"][0]["status"] == VERIFIED and result["unit_evidence"]["frequency"]["status"] == status


def csv_sweep(store, sid, header, unit="Hz"):
    mid = create_measurement(store, sid, "Rheology", "frequency_sweep",
                             {**CONDITIONS, "mode": "oscillatory_shear", "temperature_c": 40, "strain_percent": .025})
    raw = file_bytes([[1, 1000, 100], [2, 1005, 100], [4, 1010, 100], [8, 1015, 100]], [header, "Gp", "Gpp"])
    return analyze_rheology_csv(store, mid, "s.csv", raw, method="frequency_sweep", modulus_unit="Pa", frequency_unit=unit,
                                columns={"frequency": header, "storage_modulus": "Gp", "loss_modulus": "Gpp"})


def test_historical_csv_cannot_support_a_new_estimate_or_comparison(specimen, old):  # noqa: F811
    store, sid = specimen
    good, generic = csv_sweep(store, sid, "f (Hz)"), csv_sweep(store, sid, "Frequency")
    with old():
        bad = [csv_sweep(store, sid, h) for h in ("f (pHz)", "Frequency (krpm)", "omega (rad/s)")]
    records = {a: get_rheology_analysis(store, a) for a in (good, generic, *bad)}
    for aid, status in ((good, "stated"), (generic, "declared")):
        preview = build_network_estimate(store, aid, 1, 8)
        assert preview["source"]["unit_evidence"]["status"] == status and preview["screen"]["status"] == "candidate"
        saved = save_network_estimate(store, "ok", aid, 1, 8, expected_preview_digest=preview["preview_digest"],
                                      physically_confirmed=True)
        assert saved["summary"]["median_nu_mol_m3"] == pytest.approx(.38695321)
    for aid in bad:
        header = records[aid]["config"]["columns"]["frequency"]
        assert network_trace(store, aid)["x"] == pytest.approx([1, 2, 4, 8])    # still displayed
        assert network_trace(store, aid)["unit_evidence"]["status"] == "contradictory"
        with pytest.raises(ValueError, match="cannot support a new estimate") as error:
            build_network_estimate(store, aid, 1, 8)
        assert header in str(error.value)
        with pytest.raises(ValueError, match="cannot support a new estimate"):
            save_network_estimate(store, "no", aid, 1, 8, expected_preview_digest="0"*64, physically_confirmed=True)
        compared = compare_rheology_analyses(store, [good, aid], required_condition_keys=["temperature_c"])
        assert compared["status"] == "units_not_established" and len(compared["analyses"]) == 2
        assert [p["analysis_id"] for p in compared["unit_problems"]] == [aid] and header in compared["unit_problems"][0]["reason"]
        notice = with_provenance(records[aid])["provenance"]
        assert notice["units_verified"] is False and header in notice["notices"][0]
        assert build_rheology_manifest(store, [aid])["analyses"][0]["unit_evidence"]["status"] == "contradictory"
    ok = compare_rheology_analyses(store, [good, generic], required_condition_keys=["temperature_c"])
    assert ok["status"] == "conditions_matched" and not ok["unit_problems"]
    assert {a: get_rheology_analysis(store, a) for a in records} == records


def test_estimate_saved_earlier_reopens_unchanged_with_a_notice(specimen, old, monkeypatch):  # noqa: F811
    from fastapi.testclient import TestClient
    from vitrifit2.api import app, get_store
    store, sid = specimen
    app.dependency_overrides[get_store] = lambda: store
    try:
        with old(), monkeypatch.context() as patch:
            patch.setattr("vitrifit2.network_density._unit_evidence", lambda *args: None)
            aid = csv_sweep(store, sid, "f (pHz)")
            digest = build_network_estimate(store, aid, 1, 8)["preview_digest"]
            saved = save_network_estimate(store, "old", aid, 1, 8, expected_preview_digest=digest, physically_confirmed=True)
        base = "/api/network-estimates/" + saved["id"]
        client = TestClient(app)
        shown = client.get(base).json()
        notice = shown.pop("unit_notice")
        assert shown == json.loads(json.dumps(saved)) and "f (pHz)" in notice
        assert "f (pHz)" in client.get(base + "/export.csv").text and client.get(base + "/export.json").json()["unit_notice"] == notice
    finally:
        app.dependency_overrides.clear()


def test_csv_lvr_reports_the_evidence_it_used(specimen):  # noqa: F811
    store, sid = specimen
    amp = amplitude(store, sid)
    stated = check_frequency_sweep_lvr(store, historical_csv(store, sid, "f (Hz)", "Hz"), amp)
    declared = check_frequency_sweep_lvr(store, historical_csv(store, sid, "Frequency", "Hz"), amp)
    assert stated["status"] == declared["status"] == VERIFIED
    assert stated["unit_evidence"]["frequency"]["status"] == "stated"
    assert declared["unit_evidence"]["frequency"]["message"] in declared["warning"]


def figure(run, *, raw=None):
    axis = lambda title, unit: dict(title=title, unit=unit, scale="log", rangeMode="auto", min="", max="", tickSpacing="")
    keys = ("dataset_id", "dataset_sha256", "source_sha256", "workbook_id", "sample_id", "sample_name", "title", "digest",
            "config", "engine", "selection_sha256")
    trace = dict(x=run["results"]["x"], y=run["results"]["storage_modulus_pa"], rows=run["results"]["source_rows"],
                 role="rheology", xUnit="rad/s", yUnit="Pa", xQuantity="Frequency", yQuantity="Storage modulus", label="G",
                 axis="y1", visible=True, color="#126a77", dash="solid", marker="circle", width=1, size=4, inLegend=True,
                 pin={**{k: run[k] for k in keys}, "rheology_id": run["id"], "signal": "storage_modulus_pa"})
    if raw:
        rows = raw["dataset"]["rows"]
        trace.update(role="raw", x=[r[0] for r in rows], y=[r[1] for r in rows], xUnit="Hz", yUnit="kPa",
                     pin=dict(dataset_id=raw["id"], dataset_sha256=raw["dataset_sha256"], workbook_id=raw["dataset"]["workbook"]["id"],
                              x_id="x", y_id="a", title="Raw"))
    axes = dict(x=axis("Frequency", "Hz"), y1=axis("G′", "Pa"))
    return dict(columns=1, style={}, panels=[dict(kind="snapshot", snapshot=dict(kind="workbook", axes=axes, traces=[trace]))])


@pytest.mark.parametrize("header,noticed,marked", [("f (pHz)", True, True), (None, True, False), ("f (Hz)", False, False)])
def test_new_figures_disclose_an_unsupported_frequency_scale(env, old, header, noticed, marked):  # noqa: F811
    client, store, sample, specimen_id = env
    data = sweep(specimen_id)
    ds = workbook(client, sample, data, 0, header and [[header, "G'", "G''"]])
    with old():
        run = revision(client, ds["id"], data, 0)
    run = strip_evidence(store, run["id"])
    for design in (figure(run), figure(run, raw=ds)):
        base = "/api/figure-compositions"
        preview = client.post(base + "/preview", json=design)
        assert preview.status_code == 200, preview.text
        saved = client.post(base, json={**design, "name": "F"}).json()
        exports = [client.get(f"{base}/{saved['id']}/export", params={"fmt": "svg"}),
                   client.post(base + "/export", params={"fmt": "svg"}, json=design)]
        for response in (preview, *exports):
            notices = json.loads(response.headers.get("X-VitriFit-Notices", "[]"))
            assert any("unit" in n for n in notices) is noticed, notices
            assert not marked or header in notices[0]
        assert bool(saved["provenance"]["panels"][0]["disclosures"]) is noticed
        for response in exports:
            text = " ".join(re.findall(r">([^<>]+)<", response.text))
            assert ("Frequency scale not verified" in text) is marked
    assert get_run(store, run["id"]) == run


def test_exported_artwork_marks_an_ambiguous_source_column(env, old):  # noqa: F811
    client, store, sample, specimen_id = env
    for number, (case, marked) in enumerate((("generic sibling", True), ("all generic", False))):
        f, _ = review_sweeps(specimen_id)
        ds = workbook(client, sample, f, number, raw=table(AMBIGUOUS[case][0]))
        with old():
            run = revision(client, ds["id"], f, number)
        design = figure(strip_evidence(store, run["id"]))
        saved = client.post("/api/figure-compositions", json={**design, "name": "F"}).json()
        for response in (client.get(f"/api/figure-compositions/{saved['id']}/export", params={"fmt": "svg"}),
                         client.post("/api/figure-compositions/export", params={"fmt": "svg"}, json=design)):
            assert ("X-VitriFit-Notices" in response.headers) is marked
            text = " ".join(re.findall(r">([^<>]+)<", response.text))
            assert ("Frequency scale not verified. Source header: (a) several possible columns" in text) is marked
