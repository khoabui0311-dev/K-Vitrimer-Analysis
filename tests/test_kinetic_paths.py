"""One data set through every place that fits a line to relaxation times: same numbers, same refusals.

Expected values come from the generating equation, or from comparing the places with each other.
"""
import math

from fastapi.testclient import TestClient
import numpy as np
import pytest

from vitrifit2 import numeric_api, numeric_dataset as nd
from vitrifit2.api import app, get_store
from vitrifit2.persistence import VitriFitStore

EA, R = 62.0, 8.314462
TEMPS = (120., 140., 160., 180., 200.)
TIME = [0., *np.geomspace(.04, 1200, 70).tolist()]
MEAN = "equal_temperature_mean_ln_tau_v1"
KWW = {"model": "Single_KWW", "component": "characteristic", "plateau_mode": "Zero"}
MIXED, REPEATED = "consistent plateau policy", "one fit per workbook dataset"


def tau(c):
    return 45*math.exp(EA*1000/R*(1/(c+273.15)-1/433.15))


def curve(c, scale=1., plateau=0.):
    return [plateau+(2-plateau)*math.exp(-(t/(tau(c)*scale))**.78) for t in TIME]


class Lab:
    def __init__(self, http, store):
        self.http, self.store, self.n = http, store, 0

    def post(self, path, **body):
        reply = self.http.post(path, json=body)
        assert reply.status_code < 400, reply.text
        return reply.json()

    def key(self, name):
        self.n += 1
        return f"{name}-{self.n:08d}"

    def sample(self):
        return self.store.create_sample(self.store.create_project(self.key("P")), "A")

    def imported(self, sample, data, options=None):
        head = ",".join("Temp (°C),Time (s),Modulus (MPa)" for _ in data)
        rows = [",".join(f"{c!r},{t!r},{g[i]!r}" for c, g in data) for i, t in enumerate(TIME)]
        reply = self.http.post(f"/api/samples/{sample}/experiments",
                               files={"file": (self.key("f")+".csv", "\n".join([head, *rows]).encode(), "text/csv")})
        assert reply.status_code == 201, reply.text
        curves = self.http.get(f"/api/experiments/{reply.json()['experiment_id']}/curves").json()
        return [self.post(f"/api/curves/{c['id']}/fit", **(options[i] if options else KWW))["run_id"] for i, c in enumerate(curves)]

    def sheet(self, sample, c, g, options=KWW, unit="°C", book=None):
        """Preview and save one workbook dataset. Returns the unsaved point and the saved run."""
        dataset = {"format": nd.FORMAT, "workbook": {"id": book or self.key("wb")},
                   "columns": [{"id": "t", "name": "t", "quantity": "Time", "unit": "s"},
                               {"id": "g", "name": "G", "quantity": "Relaxation modulus", "unit": "MPa"}],
                   "rows": [list(p) for p in zip(TIME, g)], "display": {"x": "t", "y1": "g", "y2": None}}
        mapping = {"time": "t", "modulus": "g", "start_s": 0, "end_s": 1200, "temperature": c, "temperature_unit": unit, **options}
        fit = self.post("/api/v2/numeric/relaxation/preview", dataset=dataset, mapping=mapping)
        point = {"workbook_id": fit["workbook_id"], "title": "sheet", **options, "temperature_c": fit["mapping"]["temperature_c"],
                 **{k: fit["results"][k] for k in ("tau_s", "flags", "flag_codes", "mode_resolution", "r2")}}
        saved = self.post(f"/api/v2/numeric/samples/{sample}/datasets", request_id=self.key("data"), title="sheet",
                          kind="workbook", dataset=dataset)
        run = self.post(f"/api/v2/numeric/datasets/{saved['id']}/relaxation-fits", request_id=self.key("fitsave"),
                        mapping=mapping, fit_digest=fit["fit_digest"])
        return point, run["run_id"]

    def workbook(self, model="Arrhenius", **selection):
        return self.http.post("/api/v2/numeric/relaxation/kinetics", json={"kinetic_model": model, **selection})

    def compare(self, runs, model="Arrhenius"):
        return self.http.post("/api/compare", json={"run_ids": runs, "mode": "kinetics", "kinetic_model": model})

    def matrix(self, runs):
        return self.http.post("/api/material-matrices", json={"name": "M", "relaxation_run_ids": runs, "derive_arrhenius": True,
                                                              "target_temperatures_c": [25.], "tolerance_c": 1.})


