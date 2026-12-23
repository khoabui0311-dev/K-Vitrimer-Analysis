"""Publication figures for DMA temperature ramps.

The same Matplotlib renderer draws the on-screen preview and the exported file, at the
exact physical size (Library PUB-FIGURE-01), and checks it against ACS artwork rules
(Library PUB-PREFLIGHT-01; warnings only, export is never blocked).

Templates
    F1  one sample: E′ (log, left) and tan δ (right)
    F2  several samples: E′ (top, log) and tan δ (bottom), shared temperature axis
    F3  one sample: E′ and E″ (log, left) and tan δ (right)
    F4  summary: Tα and ν per sample, optional mean ± SD of user-chosen groups
    T1  tensile: stress–strain curves of the chosen specimens (up to the selected break)
    T2  tensile summary: E, σmax, εb and toughness per specimen, optional mean ± SD of groups
    T3  material comparison: overlay of one representative stress–strain curve per material
    T4  material comparison: bar chart of one property, mean ± SD per material (Library SCIPLOT-01 plot_bar)
"""
from __future__ import annotations

import copy
import csv
import io
import math
import tempfile
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib import rc_context  # noqa: E402
from matplotlib.ticker import AutoMinorLocator, LogLocator, NullFormatter  # noqa: E402

from .engine import MODULUS_SCALES  # noqa: E402
from .vendor.kpa_journal_preflight import PROFILES, preflight  # noqa: E402
from .vendor.kpa_pub_figure import create_mosaic, publication_style, save_exact  # noqa: E402

TEMPLATES = {"F1": "E′ + tan δ (one sample)", "F2": "E′ / tan δ panels (compare samples)",
             "F3": "E′, E″ + tan δ (one sample)", "F4": "Summary: Tα and ν per sample"}
TENSILE_TEMPLATES = {"T1": "Stress–strain curves (specimens)", "T2": "Summary: E, σmax, εb, toughness",
                     "T3": "Materials: representative curves", "T4": "Materials: bar chart of one property"}
BAR_PROPERTIES = {"young_modulus": "E ({m})", "tensile_strength": "σmax ({m})", "strain_at_break": "εb ({s})",
                  "toughness": "Toughness (MJ m⁻³)", "stress_at_break": "σb ({m})"}
STRAIN_UNITS = {"%": 100.0, "mm/mm": 1.0}
WIDTH_PRESETS = {"single": 82.55, "double": 177.8}  # ACS: 3.25 in and 7 in
EXPORT_FORMATS = ("svg", "pdf", "tiff", "png")
# Okabe–Ito palette: distinguishable with common colour-vision deficiencies.
PALETTE = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#000000", "#F0E442"]
FONT_FAMILIES = ["Arial", "Helvetica", "Liberation Sans", "DejaVu Sans"]

DEFAULT_FORMAT = {
    "template": "F1",
    "width_mm": WIDTH_PRESETS["single"],
    "height_mm": 65.0,
    "font_family": "Arial",
    "font_pt": 8.0,
    "line_width_pt": 1.0,
    "axis_line_width_pt": 0.75,
    "marker_size_pt": 0.0,
    "tick_direction": "in",
    "tick_length_pt": 3.0,
    "minor_ticks": True,
    "colors": {},
    "line_styles": {"storage": "-", "loss": "--", "tan_delta": "-"},
    "modulus_unit": "MPa",
    "x_label": "Temperature (°C)",
    "y_label": "E′ ({unit})",
    "y_loss_label": "E′, E″ ({unit})",
    "y2_label": "tan δ",
    "x_limits": None,
    "y_limits": None,
    "y2_limits": None,
    "y_scale": "log",
    "legend_show": True,
    "legend_loc": "best",
    "legend_frame": False,
    "legend_ncol": 1,
    "panel_labels": True,
    "panel_label_format": "({letter})",
    "annotate_t_alpha": True,
    "annotate_onset": False,
    "summary_peak_label": None,
    "summary_show_groups": True,
    "dpi": 600,
    "journal": "macromolecules",
    "caption_lines": 4,
    "strain_unit": "%",
    "annotate_break": True,
    "truncate_at_break": True,
    "show_modulus_fit": False,
    "bar_property": "young_modulus",
    "bar_points": True,
}
DEFAULT_TENSILE_FORMAT = {**DEFAULT_FORMAT, "template": "T1", "height_mm": 62.0, "x_label": "Strain ({unit})",
                          "y_label": "Stress ({unit})", "y_scale": "linear", "legend_loc": "best",
                          "minor_ticks": True}


class FigureError(ValueError):
    pass


def _num(v, name, *, positive=True, allow_none=False):
    if v is None and allow_none:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or (positive and v <= 0):
        raise FigureError(f"{name} must be a {'positive ' if positive else ''}finite number")
    return float(v)


def template_kind(template):
    return "tensile" if str(template or "").startswith("T") else "dma"


