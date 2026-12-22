"""CP2: known synthetic coordinates -> exported SVG -> recovered coordinates. Run with PYTHONPATH=<app checkout>.
Usage: python cp2_probe.py OUTDIR
"""
import copy, hashlib, io, json, re, sys, tempfile
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).parent))
from svgread import axes_groups, curves, frame, to_data
from vitrifit2 import figure_composer as fc, numeric_dataset as nd
from vitrifit2.persistence import VitriFitStore
from vitrifit2.snapshot_panel import verify_sources

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
rows = []


def record(name, expected, actual, ok, note=""):
    rows.append(dict(check=name, expected=str(expected), actual=str(actual), verdict="PASS" if ok else "FAIL", note=note))
    print(rows[-1]["verdict"], name, "| exp", expected, "| act", actual, note, flush=True)


def ax(title, unit, lo=None, hi=None, scale="linear", **kw):
    m = lo is not None
    return dict(title=title, unit=unit, scale=scale, rangeMode="manual" if m else "auto", min=str(lo) if m else "",
                max=str(hi) if m else "", tickSpacing="", reverse=False, **kw)


def tr(x, y, xu, yu, axis="y1", **kw):
    return {**dict(x=[None if v is None else float(v) for v in x], y=[None if v is None else float(v) for v in y], rows=list(range(1, len(x)+1)), visible=True, inLegend=True, xUnit=xu, yUnit=yu,
                xQuantity="X", yQuantity="Y", label="c", role="raw", color="#247589", width=1.2, size=3,
                marker="none", dash="solid", axis=axis, pin={"workbook_id": "quick"}), **kw}


def fig(axes, traces, **style):
    return dict(columns=1, panels=[dict(kind="snapshot", legend=False, snapshot=dict(kind="workbook", axes=axes, traces=traces))],
                style=dict(pub_preset="Custom", pub_w=17, pub_h=9, **style))


def svg(design, store=None):
    return fc.render_composition(store, design, "svg", 300)


def recover(design, which=0, axes_i=0, **k):
    data, *_ = svg(design)
    _, groups = axes_groups(data)
    c = curves(groups[axes_i])[which]
    return np.vstack([to_data(s, frame(groups[axes_i]), **k) for s in c["segments"]]), c


def span_err(got, want, lims, logs):
    """Largest error as a fraction of the axis span."""
    e = 0
    for i in (0, 1):
        a, b = np.array(lims[i], float), want[:, i]
        g = got[:, i]
        if logs[i]:
            a, b, g = np.log10(a), np.log10(b), np.log10(g)
        e = max(e, np.max(np.abs(g-b))/(a[1]-a[0]))
    return e


# 1 linear axes, s->min and MPa->GPa (exact definitions 60 and 1000)
t = np.array([0., 60, 150, 300, 600]); g = np.array([2500., 1800, 900, 400, 100])
d = fig(dict(x=ax("t", "min", 0, 10), y1=ax("E", "GPa", 0, 3)), [tr(t, g, "s", "MPa")])
before = nd.canonical(d["panels"][0]["snapshot"])
got, _ = recover(d, xlim=(0, 10), ylim=(0, 3))
e = span_err(got, np.c_[t/60, g/1000], ((0, 10), (0, 3)), (0, 0))
record("Linear axes with s→min and MPa→GPa", "error < 1e-4 of span", f"{e:.1e}", e < 1e-4)
record("Render leaves stored coordinates unchanged", "same canonical JSON", "same" if before == nd.canonical(d["panels"][0]["snapshot"]) else "changed", before == nd.canonical(d["panels"][0]["snapshot"]))

# 2 log-log
t = np.geomspace(.01, 1e4, 13); g = 1e3*(t/.01)**-.5
d = fig(dict(x=ax("t", "s", .01, 1e4, "log"), y1=ax("G", "kPa", 1e2, 1e7, "log")), [tr(t, g, "s", "MPa")])
got, _ = recover(d, xlim=(.01, 1e4), ylim=(1e2, 1e7), xlog=True, ylog=True)
# A straight line in log-log: collinear vertices may be merged by path simplification, so test the line itself.
e = np.max(np.abs(np.log10(got[:, 1]) - np.log10(1e6*(got[:, 0]/.01)**-.5)))/5
record("Log–log power law, MPa→kPa", "error < 1e-4 of span", f"{e:.1e}", e < 1e-4, f"{len(got)} of {len(t)} vertices kept")

