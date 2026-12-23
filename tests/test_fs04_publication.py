"""FS-04. Annotations, typography, layout and preflight of transferred figures."""
import copy
import io
import re
import warnings
import zlib
from xml.etree import ElementTree

import pytest
from matplotlib import rc_context
from matplotlib.backends.backend_svg import FigureCanvasSVG
from matplotlib.collections import LineCollection
from matplotlib.figure import Figure
from fastapi.testclient import TestClient
from PIL import Image, ImageChops

from tests.test_fs04_mechanical_transfer import sent, ws  # noqa: F401
from vitrifit2 import api, figure_annotations, figure_layout, figure_text
from vitrifit2.figure_composer import normalize_design, render_composition
from vitrifit2.mechanical_panel import draw_statistics

NEW = {"pub_preset": "Custom", "pub_w": 17.78, "pub_h": 13., "pub_text_mode": "scientific"}


@pytest.fixture
def panels(ws):  # noqa: F811
    parts = [sent(ws, "F1")[0], sent(ws, "T1")[0], sent(ws, "T4", bar_property="tensile_strength")[0], sent(ws, "F4")[0]]
    return [{"kind": "snapshot", "snapshot": copy.deepcopy(t["panels"][0]), "legend": False} for t in parts]


def fig(panels, **style):
    return {"columns": min(2, len(panels)), "style": {**NEW, **style}, "panels": panels}


def render(design, fmt="svg", studio=None):
    content, _, clean, manifest = render_composition(None, design, fmt, studio=studio)
    return content, clean, manifest


def note(kind, **k):
    return {"id": k.pop("id", "n1"), "type": kind, "space": "data", **k}


def points(root, gid):
    group = next(g for g in root.iter() if g.get("id") == gid)
    path = next(e.get("d") for e in group.iter() if e.tag.endswith("path"))
    return [(float(x), float(y)) for x, y in re.findall(r"[ML] (-?[\d.]+) (-?[\d.]+)", path)]


def ticks(root, axis, name):
    """(value, position) read from the drawn tick labels of one plot area."""
    group = next(g for g in root.iter() if g.get("id") == name)
    out = []
    for g in group.iter():
        if re.fullmatch(axis + r"tick_\d+", g.get("id") or ""):
            use = next((e for e in g.iter() if e.tag.endswith("use")), None)
            text = "".join(t for e in g.iter() for t in [e.text or ""] if t.strip() and not e.tag.endswith("style"))
            if use is not None and re.fullmatch(r"[−\d.]+", text.strip()):
                out.append((float(text.strip().replace("−", "-")), float(use.get(axis))))
    return out


def place(value, marks):
    (v0, p0), (v1, p1) = marks[0], marks[-1]
    return p0 + (value - v0) / (v1 - v0) * (p1 - p0)


def test_annotation_positions_match_the_drawn_ticks(panels):
    p = panels[1]
    p["annotations"] = [note("vline", id="v", x=62.5), note("hline", id="h", y=5000, yUnit="kPa"),
                        note("arrow", id="a", x=100, y=9.5, x2=66, y2=10.1),
                        {"id": "f", "type": "hline", "space": "axes", "y": .25}]
    root = ElementTree.fromstring(render(fig([p]))[0])
    x, y = ticks(root, "x", "axes_1"), ticks(root, "y", "axes_1")
    assert points(root, "annotation-a-v")[0][0] == pytest.approx(place(62.5, x), abs=.02)
    assert points(root, "annotation-a-h")[0][1] == pytest.approx(place(5, y), abs=.02)
    tail = points(root, "annotation-a-a")[0]
    assert tail == pytest.approx((place(100, x), place(9.5, y)), abs=.05)
    box = [q for q in points(root, "patch_2")]
    top, bottom = min(q[1] for q in box), max(q[1] for q in box)
    assert points(root, "annotation-a-f")[0][1] == pytest.approx(bottom - .25 * (bottom - top), abs=.02)


