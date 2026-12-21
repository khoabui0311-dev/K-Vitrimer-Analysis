"""CL-63: specimen-scoped stress relaxation (CL-51 G6 and WG-3).

Explicit, append-only links from relaxation curves to physical specimens of the same sample.
Legacy experiments stay unassigned; nothing is inferred from file names or temperatures; a
specimen holding more than one curve needs explicit confirmation; links never change curve
data, fits or kinetics; independent specimens stay distinguishable; aggregation stays disabled.
Synthetic data only.
"""
import sqlite3

import numpy as np
import pytest
from fastapi.testclient import TestClient

from vitrifit2.api import app, get_store
from vitrifit2.backup_verify import verify_backup_bytes
from vitrifit2.relaxation_specimens import TABLE, UNASSIGNED

V2 = "/api/v2"
TEMPS = (110, 120, 130, 140)


def relaxation_csv(temps=TEMPS):
    """Wide multi-temperature file (one curve per temperature), synthetic Arrhenius tau, no declared units."""
    cols, data = [], []
    for tc in temps:
        tau = float(np.exp(-20 + 12000 / (tc + 273.15)))
        t = np.geomspace(tau / 100, tau * 20, 40)
        cols += [f"Temp_{tc}C", f"Time_{tc}C", f"Modulus_{tc}C"]
        data.append([(tc, float(x), float(2 * np.exp(-x / tau))) for x in t])
    rows = [",".join(f"{v!r}" for triple in row for v in triple) for row in zip(*data)]
    return (",".join(cols) + "\n" + "\n".join(rows) + "\n").encode()


def ok(r, code=None):
    assert (r.status_code < 300) if code is None else r.status_code == code, r.text[:500]
    return r.json()


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(tmp_path / "ws"))
    c = TestClient(app)
    pid = ok(c.post("/api/projects", json={"name": "P"}))["id"]
    sid = ok(c.post(f"/api/projects/{pid}/samples", json={"name": "A-1 bars"}))["id"]
    other = ok(c.post(f"/api/projects/{pid}/samples", json={"name": "Other sample"}))["id"]
    specs = {label: ok(c.post(f"{V2}/samples/{sid}/specimens", json={"label": label}))["id"] for label in ("bar-1", "bar-2")}
    foreign = ok(c.post(f"{V2}/samples/{other}/specimens", json={"label": "bar-1"}))["id"]

    def run_file(sample, name="r.csv", temps=TEMPS):
        exp = ok(c.post(f"/api/samples/{sample}/experiments", files={"file": (name, relaxation_csv(temps), "text/csv")},
                        data={"metadata": '{"review_warnings_acknowledged": true}'}), 201)
        curves = ok(c.get(f"/api/experiments/{exp['experiment_id']}/curves"))
        return exp["experiment_id"], {cv["temperature_c"]: cv["id"] for cv in curves}

    eid, curves = run_file(sid)
    return {"c": c, "pid": pid, "sid": sid, "other": other, "specs": specs, "foreign": foreign,
            "eid": eid, "curves": curves, "run_file": run_file}


def link(L, curve_ids, specimen, expected=None, confirm=False, note="", eid=None, code=201):
    body = {"curve_ids": curve_ids, "specimen_id": specimen, "confirm_multiple_curves": confirm, "note": note,
            "expected_revisions": expected if expected is not None else {cid: 0 for cid in curve_ids}}
    return ok(L["c"].post(f"{V2}/experiments/{eid or L['eid']}/specimen-links", json=body), code)


