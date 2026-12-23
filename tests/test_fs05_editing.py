"""FS-05 CP2. What a person changes on the figure: legend place, curve look, axis limits. Plotted values stay."""
import copy
import re
from xml.etree import ElementTree

import numpy as np
import pytest

from tests.test_fs04_mechanical_transfer import sent, ws  # noqa: F401
from tests.test_fs04_publication import fig, panels, render  # noqa: F401
from tests.test_v2_figure_composer import fixture  # noqa: F401
from vitrifit2.figure_composer import normalize_design, render_composition
from vitrifit2.science import fit_saved_curve

PAGE = {"pub_preset": "Custom", "pub_w": 12., "pub_h": 9.}


@pytest.fixture
def fits(fixture):  # noqa: F811
    store = fixture[0]
    t = np.geomspace(.02, 300, 160)
    sample = store.create_sample(store.create_project("N"), "Film")
    curves = store.import_experiment(sample, "n.csv", b"n", [
        {"source_curve_id": str(c), "temperature_c": c, "time_s": t.tolist(), "modulus_mpa": np.exp(-t / tau).tolist()}
        for c, tau in ((100, 40), (120, 15), (140, 6))])["curve_ids"]
    return store, [fit_saved_curve(store, c, "Maxwell")["run_id"] for c in curves]


def calculated(runs, kind="relaxation", style=None, **panel):
    return {"columns": 1, "style": {**PAGE, **(style or {})}, "panels": [{"kind": kind, "run_ids": runs, **panel}]}


def studio(store, design):
    out = {}
    manifest = render_composition(store, design, "png", 300, preview=True, studio=out)[3]
    return out["geometry"], manifest["panels"]


def svg(store, design):
    return render_composition(store, design, "svg")[0].decode()


def drawn(store, design):
    root = ElementTree.fromstring(svg(store, design))
    axes = next(g for g in root.iter() if g.get("id") == "axes_1")
    for child in list(axes):  # plotted points only, the legend may grow with a name
        if child.get("id") == "legend_1":
            axes.remove(child)
    return [(e.get("d") or "", e.get("style") or "", e.get("x"), e.get("y")) for e in axes.iter() if e.tag.endswith(("path", "use"))]


@pytest.mark.parametrize("at", [[.1, .95], [.62, .4], [1.03, 1]])
def test_the_legend_goes_where_it_is_put(panels, at):  # noqa: F811
    p = {**panels[0], "legend": True, "legend_position": "custom", "legend_at": at}
    shown = {}
    render_composition(None, fig([p], **PAGE), "png", 300, preview=True, studio=shown)
    g = shown["geometry"][0]
    (left, top, right, bottom), legend = g["box"], g["legend"]
    assert abs((legend[0] - left) / (right - left) - at[0]) < .003 and abs((bottom - legend[1]) / (bottom - top) - at[1]) < .003
    assert legend[2] <= 1 and legend[3] <= 1


@pytest.mark.parametrize("at", [None, [1], [.1, 5], ["a", 0], [True, float("nan")]])
def test_a_legend_without_a_usable_place_is_refused(panels, at):  # noqa: F811
    with pytest.raises(ValueError):
        normalize_design(fig([{**panels[0], "legend_position": "custom", "legend_at": at}], **PAGE))


def test_regions_lie_on_the_drawn_parts(panels):  # noqa: F811
    shown = {}
    render_composition(None, fig(panels, pub_w=17.78, pub_h=13.5), "png", 300, preview=True, studio=shown)
    for g, p in zip(shown["geometry"], panels):
        left, top, right, bottom = g["box"]
        assert g["axes"]["x"][1] >= bottom - .02 and g["axes"]["y1"][2] <= left + .02
        assert [c["index"] for c in g["curves"]] == [i for i, t in enumerate(p["snapshot"]["traces"]) if t["visible"]]
        for c in g["curves"]:
            if "box" in c:
                assert left <= c["box"][0] < c["box"][2] <= right
                continue
            found = np.array([v for v in c["points"] if v])
            assert len(found) and (found[:, 0] > left - .01).all() and (found[:, 0] < right + .01).all()
    # A curve point is reported where its value belongs on the axis.
    trace, g = panels[1]["snapshot"]["traces"][0], shown["geometry"][1]
    top = max(range(len(trace["y"])), key=lambda i: trace["y"][i])
    y = g["box"][3] - (trace["y"][top] / 1e6 - g["y1"]["min"]) / (g["y1"]["max"] - g["y1"]["min"]) * (g["box"][3] - g["box"][1])
    assert abs(min(v[1] for v in g["curves"][0]["points"] if v) - y) < .004