def test_right_axis_and_log_axis(panels):
    p = panels[0]
    p["annotations"] = [note("hline", id="r", axis="y2", y=.5), note("hline", id="l", y=100)]
    studio = {}
    root = ElementTree.fromstring(render(fig([p]), studio=studio)[0])
    right = ticks(root, "y", "axes_2") or ticks(root, "y", "axes_1")
    assert points(root, "annotation-a-r")[0][1] == pytest.approx(place(.5, right), abs=.02)
    g = studio["geometry"][0]
    assert g["y1"]["scale"] == "log" and g["y2"]["min"] == 0 and g["x"]["unit"] == "°C"


def test_annotations_never_change_data_limits_or_plot_area(panels):
    before, after = {}, {}
    _, plain, m0 = render(fig(copy.deepcopy(panels)), "png", before)
    for p in panels:
        p["annotations"] = [note("text", x=1, y=0.9, text="A long remark that reaches far beyond the plot area", size=20),
                            {"id": "t2", "type": "text", "space": "axes", "x": 1, "y": 1, "text": "corner"}]
    _, noted, m1 = render(fig(panels), "png", after)
    assert before["geometry"] == after["geometry"]
    assert [p["snapshot"] for p in plain["panels"]] == [p["snapshot"] for p in noted["panels"]]
    assert [p["sources"] for p in m0["panels"]] == [p["sources"] for p in m1["panels"]]
    assert "annotations" not in plain["panels"][0] and len(m1["panels"][0]["annotations"]) == 2


def test_group_axis_title_is_drawn(panels):
    panels[2]["snapshot"]["axes"]["x"]["title"] = "Cure <i>t</i>^{2}"
    content = render(fig([panels[2]]))[0]
    assert b"Cure" in content and b"^{2}" not in content.split(b"</metadata>")[1].replace(b"<!--", b"\0").split(b"\0")[0]


def test_annotation_outside_the_limits_is_reported(panels):
    panels[1]["annotations"] = [note("text", x=900, y=1, text="far")]
    content, _, manifest = render(fig([panels[1]]))
    assert b"annotation-a-n1" not in content
    assert any("“far” lies outside" in d for d in manifest["panels"][0]["disclosures"])


@pytest.mark.parametrize("bad", [
    {"type": "circle", "x": 1, "y": 1}, {"type": "text", "x": 1, "y": 1, "text": " "}, {"type": "hline", "y": float("nan")},
    {"type": "hline"}, {"type": "text", "x": 1, "y": 1, "text": "a", "axis": "y2"}, {"type": "text", "x": 1, "y": 1, "text": "a", "size": 90},
    {"type": "vline", "x": 1.5, "space": "axes"}, {"type": "vline", "x": 1, "space": "page"}, {"type": "vline", "x": True},
    {"type": "vline", "x": 1, "color": "red"}, {"type": "vline", "x": 1, "id": "a b"}])
def test_invalid_annotations_are_refused(panels, bad):
    panels[1]["annotations"] = [{"id": "n1", "space": "data", **bad}]
    with pytest.raises(ValueError):
        normalize_design(fig([panels[1]]))


def test_two_annotations_cannot_share_a_name(panels):
    panels[1]["annotations"] = [note("vline", x=1), note("vline", x=2)]
    with pytest.raises(ValueError, match="distinct"):
        normalize_design(fig([panels[1]]))


@pytest.mark.parametrize("text,expected", [
    ("<i>T</i>_{α} (°C)", r"$\mathit{T}_{α}$ (°C)"), ("10^{-3} $x_1$", r"10$^{−3}$ \$x_1\$"),
    ("a_b ^ c", "a_b ^ c"), ("m_{a b}", r"m$_{a\ b}$"), ("50%^{#}", r"50%$^{\#}$")])
def test_markup(text, expected):
    assert figure_text.mathtext(text) == expected


