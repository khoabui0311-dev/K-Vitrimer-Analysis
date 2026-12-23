"""FS-05 CP5. What an exported file contains is stated and measured. Stored values and older exports do not change."""
import re
import zlib
from xml.etree import ElementTree

import numpy as np
import pytest

from tests.test_fs03_figure_records import client  # noqa: F401
from tests.test_fs04_mechanical_transfer import sent, ws  # noqa: F401
from tests.test_fs04_publication import fig, panels  # noqa: F401
from tests.test_fs05_editing import calculated, fits  # noqa: F401
from tests.test_fs05_layout import NS, PAGE, group, look, svg, words
from tests.test_v2_figure_composer import fixture  # noqa: F401
from vitrifit2 import figure_export
from vitrifit2.figure_composer import render_composition
from vitrifit2.mechanical_panel import coordinates_digest


def rule(design, name, store=None):
    return next(c for c in look(design, store)[1] if c["rule"] == name)


def dense(panel, n=20001):
    """A smooth curve with many points in panel (b), as an instrument exports it."""
    t = panel["snapshot"]["traces"][0]
    x = np.linspace(0, 1.4, n)
    t.update(rows=list(range(2, n + 2)), x=x.tolist(), y=(8e6 * (1 - np.exp(-6 * x)) + 1e5 * np.sin(40 * x)).tolist())
    t["pin"].update(points=n, sent_sha256=coordinates_digest(t))
    return panel


def curve(root, axes, color):
    paths = [p.get("d") for p in group(root, axes).iter(NS + "path") if color.lower() in (p.get("style") or "").lower() and "fill: none" in p.get("style")]
    return np.array([(float(a), float(b)) for a, b in re.findall(r"[ML] (-?[\d.]+) (-?[\d.]+)", max(paths, key=len))])


def distance(points, line):
    """Largest distance of the points from the drawn line."""
    a, b = line[:-1], line[1:]
    d = b - a
    worst = 0
    for p in points:
        i = np.searchsorted(line[:, 0], p[0])
        part = slice(max(0, i - 3), i + 3)
        s = np.clip(((p - a[part]) * d[part]).sum(1) / np.maximum((d[part] ** 2).sum(1), 1e-30), 0, 1)
        worst = max(worst, np.hypot(*(a[part] + s[:, None] * d[part] - p).T).min())
    return worst


def test_thinning_of_long_lines_is_stated_and_measured(panels):  # noqa: F811
    p = dense(panels[1])
    p["snapshot"]["traces"] = p["snapshot"]["traces"][:1]
    p["snapshot"]["traces"][0]["marker"] = "none"
    color = p["snapshot"]["traces"][0]["color"]
    short = curve(svg(fig([p], **PAGE)), "axes_1", color)
    full = curve(svg(fig([p], **PAGE, pub_all_vertices=True)), "axes_1", color)
    said = rule(fig([p], **PAGE), "line vertices")
    assert said["status"] == "INFO" and f"{len(short):,} of 20,001" in said["detail"], (len(short), said)
    assert len(full) == 20001 and distance(full[::5], short) < .2  # pt
    assert "every point" in rule(fig([p], **PAGE, pub_all_vertices=True), "line vertices")["detail"]


def test_stated_vertices_match_the_file_on_linear_log_and_right_axes(panels):  # noqa: F811
    curves = panels[1]["snapshot"]["traces"]
    panels[1]["snapshot"]["traces"] = [t for t in curves if t["role"] == "signal"][:2]  # the note names four curves
    design = fig(panels[:2], **PAGE)
    assert design["panels"][0]["snapshot"]["axes"]["y1"]["scale"] == "log"
    root, said = svg(design), rule(design, "line vertices")["detail"]
    found = []
    for i, p in enumerate(panels[:2]):
        for t in p["snapshot"]["traces"]:
            if t["role"] == "signal":
                axes = "axes_3" if t["axis"] == "y2" else f"axes_{i + 1}"
                found.append((f"({'ab'[i]})", len(curve(root, axes, t["color"])), len(t["x"])))
    assert len(found) >= 3
    for where, written, points in found:
        assert written == points or f"{where} {written:,} of {points:,}" in said, (found, said)