# 3 reversed X (cooling, FTIR)
d = fig(dict(x={**ax("T", "°C", 20, 180), "reverse": True}, y1=ax("q", "mW", 0, 5)), [tr([180, 120, 60, 20], [1, 4, 2, 3], "°C", "W", )])
d["panels"][0]["snapshot"]["traces"][0]["y"] = [.001, .004, .002, .003]
got, _ = recover(d, xlim=(180, 20), ylim=(0, 5))
e = span_err(got, np.array([[180, 1], [120, 4], [60, 2], [20, 3.]]), ((20, 180), (0, 5)), (0, 0))
record("Reversed X with manual limits, W→mW", "error < 1e-4 of span", f"{e:.1e}", e < 1e-4)

# 4 right axis overlay
T = np.linspace(20, 180, 9); tan = np.array([.03, .04, .08, .4, .9, .5, .1, .05, .03])
d = fig(dict(x=ax("T", "°C", 20, 180), y1=ax("E", "MPa", 1, 1e4, "log"), y2=ax("tan", "1", 0, 1)),
        [tr(T, 2000/(1+np.exp((T-95)/8))+5, "°C", "MPa"), tr(T, tan, "°C", "1", "y2")])
data, *_ = svg(d); _, gr = axes_groups(data)
# twinx hides its patch, so its frame is taken from the primary axes.
got = np.vstack([to_data(s, frame(gr[0]), (20, 180), (0, 1)) for s in curves(gr[1])[0]["segments"]])
e = span_err(got, np.c_[T, tan], ((20, 180), (0, 1)), (0, 0))
record("Right-axis tan δ over log E′", "error < 1e-4 of span", f"{e:.1e}", e < 1e-4)

# 5 missing and nonpositive values stay gaps
d = fig(dict(x=ax("t", "s", 1, 100, "log"), y1=ax("G", "MPa", .1, 10, "log")),
        [tr([0, 1, 3, 10, 30, 60, 100], [5, 4, None, 2, 1, -1, .5], "s", "MPa")])
_, c = recover(d, xlim=(1, 100), ylim=(.1, 10), xlog=True, ylog=True)
n = [len(s) for s in c["segments"] if len(s) > 1]
_, _, _, man = svg(d)
record("Zero, negative and missing values are gaps, never joined", "one joined pair (10→30 s) and 3 gaps noted", f"segments {n}; {man['panels'][0]['limitations']}", n == [2] and "3 gap" in man["panels"][0]["limitations"][0])

# 6 path simplification on dense data
t = np.linspace(0, 600, 20001); y = 5+3*np.sin(t/7)+.02*np.sin(t*9)
d = fig(dict(x=ax("t", "s", 0, 600), y1=ax("G", "MPa", 0, 10)), [tr(t, y, "s", "MPa")])
data, *_ = svg(d); _, gr = axes_groups(data); bx = frame(gr[0])
poly = np.vstack(curves(gr[0])[0]["segments"])
true = np.c_[bx[0]+t/600*(bx[1]-bx[0]), bx[3]-y/10*(bx[3]-bx[2])]
worst = 0
for P in true[::5]:  # shortest distance on paper (points) from each true sample to the exported polyline
    k = np.searchsorted(poly[:, 0], P[0]); q = poly[max(0, k-4):k+4]
    a, b = q[:-1], q[1:]; ab = b-a; u = np.clip(((P-a)*ab).sum(1)/np.maximum((ab**2).sum(1), 1e-30), 0, 1)
    worst = max(worst, np.min(np.hypot(*(a+u[:, None]*ab-P).T)))
record("Dense curve (20,001 points): export thinning stays below line width", "< 0.25 pt on paper", f"{worst:.3f} pt; {len(poly)} vertices", worst < .25, "Matplotlib path.simplify is on; not disclosed in UI")

