"""Changes a person makes directly on a figure: legend place, curve look, axis titles and limits.

Transferred plots keep curve and axis settings inside their frozen plot. Panels calculated from saved
analyses have no such place, so theirs are kept beside the sources and applied after drawing. Nothing here
reads or changes a plotted value. ``regions`` reports where the drawn parts lie, so that they can be clicked.
"""
from __future__ import annotations

import math
import re

import numpy as np
from matplotlib import ticker
from matplotlib.collections import PathCollection
from matplotlib.markers import MarkerStyle
from matplotlib.transforms import Bbox

from .figure_text import write
from .snapshot_panel import DASHES, MARKERS, _factor, _number, _text

POSITIONS = ("best", "upper left", "upper right", "lower left", "lower right", "below", "custom")
CURVE = {"label", "color", "width", "size", "marker", "dash"}
STEP = 1 / 400  # finest detail of a clickable curve, as a fraction of the page


def legend_place(panel):
    """Validated legend position. "custom" states the upper left corner in fractions of the plot area."""
    position = panel.get("legend_position", "best")
    if position not in POSITIONS:
        raise ValueError("Unknown legend position")
    if position != "custom":
        return {"legend_position": position}
    at = panel.get("legend_at")
    if not isinstance(at, (list, tuple)) or len(at) != 2 or not all(-1 <= _number(v) <= 2 for v in at):
        raise ValueError("Place the legend between -1 and 2 of the plot area")
    return {"legend_position": position, "legend_at": [float(v) for v in at]}


def panel_title(panel):
    title = panel.get("title")
    return {"title": _text(title)} if title and title.strip() else {}


def legend_options(panel):
    position = panel["legend_position"]
    if position == "below":
        return {"loc": "upper center", "bbox_to_anchor": (.5, -.24)}
    if position == "custom":
        return {"loc": "upper left", "bbox_to_anchor": tuple(panel["legend_at"]), "borderaxespad": 0}
    return {"loc": position}


# ---------------------------------------------------------------- panels calculated from saved analyses

def normalize_look(panel, ids):
    """Optional presentation settings of a calculated panel. A panel without them is stored and drawn as before."""
    out = {}
    look = panel.get("curve_styles")
    if look:
        items = look.get("items") if isinstance(look, dict) else None
        if not isinstance(items, list) or len(items) > 200 or not isinstance(look.get("sources"), list):
            raise ValueError("Invalid curve settings")
        clean = []
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get("name"), str) or type(item.get("index")) is not int:
                raise ValueError("Invalid curve settings")
            kept = {k: item[k] for k in CURVE if item.get(k) is not None}
            if ("label" in kept and not _text(kept["label"]).strip() or "color" in kept and not re.fullmatch(r"#[a-fA-F0-9]{6}", str(kept["color"]))
                    or "width" in kept and not .1 <= _number(kept["width"]) <= 8 or "size" in kept and not 1 <= _number(kept["size"]) <= 20
                    or kept.get("marker", "none") not in MARKERS or kept.get("dash", "none") not in DASHES):
                raise ValueError("Invalid curve styling")
            if kept:
                clean.append({"index": item["index"], "name": item["name"], **kept})
        # Settings belong to the sources they were made for. They never move to another curve.
        if clean and look["sources"] == ids:
            out["curve_styles"] = {"sources": ids, "items": clean}
    axes = panel.get("axis_settings")
    if axes:
        if not isinstance(axes, dict) or not set(axes) <= {"x", "y1"} or not all(isinstance(a, dict) for a in axes.values()):
            raise ValueError("Invalid axis settings")
        clean = {}
        for name, a in axes.items():
            kept = {}
            if _text(a.get("title") or "").strip():
                kept["title"] = a["title"]
            if a.get("rangeMode") == "manual":
                lo, hi = _number(a.get("min")), _number(a.get("max"))
                if lo >= hi:
                    raise ValueError("Choose increasing limits and positive bounds on a log axis")
                kept.update(rangeMode="manual", min=lo, max=hi)
            if a.get("tickSpacing") not in (None, ""):
                kept["tickSpacing"] = _number(a["tickSpacing"])
                if kept["tickSpacing"] <= 0:
                    raise ValueError("Tick spacing must be positive")
            if kept:
                clean[name] = {**kept, "unit": _text(a.get("unit"))}
        if clean:
            out["axis_settings"] = clean
    return out


def unused_look(panel, ids):
    """Notes on curve settings that ``normalize_look`` leaves out because they were made for other sources."""
    look = panel.get("curve_styles")
    items = [i for i in look["items"] if any(i.get(k) is not None for k in CURVE)] if look else []
    if not items or look["sources"] == ids:
        return []
    names = list(dict.fromkeys(f"“{readable(str(i.get('label') or i['name']))[:60]}”" for i in items))
    return [f"Curve names and styles made for other sources are not used: {', '.join(names[:3])}"
            + (f" and {len(names) - 3} more" if len(names) > 3 else "") + ". The sources of this panel or their order have changed."]