@pytest.mark.parametrize("text", ["x^{a^b~c}", "_{'}", "<i>a_b</i>", "^{%$&}", "_{ }", "_{}", "<i></i>^{2}"])
def test_every_accepted_markup_can_be_drawn(panels, text):
    panels[1]["annotations"] = [{"id": "t", "type": "text", "space": "axes", "x": .5, "y": .5, "text": "a" + text}]
    assert render(fig([panels[1]]))[0].startswith(b"<?xml")


def test_backslash_in_markup_is_refused(panels):
    panels[1]["snapshot"]["axes"]["x"]["title"] = r"x_{\alpha}"
    with pytest.raises(ValueError, match="without a backslash"):
        render(fig([panels[1]]))


def test_legacy_figure_prints_markup_literally_with_old_settings(panels):
    panels[1]["snapshot"]["axes"]["x"]["title"] = "x_{1} $y$"
    legacy = fig([panels[1]])
    del legacy["style"]["pub_text_mode"]
    content, clean, _ = render(legacy)
    assert b"x_{1} $y$" in content and not set(clean["style"]) & {
        "pub_text_mode", "pub_panel_label", "pub_journal", "pub_margin_mm", "pub_axis_lw", "pub_panel_sz"}
    assert figure_text.settings("DejaVu Sans", False) == {"font.family": "DejaVu Sans", "axes.unicode_minus": False}


def test_missing_glyphs_stop_a_scientific_figure_and_replaced_ones_are_reported(panels):
    p = panels[1]
    p["snapshot"]["axes"]["x"]["title"] = "漢"
    with pytest.raises(ValueError, match="cannot draw 漢"):
        render(fig([p]))
    old = fig([p])
    del old["style"]["pub_text_mode"]
    for fmt in ("svg", "pdf", "png", "tiff"):
        with pytest.raises(ValueError, match="cannot draw 漢 correctly in this text. No available font can"):
            render(old, fmt)
    preview = render_composition(None, old, "png", preview=True)[3]
    assert any("export is refused" in d for d in preview["panels"][0]["disclosures"])
    p["snapshot"]["axes"]["x"]["title"] = "ᵃ"  # in DejaVu Sans only
    assert figure_text.check_glyphs([("ᵃ", False)], "STIXGeneral", True) == (["ᵃ"], [])
    p["snapshot"]["traces"][0]["label"] = "ᵃ curve"
    p.update(legend=True, annotations=[note("text", x=20, y=5, text="ᵃ note")])
    with warnings.catch_warnings():
        warnings.filterwarnings("error", message="Glyph")
        manifest = render(fig([p], pub_relfont_family="STIXGeneral"), "png")[2]
    assert any("another font" in d for d in manifest["panels"][0]["disclosures"])


def drawn_text(svg):
    """Text of an SVG without comments, where Matplotlib repeats what was typed."""
    return "".join(ElementTree.fromstring(re.sub(rb"<!--.*?-->", b"", svg, flags=re.S)).itertext())


@pytest.mark.parametrize("fmt", ["svg", "pdf", "png", "tiff"])
@pytest.mark.parametrize("text", ["<i>T</i> ⨋", "⨋ x_{2}", "⟂ x^{2}"])
def test_plain_character_beside_markup_is_never_replaced_by_a_placeholder(panels, fmt, text):
    symbol = next(c for c in text if c in "⨋⟂")
    p = panels[1]
    p["annotations"] = [{"id": "g", "type": "text", "space": "axes", "x": .5, "y": .5, "text": text}]
    with pytest.raises(ValueError, match=f"DejaVu Sans cannot draw {symbol} correctly in this text. Choose .*STIXGeneral"):
        render(fig([p]), fmt)
    content, _, manifest = render(fig([p], pub_relfont_family="STIXGeneral"), fmt)
    assert not any("another font" in d for d in manifest["panels"][0]["disclosures"])
    if fmt == "svg":
        assert symbol in drawn_text(content) and "¤" not in drawn_text(content)


def pictures(panel, text, fmt):
    panel["annotations"] = [{"id": "g", "type": "text", "space": "axes", "x": .5, "y": .5, "text": text}]
    content, _, manifest = render(fig([panel]), fmt)
    return content, " ".join(manifest["panels"][0]["disclosures"])


