"""CL-49 universal axis controls acceptance (prepares CX-67). Test/docs only; synthetic data.

Contract: docs/v2/proposals/CL49_AXIS_CONTROLS_ACCEPTANCE.md
  J  - runs tests/js/cl49_axis_contract.test.mjs (oracle, mutants, today's UI helpers, CX-67 adapters).
  P  - publication export: axis settings validate strictly and never change values, sources or results.
"""
import copy
import math
import shutil
import subprocess
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pytest

from vitrifit2.figure_composer import _time_axis, normalize_design, render_composition
from vitrifit2.material_publication import load_material_source, material_panel
from vitrifit2.persistence import VitriFitStore
from vitrifit2.publication_export import _limits
from vitrifit2.sample_profile import create_measurement, create_specimen
from vitrifit2.thermal_workflow import import_thermal_csv

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "tests" / "js" / "cl49_axis_contract.test.mjs"


# ------------------------------------------------------------------ J. JS contract
def _node_supports_strip_types(node):
    out = subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip().lstrip("v")
    major, minor = (int(p) for p in out.split(".")[:2])
    return (major, minor) >= (22, 6)


def test_j_js_axis_contract():
    node = shutil.which("node")
    if not node or not _node_supports_strip_types(node):
        pytest.skip("Node >= 22.6 required for --experimental-strip-types")
    r = subprocess.run([node, "--experimental-strip-types", "--no-warnings", "--test", "--test-reporter=tap", str(JS)],
                       capture_output=True, text=True, cwd=ROOT, timeout=120)
    assert r.returncode == 0, r.stdout[-4000:] + r.stderr[-2000:]
    assert "# fail 0" in r.stdout


# ------------------------------------------------------------------ synthetic store
def _csv(headers, *cols):
    return (",".join(headers) + "\n" + "\n".join(",".join(repr(float(v)) for v in row)
                                               for row in zip(*cols))).encode()


@pytest.fixture
def dma_store(tmp_path):
    store = VitriFitStore(tmp_path / "ws")
    project = store.create_project("Synthetic")
    ids = []
    for i, name in enumerate(["Material A", "Material B"]):
        sample = store.create_sample(project, name)
        spec = create_specimen(store, sample, "Specimen 1")
        m = create_measurement(store, spec, "DMA", "temperature_ramp", {"frequency_hz": 1, "heating_rate_c_min": 3})
        t = np.linspace(-30, 180, 60)
        ep = (1 + i) * (.8 + 900 / (1 + np.exp((t - 40) / 10)))
        epp = ep * .6 * np.exp(-((t - 50) / 20) ** 2)
        ids.append(import_thermal_csv(store, m, "dma.csv", _csv(["T", "Ep", "Epp"], t, ep, epp),
                                      method="temperature_ramp",
                                      columns={"temperature_c": "T", "storage_modulus": "Ep", "loss_modulus": "Epp"},
                                      modulus_unit="MPa"))
    return store, ids


# ------------------------------------------------------------------ P. publication export
@pytest.mark.parametrize("lims,scale,msg", [
    ((10, 10, 1, 2), "linear", "strictly increasing"),        # min == max
    ((20, 10, 1, 2), "linear", "strictly increasing"),        # reversed bounds are refused, never swapped
    ((0, 10, 2, 1), "linear", "strictly increasing"),
    ((math.nan, 10, 1, 2), "linear", "finite"),
    ((0, math.inf, 1, 2), "linear", "finite"),
    ((0, 10, 0, 2), "log", "Logarithmic X"),                  # x min 0 on a log axis
    ((1, 10, -1, 2), "log", "Logarithmic Y"),
])
def test_p1_manual_limits_are_validated_not_repaired(lims, scale, msg):
    fig, ax = plt.subplots()
    try:
        ax.set_xscale(scale); ax.set_yscale(scale)
        style = {"pub_cust_lims": True, "pub_xmin": lims[0], "pub_xmax": lims[1], "pub_ymin": lims[2], "pub_ymax": lims[3]}
        before = (ax.get_xlim(), ax.get_ylim())
        with pytest.raises(ValueError, match=msg):
            _limits(ax, style, "pub_")
        assert (ax.get_xlim(), ax.get_ylim()) == before, "refused limits must not be partially applied"
    finally:
        plt.close(fig)


