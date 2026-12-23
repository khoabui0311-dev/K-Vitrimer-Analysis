"""D3: explicit frequency units are refused or accepted alike in the header guard, the CSV route and the Workbook."""
import csv
import io
import json
import math
from pathlib import Path

import pytest

from tests.out_of_band import edited_outside_the_app
from tests.test_rheology_legacy_kpa import CONDITIONS, amplitude, specimen  # noqa: F401 (fixture)
from tests.test_v2_rheology_workbook import TABLE, env, post, sweep  # noqa: F401 (fixture)
from vitrifit2.numeric_rheology import get_run
from vitrifit2.rheology_columns import shear_header
from vitrifit2.rheology_history import check_frequency_sweep_lvr
from vitrifit2.rheology_workflow import analyze_rheology_csv, get_rheology_analysis
from vitrifit2.sample_profile import create_measurement, get_measurement_file

CASES = json.loads((Path(__file__).parent / "fixtures/rheology_frequency_headers.json").read_text(encoding="utf-8"))
REFUSED = ([(h, u) for h in CASES["refused_for_both_units"] for u in ("Hz", "rad/s")]
           + [(h, "Hz") for h in CASES["refused_for_hz"]] + [(h, "rad/s") for h in CASES["refused_for_rad_s"]])
ACCEPTED = ([(h, u) for h in CASES["accepted_for_both_units"] for u in ("Hz", "rad/s")]
            + [(h, "Hz") for h in CASES["accepted_for_hz"]] + [(h, "rad/s") for h in CASES["accepted_for_rad_s"]])


def import_csv(store, specimen_id, header, unit, rows=((2, 1, 2), (18, 2, 1)), **conditions):
    out = io.StringIO()
    csv.writer(out).writerows([[header, "Gp", "Gpp"], *rows])
    mid = create_measurement(store, specimen_id, "Rheology", "frequency_sweep", {**CONDITIONS, **conditions})
    return analyze_rheology_csv(store, mid, "s.csv", out.getvalue().encode(), method="frequency_sweep",
                                columns={"frequency": header, "storage_modulus": "Gp", "loss_modulus": "Gpp"},
                                frequency_unit=unit, modulus_unit="Pa")


def historical_csv(store, specimen_id, header, unit):
    return import_csv(store, specimen_id, header, unit, ((1, 2, 1), (9, 1, 2)), strain_percent=.025)


def saved_rows(store):
    with store._db() as db:
        names = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        counts = {n: db.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0] for n in names
                  if n in ("v2_measurement_files", "v2_measurement_analyses", TABLE)}
    return {n: count for n, count in counts.items() if count}


@pytest.mark.parametrize("header,unit", REFUSED)
def test_guard_refuses(header, unit):
    with pytest.raises(ValueError):
        shear_header(header, unit, "frequency")


@pytest.mark.parametrize("header,unit", ACCEPTED)
def test_guard_accepts(header, unit):
    shear_header(header, unit, "frequency")


def test_csv_is_refused_before_a_file_or_analysis_is_saved(specimen):  # noqa: F811
    store, sid = specimen
    accepted = [import_csv(store, sid, header, unit) for header, unit in ACCEPTED]
    for aid, (_, unit) in zip(accepted, ACCEPTED):
        omega = get_rheology_analysis(store, aid)["results"]["angular_frequency_rad_s"]
        assert omega == pytest.approx([2, 18] if unit == "rad/s" else [4*math.pi, 36*math.pi])
    before = saved_rows(store)
    for header, unit in REFUSED:
        with pytest.raises(ValueError):
            import_csv(store, sid, header, unit)
    assert before["v2_measurement_files"] == len(ACCEPTED) and saved_rows(store) == before


def test_workbook_is_refused_before_preview_or_save(env):  # noqa: F811
    client, store, sample, specimen_id = env
    for header, unit in REFUSED + ACCEPTED:
        data = sweep(specimen_id)
        data["dataset"]["columns"][0].update(name=header, quantity="Frequency", unit=unit)
        data["config"]["x_unit"] = unit
        post(client, "/preview", data, 422 if (header, unit) in REFUSED else 200)
    data = sweep(specimen_id)
    data["dataset"]["columns"][0]["name"] = "f (pHz)"
    ds = client.post(f"/api/v2/numeric/samples/{sample}/datasets", json=dict(
        kind="workbook", request_id="d3-sheet", title="A", dataset=data["dataset"])).json()
    before = saved_rows(store)
    post(client, "/save", dict(dataset_id=ds["id"], title="A", config=data["config"], digest="0"*64,
                               request_id="d3-revision"), 422)
    assert saved_rows(store) == before