def test_replaced_character_is_drawn_and_reported_in_four_formats(panels):
    text = "<i>T</i>_{⨋}"  # scripts do have a second font
    svg, notice = pictures(panels[1], text, "svg")
    assert "⨋" in drawn_text(svg) and "¤" not in drawn_text(svg) and "lacks it: ⨋" in notice
    pdf, notice = pictures(panels[1], text, "pdf")
    streams = b"".join(zlib.decompress(m) for m in re.findall(rb"/FlateDecode.*?stream\r?\n(.*?)\r?\nendstream", pdf, re.S))
    assert re.search(rb"(?i)2a0b|uni2A0B|sumint", pdf + streams) and "lacks it: ⨋" in notice
    for fmt in ("png", "tiff"):
        image, notice = pictures(panels[1], text, fmt)
        placeholder, _ = pictures(panels[1], "<i>T</i>_{¤}", fmt)
        a, b = (Image.open(io.BytesIO(v)).convert("RGB") for v in (image, placeholder))
        assert ImageChops.difference(a, b).getbbox() and "lacks it: ⨋" in notice


def test_check_agrees_with_what_the_renderer_draws():
    for family in figure_text.BUNDLED:
        for symbol in "⨋⟂ₘᵃ漢α−→Å∫≤′ν":
            for text in (symbol + " x_{2}", "x_{%s}" % symbol, "<i>%s</i>" % symbol):
                for bold in (False, True):
                    _, missing = figure_text.check_glyphs([(text, bold)], family, True)
                    figure = Figure()
                    with rc_context(figure_text.settings(family, True)):
                        FigureCanvasSVG(figure)
                        figure_text.write(figure.text(.5, .5, "", fontweight="bold" if bold else "normal"), text, True)
                        out = io.BytesIO()
                        figure.savefig(out, format="svg")
                        if missing:
                            with pytest.raises(ValueError):
                                figure_text.refuse_dummies(figure.texts)
                        else:
                            figure_text.refuse_dummies(figure.texts)


def stored_symbols(content):
    """⋒ and ⋓ as text in an SVG, or as copied text (ToUnicode) in a PDF."""
    if content.startswith(b"%PDF"):
        streams = [zlib.decompressobj().decompress(s) for s in re.findall(rb"stream\r?\n(.*?)\r?\nendstream", content, re.S) if s[:1] == b"x"]
        found = b" ".join(s for s in streams if b"beginbfrange" in s or b"beginbfchar" in s).lower()
        return {c for c in "⋒⋓" if b"%04x" % ord(c) in found}
    drawn = re.sub(r"<metadata>.*?</metadata>|<!--.*?-->", "", content.decode(), flags=re.S)
    return set(re.findall("[⋒⋓]", drawn))