@pytest.fixture
def lab(tmp_path, monkeypatch):
    store = VitriFitStore(tmp_path)
    monkeypatch.setitem(app.dependency_overrides, get_store, lambda: store)
    monkeypatch.setitem(app.dependency_overrides, numeric_api.store_dependency, lambda: store)
    monkeypatch.setattr(numeric_api, "store_dependency", lambda: store)
    with TestClient(app) as http:
        yield Lab(http, store)


def numbers(report):
    s = report["samples"][0]
    return {k: s.get(k) for k in ("n_observations", "n_distinct_temperatures", "Ea_kj_mol", "Ea_std_kj_mol", "Ea_ci95_kj_mol",
                                  "slope", "intercept", "r2", "r2_observations", "parameters", "warning")}


def same(report, expected):
    """Arrhenius is a closed formula: identical. VFT is an iterative solution, which repeats to about seven digits:
    a last-digit change in tau, or another CPU path in the linear algebra library, moves it that much."""
    found, wanted = numbers(report), dict(expected)
    if wanted["parameters"]:
        assert found.pop("parameters") == pytest.approx(wanted.pop("parameters"), rel=1e-5)
        assert found.pop("r2") == pytest.approx(wanted.pop("r2"), rel=1e-12)
    assert found == wanted


def observed(report):
    return [(o["temperature_c"], o["tau_s"]) for o in report["samples"][0]["observations"]]


def refused(reply, text):
    assert reply.status_code == 422 and text in reply.json()["detail"], reply.text


@pytest.mark.parametrize("model", ["Arrhenius", "VFT"])
def test_every_place_gives_the_same_numbers(lab, model):
    data = [(c, curve(c)) for c in TEMPS] + [(120., curve(120., 1.3)), (120., curve(120., .9))]
    runs = lab.imported(lab.sample(), data)
    sample = lab.sample()
    points, sheets = zip(*(lab.sheet(sample, c, g) for c, g in data))
    first = lab.compare(runs, model).json()
    expected = numbers(first)
    assert expected["n_observations"] == 7 and expected["n_distinct_temperatures"] == 5
    for report in (lab.compare(list(sheets), model).json(), lab.workbook(model, previews=list(points)).json()["report"],
                   lab.workbook(model, run_ids=list(sheets)).json()["report"]):
        assert np.asarray(observed(report)) == pytest.approx(np.asarray(observed(first)), rel=1e-9)
        same(report, expected)
    if model == "Arrhenius":
        for selection in (runs, list(sheets)):
            group, = lab.matrix(selection).json()["kinetic_groups"]
            assert (group["ea_kj_mol"], group["ea_ci95_kj_mol"]) == (expected["Ea_kj_mol"], expected["Ea_ci95_kj_mol"])


def test_known_activation_energy(lab):
    runs = lab.imported(lab.sample(), [(c, curve(c)) for c in TEMPS])
    assert numbers(lab.compare(runs).json())["Ea_kj_mol"] == pytest.approx(EA, rel=1e-5)


def test_mixed_plateau_is_refused_everywhere(lab):
    options = [KWW, KWW, {**KWW, "plateau_mode": "Fit"}]
    data = [(c, curve(c, plateau=.1)) for c in TEMPS[1:4]]
    runs = lab.imported(lab.sample(), data, options)
    sample = lab.sample()
    points, sheets = zip(*(lab.sheet(sample, c, g, o) for (c, g), o in zip(data, options)))
    for reply in (lab.compare(runs), lab.compare(list(sheets)), lab.workbook(run_ids=list(sheets)), lab.workbook(previews=list(points)),
                  lab.http.post("/api/figures/preview", json={"run_ids": runs, "composition": {"plot_type": "kinetics"}})):
        refused(reply, MIXED)
    # Each sample has its own line, so samples may differ.
    other = lab.imported(lab.sample(), data, [{**KWW, "plateau_mode": "Fit"}]*3)
    zero = lab.imported(lab.sample(), data)
    assert len(lab.compare(zero+other).json()["samples"]) == 2


