"""The ticks of the Figure tab in the project: removed samples leave it, and an empty choice is never opened as "all"."""
import json

import pytest

from vitrifit_dma.workspace import Workspace


def demo(kind):
    ws = Workspace()
    ws.load_demo()
    return ws, ws.tensile if kind == "tensile" else ws


def reopened(ws, kind):
    new = Workspace()
    new.load_project(json.loads(json.dumps(ws.to_project())))
    return new.tensile if kind == "tensile" else new


@pytest.mark.parametrize("kind", ["dma", "tensile"])
def test_a_removed_sample_leaves_the_figure(kind):
    ws, target = demo(kind)
    first, second, *_ = target.order
    target.set_figure_format(target.figure_format, [first, second])
    target.remove(first)
    assert target.figure_samples == [second]
    assert len(target.figure_inputs()[0]) == 1
    assert reopened(ws, kind).figure_samples == [second]


@pytest.mark.parametrize("kind", ["dma", "tensile"])
def test_no_tick_is_not_every_tick(kind):
    ws, target = demo(kind)
    assert target.figure_samples is None and reopened(ws, kind).figure_samples is None  # never chosen: all included samples
    target.set_figure_format(target.figure_format, [])
    assert reopened(ws, kind).figure_samples == []
    target.set_figure_format(target.figure_format, target.order[:1])
    target.remove(target.order[0])  # the only ticked one
    assert target.figure_samples == [] and reopened(ws, kind).figure_samples == []