def validate_format(fmt, kind=None):
    """Merge with the defaults of the figure kind and validate; unknown keys are refused (no silent ignore)."""
    fmt = fmt or {}
    unknown = set(fmt) - set(DEFAULT_FORMAT)
    if unknown:
        raise FigureError("Unknown format settings: " + ", ".join(sorted(unknown)))
    kind = kind or template_kind(fmt.get("template"))
    f = copy.deepcopy(DEFAULT_TENSILE_FORMAT if kind == "tensile" else DEFAULT_FORMAT)
    f.update(copy.deepcopy(fmt))
    if f["template"] not in (TENSILE_TEMPLATES if kind == "tensile" else TEMPLATES):
        raise FigureError("Unknown template for this figure kind")
    if f["strain_unit"] not in STRAIN_UNITS:
        raise FigureError("Strain unit must be % or mm/mm")
    if f["bar_property"] not in BAR_PROPERTIES:
        raise FigureError("Bar chart property must be one of " + ", ".join(BAR_PROPERTIES))
    for k in ("width_mm", "height_mm", "font_pt", "line_width_pt", "axis_line_width_pt", "dpi"):
        f[k] = _num(f[k], k)
    for k in ("marker_size_pt", "tick_length_pt"):
        f[k] = _num(f[k], k, positive=False)
    if f["width_mm"] > 250 or f["height_mm"] > 300:
        raise FigureError("Figure larger than 250 × 300 mm")
    if f["modulus_unit"] not in MODULUS_SCALES:
        raise FigureError("Modulus display unit must be Pa, kPa, MPa or GPa")
    if f["tick_direction"] not in ("in", "out", "inout"):
        raise FigureError("Tick direction must be in, out or inout")
    if f["y_scale"] not in ("log", "linear"):
        raise FigureError("E′ axis scale must be log or linear")
    for k in ("x_limits", "y_limits", "y2_limits"):
        if f[k] is not None:
            lo, hi = (_num(v, k, positive=False) for v in f[k])
            if lo >= hi:
                raise FigureError(f"{k}: lower limit must be below upper limit")
            f[k] = [lo, hi]
    if f["y_scale"] == "log" and f["y_limits"] and f["y_limits"][0] <= 0:
        raise FigureError("Log E′ axis needs positive limits")
    f["legend_ncol"] = int(_num(f["legend_ncol"], "legend_ncol"))
    if f["journal"] not in PROFILES and f["journal"] is not None:
        raise FigureError("Journal profile must be one of " + ", ".join(PROFILES))
    for k, v in f["colors"].items():
        if not (isinstance(v, str) and v.startswith("#") and len(v) in (4, 7)):
            raise FigureError(f"Colour for {k} must be #RGB or #RRGGBB")
    return f


def _style(f):
    return {"font.sans-serif": [f["font_family"]] + [x for x in FONT_FAMILIES if x != f["font_family"]],
            "axes.linewidth": f["axis_line_width_pt"], "lines.linewidth": f["line_width_pt"],
            "lines.markersize": f["marker_size_pt"],
            "xtick.direction": f["tick_direction"], "ytick.direction": f["tick_direction"],
            "xtick.major.size": f["tick_length_pt"], "ytick.major.size": f["tick_length_pt"],
            "xtick.minor.size": f["tick_length_pt"] * 0.6, "ytick.minor.size": f["tick_length_pt"] * 0.6,
            "xtick.major.width": f["axis_line_width_pt"], "ytick.major.width": f["axis_line_width_pt"],
            "xtick.minor.width": f["axis_line_width_pt"] * 0.8, "ytick.minor.width": f["axis_line_width_pt"] * 0.8,
            "xtick.top": False, "ytick.right": False, "legend.frameon": f["legend_frame"],
            "axes.unicode_minus": True, "figure.dpi": 100}


def _segment_data(sample):
    """Rows of the analysed segment only (heating or cooling), in display order."""
    tr, an = sample["trace"], sample.get("analysis")
    if an:
        a, b = an["segment"]["row_start"], an["segment"]["row_end"] + 1
    else:
        a, b = 0, len(tr["temperature_c"])
    return {k: np.asarray(tr[k][a:b], float) for k in ("temperature_c", "storage_pa", "loss_pa", "tan_delta")}


def _color(f, sample, i):
    return f["colors"].get(sample["sample_id"], PALETTE[i % len(PALETTE)])


def _items(sample, quantity):
    an = sample.get("analysis") or {}
    return [it for it in an.get("items", []) if it.get("quantity") == quantity and it.get("valid")]