@pytest.mark.parametrize("form", ["%s", "%s x_{2}", "x_{%s}", "<i>%s</i>"])
@pytest.mark.parametrize("scientific", [True, False])
def test_double_union_and_intersection_have_the_right_shape_or_are_refused(panels, form, scientific):
    if not scientific and form != "%s":
        pytest.skip("literal text has one form")
    outcomes = {}
    for family, bold in [(f, False) for f in figure_text.BUNDLED] + [("STIXGeneral", True)]:
        for symbol, arch in (("⋒", True), ("⋓", False)):
            def picture(c, fmt):
                panels[1]["annotations"] = [{"id": "g", "type": "text", "space": "axes", "x": .5, "y": .3, "size": 30,
                                             "bold": bold, "text": form % c}] if c else []
                design = fig([panels[1]], pub_relfont_family=family)
                if not scientific:
                    del design["style"]["pub_text_mode"]
                content = render(design, fmt)[0]
                return Image.open(io.BytesIO(content)).convert("RGB") if fmt in ("png", "tiff") else content
            try:
                shown = picture(symbol, "png")
            except ValueError as error:
                assert f"cannot draw {symbol}" in str(error) and "DejaVu Sans" in str(error).split("Choose")[1]
                outcomes[family, bold] = "refused"
                for fmt in ("svg", "pdf", "tiff"):
                    with pytest.raises(ValueError, match=f"cannot draw {symbol}"):
                        picture(symbol, fmt)
                continue
            assert stored_symbols(picture(symbol, "svg")) == stored_symbols(picture(symbol, "pdf")) == {symbol}, (family, bold)
            assert ImageChops.difference(shown, picture(symbol, "tiff")).getbbox() is None
            # The outer edge of an arch sits low in the glyph, that of a cup sits high.
            ink = ImageChops.difference(shown, picture(None, "png")).convert("L").point(lambda v: 255 * (v > 60))
            left, top, right, bottom = ink.getbbox()
            side = (lambda n: (right - n, top, right, bottom)) if form == "x_{%s}" else (lambda n: (left, top, left + n, bottom))
            (_, t0, _, b0), (_, t1, _, b1) = ink.crop(side(25)).getbbox(), ink.crop(side(3)).getbbox()
            assert (t1 + b1 > t0 + b0) == arch, (family, bold, symbol)
            outcomes[family, bold] = "drawn"
    # Only the regular STIX face is swapped. Wherever mathtext takes it, as chosen or second font, the symbol is refused.
    assert outcomes["DejaVu Sans", False] == "drawn" and outcomes["STIXGeneral", False] == "refused"
    assert outcomes["STIXGeneral", True] == ("refused" if form == "<i>%s</i>" else "drawn")


@pytest.mark.parametrize("scientific", [True, False])
@pytest.mark.parametrize("where", ["no legend", "not listed", "hidden curve", "outside", "no right axis"])
def test_text_that_is_not_drawn_does_not_stop_export(panels, where, scientific):
    p = panels[1]
    p["legend"] = where != "no legend"
    curve = p["snapshot"]["traces"][0]
    if where == "outside":
        p["annotations"] = [note("text", x=1e6, y=1, text="漢")]
    elif where == "no right axis":
        p["snapshot"]["axes"]["y2"] = {**p["snapshot"]["axes"]["y1"], "title": "漢"}
    else:
        curve.update({"label": "漢", "visible": where != "hidden curve", "inLegend": where != "not listed"})
    design = fig([p])
    if not scientific:
        del design["style"]["pub_text_mode"]
    for fmt in ("svg", "pdf", "png", "tiff"):
        assert not any("cannot draw" in d for d in render(design, fmt)[2]["panels"][0]["disclosures"])
    if where in ("no legend", "not listed", "hidden curve"):  # the same label on the figure is refused
        p["legend"], curve["visible"], curve["inLegend"] = True, True, True
        with pytest.raises(ValueError, match="cannot draw 漢"):
            render(design)


def test_bars_draw_a_whisker_for_every_defined_sd_only(panels):
    p = panels[2]["snapshot"]
    base = next(t for t in p["traces"] if t["role"] == "group")
    groups = [([2.], None), ([2., 2.], 0.), ([1., 3.], 2 ** .5)]
    visible = [({**base, "label": str(i), "stats": {"n": len(v), "mean": 2., "sd": sd}}, [1] * len(v), v) for i, (v, sd) in enumerate(groups)]
    axes = Figure().subplots()
    draw_statistics(axes, {"axes": p["axes"], "statistics": {"display": "bar", "points": False}}, visible, lambda a, b: 1,
                    {"pub_rel_num_sz": 8, "panel_mm": 80})
    assert [b.get_height() for b in axes.patches] == [2, 2, 2]
    _, caps, (stems,) = axes.containers[-1].errorbar
    assert [list(c.get_xdata()) for c in caps] == [[1, 2], [1, 2]]
    assert [s[:, 1].tolist() for s in stems.get_segments()] == [[2, 2], pytest.approx([2 - 2 ** .5, 2 + 2 ** .5])]


