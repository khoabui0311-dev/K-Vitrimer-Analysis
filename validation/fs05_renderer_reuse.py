"""Evidence for one figure renderer (audit P2-15): do the separate export paths draw the same values as the composer?

    python -m validation.fs05_renderer_reuse

Compares the finished Matplotlib figures, before they are written to a file. Synthetic data only.
"""
import json
import sys
import tempfile
import warnings
from pathlib import Path

import numpy as np
from matplotlib.collections import LineCollection
from matplotlib.patches import Rectangle

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
warnings.filterwarnings("ignore")

from tests.test_fs04_mechanical_transfer import design, sent  # noqa: E402
from vitrifit2 import figure_composer, publication_export  # noqa: E402
from vitrifit2.persistence import VitriFitStore  # noqa: E402
from vitrifit2.science import fit_saved_curve  # noqa: E402
from vitrifit_dma import figures  # noqa: E402
from vitrifit_dma.workspace import Workspace  # noqa: E402


def fits(folder):
    store, t = VitriFitStore(Path(folder) / "library"), np.geomspace(.02, 300, 160)
    sample = store.create_sample(store.create_project("Synthetic"), "Film")
    curves = store.import_experiment(sample, "n.csv", b"n", [
        {"source_curve_id": str(c), "temperature_c": c, "time_s": t.tolist(), "modulus_mpa": np.exp(-t / tau).tolist()}
        for c, tau in ((100, 40), (120, 15), (140, 6))])["curve_ids"]
    return store, [fit_saved_curve(store, c, "Maxwell")["run_id"] for c in curves]


def drawn(fig):
    """Curves, bars and SD whiskers of a figure as numbers in display units, and the limits of its axes."""
    curves, bars, whiskers, limits = [], [], [], []
    for ax in fig.axes:
        if not ax.get_visible():
            continue
        limits.append([round(float(v), 9) for v in (*ax.get_xlim(), *ax.get_ylim())])
        for line in ax.get_lines():
            x, y = (np.asarray(v, float) for v in line.get_data(orig=False))
            if line.get_transform() == ax.transData and np.isfinite(y).any() and line.get_marker() != "_":
                curves.append(np.array([x, y]))
        bars += [float(p.get_height()) for p in ax.patches if isinstance(p, Rectangle) and p.get_height()]
        whiskers += [float(np.ptp(seg[:, 1])) for c in ax.collections if isinstance(c, LineCollection) for seg in c.get_segments() if len(seg) == 2]
        for cloud in ax.collections:
            if not isinstance(cloud, LineCollection) and len(cloud.get_offsets()):
                curves += [np.array([[np.nan], [y]]) for y in np.asarray(cloud.get_offsets(), float)[:, 1]]
    return curves, bars, whiskers, limits


def capture(module, call):
    """The figure that a render function hands to the shared file writer."""
    kept, write = [], module.figure_bytes

    def keep(fig, *args, **kwargs):
        kept.append(drawn(fig))
        return write(fig, *args, **kwargs)
    module.figure_bytes = keep
    try:
        call()
    finally:
        module.figure_bytes = write
    return kept[0]


def compare(old, new):
    """How many curves of the old figure the new one draws with the same points, and the largest relative difference."""
    left, same, worst = list(new[0]), 0, 0.
    for c in old[0]:
        for i, d in enumerate(left):
            if c.shape == d.shape and np.allclose(c, d, rtol=1e-9, atol=1e-12, equal_nan=True):
                scale = np.maximum(np.abs(c), 1e-300)
                worst = max(worst, float(np.nanmax(np.abs(c - d) / scale)))
                same += 1
                del left[i]
                break
    numbers = lambda a, b: len(a) == len(b) and np.allclose(sorted(a), sorted(b), rtol=1e-9)
    return {"curves": f"{same} of {len(old[0])}", "only in the composer": len(left), "largest relative difference": worst,
            "bars": numbers(old[1], new[1]) if old[1] or new[1] else "none", "SD": numbers(old[2], new[2]) if old[2] or new[2] else "none",
            "same limits": old[3] == new[3]}


def main():
    report = {}
    ws = Workspace()
    ws.load_demo()
    ws.averaging = ws.tensile.averaging = True
    for template in ("F1", "F2", "F3", "F4", "T1", "T2", "T3", "T4"):
        transfer, samples, groups = sent(ws, template)
        fmt = (ws.tensile if template[0] == "T" else ws).figure_format
        fig, _ = figures.render(samples, fmt, groups=groups)
        old = drawn(fig)
        figures.plt.close(fig)
        new = capture(figure_composer, lambda: figure_composer.render_composition(None, design(transfer["panels"]), "svg"))
        report[f"DMA & Tensile {template}"] = compare(old, new)
    with tempfile.TemporaryDirectory() as folder:
        store, runs = fits(folder)
        settings = {"pub_preset": "Custom", "pub_w": 9., "pub_h": 7.}
        for kind in ("relaxation", "kinetics"):
            old = capture(publication_export, lambda: publication_export.export_publication_figure(store, runs, kind, settings, "svg"))
            one = {"columns": 1, "style": settings, "panels": [{"kind": kind, "run_ids": runs}]}
            new = capture(figure_composer, lambda: figure_composer.render_composition(store, one, "svg"))
            report[f"Quick export, {kind}"] = compare(old, new)
    print(json.dumps(report, indent=1))
    return report


if __name__ == "__main__":
    main()
