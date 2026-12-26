"""Checks and drawing for frozen plots sent by the DMA & Tensile Studio. No analysis runs here."""
from __future__ import annotations

import math

import numpy as np
from matplotlib import ticker

from vitrifit_dma.figure_transfer import coordinates_digest

from .figure_text import has_markup, mathtext, plain

KINDS = ("Mechanical", "Statistics")
ROLES = {"Mechanical": ("signal", "marker", "fit"), "Statistics": ("group", "specimen")}
NOT_SAVED = "Source kept in the DMA & Tensile Studio project, not in the Research Library: "


def check_trace(snap, trace):
    """Refuse a curve whose numbers differ from what the studio sent."""
    stats = trace.get("stats")
    if snap["kind"] == "Mechanical":
        if stats is not None:
            raise ValueError("Unexpected statistics on a curve")
    elif (trace["role"] == "group") != isinstance(stats, dict):
        raise ValueError("A group needs its n, mean and SD")
    try:
        if trace["pin"]["sent_sha256"] != coordinates_digest(trace):
            raise ValueError("The plotted values differ from those sent by the DMA & Tensile Studio")
        if stats:
            y = np.asarray(trace["y"], dtype=float)
            sd = float(y.std(ddof=1)) if len(y) > 1 else None
            same = stats["n"] == len(y) and math.isclose(stats["mean"], y.mean(), rel_tol=1e-9) and (
                stats["sd"] is None if sd is None else math.isclose(stats["sd"], sd, rel_tol=1e-9, abs_tol=1e-12 * abs(y.mean())))
            if not same:
                raise ValueError("n, mean or SD does not describe the plotted specimens")
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Missing studio source reference") from exc


def check_statistics(snap):
    options = snap.get("statistics")
    if (not isinstance(options, dict) or options.get("display") not in ("bar", "points")
            or not isinstance(options.get("points"), bool)):
        raise ValueError("Choose bars or points for the group statistics")
    if "y2" in snap["axes"] or any(t.get("axis") != "y1" for t in snap["traces"]):
        raise ValueError("Group statistics use the left Y axis")
    if snap["axes"]["x"]["scale"] != "linear":
        raise ValueError("Categories need a linear X axis")
    if options["display"] == "bar" and snap["axes"]["y1"]["scale"] != "linear":
        raise ValueError("Bars need a linear Y axis. Show points to use a log axis")


def caption_notes(snap, factor):
    """n and SD of the visible groups, for the figure caption."""
    groups = [t for t in snap["traces"] if t["visible"] and t["role"] == "group"]
    if not groups:
        return []
    bars, points = snap["statistics"]["display"] == "bar", snap["statistics"]["points"]
    notes = [("Bars" if bars else "Horizontal marks") + " show the mean of the valid specimens of each group."
             + (" Points show individual specimens." if points else "")]
    if any(t["stats"]["n"] > 1 for t in groups):
        notes.append("Error bars show ± 1 sample standard deviation (SD, n − 1 in the denominator).")
    if any(t["stats"]["n"] == 1 for t in groups):
        notes.append("With n = 1 no SD can be calculated and no error is shown.")
    axis, parts = snap["axes"]["y1"], []
    for t in groups:
        s, skipped = t["stats"], len(t["pin"].get("skipped") or [])
        k = factor(t["yUnit"], axis["unit"])
        sd = "" if s["sd"] is None else f" ± {s['sd'] * k:.3g}"
        parts.append(f"{plain(t['label'])}, {s['mean'] * k:.4g}{sd} (n = {s['n']}"
                     + (f"; {skipped} without a valid value" if skipped else "") + ")")
    unit = "" if axis["unit"] == "1" else f" ({axis['unit']})"
    return notes + [f"{plain(axis['title'])}{unit}: " + "; ".join(parts) + "."]


def _error_bars(caps, stems):
    """Names the parts of an error bar for the export check, so that a cap is not counted as a measured point."""
    for part in (*caps, *stems):
        part.error_bar = True


def draw_statistics(ax, snap, visible, factor, style):
    """Bars (Library SCIPLOT-01 plot_bar) or points with mean ± SD, in the order of the curve list."""
    axis = snap["axes"]["y1"]
    bars, points = snap["statistics"]["display"] == "bar", snap["statistics"]["points"]
    values = [np.asarray(y, dtype=float) for _, _, y in visible]
    if bars:
        from matplotlib.collections import LineCollection, PathCollection

        from vitrifit_dma.figures import keep_defined_whiskers
        from vitrifit_dma.vendor.kpa_sciplot import plot_bar
        plot_bar({str(i): v for i, v in enumerate(values)}, error="sd", points=points,
                 palette_name=[t["color"] for t, _, _ in visible], ax=ax, capsize=2.5, width=.62)
        keep_defined_whiskers(ax.containers[-1].errorbar, [(t.get("stats") or {}).get("sd") is not None for t, _, _ in visible])
        _, caps, stems = ax.containers[-1].errorbar
        _error_bars(caps, stems)
        line = max(t["width"] for t, _, _ in visible)
        for patch in ax.patches:
            patch.set_linewidth(max(.5, line * .75))
        for item in ax.lines:
            item.set_linewidth(line)
        for item in ax.collections:
            if isinstance(item, PathCollection):
                item.set_sizes([max(t["size"] for t, _, _ in visible) ** 2])
            elif isinstance(item, LineCollection):
                item.set_linewidth(line)
    else:
        for i, ((t, _, _), v) in enumerate(zip(visible, values)):
            if points or t["role"] == "specimen":
                ax.scatter([i] * len(v), v, s=float(t["size"]) ** 2, color=t["color"], zorder=3, linewidths=0)
            if t["role"] == "group":
                k = factor(t["yUnit"], axis["unit"])
                drawn = ax.errorbar(i + .2, t["stats"]["mean"] * k, yerr=None if t["stats"]["sd"] is None else t["stats"]["sd"] * k, fmt="_", color="0.15",
                            capsize=2.5, lw=float(t["width"]), markersize=8)
                _error_bars(*drawn.lines[1:])
    category_ticks(ax, [t["label"] for t, _, _ in visible], style, 0)


def category_ticks(ax, names, style, first):
    """Evenly spaced names on X. They turn when they would not fit side by side."""
    font_pt, width_mm = style["pub_rel_num_sz"], style["panel_mm"]
    marked = style.get("pub_text_mode") == "scientific" and any(map(has_markup, names))
    ax.set_xticks(range(first, first + len(names)), [mathtext(n) for n in names] if marked else names, parse_math=marked)
    for label, name in zip(ax.get_xticklabels(), names):
        label.typed_text = name  # what the character check reads
    names = [plain(n) for n in names] if marked else names
    ax.set_xlim(first - .6, first + len(names) - .4)
    ax.xaxis.set_minor_locator(ticker.NullLocator())
    ax.tick_params(axis="x", which="both", length=0)
    for label in ax.get_xticklabels():
        label.set_fontsize(font_pt)
        if sum(map(len, names)) * font_pt * .55 * .3528 > width_mm * .7:
            label.set(rotation=35, ha="right", rotation_mode="anchor")


def from_zero(ax, which, settings):
    """Start an automatic axis at zero, as the studio does. Manual limits stay as entered."""
    if settings.get("fromZero") and settings["rangeMode"] == "auto" and settings["scale"] == "linear":
        lo, hi = getattr(ax, f"get_{which}lim")()
        if min(lo, hi) >= -.06 * abs(hi - lo):
            getattr(ax, f"set_{which}lim")(0, hi * 1.04 if which == "y" else hi)