def test_one_specimen_has_no_whisker(panels):
    p = panels[3]
    p["snapshot"]["traces"] = [t for t in p["snapshot"]["traces"] if t["role"] == "group"][:1]
    t = p["snapshot"]["traces"][0]
    axes = Figure().subplots()
    axis = {"axes": p["snapshot"]["axes"], "statistics": {"display": "points", "points": True}}
    for sd, whiskers in ((None, 0), (1.5, 1)):
        axes.clear()
        draw_statistics(axes, axis, [({**t, "stats": {**t["stats"], "sd": sd}}, t["x"], t["y"])], lambda a, b: 1,
                        {"pub_rel_num_sz": 8, "panel_mm": 80})
        assert sum(isinstance(c, LineCollection) for c in axes.collections) == whiskers


def test_group_names_use_the_second_font_too(panels):
    p = panels[2]
    p["snapshot"]["traces"][0]["label"] = "Film ᵃ"
    with warnings.catch_warnings():
        warnings.filterwarnings("error", message="Glyph")
        render(fig([p], pub_relfont_family="STIXGeneral"), "png")


def test_offered_fonts_are_installed_and_bundled_ones_always_exist():
    offered = figure_text.fonts()
    assert {f["family"] for f in offered if f["source"] == "bundled"} == set(figure_text.BUNDLED)
    assert all(figure_text.installed(f["family"]) for f in offered)


def test_margins_gaps_and_alignment(panels):
    studio = {}
    render(fig(panels, pub_margin_mm=5, pub_gap_x_mm=10, pub_gap_y_mm=6), "png", studio)
    a, b, c, d = (g["box"] for g in studio["geometry"])
    assert a[0] == pytest.approx(c[0]) and b[2] == pytest.approx(d[2]) and a[1] == pytest.approx(b[1]) and c[3] == pytest.approx(d[3])
    assert a[2] - a[0] == pytest.approx(b[2] - b[0], abs=1e-3)
    assert 1 - b[2] >= 5 / 177.8 - 1e-3
    tight = {}
    render(fig(panels, pub_margin_mm=0, pub_gap_x_mm=0, pub_gap_y_mm=0), "png", tight)
    assert tight["geometry"][0]["box"][2] - tight["geometry"][0]["box"][0] > a[2] - a[0]


@pytest.mark.parametrize("form,expected", [("(a)", ["(a)", "(b)"]), ("A", ["A", "B"]), ("a)", ["a)", "b)"]), ("none", [])])
def test_panel_letters(panels, form, expected):
    root = ElementTree.fromstring(render(fig(panels[:2], pub_panel_label=form))[0])
    texts = [t.text for t in root.iter() if t.tag.endswith("text")]
    assert [t for t in texts if t in ("(a)", "(b)", "A", "B", "a)", "b)")] == expected


def checks(design):
    studio = {}
    render(design, "png", studio)
    return {c["rule"]: c for c in studio["checks"]}


def test_unverified_journal_rules_are_never_reported_as_met(panels):
    for journal in figure_layout.JOURNALS:
        assert journal["url"].startswith("https://")
        for column in ("single", "double"):
            size = journal["suggest"][column]
            assert journal[column][0] <= size <= journal[column][1] + 1e-9
            found = checks(fig(panels[:1], pub_w=size / 10, pub_journal=journal["id"], pub_journal_column=column))
            assert found["width"]["status"] == ("PASS" if journal["verified"] else "UNKNOWN")
            if not journal["verified"]:
                assert found["journal rules"]["status"] == "UNKNOWN" and found["width"]["status"] == "UNKNOWN"
                assert found["raster resolution"]["status"] != "PASS"
    assert checks(fig(panels[:1], pub_w=30, pub_journal="rsc", pub_journal_column="double"))["width"]["status"] == "FAIL"