def _axis_common(ax, f, *, log=False):
    if f["minor_ticks"]:
        ax.xaxis.set_minor_locator(AutoMinorLocator())
        if not log:
            ax.yaxis.set_minor_locator(AutoMinorLocator())
    if log:
        ax.set_yscale("log")
        ax.yaxis.set_major_locator(LogLocator(base=10))
        ax.yaxis.set_minor_locator(LogLocator(base=10, subs=np.arange(2, 10) * 0.1) if f["minor_ticks"]
                                   else LogLocator(base=10, subs=()))
        ax.yaxis.set_minor_formatter(NullFormatter())
    if f["x_limits"]:
        ax.set_xlim(*f["x_limits"])


def _annotate(ax, f, sample, color):
    if f["annotate_t_alpha"]:
        for it in _items(sample, "tan_delta_peak_temperature"):
            ax.axvline(it["value"], color=color, lw=f["axis_line_width_pt"], ls=":", zorder=0)
            ax.annotate(f"{it.get('label', 'Tα')} = {it['value']:.1f} °C", (it["value"], 1.0),
                        xycoords=("data", "axes fraction"), xytext=(2, -2), textcoords="offset points",
                        ha="left", va="top", fontsize=f["font_pt"] * 0.85, color=color)
    if f["annotate_onset"]:
        for it in _items(sample, "storage_modulus_onset"):
            ax.axvline(it["value"], color="0.4", lw=f["axis_line_width_pt"], ls="--", zorder=0)


def _legend(ax, f, handles=None):
    if f["legend_show"]:
        hs, ls = ax.get_legend_handles_labels() if handles is None else handles
        if hs:
            ax.legend(hs, ls, loc=f["legend_loc"], ncol=f["legend_ncol"], frameon=f["legend_frame"],
                      handlelength=1.8, borderaxespad=0.4)


def _panel_label(ax, f, k):
    if f["panel_labels"]:
        ax.text(-0.02, 1.02, f["panel_label_format"].format(letter=chr(97 + k)), transform=ax.transAxes,
                ha="right", va="bottom", fontweight="bold")


