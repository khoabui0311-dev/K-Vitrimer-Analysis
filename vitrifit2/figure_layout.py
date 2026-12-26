"""Page rules, spacing and preflight for transferred figures. Checks advise and never certify acceptance."""
from __future__ import annotations

import math

from matplotlib import ticker
from matplotlib.cbook import is_math_text
from matplotlib.font_manager import weight_dict
from matplotlib.lines import Line2D
from matplotlib.text import Text

from vitrifit_dma.vendor.kpa_journal_preflight import PROFILES

from .figure_edit import regions
from .generic_panel import category_axis
from .figure_text import FALLBACK, FAMILIES, check_glyphs, fonts, has_markup, refuse_dummies, write

PT = 25.4 / 72
SUBSCRIPT = .7  # Matplotlib's size of sub- and superscripts
READABLE = 5.   # pt, a general reading limit used when no journal is chosen
LETTERS = {"(a)": "({})", "a": "{}", "a)": "{})", "(A)": "({})", "A": "{}"}


READ = "2026-12-22"  # day the publisher pages marked verified were read
ACS = "https://researcher-resources.acs.org/publish/author_guidelines?coden="
NATURE = "https://research-figure-guide.nature.com/figures/building-and-exporting-figure-panels/"


def _acs(key, name, coden):
    """Numbers of Library PUB-PREFLIGHT-01, compared with the guidelines of each journal on the day above."""
    columns = PROFILES[key]["columns"]
    return {"id": key, "name": name, "single": list(columns["single"]), "double": list(columns["double"]),
            "suggest": {"single": 82.55, "double": 177.8}, "min_text": 4.5, "min_line": .5,
            "max_height": 660 * PT, "height_includes_caption": True, "dpi": {"color": 300, "line": 1200, "text": "300 colour, 600 grayscale, 1200 line art"},
            "fonts": ["Arial", "Helvetica"], "url": ACS + coden, "verified": True,
            "basis": f"Author guidelines read {READ}: up to 240 pt, or 300 to 504 pt wide; 660 pt high with caption; "
                     "text from 4.5 pt; lines from 0.5 pt; 300 dpi colour, 600 grayscale, 1200 line art."}


# Limits enter this table with the page they come from. "verified" is set only after reading that page itself.
JOURNALS = [
    _acs("macromolecules", "ACS Macromolecules", "mamobx"),
    _acs("acs-ami", "ACS Applied Materials & Interfaces", "aamick"),
    _acs("acs-macro-letters", "ACS Macro Letters", "amlccd"),
    {"id": "elsevier", "name": "Elsevier journals", "single": [30, 90], "double": [140, 190], "suggest": {"single": 90, "double": 190},
     "min_text": 7, "min_script": 6, "min_line": None, "max_height": None, "height_includes_caption": False,
     "dpi": {"color": 300, "line": 1000, "text": "300 halftone, 500 combination, 1000 line art"},
     "url": "https://www.elsevier.com/about/policies-and-standards/author/artwork-and-media-instructions/artwork-sizing",
     "verified": True, "basis": f"Artwork sizing page read {READ}: 90 mm single, 140 mm 1.5 column, 190 mm full width; text 7 pt and "
     "scripts 6 pt as a rule of thumb; 300 dpi halftone, 500 combination, 1000 line art. A journal can set its own rules."},
    {"id": "nature", "name": "Nature", "single": [88.9, 89], "double": [182.9, 183], "suggest": {"single": 89, "double": 183},
     "min_text": 5, "max_text": 7, "min_line": None, "max_height": 170, "height_includes_caption": False,
     "letters": {"form": "a", "bold": True, "size": 8},
     "dpi": {"color": 300, "line": 450, "text": "300 at least for photographs, 450 for images"}, "fonts": ["Arial", "Helvetica"], "url": NATURE, "verified": True,
     "basis": f"Figure guide read {READ}: 89 or 183 mm wide, 170 mm high at most, text 5 to 7 pt, panel letters 8 pt bold a, b, c. "
     "It prefers PDF or EPS with editable text and Symbol for Greek letters, which is not checked here."},
    {"id": "rsc", "name": "RSC journals", "single": [0, 83], "double": [83, 171], "suggest": {"single": 83, "double": 171},
     "min_text": None, "min_line": None, "max_height": 233, "height_includes_caption": False, "dpi": {"color": 600, "line": 600, "text": "600"},
     "url": "https://www.rsc.org/journals-books-databases/author-and-reviewer-hub/authors-information/prepare-and-format/figures-graphics-images",
     "verified": False, "basis": "Limits from a search excerpt. The publisher page refuses automated reading, so they are not confirmed."},
]
BY_ID = {j["id"]: j for j in JOURNALS}
NUMBERS = {"pub_panel_sz": (4, 30), "pub_axis_lw": (.25, 3), "pub_margin_mm": (0, 25), "pub_gap_x_mm": (0, 40),
           "pub_gap_y_mm": (0, 40), "pub_tick_len": (0, 12), "pub_legend_cols": (1, 6), "pub_plot_w_mm": (10, 380), "pub_plot_h_mm": (10, 380)}
