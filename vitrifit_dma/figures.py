"""Publication figures for DMA temperature ramps.

The same Matplotlib renderer draws the on-screen preview and the exported file, at the
exact physical size (Library PUB-FIGURE-01), and checks it against ACS artwork rules
(Library PUB-PREFLIGHT-01; warnings only, export is never blocked).

Templates
    F1  one sample: E′ (log, left) and tan δ (right)
    F2  several samples: E′ (top, log) and tan δ (bottom), shared temperature axis
    F3  one sample: E′ and E″ (log, left) and tan δ (right)
    F4  summary: Tα and ν per sample, optional mean ± SD of user-chosen groups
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
}


class FigureError(ValueError):
    pass


def _num(v, name, *, positive=True, allow_none=False):
    if v is None and allow_none:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or (positive and v <= 0):
        raise FigureError(f"{name} must be a {'positive ' if positive else ''}finite number")
    return float(v)


def validate_format(fmt):
    """Merge with defaults and validate; unknown keys are refused (no silent ignore)."""
    fmt = fmt or {}
    unknown = set(fmt) - set(DEFAULT_FORMAT)
    if unknown:
        raise FigureError("Unknown format settings: " + ", ".join(sorted(unknown)))
    f = copy.deepcopy(DEFAULT_FORMAT)
    f.update(copy.deepcopy(fmt))
    if f["template"] not in TEMPLATES:
        raise FigureError("Unknown template")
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
                    ax.errorbar(i + 0.2, c[key]["mean"], yerr=c[key]["sd"] or 0, fmt="_", color="0.15",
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


def render(samples, fmt=None, *, groups=None):
    """Return a Matplotlib Figure at the exact physical size. samples: [{sample_id, label, trace, analysis}]."""
    f = validate_format(fmt)
    if not samples:
        raise FigureError("Select at least one sample")
    t = f["template"]
    layout = {"F1": [["a"]], "F3": [["a"]], "F2": [["a"], ["b"]], "F4": [["a", "b"]]}[t]
    with publication_style(f["font_pt"]), rc_context(_style(f)):
        fig, axes = create_mosaic(layout, f["width_mm"], f["height_mm"],
                                  sharex=(t == "F2"))
        if t in ("F1", "F3"):
            _dual(axes["a"], f, samples[0], _color(f, samples[0], 0), with_loss=(t == "F3"))
        elif t == "F2":
            _f2(axes, f, samples)
        else:
            _f4(axes, f, samples, groups)
        fig.get_layout_engine().set(w_pad=1 / 72, h_pad=1 / 72, wspace=0.02, hspace=0.02)
    return fig, f


def plotted_data_csv(samples, fmt=None):
    """The exact numbers drawn (analysed segment, display units) for the figure's source-data file."""
    f = validate_format(fmt)
    scale = MODULUS_SCALES[f["modulus_unit"]]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["sample_id", "label", "source_row_id", "temperature_c", f"storage_{f['modulus_unit']}",
                f"loss_{f['modulus_unit']}", "tan_delta"])
    for s in samples:
        tr = s["trace"]
        an = s.get("analysis")
        a, b = (an["segment"]["row_start"], an["segment"]["row_end"] + 1) if an else (0, len(tr["row_ids"]))
        for i in range(a, b):
            w.writerow([s["sample_id"], s["label"], tr["row_ids"][i], repr(tr["temperature_c"][i]),
                        repr(tr["storage_pa"][i] / scale), repr(tr["loss_pa"][i] / scale), repr(tr["tan_delta"][i])])
    return buf.getvalue()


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
