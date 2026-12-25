"""What an exported file contains: visible data, group statistics, line vertices and text. Advice only."""
from __future__ import annotations

import re
from collections import Counter

import matplotlib as mpl
import numpy as np
from matplotlib.collections import LineCollection, PathCollection
from matplotlib.container import BarContainer

from .figure_text import plain

# Families that a reader's computer normally has. The bundled ones come with this app.
COMMON = ("Arial", "Helvetica", "Times New Roman", "Courier New")


def _is_error_bar(artist):
    return getattr(artist, "error_bar", False) or str(artist.get_gid() or "").startswith("error-")


def _data_lines(ax):
    """Curves in data coordinates. Reference lines and annotations use mixed coordinates or carry an ID."""
    for line in ax.get_lines():
        if line.get_visible() and line.get_transform() == ax.transData and not _is_error_bar(line) \
                and not str(line.get_gid() or "").startswith("annotation-"):
            yield line


def _outside(ax, x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    (x0, x1), (y0, y1) = sorted(ax.get_xlim()), sorted(ax.get_ylim())
    ex, ey = 1e-9 * max(abs(x0), abs(x1)), 1e-9 * max(abs(y0), abs(y1))
    known = np.isfinite(x) & np.isfinite(y)
    return int(np.sum(known & ~((x >= x0 - ex) & (x <= x1 + ex) & (y >= y0 - ey) & (y <= y1 + ey)))), int(known.sum())


def _cut(ax, boxes):
    """(boxes that are not completely inside the axis limits, all boxes), each as (x from, x to, y from, y to)."""
    boxes = np.asarray(boxes, float).reshape(-1, 4)
    limits = np.array([sorted(ax.get_xlim()), sorted(ax.get_ylim())])
    edge = 1e-9 * np.abs(limits).max(axis=1)
    x, y = np.sort(boxes[:, :2], axis=1), np.sort(boxes[:, 2:], axis=1)
    known = np.isfinite(boxes).all(axis=1)
    out = [(v[:, 0] < lim[0] - e) | (v[:, 1] > lim[1] + e) for v, lim, e in zip((x, y), limits, edge)]
    return int(np.sum(known & (out[0] | out[1]))), int(known.sum())


def _solid(ax):
    """Bars and error bars as they were drawn: (what, boxes) of each series."""
    for bars in ax.containers:
        if isinstance(bars, BarContainer):
            yield "bars", [(p.get_x(), p.get_x() + p.get_width(), p.get_y(), p.get_y() + p.get_height()) for p in bars.patches if p.get_visible()]
    for lines in ax.collections:
        if isinstance(lines, LineCollection) and lines.get_visible() and _is_error_bar(lines):
            yield "error bars", [(*s[[0, -1], 0], *s[[0, -1], 1]) for s in map(np.asarray, lines.get_segments()) if len(s)]


def _vertices(fig, line):
    """(vertices written, vertices without simplification) of a drawn line in SVG and PDF, whose unit is 1/72 inch.

    Both numbers leave out what lies beyond the axis limits in the same way, so that a difference always means simplification.
    """
    # The path as it was drawn. Matplotlib passes on only the visible part of a long line with increasing X.
    path, affine = line._get_transformed_path().get_transformed_path_and_affine()
    to_page = affine + mpl.transforms.Affine2D().scale(72 / fig.dpi)
    size = fig.get_size_inches() * 72

    def count(simplify):
        codes = path.cleaned(transform=to_page, clip=(0, 0, *size), simplify=simplify, remove_nans=True).codes
        return int(np.sum((codes == path.MOVETO) | (codes == path.LINETO)))
    return count(path.should_simplify), count(False)


def _statistics(panels):
    groups, alone, few = [], [], []
    for i, panel in enumerate(panels):
        snap = panel.get("snapshot", {})
        if snap.get("kind") != "Statistics":
            continue
        for t in snap["traces"]:
            if t["visible"] and t["role"] == "group":
                n, name = t["stats"]["n"], f"({chr(97 + i)}) {plain(t['label'])}"
                groups.append(f"{name} n = {n}")
                (alone if n == 1 else few if n < 3 else []).append(name)
            elif t["visible"] and t["role"] == "specimen":  # plotted without a mean
                name = f"({chr(97 + i)}) {plain(t['label'])}"
                groups.append(f"{name} n = {len(t['y'])}, no mean")
                alone.append(name)
    return groups, alone, few


def export_checks(fig, axes, design):
    """Rows for the preflight. INFO rows describe the file and need no action."""
    style, out = design["style"], []

    def add(rule, status, detail):
        out.append({"rule": rule, "status": status, "detail": detail})

    outside, thinned, count = [], [], 0
    cut, kinds = {"bars": [], "error bars": []}, set()
    for i, (host, twin) in enumerate(axes):
        for ax in (host, *twin.values()):
            for line in _data_lines(ax):
                hidden, total = _outside(ax, *line.get_data(orig=False))
                if hidden:
                    outside.append(f"({chr(97 + i)}) {hidden} of {total}")
                if line.get_linestyle() not in ("None", "", " ") and total > 1:
                    count += 1
                    if not style.get("pub_all_vertices"):
                        written, every = _vertices(fig, line)
                        if written < every:
                            thinned.append(f"({chr(97 + i)}) {written:,} of {every:,}")
            for what, boxes in _solid(ax):
                kinds.add(what)
                hidden, total = _cut(ax, boxes)
                if hidden:
                    cut[what].append(f"({chr(97 + i)}) {hidden} of {total}")
            for cloud in ax.collections:
                if isinstance(cloud, PathCollection) and cloud.get_visible():
                    hidden, total = _outside(ax, *np.ma.filled(cloud.get_offsets(), np.nan).T)
                    if hidden:
                        outside.append(f"({chr(97 + i)}) {hidden} of {total}")
    found = [f"{text} the axis limits: " + ", ".join(where[:4]) + (f" and {len(where) - 4} more curves" if len(where) > 4 else "")
             for text, where in (("Points outside", outside), ("Bars outside or cut at", cut["bars"]), ("Error bars outside or cut at", cut["error bars"])) if where]
    everything = ["point", *(k[:-1] for k in ("bars", "error bars") if k in kinds)]
    add("data inside the axes", "WARN" if found else "PASS", ". ".join(found) if found else
        f"Every plotted {', '.join(everything[:-1]) + ' and ' + everything[-1] if len(everything) > 1 else 'point'} lies inside the axis limits")

    groups, alone, few = _statistics(design["panels"])
    if groups:
        add("n and SD", "WARN" if alone or few else "PASS", "; ".join(groups) + ". Error bars are ± 1 sample SD."
            + (f" Shown without SD: {', '.join(alone)}." if alone else "") + (f" Only 2 specimens: {', '.join(few)}." if few else "")
            + " State n and the meaning of the error bars in the caption.")
    if count:
        add("line vertices", "INFO", "Points that would not change the printed line are left out of SVG and PDF: " + ", ".join(thinned[:4])
            + (f" and {len(thinned) - 4} more" if len(thinned) > 4 else "") + " vertices are written. The saved data keep every point."
            if thinned else "SVG and PDF contain a vertex for every point inside the axes")

    family = style["pub_relfont_family"]
    if style.get("pub_svg_outlines"):
        text = "SVG text is written as shapes. It looks the same everywhere, but cannot be searched, copied or edited as text."
    else:
        text = f"SVG text stays editable and names the font {family}, which is not part of the file. Other programs can place it slightly differently." + (
            "" if family in COMMON else f" Many computers do not have {family} and show another font.")
    add("text in files", "INFO", text + ("" if style.get("pub_svg_outlines") else " Outlines avoid this.") + " PDF contains the characters that are used.")
    return out




_TEXT = re.compile(r"(<text[^>]*>)\s*((?:<tspan [^>]*>[^<]*</tspan>\s*)+)(</text>)")
_SPAN = re.compile(r"<tspan ([^>]*)>([^<]*)</tspan>")


def readable_text(svg: bytes) -> bytes:
    """Formatted labels of an SVG in reading order, so that searching and copying give the words.

    Matplotlib writes one element per character, sorted by style, with line breaks between them. Every element keeps
    its position and look. Only the order, the breaks and the fixed spaces (now normal ones) change.
    """
    def one(match):
        spans = []
        for attributes, char in _SPAN.findall(match[2]):
            at = {k: float(v) for k, v in re.findall(r'\b(x|y)="(-?[\d.eE+-]+)"', attributes)}
            size = re.search(r"font-size: ([\d.]+)|(?<!\S)font: [^;\"]*?([\d.]+)px", attributes)
            if len(at) != 2 or not size:
                return match[0]  # an unknown form stays as it is
            spans.append((at["x"], at["y"], float(size[1] or size[2]), f"<tspan {attributes}>{char.replace(chr(160), chr(32))}</tspan>"))
        spans.sort(key=lambda s: s[0])
        largest = max(s[2] for s in spans)
        line = Counter(s[1] for s in spans if s[2] == largest).most_common(1)[0][0]
        out, scripts = [], []

        def flush():
            for y in sorted({s[1] for s in scripts}, reverse=True):  # where both stand above each other, the subscript is read first
                out.extend(s[3] for s in scripts if s[1] == y)
            scripts.clear()
        for span in spans:
            if span[1] == line:
                flush()
                out.append(span[3])
            else:
                scripts.append(span)
        flush()
        return match[1] + "".join(out) + match[3]
    return _TEXT.sub(one, svg.decode("utf-8")).encode("utf-8")
