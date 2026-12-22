"""Page rules, spacing and preflight for transferred figures. Checks advise and never certify acceptance."""
from __future__ import annotations

import math

from matplotlib import ticker
from matplotlib.lines import Line2D
from matplotlib.text import Text

from vitrifit_dma.vendor.kpa_journal_preflight import CHECKED, PROFILES

from .figure_text import FALLBACK, FAMILIES, check_glyphs, has_markup, write

PT = 25.4 / 72
SUBSCRIPT = .7  # Matplotlib's size of sub- and superscripts
READABLE = 5.   # pt, a general reading limit used when no journal is chosen
LETTERS = {"(a)": "({})", "a": "{}", "a)": "{})", "(A)": "({})", "A": "{}"}


def _acs(key, name):
    p = PROFILES[key]
    single, double = p["columns"]["single"], p["columns"]["double"]
    return {"id": key, "name": name, "single": [single[0], single[1]], "double": list(double),
            "suggest": {"single": 82.55, "double": 177.8}, "min_text": 4.5, "min_line": .5,
            "max_height": 660 * PT, "height_includes_caption": True, "dpi": {"color": 300, "line": 1200},
            "url": p["url"], "verified": False,
            "basis": f"Limits from Library PUB-PREFLIGHT-01 (noted there {CHECKED}). Not read again for this version."}


# Limits enter this table with the page they come from. "verified" is set only after reading that page itself.
JOURNALS = [
    _acs("macromolecules", "ACS Macromolecules"), _acs("acs-ami", "ACS Applied Materials & Interfaces"),
    _acs("acs-macro-letters", "ACS Macro Letters"),
    {"id": "rsc", "name": "RSC journals", "single": [0, 83], "double": [83, 171], "suggest": {"single": 83, "double": 171},
     "min_text": None, "min_line": None, "max_height": 233, "height_includes_caption": False, "dpi": {"color": 600, "line": 600},
     "url": "https://www.rsc.org/journals-books-databases/author-and-reviewer-hub/authors-information/prepare-and-format/figures-graphics-images",
     "verified": False, "basis": "Limits from a search excerpt of the publisher page. The page itself was not read."},
    {"id": "elsevier", "name": "Elsevier journals", "single": [30, 90], "double": [90, 190], "suggest": {"single": 90, "double": 190},
     "min_text": None, "min_line": None, "max_height": None, "height_includes_caption": False, "dpi": {"color": 300, "line": 1000},
     "url": "https://www.elsevier.com/about/policies-and-standards/author/artwork-and-media-instructions/artwork-sizing",
     "verified": False, "basis": "Limits from a search excerpt of the publisher page. The page itself was not read."},
    {"id": "nature", "name": "Nature", "single": [0, 89], "double": [120, 183], "suggest": {"single": 89, "double": 183},
     "min_text": 5, "min_line": .25, "max_height": 170, "height_includes_caption": False, "dpi": {"color": 300, "line": 300},
     "url": "https://research-figure-guide.nature.com/figures/preparing-figures-our-specifications",
     "verified": False, "basis": "Limits from a search excerpt of the publisher page. The page itself was not read."},
]
BY_ID = {j["id"]: j for j in JOURNALS}
NUMBERS = {"pub_panel_sz": (4, 30), "pub_axis_lw": (.25, 3), "pub_margin_mm": (0, 25), "pub_gap_x_mm": (0, 40),
           "pub_gap_y_mm": (0, 40)}


def style_options(source):
    """Validated optional settings. A design without them renders exactly as before."""
    out = {}
    for key, allowed in (("pub_text_mode", ("scientific",)), ("pub_panel_label", (*LETTERS, "none")),
                         ("pub_journal", tuple(BY_ID)), ("pub_journal_column", ("single", "double")),
                         ("pub_panel_bold", (True, False))):
        if source.get(key) is not None:
            if source[key] not in allowed or (key == "pub_panel_bold") != isinstance(source[key], bool):
                raise ValueError("Unknown figure layout or typography setting")
            out[key] = source[key]
    for key, (low, high) in NUMBERS.items():
        value = source.get(key)
        if value is not None:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
                raise ValueError(f"Choose {low:g}–{high:g} for the figure {key.removeprefix('pub_').replace('_', ' ')}")
            out[key] = value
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


