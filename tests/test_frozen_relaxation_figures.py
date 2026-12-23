"""Figures saved by the real frozen #45 code open, export and carry their label. Synthetic data only."""
import json
import math
import sqlite3
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from matplotlib.figure import Figure

from can_relax.core.qualification import SHORT_NOTE
from vitrifit2 import comparison, kinetic_provenance, publication_export
from vitrifit2.api import app, get_store
from vitrifit2.persistence import VitriFitStore

LIBRARY = Path(__file__).parent / "fixtures/relaxation_saved_by_frozen45/library.zip"
LEGACY = "legacy_mode_resolution_unverified"
KINDS = ("dual", "single", "prony")


def records(folder):
    """Every stored row, so that any rewrite is noticed. Opening may add empty tables."""
    with sqlite3.connect(folder / "vitrifit.sqlite3") as db:
        tables = [name for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        return {name: sorted(map(repr, db.execute(f'SELECT * FROM "{name}"'))) for name in tables}


@pytest.fixture
def frozen(tmp_path):
    with zipfile.ZipFile(LIBRARY) as archive:
        archive.extractall(tmp_path)
    before = records(tmp_path)
    store = VitriFitStore(tmp_path)
    app.dependency_overrides[get_store] = lambda: store
    yield TestClient(app), json.loads((tmp_path / "index.json").read_text()), lambda: {k: v for k, v in records(tmp_path).items() if k in before} == before
    app.dependency_overrides.clear()


@pytest.fixture
def drawn(monkeypatch):
    """Notes per axes and measured points on each figure, read from the figure itself."""
    figures, real = [], Figure.savefig

    def savefig(fig, *args, **kwargs):
        figures.append([[SHORT_NOTE in [t.get_text() for t in ax.texts],
                         [y for c in ax.collections for _, y in c.get_offsets().tolist()]] for ax in fig.axes])
        return real(fig, *args, **kwargs)
    monkeypatch.setattr(Figure, "savefig", savefig)
    return figures


@pytest.fixture
def no_regression(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("A saved regression must not be calculated again")
    monkeypatch.setattr(kinetic_provenance, "compare_records", refuse)
    monkeypatch.setattr(comparison, "fit_arrhenius", refuse)
    monkeypatch.setattr(publication_export, "kinetic_inputs", refuse)


@pytest.mark.parametrize("source", ["direct", "comparison"])
@pytest.mark.parametrize("kind", KINDS)
def test_saved_kinetic_figure_opens_and_exports_unchanged(frozen, drawn, no_regression, kind, source):
    client, index, unchanged = frozen
    key, runs = index[kind]["figures"][source], index[kind]["runs"]
    stored = client.get(f"/api/figures/{key}").json()["composition"]
    assert "exploratory_run_ids" not in stored and "unqualified" not in stored["kinetic_report"]["eligibility"]
    for query in ("fmt=svg&dpi=300&inline=true", "fmt=svg&dpi=300", "fmt=png&dpi=300", "fmt=pdf&dpi=300"):
        response = client.get(f"/api/figures/{key}/export?{query}")
        assert response.status_code == 200, response.text
    points = [math.log(o["tau_s"]) for s in stored["kinetic_report"]["samples"] for o in s["observations"]]
    for figure in drawn:
        note, ordinates = figure[0]
        assert note == (kind == "dual") and ordinates == pytest.approx(points)
    eligibility = client.get(f"/api/figures/{key}/eligibility").json()
    assert eligibility["included_run_ids"] == runs
    assert [(r["run_id"], r["reason"]) for r in eligibility["unqualified"]] == ([(r, LEGACY) for r in runs] if kind == "dual" else [])
    assert client.get(f"/api/figures/{key}").json()["composition"] == stored
    assert unchanged()


@pytest.mark.parametrize("kind", KINDS)
def test_other_saved_figures_still_export(frozen, drawn, kind):
    client, index, unchanged = frozen
    figures = index[kind]["figures"]
    assert client.get(f"/api/figures/{figures['eyring']}/export?fmt=svg&dpi=300").status_code == 200
    assert client.get(f"/api/figure-compositions/{figures['panels']}/export?fmt=svg&dpi=300").status_code == 200
    assert [[note for note, _ in figure] for figure in drawn] == [[kind == "dual"], [kind == "dual"]*2]
    assert unchanged()


def test_an_explicit_empty_choice_is_not_a_missing_one(frozen):
    """No recorded choice replays the saved figure. An empty choice leaves unqualified fits out."""
    client, index, _ = frozen
    dual, single = index["dual"], index["single"]

    def preview(source, **extra):
        return client.post("/api/figures/preview", json=dict(run_ids=source["runs"], composition=dict(
            plot_type="kinetics", source_figure_id=source["figures"]["direct"], **extra)))
    for extra in ({}, {"exploratory_run_ids": []}, {"exploratory_run_ids": dual["runs"][:2]}):
        assert preview(dual, **extra).status_code == 422
    assert preview(dual, exploratory_run_ids=dual["runs"]).status_code == 200
    assert preview(single).status_code == preview(single, exploratory_run_ids=[]).status_code == 200
    for extra in ({}, {"exploratory_run_ids": []}):                   # a new figure without a source
        body = dict(run_ids=dual["runs"], composition=dict(plot_type="kinetics", **extra))
        assert client.post("/api/figures/preview", json=body).status_code == 422