def test_different_fixed_plateau_values_are_mentioned(lab):
    options = [{**KWW, "plateau_mode": "Fixed", "fixed_plateau_mpa": v} for v in (.1, .1, .12)]
    data = [(c, curve(c, plateau=.1)) for c in TEMPS[1:4]]
    runs = lab.imported(lab.sample(), data, options)
    sample = lab.sample()
    points, sheets = zip(*(lab.sheet(sample, c, g, o) for (c, g), o in zip(data, options)))
    for report in (lab.compare(runs).json(), lab.workbook(run_ids=list(sheets)).json()["report"],
                   lab.workbook(previews=list(points)).json()["report"]):
        assert "Fixed plateau values differ between these fits (0.1, 0.12 MPa)" in report["samples"][0]["warning"]
    shown = lab.workbook(previews=[{**p, "component": "characteristic"} for p in points], capture=True).json()["report"]
    saved = lab.workbook(run_ids=list(sheets), preview_id=shown["preview_id"], name="series").json()["report"]
    assert numbers(saved) == numbers(shown)
    assert "Fixed plateau" not in (lab.compare(runs[:2]).json()["samples"][0]["warning"] or "")


def test_one_sheet_fitted_twice_is_refused_everywhere(lab):
    sample = lab.sample()
    sheets = [lab.sheet(sample, c, curve(c), book=f"book-{c:g}")[1] for c in TEMPS[1:]]
    again = lab.sheet(sample, 140., curve(140.), {**KWW, "end_s": 900}, book="book-140")[1]
    for reply in (lab.compare([*sheets, again]), lab.workbook(run_ids=[*sheets, again]), lab.matrix([*sheets, again])):
        refused(reply, REPEATED)
    assert lab.compare([again, *sheets[1:]]).status_code == 200


def test_saved_lines_from_before_the_rules_keep_their_numbers(lab, monkeypatch):
    runs = lab.imported(lab.sample(), [(c, curve(c, plateau=.1)) for c in TEMPS[1:4]], [KWW, KWW, {**KWW, "plateau_mode": "Fit"}])
    settings = {"kinetic_model": "Arrhenius", "arrhenius_policy": MEAN, "windows": {}}
    with monkeypatch.context() as earlier:
        earlier.setattr("vitrifit2.comparison.check_series", lambda records: {})
        old = lab.post("/api/comparisons", name="old", run_ids=runs, mode="kinetics", pin_kinetics=True, settings=settings)["id"]
    stored = lab.store.get_comparison(old)
    opened = lab.http.get(f"/api/comparisons/{old}").json()
    note, = opened.pop("rule_notes")
    assert "different plateau policies" in note and opened == stored == lab.store.get_comparison(old)
    assert lab.http.get(f"/api/comparisons/{old}/kinetics.csv").status_code == 200
    copy = lab.post("/api/comparisons", name="copy", run_ids=runs, mode="kinetics", pin_kinetics=True, source_comparison_id=old, settings=settings)
    assert lab.store.get_comparison(copy["id"])["settings"]["project_report"] == stored["settings"]["project_report"]


@pytest.mark.parametrize("kelvin,celsius", [(393.25, 120.1), (393.15, 120.), (423.35, 150.2), (433, 159.85)])
def test_kelvin_replicates_share_the_celsius_temperature(lab, kelvin, celsius):
    sample = lab.sample()
    sheets = [lab.sheet(sample, celsius, curve(celsius))[1], lab.sheet(sample, kelvin, curve(celsius, 1.3), unit="K")[1],
              *(lab.sheet(sample, c, curve(c))[1] for c in TEMPS[3:])]
    report = lab.compare(sheets).json()["samples"][0]
    assert report["n_distinct_temperatures"] == 3
    assert report["temperature_means"][0]["temperature_c"] == celsius and report["temperature_means"][0]["n_replicates"] == 2


def test_matrix_keeps_methods_and_conditions_apart(lab):
    sample = lab.sample()
    zero = [lab.sheet(sample, c, curve(c, plateau=.1))[1] for c in TEMPS[1:4]]
    fit = [lab.sheet(sample, c, curve(c, plateau=.1), {**KWW, "plateau_mode": "Fit"})[1] for c in TEMPS[1:4]]
    groups = lab.matrix(zero+fit).json()["kinetic_groups"]
    assert sorted(len(g["included"]) for g in groups) == [3, 3]
    assert {g["config"]["plateau_mode"] for g in groups} == {"Zero", "Fit"}