def calculated_axes(panel, sources, ax):
    """Unit, scale and title of the two axes of a calculated panel, in the form transferred plots use."""
    kind, time = panel["kind"], panel["time_unit"]
    if kind == "relaxation":
        units = time, "1" if panel["modulus"] == "observed" else "MPa"
    elif kind == "kinetics":
        units = "1000/K", "ln(s)"
    elif kind == "tts":
        units = time, "1" if sources[0]["report"]["settings"]["normalization"] == "observed" else "MPa"
    elif kind == "shift_factors":
        units = "°C", "1"
    elif kind in ("spectrum", "reconstruction"):
        units = time, "MPa"
    elif kind.startswith("tensile_"):
        units = "%", "MPa"
    else:
        units = "°C", sources[1]["conversions"][0]["to"].replace("dimensionless", "1")
    return {name: {"unit": unit, "scale": getattr(ax, f"get_{which}scale")(), "title": readable(getattr(ax, f"get_{which}label")())}
            for (name, which), unit in zip((("x", "x"), ("y1", "y")), units)}


def curves(ax):
    """The drawn series of a calculated panel in a fixed order. Unnamed helpers are left out."""
    return [a for a in [*ax.lines, *ax.collections] if a.get_label() and not str(a.get_label()).startswith("_")]


def readable(label):
    """An automatic label without Matplotlib's formula syntax, for lists."""
    label = re.sub(r"\\mathrm\{([^{}]*)\}", r"\1", label).replace("$", "").replace(r"\,", " ").replace("\\ ", " ")
    return re.sub(r"[_^]\{([^{}]*)\}", r"\1", label).replace("\n", " · ")


def apply_look(ax, panel, axes):
    """Apply the settings of a calculated panel. Returns (label texts typed by a person, notes)."""
    typed, notes, drawn = {}, [], curves(ax)
    for item in panel.get("curve_styles", {}).get("items", []):
        artist = drawn[item["index"]] if 0 <= item["index"] < len(drawn) else None
        if artist is None or artist.get_label() != item["name"]:
            notes.append(f"Settings of “{readable(item['name'])[:60]}” are not used because this curve has changed.")
            continue
        _restyle(artist, item)
        if "label" in item:
            typed[id(artist)] = item["label"]
    for name, a in panel.get("axis_settings", {}).items():
        which, own = ("x" if name == "x" else "y"), axes[name]
        if "title" in a:
            unit = "" if own["unit"] == "1" else f" ({own['unit']})"
            own["title"] = a["title"]
            getattr(ax, f"set_{which}label")(a["title"] + unit, parse_math=False)
            getattr(ax, f"{which}axis").label.typed = True
        try:
            factor = _factor(a["unit"], own["unit"])
        except ValueError:
            notes.append(f"The {'X' if name == 'x' else 'Y'} limits in {a['unit']} are not used on an axis in {own['unit']}.")
            continue
        if a.get("rangeMode") == "manual":
            lo, hi = a["min"] * factor, a["max"] * factor
            if own["scale"] == "log" and lo <= 0:
                raise ValueError("Choose increasing limits and positive bounds on a log axis")
            getattr(ax, f"set_{which}lim")(lo, hi)
            hidden = sum(_outside(artist, which, lo, hi) for artist in curves(ax))
            if hidden:
                notes.append(f"{hidden} plotted point(s) lie outside the manual {'X' if name == 'x' else 'Y'} limits.")
        if "tickSpacing" in a:
            step = a["tickSpacing"] * factor
            lo, hi = sorted(getattr(ax, f"get_{which}lim")())
            if (hi - lo) / step > 250:
                raise ValueError("Use a larger tick spacing for publication (maximum 250 intervals)")
            ticks = np.arange(lo if a.get("rangeMode") == "manual" else math.ceil(lo / step) * step, hi + step / 2, step)
            axis = getattr(ax, f"{which}axis")
            axis.set_major_locator(ticker.FixedLocator(ticks[ticks <= hi]))
            axis.set_major_formatter(ticker.FormatStrFormatter("%g"))
            axis.set_minor_locator(ticker.NullLocator())
    return typed, notes


def _points(artist):
    return np.ma.filled(np.ma.asarray(artist.get_offsets(), dtype=float), np.nan) if isinstance(artist, PathCollection) \
        else np.column_stack([np.asarray(artist.get_xdata(orig=False), dtype=float), np.asarray(artist.get_ydata(orig=False), dtype=float)])


def _outside(artist, which, lo, hi):
    values, edge = _points(artist)[:, 0 if which == "x" else 1], 1e-9 * max(abs(lo), abs(hi))
    return int(np.sum((values < lo - edge) | (values > hi + edge)))


def is_line(artist):
    return not isinstance(artist, PathCollection) and artist.get_linestyle() not in ("None", "", " ")


