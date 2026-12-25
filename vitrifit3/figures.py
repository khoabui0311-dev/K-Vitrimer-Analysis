"""The figure frame that every method shares. A method gives plot snapshots of the 2.1 renderer, and this file draws them.

Nothing is calculated here.
"""
from __future__ import annotations

import re
from typing import Literal

from pydantic import Field, StrictBool, StrictStr

from vitrifit2 import figure_text
from vitrifit2.figure_composer import render_composition

from .common import Strict

COLOR = r"^#[0-9a-fA-F]{6}$"
NO_LIBRARY = "Source not saved in the Research Library"  # there is no library in version 3
GAP = re.compile(r"(.+) · (\d+) gap\(s\) on the displayed axes\. Source data retained\.")
MARKERS = Literal["circle", "square", "diamond", "triangle", "cross"]


class Axis(Strict):
    title: StrictStr = Field(max_length=200)
    min: float | None = None
    max: float | None = None


class Axes(Strict):
    x: Axis
    y: Axis


class Look(Strict):
    color: StrictStr = Field(pattern=COLOR)
    marker: MARKERS = "circle"
    label: StrictStr = Field(max_length=200)
    visible: StrictBool = True


class Style(Strict):
    """The look that every method offers. A method adds its own settings in a subclass."""
    width_mm: float = Field(ge=50, le=400)
    height_mm: float = Field(ge=45, le=400)
    font: StrictStr
    label_size: float = Field(ge=4, le=30)
    tick_size: float = Field(ge=4, le=30)
    legend_size: float = Field(ge=4, le=16)
    line_width: float = Field(ge=.1, le=8)
    marker_size: float = Field(ge=1, le=20)
    open_markers: StrictBool = True
    legend: Literal["none", "best", "upper left", "upper right", "lower left", "lower right", "below"] = "best"
    letters: StrictBool = True
    transparent: StrictBool = False


def axis_settings(axis, unit, log):
    manual = axis.min is not None or axis.max is not None
    if manual and (axis.min is None or axis.max is None):
        raise ValueError(f"Enter both limits of “{axis.title}”, or none")
    return {"title": axis.title, "unit": unit, "scale": "log" if log else "linear", "rangeMode": "manual" if manual else "auto",
            "min": str(axis.min) if manual else "", "max": str(axis.max) if manual else "", "tickSpacing": "", "reverse": False}


def trace(fig, look, **more):
    return {"axis": "y1", "visible": True, "inLegend": True, "color": look.color, "width": fig.line_width, "size": fig.marker_size,
            "marker": look.marker, "dash": "none", "fill": "open" if fig.open_markers and look.marker != "cross" else "filled", **more}


def design(snaps: list[dict], fig: Style, dpi=300) -> dict:
    columns = 2 if len(snaps) == 2 and fig.width_mm >= 100 else 1
    return {"columns": columns,
            "panels": [{"kind": "snapshot", "snapshot": s, "legend": fig.legend != "none",
                        "legend_position": fig.legend if fig.legend != "none" else "best"} for s in snaps],
            "style": {"pub_preset": "Custom", "pub_w": fig.width_mm / 10, "pub_h": fig.height_mm / 10, "pub_dpi": dpi,
                      "pub_transparent": fig.transparent, "pub_relfont_family": fig.font, "pub_rel_lbl_sz": fig.label_size,
                      "pub_rel_num_sz": fig.tick_size, "pub_rellegfont": fig.legend_size, "pub_text_mode": "scientific",
                      "pub_panel_label": "a" if fig.letters and len(snaps) > 1 else "none"}}


def render(snaps: list[dict], notes: list[str], fig: Style, fmt: str, dpi: int = 300, *, preview=False):
    """(file, content type, notes the reader of the figure needs)."""
    notes = list(notes)
    content, mime, _, manifest = render_composition(None, design(snaps, fig, dpi), "png" if preview else fmt, dpi, preview=preview,
                                                    studio={} if preview else None)
    found, hidden = [], 0
    for panel in manifest["panels"]:
        measured = {s["label"] for s in panel["sources"] if s["role"] == "measured"}
        for note in panel.get("limitations", []) + panel.get("disclosures", []):
            gap = GAP.fullmatch(note)
            if gap:  # one line instead of one per curve and per fit
                hidden += int(gap[2]) if gap[1] in measured else 0
            elif not note.startswith(NO_LIBRARY) and note not in found:
                found.append(note)
    if hidden:
        notes.append(f"{hidden} measured point(s) at or below zero cannot be shown on the log axis. They stay in the analysis.")
    notes += found
    return content, mime, notes


def options():
    return {"fonts": [f["family"] for f in figure_text.fonts()]}
