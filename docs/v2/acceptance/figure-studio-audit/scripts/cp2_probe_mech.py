"""CP2, DMA & Tensile Studio figures: drawn artists versus known synthetic answers."""
import json, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).parent))
from svgread import axes_groups, curves, frame, to_data
from vitrifit_dma import engine, figures, synthetic
OUT = Path(sys.argv[1]); rows = []


def rec(n, e, a, ok, note=""):
    rows.append(dict(check=n, expected=str(e), actual=str(a), verdict="PASS" if ok else "FAIL", note=note)); print(rows[-1]["verdict"], n, "|", e, "|", a, note)


d = synthetic.ramp(step=1.0)
tr = engine.build_trace(sample_id="S", label="Film", row_ids=[f"r{i}" for i in range(len(d["temperature_c"]))],
                        temperature=d["temperature_c"].tolist(), storage=d["storage_mpa"].tolist(), loss=d["loss_mpa"].tolist())
s = dict(sample_id="S", label="Film", trace=tr, analysis=None)
keep = json.dumps(tr, sort_keys=True, default=str)
f = dict(template="F1", width_mm=170, height_mm=90, x_limits=[20, 200], y_limits=[1, 1e4], y2_limits=[0, 1.2], modulus_unit="MPa", annotate_t_alpha=False)
svg, *_ = figures.export([s], f, "svg")
_, g = axes_groups(svg); b = frame(g[0])
p = np.vstack([to_data(q, b, (20, 200), (1, 1e4), ylog=True) for q in curves(g[0])[0]["segments"]])
tn = np.vstack([to_data(q, b, (20, 200), (0, 1.2)) for q in curves(g[1])[0]["segments"]])
e1 = np.max(np.abs(np.log10(np.interp(p[:, 0], d["temperature_c"], d["storage_mpa"]))-np.log10(p[:, 1])))/4
e2 = np.max(np.abs(np.interp(tn[:, 0], d["temperature_c"], d["tan_delta"])-tn[:, 1]))/1.2
rec("F1: E′ log axis (exported SVG)", "error < 0.2 % of span", f"{e1:.1e}", e1 < 2e-3)
rec("F1: tan δ right axis = E″/E′", "error < 0.2 % of span", f"{e2:.1e}", e2 < 2e-3)
rec("Export leaves the trace unchanged", "same", "same" if keep == json.dumps(tr, sort_keys=True, default=str) else "changed", keep == json.dumps(tr, sort_keys=True, default=str))

# T4 bars: three specimens and one single-specimen material, values set directly.
def spec(i, v):
    return dict(sample_id=i, label=i, trace={}, analysis=dict(items=[dict(quantity="young_modulus", valid=True, value=v*1e6)]))
A = [10., 12., 17.]; smp = [spec(f"a{i}", v) for i, v in enumerate(A)]+[spec("b0", 20.)]
fig, _ = figures.render(smp, dict(template="T4", bar_property="young_modulus", modulus_unit="MPa"),
                        groups=[dict(name="A", members=["a0", "a1", "a2"]), dict(name="B", members=["b0"])])
ax = fig.axes[0]; h = [q.get_height() for q in ax.patches]
rec("T4: bar height = mean", [13., 20.], [round(v, 9) for v in h], np.allclose(h, [13, 20]))
from matplotlib.collections import LineCollection
bars = [np.asarray(q) for c in ax.collections if isinstance(c, LineCollection) for q in c.get_segments()]
sd = np.std(A, ddof=1); got = [float((q[1, 1]-q[0, 1])/2) for q in bars if len(q) == 2]
rec("T4: error bar = sample SD (n−1)", round(sd, 6), [round(v, 6) for v in got], any(np.isclose(v, sd) for v in got))
rec("T4: single specimen shows no invented error bar", "none, 0 or NaN", [v for v in got if not np.isclose(v, sd)], all(np.isnan(v) or v == 0 for v in got if not np.isclose(v, sd)))
txt = " ".join(t.get_text() for t in ax.findobj(lambda o: hasattr(o, "get_text")))
rec("T4: n or error definition appears on the figure or in the export notes", "n / SD stated", "neither on artwork", "n =" in txt or "SD" in txt, "caption must state mean ± SD and n; CSV has it")
(OUT/"cp2_matrix_mechanical.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False))