def tables(db_path):
    with sqlite3.connect(db_path) as db:
        return {t for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def dump_except(store, skip):
    with store._db() as db:
        out = {}
        for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
            if t not in skip:
                out[t] = [tuple(r) for r in db.execute(f"SELECT * FROM {t} ORDER BY rowid")]
        return out


# ------------------------------------------------------------------ legacy and no inference
def test_legacy_experiments_stay_unassigned_and_reads_create_nothing(lab):
    c = lab["c"]
    links = ok(c.get(f"{V2}/experiments/{lab['eid']}/specimen-links"))
    assert [cv["status"] for cv in links["curves"]] == [UNASSIGNED] * 4
    assert all(cv["current"] is None and cv["history"] == [] and cv["revision"] == 0 for cv in links["curves"])
    assert {s["label"] for s in links["specimens"]} == {"bar-1", "bar-2"}          # own sample only
    ctx = ok(c.get(f"{V2}/curves/{lab['curves'][110]}/context"))
    assert ctx["specimen"] is None and ctx["specimen_status"] == UNASSIGNED and ctx["sample"]["name"] == "A-1 bars"
    assert ok(c.get(f"{V2}/specimens/{lab['specs']['bar-1']}/relaxation"))["curves"] == []
    assert TABLE not in tables(get_store().db_path)


def test_nothing_is_inferred_from_file_names_or_temperatures(lab):
    # A file named after the specimen, at the temperature of an existing curve, links to nothing.
    eid, curves = lab["run_file"](lab["sid"], name="bar-1_120C.csv", temps=(120,))
    for spec in lab["specs"].values():
        assert ok(lab["c"].get(f"{V2}/specimens/{spec}/relaxation"))["curves"] == []
    assert ok(lab["c"].get(f"{V2}/curves/{curves[120]}/context"))["specimen"] is None


# ------------------------------------------------------------------ explicit linking rules
def test_explicit_link_of_one_curve_gives_specimen_sample_batch_and_material_context(lab):
    c, cid = lab["c"], lab["curves"][120]
    mid = ok(c.post(f"{V2}/projects/{lab['pid']}/materials", json={"name": "System A"}))["id"]
    bid = ok(c.post(f"{V2}/materials/{mid}/batches", json={"label": "A-1"}))["id"]
    ok(c.post(f"{V2}/samples/{lab['sid']}/batch-link", json={"batch_id": bid}), 201)
    out = link(lab, [cid], lab["specs"]["bar-1"], note="bar-1 measured at 120 °C")
    entry = next(cv for cv in out["curves"] if cv["curve_id"] == cid)
    assert entry["revision"] == 1 and entry["current"]["specimen_label"] == "bar-1"
    assert entry["current"]["note"] == "bar-1 measured at 120 °C" and entry["current"]["multi_curve_confirmed"] is False
    assert [cv["status"] for cv in out["curves"] if cv["curve_id"] != cid] == [UNASSIGNED] * 3
    ctx = ok(c.get(f"{V2}/curves/{cid}/context"))
    assert ctx["specimen"]["label"] == "bar-1" and ctx["batch"]["label"] == "A-1" and ctx["material"]["name"] == "System A"
    spec = ok(c.get(f"{V2}/specimens/{lab['specs']['bar-1']}/relaxation"))
    assert [x["curve_id"] for x in spec["curves"]] == [cid] and spec["aggregation"] == "disabled_pending_owner_criteria"


def test_specimens_of_another_sample_are_refused_in_code_and_by_the_database(lab):
    r = lab["c"].post(f"{V2}/experiments/{lab['eid']}/specimen-links", json={
        "curve_ids": [lab["curves"][110]], "specimen_id": lab["foreign"], "expected_revisions": {lab["curves"][110]: 0}})
    assert r.status_code == 422 and "different sample" in r.text
    link(lab, [lab["curves"][110]], lab["specs"]["bar-1"])          # creates the table and triggers
    with get_store()._db() as db, pytest.raises(sqlite3.IntegrityError, match="its own sample"):
        db.execute(f"INSERT INTO {TABLE} VALUES ('x', ?, ?, 1, NULL, 0, '', 'now')", (lab["curves"][120], lab["foreign"]))


def test_several_curves_on_one_specimen_need_explicit_confirmation(lab):
    ids = [lab["curves"][110], lab["curves"][120]]
    r = lab["c"].post(f"{V2}/experiments/{lab['eid']}/specimen-links", json={
        "curve_ids": ids, "specimen_id": lab["specs"]["bar-1"], "expected_revisions": {i: 0 for i in ids}})
    assert r.status_code == 422 and "Confirm explicitly" in r.text
    assert ok(lab["c"].get(f"{V2}/specimens/{lab['specs']['bar-1']}/relaxation"))["curves"] == []   # nothing saved
    out = link(lab, ids, lab["specs"]["bar-1"], confirm=True)
    assert all(cv["current"]["multi_curve_confirmed"] for cv in out["curves"] if cv["curve_id"] in ids)


def test_a_second_curve_from_another_run_also_needs_confirmation(lab):
    link(lab, [lab["curves"][110]], lab["specs"]["bar-1"])
    eid2, curves2 = lab["run_file"](lab["sid"], name="second.csv", temps=(150,))
    body = {"curve_ids": [curves2[150]], "specimen_id": lab["specs"]["bar-1"], "expected_revisions": {curves2[150]: 0}}
    assert lab["c"].post(f"{V2}/experiments/{eid2}/specimen-links", json=body).status_code == 422
    link(lab, [curves2[150]], lab["specs"]["bar-1"], confirm=True, eid=eid2)
    spec = ok(lab["c"].get(f"{V2}/specimens/{lab['specs']['bar-1']}/relaxation"))
    assert sorted(x["temperature_c"] for x in spec["curves"]) == [110, 150]     # several measurements per specimen
    assert {x["experiment_id"] for x in spec["curves"]} == {lab["eid"], eid2}


@pytest.mark.parametrize("bad", [
    {"curve_ids": []},
    {"curve_ids": ["C", "C"]},
    {"expected_revisions": {}},
    {"expected_revisions": {"C": -1}},
    {"expected_revisions": {"C": True}},
    {"confirm_multiple_curves": "yes"},
    {"unexpected": 1},
    {"specimen_id": ""},
])
def test_malformed_requests_are_refused_and_save_nothing(lab, bad):
    cid = lab["curves"][110]
    body = {"curve_ids": [cid], "specimen_id": lab["specs"]["bar-1"], "expected_revisions": {cid: 0}}
    body.update({k: ([cid if x == "C" else x for x in v] if isinstance(v, list) else
                     {cid if k2 == "C" else k2: v2 for k2, v2 in v.items()} if isinstance(v, dict) else v)
                 for k, v in bad.items()})
    assert lab["c"].post(f"{V2}/experiments/{lab['eid']}/specimen-links", json=body).status_code == 422
    assert ok(lab["c"].get(f"{V2}/specimens/{lab['specs']['bar-1']}/relaxation"))["curves"] == []


def test_curves_of_another_run_and_unknown_specimens_are_refused(lab):
    eid2, curves2 = lab["run_file"](lab["sid"], name="second.csv", temps=(150,))
    r = lab["c"].post(f"{V2}/experiments/{lab['eid']}/specimen-links", json={
        "curve_ids": [curves2[150]], "specimen_id": lab["specs"]["bar-1"], "expected_revisions": {curves2[150]: 0}})
    assert r.status_code == 422 and "belong to this relaxation experiment" in r.text
    r = lab["c"].post(f"{V2}/experiments/{lab['eid']}/specimen-links", json={
        "curve_ids": [lab["curves"][110]], "specimen_id": "missing", "expected_revisions": {lab["curves"][110]: 0}})
    assert r.status_code == 404


def test_reassignment_and_unassignment_are_audited_revisions_with_stale_protection(lab):
    cid, s1, s2 = lab["curves"][130], lab["specs"]["bar-1"], lab["specs"]["bar-2"]
    link(lab, [cid], s1)
    assert link(lab, [cid], s2, expected={cid: 0}, code=409)["detail"].startswith("The specimen link")   # stale screen
    assert "already linked" in link(lab, [cid], s1, expected={cid: 1}, code=409)["detail"]
    link(lab, [cid], s2, expected={cid: 1}, note="label mix-up corrected")
    out = link(lab, [cid], None, expected={cid: 2}, note="specimen identity uncertain")
    entry = next(cv for cv in out["curves"] if cv["curve_id"] == cid)
    assert [(h["revision"], h["specimen_label"]) for h in entry["history"]] == [(1, "bar-1"), (2, "bar-2"), (3, None)]
    assert entry["current"] is None and entry["status"] == UNASSIGNED
    assert entry["history"][1]["note"] == "label mix-up corrected"
    for s in (s1, s2):
        assert ok(lab["c"].get(f"{V2}/specimens/{s}/relaxation"))["curves"] == []


# ------------------------------------------------------------------ preservation and independence
def _fit_all(c, curves):
    return {tc: ok(c.post(f"/api/curves/{cid}/fit", json={"model": "Single_KWW", "component": "characteristic"}), 201)["run_id"]
            for tc, cid in curves.items()}


def test_links_never_change_curves_fits_kinetics_or_source_files(lab):
    c, store = lab["c"], get_store()
    runs = _fit_all(c, lab["curves"])
    kinetics = lambda: ok(c.post("/api/compare", json={"run_ids": list(runs.values()), "mode": "kinetics",
                                                        "kinetic_model": "Arrhenius"}))
    before = {"dump": dump_except(store, {TABLE}), "kinetics": kinetics(),
              "curves": [ok(c.get(f"/api/curves/{cid}")) for cid in lab["curves"].values()],
              "fits": [{k: v for k, v in ok(c.get(f"/api/analyses/{r}")).items() if k != "specimen_context"}
                       for r in runs.values()],
              "raw": store.get_original_file(lab["eid"])}
    link(lab, list(lab["curves"].values()), lab["specs"]["bar-1"], confirm=True)
    after = {"dump": dump_except(store, {TABLE}), "kinetics": kinetics(),
             "curves": [ok(c.get(f"/api/curves/{cid}")) for cid in lab["curves"].values()],
             "fits": [{k: v for k, v in ok(c.get(f"/api/analyses/{r}")).items() if k != "specimen_context"}
                      for r in runs.values()],
             "raw": store.get_original_file(lab["eid"])}
    assert after == before
    assert before["kinetics"]["samples"][0]["Ea_kj_mol"] == pytest.approx(12000 * 8.314462618 / 1000, rel=0.03)


def test_independent_specimens_stay_distinguishable_and_are_never_pooled(lab):
    c = lab["c"]
    e1, c1 = lab["run_file"](lab["sid"], name="run-a.csv", temps=(120,))
    e2, c2 = lab["run_file"](lab["sid"], name="run-b.csv", temps=(120,))      # same temperature, other specimen
    link(lab, [c1[120]], lab["specs"]["bar-1"], eid=e1)
    link(lab, [c2[120]], lab["specs"]["bar-2"], eid=e2)
    runs = _fit_all(c, {"a": c1[120], "b": c2[120]})
    ctx = {k: ok(c.get(f"/api/analyses/{r}"))["specimen_context"] for k, r in runs.items()}
    assert ctx["a"]["specimen"]["label"] == "bar-1" and ctx["b"]["specimen"]["label"] == "bar-2"   # WG-3
    assert ctx["a"]["specimen"]["specimen_id"] != ctx["b"]["specimen"]["specimen_id"]
    for label, cid in (("bar-1", c1[120]), ("bar-2", c2[120])):
        assert [x["curve_id"] for x in ok(c.get(f"{V2}/specimens/{lab['specs'][label]}/relaxation"))["curves"]] == [cid]
    overlay = ok(c.post("/api/compare", json={"run_ids": list(runs.values()), "mode": "curves"}))
    assert sorted(o["curve_id"] for o in overlay["curves"]) == sorted([c1[120], c2[120]])   # two series, not pooled


def test_several_samples_of_one_batch_each_keep_their_own_specimens(lab):
    c = lab["c"]
    mid = ok(c.post(f"{V2}/projects/{lab['pid']}/materials", json={"name": "System A"}))["id"]
    bid = ok(c.post(f"{V2}/materials/{mid}/batches", json={"label": "A-1"}))["id"]
    s2 = ok(c.post(f"/api/projects/{lab['pid']}/samples", json={"name": "A-1 discs"}))["id"]
    spec2 = ok(c.post(f"{V2}/samples/{s2}/specimens", json={"label": "disc-1"}))["id"]
    for s in (lab["sid"], s2):
        ok(c.post(f"{V2}/samples/{s}/batch-link", json={"batch_id": bid}), 201)
    e2, c2 = lab["run_file"](s2, name="disc.csv", temps=(120,))
    link(lab, [lab["curves"][120]], lab["specs"]["bar-1"])
    link(lab, [c2[120]], spec2, eid=e2)
    ctx = [ok(c.get(f"{V2}/curves/{cid}/context")) for cid in (lab["curves"][120], c2[120])]
    assert [x["batch"]["batch_id"] for x in ctx] == [bid, bid]
    assert [x["specimen"]["label"] for x in ctx] == ["bar-1", "disc-1"]
    assert ctx[0]["sample"]["name"] != ctx[1]["sample"]["name"]


# ------------------------------------------------------------------ persistence
def test_links_are_append_only_in_the_database(lab):
    cid = lab["curves"][110]
    link(lab, [cid], lab["specs"]["bar-1"])
    with get_store()._db() as db:
        for sql in (f"UPDATE {TABLE} SET specimen_id=NULL", f"DELETE FROM {TABLE}"):
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                db.execute(sql)
        with pytest.raises(sqlite3.IntegrityError, match="sequential"):
            db.execute(f"INSERT INTO {TABLE} VALUES ('gap', ?, NULL, 3, NULL, 0, '', 'now')", (cid,))


def test_links_survive_reopen_and_backup_restore(lab, tmp_path, monkeypatch):
    c = lab["c"]
    ids = [lab["curves"][110], lab["curves"][140]]
    link(lab, ids, lab["specs"]["bar-2"], confirm=True, note="both temperatures on bar-2")
    state = lambda client: (ok(client.get(f"{V2}/experiments/{lab['eid']}/specimen-links")),
                            ok(client.get(f"{V2}/specimens/{lab['specs']['bar-2']}/relaxation")),
                            [ok(client.get(f"{V2}/curves/{i}/context")) for i in ids])
    before = state(c)
    assert state(TestClient(app)) == before                                        # reopen
    payload = c.get("/api/backup").content
    assert verify_backup_bytes(payload)["status"] == "verified"
    target = tmp_path / "restored"
    ok(c.post(f"{V2}/backup/restore", files={"file": ("b.zip", payload, "application/zip")},
              data={"target_dir": str(target)}), 201)
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(target))
    restored = TestClient(app)
    assert state(restored) == before
    with get_store()._db() as db, pytest.raises(sqlite3.IntegrityError, match="append-only"):
        db.execute(f"DELETE FROM {TABLE}")
