"""Figure-level parts: one legend for all panels, plot areas of an exact size, tick style and panel titles."""
from __future__ import annotations

import numpy as np
from matplotlib import ticker
from matplotlib.collections import PathCollection
from matplotlib.colors import to_hex
from matplotlib.container import BarContainer
from matplotlib.lines import Line2D
from matplotlib.transforms import Bbox

from .figure_text import FALLBACK, write

PLACES = {"below": "lower center", "above": "upper center", "right": "center right"}
MM = 25.4
GAP = 1.5 / MM  # inches between the legend and the panels


def _look(handle):
    """What a reader sees in the legend. Only entries that look the same may be joined."""
    if isinstance(handle, Line2D):
        return ("line", to_hex(handle.get_color()), str(handle.get_marker()), handle.get_markersize(), str(handle.get_linestyle()),
                handle.get_linewidth(), str(handle.get_markerfacecolor()), handle.get_alpha())
    if isinstance(handle, PathCollection):
        return ("points", *(np.round(v, 6).tobytes() for v in (handle.get_facecolor(), handle.get_edgecolor(), handle.get_sizes())),
                *(p.vertices.tobytes() for p in handle.get_paths()))
    if isinstance(handle, BarContainer) and handle.patches:
        p = handle.patches[0]
        return ("bars", p.get_facecolor(), p.get_edgecolor(), p.get_linewidth(), p.get_hatch())
    return ("other", id(handle))


def merge(entries):
    """Join equal entries of several panels. An equal name with another look gets its panel letter,
    and its number among the curves of that name if the panel has several.

    entries: dicts with name, handle, panel (letter) and write (None, or the mode for a typed text)."""
    kept, looks = [], {}
    for e in entries:
        known = looks.setdefault(e["name"], {})
        look = _look(e["handle"])
        if look not in known:
            known[look] = e
            kept.append(e)
    def told(e):
        same = looks[e["name"]].values()
        if len(same) < 2:
            return e
        here = [k for k in same if k["panel"] == e["panel"]]       # in the order of the curve list
        place = f"{e['panel']}, {here.index(e) + 1}" if len(here) > 1 else e["panel"]
        return {**e, "name": f"{e['name']} ({place})"}
    return [told(e) for e in kept]


def reserve_note(fig, note, style):
    """Keep the warning at the foot of the page clear of a legend below the panels and of plot areas of an exact size.

    Returns the height it takes from the page. Other layouts leave its room themselves."""
    if style.get("pub_shared_legend") != "below" and not any(style.get(k) for k in ("pub_plot_w_mm", "pub_plot_h_mm")):
        return 0.
    height, margin = fig.get_size_inches()[1], style.get("pub_margin_mm", 1.06) / MM
    taken = note.get_window_extent(fig.canvas.get_renderer()).height / fig.dpi + GAP
    if margin >= taken:
        return 0.
    note.set_in_layout(False)
    note.set_position((.5, GAP / 2 / height))
    _make_room(fig, "below", 0, taken / height, margin)
    return taken / height


def draw_legend(fig, entries, style, foot=0.):
    """One legend outside the panels, with as many columns as fit the page. foot: part of the height kept free below."""
    entries = merge(entries)
    if not entries:
        return None
    place, margin = style["pub_shared_legend"], style.get("pub_margin_mm", 1.06) / MM
    width, height = fig.get_size_inches()
    box = (margin / width, margin / height + foot, 1 - 2 * margin / width, 1 - 2 * margin / height - foot)
    scientific, renderer = style.get("pub_text_mode") == "scientific", fig.canvas.get_renderer()
    most = 1 if place == "right" else min(len(entries), style.get("pub_legend_cols") or len(entries))
    for columns in range(most, 0, -1):
        legend = fig.legend([e["handle"] for e in entries], [e["name"] for e in entries], loc=PLACES[place], ncols=columns,
                            bbox_to_anchor=box, bbox_transform=fig.transFigure, fontsize=style["pub_rellegfont"], frameon=False,
                            handletextpad=.4, columnspacing=1., borderaxespad=0)
        for text, e in zip(legend.get_texts(), entries):
            if scientific:
                text.set_fontfamily([style["pub_relfont_family"], FALLBACK])
            if e["typed"]:
                write(text, e["name"], scientific)
        size = legend.get_window_extent(renderer)
        if size.width <= box[2] * width * fig.dpi + 1:
            _make_room(fig, place, (size.width / fig.dpi + GAP) / width, (size.height / fig.dpi + GAP) / height, margin)
            return legend
        legend.remove()
    raise ValueError("The shared legend is wider than the page. Reduce its font or shorten the names.")


