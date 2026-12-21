"""FS-01. Publication snapshots, physical sizing and revision safety."""
import io
import re
from xml.etree import ElementTree

import numpy as np
import pytest
from PIL import Image

from vitrifit2 import figure_composer as composer
from vitrifit2.persistence import VitriFitStore
from vitrifit2.snapshot_panel import prepare_snapshot, verify_sources


def axis(title, unit):
    return dict(title=title, unit=unit, rangeMode="auto", scale="linear")


def panel():
    trace = dict(x=[0, 60, 120, 180], y=[4, 3, None, 1], rows=[1, 2, 3, 4], visible=True,
                 xUnit="s", yUnit="MPa", xQuantity="Time", yQuantity="Storage modulus",
                 label="Storage", role="raw", color="#247589", width=1.5, size=3, marker="circle",
                 dash="solid", axis="y1", pin={"workbook_id": "quick"})
    axes = dict(x=axis("Time", "min"), y1=axis("E′", "MPa"), y2=axis("tan δ", "1"))
    other = dict(trace, label="Loss factor", axis="y2", yUnit="1", yQuantity="Loss factor",
                 color="#b34206", y=[.05, .6, .3, .04])
    return {"kind": "snapshot", "snapshot": dict(kind="workbook", axes=axes, traces=[trace, other])}


def design():
    return dict(columns=2, panels=[panel(), panel()], style=dict(pub_preset="Custom", pub_w=17, pub_h=9))


@pytest.mark.parametrize("fmt", ["png", "tiff", "svg", "pdf"])
def test_exports(fmt):
    d = design()
    d["style"]["pub_transparent"] = fmt == "png"
    data, _, frozen, _ = composer.render_composition(None, d, fmt, 300)
    assert frozen["style"]["pub_dpi"] == 300
    if fmt in ("png", "tiff"):
        with Image.open(io.BytesIO(data)) as im:
            assert im.size == (2008, 1063)
            assert im.info["dpi"] == pytest.approx((300, 300), abs=.1)
            if fmt == "png":
                assert im.convert("RGBA").getpixel((0, 0))[3] == 0
    else:
        if fmt == "svg":
            doc = ElementTree.fromstring(data)
            dims = [float(doc.attrib[k].removesuffix("pt")) for k in ("width", "height")]
            labels = list(doc.itertext())
            assert {"(a)", "(b)", "tan δ", "Time (min)", "Storage", "Loss factor"} <= set(labels)
        else:
            dims = re.search(rb"/MediaBox\s*\[\s*0 0 ([\d.]+) ([\d.]+)", data).groups()
        assert [float(pt)*25.4/72 for pt in dims] == pytest.approx([170, 90], abs=.001)


def test_log_gaps_and_units():
    snap = panel()["snapshot"]
    snap["axes"]["x"].update(scale="log")
    traces, meta, _ = prepare_snapshot(snap, 0, 20)
    _, x, y = traces[0]
    assert np.isnan(x[0]) and x[1] == 1 and np.isnan(y[2])
    assert meta["limitations"] and snap["traces"][0]["x"] == [0, 60, 120, 180]
    snap["axes"]["x"]["unit"] = "MPa"
    with pytest.raises(ValueError, match="Incompatible"):
        prepare_snapshot(snap, 0, 20)
    snap["axes"]["x"].update(unit="s", rangeMode="manual", min=0, max=2)
    with pytest.raises(ValueError, match="positive bounds"):
        prepare_snapshot(snap, 0, 20)


def test_log_tick_labels_are_rendered():
    d = design()
    snap = d["panels"][0]["snapshot"]
    snap["axes"]["x"].update(scale="log", title="Time $x$")
    snap["traces"][0]["x"] = [0, .6, 6, 60]
    data, *_ = composer.render_composition(None, d, "svg")
    text = "".join(ElementTree.fromstring(data).itertext())
    assert "mathdefault" not in text and "Time $x$ (min)" in text


def test_save_freezes_data_and_presentation(tmp_path):
    store = VitriFitStore(tmp_path)
    _, _, frozen, meta = composer.render_composition(None, design(), preview=True)
    verify_sources(store, frozen)
    saved = store.save_figure_composition("Overlay", frozen, meta)
    trace = frozen["panels"][0]["snapshot"]["traces"][0]
    trace["x"][1] = 270
    trace["label"] = "Changed"
    restored = VitriFitStore(tmp_path).get_figure_composition(saved["id"])
    assert restored["design"] == saved["design"]
    _, _, _, again = composer.render_composition(None, restored["design"], "svg")
    assert again["panels"] == meta["panels"]


def test_saved_column_pin(tmp_path):
    from vitrifit2 import numeric_dataset as nd

    store = VitriFitStore(tmp_path)
    sample = store.create_sample(store.create_project("Synthetic"), "A")
    p = panel()
    traces = p["snapshot"]["traces"]
    del traces[1:]
    trace = traces[0]
    dataset = {"format": nd.FORMAT, "workbook": {"id": "quick"},
               "columns": [{"id": "t", "name": "Time", "quantity": "Time", "unit": "s"},
                           {"id": "g", "name": "Storage", "quantity": "Storage modulus", "unit": "MPa"}],
               "rows": [list(row) for row in zip(trace["x"], trace["y"])],
               "display": {"x": "t", "y1": "g", "y2": None}}
    rec = nd.save_dataset(store, sample, request_id="fs01-raw", title="Test", kind="workbook", dataset=dataset)
    trace["pin"].update(dataset_id=rec["id"], dataset_sha256=rec["dataset_sha256"], x_id="t", y_id="g")
    verify_sources(store, {"panels": [p]})
    trace["y"][1] = 900
    with pytest.raises(ValueError, match="differs"):
        verify_sources(store, {"panels": [p]})


@pytest.mark.parametrize("model", ["VFT", "Arrhenius"])
def test_frozen_regression_never_calls_solver(model, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("A frozen regression must not call the comparison renderer")

    monkeypatch.setattr(composer, "_kinetics", forbidden)
    curve = {"x_1000_per_k": [2, 2.2, 2.4], "ln_tau": [1., 1.5, 2.]}
    sample = dict(fit_available=True, observations=[{"temperature_c": 150, "tau_s": 1.}], fitted_curve=curve)
    report = dict(kinetic_model=model, samples=[sample])
    kinetic = dict(id="", inputs={"d": {"workbook_id": "d", "revision_id": ""}}, run_ids=["d"], report=report)
    common = dict(panel()["snapshot"]["traces"][0], rows=[], xUnit="K⁻¹", yUnit="1",
                  xQuantity="Scaled inverse temperature", yQuantity="Log relaxation time")
    obs = dict(common, role="observations", x=[1000/423.15], y=[0.], label="Observed")
    line = dict(common, role="regression", x=list(curve["x_1000_per_k"]), y=list(curve["ln_tau"]), label=model)
    axes = dict(x=axis("1000 / T", "K⁻¹"), y1=axis("ln(τ / s)", "1"))
    s = dict(kind=model, axes=axes, traces=[obs, line], kinetics=kinetic)
    d = dict(columns=1, panels=[dict(kind="snapshot", snapshot=s)])
    svg, _, _, meta = composer.render_composition(None, d, "svg")
    assert model.encode() in svg and meta["run_ids"] == []
    line["y"][0] += .2
    with pytest.raises(ValueError, match="frozen report"):
        prepare_snapshot(s, 0, 100)