def test_historical_csv_with_a_contradictory_header_cannot_verify_lvr(specimen, monkeypatch):  # noqa: F811
    """CP13: a record saved before the guard stays readable, but gives no new LVR verification."""
    store, sid = specimen
    amplitude_id = amplitude(store, sid)
    good = historical_csv(store, sid, "f (Hz)", "Hz")
    assert check_frequency_sweep_lvr(store, good, amplitude_id)["status"] == "verified_oscillatory_lvr"
    with monkeypatch.context() as old:
        old.setattr("vitrifit2.rheology_workflow.shear_header", lambda *args: None)
        saved = {h: historical_csv(store, sid, h, unit) for h, unit in
                 [("f (pHz)", "Hz"), ("f (khz)", "Hz"), ("f (kHz) [sweep]", "Hz"), ("f rad/s", "Hz")]}
    for header, aid in saved.items():
        before = get_rheology_analysis(store, aid)
        rows = saved_rows(store)
        evidence = check_frequency_sweep_lvr(store, aid, amplitude_id)
        assert evidence["status"] == "not_directly_verified" and not evidence["supporting_oscillatory_evidence"]
        assert header in evidence["reason"] and "frequency sweep" in evidence["reason"]
        assert get_rheology_analysis(store, aid) == before and saved_rows(store) == rows
        assert get_measurement_file(store, before["file_id"]).startswith(header.encode())


@pytest.mark.parametrize("record,change", [
    ("frequency sweep", {"frequency_unit": None}), ("frequency sweep", {"columns": {}}),
    ("frequency sweep", {"columns": {"frequency": "gone", "storage_modulus": "Gp", "loss_modulus": "Gpp"}}),
    ("amplitude sweep", {"modulus_unit": None}), ("amplitude sweep", {"strain_unit": "%"}),
    ("amplitude sweep", {"strain_unit": None}), ("amplitude sweep", {"columns": None}),
])
def test_missing_or_contradictory_evidence_in_either_record_withholds(specimen, record, change):  # noqa: F811
    store, sid = specimen
    ids = {"frequency sweep": historical_csv(store, sid, "f (Hz)", "Hz"), "amplitude sweep": amplitude(store, sid)}
    config = {**get_rheology_analysis(store, ids[record])["config"], **change}
    with store._db() as db, edited_outside_the_app(db, "v2_measurement_analyses"):
        db.execute("UPDATE v2_measurement_analyses SET config_json=? WHERE id=?", (json.dumps(config), ids[record]))
    evidence = check_frequency_sweep_lvr(store, *ids.values())
    assert evidence["status"] == "not_directly_verified" and record in evidence["reason"]


def test_historical_workbook_revision_with_a_contradictory_header_cannot_verify_lvr(env, monkeypatch):  # noqa: F811
    client, store, sample, specimen_id = env

    def save(name, number, header, *, frequency=True):
        data = sweep(specimen_id, frequency=frequency)
        data["dataset"]["columns"][0]["name"] = header
        ds = client.post(f"/api/v2/numeric/samples/{sample}/datasets", json=dict(
            kind="workbook", request_id=f"{name}-sheet-{number}", title="A", dataset=data["dataset"])).json()
        digest = post(client, "/preview", data)["digest"]
        return post(client, "/save", dict(dataset_id=ds["id"], title="A", config=data["config"], digest=digest,
                                          request_id=f"{name}-revision-{number}"), 201)

    amp = save("amp", 0, "Strain (%)", frequency=False)
    good = save("good", 0, "f (Hz)")
    with monkeypatch.context() as old:
        old.setattr("vitrifit2.numeric_rheology.shear_header", lambda *args: None)
        saved = [save("old", i, h) for i, h in enumerate(["f (pHz)", "f (kilohertz)", "f rad/s"])]
        bad_amp = save("bad-amp", 0, "Strain (MPa)", frequency=False)

    def check(f, a):
        return post(client, "/compatibility", dict(frequency={"id": f["id"]}, amplitude={"id": a["id"]}))

    assert check(good, amp)["rows"][0]["status"] == "verified_oscillatory_lvr"
    counts = saved_rows(store)
    for f, a, text in [*((r, amp, "frequency sweep") for r in saved), (good, bad_amp, "amplitude sweep")]:
        result = check(f, a)
        assert len(result["rows"]) == 4
        assert all(r["status"] == "not_directly_verified" and text in r["reason"] for r in result["rows"])
        assert get_run(store, f["id"]) == f and get_run(store, a["id"]) == a
    assert saved_rows(store) == counts