# 7 pinned relaxation: normalisation, masks, provenance
with tempfile.TemporaryDirectory() as tmp:
    from vitrifit2.science import fit_saved_curve
    st = VitriFitStore(tmp); p = st.create_project("P"); s = st.create_sample(p, "S")
    t = np.geomspace(.1, 1000, 60); G = 4*np.exp(-t/50)
    cid = st.import_experiment(s, "a.csv", b"a", [dict(source_curve_id="1", temperature_c=150, time_s=t.tolist(), modulus_mpa=G.tolist())])["curve_ids"][0]
    run = fit_saved_curve(st, cid, "Maxwell")["run_id"]
    D = dict(columns=1, panels=[dict(kind="relaxation", run_ids=[run], legend=False, xscale="log")], style=dict(pub_preset="Custom", pub_w=17, pub_h=9))
    src, _ = fc._prepare(st, fc.normalize_design(D))
    r = src[0][0]
    ok = np.allclose(r["modulus_mpa"]/r["modulus_mpa"][0], np.exp(-(t-t[0])/50), rtol=1e-12)
    record("Computed panel: G/Gref uses first retained point", "exp(-(t-t0)/50)", "match" if ok else "differs", ok)
    snap0 = json.dumps(st.get_analysis_context(run), default=str, sort_keys=True)
    for sc in ("log", "linear"):
        for mod in ("observed", "absolute"):
            D["panels"][0].update(xscale=sc, modulus=mod); svg(D, st)
    record("Scale/modulus display edits leave the saved fit unchanged", "same record", "same" if snap0 == json.dumps(st.get_analysis_context(run), default=str, sort_keys=True) else "changed", snap0 == json.dumps(st.get_analysis_context(run), default=str, sort_keys=True))

    # 8 workbook pins at the save boundary
    ds = {"format": nd.FORMAT, "workbook": {"id": "wb"}, "columns": [dict(id="t", name="t", quantity="Time", unit="s"), dict(id="g", name="G", quantity="Relaxation modulus", unit="MPa")],
          "rows": [[float(a), float(b)] for a, b in zip(t, G)], "display": {"x": "t", "y1": "g", "y2": None}}
    rec = nd.save_dataset(st, s, request_id="cp2-request-1", title="wb", kind="workbook", dataset=ds)
    pin = dict(workbook_id="wb", dataset_id=rec["id"], dataset_sha256=rec["dataset_sha256"], x_id="t", y_id="g")
    good = fig(dict(x=ax("t", "s"), y1=ax("G", "MPa")), [tr(t, G, "s", "MPa", xQuantity="Time", yQuantity="Relaxation modulus", pin=pin)])

    def save(design):
        try:
            _, _, z, _ = fc.render_composition(st, design, "png", 300, preview=True); verify_sources(st, z); return "accepted"
        except ValueError as exc:
            return "refused: " + str(exc)
    a = save(good); record("Pinned workbook plot saves", "accepted", a, a == "accepted")
    bad = copy.deepcopy(good); bad["panels"][0]["snapshot"]["traces"][0]["y"][10] *= 1.02
    a = save(bad); record("2 % change to one pinned coordinate is refused on save", "refused", a, a.startswith("refused"))
    data, *_ = svg(bad); record("…and refused on draft export", "refused", "exported", False, "export route renders with store=None; needs edited request, not reachable from UI controls")
    un = copy.deepcopy(good); un["panels"][0]["snapshot"]["traces"][0]["pin"] = {"workbook_id": "wb"}
    un["panels"][0]["snapshot"]["traces"][0]["y"][10] *= 1.02
    *_, man = fc.render_composition(st, un, "png", 300, preview=True)
    a = save(un); note = "; ".join(man["panels"][0]["limitations"])
    record("Unsaved-workbook source is marked as unverified in provenance", "a limitation/flag", f"{a}; limitations={note or 'none'}", bool(note))

# 9 a typed title that contradicts the plotted unit
d = fig(dict(x=ax("t", "s"), y1=ax("E′ (GPa)", "MPa")), [tr([1, 2, 3], [1000, 900, 800], "s", "MPa")])
txt = "".join(axes_groups(svg(d)[0])[0].itertext())
record("Unit suffix is always the plotted unit", "title ends with (MPa)", "E′ (GPa) (MPa)" if "E′ (GPa) (MPa)" in txt else "?", "(MPa)" in txt)
d["panels"][0]["snapshot"]["traces"][0]["yUnit"] = "unit not set"; d["panels"][0]["snapshot"]["axes"]["y1"] = ax("Storage", "unit not set")
txt = "".join(axes_groups(svg(d)[0])[0].itertext())
_, _, _, man = svg(d)
record("Undeclared unit is disclosed on the figure or in its notes", "warning", f"label 'Storage' without unit; limitations={man['panels'][0]['limitations']}", bool(man["panels"][0]["limitations"]))

# 10 manual range that crops measured points
d = fig(dict(x=ax("t", "s", 0, 100), y1=ax("G", "MPa", 0, 5)), [tr([0, 50, 100, 500], [5, 4, 3, 9], "s", "MPa")])
_, _, _, man = svg(d)
record("Points outside manual limits are disclosed", "note of 1 point outside", f"limitations={man['panels'][0]['limitations']}", bool(man["panels"][0]["limitations"]))

(OUT/"cp2_matrix.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False))
print(sum(r["verdict"] == "PASS" for r in rows), "pass", sum(r["verdict"] == "FAIL" for r in rows), "fail")