def _restyle(artist, item):
    """Points stay points: joining them would suggest measurements across excluded rows, and hiding them would hide data."""
    line, scatter = is_line(artist), isinstance(artist, PathCollection)
    if not line and (item.get("dash", "none") != "none" or item.get("marker") == "none"):
        raise ValueError("Measured points of a calculated panel need a marker and take no line")
    if line and item.get("dash") == "none":
        raise ValueError("Keep a line style for a fitted curve")
    if "color" in item:
        if not scatter:
            artist.set_color(item["color"])
        elif len(artist.get_facecolor()):
            artist.set_facecolor(item["color"])
        else:
            artist.set_edgecolor(item["color"])
    if scatter:
        if "size" in item:
            artist.set_sizes([float(item["size"]) ** 2])
        if "marker" in item:
            shape = MarkerStyle(MARKERS[item["marker"]])
            artist.set_paths([shape.get_path().transformed(shape.get_transform())])
        return
    for key, name in (("width", "linewidth"), ("size", "markersize")):
        if key in item:
            artist.set(**{name: float(item[key])})
    if "marker" in item:
        artist.set_marker(MARKERS[item["marker"]])
    if line and "dash" in item:
        artist.set_linestyle(DASHES[item["dash"]])


def label_legend(legend, handles, typed, scientific):
    """Write the names a person gave, as typed. Automatic names keep Matplotlib's formula text."""
    for text, handle in zip(legend.get_texts(), handles):
        if id(handle) in typed:
            write(text, typed[id(handle)], scientific)
            text.typed = True


# ---------------------------------------------------------------- where things are, for clicking and dragging

def regions(fig, ax, twin, panel):
    """Boxes of the legend and axes and the course of each curve, in fractions of the page with Y down."""
    renderer, (width, height) = fig.canvas.get_renderer(), (fig.bbox.width, fig.bbox.height)

    def box(b):
        return [round(float(v), 5) for v in (b.x0 / width, 1 - b.y1 / height, b.x1 / width, 1 - b.y0 / height)]

    out = {"axes": {}, "curves": []}
    for name, axis in (("x", ax.xaxis), ("y1", ax.yaxis), *((k, t.yaxis) for k, t in twin.items())):
        tight = axis.get_tightbbox(renderer) if axis.get_visible() else None
        if tight is not None:
            out["axes"][name] = box(tight)
    legend = ax.get_legend()
    if legend is not None and legend.get_visible():
        out["legend"] = box(legend.get_window_extent(renderer))
    if fig.legends and ax is fig.axes[0]:
        out["shared_legend"] = box(fig.legends[0].get_window_extent(renderer))
    area = ax.get_window_extent(renderer)
    if panel["kind"] == "snapshot" and panel["snapshot"]["kind"] == "Statistics":
        shown = [i for i, t in enumerate(panel["snapshot"]["traces"]) if t["visible"]]
        for place, i in enumerate(shown):
            x0, x1 = (ax.transData.transform((place + d, 0))[0] / width for d in (-.4, .4))
            out["curves"].append({"index": i, "box": [round(float(v), 5) for v in (x0, 1 - area.y1 / height, x1, 1 - area.y0 / height)]})
        return out
    if panel["kind"] == "snapshot":
        found = [(a.curve, a, None) for each in (ax, *twin.values()) for a in each.lines if hasattr(a, "curve")]
        for bars in (c for each in (ax, *twin.values()) for c in each.containers if hasattr(c, "curve")):
            for patch in bars.patches:
                b = Bbox.intersection(patch.get_window_extent(renderer), area)
                if b is not None:
                    out["curves"].append({"index": bars.curve, "box": box(b)})
    else:
        found = [(i, a, a.get_label()) for i, a in enumerate(curves(ax))]
    for i, artist, name in found:
        with np.errstate(all="ignore"):
            stepped = not isinstance(artist, PathCollection) and artist.get_drawstyle() != "default"
            at = artist.axes.transData.transform(artist.get_path().vertices if stepped else _points(artist)) / (width, height)
        at[~((at[:, 0] >= area.x0 / width - STEP) & (at[:, 0] <= area.x1 / width + STEP)
             & (at[:, 1] >= area.y0 / height - STEP) & (at[:, 1] <= area.y1 / height + STEP))] = np.nan
        cell = np.where(np.isnan(at), -1, np.round(at / STEP))
        at = at[np.r_[True, np.any(np.diff(cell, axis=0) != 0, axis=1)]] if len(at) else at
        entry = {"index": i, "line": is_line(artist), "points": [None if math.isnan(x) else [round(float(x), 4), round(1 - float(y), 4)] for x, y in at]}
        if name is not None:
            entry.update(name=name, text=readable(name), **_look(artist))
        out["curves"].append(entry)
    return out


def _look(artist):
    """Present look of a calculated curve, to start editing from."""
    from matplotlib.colors import to_hex
    if isinstance(artist, PathCollection):
        face = artist.get_facecolor()
        color = face[0] if len(face) else artist.get_edgecolor()[0]
        return {"color": to_hex(color), "width": None, "size": round(float(artist.get_sizes()[0]) ** .5, 2), "marker": None, "dash": "none"}
    names = {v: k for k, v in MARKERS.items()}
    return {"color": to_hex(artist.get_color()), "width": float(artist.get_linewidth()), "size": float(artist.get_markersize()),
            "marker": names.get(str(artist.get_marker())), "dash": {v: k for k, v in DASHES.items()}.get(artist.get_linestyle(), "none")}