FLAGS = ("pub_panel_bold", "pub_minor_ticks", "pub_all_vertices", "pub_svg_outlines")


def style_options(source):
    """Validated optional settings. A design without them renders exactly as before."""
    out = {}
    for key, allowed in (("pub_text_mode", ("scientific",)), ("pub_panel_label", (*LETTERS, "none")),
                         ("pub_journal", tuple(BY_ID)), ("pub_journal_column", ("single", "double")),
                         ("pub_shared_legend", ("below", "above", "right")), ("pub_tick_dir", ("in", "out", "inout")),
                         *((k, (True, False)) for k in FLAGS)):
        if source.get(key) is not None:
            if source[key] not in allowed or (key in FLAGS) != isinstance(source[key], bool):
                raise ValueError("Unknown figure layout or typography setting")
            out[key] = source[key]
    for key, (low, high) in NUMBERS.items():
        value = source.get(key)
        if value is not None:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
                raise ValueError(f"Choose {low:g}–{high:g} for the figure {key.removeprefix('pub_').replace('_', ' ')}")
            out[key] = value
    if out.get("pub_legend_cols", 1) % 1:
        raise ValueError("Choose a whole number of legend columns")
    return out


def panel_letter(style, i):
    form = style.get("pub_panel_label", "(a)")
    return "" if form == "none" else LETTERS[form].format(chr((65 if "A" in form else 97) + i))


def space(fig, style, columns, rows):
    """Outer margin and gaps between panels, in mm, on Matplotlib's constrained layout (plot areas stay aligned)."""
    if not any(k in style for k in ("pub_margin_mm", "pub_gap_x_mm", "pub_gap_y_mm")):
        return
    w, h = (v * 25.4 for v in fig.get_size_inches())
    m = style.get("pub_margin_mm", 1.06)  # Matplotlib's own default padding
    if 2 * m >= min(w, h) * .6:
        raise ValueError("The margin leaves no room for the panels")
    fig.get_layout_engine().set(w_pad=0, h_pad=0, rect=(m / w, m / h, 1 - 2 * m / w, 1 - 2 * m / h),
                                wspace=style.get("pub_gap_x_mm", 2.1) / w * columns,
                                hspace=style.get("pub_gap_y_mm", 2.1) / h * rows)


def finish(ax, twin, style, frozen=True):
    """Scientific labels, tick minus signs and axis line width of one panel.

    Automatic texts of calculated panels are Matplotlib formulas already. Only what a person typed is written as markup.
    """
    scientific = style.get("pub_text_mode") == "scientific"
    for each in (ax, *twin.values()):
        if scientific:
            # Shared axis styling names one family only. Without the second one a missing character prints as a box.
            for text in each.findobj(Text):
                text.set_fontfamily([style["pub_relfont_family"], FALLBACK])
            for axis in (each.xaxis, each.yaxis):
                if frozen or hasattr(axis.label, "typed"):
                    write(axis.label, axis.label.get_text(), True)
                if isinstance(axis.get_major_formatter(), ticker.FormatStrFormatter):
                    axis.set_major_formatter(ticker.FuncFormatter(lambda v, _: f"{v:g}".replace("-", "\u2212")))
            legend = each.get_legend()
            for text in legend.get_texts() if legend and frozen else []:
                write(text, text.get_text(), True)
        if "pub_axis_lw" in style:
            width = style["pub_axis_lw"]
            for spine in each.spines.values():
                spine.set_linewidth(width)
            each.tick_params(which="major", width=width)
            each.tick_params(which="minor", width=width * .8)


def geometry(fig, axes, twins, panels, info):
    """Where each plot area and its parts lie on the page (fractions, Y down) and which values its edges have."""
    out = []
    for ax, twin, panel, settings in zip(axes, twins, panels, info):
        box = ax.get_position()
        shift = 1 if panel.get("snapshot", {}).get("kind") == "Statistics" else 0  # its categories are drawn from 0

        def span(axes_, which, name):
            lo, hi = getattr(axes_, f"get_{which}lim")()
            return {"min": float(lo) + (shift if which == "x" else 0), "max": float(hi) + (shift if which == "x" else 0),
                    "scale": settings[name]["scale"], "unit": settings[name]["unit"]}

        out.append({"box": [float(v) for v in (box.x0, 1 - box.y1, box.x1, 1 - box.y0)], "x": span(ax, "x", "x"), "y1": span(ax, "y", "y1"),
                    **{name: span(other, "y", name) for name, other in twin.items()},
                    "titles": {k: a["title"] for k, a in settings.items()}, **regions(fig, ax, twin, panel)})
    return out


