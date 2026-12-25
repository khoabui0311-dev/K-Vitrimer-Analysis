"""Spectra above each other, as recorded or converted, with the measured bands if wanted. The settings change the look only."""
from __future__ import annotations

from fractions import Fraction
from typing import Literal

from pydantic import StrictBool, StrictStr

from vitrifit2.vendor import kpa_ftir as core
from vitrifit3.figures import Axes, Look, Style, axis_settings, trace

from .bands import Ftir

MAX_COORDINATES, MAX_TRACES = 90_000, 80  # the renderer draws up to 100,000 coordinates and 80 lines


class Figure(Style):
    offset: float = 0.
    reverse: StrictBool = True
    show_bands: StrictBool = False
    normalize: Literal["", "height", "area"] = ""
    axes: Axes
    spectra: dict[StrictStr, Look]


def thin(x, y, budget):
    """Places of the lowest and highest value of every stretch, and the gaps. Everything when it fits."""
    n = len(x)
    if n <= budget:
        return range(n), 1
    step, keep = -(-3 * n // budget), set()
    for a in range(0, n, step):
        part = [i for i in range(a, min(a + step, n)) if x[i] is not None and y[i] is not None]
        if part:
            keep |= {min(part, key=y.__getitem__), max(part, key=y.__getitem__)}
        gap = next((i for i in range(a, min(a + step, n)) if x[i] is None or y[i] is None), None)
        if gap is not None:
            keep.add(gap)
    return sorted(keep | {0, n - 1}), step


def panels(a: Ftir, fig: Figure):
    notes, drawn = [], []
    for s in a.spectra:
        look, t, r = fig.spectra.get(s.id), a.trace(s), a.result(s)
        if not look or not look.visible:
            continue
        if not t:
            notes.append(f"{look.label} · Not confirmed or not read yet, not drawn.")
            continue
        x, y, first, unit, title, divisor = t["x"], t["y"], s.pick.first_row, t["unit"], t["title"], None
        if fig.normalize:
            if not r or r["construction"]["reference"] is None:
                notes.append(f"{look.label} · No current result with a reference band, so it cannot be normalized. Not drawn.")
                continue
            start = r["first_row"] - first
            x, y, first = x[start:start + r["points"]], y[start:start + r["points"]], r["first_row"]
            n = core.ftir_normalize([Fraction(repr(v)) for v in y], r["construction"], quantity=fig.normalize)
            y, unit, divisor = [float(v) for v in n["signal"]], n["unit"], n["divisor"]
            title = f"{title} / B{r['construction']['reference'] + 1} {fig.normalize}"
        kind = (t["x_unit"], unit, title)
        if drawn and drawn[0]["kind"] != kind:
            notes.append(f"{look.label} · Not drawn: it is {title.lower()} against {t['x_unit']}, and the first spectrum is not.")
            continue
        drawn.append({"s": s, "look": look, "r": r, "x": x, "y": y, "first": first, "kind": kind, "divisor": divisor, "missing": t["missing"]})
    if not drawn:
        raise ValueError("There is no spectrum to draw. " + " ".join(notes))
    (x_unit, unit, title), traces, thinned = drawn[0]["kind"], [], 0
    for i, d in enumerate(drawn):
        look, r = d["look"], d["r"]
        common = {"xUnit": x_unit, "yUnit": unit, "xQuantity": "Wavelength" if x_unit == "µm" else "Wavenumber", "yQuantity": title,
                  "pin": {"title": d["s"].name, "source_sha256": d["s"].pick.source, **({"result_digest": r["digest"]} if r else {})},
                  **({"offset": fig.offset * i} if fig.offset * i else {})}
        at, step = thin(d["x"], d["y"], MAX_COORDINATES // len(drawn))
        thinned = max(thinned, step)
        traces.append(trace(fig, look, x=[d["x"][k] for k in at], y=[d["y"][k] for k in at], rows=[d["first"] + k for k in at], label=look.label,
                            role="signal", **common) | {"marker": "none", "dash": "solid"})
        if d["missing"]:
            notes.append(f"{look.label} · {d['missing']} row(s) without a number are left as gaps.")
        if fig.show_bands and r:
            for line in r["series"]:
                y = [float(Fraction(repr(v)) / d["divisor"]) for v in line["y"]] if d["divisor"] else line["y"]
                dot = line["role"] == "marker"
                traces.append(trace(fig, look, x=line["x"], y=y, rows=line["rows"], label=f"{look.label} · {line['name']}", role=line["role"], **common)
                              | {"marker": "diamond" if dot else "none", "dash": "none" if dot else "dash", "inLegend": False, "width": max(.1, fig.line_width * .7)})
        elif fig.show_bands:
            notes.append(f"{look.label} · No current band result, so its bands are not marked.")
    if len(traces) > MAX_TRACES:
        raise ValueError(f"The figure would hold {len(traces)} lines. The limit is {MAX_TRACES}. Hide some spectra or the bands.")
    converted = [d["look"].label for d in drawn if a.trace(d["s"])["request"]["convert"]]
    if converted:
        notes.append(f"Converted to {a.trace(drawn[0]['s'])['title'].lower()} from the recorded signal: {', '.join(converted)}.")
    if fig.offset and len(drawn) > 1:
        notes.append(f"Each spectrum is shifted up by {fig.offset:g} {'' if unit == '1' else unit}".rstrip() + " from the one before it, for clarity.")
    if fig.normalize:
        b = drawn[0]["r"]["construction"]["reference"] + 1
        notes.append(f"Each spectrum is divided by the {fig.normalize} of its own band B{b}{' ' + a.settings.bands[b - 1].name if a.settings.bands[b - 1].name else ''}.")
    if fig.show_bands:
        notes.append("Bands: straight baseline through two measured points; the mark is the largest distance from it.")
    if thinned > 1:
        notes.append(f"Long spectra are drawn through the lowest and highest value of every {thinned} points. The analysis uses all points.")
    axes = {"x": {**axis_settings(fig.axes.x, x_unit, False), "reverse": fig.reverse}, "y1": axis_settings(fig.axes.y, unit, False)}
    return [{"kind": "FTIR", "axes": axes, "traces": traces}], notes
