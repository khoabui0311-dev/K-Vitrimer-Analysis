"""Text, arrows and reference lines drawn over a panel.

They are presentation objects kept beside the plotted data, never inside it. Each one states its
coordinate system: "data" (with the units it was placed in and, for Y, the axis) or "axes"
(fractions of the plot area, 0 0 = lower left).
"""
from __future__ import annotations

import math
import re

from matplotlib.lines import Line2D

from .figure_text import write

TYPES = ("text", "arrow", "hline", "vline")
DASHES = {"solid": "-", "dash": "--", "dot": ":", "dashdot": "-."}
LIMIT = 40
NAMES = {"text": "Text", "arrow": "Arrow", "hline": "Horizontal line", "vline": "Vertical line"}


def _number(value, low=None, high=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) \
            or (low is not None and not low <= value <= high):
        raise ValueError("Enter a valid annotation position or size" if low is None
                         else f"Annotation sizes and fractions must be {low:g}–{high:g}")
    return value


def normalize(items, axes):
    """Validated annotations with every default written out."""
    if not isinstance(items, list) or len(items) > LIMIT:
        raise ValueError(f"A panel takes up to {LIMIT} annotations")
    result, seen = [], set()
    for a in items:
        if not isinstance(a, dict) or a.get("type") not in TYPES or a.get("space") not in ("data", "axes"):
            raise ValueError("Choose an annotation type and its coordinate system")
        key = a.get("id")
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", key) or key in seen:
            raise ValueError("Annotations need distinct names")
        seen.add(key)
        text = a.get("text", "")
        if not isinstance(text, str) or len(text) > 400 or any(ord(c) < 32 for c in text):
            raise ValueError("Invalid annotation text")
        if a["type"] == "text" and not text.strip():
            raise ValueError("Write the annotation text or remove it")
        if (not re.fullmatch(r"#[a-fA-F0-9]{6}", str(a.get("color", "#222222"))) or a.get("dash", "solid") not in DASHES
                or a.get("align", "left") not in ("left", "center", "right") or a.get("axis", "y1") not in axes
                or a.get("axis", "y1") == "x" or not isinstance(a.get("bold", False), bool)):
            raise ValueError("Invalid annotation style or axis")
        item = {"id": key, "type": a["type"], "space": a["space"], "axis": a.get("axis", "y1"), "text": text,
                "size": _number(a.get("size", 8), 4, 30), "color": a.get("color", "#222222"), "bold": a.get("bold", False),
                "width": _number(a.get("width", 1), .1, 8), "dash": a.get("dash", "solid"), "align": a.get("align", "left")}
        for name in {"text": ("x", "y"), "arrow": ("x", "y", "x2", "y2"), "hline": ("y",), "vline": ("x",)}[a["type"]]:
            item[name] = _number(a.get(name), *((0, 1) if a["space"] == "axes" else ()))
        if a["space"] == "data":
            for name, unit in (("xUnit", axes["x"]["unit"]), ("yUnit", axes[item["axis"]]["unit"])):
                item[name] = a.get(name, unit)
                if not isinstance(item[name], str):
                    raise ValueError("Annotation without a unit")
        result.append(item)
    return result


def draw(ax, twin, panel, axes, factor, scientific, letter="a"):
    """Draw the annotations of one panel. Axis limits and the layout do not react. Returns notes."""
    notes, drawn = [], []
    host = twin or ax
    limits = [(a, a.get_xlim(), a.get_ylim()) for a in {ax, host}]
    first = -1 if panel.get("snapshot", {}).get("kind") == "Statistics" else 0  # category 1 is drawn at position 0
    for a in panel.get("annotations", []):
        target = twin if a["axis"] == "y2" and twin else ax
        label = f"{NAMES[a['type']]} “{a['text'][:40]}”" if a["text"] else NAMES[a["type"]]
        if a["space"] == "data":
            try:
                kx, ky = factor(a["xUnit"], axes["x"]["unit"]), factor(a["yUnit"], axes[a["axis"]]["unit"])
            except ValueError:
                if panel["kind"] == "snapshot":
                    raise
                notes.append(f"{label} was placed on an axis with another unit and is not drawn.")
                continue
            points = [(a[x] * kx + first if x in a else None, a[y] * ky if y in a else None)
                      for x, y in (("x", "y"), ("x2", "y2")) if x in a or y in a]
            for which, values in (("x", [p[0] for p in points]), ("y", [p[1] for p in points])):
                lo, hi = sorted(getattr(target, f"get_{which}lim")())
                edge = 1e-9 * max(abs(lo), abs(hi))
                if any(v is not None and not lo - edge <= v <= hi + edge for v in values):
                    notes.append(f"{label} lies outside the axis limits and is not drawn.")
                    break
            else:
                points = [target.transData.transform((target.get_xlim()[0] if x is None else x,
                                                      target.get_ylim()[0] if y is None else y)) for x, y in points]
                points = [ax.transAxes.inverted().transform(p) for p in points]
                drawn += _shape(host, ax, a, points, scientific)
        else:
            points = [(a.get("x", 0), a.get("y", 0))] + ([(a["x2"], a["y2"])] if "x2" in a else [])
            drawn += _shape(host, ax, a, points, scientific)
    for artist in drawn:  # named in the SVG, unique across panels. An arrow is drawn by its patch
        named = getattr(artist, "arrow_patch", None) or artist
        named.set_gid(f"annotation-{letter}-{artist.get_gid()}")
    for each, x, y in limits:
        each.set_xlim(x)
        each.set_ylim(y)
    return notes


def _text(host, ax, a, x, y, scientific, **options):
    artist = host.text(x, y, "", transform=ax.transAxes, fontsize=a["size"], color=a["color"],
                       fontweight="bold" if a["bold"] else "normal", clip_on=False, zorder=30, **options)
    write(artist, a["text"], scientific)
    return artist


def _shape(host, ax, a, points, scientific):
    """All artists are placed in fractions of the plot area, which equal the data position at the final limits."""
    (x, y), style, out = points[0], dict(color=a["color"], linewidth=a["width"], linestyle=DASHES[a["dash"]]), []
    if a["type"] == "text":
        out.append(_text(host, ax, a, x, y, scientific, ha=a["align"], va="center"))
    elif a["type"] == "arrow":
        x2, y2 = points[1]
        arrow = host.annotate("", xy=(x2, y2), xytext=(x, y), xycoords=ax.transAxes, textcoords=ax.transAxes,
                              annotation_clip=False, zorder=29, arrowprops={
                                  "arrowstyle": "-|>", "shrinkA": 0, "shrinkB": 0, "mutation_scale": 5 + 4 * a["width"], **style})
        out.append(arrow)
        if a["text"]:
            out.append(_text(host, ax, a, x, y, scientific, ha="center", va="bottom" if y >= y2 else "top"))
    else:
        flat = a["type"] == "hline"
        line = Line2D([0, 1] if flat else [x, x], [y, y] if flat else [0, 1], transform=ax.transAxes, zorder=28,
                      label="_nolegend_", **style)
        host.add_artist(line)
        out.append(line)
        if a["text"]:
            at = {"left": .02, "center": .5, "right": .98}[a["align"]]
            text = (_text(host, ax, a, at, y, scientific, ha=a["align"], va="bottom") if flat else
                    _text(host, ax, a, x, 1 - at, scientific, rotation=90, ha="right",
                          va={"left": "top", "center": "center", "right": "bottom"}[a["align"]]))
            out.append(text)
    for i, artist in enumerate(out):
        artist.set_in_layout(False)
        artist.set_gid(a["id"] + ("-label" if i else ""))
    return out