def drawn_texts(fig):
    """Text that is really drawn. Matplotlib keeps labels of ticks beyond the axis limits without drawing them."""
    hidden = set()
    for ax in [*fig.axes, *(child for each in fig.axes for child in each.child_axes)]:
        for axis in (ax.xaxis, ax.yaxis):
            lo, hi = sorted(axis.get_view_interval())
            edge = 1e-9 * max(abs(lo), abs(hi))
            for tick in axis.get_major_ticks() + axis.get_minor_ticks():
                if not axis.get_visible() or not lo - edge <= tick.get_loc() <= hi + edge:
                    hidden.update((tick.label1, tick.label2))
            if not axis.get_visible():
                hidden.update((axis.label, axis.offsetText))
    for t in fig.findobj(Text):
        if t not in hidden and t.get_visible() and t.get_text().strip() and (t.axes is None or t.axes.get_visible()):
            yield t


def typed_texts(fig):
    """(text as typed, bold, whether it is Matplotlib's own $ $ text) of everything drawn on the finished figure."""
    out = set()
    for t in drawn_texts(fig):
        weight = t.get_fontweight()
        bold = (weight_dict.get(weight, 400) if isinstance(weight, str) else weight) >= 600
        typed = getattr(t, "typed_text", None)
        out.add((t.get_text() if typed is None else typed, bold,
                 bool(typed is None and t.get_parse_math() and is_math_text(t.get_text()))))
    return sorted(out)


def glyphs(fig, style, final=True):
    """Notice for replaced characters. A character that cannot be drawn stops a scientific figure and every final export.

    Call after drawing. Only text on the figure counts, not the label of a curve that the legend leaves out. Older figures can still be previewed, edited and saved with it, so that nobody loses a draft.
    """
    family, scientific = style["pub_relfont_family"], style.get("pub_text_mode") == "scientific"
    texts = typed_texts(fig)
    replaced, missing = check_glyphs(texts, family, scientific)
    if missing and (scientific or final):
        able = [f["family"] for f in fonts() if not check_glyphs(texts, f["family"], scientific)[1]]
        raise ValueError(f"{family} cannot draw {' '.join(missing)} correctly in this text. " + (
            f"Choose {' or '.join(able[:3])}." if able else "No available font can. Use another character."))
    return ([f"Drawn with another font because {family} lacks it: {' '.join(replaced)}"] if replaced else []) + (
        [f"{family} cannot draw {' '.join(missing)} correctly. The preview shows a wrong sign or an empty box, and export is refused."] if missing else [])