def test_journal_limits_of_text_and_resolution(panels):
    nature = dict(pub_w=8.9, pub_journal="nature", pub_journal_column="single")
    assert checks(fig(panels[:1], **nature))["text size"]["status"] == "FAIL"  # 9 pt labels, 7 pt at most
    seven = {k: 7 for k in ("pub_rel_lbl_sz", "pub_rel_num_sz", "pub_rellegfont")}
    found = checks(fig(panels[1:2], pub_panel_sz=8, **seven, **nature))
    assert found["text size"]["status"] == "PASS", found
    assert "panel letters" not in found  # one panel has no letter
    two = dict(pub_w=18.3, pub_journal="nature", pub_journal_column="double", **seven)
    assert checks(fig(panels[:2], pub_panel_sz=20, pub_panel_label="A", pub_panel_bold=False, **two))["panel letters"]["status"] == "WARN"
    assert checks(fig(panels[:2], pub_panel_sz=8, pub_panel_label="a", **two))["panel letters"]["status"] == "PASS"
    assert "450 for images" in found["raster resolution"]["detail"]
    assert found["font"]["status"] == "WARN" and found["raster resolution"]["status"] == "WARN"
    elsevier = checks(fig(panels[2:3], pub_w=9, pub_journal="elsevier", pub_journal_column="single", **seven))
    assert elsevier["text size"]["status"] == "FAIL" and "4.9 pt" in elsevier["text size"]["detail"]  # subscript of 7 pt, 6 pt needed
    assert checks(fig(panels[:1], pub_w=11, pub_journal="elsevier", pub_journal_column="double"))["width"]["status"] == "FAIL"


def test_preflight_finds_small_text_missing_units_clipping_and_overlap(panels):
    clean = checks(fig(panels, pub_h=15.))
    assert all(clean[k]["status"] == "PASS" for k in ("text size", "clipping", "units", "axis titles", "characters", "line width")), clean
    p = panels[1]
    p["annotations"] = [{"id": "a", "type": "text", "space": "axes", "x": 1, "y": .5, "text": "runs over the page edge", "size": 14},
                        {"id": "b", "type": "text", "space": "axes", "x": .3, "y": .5, "text": "first", "size": 4},
                        {"id": "c", "type": "text", "space": "axes", "x": .3, "y": .5, "text": "second"}]
    p["snapshot"]["axes"]["x"]["title"] = ""
    found = checks(fig([p]))
    assert {k for k, c in found.items() if c["status"] == "FAIL"} >= {"clipping", "overlapping text", "text size", "axis titles"}, found


@pytest.mark.parametrize("bad", [{"pub_margin_mm": 60}, {"pub_axis_lw": 0}, {"pub_panel_label": "i"}, {"pub_journal": "x"},
                                 {"pub_text_mode": "latex"}, {"pub_panel_bold": 1}, {"pub_gap_x_mm": float("inf")}])
def test_invalid_layout_settings_are_refused(panels, bad):
    with pytest.raises(ValueError):
        normalize_design(fig(panels[:1], **bad))


def test_four_formats_have_the_same_size(panels):
    design = fig(panels, pub_dpi=300)
    svg = ElementTree.fromstring(render(design)[0])
    assert [float(svg.get(k)[:-2]) * 25.4 / 72 for k in ("width", "height")] == pytest.approx([177.8, 130], abs=.01)
    box = re.search(rb"/MediaBox\s*\[\s*0 0 ([\d.]+) ([\d.]+)", render(design, "pdf")[0]).groups()
    assert [float(v) * 25.4 / 72 for v in box] == pytest.approx([177.8, 130], abs=.01)
    for fmt in ("png", "tiff"):
        assert Image.open(io.BytesIO(render(design, fmt)[0])).size == (2100, 1535)


def test_studio_preview_reports_geometry_checks_and_options(panels):
    client = TestClient(api.app)
    options = client.get("/api/figure-studio/options").json()
    assert options["fonts"] and options["journals"]
    panels[1]["annotations"] = [note("vline", x=50)]
    reply = client.post("/api/figure-compositions/studio-preview", json={"name": "f", **fig(panels)})
    assert reply.status_code == 200, reply.text
    body = reply.json()
    assert len(body["geometry"]) == 4 and "sources" in {c["rule"] for c in body["checks"]}
    assert figure_annotations.LIMIT == 40
