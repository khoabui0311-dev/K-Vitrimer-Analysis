"""Recover data coordinates from an exported Matplotlib SVG without using the app's numbers.

Only the axes frame (patch) and the drawn line paths are read. The axis limits must be known (set manually).
"""
import re
from xml.etree import ElementTree
import numpy as np

NS = "{http://www.w3.org/2000/svg}"


def _pts(d):
    return np.array([[float(a), float(b)] for a, b in re.findall(r"[ML]\s*(-?[\d.eE+-]+)\s+(-?[\d.eE+-]+)", d)])


def _segments(d):
    """Split on M so that intentional gaps stay visible."""
    return [_pts("M" + s) for s in d.split("M") if s.strip()]


def axes_groups(svg):
    root = ElementTree.fromstring(svg)
    return root, [g for g in root.iter(NS + "g") if re.fullmatch(r"axes_\d+", g.get("id", ""))]


def frame(ax):
    patch = next(g for g in ax if re.fullmatch(r"patch_\d+", g.get("id", "")))
    p = _pts(patch.find(NS + "path").get("d"))
    return p[:, 0].min(), p[:, 0].max(), p[:, 1].min(), p[:, 1].max()


def to_data(pts, box, xlim, ylim, xlog=False, ylog=False):
    fx = (pts[:, 0] - box[0]) / (box[1] - box[0])
    fy = (box[3] - pts[:, 1]) / (box[3] - box[2])

    def inv(f, lim, log):
        a, b = (np.log10(lim) if log else lim)
        v = a + f * (b - a)
        return 10 ** v if log else v
    return np.c_[inv(fx, xlim, xlog), inv(fy, ylim, ylog)]


def curves(ax):
    """Line2D groups that are direct children of the axes (ticks live inside matplotlib.axis groups)."""
    out = []
    for g in ax:
        if not re.fullmatch(r"line2d_\d+", g.get("id", "")):
            continue
        path = g.find(NS + "path")
        uses = [(float(u.get("x")), float(u.get("y"))) for u in g.iter(NS + "use")]
        out.append({"segments": _segments(path.get("d")) if path is not None else [],
                    "style": path.get("style") if path is not None else "", "markers": np.array(uses)})
    return out
