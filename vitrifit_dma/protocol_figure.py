"""Send the measured curves of one saved, current protocol analysis to VitriFit's Figure Studio.

The values are the ones the analysis used, in s, °C and Pa. A missing value stays a gap. Nothing is fitted,
averaged, interpolated or sorted here. Withheld and stale analyses are refused, because their curves would no longer
belong to the record named in the figure. The transfer uses the workbook snapshot contract of Figure Studio.
"""
from __future__ import annotations

import re

from . import protocols as P
from .figures import PALETTE

MAX_POINTS, MAX_TRACES = 100_000, 80
SOURCE = "dma_protocols"
# quantity: (axis title, stored unit, name)
HOLD = {"value": None, "retention_percent": ("Retention", "%", "Retention")}
CURVES = {"storage": ("storage_pa", "Pa"), "loss": ("loss_pa", "Pa"), "tan_delta": ("tan_delta", "1")}
NAMES = {"tensile": {"storage": ("E′", "Storage modulus"), "loss": ("E″", "Loss modulus")},
         "shear": {"storage": ("G′", "Shear storage modulus"), "loss": ("G″", "Shear loss modulus")}}


def _name(kind, signal):
    return NAMES[kind].get(signal, ("tan δ", "Tan δ"))


def _axis(title, unit):
    return {"scale": "linear", "rangeMode": "auto", "min": "", "max": "", "tickSpacing": "", "reverse": False,
            "title": title, "unit": unit}


def _row(row_id):
    return int(re.search(r"(\d+)$", str(row_id)).group(1))


def _curves(ps, ws, res, kind, quantity):
    """(x title, x unit, y title, y unit, y name, [(label, x, y, row_ids, pin)])"""
    if kind == "hold":
        if quantity not in HOLD:
            raise P.ProtocolError("Choose the measured signal or its retention")
        s = res["series"]
        title, unit, name = HOLD[quantity] or (_name(res["modulus_kind"], res["recipe"]["signal"])[0],
                                               res["signal_unit"], _name(res["modulus_kind"], res["recipe"]["signal"])[1])
        if all(r[quantity] is None for r in s):
            raise P.ProtocolError("There are no values to send: " + (res["reference"].get("reason") or "none measured"))
        d = ps.get_dataset(res["dataset_id"])
        pin = {"dataset": res["dataset_id"], "file": d["filename"], "source_sha256": res["original_sha256"],
               "data_sha256": res["data_sha256"], "definition_id": "isothermal_hold_v1",
               "measured_temperature": res["measured_temperature"]["text"], "column": res["recipe"]["signal"]}
        return "Time", "s", title, unit, name, [(res["label"], [r["time_s"] for r in s], [r[quantity] for r in s],
                                                 [r["row_id"] for r in s], pin)]
    if kind not in ("cycles", "multifrequency"):
        raise P.ProtocolError("A batch holds results, not curves. Send its saved holds or samples")
    if quantity not in CURVES:
        raise P.ProtocolError("Choose the storage modulus, the loss modulus or tan δ")
    column, unit = CURVES[quantity]
    modulus = "tensile"
    if kind == "cycles":
        traces = {sid: ws.samples[sid]["trace"] for sid in ws.order}
        parts = [(r, traces[r["sample_id"]], f"{r['label']} · {r['cycle_label']}", {"specimen": r["sample_id"]})
                 for r in res["rows"] if r["valid"]]
    else:
        spec = res["spec"]
        data = ps.get_dataset(spec["dataset_id"])["data"] if spec.get("dataset_id") else None
        modulus = data["modulus_kind"] if data else "tensile"
        studio = [(e["sample_id"], ws.samples[e["sample_id"]]["trace"], e["frequency"], e["frequency_unit"])
                  for e in spec.get("studio_sources") or []]
        by_key = {key: tr for key, _, tr, _ in P.frequency_sources(data, studio)}
        parts = [(r, by_key[r["key"]], r["label"], {k: r["conditions"][k] for k in ("frequency", "frequency_unit")})
                 for r in res["rows"] if r["valid"] and not r["excluded"]]
    out = []
    for r, tr, label, more in parts:
        a, b = r["segment"]["row_start"], r["segment"]["row_end"] + 1
        pin = {**more, "file": tr["source"].get("filename"), "source_sha256": tr["source"].get("original_sha256"),
               "data_sha256": tr["data_sha256"], "direction": r["direction"], "column": quantity,
               "tan_delta_source": tr["tan_delta_source"], "definition_id": "studio_turning_point_hysteresis_v1"}
        if tr.get(column) is not None:
            out.append((label, tr["temperature_c"][a:b], tr[column][a:b], tr["row_ids"][a:b], pin))
    if not out:
        raise P.ProtocolError("No valid curve to send")
    title, name = _name(modulus, quantity)
    return "Temperature", "°C", title, unit, name, out


def build(ps, ws, aid, quantity, expected_saved_at=None):
    view = ps.view(ws, aid)
    a = view["analysis"]
    if view["stale"] or view["error"]:
        raise P.ProtocolError(view["stale_reason"] or view["error"])
    if expected_saved_at is not None and expected_saved_at != a["saved_at"]:
        raise P.ProtocolError("This analysis was saved again since it was listed. Refresh before sending")
    res = view["result"]
    x_title, x_unit, y_title, y_unit, name, curves = _curves(ps, ws, res, a["kind"], quantity)
    if len(curves) > MAX_TRACES:
        raise P.ProtocolError(f"Figure Studio takes up to {MAX_TRACES} curves in a panel")
    if sum(len(c[1]) for c in curves) > MAX_POINTS:
        raise P.ProtocolError(f"Figure Studio takes up to {MAX_POINTS:,} points")
    labels, traces, kept = [c[0] for c in curves], [], list(res.get("warnings", []))
    if len(set(labels)) < len(labels):                       # two samples with one name: add the ID
        labels = [f"{c[0]} ({c[4].get('specimen', '')})" for c in curves]
    for k, (_, x, y, rows, pin) in enumerate(curves):
        pin = {"source": SOURCE, "kind": a["kind"], "title": a["name"], "protocol_analysis_id": a["id"],
               "saved_at": a["saved_at"], "project": ws.name, "settings_sha256": P.digest(a["spec"]),
               "protocol_version": P.PROTOCOL_VERSION, "warnings": kept or None, **pin}
        traces.append({"x": [None if v is None else float(v) for v in x], "y": [None if v is None else float(v) for v in y],
                       "rows": [_row(r) for r in rows], "label": labels[k][:120], "axis": "y1", "visible": True,
                       "xUnit": x_unit, "yUnit": y_unit, "xQuantity": x_title, "yQuantity": name, "inLegend": True,
                       "role": "raw", "pin": {k: v for k, v in pin.items() if v is not None},
                       "color": PALETTE[k % len(PALETTE)], "width": 1.2, "size": 3, "marker": "none", "dash": "solid"})
    return {"name": a["name"][:80], "notes": kept,
            "plot": {"kind": "workbook", "axes": {"x": _axis(x_title, x_unit), "y1": _axis(y_title, "MPa" if y_unit == "Pa" else y_unit)},
                     "traces": traces}}