def test_p2_valid_manual_limits_are_applied_exactly():
    fig, ax = plt.subplots()
    try:
        ax.set_yscale("log")
        assert _limits(ax, {"pub_cust_lims": True, "pub_xmin": -20, "pub_xmax": 150,
                            "pub_ymin": 1e-1, "pub_ymax": 3e3}, "pub_")
        assert ax.get_xlim() == (-20, 150) and ax.get_ylim() == (1e-1, 3e3)
    finally:
        plt.close(fig)


def test_p3_log_time_refuses_zero_time():
    fig, ax = plt.subplots()
    try:
        with pytest.raises(ValueError, match="Log time would hide zero-time"):
            _time_axis(ax, [np.array([0., 1., 10.])], "log")
    finally:
        plt.close(fig)


def test_p4_material_values_identical_across_display_scales(dma_store):
    store, ids = dma_store
    sources = [load_material_source(store, i) for i in ids]
    frozen = copy.deepcopy(sources)
    panels = {s: material_panel("dma_storage", sources, s) for s in ("auto", "linear", "log")}
    for s in ("linear", "log"):
        for a, b in zip(panels["auto"]["ys"], panels[s]["ys"]):
            np.testing.assert_array_equal(a, b)                    # scale is display-only
        for a, b in zip(panels["auto"]["xs"], panels[s]["xs"]):
            np.testing.assert_array_equal(a, b)
        assert panels[s]["conversions"] == panels["auto"]["conversions"]
    assert [p["yscale"] for p in panels.values()] == ["log", "linear", "log"]
    assert sources == frozen, "material_panel must not mutate loaded sources"


def test_p5_log_with_nonpositive_values_is_refused_today(dma_store):
    """Baseline for owner decision D1 (export refuses; Studio hides and counts). Not a defect by itself."""
    store, ids = dma_store
    src = load_material_source(store, ids[0])
    src["results"]["loss_modulus_pa"] = [0.0] + list(src["results"]["loss_modulus_pa"][1:])
    with pytest.raises(ValueError, match="Log Y axis would hide non-positive"):
        material_panel("dma_loss", [src], "log")
    assert material_panel("dma_loss", [src], "auto")["yscale"] == "linear"   # auto never hides data


def test_p6_rendering_with_different_axis_settings_never_changes_saved_records(dma_store):
    store, ids = dma_store
    before = [load_material_source(store, i) for i in ids]
    manifests = []
    for yscale in ("auto", "linear", "log"):
        design = {"columns": 1, "panels": [{"kind": "dma_storage", "measurement_analysis_ids": ids,
                                            "material_yscale": yscale}],
                  "style": {"pub_relfont_family": "DejaVu Sans"}}
        out = render_composition(store, design, "svg", 300, preview=True)
        manifests.append(out)
    after = [load_material_source(store, i) for i in ids]
    assert before == after
    prov = [m[3] for m in manifests]                     # (content, mime, design, manifest)
    srcs = [[(s["analysis_id"], s["source_sha256"]) for p in pv["panels"] for s in p["sources"]] for pv in prov]
    assert [m[2]["panels"][0]["material_yscale"] for m in manifests] == ["auto", "linear", "log"]
    assert srcs[0] == srcs[1] == srcs[2], "same pinned sources and hashes whatever the axis setting"


def test_p7_material_x_axis_cannot_be_made_log():
    with pytest.raises(ValueError, match="linear X axis"):
        normalize_design({"columns": 1, "panels": [{"kind": "dma_storage", "measurement_analysis_ids": ["a"],
                                                    "xscale": "log"}], "style": {}})