def _make_room(fig, place, w, h, margin):
    """The automatic layout leaves the strip of the legend free. It cannot do this itself for a placed legend."""
    engine, (width, height) = fig.get_layout_engine(), fig.get_size_inches()
    if engine.get()["rect"] == (0, 0, 1, 1):
        rect = (0, 0, 1, 1)
        w, h = w + margin / width, h + margin / height
    else:
        rect = engine.get()["rect"]
    x, y, dx, dy = rect
    if min(dx - w * (place == "right"), dy - h * (place != "right")) < .2:
        raise ValueError("The shared legend leaves no room for the panels. Enlarge the figure or reduce the legend font.")
    engine.set(rect=(x, y, dx - w, dy) if place == "right" else (x, y + h, dx, dy - h) if place == "below" else (x, y, dx, dy - h))


def exact_plot_areas(fig, pairs, style):
    """Give every plot area the chosen size in mm. Each shrinks towards its upper left corner, so rows and columns stay
    aligned, and the whole block is then centred in the space the panels have."""
    wanted = style.get("pub_plot_w_mm"), style.get("pub_plot_h_mm")
    if not any(wanted):
        return
    fig.canvas.draw()  # the automatic layout gives the largest size that fits
    rect = fig.get_layout_engine().get()["rect"]
    fig.set_layout_engine(None)
    page = [v * MM for v in fig.get_size_inches()]
    boxes = [ax.get_position() for ax, _ in pairs]
    room = min(b.width for b in boxes) * page[0], min(b.height for b in boxes) * page[1]
    for name, want, most in zip(("wide", "high"), wanted, room):
        if want and want > most + .005:
            raise ValueError(f"Plot areas can be at most {np.floor(most * 100) / 100:g} mm {name} on this page. Enlarge the page or reduce text and gaps.")
    for (ax, _), b in zip(pairs, boxes):
        w = (wanted[0] / page[0]) if wanted[0] else b.width
        h = (wanted[1] / page[1]) if wanted[1] else b.height
        ax.set_position([b.x0, b.y1 - h, w, h])  # its right axis follows
    fig.canvas.draw()  # shorter axes can choose other tick labels, so the block is measured again
    renderer = fig.canvas.get_renderer()
    block = Bbox.union([ax.get_tightbbox(renderer) for host, twin in pairs for ax in (host, *twin.values())]).transformed(fig.transFigure.inverted())
    dx, dy = rect[0] + rect[2] / 2 - (block.x0 + block.x1) / 2, rect[1] + rect[3] / 2 - (block.y0 + block.y1) / 2
    for ax, _ in pairs:
        x, y, w, h = ax.get_position().bounds
        ax.set_position([x + dx, y + dy, w, h])


def ticks(ax, twin, style, categories):
    """Tick direction, length and minor ticks of one panel."""
    for each in (ax, *twin.values()):
        for which in ("x", "y"):
            if which == "x" and categories:
                continue
            if "pub_tick_dir" in style:
                each.tick_params(axis=which, which="both", direction=style["pub_tick_dir"])
            if "pub_tick_len" in style:
                each.tick_params(axis=which, which="major", length=style["pub_tick_len"])
                each.tick_params(axis=which, which="minor", length=style["pub_tick_len"] * .625)
            axis = getattr(each, which + "axis")
            if style.get("pub_minor_ticks") is False:
                axis.set_minor_locator(ticker.NullLocator())
            elif style.get("pub_minor_ticks") and axis.get_scale() == "linear":
                axis.set_minor_locator(ticker.AutoMinorLocator())


def panel_title(ax, panel, style):
    if panel.get("title"):
        write(ax.set_title(" ", loc="center", fontsize=style["pub_rel_lbl_sz"]), panel["title"], style.get("pub_text_mode") == "scientific")