def finish(ax, twin, style):
    """Scientific labels, tick minus signs and axis line width of one panel."""
    scientific = style.get("pub_text_mode") == "scientific"
    for each in filter(None, (ax, twin)):
        if scientific:
            # Shared axis styling names one family only. Without the second one a missing character prints as a box.
            for text in each.findobj(Text):
                text.set_fontfamily([style["pub_relfont_family"], FALLBACK])
            for axis in (each.xaxis, each.yaxis):
                write(axis.label, axis.label.get_text(), True)
                if isinstance(axis.get_major_formatter(), ticker.FormatStrFormatter):
                    axis.set_major_formatter(ticker.FuncFormatter(lambda v, _: f"{v:g}".replace("-", "\u2212")))
            legend = each.get_legend()
            for text in legend.get_texts() if legend else []:
                write(text, text.get_text(), True)
        if "pub_axis_lw" in style:
            width = style["pub_axis_lw"]
            for spine in each.spines.values():
                spine.set_linewidth(width)
            each.tick_params(which="major", width=width)
            each.tick_params(which="minor", width=width * .8)


def geometry(fig, axes, twins, panels):
    """Where each plot area lies on the page (fractions, Y down) and which values its edges have."""
    out = []
    for ax, twin, panel in zip(axes, twins, panels):
        box, settings = ax.get_position(), panel["snapshot"]["axes"]
        shift = 1 if panel["snapshot"]["kind"] == "Statistics" else 0

        def span(axes_, which, name):
            lo, hi = getattr(axes_, f"get_{which}lim")()
            return {"min": float(lo) + (shift if which == "x" else 0), "max": float(hi) + (shift if which == "x" else 0),
                    "scale": settings[name]["scale"], "unit": settings[name]["unit"]}

        out.append({"box": [float(v) for v in (box.x0, 1 - box.y1, box.x1, 1 - box.y0)], "x": span(ax, "x", "x"), "y1": span(ax, "y", "y1"),
                    **({"y2": span(twin, "y", "y2")} if twin is not None else {})})
    return out


def _texts(fig):
    """Text that is really drawn. Matplotlib keeps labels of ticks beyond the axis limits without drawing them."""
    hidden = set()
    for ax in fig.axes:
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


def user_texts(design):
    for p in design["panels"]:
        for name, axis in p["snapshot"]["axes"].items():
            yield axis["title"] + axis["unit"]
        yield from (t["label"] for t in p["snapshot"]["traces"] if t["visible"])
        yield from (a["text"] for a in p.get("annotations", []))


def glyphs(design):
    """Notice for replaced characters. A character that no font can draw stops a scientific figure."""
    style = design["style"]
    family, scientific = style["pub_relfont_family"], style.get("pub_text_mode") == "scientific"
    replaced, missing = check_glyphs(user_texts(design), family, scientific)
    if missing and scientific:
        raise ValueError(f"{family} cannot draw {' '.join(missing)}. Choose DejaVu Sans, or write it as _{{ }} or ^{{ }}.")
    return ([f"Drawn with another font because {family} lacks it: {' '.join(replaced)}"] if replaced else []) + (
        [f"{family} cannot draw {' '.join(missing)}. An empty box is printed instead."] if missing else [])


def preflight(fig, design, width_mm, height_mm, notes):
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
        add("raster resolution", "FAIL" if dpi < need["color"] else "PASS" if journal["verified"] and dpi >= need["line"] else "UNKNOWN",
            f"{dpi} DPI chosen for PNG and TIFF. Listed: {need['color']} colour, {need['line']} line art")
        if not journal["verified"]:
            add("journal rules", "UNKNOWN", journal["basis"] + " Compare with the current author guidelines.")
    else:
        add("journal rules", "UNKNOWN", "No journal chosen. General reading limits are used")

    # Reading size
    smallest = min(((t.get_fontsize() * (SUBSCRIPT if t.get_parse_math() and "$" in t.get_text() and
                                         any(c in t.get_text() for c in "_^") else 1), t) for t in _texts(fig)),
                   key=lambda p: p[0], default=None)
    if smallest:
        limit = (journal or {}).get("min_text") or READABLE
        add("text size", "PASS" if smallest[0] >= limit - 1e-6 else "FAIL",
            f"Smallest text {smallest[0]:.1f} pt, sub- and superscripts included. Limit used: {limit:g} pt")
    lines = [l.get_linewidth() for l in fig.findobj(Line2D) if l.get_visible() and l.get_linestyle() not in ("None", "", " ")
             and len(l.get_xdata()) and (l.axes is None or l.axes.get_visible())]
    if lines:
        limit = (journal or {}).get("min_line") or .25
        add("line width", "PASS" if min(lines) >= limit - 1e-6 else "FAIL", f"Thinnest line {min(lines):.2f} pt. Limit used: {limit:g} pt")

    # Clipping and overlap, measured on the drawn text
    page, boxes = fig.bbox, []
    for t in _texts(fig):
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
        for name, axis in p["snapshot"]["axes"].items():
            if name == "x" and p["snapshot"]["kind"] == "Statistics":
                continue
            where = f"({chr(97 + i)}) {'X' if name == 'x' else 'left Y' if name == 'y1' else 'right Y'}"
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