def test_svg_text_as_outlines_draws_the_same_figure(panels):  # noqa: F811
    normal, outlined = svg(fig(panels, **PAGE)), svg(fig(panels, **PAGE, pub_svg_outlines=True))
    assert words(normal) and not words(outlined)
    names = {t["color"].lower() for p in panels for t in p["snapshot"]["traces"]}
    lines = lambda root: sorted(e.get("d") for e in root.iter(NS + "path") if any(n in (e.get("style") or "").lower() for n in names) and "fill: none" in e.get("style"))
    assert len(lines(normal)) >= 4 and lines(normal) == lines(outlined)
    details = [rule(fig(panels, **PAGE, **extra), "text in files")["detail"] for extra in ({}, {"pub_svg_outlines": True})]
    assert "not part of the file" in details[0] and "cannot be searched" in details[1]
    with pytest.raises(ValueError):
        render_composition(None, fig(panels, **PAGE, pub_svg_outlines=1), "svg")


def test_formatted_svg_labels_read_in_order_and_do_not_move(panels):  # noqa: F811
    typed = ["<i>E</i>_{a} = 3 <i>E</i>_{b}", "<i>σ</i>_{max}^{2} for Film <A>", "x^{−1} & y"]  # the unit is added to each
    for p, title in zip(panels, typed):
        p["snapshot"]["axes"]["y1"]["title"] = title
    design = fig(panels[:3], **PAGE, pub_text_mode="scientific")
    seen, original = [], figure_export.readable_text

    def keep(svg):
        seen.append(svg)
        return original(svg)
    with pytest.MonkeyPatch.context() as m:
        m.setattr(figure_export, "readable_text", keep)
        content = render_composition(None, design, "svg")[0]
    after = ["".join(t.itertext()) for t in ElementTree.fromstring(content).iter(NS + "text")]
    for text in ("Ea = 3 Eb", "σmax2 for Film <A>", "x−1 & y"):
        assert any(a.startswith(text) for a in after), after
    before = [re.sub(r"\n\s*", "", "".join(t.itertext())).replace("\xa0", " ") for t in ElementTree.fromstring(seen[0]).iter(NS + "text")]
    assert not any(b.startswith("Ea = 3 Eb") for b in before)
    spans = lambda svg: sorted((s.text.replace("\xa0", " "), sorted(s.attrib.items())) for s in ElementTree.fromstring(svg).iter(NS + "tspan"))
    assert spans(content) == spans(seen[0])
    rest = lambda svg: re.sub(rb"<text.*?</text>", b"", svg, flags=re.S)
    assert rest(content) == rest(seen[0])


def test_points_outside_the_limits_are_counted(panels):  # noqa: F811
    assert rule(fig(panels, **PAGE), "data inside the axes")["status"] == "PASS"
    t = panels[1]["snapshot"]["traces"][0]
    panels[1]["snapshot"]["axes"]["x"].update(rangeMode="manual", min=0, max=20)
    found = rule(fig(panels, **PAGE), "data inside the axes")
    hidden = sum(v * 100 > 20 for v in t["x"])
    assert found["status"] == "WARN" and f"(b) {hidden} of {len(t['x'])}" in found["detail"]


def test_group_sizes_are_listed_for_the_caption(panels):  # noqa: F811
    stat = next(p for p in panels if p["snapshot"]["kind"] == "Statistics")
    said = rule(fig([stat], **PAGE), "n and SD")
    for t in stat["snapshot"]["traces"]:
        assert f"n = {t['stats']['n']}" in said["detail"]
    assert not [c for c in look(fig(panels[1:2], **PAGE))[1] if c["rule"] == "n and SD"]


def test_calculated_figures_get_the_same_rows(fits):  # noqa: F811
    store, runs = fits
    rows = {c["rule"]: c["status"] for c in look(calculated(runs, "kinetics"), store)[1]}
    assert rows["data inside the axes"] == "PASS" and rows["line vertices"] == rows["text in files"] == "INFO"
    zoomed = calculated(runs, "relaxation", axis_settings={"x": {"unit": "s", "title": "Time", "rangeMode": "manual", "min": 6, "max": 60}})
    assert rule(zoomed, "data inside the axes", store)["status"] == "WARN"