def test_calculated_curves_take_a_look_and_a_name_without_moving(fits):
    store, runs = fits
    plain = calculated(runs, style={"pub_text_mode": "scientific"})
    (g,), _ = studio(store, plain)
    assert [c["text"] for c in g["curves"]] == ["Film · 100 °C", "Film · 120 °C", "Film · 140 °C"]
    look = {"sources": runs, "items": [{"index": 1, "name": g["curves"][1]["name"], "label": "T_{g} film", "color": "#aa0000", "marker": "diamond", "size": 5}]}
    changed = {**plain, "panels": [{**plain["panels"][0], "curve_styles": look}]}
    text = re.sub("<!--.*?-->", "", svg(store, changed), flags=re.S)
    assert "#aa0000" in text and "Film · 120 °C" not in text and ">g</tspan>" in text and "_{" not in text.replace("G_{", "")
    before, after = drawn(store, plain), drawn(store, changed)
    assert [(x, y) for _, _, x, y in before if x] == [(x, y) for _, _, x, y in after if x]


@pytest.mark.parametrize("item", [{"dash": "solid"}, {"marker": "none"}])
def test_measured_points_are_never_joined_or_hidden(fits, item):
    store, runs = fits
    (g,), _ = studio(store, calculated(runs))
    look = {"sources": runs, "items": [{"index": 0, "name": g["curves"][0]["name"], **item}]}
    with pytest.raises(ValueError, match="need a marker"):
        svg(store, calculated(runs, curve_styles=look))


def test_settings_never_move_to_another_curve(fits):
    store, runs = fits
    (g,), _ = studio(store, calculated(runs))
    look = {"sources": runs, "items": [{"index": 0, "name": g["curves"][0]["name"], "label": "Reference"}]}
    assert "Reference" in svg(store, calculated(runs, curve_styles=look))
    assert "Reference" not in svg(store, calculated(runs[1:], curve_styles=look))
    assert "Reference" not in svg(store, calculated(runs[::-1], curve_styles=look))
    look["items"][0]["name"] = "Another curve"
    _, (entry,) = studio(store, calculated(runs, curve_styles=look))
    assert any("are not used because this curve has changed" in n for n in entry["disclosures"])


def test_calculated_axis_limits_follow_the_unit_and_name_hidden_points(fits):
    store, runs = fits
    axis = {"x": {"unit": "s", "title": "Hold time", "rangeMode": "manual", "min": 6, "max": 60}}
    (g,), (entry,) = studio(store, calculated(runs, axis_settings=axis))
    assert [g["x"]["min"], g["x"]["max"]] == [6, 60] and g["titles"]["x"] == "Hold time"
    assert any("outside the manual X limits" in n for n in entry["disclosures"])
    (g,), _ = studio(store, calculated(runs, axis_settings=axis, time_unit="min"))
    assert np.allclose([g["x"]["min"], g["x"]["max"]], [.1, 1])
    y = {"y1": {"unit": "1", "rangeMode": "manual", "min": .2, "max": .8}}
    (g,), (entry,) = studio(store, calculated(runs, axis_settings=y, modulus="absolute"))
    assert g["y1"]["unit"] == "MPa" and any("not used on an axis in MPa" in n for n in entry["disclosures"])


@pytest.mark.parametrize("kind", ["relaxation", "kinetics"])
def test_annotations_on_calculated_panels(fits, kind):
    store, runs = fits
    design = calculated(runs, kind)
    (g,), _ = studio(store, design)
    middle = [(g[k]["min"] * g[k]["max"]) ** .5 if g[k]["scale"] == "log" else (g[k]["min"] + g[k]["max"]) / 2 for k in ("x", "y1")]
    note = {"id": "t", "type": "text", "space": "data", "x": middle[0], "y": middle[1], "xUnit": g["x"]["unit"], "yUnit": g["y1"]["unit"], "text": "onset"}
    design["panels"][0]["annotations"] = [note]
    out = {}
    content, _, saved, manifest = render_composition(store, design, "svg", studio=out)
    assert 'id="annotation-a-t"' in content.decode() and out["geometry"][0]["box"] == g["box"]
    assert saved["panels"][0]["annotations"][0]["text"] == "onset" and not manifest["panels"][0].get("disclosures")
    again = render_composition(store, copy.deepcopy(saved), "svg")[0].decode()
    assert re.sub(r"[mp][0-9a-f]{10}|<dc:date>.*?</dc:date>", "", again) == re.sub(r"[mp][0-9a-f]{10}|<dc:date>.*?</dc:date>", "", content.decode())


def test_a_plain_calculated_panel_records_nothing_new(fits):
    store, runs = fits
    panel = normalize_design(calculated(runs))["panels"][0]
    assert not {"curve_styles", "axis_settings", "annotations", "legend_at"} & set(panel)
