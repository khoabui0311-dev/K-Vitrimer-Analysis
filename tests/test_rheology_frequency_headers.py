"""D3: explicit frequency units are refused or accepted alike in the header guard, the CSV route and the Workbook."""
import csv
import io
import json
import math
from pathlib import Path

import pytest

from tests.test_rheology_legacy_kpa import CONDITIONS, specimen  # noqa: F401 (fixture)
from tests.test_v2_rheology_workbook import TABLE, env, post, sweep  # noqa: F401 (fixture)
from vitrifit2.rheology_columns import shear_header
from vitrifit2.rheology_workflow import analyze_rheology_csv, get_rheology_analysis
from vitrifit2.sample_profile import create_measurement

CASES = json.loads((Path(__file__).parent / "fixtures/rheology_frequency_headers.json").read_text(encoding="utf-8"))
REFUSED = ([(h, u) for h in CASES["refused_for_both_units"] for u in ("Hz", "rad/s")]
           + [(h, "Hz") for h in CASES["refused_for_hz"]] + [(h, "rad/s") for h in CASES["refused_for_rad_s"]])
ACCEPTED = ([(h, u) for h in CASES["accepted_for_both_units"] for u in ("Hz", "rad/s")]
            + [(h, "Hz") for h in CASES["accepted_for_hz"]] + [(h, "rad/s") for h in CASES["accepted_for_rad_s"]])


def import_csv(store, specimen_id, header, unit):
    out = io.StringIO()
    csv.writer(out).writerows([[header, "Gp", "Gpp"], [2, 1, 2], [18, 2, 1]])
    mid = create_measurement(store, specimen_id, "Rheology", "frequency_sweep", CONDITIONS)
    return analyze_rheology_csv(store, mid, "s.csv", out.getvalue().encode(), method="frequency_sweep",
                                columns={"frequency": header, "storage_modulus": "Gp", "loss_modulus": "Gpp"},
                                frequency_unit=unit, modulus_unit="Pa")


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
