"""FS-05 CP1. One answer whatever was drawn before, the same source check on every export, no whisker without an SD."""
import copy
import json
import re

import numpy as np
import pytest
from fastapi.testclient import TestClient
from matplotlib.figure import Figure

from tests.test_fs01_figures import panel
from tests.test_fs04_mechanical_transfer import sent, ws  # noqa: F401
from tests.test_fs04_publication import fig, panels, render  # noqa: F401
from tests.test_v2_figure_composer import fixture  # noqa: F401
from vitrifit2 import api, figure_text
from vitrifit2.figure_composer import render_composition
from vitrifit2.persistence import VitriFitStore
from vitrifit2.science import fit_saved_curve
from vitrifit_dma import figures

FORMATS = ("svg", "pdf", "png", "tiff")


def drawn_symbols(svg):
    return re.findall("[⋒⋓]", re.sub(r"<metadata>.*?</metadata>|<!--.*?-->", "", svg.decode(), flags=re.S))


def clear():
    for cached in (figure_text._drawn, figure_text._wrong_in_formula, figure_text._characters):
        cached.cache_clear()


@pytest.mark.parametrize("calculated_first", [True, False])
def test_the_character_check_does_not_depend_on_what_was_drawn_before(fixture, panels, calculated_first):  # noqa: F811
    store, font = fixture[0], "DejaVu Sans Mono"
    t = np.geomspace(.02, 300, 160)
    curve = store.import_experiment(store.create_sample(store.create_project("N"), "$⋒$"), "n.csv", b"n", [
        {"source_curve_id": "0", "temperature_c": 120, "time_s": t.tolist(), "modulus_mpa": np.exp(-t / 9).tolist()}])["curve_ids"][0]
    plain = {"kind": "relaxation", "run_ids": [fit_saved_curve(store, curve, "Maxwell")["run_id"]], "legend": True}
    next(g for g in panels[2]["snapshot"]["traces"] if g["role"] == "group")["label"] = "B_{⋒}"

    def calculated():
        svg = render_composition(store, {"columns": 1, "style": {"pub_relfont_family": font}, "panels": [plain]}, "svg")[0]
        assert drawn_symbols(svg) == ["⋒"]

    def scientific():
        with pytest.raises(ValueError, match="cannot draw ⋒"):
            render(fig([panels[2]], pub_relfont_family=font))

    clear()
    for step in ((calculated, scientific) if calculated_first else (scientific, calculated)) * 2:
        step()
    clear()


@pytest.fixture
def client(tmp_path):
    store = VitriFitStore(tmp_path)
    api.app.dependency_overrides[api.get_store] = lambda: store
    yield TestClient(api.app), (store,)
    api.app.dependency_overrides.pop(api.get_store)


def notices(reply):
    return json.loads(reply.headers.get("X-VitriFit-Notices", "[]"))


@pytest.mark.parametrize("fmt", FORMATS)
def test_every_export_reports_the_same_warnings_as_the_preview(client, fmt):
    http, _ = client
    design = {"columns": 1, "style": {"pub_preset": "Custom", "pub_w": 9., "pub_h": 8.}, "panels": [copy.deepcopy(panel())]}
    seen = http.post("/api/figure-compositions/preview", json=design)
    assert seen.status_code == 200 and notices(seen)
    draft = http.post(f"/api/figure-compositions/export?fmt={fmt}", json=design)
    assert draft.status_code == 200 and notices(draft) == notices(seen)
    saved = http.post("/api/figure-compositions", json={**design, "name": "n"}).json()
    again = http.get(f"/api/figure-compositions/{saved['id']}/export?fmt={fmt}")
    assert notices(again) == notices(seen)


def test_an_edited_request_is_marked_on_export(client):
    http, (store, *_) = client
    from tests.test_fs03_figure_records import pinned
    design = pinned(store)
    p = design["panels"][0]
    assert not any("saved source" in n for n in notices(http.post("/api/figure-compositions/export?fmt=svg", json=design)))
    p["snapshot"]["traces"][0]["y"][3] *= 1.5
    reply = http.post("/api/figure-compositions/export?fmt=svg", json=design)
    assert reply.status_code == 200 and any("Does not match its saved source" in n for n in notices(reply))


def whiskers(ax):
    """(caps, stems) drawn by the error bars of a plot."""
    caps = stems = 0
    for c in ax.containers:
        if not hasattr(c, "has_yerr"):
            continue
        _, cap, stem = c.lines
        caps += sum(len(k.get_xdata()) for k in cap)
        stems += sum(len(s.get_segments()) for s in stem)
    return caps, stems


@pytest.mark.parametrize("values, expected", [([2.], (0, 0)), ([2., 2.], (2, 1)), ([1., 3.], (2, 1))])
def test_standalone_studio_plots_draw_a_whisker_only_with_an_sd(values, expected):
    f = {**figures.DEFAULT_FORMAT, **figures.DEFAULT_TENSILE_FORMAT, "summary_show_groups": True, "bar_property": "tensile_strength"}
    def item(q, v, **k): return {"quantity": q, "valid": True, "value": v, "unit": "", **k}
    samples = [{"sample_id": str(i), "label": str(i), "trace": {}, "analysis": {"items": [
        item("tan_delta_peak_temperature", 100 + v, peak_value=1.), item("crosslink_density", 10 * v),
        *(item(q, v) for q, _ in figures.T2_PANELS)]}} for i, v in enumerate(values)]
    groups = [{"name": "G", "members": [s["sample_id"] for s in samples]}]
    axes = dict(zip("abcd", Figure().subplots(1, 4)))
    figures._f4(axes, f, samples, groups)
    assert [whiskers(axes[k]) for k in "ab"] == [expected] * 2
    axes = dict(zip("abcd", Figure().subplots(1, 4)))
    figures._t2(axes, f, samples, groups)
    assert [whiskers(axes[k]) for k in "abcd"] == [expected] * 4
    ax = Figure().subplots()
    figures._t4(ax, f, samples, groups)
    assert whiskers(ax) == expected and ax.patches[0].get_height() == pytest.approx(np.mean(values) * figures._t2_scale("tensile_strength", f))


def test_calculated_figures_name_excluded_points_in_preview_and_export(fixture):  # noqa: F811
    store = fixture[0]
    t = np.geomspace(.02, 300, 160)
    sample = store.create_sample(store.create_project("N"), "Film")
    curves = store.import_experiment(sample, "n.csv", b"n", [
        {"source_curve_id": str(c), "temperature_c": c, "time_s": t.tolist(), "modulus_mpa": np.exp(-t / tau).tolist()}
        for c, tau in ((100, 40), (120, 15), (140, 6), (160, 2.5))])["curve_ids"]
    runs = [fit_saved_curve(store, c, "Maxwell")["run_id"] for c in curves]
    design = {"columns": 1, "panels": [{"kind": "kinetics", "run_ids": runs, "windows": {sample: [110, 170]}}]}
    api.app.dependency_overrides[api.get_store] = lambda: store
    try:
        http = TestClient(api.app)
        seen = http.post("/api/figure-compositions/preview", json=design)
        assert seen.status_code == 200, seen.text
        assert any("Excluded from the fit: 100" in n for n in notices(seen))
        saved = http.post("/api/figure-compositions", json={**design, "name": "n"}).json()
        assert notices(http.get(f"/api/figure-compositions/{saved['id']}/export?fmt=svg")) == notices(seen)
    finally:
        api.app.dependency_overrides.pop(api.get_store)
