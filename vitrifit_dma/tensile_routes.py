"""HTTP routes of the Tensile Studio extension (cyclic, methods and corrections, comparison, batch, transfer).

Kept in one module so the shared server wiring is a single call (server.WorkspaceRoutes._tensile) and can be
identified at integration. Every route is under /api/tensile/.
"""
from __future__ import annotations

import base64

from . import tensile_compare as tc

NOT_MATCHED = object()


def dispatch(h, method, parts):
    """h: the WorkspaceRoutes handler. Returns NOT_MATCHED for routes of the accepted studio."""
    ws = h.app.ws
    ts = ws.tensile
    cs = ts.cyclic
    if parts[:1] == ["cyclic"]:
        return _cyclic(h, ws, cs, method, parts[1:])
    if method == "GET" and len(parts) == 2 and parts[0] == "mechanics":
        return h._json(ts.mechanics_view(parts[1]))
    if method != "POST":
        return NOT_MATCHED
    if len(parts) == 3 and parts[0] == "sample" and parts[2] == "mechanics":
        body = h._body()
        result = ts.set_mechanics(parts[1], body.get("mechanics"))
        return h._json({"state": ws.state(), "mechanics": result})
    if parts in (["compare"], ["compare.csv"]):
        b = h._body()
        r = tc.compare_monotonic(ts, sample_ids=b.get("sample_ids"), window=b.get("window"),
                                 basis=b.get("basis", "raw"), averaging=bool(b.get("averaging")))
        return _result(h, r, parts[0], "tensile_comparison.csv", b)
    if parts in (["compare-cyclic"], ["compare-cyclic.csv"]):
        b = h._body()
        r = tc.compare_cyclic(cs, sample_ids=b.get("sample_ids"), cycle=b.get("cycle", 1),
                              target_peak_strain=b.get("target_peak_strain"),
                              peak_tolerance=b.get("peak_tolerance", 0.0), averaging=bool(b.get("averaging")))
        return _result(h, r, parts[0], "cyclic_comparison.csv", b)
    if parts == ["batch", "preview"]:
        b = h._body()
        return h._json(tc.preview_batch(ts, b.get("sample_ids"), b.get("recipe")))
    if parts == ["batch", "apply"]:
        b = h._body()
        return h._json({"result": tc.apply_batch(ts, b.get("sample_ids"), b.get("recipe"), b.get("token")),
                        "state": ws.state()})
    if parts == ["figure-transfer"]:
        b = h._body()
        return h._json(tc.figure_transfer(ts, kind=b.get("kind", "monotonic"), sample_ids=b.get("sample_ids"),
                                          basis=b.get("basis", "raw"), expected=b.get("expected")))
    return NOT_MATCHED


def _result(h, r, name, filename, body):
    if name.endswith(".csv"):
        tc.check_displayed(r, body.get("displayed_sha256"))
        return h._download(tc.comparison_csv(r).encode("utf-8-sig"), "text/csv", filename)
    return h._json(r)


def _cyclic(h, ws, cs, method, parts):
    if method == "GET":
        if len(parts) == 2 and parts[0] == "trace":
            return h._json(cs.trace_view(parts[1]))
        if parts == ["cycles.csv"]:
            return h._download(cs.cycles_csv().encode("utf-8-sig"), "text/csv", "cyclic_cycles.csv")
        if len(parts) == 2 and parts[0] == "curve":
            sid = parts[1][:-4] if parts[1].endswith(".csv") else parts[1]
            return h._download(cs.curve_csv(sid).encode("utf-8-sig"), "text/csv", "cyclic_curve.csv")
        return NOT_MATCHED
    if method == "DELETE" and len(parts) == 2 and parts[0] == "sample":
        cs.remove(parts[1])
        return h._json(ws.state())
    if method != "POST":
        return NOT_MATCHED
    b = h._body()
    if parts == ["import"]:
        raw = base64.b64decode(b["data_base64"])
        s = cs.add_sample(raw, filename=b.get("filename", "data"), label=b.get("label", ""), mapping=b["mapping"],
                          units=b["units"], options=b["options"], geometry=b.get("geometry") or {},
                          sources=b.get("sources"), material=b.get("material"))
        return h._json({"sample_id": s["sample_id"], "state": ws.state()})
    if parts == ["demo"]:
        cs.load_demo()
        return h._json(ws.state())
    if len(parts) == 3 and parts[0] == "sample":
        sid, what = parts[1], parts[2]
        if what == "propose":
            return h._json(cs.propose(sid, b.get("min_amplitude", 0.0)))
        if what == "recipe":
            cs.set_recipe(sid, b.get("recipe"))
            return h._json({"state": ws.state(), "trace": cs.trace_view(sid)})
        if what == "meta":
            cs.update_meta(sid, label=b.get("label"), included=b.get("included"), material=b.get("material"))
            return h._json(ws.state())
    return NOT_MATCHED
