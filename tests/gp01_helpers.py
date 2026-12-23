"""Plots of workbook columns with coordinates known in advance, and readers of the exported files."""
import re
import zlib
from xml.etree import ElementTree

import numpy as np

from vitrifit2.figure_composer import render_composition

COLORS = ["#126a77", "#ba581d", "#5556a8", "#ae3c74", "#408345"]
NS = "{http://www.w3.org/2000/svg}"


def axis(title="Quantity", unit="MPa", **more):
    return {"title": title, "unit": unit, "scale": "linear", "rangeMode": "auto", "min": "", "max": "", "tickSpacing": "",
            "reverse": False, **more}


def limits(low, high, title="Quantity", unit="MPa", **more):
    return axis(title, unit, **{"rangeMode": "manual", "min": str(low), "max": str(high), **more})


def trace(i=0, x=(), y=(), plot="curve", **more):
    n = len(more.get("categories") or x)
    return {"x": list(x), "y": list(y), "rows": list(range(1, n + 1)), "plot": plot, "role": "data", "axis": "y1", "visible": True,
            "inLegend": True, "label": f"Series {i + 1}", "color": COLORS[i], "width": 1.0, "size": 4, "marker": "circle", "dash": "solid",
            "xUnit": "s", "yUnit": "MPa", "xQuantity": "Time", "yQuantity": "Stress",
            "pin": {"workbook_id": "w", "x_id": "a", "y_id": "b", "title": "Synthetic"}, **more}


def column(values, unit="MPa", name="SD"):
    return {"values": list(values), "unit": unit, "name": name, "id": "e"}


def plot(traces, mode="number", x=None, y1=None, **more):
    axes = {"x": x or axis("Time", "1" if mode == "category" else "s"), "y1": y1 or axis("Stress")}
    axes.update({k: more.pop(k) for k in ("y2", "y3") if k in more})
    return {"kind": "plot", "x_mode": mode, "axes": axes, "traces": traces, **more}


def bars(arrangement="grouped", basis="values", error="none", width=.8, gap=0.):
    return {"arrangement": arrangement, "basis": basis, "error": error, "width": width, "gap": gap}


def bins(measure="count", arrangement="overlay", unit="s", **how):
    return {"bins": how, "measure": measure, "arrangement": arrangement, "unit": unit}


def design(*snaps, legend=False, style=None, **panel):
    return {"columns": min(2, len(snaps)), "panels": [{"kind": "snapshot", "snapshot": s, "legend": legend, **panel} for s in snaps],
            "style": {"pub_preset": "Custom", "pub_w": 14, "pub_h": 9, "pub_text_mode": "scientific", **(style or {})}}


def render(snap, fmt="svg", **more):
    content, _, _, manifest = render_composition(None, snap if "panels" in snap else design(snap, **more), fmt, 300)
    return content, manifest["panels"][0]


# ------------------------------------------------------------ SVG

def points(d):
    return np.array([[float(v) for v in p] for p in re.findall(r"[ML] (-?[\d.]+) (-?[\d.]+)", d)])


class Svg:
    """Artists of an exported SVG in data coordinates. The plot area is read from its background rectangle."""

    def __init__(self, content, panel=0):
        self.root = ElementTree.fromstring(content)
        # The first patch of an axes group is its background, the plot area.
        axes = [g for g in self.root.iter(NS + "g") if re.fullmatch(r"axes_\d+", g.get("id", ""))]
        p = points(axes[panel].find(f"{NS}g/{NS}path").get("d"))
        self.x0, self.y0, self.x1, self.y1 = p[:, 0].min(), p[:, 1].max(), p[:, 0].max(), p[:, 1].min()

    def ids(self, prefix):
        return [g for g in self.root.iter(NS + "g") if g.get("id", "").startswith(prefix)]

    def data(self, p, x, y):
        """Page points as values, for limits (low, high) or ("log", low, high). Reversed axes have low > high."""
        def one(f, lim):
            return 10 ** (np.log10(lim[1]) + f * np.log10(lim[2] / lim[1])) if lim[0] == "log" else lim[0] + f * (lim[1] - lim[0])
        return np.column_stack([one((p[:, 0] - self.x0) / (self.x1 - self.x0), x), one((p[:, 1] - self.y0) / (self.y1 - self.y0), y)])

    def path(self, gid, x, y):
        group, = [g for g in self.root.iter(NS + "g") if g.get("id") == gid]
        return self.data(points(group.find(NS + "path").get("d")), x, y)

    def markers(self, gid, x, y):
        group, = [g for g in self.root.iter(NS + "g") if g.get("id") == gid]
        return self.data(np.array([[float(u.get("x")), float(u.get("y"))] for u in group.iter(NS + "use")]), x, y)

    def bars(self, key, x, y):
        """(left, right, start or end, other end) of each bar of one series."""
        found = sorted(self.ids(f"bar-{key}-"), key=lambda g: int(g.get("id").rsplit("-", 1)[1]))
        out = [self.data(points(g.find(NS + "path").get("d")), x, y) for g in found]
        return np.array([[p[:, 0].min(), p[:, 0].max(), p[:, 1].min(), p[:, 1].max()] for p in out])

    def segments(self, gid, x, y):
        groups = [g for g in self.root.iter(NS + "g") if g.get("id") == gid]
        return [self.data(points(p.get("d")), x, y) for g in groups for p in g.iter(NS + "path") if len(points(p.get("d"))) == 2]


# ------------------------------------------------------------ PDF

def pdf_paths(content):
    """(operator, line colour, fill colour, points) of every path on the page of a Matplotlib PDF."""
    streams = [zlib.decompress(m[1]) for m in re.finditer(rb"/FlateDecode[^>]*>>\s*stream\r?\n(.*?)\r?\nendstream", content, re.S)
               if m[1][:1] == b"x"]
    page = max((s for s in streams if b" m\n" in s and b" l\n" in s and b" cm" in s or b" m\n" in s and b" RG" in s), key=len).decode("latin1")
    out, stack, path, numbers, state = [], [], [], [], {"RG": None, "rg": None}
    for token in re.findall(r"\((?:\\.|[^\\)])*\)|\[[^\]]*\]|/[^\s]+|[^\s]+", page):
        if re.fullmatch(r"-?\d*\.?\d+", token):
            numbers.append(float(token))
            continue
        if token in ("m", "l"):
            path.append(numbers[-2:])
        elif token == "re":
            x, y, w, h = numbers[-4:]
            path += [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]
        elif token in ("RG", "rg"):
            state[token] = "#" + "".join(f"{round(v * 255):02x}" for v in numbers[-3:])
        elif token in ("G", "g"):
            state["RG" if token == "G" else "rg"] = "#" + f"{round(numbers[-1] * 255):02x}" * 3
        elif token == "q":
            stack.append(dict(state))
        elif token == "Q":
            state = stack.pop()
        elif token in ("S", "s", "f", "F", "B", "b", "n", "B*", "b*", "f*"):
            out.append((token, state["RG"], state["rg"], np.array(path)))
            path = []
        if not token.startswith("/"):
            numbers = []
    return out