def _dual(ax, f, sample, color, with_loss):
    d = _segment_data(sample)
    scale = MODULUS_SCALES[f["modulus_unit"]]
    unit = f["modulus_unit"]
    log = f["y_scale"] == "log"
    ls = f["line_styles"]
    marker = "o" if f["marker_size_pt"] > 0 else None
    h1, = ax.plot(d["temperature_c"], d["storage_pa"] / scale, ls=ls["storage"], color=color, label="E′",
                  marker=marker, markevery=max(1, len(d["temperature_c"]) // 25))
    handles = [h1]
    if with_loss:
        h2, = ax.plot(d["temperature_c"], d["loss_pa"] / scale, ls=ls["loss"], color=PALETTE[1] if color ==
                      PALETTE[0] else PALETTE[0], label="E″")
        handles.append(h2)
    ax.set_xlabel(f["x_label"])
    ax.set_ylabel((f["y_loss_label"] if with_loss else f["y_label"]).format(unit=unit))
    _axis_common(ax, f, log=log)
    if f["y_limits"]:
        ax.set_ylim(*f["y_limits"])
    ax2 = ax.twinx()
    tan_color = PALETTE[2] if with_loss else PALETTE[1]
    h3, = ax2.plot(d["temperature_c"], d["tan_delta"], ls=ls["tan_delta"], color=tan_color, label="tan δ")
    ax2.set_ylabel(f["y2_label"])
    ax2.tick_params(direction=f["tick_direction"])
    if f["minor_ticks"]:
        ax2.yaxis.set_minor_locator(AutoMinorLocator())
    if f["y2_limits"]:
        ax2.set_ylim(*f["y2_limits"])
    else:
        ax2.set_ylim(bottom=0)
    handles.append(h3)
    _annotate(ax, f, sample, "0.25")
    _legend(ax, f, (handles, [h.get_label() for h in handles]))
    return ax2


def _f2(axes, f, samples):
    top, bottom = axes["a"], axes["b"]
    scale = MODULUS_SCALES[f["modulus_unit"]]
    for i, s in enumerate(samples):
        d = _segment_data(s)
        c = _color(f, s, i)
        top.plot(d["temperature_c"], d["storage_pa"] / scale, color=c, label=s["label"])
        bottom.plot(d["temperature_c"], d["tan_delta"], color=c, label=s["label"])
        _annotate(bottom, {**f, "annotate_t_alpha": False}, s, c)
        if f["annotate_t_alpha"]:
            for it in _items(s, "tan_delta_peak_temperature"):
                bottom.axvline(it["value"], color=c, lw=f["axis_line_width_pt"], ls=":", zorder=0)
    top.set_ylabel(f["y_label"].format(unit=f["modulus_unit"]))
    _axis_common(top, f, log=f["y_scale"] == "log")
    if f["y_limits"]:
        top.set_ylim(*f["y_limits"])
    top.tick_params(labelbottom=False)
    bottom.set_xlabel(f["x_label"])
    bottom.set_ylabel(f["y2_label"])
    _axis_common(bottom, f)
    if f["y2_limits"]:
        bottom.set_ylim(*f["y2_limits"])
    else:
        bottom.set_ylim(bottom=0)
    _legend(top, f)
    _panel_label(top, f, 0)
    _panel_label(bottom, f, 1)


def summary_table(samples, groups=None, peak_label=None):
    """Per-sample Tα (chosen peak label, default first) and ν, plus optional groups."""
    from .engine import replicate_summary
    rows = []
    for s in samples:
        peaks = _items(s, "tan_delta_peak_temperature")
        if peak_label:
            peaks = [p for p in peaks if p.get("label") == peak_label]
        else:
            # Default: the highest observed tan δ peak (main α relaxation) of each sample.
            peaks = sorted(peaks, key=lambda p: -p["peak_value"])
        nu = _items(s, "crosslink_density")
        rows.append({"sample_id": s["sample_id"], "label": s["label"],
                     "t_alpha": peaks[0] if peaks else None, "nu": nu[0] if nu else None})
    out_groups = []
    for g in groups or []:
        members = [r for r in rows if r["sample_id"] in g["members"]]
        out_groups.append({"name": g["name"], "members": g["members"],
                           "t_alpha": replicate_summary([(r["sample_id"], r["t_alpha"]) for r in members]),
                           "nu": replicate_summary([(r["sample_id"], r["nu"]) for r in members])})
    return rows, out_groups


def keep_defined_whiskers(errorbar, defined):
    """Remove the whiskers plot_bar draws at zero height for groups without an SD. A measured SD of zero keeps its own."""
    _, caps, stems = errorbar
    for cap in caps:
        x, y = cap.get_data()
        cap.set_data([v for v, d in zip(x, defined) if d], [v for v, d in zip(y, defined) if d])
    for stem in stems:
        stem.set_segments([s for s, d in zip(stem.get_segments(), defined) if d])


def _f4(axes, f, samples, groups):
    """Tα and ν per category: a group (points + mean ± SD) or an ungrouped sample (one point)."""
    use_groups = bool(groups) and f["summary_show_groups"]
    rows, gsum = summary_table(samples, groups if use_groups else None, f["summary_peak_label"])
    grouped = {m for g in gsum for m in g["members"]}
    cats = [("group", g) for g in gsum] + [("sample", r) for r in rows if r["sample_id"] not in grouped]
    for key, ax, ylabel in (("t_alpha", axes["a"], "Tα (°C)"), ("nu", axes["b"], "ν (mol m⁻³)")):
        names = []
        for i, (kind, c) in enumerate(cats):
            if kind == "group":
                col = PALETTE[i % len(PALETTE)]
                members = [r for r in rows if r["sample_id"] in c["members"] and r[key]]
                ax.scatter([i] * len(members), [r[key]["value"] for r in members], s=f["font_pt"] * 2, color=col,
                           zorder=3, linewidths=0)
                if c[key]["valid"]:
                    ax.errorbar(i + 0.2, c[key]["mean"], yerr=c[key]["sd"], fmt="_", color="0.15",
                                capsize=2.5, lw=f["line_width_pt"], markersize=f["font_pt"])
                names.append(c["name"])
            else:
                if c[key]:
                    ax.scatter(i, c[key]["value"], s=f["font_pt"] * 3, zorder=3, linewidths=0,
                               color=_color(f, {"sample_id": c["sample_id"]}, i))
                names.append(c["label"])
        ax.set_xticks(range(len(names)), names)
        ax.set_ylabel(ylabel)
        ax.set_xlim(-0.6, len(names) - 0.4)
        if f["minor_ticks"]:
            ax.yaxis.set_minor_locator(AutoMinorLocator())
        ax.tick_params(axis="x", which="both", length=0)
        # Rotate category labels when they would not fit side by side.
        panel_mm = f["width_mm"] / 2
        if sum(len(n) for n in names) * f["font_pt"] * 0.55 * 0.3528 > panel_mm * 0.8:
            for lab in ax.get_xticklabels():
                lab.set_rotation(35)
                lab.set_ha("right")
                lab.set_rotation_mode("anchor")
    _panel_label(axes["a"], f, 0)
    _panel_label(axes["b"], f, 1)


# --------------------------------------------------------------------------- tensile templates

def _tensile_rows(sample, f):
    """Row range drawn for a specimen: up to the selected break when truncate_at_break is on."""
    tr, recipe = sample["trace"], (sample.get("analysis") or {}).get("recipe") or {}
    end = len(tr["row_ids"])
    if f["truncate_at_break"] and recipe.get("break_row_id") in tr["row_ids"]:
        end = tr["row_ids"].index(recipe["break_row_id"]) + 1
    return 0, end


def _t_item(sample, quantity):
    for it in (sample.get("analysis") or {}).get("items", []):
        if it["quantity"] == quantity and it["valid"]:
            return it
    return None


def _t1(ax, f, samples):
    xs, ss = STRAIN_UNITS[f["strain_unit"]], MODULUS_SCALES[f["modulus_unit"]]
    marker = "o" if f["marker_size_pt"] > 0 else None
    for i, s in enumerate(samples):
        tr, c = s["trace"], _color(f, {"sample_id": s.get("color_key", s["sample_id"])}, i)
        a, b = _tensile_rows(s, f)
        x = np.asarray(tr["strain"][a:b]) * xs
        y = np.asarray(tr["stress_pa"][a:b]) / ss
        ax.plot(x, y, color=c, label=s["label"], marker=marker, markevery=max(1, len(x) // 25))
        brk = _t_item(s, "strain_at_break")
        if f["annotate_break"] and brk:
            ax.plot([brk["value"] * xs], [_t_item(s, "stress_at_break")["value"] / ss], marker="x", ls="none",
                    color=c, markersize=f["font_pt"] * 0.8, markeredgewidth=f["line_width_pt"])
        mod = _t_item(s, "young_modulus")
        if f["show_modulus_fit"] and mod:
            w = mod["window"]
            ex = np.array([w["strain_low"], w["strain_high"]])
            ax.plot(ex * xs, (mod["value"] * ex + mod["intercept_pa"]) / ss, color="0.2", ls="--",
                    lw=f["line_width_pt"] * 0.8)
    ax.set_xlabel(_measure_label(f, samples, "x_label", "strain").format(unit=f["strain_unit"]))
    ax.set_ylabel(_measure_label(f, samples, "y_label", "stress").format(unit=f["modulus_unit"]))
    _axis_common(ax, f)
    ax.set_xlim(left=0) if not f["x_limits"] else None
    if f["y_limits"]:
        ax.set_ylim(*f["y_limits"])
    else:
        ax.set_ylim(0, ax.get_ylim()[1] * 1.04)
    _legend(ax, f)


def _measure_label(f, samples, key, quantity):
    """Default axis labels say "True strain"/"True stress" when every plotted curve uses the true measure."""
    label = f[key]
    if label != DEFAULT_TENSILE_FORMAT[key]:
        return label
    measures = {(s["trace"].get("calculation") or {}).get(f"{quantity}_measure", "engineering") for s in samples}
    return ("True " + label[0].lower() + label[1:]) if measures == {"true"} else label


def _t4(ax, f, samples, groups):
    """One property, one bar per material: mean ± SD (n−1) with the specimens as points (SCIPLOT-01 plot_bar)."""
    from .vendor.kpa_sciplot import plot_bar
    q = f["bar_property"]
    sc = _t2_scale(q, f)
    by_id = {s["sample_id"]: s for s in samples}
    values, colors = {}, []
    for i, g in enumerate(groups or []):
        vals = [it["value"] * sc for it in (_t_item(by_id[m], q) for m in g["members"] if m in by_id) if it]
        if vals:
            values[g["name"]] = vals
            colors.append(_color(f, {"sample_id": g["name"]}, i))
    if not values:
        raise FigureError("No material has a valid value for this property")
    plot_bar(values, error="sd", points=f["bar_points"], palette_name=colors, ax=ax, capsize=2.5, width=0.62)
    keep_defined_whiskers(ax.containers[-1].errorbar, [len(v) > 1 for v in values.values()])  # one specimen has no SD
    for patch in ax.patches:
        patch.set_linewidth(f["axis_line_width_pt"])
    for line in ax.lines:
        line.set_linewidth(f["line_width_pt"])
    from matplotlib.collections import LineCollection, PathCollection
    for coll in ax.collections:
        if isinstance(coll, PathCollection):  # specimen points
            coll.set_sizes([f["font_pt"] * 1.6])
        elif isinstance(coll, LineCollection):  # error bars
            coll.set_linewidth(f["line_width_pt"])
    ax.set_ylabel(BAR_PROPERTIES[q].format(m=f["modulus_unit"], s=f["strain_unit"]))
    ax.set_ylim(0, ax.get_ylim()[1] * 1.06)
    ax.set_xlim(-0.6, len(values) - 0.4)
    if f["minor_ticks"]:
        ax.yaxis.set_minor_locator(AutoMinorLocator())
    ax.tick_params(axis="x", which="both", length=0)
    if sum(len(n) for n in values) * f["font_pt"] * 0.55 * 0.3528 > f["width_mm"] * 0.8:
        for lab in ax.get_xticklabels():
            lab.set_rotation(35)
            lab.set_ha("right")
            lab.set_rotation_mode("anchor")


T2_PANELS = (("young_modulus", "E ({m})"), ("tensile_strength", "σmax ({m})"), ("strain_at_break", "εb ({s})"),
             ("toughness", "Toughness (MJ m⁻³)"))


def _t2_scale(quantity, f):
    if quantity in ("strain_at_break", "strain_at_max_stress"):
        return STRAIN_UNITS[f["strain_unit"]]
    if quantity == "toughness":
        return 1e-6
    return 1.0 / MODULUS_SCALES[f["modulus_unit"]]


def tensile_summary_table(samples, groups=None):
    from .engine import replicate_summary
    rows = [{"sample_id": s["sample_id"], "label": s["label"], **{q: _t_item(s, q) for q, _ in T2_PANELS}}
            for s in samples]
    out = []
    for g in groups or []:
        members = [r for r in rows if r["sample_id"] in g["members"]]
        out.append({"name": g["name"], "members": g["members"],
                    **{q: replicate_summary([(r["sample_id"], r[q]) for r in members]) for q, _ in T2_PANELS}})
    return rows, out


def _t2(axes, f, samples, groups):
    use_groups = bool(groups) and f["summary_show_groups"]
    rows, gsum = tensile_summary_table(samples, groups if use_groups else None)
    grouped = {m for g in gsum for m in g["members"]}
    cats = [("group", g) for g in gsum] + [("sample", r) for r in rows if r["sample_id"] not in grouped]
    for k, (q, ylabel) in enumerate(T2_PANELS):
        ax, sc = axes["abcd"[k]], _t2_scale(q, f)
        names = []
        for i, (kind, c) in enumerate(cats):
            if kind == "group":
                col = PALETTE[i % len(PALETTE)]
                members = [r for r in rows if r["sample_id"] in c["members"] and r[q]]
                ax.scatter([i] * len(members), [r[q]["value"] * sc for r in members], s=f["font_pt"] * 2, color=col,
                           zorder=3, linewidths=0)
                if c[q]["valid"]:
                    ax.errorbar(i + 0.2, c[q]["mean"] * sc, yerr=None if c[q]["sd"] is None else c[q]["sd"] * sc, fmt="_", color="0.15",
                                capsize=2.5, lw=f["line_width_pt"], markersize=f["font_pt"])
                names.append(c["name"])
            else:
                if c[q]:
                    ax.scatter(i, c[q]["value"] * sc, s=f["font_pt"] * 3, zorder=3, linewidths=0,
                               color=_color(f, {"sample_id": c["sample_id"]}, i))
                names.append(c["label"])
        ax.set_xticks(range(len(names)), names)
        ax.set_xlim(-0.6, len(names) - 0.4)
        ax.set_ylabel(ylabel.format(m=f["modulus_unit"], s=f["strain_unit"]))
        ax.set_ylim(0, ax.get_ylim()[1] * 1.06)  # keep top markers inside the frame
        if f["minor_ticks"]:
            ax.yaxis.set_minor_locator(AutoMinorLocator())
        ax.tick_params(axis="x", which="both", length=0)
        if sum(len(n) for n in names) * f["font_pt"] * 0.55 * 0.3528 > f["width_mm"] / 2 * 0.8:
            for lab in ax.get_xticklabels():
                lab.set_rotation(35)
                lab.set_ha("right")
                lab.set_rotation_mode("anchor")
        if k < 2:
            ax.tick_params(labelbottom=False)
        _panel_label(ax, f, k)


def _figure_provenance(sample, item=None):
    if not sample:
        return ["", "", "", "", "", ""]
    tr = sample["trace"]
    calc = tr.get("calculation", {})
    return [tr.get("source", {}).get("original_sha256", ""), tr.get("data_sha256", ""),
            (sample.get("analysis") or {}).get("engine_version", ""),
            (item or tr).get("definition_id", ""), calc.get("stress_measure", ""),
            calc.get("strain_measure", "")]


_FIGURE_PROVENANCE_COLUMNS = ["input_sha256", "data_sha256", "engine_version", "definition_id",
                              "stress_measure", "strain_measure"]


def _tensile_csv(samples, f, groups=None):
    xs, ss = STRAIN_UNITS[f["strain_unit"]], MODULUS_SCALES[f["modulus_unit"]]
    buf = io.StringIO()
    w = csv.writer(buf)
    if f["template"] == "T4":
        q = f["bar_property"]
        unit = BAR_PROPERTIES[q].format(m=f["modulus_unit"], s=f["strain_unit"]).split("(")[-1].rstrip(")")
        w.writerow(["material", "specimen_id", "quantity", "value", "unit"] + _FIGURE_PROVENANCE_COLUMNS)
        by_id = {s["sample_id"]: s for s in samples}
        for g in groups or []:
            for m in g["members"]:
                it = _t_item(by_id[m], q) if m in by_id else None
                w.writerow([g["name"], m, q, "" if not it else repr(it["value"] * _t2_scale(q, f)), unit]
                           + _figure_provenance(by_id.get(m), it))
        return buf.getvalue()
    if f["template"] == "T2":
        w.writerow(["specimen_id", "label", "quantity", "value", "unit"] + _FIGURE_PROVENANCE_COLUMNS)
        for s in samples:
            for q, lab in T2_PANELS:
                it = _t_item(s, q)
                w.writerow([s["sample_id"], s["label"], q, "" if not it else repr(it["value"] * _t2_scale(q, f)),
                            lab.format(m=f["modulus_unit"], s=f["strain_unit"]).split("(")[-1].rstrip(")")]
                           + _figure_provenance(s, it))
        return buf.getvalue()
    w.writerow(["specimen_id", "label", "source_row_id", f"strain_{f['strain_unit']}", f"stress_{f['modulus_unit']}"] + _FIGURE_PROVENANCE_COLUMNS)
    for s in samples:
        tr = s["trace"]
        a, b = _tensile_rows(s, f)
        for i in range(a, b):
            w.writerow([s["sample_id"], s["label"], tr["row_ids"][i], repr(tr["strain"][i] * xs),
                        repr(tr["stress_pa"][i] / ss)] + _figure_provenance(s))
    return buf.getvalue()


def render(samples, fmt=None, *, groups=None):
    """Return a Matplotlib Figure at the exact physical size. samples: [{sample_id, label, trace, analysis}]."""
    f = validate_format(fmt)
    if not samples:
        raise FigureError("Select at least one sample")
    t = f["template"]
    layout = {"F1": [["a"]], "F3": [["a"]], "F2": [["a"], ["b"]], "F4": [["a", "b"]], "T1": [["a"]],
              "T2": [["a", "b"], ["c", "d"]], "T3": [["a"]], "T4": [["a"]]}[t]
    with publication_style(f["font_pt"]), rc_context(_style(f)):
        fig, axes = create_mosaic(layout, f["width_mm"], f["height_mm"],
                                  sharex=(t == "F2"))
        if t in ("F1", "F3"):
            _dual(axes["a"], f, samples[0], _color(f, samples[0], 0), with_loss=(t == "F3"))
        elif t == "F2":
            _f2(axes, f, samples)
        elif t in ("T1", "T3"):
            _t1(axes["a"], f, samples)
        elif t == "T4":
            _t4(axes["a"], f, samples, groups)
        elif t == "T2":
            _t2(axes, f, samples, groups)
        else:
            _f4(axes, f, samples, groups)
        fig.get_layout_engine().set(w_pad=1 / 72, h_pad=1 / 72, wspace=0.02, hspace=0.02)
    return fig, f


def plotted_data_csv(samples, fmt=None, groups=None):
    """The exact numbers drawn (analysed segment, display units) for the figure's source-data file."""
    f = validate_format(fmt)
    if template_kind(f["template"]) == "tensile":
        return _tensile_csv(samples, f, groups)
    scale = MODULUS_SCALES[f["modulus_unit"]]
    buf = io.StringIO()
    w = csv.writer(buf)
    if f["template"] == "F4":
        rows, gsum = summary_table(samples, groups if f["summary_show_groups"] else None,
                                   f["summary_peak_label"])
        by_id = {s["sample_id"]: s for s in samples}
        w.writerow(["kind", "id", "label", "quantity", "value", "unit", "sd", "n", "specimens"]
                   + _FIGURE_PROVENANCE_COLUMNS)
        for row in rows:
            for q in ("t_alpha", "nu"):
                it = row[q]
                if it:
                    w.writerow(["specimen", row["sample_id"], row["label"], q, it["value"], it["unit"], "", "", ""]
                               + _figure_provenance(by_id[row["sample_id"]], it))
        for group in gsum:
            for q, unit in (("t_alpha", "°C"), ("nu", "mol/m³")):
                r = group[q]
                if r["valid"]:
                    w.writerow(["group", "", group["name"], q, r["mean"], unit, r["sd"], r["n"],
                                " | ".join(r["samples"])] + ["", "", "", r["definition_id"], "", ""])
        return buf.getvalue()
    w.writerow(["sample_id", "label", "source_row_id", "temperature_c", f"storage_{f['modulus_unit']}",
                f"loss_{f['modulus_unit']}", "tan_delta"] + _FIGURE_PROVENANCE_COLUMNS)
    for s in samples:
        tr = s["trace"]
        an = s.get("analysis")
        a, b = (an["segment"]["row_start"], an["segment"]["row_end"] + 1) if an else (0, len(tr["row_ids"]))
        for i in range(a, b):
            w.writerow([s["sample_id"], s["label"], tr["row_ids"][i], repr(tr["temperature_c"][i]),
                        repr(tr["storage_pa"][i] / scale), repr(tr["loss_pa"][i] / scale), repr(tr["tan_delta"][i])]
                       + _figure_provenance(s))
    return buf.getvalue()


def caption_notes(samples, fmt=None, groups=None):
    """What bars, points and error bars mean, for the caption. Read from the drawn values, never assumed.

    Empty when the figure shows no group statistics.
    """
    f = validate_format(fmt)
    t = f["template"]
    if t == "T4":
        q = f["bar_property"]
        by_id = {s["sample_id"]: s for s in samples}
        found = []
        for g in groups or []:
            members = [m for m in g["members"] if m in by_id]
            n = sum(_t_item(by_id[m], q) is not None for m in members)
            if n:
                found.append((g["name"], n, len(members) - n))
        parts = [(BAR_PROPERTIES[q].format(m=f["modulus_unit"], s=f["strain_unit"]), found)]
        shown = "Bars show the mean of the valid specimens of each material."
        points = "Points show individual specimens." if f["bar_points"] else ""
    elif t in ("T2", "F4") and groups and f["summary_show_groups"]:
        if t == "T2":
            _, summaries = tensile_summary_table(samples, groups)
            panels = [(q, label.format(m=f["modulus_unit"], s=f["strain_unit"])) for q, label in T2_PANELS]
        else:
            _, summaries = summary_table(samples, groups, f["summary_peak_label"])
            panels = [("t_alpha", "Tα (°C)"), ("nu", "ν (mol m⁻³)")]
        parts = [(label, [(g["name"], g[q]["n"], len(g[q]["skipped"])) for g in summaries if g[q]["valid"]])
                 for q, label in panels]
        shown = "Horizontal marks show the mean of the valid specimens of each group."
        points = "Points show individual specimens."
    else:
        return []
    parts = [(label, found) for label, found in parts if found]
    if not parts:
        return []
    notes = [" ".join(filter(None, [shown, points]))]
    if any(n > 1 for _, found in parts for _, n, _ in found):
        notes.append("Error bars show ± 1 sample standard deviation (SD, n − 1 in the denominator).")
    if any(n == 1 for _, found in parts for _, n, _ in found):
        notes.append("With n = 1 no SD can be calculated and no error is shown.")
    for label, found in parts:
        notes.append(label + ": " + "; ".join(
            f"{name}, n = {n}" + (f" ({skipped} without a valid value)" if skipped else "")
            for name, n, skipped in found) + ".")
    return notes


def _column(width_mm):
    return "single" if width_mm <= 240 / 72 * 25.4 + 1e-9 else "double"


def export(samples, fmt, kind, *, groups=None):
    """Render and export; returns (bytes, mime, checks). TIFF/PNG are flattened to RGB."""
    if kind not in EXPORT_FORMATS:
        raise FigureError("Export format must be SVG, PDF, TIFF or PNG")
    fig, f = render(samples, fmt, groups=groups)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / "check.png"
            save_exact(fig, png, f["width_mm"], f["height_mm"], dpi=f["dpi"])
            checks = preflight(fig, f["journal"], _column(f["width_mm"]), stage="manuscript",
                               caption_lines=int(f["caption_lines"]), raster=str(png), artwork="color")
            if kind == "png":
                data = _flatten(png, "PNG", f["dpi"])
            elif kind == "tiff":
                data = _flatten(png, "TIFF", f["dpi"])
            else:
                out = Path(tmp) / f"figure.{kind}"
                save_exact(fig, out, f["width_mm"], f["height_mm"], dpi=f["dpi"])
                data = out.read_bytes()
    finally:
        plt.close(fig)
    mime = {"svg": "image/svg+xml", "pdf": "application/pdf", "tiff": "image/tiff", "png": "image/png"}[kind]
    return data, mime, checks


def _flatten(png_path, fmt, dpi):
    from PIL import Image
    with Image.open(png_path) as im:
        rgb = Image.new("RGB", im.size, "white")
        rgb.paste(im, mask=im.split()[-1] if im.mode == "RGBA" else None)
        buf = io.BytesIO()
        kwargs = {"dpi": (dpi, dpi)}
        if fmt == "TIFF":
            kwargs["compression"] = "tiff_lzw"
        rgb.save(buf, fmt, **kwargs)
        return buf.getvalue()


def preview_png(samples, fmt=None, *, groups=None, dpi=150):
    fig, f = render(samples, fmt, groups=groups)
    try:
        buf = io.BytesIO()
        with rc_context({"savefig.bbox": None}):
            fig.savefig(buf, format="png", dpi=dpi, bbox_inches=None, facecolor="white")
        checks = preflight(fig, f["journal"], _column(f["width_mm"]), stage="manuscript",
                           caption_lines=int(f["caption_lines"]))
    finally:
        plt.close(fig)
    return buf.getvalue(), checks


def font_used(fmt=None):
    """Name of the font Matplotlib actually resolves for the chosen family (fallback is reported)."""
    from matplotlib import font_manager
    f = validate_format(fmt)
    with rc_context(_style(f)):
        path = font_manager.findfont(font_manager.FontProperties(family=["sans-serif"]), fallback_to_default=True)
    return font_manager.get_font(path).family_name
