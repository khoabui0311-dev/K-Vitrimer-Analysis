"""FS-03. Caption notes state n and the error bar only from the drawn values."""
import numpy as np
import pytest
from matplotlib import pyplot as plt

from vitrifit_dma import figures
from vitrifit_dma.workspace import Workspace


def sample(sid, value, valid=True):
    return {"sample_id": sid, "label": sid, "trace": {}, "analysis": {"items": [
        {"quantity": "tensile_strength", "value": value, "valid": valid}]}}


SAMPLES = [sample("a1", 10e6), sample("a2", 16e6), sample("a3", 1, False), sample("b1", 20e6), sample("c1", 1, False)]
GROUPS = [{"name": "A", "members": ["a1", "a2", "a3"]}, {"name": "B", "members": ["b1"]}, {"name": "C", "members": ["c1"]}]
T4 = {"template": "T4", "bar_property": "tensile_strength"}


def test_bar_chart_notes_match_the_drawn_error_bars():
    notes = figures.caption_notes(SAMPLES, T4, GROUPS)
    assert notes[-1] == "σmax (MPa): A, n = 2 (1 without a valid value); B, n = 1."
    assert "± 1 sample standard deviation" in notes[1] and "n = 1 no SD" in notes[2]
    fig, _ = figures.render(SAMPLES, T4, groups=GROUPS)
    try:
        ax = fig.axes[0]
        bars = next(c for c in ax.containers if hasattr(c, "errorbar") and c.errorbar)
        half = [abs(np.diff(s[:, 1])[0]) / 2 for s in bars.errorbar[2][0].get_segments() if len(s) == 2]
        assert half[0] == pytest.approx(np.std([10, 16], ddof=1)) and all(h == 0 or np.isnan(h) for h in half[1:])
    finally:
        plt.close(fig)


def test_no_statistics_means_no_statement():
    assert figures.caption_notes(SAMPLES, {"template": "T1"}, GROUPS) == []
    assert figures.caption_notes(SAMPLES, {"template": "T2"}, None) == []
    assert figures.caption_notes([SAMPLES[2]], T4, [{"name": "A", "members": ["a3"]}]) == []
    single = figures.caption_notes(SAMPLES, T4, GROUPS[1:])
    assert not any("standard deviation" in n for n in single)
    assert "Points" not in figures.caption_notes(SAMPLES, {**T4, "bar_points": False}, GROUPS)[0]


def test_summary_figures_use_the_replicate_counts():
    ws = Workspace()
    ws.load_demo()
    for target, template in ((ws.tensile, "T2"), (ws, "F4")):
        target.set_groups(True, target.groups)
        target.set_figure_format({"template": template})
        samples, groups = target.figure_inputs()
        notes = figures.caption_notes(samples, target.figure_format, groups)
        assert notes[0].startswith("Horizontal marks show the mean")
        assert all(g["name"] in notes[-1] for g in groups)
        assert figures.caption_notes(samples, {**target.figure_format, "summary_show_groups": False}, groups) == []