def preflight(fig, design, info, width_mm, height_mm, notes):
    """Findings about the drawn figure. Call after the layout is final."""
    checks, style, renderer = [], design["style"], fig.canvas.get_renderer()

    def add(rule, status, detail):
        checks.append({"rule": rule, "status": status, "detail": detail})

    # Page
    journal = BY_ID.get(style.get("pub_journal"))
    if journal:
        column = style.get("pub_journal_column") or "single"
        low, high = journal[column]
        fits = low - 1e-6 <= width_mm <= high + 1e-6
        # An unverified limit can warn, but it can never confirm.
        add("width", ("PASS" if journal["verified"] else "UNKNOWN") if fits else "FAIL",
            f"{width_mm:.2f} mm ({width_mm / PT:.1f} pt). {journal['name']}, {column} column: {low:.1f}–{high:.1f} mm")
        if journal["max_height"]:
            tall = height_mm > journal["max_height"] + 1e-6
            add("height", "FAIL" if tall else "PASS" if journal["verified"] and not journal["height_includes_caption"] else "UNKNOWN",
                f"{height_mm:.2f} mm of {journal['max_height']:.1f} mm" + (", caption included in the limit" if journal["height_includes_caption"] else ""))
        dpi, need = style.get("pub_dpi", 300), journal["dpi"]
        add("raster resolution", "FAIL" if dpi < need["color"] else "UNKNOWN" if not journal["verified"] else "PASS" if dpi >= need["line"] else "WARN",
            f"{dpi} DPI chosen for PNG and TIFF. Listed: {need['text']}. SVG and PDF do not depend on it")
        add("journal rules", "PASS" if journal["verified"] else "UNKNOWN", journal["basis"] + " Compare with the current author guidelines.")
        if journal.get("fonts") and style["pub_relfont_family"] not in journal["fonts"]:
            add("font", "WARN", f"{style['pub_relfont_family']}. The guidelines name {' or '.join(journal['fonts'])}")
    else:
        add("journal rules", "UNKNOWN", "No journal chosen. General reading limits are used")

    # Reading size
    rule = (journal or {}).get("letters")
    drawn = [t for t in drawn_texts(fig) if t in {ax._left_title for ax in fig.axes}]
    if rule and drawn:
        size, bold, form = drawn[0].get_fontsize(), style.get("pub_panel_bold", True), style.get("pub_panel_label", "(a)")
        good = form == rule["form"] and bold == rule["bold"] and abs(size - rule["size"]) < 1e-6
        add("panel letters", "PASS" if good else "WARN", f"{form}, {size:g} pt, {'bold' if bold else 'regular'}. "
            f"The guidelines ask for {rule['size']} pt bold upright a, b, c")
    limit, letters = (journal or {}).get("min_text") or READABLE, {ax._left_title for ax in fig.axes}
    sizes = []  # (size, limit) of all text, sub- and superscripts on their own
    for t in drawn_texts(fig):
        sizes.append((t.get_fontsize(), limit))
        if t.get_parse_math() and "$" in t.get_text() and any(c in t.get_text() for c in "_^"):
            sizes.append((t.get_fontsize() * SUBSCRIPT, (journal or {}).get("min_script") or limit))
    if sizes:
        size, needed = min(sizes, key=lambda p: p[0] - p[1])
        largest = max((t.get_fontsize() for t in drawn_texts(fig) if t not in letters), default=0)
        most = (journal or {}).get("max_text")
        add("text size", "FAIL" if size < needed - 1e-6 or most and largest > most + 1e-6 else "PASS",
            f"Smallest text {size:.1f} pt, sub- and superscripts included. Limit used: {needed:g} pt" + (
                f". Largest text {largest:.1f} pt, limit {most:g} pt" if most else ""))
    lines = [l.get_linewidth() for l in fig.findobj(Line2D) if l.get_visible() and l.get_linestyle() not in ("None", "", " ")
             and len(l.get_xdata()) and (l.axes is None or l.axes.get_visible())]
    if lines:
        limit = (journal or {}).get("min_line") or .25
        add("line width", "PASS" if min(lines) >= limit - 1e-6 else "FAIL", f"Thinnest line {min(lines):.2f} pt. Limit used: {limit:g} pt")

    # Clipping and overlap, measured on the drawn text
    page, boxes = fig.bbox, []
    for t in drawn_texts(fig):
        box = t.get_window_extent(renderer)
        if box.width > 0 and box.height > 0:
            boxes.append((t.get_text().replace("$", "")[:40], box, t))
    cut = [name for name, b, _ in boxes if b.x0 < -.5 or b.y0 < -.5 or b.x1 > page.width + .5 or b.y1 > page.height + .5]
    add("clipping", "FAIL" if cut else "PASS", "Cut off at the page edge: " + ", ".join(cut[:4]) if cut else "All text lies on the page")
    hits = []
    for i, (name, a, _) in enumerate(boxes):
        for other, b, _ in boxes[i + 1:]:
            if min(a.x1, b.x1) - max(a.x0, b.x0) > 1 and min(a.y1, b.y1) - max(a.y0, b.y0) > 1:
                hits.append(f"“{name}” and “{other}”")
    add("overlapping text", "FAIL" if hits else "PASS", ", ".join(hits[:3]) + (f" and {len(hits) - 3} more" if len(hits) > 3 else "")
        if hits else "No labels overlap")

    # Units and titles
    unitless, untitled = [], []
    for i, p in enumerate(design["panels"]):
        for name, axis in info[i].items():
            if name == "x" and category_axis(p.get("snapshot", {})):
                continue
            where = f"({chr(97 + i)}) { {'x': 'X', 'y1': 'left Y', 'y2': 'right Y', 'y3': 'third Y'}[name]}"
            if axis["unit"] in ("", "unit not set"):
                unitless.append(where)
            if not axis["title"].strip():
                untitled.append(where)
    add("units", "FAIL" if unitless else "PASS", "Unit not set: " + ", ".join(unitless) if unitless else "Every axis has a unit or is dimensionless")
    add("axis titles", "FAIL" if untitled else "PASS", "Missing: " + ", ".join(untitled) if untitled else "Every axis has a title")
    add("characters", "FAIL" if any("cannot draw" in n for n in notes) else "WARN" if notes else "PASS", " ".join(notes) or "Every character is in the chosen font")
    return checks


def source_check(notices):
    return {"rule": "sources", "status": "WARN" if notices else "PASS",
            "detail": f"{len(notices)} source or display warning(s), listed above" if notices else "Every curve matches its saved source"}


__all__ = ["FALLBACK", "FAMILIES", "JOURNALS", "has_markup"]
