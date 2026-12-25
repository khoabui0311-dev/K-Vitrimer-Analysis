"""DMA protocol workflows: isothermal hold, repeated heating/cooling cycles, multifrequency ramps, batch recipes.

Numerical primitives come from the pinned Library tool DMA-PROTO-01 (``vendor/kpa_dma_protocols.py``)
and from the existing studio engine (segments, windows, tan δ / E″ peaks, E′ onset). Nothing here
chooses a segment, window, reference, interpolation rule, model or point for the researcher: every
choice is part of a spec, and a spec missing a choice is refused with the name of the missing item.
A result that cannot be defined is reported with ``valid: False`` and a reason, never with a number.
"""
from __future__ import annotations

import copy
import csv
import hashlib
import io
import json
import math

import numpy as np

from . import dataio, engine
from .vendor import kpa_dma_protocols as proto

PROTOCOL_VERSION = "vitrifit-dma-protocols-2"     # 2: limits read as decimals, every crossing told (DMA-PROTO-01, Library #69)
DATA_SCHEMA = "vitrifit-dma-protocol-data-1"
ROLES = ("time", "temperature", "storage", "loss", "tan_delta", "frequency", "amplitude")
ROLE_QUANTITY = {"time": "time", "temperature": "temperature", "storage": "storage modulus",
                 "loss": "loss modulus", "tan_delta": "loss factor", "frequency": "frequency",
                 "amplitude": "oscillation amplitude"}
UNIT_CHOICES = {"time": tuple(proto.TIME_SCALES), "temperature": proto.TEMPERATURE_UNITS,
                "storage": tuple(proto.MODULUS_SCALES), "loss": tuple(proto.MODULUS_SCALES),
                "tan_delta": ("1",), "frequency": proto.FREQUENCY_UNITS,
                "amplitude": ("%", "1", "µm", "mm")}
MODULUS_KINDS = {"tensile": {"storage": "E′", "loss": "E″", "name": "dynamic tensile/flexural modulus"},
                 "shear": {"storage": "G′", "loss": "G″", "name": "dynamic shear modulus"}}
SIGNAL_UNIT = {"storage": "Pa", "loss": "Pa", "tan_delta": "1"}
LOOKUP_METHODS = proto.LOOKUP_METHODS
TG_KINDS = {"tan_delta_peak": "studio_dma_tan_delta_peak_v1", "loss_peak": "dma_loss_modulus_peak_v1",
            "onset": "studio_storage_modulus_tangent_intersection_v1"}
ARRHENIUS_MODELS = {"arrhenius_ln_f_inverse_t": "ln(f/Hz) = ln(A/Hz) − Ea/(R·T); both parameters free "
                                                "(fixing a parameter is not offered)"}
TOOL_PIN = {"tool_id": "DMA-PROTO-01", "version": proto.VERSION,
            "commit": "256244236aae17645baef3b618c29299989c0cc4", "blob": "5ae752ecae65f54104cd29b963c9db78e3af2665"}

DEFINITIONS = {
    **proto.DEFINITIONS,
    "protocol_cycle_label_v1": "Segments come from the studio segment rule (studio_turning_point_hysteresis_v1) on the "
                               "chosen reversal threshold. Heating segments are numbered H1, H2 … and cooling segments "
                               "C1, C2 … in acquisition order; an undetermined segment is not a cycle.",
    "protocol_cycle_compare_v1": "Every selected cycle is measured with the same windows and definitions. Values at a "
                                 "common temperature use value_at_v1 on that segment's rows only. Differences are "
                                 "reported only against the chosen reference of the same direction.",
    "protocol_multifrequency_v1": "Rows are grouped by the exact frequency value in the mapped column, in acquisition "
                                  "order. Each group is one ramp, analysed with the studio definitions on the chosen "
                                  "segment and windows.",
    "protocol_batch_v1": "One confirmed recipe applied to the chosen samples, with explicit per-sample adjustments and "
                         "exclusions. Replicate mean, sample SD (n−1) and n over valid values of applied, not "
                         "excluded samples (dma_replicate_summary_v1).",
    "protocol_hold_temperature_v2": "Measured hold temperature: mean over rows, lowest, highest, first and last value of "
                                    "the mapped temperature column on the hold rows of each sample, in °C. For each of "
                                    "these five numbers the spread is the largest minus the smallest value across all "
                                    "pooled samples together. Every spread must be zero, or not larger than the tolerance "
                                    "the researcher entered; otherwise mean and SD are withheld. No tolerance is "
                                    "suggested. First and last tell a hold that drifts up from one that drifts down over "
                                    "the same range. The course between them is not compared.",
}
CYCLE_LIMITS = ("Cycles are compared on their own measured rows: no interpolation across a missing row or a step "
                "larger than the declared one, no extrapolation, and heating is never compared with cooling. Thermal "
                "lag, rate and thermal history differ between heating and cooling and between cycles; differences are "
                "observations, not proof of curing, degradation or network rearrangement.")
MULTI_LIMITS = ("The transition temperature at each frequency depends on the chosen definition and window. The "
                "Arrhenius line is fitted only when the researcher selects the model and the points; it assumes that "
                "form, and its interval omits the uncertainty of the transition temperatures. Different amplitudes, "
                "heating rates or segments between frequencies make the comparison conditional. No mechanism, WLF fit "
                "or extrapolation outside the measured frequencies is implied.")


class ProtocolError(ValueError):
    """Invalid protocol input or spec; the message names the choice."""


def _canonical(value):
    """Numbers as floats, so 80 and 80.0 (a JSON round trip through the browser) hash alike."""
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, dict):
        return {str(k): _canonical(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_canonical(v) for v in value]
    return value


def digest(value) -> str:
    text = json.dumps(_canonical(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _once(ids, what):
    """The chosen IDs. The same data listed twice would count as two replicates."""
    if not isinstance(ids, list) or any(not isinstance(i, str) for i in ids):
        raise ProtocolError(f"The {what} must be a list of names")
    twice = sorted({i for i in ids if ids.count(i) > 1})
    if twice:
        raise ProtocolError(f"Chosen twice: {', '.join(twice)}. One measurement counts as one replicate")
    try:
        return proto.unique_ids(ids, what[0].upper() + what[1:])
    except proto.ProtocolError as exc:
        raise ProtocolError(str(exc)) from exc


def _need(spec, key, what=None):
    if not isinstance(spec, dict) or spec.get(key) is None:
        raise ProtocolError(f"Choose {what or key}")
    return spec[key]


def _num(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ProtocolError(f"{name} must be a finite number")
    return float(value)


def also_crossed(name, r):
    """A measured row was read at x, and the curve reaches the same x again between other rows: say so, or None."""
    pairs = r.get("also_crossed") if r and r.get("valid") else None
    if not pairs:
        return None
    where = ", ".join(f"{a}–{b}" for a, b in pairs[:5]) + (f" and {len(pairs) - 5} more" if len(pairs) > 5 else "")
    return f"{name}: read at measured row {r['source_rows'][0]}, but the curve passes there again between rows {where}"


def _guard(fn):
    """Run one item; an invalid item is returned with its reason, never a number."""
    try:
        return fn()
    except (engine.DMAError, proto.ProtocolError, ProtocolError) as exc:
        return {"valid": False, "value": None, "reason": str(exc)}


# --------------------------------------------------------------------------- import

def import_dataset(raw: bytes, *, filename, dataset_id, label, mapping, units, options, modulus_kind):
    """Read a protocol table with the Library importer. Missing cells stay None; each column keeps its unit."""
    if modulus_kind not in MODULUS_KINDS:
        raise ProtocolError("Declare the modulus: tensile/flexural (E′, E″) or shear (G′, G″)")
    if not isinstance(mapping, dict) or not mapping:
        raise ProtocolError("Map the columns")
    if set(mapping) - set(ROLES):
        raise ProtocolError("Unknown column role")
    idx = [int(v) for v in mapping.values()]
    if len(set(idx)) != len(idx):
        raise ProtocolError("Each column can have only one role")
    if not ({"storage", "loss", "tan_delta"} & set(mapping)):
        raise ProtocolError("Map at least one of the storage modulus, loss modulus or tan δ columns")
    units = dict(units or {})
    for role in mapping:
        unit = "1" if role == "tan_delta" else units.get(role)
        if unit not in UNIT_CHOICES[role]:
            raise ProtocolError(f"Declare the unit of the {ROLE_QUANTITY[role]} column ({', '.join(UNIT_CHOICES[role])})")
        units[role] = unit
    units = {r: units[r] for r in ROLES if r in mapping}
    spec = [{"index": int(mapping[r]), "id": r, "label": r, "quantity": ROLE_QUANTITY[r],
             "unit": "Hz" if units[r] == "Hz" else str(units[r])} for r in ROLES if r in mapping]
    cols, row_ids, record = dataio._snapshot(raw, dataset_id, spec, options)
    columns = {r: list(cols[r]) for r in ROLES if r in mapping}
    for role, vals in columns.items():
        if role in ("storage", "frequency"):
            bad = [i for i, v in enumerate(vals) if v is not None and v <= 0]
            if bad:
                raise ProtocolError(f"{ROLE_QUANTITY[role]} must be positive (first at {row_ids[bad[0]]})")
        elif role in ("loss", "tan_delta", "amplitude"):
            bad = [i for i, v in enumerate(vals) if v is not None and v < 0]
            if bad:
                raise ProtocolError(f"{ROLE_QUANTITY[role]} must be non-negative (first at {row_ids[bad[0]]})")
    if "temperature" in columns and units["temperature"] == "K" and any(v is not None and v <= 0 for v in columns["temperature"]):
        raise ProtocolError("Kelvin temperatures must be positive")
    missing = {r: [row_ids[i] for i, v in enumerate(vals) if v is None] for r, vals in columns.items()}
    source = {"filename": filename, "original_sha256": hashlib.sha256(raw).hexdigest(), "options": dict(options),
              "mapping": {k: int(v) for k, v in mapping.items()}, "units": units,
              "import_record_sha256": record["import_sha256"], "library_tool": "WB-IMPORT-01"}
    data = {"schema": DATA_SCHEMA, "dataset_id": dataset_id, "label": (label or dataset_id).strip(),
            "row_ids": row_ids, "columns": columns, "declared_units": units, "modulus_kind": modulus_kind,
            "symbols": MODULUS_KINDS[modulus_kind], "missing": {r: v for r, v in missing.items() if v},
            "source": source}
    data["data_sha256"] = digest({k: data[k] for k in ("row_ids", "columns", "declared_units", "modulus_kind")})
    return data


def frequency_groups(data):
    """Distinct frequency values in acquisition order, with their rows. Proposal of the grouping only."""
    if "frequency" not in data["columns"]:
        return []
    groups = {}
    for i, f in enumerate(data["columns"]["frequency"]):
        if f is not None:
            groups.setdefault(f, []).append(i)
    unit = data["declared_units"]["frequency"]
    return [{"key": repr(f), "frequency": f, "unit": unit, "frequency_hz": f if unit == "Hz" else f / (2 * math.pi),
             "n_rows": len(ix), "first_row": data["row_ids"][ix[0]], "last_row": data["row_ids"][ix[-1]],
             "interleaved": ix[-1] - ix[0] + 1 != len(ix)} for f, ix in groups.items()]


# --------------------------------------------------------------------------- CP1 hold

HOLD_KEYS = ("signal", "start", "duration", "reference_time", "method", "max_step", "evaluation_times",
             "slope_interval", "temperature_setpoint", "drift_limit")


def _first_last_c(values, unit):
    """First and last measured temperature of the hold rows in °C, in acquisition order."""
    got = [v for v in values if v is not None]
    off = proto.KELVIN_OFFSET if unit == "K" else 0.0
    return [got[0] - off, got[-1] - off] if got else [None, None]


def analyze_hold(data, recipe):
    """Isothermal-hold metrics for one dataset. Times in the dataset's declared time unit."""
    r = dict(recipe or {})
    unknown = set(r) - set(HOLD_KEYS)
    if unknown:
        raise ProtocolError("Unknown hold settings: " + ", ".join(sorted(unknown)))
    if "time" not in data["columns"]:
        raise ProtocolError("This dataset has no time column; map elapsed time to analyse a hold")
    signal = _need(r, "signal", "the signal (storage, loss or tan δ)")
    if signal not in SIGNAL_UNIT or signal not in data["columns"]:
        raise ProtocolError(f"Signal {signal!r} is not a mapped column")
    for key, what in (("start", "the hold start"), ("duration", "the hold duration"),
                      ("reference_time", "the reference time"), ("method", "the lookup rule")):
        _need(r, key, what)
    units = data["declared_units"]
    signals = {s: {"values": data["columns"][s], "unit": units[s]} for s in SIGNAL_UNIT if s in data["columns"]}
    temp = data["columns"].get("temperature")
    try:
        res = proto.hold_analysis(
            data["columns"]["time"], signals, row_ids=data["row_ids"], time_unit=units["time"], signal=signal,
            start=r["start"], duration=r["duration"], reference_time=r["reference_time"], method=r["method"],
            max_step=r.get("max_step"), evaluation_times=r.get("evaluation_times") or (),
            slope_interval=r.get("slope_interval"), temperature=temp,
            temperature_unit=units.get("temperature"), temperature_setpoint=r.get("temperature_setpoint"),
            drift_limit=r.get("drift_limit"))
    except proto.ProtocolError as exc:
        raise ProtocolError(str(exc)) from exc
    sym = data["symbols"].get(signal, "tan δ")
    ids = data["row_ids"]
    a, b = ids.index(res["hold"]["row_start"]), ids.index(res["hold"]["row_end"])
    ends = _first_last_c(temp[a:b + 1], units["temperature"]) if temp is not None else [None, None]
    res["warnings"] += [f"Slope: {w}" for w in (res.get("slope") or {}).get("warnings") or []]
    read = [("reference", res["reference"]), *((e["label"], e) for e in [*res["evaluations"], res["end_of_hold"]])]
    res["warnings"] += [w for name, item in read if (w := also_crossed(f"{sym} at {name}", item))]
    if temp is None:
        res["warnings"].append("No temperature column mapped: thermal drift during the hold was not checked")
    return {"schema": "vitrifit-dma-hold-1", "protocol_version": PROTOCOL_VERSION, "tool": TOOL_PIN,
            "dataset_id": data["dataset_id"], "label": data["label"], "data_sha256": data["data_sha256"],
            "original_sha256": data["source"]["original_sha256"], "modulus_kind": data["modulus_kind"],
            "signal_symbol": sym, "recipe": r, "recipe_sha256": digest(r),
            "measured_temperature": _hold_temperature(res, ends), **res}


def _hold_temperature(res, ends):
    """Measured temperature on the hold rows (protocol_hold_temperature_v2), or a plain statement that there is none."""
    d, hold = res.get("temperature_drift"), res["hold"]
    out = {"available": bool(d and d["valid"]), "mean_c": None, "min_c": None, "max_c": None, "first_c": None,
           "last_c": None, "n": 0,
           "n_rows": hold["n_rows"], "row_start": hold["row_start"], "row_end": hold["row_end"],
           "definition_id": "protocol_hold_temperature_v2"}
    if out["available"]:
        out.update({k: d[k] for k in ("mean_c", "min_c", "max_c", "n")}, first_c=ends[0], last_c=ends[1])
    out["text"] = (f"{_temperature_text(out)}, hold rows {out['row_start']}–{out['row_end']}" if out["available"]
                   else "not measured (no temperature values on the hold rows)")
    return out


def _degrees(v):
    """°C for a sentence. A difference between samples is always written beside it with _difference."""
    return f"{round(v, 3) + 0.0:.10g}"


def _difference(v):
    return f"{round(v, 9) + 0.0:.12g}"


def _temperature_course(t):
    """First and last temperature, written only when the hold did not stay at one value."""
    return "" if t["first_c"] == t["last_c"] else f", from {_degrees(t['first_c'])} to {_degrees(t['last_c'])} °C"


def _temperature_text(t):
    part = "" if t["n"] == t["n_rows"] else f", read on {t['n']} of {t['n_rows']} rows"
    return f"mean {_degrees(t['mean_c'])} °C, range {_degrees(t['min_c'])}–{_degrees(t['max_c'])} °C{_temperature_course(t)}{part}"


def hold_temperature_rows(res):
    """The measured hold temperature as table rows for the CSV of one hold."""
    t = res["measured_temperature"]
    base = {"dataset_id": res["dataset_id"], "unit": "°C", "valid": t["available"],
            "reason": None if t["available"] else t["text"], "definition_id": t["definition_id"],
            "source_rows": f"{t['row_start']}–{t['row_end']}", "n": t["n"]}
    return [{**base, "label": f"measured temperature in hold, {what}", "quantity": f"measured_temperature_{key}",
             "value": t[f"{key}_c"]} for key, what in (("mean", "mean"), ("min", "lowest"), ("max", "highest"), ("first", "first"), ("last", "last"))]


def hold_summary_rows(res):
    """Flat rows: one per reported quantity (SI: s, Pa or 1)."""
    unit = res["signal_unit"]
    sym = res["signal_symbol"]
    rows = []

    def add(label, quantity, value, u, valid, reason, did, extra=None):
        rows.append({"dataset_id": res["dataset_id"], "label": label, "quantity": quantity, "value": value,
                     "unit": u, "valid": valid, "reason": reason, "definition_id": did, **(extra or {})})
    ref = res["reference"]
    add(f"{sym} reference", "reference_value", ref.get("value"), unit, ref["valid"], ref.get("reason"),
        "value_at_v1", {"time_s": ref["time_s"], "source_rows": " ".join(ref.get("source_rows") or [])})
    for ev in res["evaluations"] + [res["end_of_hold"]]:
        add(f"{sym} at {ev['label']}", "value_at_time", ev.get("value"), unit, ev["valid"], ev.get("reason"),
            "value_at_v1", {"time_s": ev["time_s"], "source_rows": " ".join(ev.get("source_rows") or [])})
        if ev["valid"] and ev.get("retention_percent") is not None:
            add(f"retention at {ev['label']}", "retention_percent", ev["retention_percent"], "%", True, None,
                "isothermal_hold_v1", {"time_s": ev["time_s"]})
            add(f"change at {ev['label']}", "absolute_change", ev["absolute_change"], unit, True, None,
                "isothermal_hold_v1", {"time_s": ev["time_s"]})
            add(f"relative change at {ev['label']}", "relative_change", ev["relative_change"], "1", True, None,
                "isothermal_hold_v1", {"time_s": ev["time_s"]})
    s = res.get("slope")
    if s:
        add(f"d{sym}/dt", "observed_slope", s.get("value"), s.get("unit", unit + "/s"), s["valid"], s.get("reason"),
            "observed_time_slope_v1", {"n": s.get("n"), "slope_se": s.get("slope_se"),
                                       **({"covered_s": "–".join(repr(v) for v in s["covered_s"])} if s.get("covered_s") else {})})
        if s.get("percent_of_reference_per_h") is not None:
            add(f"d{sym}/dt relative", "observed_slope_relative", s["percent_of_reference_per_h"], "%/h", True, None,
                "observed_time_slope_v1", {"slope_se": s.get("percent_of_reference_per_h_se")})
    d = res.get("temperature_drift")
    if d:
        add("temperature range", "temperature_range", d.get("range_c"), "°C", d["valid"], d.get("reason"),
            "temperature_drift_v1")
        if d.get("max_abs_deviation_c") is not None:
            add("largest deviation from set point", "temperature_deviation", d["max_abs_deviation_c"], "°C", True,
                None, "temperature_drift_v1")
    return rows


# --------------------------------------------------------------------------- CP2 cycles

def label_segments(segments):
    """H1, H2 … / C1, C2 … in acquisition order (protocol_cycle_label_v1)."""
    counts, out = {"heating": 0, "cooling": 0}, []
    for s in segments:
        d = s["direction"]
        if d in counts:
            counts[d] += 1
            lab = ("H" if d == "heating" else "C") + str(counts[d])
            out.append({**s, "cycle_label": lab, "cycle_number": counts[d]})
        else:
            out.append({**s, "cycle_label": None, "cycle_number": None})
    return out


def cycle_segments(trace, reversal_threshold_c):
    thr = _num(reversal_threshold_c, "Reversal threshold (°C)")
    segs = label_segments(engine.propose_segments(trace["temperature_c"], reversal_threshold_c=thr))
    t = np.asarray(trace["temperature_c"], float)
    for s in segs:
        steps = np.abs(np.diff(t[s["row_start"]:s["row_end"] + 1]))
        s["largest_step_c"] = float(steps.max()) if len(steps) else None
        s["row_id_start"], s["row_id_end"] = trace["row_ids"][s["row_start"]], trace["row_ids"][s["row_end"]]
        if trace.get("time_s") is not None:
            ts = trace["time_s"]
            s["time_start_s"], s["time_end_s"] = ts[s["row_start"]], ts[s["row_end"]]
    return segs


def _segment_metrics(trace, seg, spec, thr):
    """Same windows and definitions on one segment; each item independent."""
    a, b = seg["row_start"], seg["row_end"] + 1
    t = trace["temperature_c"][a:b]
    ids = trace["row_ids"][a:b]
    out = {}
    common = spec.get("common_temperatures_c") or []
    if common:
        method = _need(spec, "method", "the lookup rule for values at a common temperature")
        step = spec.get("max_step_c")
        for tc in common:
            tc = _num(tc, "Common temperature")
            for name, key in (("storage", "storage_pa"), ("loss", "loss_pa"), ("tan_delta", "tan_delta")):
                out[f"{name}@{tc:g}"] = _guard(lambda key=key, tc=tc: proto.value_at(
                    t, trace[key][a:b], tc, row_ids=ids, method=method, max_step=step))
    for item in spec.get("transitions") or []:
        kind = _need(item, "kind", "the transition definition")
        name = item.get("label") or kind
        if kind == "onset":
            for key in ("glassy", "transition"):
                w = _need(item, key, f"the {key} window of {name}")
                if not isinstance(w, (list, tuple)) or len(w) != 2:
                    raise ProtocolError(f"The {key} window of {name} needs a lower and an upper temperature")
        else:
            _need(item, "t_low", f"the lower window temperature of {name}")
            _need(item, "t_high", f"the upper window temperature of {name}")
        if kind == "tan_delta_peak":
            out[name] = _guard(lambda item=item: engine.tan_delta_peak(
                trace, engine.window_from_temperature(trace, seg, item["t_low"], item["t_high"], label=name), thr))
        elif kind == "loss_peak":
            out[name] = _guard(lambda item=item: engine.loss_modulus_peak(
                trace, engine.window_from_temperature(trace, seg, item["t_low"], item["t_high"], label=name), thr))
        elif kind == "onset":
            out[name] = _guard(lambda item=item: engine.storage_modulus_onset(
                trace, engine.window_from_temperature(trace, seg, *item["glassy"], label="Glassy tangent"),
                engine.window_from_temperature(trace, seg, *item["transition"], label="Transition tangent"), thr))
        else:
            raise ProtocolError(f"Unknown transition definition {kind!r}")
    rate = _guard(lambda: engine.heating_rate(trace, {**engine.window_from_temperature(
        trace, seg, seg["temperature_min_c"], seg["temperature_max_c"], label="Segment"), "label": "Segment"}, thr))
    return out, rate


def _value_of(m):
    return m.get("value") if m and m.get("valid") else None


def compare_cycles(traces, spec):
    """traces: {sample_id: trace}. spec: reversal_threshold_c, entries [{sample_id, segment_index, row_id_start,
    row_id_end, role}] (the rows confirmed when the cycle was selected; a segment that now spans other rows is refused),
    references {heating: entry_no, cooling: entry_no} (optional), common_temperatures_c, method, max_step_c,
    transitions [{kind, label, t_low, t_high | glassy, transition}]."""
    thr = _num(_need(spec, "reversal_threshold_c", "the reversal threshold"), "Reversal threshold (°C)")
    entries = _need(spec, "entries", "the cycles to compare")
    if not isinstance(entries, list) or not entries:
        raise ProtocolError("Choose at least one cycle")
    if not (spec.get("common_temperatures_c") or spec.get("transitions")):
        raise ProtocolError("Choose a common temperature or a transition definition to compare")
    if spec.get("common_temperatures_c") and spec.get("method") == "linear_consecutive" and spec.get("max_step_c") is None:
        raise ProtocolError("Declare the largest temperature step allowed between bracketing rows")
    rows, seen = [], set()
    for k, e in enumerate(entries):
        sid = _need(e, "sample_id", f"the sample of cycle {k + 1}")
        segi = _need(e, "segment_index", f"the segment of cycle {k + 1}")
        if (sid, segi) in seen:
            raise ProtocolError(f"Cycle {sid} segment {segi} is selected twice")
        seen.add((sid, segi))
        base = {"entry": k, "sample_id": sid, "segment_index": segi, "role": str(e.get("role") or "")[:60]}
        tr = traces.get(sid)
        if tr is None:
            rows.append({**base, "valid": False, "reason": f"Sample {sid!r} is not in the project"})
            continue
        segs = cycle_segments(tr, thr)
        if not isinstance(segi, int) or not 0 <= segi < len(segs):
            rows.append({**base, "valid": False, "reason": f"Segment {segi} does not exist ({len(segs)} proposed)"})
            continue
        seg = segs[segi]
        want = (e.get("row_id_start"), e.get("row_id_end"))
        if None in want:
            raise ProtocolError(f"Confirm the rows of cycle {k + 1} ({sid} segment {segi}): propose segments and "
                                "select the cycle so its rows are recorded with the selection")
        if want != (seg["row_id_start"], seg["row_id_end"]):
            rows.append({**base, "valid": False, "selected_rows": list(want),
                         "reason": f"Segment {segi} of {sid} was selected as rows {want[0]}–{want[1]}, but with a "
                                   f"{thr:g} °C reversal threshold it is {seg['cycle_label'] or 'undetermined'} rows "
                                   f"{seg['row_id_start']}–{seg['row_id_end']}. Propose segments again and re-confirm "
                                   "the cycle; a selection is never moved to other rows."})
            continue
        if seg["direction"] not in ("heating", "cooling"):
            rows.append({**base, "valid": False, "reason": "Undetermined segment: no heating/cooling direction"})
            continue
        metrics, rate = _segment_metrics(tr, seg, spec, thr)
        rows.append({**base, "valid": True, "reason": None, "label": tr["label"], "direction": seg["direction"],
                     "cycle_label": seg["cycle_label"], "segment": seg, "metrics": metrics, "rate": rate,
                     "data_sha256": tr["data_sha256"], "original_sha256": tr["source"].get("original_sha256"),
                     "filename": tr["source"].get("filename")})
    refs = dict(spec.get("references") or {})
    ref_rows = {}
    for direction, k in refs.items():
        if k is None:
            continue
        if direction not in ("heating", "cooling") or not isinstance(k, int) or not 0 <= k < len(rows):
            raise ProtocolError(f"Reference for {direction} must be one of the selected cycles")
        if not rows[k]["valid"]:
            raise ProtocolError(f"The {direction} reference cycle is not valid: {rows[k]['reason']}")
        if rows[k]["direction"] != direction:
            raise ProtocolError(f"The {direction} reference is a {rows[k]['direction']} segment; heating and cooling "
                                "are never compared")
        ref_rows[direction] = rows[k]
    for r in rows:
        if not r["valid"]:
            continue
        ref = ref_rows.get(r["direction"])
        r["reference_entry"] = None if ref is None else ref["entry"]
        diffs = {}
        if ref is not None and ref is not r:
            for name, m in r["metrics"].items():
                v, v0 = _value_of(m), _value_of(ref["metrics"].get(name))
                if v is None or v0 is None:
                    diffs[name] = {"valid": False, "value": None,
                                   "reason": "Value missing in this cycle or in the reference"}
                else:
                    d = {"valid": True, "reason": None, "value": v - v0}
                    if v0 != 0 and m.get("definition_id") == "value_at_v1":
                        d["relative"] = (v - v0) / v0
                    diffs[name] = d
        r["differences"] = diffs
    directions = {r["direction"] for r in rows if r["valid"]}
    warnings = []
    if len(directions) > 1:
        warnings.append("Both heating and cooling cycles are listed; each is compared only with its own direction")
    warnings += [w for r in rows if r["valid"] for name, m in r["metrics"].items()
                 if (w := also_crossed(f"{r['label']} {r['cycle_label']}, {name} °C", m))]
    for d in ("heating", "cooling"):
        if d in directions and d not in ref_rows:
            warnings.append(f"No {d} reference chosen: {d} cycles are listed without differences")
    return {"schema": "vitrifit-dma-cycles-1", "protocol_version": PROTOCOL_VERSION, "engine_version":
            engine.ENGINE_VERSION, "tool": TOOL_PIN, "spec": copy.deepcopy(spec), "spec_sha256": digest(spec),
            "rows": rows, "warnings": warnings, "limits": CYCLE_LIMITS,
            "definitions": {k: DEFINITIONS[k] for k in ("protocol_cycle_label_v1", "protocol_cycle_compare_v1",
                                                        "value_at_v1")} | {
                k: engine.DEFINITIONS[k] for k in ("studio_turning_point_hysteresis_v1", "studio_dma_tan_delta_peak_v1",
                                                   "dma_loss_modulus_peak_v1",
                                                   "studio_storage_modulus_tangent_intersection_v1")}}


def _metric_unit(name, m):
    if name.startswith(("storage@", "loss@")):
        return "Pa"
    if name.startswith("tan_delta@"):
        return "1"
    return m.get("unit") or "°C"


def cycles_table(res):
    """Provenance-rich flat table, one row per cycle and quantity."""
    out = []
    spec = res["spec"]
    for r in res["rows"]:
        base = {"sample_id": r["sample_id"], "filename": r.get("filename"), "original_sha256": r.get("original_sha256"),
                "data_sha256": r.get("data_sha256"), "segment_index": r["segment_index"], "role": r["role"],
                "direction": r.get("direction"), "cycle_label": r.get("cycle_label"),
                "row_id_start": r.get("segment", {}).get("row_id_start"), "row_id_end": r.get("segment", {}).get("row_id_end"),
                "reversal_threshold_c": spec.get("reversal_threshold_c"), "method": spec.get("method"),
                "max_step_c": spec.get("max_step_c"), "reference_entry": r.get("reference_entry")}
        if not r["valid"]:
            out.append({**base, "quantity": "cycle", "value": None, "unit": None, "valid": False, "reason": r["reason"],
                        "definition_id": "protocol_cycle_compare_v1", "difference": None, "source_rows": None})
            continue
        rate = r.get("rate")
        if rate and rate.get("value") is not None:
            out.append({**base, "quantity": "temperature_rate", "value": rate["value"], "unit": "°C/min", "valid": True,
                        "reason": None, "definition_id": "ols_time_temperature", "difference": None, "source_rows": None})
        for name, m in r["metrics"].items():
            d = r["differences"].get(name)
            out.append({**base, "quantity": name, "value": _value_of(m), "unit": _metric_unit(name, m),
                        "valid": bool(m.get("valid")), "reason": m.get("reason"),
                        "definition_id": m.get("definition_id"),
                        "difference": None if not d or not d.get("valid") else d["value"],
                        "source_rows": " ".join(m.get("source_rows") or ([m["row_id"]] if m.get("row_id") else []))})
    return out


# --------------------------------------------------------------------------- CP3 multifrequency

def _subset_trace(data, rows, key, label):
    cols, units = data["columns"], data["declared_units"]
    ids = [data["row_ids"][i] for i in rows]
    need = ["temperature", "storage"]
    if "loss" not in cols and "tan_delta" not in cols:
        raise ProtocolError("Map E″/G″ or tan δ for the transition definitions")
    for role in need + [r for r in ("loss", "tan_delta", "time") if r in cols]:
        if role not in cols:
            raise ProtocolError(f"Map the {ROLE_QUANTITY[role]} column")
        miss = [ids[k] for k, i in enumerate(rows) if cols[role][i] is None]
        if miss:
            raise ProtocolError(f"{ROLE_QUANTITY[role]} missing at {', '.join(miss[:5])} in this frequency; "
                                "the ramp is not analysed across missing rows")
    pick = lambda role: [cols[role][i] for i in rows] if role in cols else None
    sc = proto.MODULUS_SCALES
    storage = [v * sc[units["storage"]] for v in pick("storage")]
    loss = None if "loss" not in cols else [v * sc[units["loss"]] for v in pick("loss")]
    return engine.build_trace(sample_id=key, label=label, row_ids=ids, temperature=pick("temperature"),
                              storage=storage, loss=loss, tan_delta=pick("tan_delta"), time=pick("time"),
                              temperature_unit=units["temperature"], modulus_unit="Pa",
                              time_unit=units.get("time", "s"),
                              tan_delta_source="measured" if loss is None else "computed",
                              source=data["source"])


def frequency_sources(data=None, studio=None):
    """[(key, label, trace|error, conditions)] from one protocol dataset (frequency column) or from studio samples
    with researcher-declared frequencies: studio = [(sample_id, trace, frequency, unit)]."""
    out = []
    if data is not None:
        if "frequency" not in data["columns"]:
            raise ProtocolError("This dataset has no frequency column")
        freq = data["columns"]["frequency"]
        for g in frequency_groups(data):
            rows = [i for i, f in enumerate(freq) if f == g["frequency"]]
            cond = {"frequency": g["frequency"], "frequency_unit": g["unit"], "frequency_hz": g["frequency_hz"],
                    "n_rows": len(rows), "rows": [data["row_ids"][rows[0]], data["row_ids"][rows[-1]]],
                    "interleaved": g["interleaved"]}
            if "amplitude" in data["columns"]:
                amp = [data["columns"]["amplitude"][i] for i in rows if data["columns"]["amplitude"][i] is not None]
                cond.update(amplitude_min=min(amp) if amp else None, amplitude_max=max(amp) if amp else None,
                            amplitude_unit=data["declared_units"]["amplitude"])
            try:
                tr = _subset_trace(data, rows, g["key"], f"{g['frequency']:g} {g['unit']}")
            except (engine.DMAError, ProtocolError) as exc:
                tr = {"error": str(exc)}
            out.append((g["key"], f"{g['frequency']:g} {g['unit']}", tr, cond))
        missing = [data["row_ids"][i] for i, f in enumerate(freq) if f is None]
        if missing:
            out.append(("missing-frequency", "rows without frequency",
                        {"error": f"{len(missing)} row(s) have no frequency ({', '.join(missing[:5])}) and belong to "
                                  "no ramp"}, {"n_rows": len(missing)}))
    for sid, tr, f, unit in studio or []:
        f = _num(f, f"Frequency of {sid}")
        if unit not in proto.FREQUENCY_UNITS or f <= 0:
            raise ProtocolError(f"Declare a positive frequency in Hz or rad/s for {sid}")
        out.append((sid, f"{tr['label']} ({f:g} {unit})", tr,
                    {"frequency": f, "frequency_unit": unit, "frequency_hz": f if unit == "Hz" else f / (2 * math.pi),
                     "n_rows": len(tr["row_ids"]), "studio_sample": True}))
    return out


def analyze_multifrequency(sources, spec, *, modulus_kind):
    """spec: reversal_threshold_c, segment_index, definitions [{kind, label, t_low, t_high | glassy, transition}],
    overrides {key: {label: window}}, excluded [keys], arrhenius {model, definition, points [keys]} (optional)."""
    thr = _num(_need(spec, "reversal_threshold_c", "the reversal threshold"), "Reversal threshold (°C)")
    segi = _need(spec, "segment_index", "the segment analysed at every frequency")
    defs = _need(spec, "definitions", "at least one transition definition")
    if not isinstance(defs, list) or not defs:
        raise ProtocolError("Choose at least one transition definition")
    labels = [d.get("label") or d.get("kind") for d in defs]
    if len(set(labels)) != len(labels):
        raise ProtocolError("Give each transition definition a distinct label")
    overrides = spec.get("overrides") or {}
    excluded = set(spec.get("excluded") or [])
    rows, warnings = [], []
    for key, label, tr, cond in sources:
        base = {"key": key, "label": label, "conditions": cond, "excluded": key in excluded}
        if "error" in tr:
            rows.append({**base, "valid": False, "reason": tr["error"]})
            continue
        try:
            segs = cycle_segments(tr, thr)
        except engine.DMAError as exc:
            rows.append({**base, "valid": False, "reason": str(exc)})
            continue
        if not isinstance(segi, int) or not 0 <= segi < len(segs):
            rows.append({**base, "valid": False, "reason": f"Segment {segi} does not exist ({len(segs)} proposed)"})
            continue
        seg = segs[segi]
        if seg["direction"] not in ("heating", "cooling"):
            rows.append({**base, "valid": False, "reason": "Undetermined segment"})
            continue
        used = [{**d, **(overrides.get(key, {}).get(lab) or {}), "label": lab} for d, lab in zip(defs, labels)]
        items = [{"label": d["label"], "kind": d.get("kind"), "adjusted": bool(overrides.get(key, {}).get(d["label"])),
                  "window": {k: d.get(k) for k in ("t_low", "t_high", "glassy", "transition")}} for d in used]
        metrics, rate = _segment_metrics(tr, seg, {"transitions": used}, thr)
        rows.append({**base, "valid": True, "reason": None, "direction": seg["direction"],
                     "cycle_label": seg["cycle_label"], "segment": seg, "metrics": metrics, "rate": rate,
                     "windows": items, "data_sha256": tr["data_sha256"]})
    valid = [r for r in rows if r["valid"]]
    if len({r["direction"] for r in valid}) > 1:
        warnings.append("The chosen segment is heating for some frequencies and cooling for others; the comparison "
                        "mixes directions — choose the segment per dataset so all are the same direction")
    amps = {(r["conditions"].get("amplitude_min"), r["conditions"].get("amplitude_max")) for r in valid
            if "amplitude_min" in r["conditions"]}
    if len(amps) > 1:
        warnings.append("Oscillation amplitude differs between frequencies; comparisons are conditional on it")
    if valid and not any("amplitude_min" in r["conditions"] for r in valid):
        warnings.append("No amplitude/strain column mapped: amplitude equality between frequencies is not verified")
    rates = [r["rate"]["value"] for r in valid if r.get("rate") and r["rate"].get("value") is not None]
    if rates and (max(rates) - min(rates)) > 0.1 * max(abs(v) for v in rates):
        warnings.append("Temperature rates differ by more than 10 % between frequencies")
    if any(r["conditions"].get("interleaved") for r in valid):
        warnings.append("Frequencies are interleaved in one acquisition; each frequency's rows are analysed in "
                        "their own acquisition order")
    arr = None
    a = spec.get("arrhenius")
    if a:
        arr = _arrhenius(rows, a, labels)
    sym = MODULUS_KINDS[modulus_kind]
    return {"schema": "vitrifit-dma-multifrequency-1", "protocol_version": PROTOCOL_VERSION,
            "engine_version": engine.ENGINE_VERSION, "tool": TOOL_PIN, "modulus_kind": modulus_kind,
            "symbols": sym, "spec": copy.deepcopy(spec), "spec_sha256": digest(spec), "rows": rows,
            "arrhenius": arr, "warnings": warnings, "limits": MULTI_LIMITS,
            "definitions": {"protocol_multifrequency_v1": DEFINITIONS["protocol_multifrequency_v1"],
                            "frequency_arrhenius_v1": DEFINITIONS["frequency_arrhenius_v1"]}}


def _arrhenius(rows, a, labels):
    model = a.get("model")
    if model not in ARRHENIUS_MODELS:
        return {"valid": False, "deferred": True, "reason": "Choose the model explicitly (no model is selected "
                "automatically)", "value": None}
    definition = a.get("definition")
    if definition not in labels:
        return {"valid": False, "deferred": True, "value": None,
                "reason": "Choose which transition definition provides the temperatures"}
    points = a.get("points")
    if not isinstance(points, list) or not points:
        return {"valid": False, "deferred": True, "value": None, "reason": "Select the eligible frequencies to fit"}
    by_key = {r["key"]: r for r in rows}
    f, t, labs, choices, problems = [], [], [], [], []
    for k in points:
        r = by_key.get(k)
        if r is None:
            problems.append(f"{k}: not a frequency of this comparison")
        elif r.get("excluded"):
            problems.append(f"{r['label']}: excluded by the researcher")
        elif not r["valid"]:
            problems.append(f"{r['label']}: {r['reason']}")
        else:
            m = r["metrics"].get(definition) or {}
            if not m.get("valid"):
                problems.append(f"{r['label']}: {definition} not valid ({m.get('reason')})")
            else:
                f.append(r["conditions"]["frequency_hz"])
                t.append(m["value"])
                labs.append(r["label"])
                choices.append(_point_choice(r, definition))
    if len(set(labs)) < len(labs) and not problems:       # two samples of one name: add the ID
        labs = [f"{lab} [{k}]" for lab, k in zip(labs, points)]
    if len({str(k) for k in points}) < len(points):
        problems.append("a frequency is selected twice")
    if problems:
        return {"valid": False, "deferred": True, "value": None, "model": model, "definition": definition,
                "points": points, "reason": "Fit deferred: " + "; ".join(problems)}
    dirs = {by_key[k]["direction"] for k in points}
    if len(dirs) > 1:
        return {"valid": False, "deferred": True, "value": None, "reason": "Fit deferred: selected points mix heating "
                "and cooling segments"}
    res = proto.frequency_arrhenius(f, t, frequency_unit="Hz", temperature_unit="°C", labels=labs, choices=choices)
    if not res["valid"]:
        res["deferred"] = True
        res["reason"] = "Fit deferred: " + res["reason"]
    res.update(model=model, model_text=ARRHENIUS_MODELS[model], definition=definition, points=points)
    return res


WINDOW_NAMES = {"t_low": "window from (°C)", "t_high": "window to (°C)", "glassy": "glassy window (°C)",
                "transition": "transition window (°C)"}


def _point_choice(row, definition):
    """Definition and window that the researcher chose for this frequency, as the tool compares and reports them."""
    w = next(x for x in row["windows"] if x["label"] == definition)
    return {"definition": w["label"], **{WINDOW_NAMES[k]: list(v) if isinstance(v, (list, tuple)) else v
                                         for k, v in w["window"].items() if v is not None}}


def multifrequency_table(res):
    out = []
    for r in res["rows"]:
        c = r["conditions"]
        base = {"key": r["key"], "label": r["label"], "frequency": c.get("frequency"),
                "frequency_unit": c.get("frequency_unit"), "frequency_hz": c.get("frequency_hz"),
                "amplitude_min": c.get("amplitude_min"), "amplitude_max": c.get("amplitude_max"),
                "amplitude_unit": c.get("amplitude_unit"), "excluded": r["excluded"],
                "direction": r.get("direction"), "segment_index": res["spec"].get("segment_index"),
                "rate_c_min": (r.get("rate") or {}).get("value"), "data_sha256": r.get("data_sha256")}
        if not r["valid"]:
            out.append({**base, "quantity": "ramp", "value": None, "unit": None, "valid": False, "reason": r["reason"],
                        "definition_id": "protocol_multifrequency_v1", "window": None})
            continue
        for w in r["windows"]:
            m = r["metrics"].get(w["label"]) or {}
            out.append({**base, "quantity": w["label"], "value": _value_of(m), "unit": "°C", "valid": bool(m.get("valid")),
                        "reason": m.get("reason"), "definition_id": m.get("definition_id"),
                        "window": json.dumps({k: v for k, v in w["window"].items() if v is not None})})
    return out


# --------------------------------------------------------------------------- CP4 batch

def _window_rows(trace, seg, recipe):
    """Resolve each confirmed window to rows for the per-sample preview."""
    out = []

    def one(label, lo, hi):
        try:
            w = engine.window_from_temperature(trace, seg, lo, hi, label=label)
            out.append({"label": label, "valid": True, "t_low_c": w["t_low_c"], "t_high_c": w["t_high_c"],
                        "row_id_start": w["row_id_start"], "row_id_end": w["row_id_end"],
                        "n_rows": w["row_end"] - w["row_start"] + 1})
        except engine.DMAError as exc:
            out.append({"label": label, "valid": False, "reason": str(exc)})
    for p in recipe.get("peaks") or []:
        one(p.get("label", "Tα"), p["t_low"], p["t_high"])
    for p in recipe.get("loss_peaks") or []:
        one(p.get("label", "E″ peak"), p["t_low"], p["t_high"])
    if recipe.get("onset"):
        one("Glassy tangent", *recipe["onset"]["glassy"])
        one("Transition tangent", *recipe["onset"]["transition"])
    for key in ("glassy_modulus", "rubbery_modulus"):
        m = recipe.get(key)
        if m and m.get("mode") == "window":
            one(key, m["t_low"], m["t_high"])
    return out


def batch_preview_ramp(samples, recipe, sample_ids, *, expected_direction, overrides=None, excluded=None):
    """samples: {sid: {'trace', 'recipe', 'included'}}. Nothing is committed."""
    if expected_direction not in ("heating", "cooling"):
        raise ProtocolError("Declare the expected segment direction (heating or cooling) for the batch")
    if not sample_ids:
        raise ProtocolError("Select the samples")
    _once(sample_ids, "samples")
    unknown = set(recipe or {}) - set(engine.default_recipe())
    if unknown:
        raise ProtocolError("Unknown recipe keys: " + ", ".join(sorted(unknown)))
    overrides, excluded = dict(overrides or {}), dict(excluded or {})
    rows = []
    for sid in sample_ids:
        s = samples.get(sid)
        if s is None:
            rows.append({"sample_id": sid, "status": "invalid", "reasons": [f"Sample {sid!r} is not in the project"]})
            continue
        tr = s["trace"]
        current = digest(s.get("recipe"))          # the recipe an apply would replace
        if sid in excluded:
            rows.append({"sample_id": sid, "status": "excluded", "reasons": [str(excluded[sid] or "excluded")],
                         "declared_units": tr["declared_units"], "current_recipe_sha256": current})
            continue
        full = {**engine.default_recipe(), **copy.deepcopy(recipe or {}), **copy.deepcopy(overrides.get(sid) or {})}
        reasons = []
        try:
            an = engine.analyze(tr, full)
        except engine.DMAError as exc:
            rows.append({"sample_id": sid, "status": "invalid", "reasons": [str(exc)], "recipe": full,
                         "declared_units": tr["declared_units"], "current_recipe_sha256": current})
            continue
        seg = an["segment"]
        if seg["direction"] != expected_direction:
            alt = [x["segment_index"] for x in an["segments"] if x["direction"] == expected_direction]
            reasons.append(f"Segment {full['segment']} is {seg['direction']}, not {expected_direction}"
                           + (f"; adjust this sample to segment {alt[0]}" if alt else "; no such segment"))
        windows = _window_rows(tr, seg, full)
        reasons += [f"{w['label']}: {w['reason']}" for w in windows if not w["valid"]]
        reasons += an["errors"]
        reasons += [f"{i.get('label')}: {i['reason']}" for i in an["items"] if not i["valid"]]
        rows.append({"sample_id": sid, "label": tr["label"], "status": "invalid" if reasons else "valid",
                     "reasons": reasons, "recipe": full, "adjusted": sid in overrides,
                     "declared_units": tr["declared_units"], "tan_delta_source": tr["tan_delta_source"],
                     "segment": {k: seg[k] for k in ("segment_index", "direction", "temperature_min_c",
                                                      "temperature_max_c", "n_points")},
                     "windows": windows, "results": engine.summary_rows(an), "data_sha256": tr["data_sha256"],
                     "warnings": an["warnings"], "current_recipe_sha256": current})
    mods = {json.dumps(r.get("declared_units"), sort_keys=True) for r in rows if r.get("declared_units")}
    tds = {r.get("tan_delta_source") for r in rows if r.get("tan_delta_source")}
    warnings = []
    if len(mods) > 1:
        warnings.append("Samples were imported with different declared units (all converted exactly to °C and Pa); "
                        "check each mapping")
    if len(tds) > 1:
        warnings.append("Some samples use measured tan δ and others E″/E′; tan δ results are not the same definition")
    return _batch_report("ramp", recipe, expected_direction, rows, overrides, excluded, warnings)


def temperature_tolerance(value):
    """The researcher's tolerance as a temperature difference in °C (the same number in K), or None when not entered."""
    if value is None:
        return None
    try:
        tol = _num(value, "Tolerance")
    except (ProtocolError, OverflowError):
        tol = -1.0
    if tol < 0:
        raise ProtocolError("The measured-temperature tolerance must be a finite number of °C, zero or larger; leave it "
                            f"empty for no tolerance (got {str(value)[:40]!r})")
    return tol


def batch_preview_hold(datasets, recipe, dataset_ids, *, overrides=None, excluded=None, temperature_tolerance_c=None):
    if not dataset_ids:
        raise ProtocolError("Select the datasets")
    _once(dataset_ids, "datasets")
    tolerance = temperature_tolerance(temperature_tolerance_c)
    overrides, excluded = dict(overrides or {}), dict(excluded or {})
    rows = []
    units = set()
    for did in dataset_ids:
        d = datasets.get(did)
        if d is None:
            rows.append({"sample_id": did, "status": "invalid", "reasons": [f"Dataset {did!r} is not in the project"]})
            continue
        if did in excluded:
            rows.append({"sample_id": did, "status": "excluded", "reasons": [str(excluded[did] or "excluded")],
                         "declared_units": d["declared_units"]})
            continue
        full = {**copy.deepcopy(recipe or {}), **copy.deepcopy(overrides.get(did) or {})}
        units.add((d["declared_units"].get("time"), d["modulus_kind"]))
        try:
            res = analyze_hold(d, full)
        except ProtocolError as exc:
            rows.append({"sample_id": did, "status": "invalid", "reasons": [str(exc)], "recipe": full,
                         "declared_units": d["declared_units"]})
            continue
        summary = _hold_pool_keys(res, hold_summary_rows(res))
        reasons = [f"{r['label']}: {r['reason']}" for r in summary if not r["valid"]]
        rows.append({"sample_id": did, "label": d["label"], "status": "invalid" if reasons else "valid",
                     "reasons": reasons, "recipe": full, "adjusted": did in overrides,
                     "declared_units": d["declared_units"], "modulus_kind": d["modulus_kind"],
                     "hold": res["hold"], "measured_temperature": res["measured_temperature"], "results": summary,
                     "data_sha256": d["data_sha256"],
                     "warnings": res["warnings"]})
    warnings = []
    if len({u[0] for u in units}) > 1:
        warnings.append("Datasets declare different time units: hold settings are read in each dataset's own unit; "
                        "adjust the samples whose unit differs")
    if len({u[1] for u in units}) > 1:
        warnings.append("Tensile/flexural and shear moduli are mixed; replicate statistics are refused across them")
    return _batch_report("hold", recipe, None, rows, overrides, excluded, warnings, tolerance)


# Physical conditions a hold value depends on, in canonical units. Two samples are pooled only when all match.
HOLD_CONDITIONS = {"start_s": ("hold start", "s"), "end_s": ("hold end", "s"), "reference_s": ("reference time", "s"),
                   "setpoint_c": ("temperature set point", "°C")}
# Canonical-unit comparison tolerance: absorbs only conversion roundoff (e.g. 423.15 K − 273.15 = 149.99999999999997).
CONDITION_RTOL = CONDITION_ATOL = 1e-9
_EVAL_PREFIX = {"value_at_time", "retention_percent", "absolute_change", "relative_change"}


def _hold_pool_keys(res, summary):
    """Attach to each hold result the key it is pooled by and the canonical conditions it depends on.

    The key is the physical role (reference, value at a time given in seconds, end of hold, slope, drift), never the
    label text, which is written in each dataset's own time unit."""
    drift = res.get("temperature_drift") or {}
    base = {"start_s": res["hold"]["start_s"], "end_s": res["hold"]["end_s"],
            "reference_s": res["reference"]["time_s"], "setpoint_c": drift.get("setpoint_c")}
    out = []
    for x in summary:
        cond = dict(base)
        label = x["label"]
        if x["quantity"] in _EVAL_PREFIX and not label.endswith("end of hold"):
            role = ("at", round(float(x["time_s"]), 9))
            cond["time_s"] = x["time_s"]
            canonical = label.rsplit(" at ", 1)[0] + f" at t = {x['time_s']:g} s"
        elif label.endswith("end of hold"):
            role, canonical = ("end",), label
        else:
            role, canonical = ("fixed",), label
        if x["quantity"].startswith("observed_slope"):
            iv = (res.get("slope") or {}).get("interval_s")
            cond["slope_interval_s"] = list(iv) if iv else None
        out.append({**x, "pool_key": [x["quantity"], x["definition_id"], x["unit"], res["signal"], *role],
                    "pool_label": canonical, "conditions": cond})
    return out


def _same(a, b):
    if a is None or b is None:
        return a is b
    if isinstance(a, list):
        return isinstance(b, list) and len(a) == len(b) and all(_same(p, q) for p, q in zip(a, b))
    return math.isclose(a, b, rel_tol=CONDITION_RTOL, abs_tol=CONDITION_ATOL)


def _condition_mismatch(vals):
    """Reason why values taken under different physical conditions must not be averaged, or None."""
    names = {**{k: v for k, v in HOLD_CONDITIONS.items()}, "time_s": ("evaluation time", "s"),
             "slope_interval_s": ("slope interval", "s")}
    first = vals[0][1]["conditions"]
    parts = []
    for key in first:
        if all(_same(x["conditions"].get(key), first[key]) for _, x in vals[1:]):
            continue
        what, unit = names[key]

        def show(v):
            if v is None:
                return "none"
            return "–".join(f"{p:g}" for p in v) + f" {unit}" if isinstance(v, list) else f"{v:g} {unit}"
        parts.append(f"{what} differs (" + ", ".join(f"{sid} {show(x['conditions'].get(key))}" for sid, x in vals)
                     + ")")
    if not parts:
        return None
    return ("Mean and SD withheld: values taken under different physical conditions are not replicates; "
            + "; ".join(parts) + ". Individual values are kept; align the settings (in canonical s and °C) to pool.")


# Measured temperatures are compared on an absolute 1e-9 °C: a K column minus 273.15 and the mean over the rows are off
# by about 1e-13 °C. This is number representation only, far below any thermometer reading, not a tolerance.
TEMPERATURE_ROUNDOFF_C = 1e-9
WITHHELD_TEMPERATURE = ("differs", "partly_missing")


def _temperature_check(samples, tolerance):
    """Compare the measured hold temperatures of all pooled samples together (protocol_hold_temperature_v2).

    samples: [(sample_id, measured_temperature)]. 'reason' is set only when mean and SD must be withheld."""
    have = [(sid, t) for sid, t in samples if t["available"]]
    none = [sid for sid, t in samples if not t["available"]]
    spread = {k: max(t[f"{k}_c"] for _, t in have) - min(t[f"{k}_c"] for _, t in have)
              for k in ("mean", "min", "max", "first", "last")} if have else None
    each = "; ".join(f"{sid} {_temperature_text(t)}" for sid, t in have)
    entered = ("no tolerance was entered" if tolerance is None
               else f"the researcher's tolerance is {_difference(tolerance)} °C")
    reason = None
    if not have:
        status = "not_measured"
        text = f"Measured temperature not available ({', '.join(none)}), so it was not compared"
    elif none:
        status = "partly_missing"
        reason = (f"no measured hold temperature for {', '.join(none)}, so a match with the others cannot be shown "
                  f"({each})")
        text = reason[0].upper() + reason[1:]
    elif len(samples) == 1:
        status, text = "single", f"One sample, nothing to compare: {each}"
    else:
        worst = max(spread.values())
        if worst <= TEMPERATURE_ROUNDOFF_C:
            status = "equal"
            text = f"Measured temperatures equal ({each})"
        else:
            size = (f"largest difference {_difference(worst)} °C (mean {_difference(spread['mean'])}, lowest "
                    f"{_difference(spread['min'])}, highest {_difference(spread['max'])}, first "
                    f"{_difference(spread['first'])}, last {_difference(spread['last'])})")
            ok = tolerance is not None and worst <= tolerance + TEMPERATURE_ROUNDOFF_C
            status = "within_tolerance" if ok else "differs"
            text = f"Measured temperatures differ ({each}); {size}; {entered}"
            reason = None if ok else text[0].lower() + text[1:]
    if tolerance is not None and status in ("equal", "single", "partly_missing", "not_measured"):
        text += f"; {entered}"
    return {"status": status, "tolerance_c": tolerance, "spread_c": spread, "text": text, "reason": reason,
            "samples": [{"sample_id": sid, **{k: t[k] for k in ("mean_c", "min_c", "max_c", "first_c", "last_c", "n", "n_rows", "row_start",
                                                                "row_end")}} for sid, t in samples],
            "definition_id": "protocol_hold_temperature_v2"}


def temperature_only_withheld(report):
    """Labels of results that share every setting but are withheld for their measured temperatures.

    These are the results that a batch saved before temperatures were compared showed as one mean."""
    return [s["label"] for s in report["summaries"] if s.get("withheld_for") == ["temperature"]]


def _batch_report(kind, recipe, direction, rows, overrides, excluded, warnings, tolerance=None):
    """Individual values and mean ± SD (n−1) per result over valid, not excluded samples.

    Ramp results pool by label and unit. Hold results pool by physical role and only when start, end, reference
    (and evaluation time, slope interval) in s and the set point in °C match, and the measured hold temperatures are
    equal or within the researcher's tolerance; otherwise the mean and SD are withheld with the reason and the
    individual values are kept."""
    _once([r["sample_id"] for r in rows], "samples")
    temps = {r["sample_id"]: r["measured_temperature"] for r in rows if r.get("measured_temperature")}
    per = {}
    for r in rows:
        if r["status"] != "valid":
            continue
        for x in r["results"]:
            key = tuple(x["pool_key"]) if "pool_key" in x else (x["label"], x["unit"])
            per.setdefault(key, []).append((r["sample_id"], x))
    summaries = []
    mixed = kind == "hold" and len({r.get("modulus_kind") for r in rows if r["status"] == "valid"}) > 1
    for key, vals in per.items():
        unit = vals[0][1]["unit"]
        labels = {x["label"] for _, x in vals}
        label = labels.pop() if len(labels) == 1 else vals[0][1].get("pool_label", vals[0][1]["label"])
        is_hold = "conditions" in vals[0][1]
        settings_differ = _condition_mismatch(vals) if is_hold else None
        check = _temperature_check([(sid, temps[sid]) for sid, _ in vals], tolerance) if is_hold else None
        mismatch = settings_differ
        if check and check["reason"]:
            mismatch = (f"{settings_differ} {check['reason']}." if settings_differ else
                        f"Mean and SD withheld: {check['reason']}. Individual values are kept; pooling them needs your "
                        "own tolerance or samples held at the same temperature." if check["status"] == "differs" else
                        f"Mean and SD withheld: {check['reason']}. Individual values are kept.")
        if mixed:
            s = {"valid": False, "reason": "Tensile and shear moduli mixed", "n": 0, "samples": [], "skipped": []}
        elif mismatch:
            s = {"valid": False, "reason": mismatch, "n": None, "samples": [], "skipped": []}
        else:
            s = engine.replicate_summary(vals)
        entry = {"label": label, "unit": unit, "mean": s.get("mean"), "sd": s.get("sd"), "n": s.get("n"),
                 "valid": s["valid"], "reason": s.get("reason"), "samples": s.get("samples"),
                 "skipped": s.get("skipped"), "individual": [{"sample_id": sid, "value": x["value"],
                                                               "valid": x["valid"], **({"conditions": x["conditions"]}
                                                                                       if "conditions" in x else {})}
                                                              for sid, x in vals],
                 "definition_id": "dma_replicate_summary_v1"}
        if is_hold:
            entry["conditions"] = None if mismatch else vals[0][1]["conditions"]
            entry["temperature"] = check
            entry["withheld_for"] = [w for w, on in (("modulus", mixed), ("settings", settings_differ),
                                                     ("temperature", check["reason"])) if on]
        summaries.append(entry)
    settings = {"kind": kind, "recipe": recipe, "expected_direction": direction, "overrides": overrides,
                "excluded": excluded, **({"temperature_tolerance_c": tolerance} if kind == "hold" else {})}
    report = {"schema": "vitrifit-dma-batch-1", "protocol_version": PROTOCOL_VERSION,
              "engine_version": engine.ENGINE_VERSION, "tool": TOOL_PIN, "settings": settings, "rows": rows,
              "summaries": summaries, "warnings": warnings,
              "counts": {s: sum(1 for r in rows if r["status"] == s) for s in ("valid", "invalid", "excluded")},
              "definition": DEFINITIONS["protocol_batch_v1"]}
    report["preview_sha256"] = digest({"settings": settings, "rows": [(r["sample_id"], r["status"],
                                                                       r.get("data_sha256"), r.get("recipe"),
                                                                       r.get("current_recipe_sha256"))
                                                                      for r in rows]})
    return report


def batch_csv(report):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["# VitriFit DMA batch", report["settings"]["kind"], "protocol", report["protocol_version"],
                "engine", report["engine_version"], "tool", report["tool"]["tool_id"], report["tool"]["commit"]])
    w.writerow(["# settings", json.dumps(report["settings"], ensure_ascii=False, sort_keys=True)])
    hold = report["settings"]["kind"] == "hold"
    if hold:
        tol = report["settings"]["temperature_tolerance_c"]
        w.writerow(["# measured-temperature tolerance (°C, researcher's choice)",
                    "none entered" if tol is None else repr(tol)])
        w.writerow(["# measured-temperature comparison", DEFINITIONS["protocol_hold_temperature_v2"]])
    for msg in report["warnings"]:
        w.writerow(["# warning", msg])
    w.writerow(["sample_id", "status", "adjusted", "label", "quantity", "value", "unit", "valid", "reason",
                "definition_id", "data_sha256", "sample_reasons"]
               + (["measured_temperature_mean_c", "measured_temperature_min_c", "measured_temperature_max_c",
                   "measured_temperature_first_c", "measured_temperature_last_c", "measured_temperature_rows", "sample_warnings"] if hold else []))

    def temperature(r):
        t = r.get("measured_temperature")
        told = " | ".join(r.get("warnings") or [])
        if not hold or t is None:
            return [""] * 6 + [told] if hold else []
        return ([repr(t[k]) for k in ("mean_c", "min_c", "max_c", "first_c", "last_c")] if t["available"] else [""] * 5) + [
            f"{t['row_start']}–{t['row_end']} ({t['n']} of {t['n_rows']} rows)" if t["available"] else t["text"], told]
    for r in report["rows"]:
        if not r.get("results"):
            w.writerow([r["sample_id"], r["status"], r.get("adjusted", False), "", "", "", "", "", "", "",
                        r.get("data_sha256", ""), " | ".join(r["reasons"]), *temperature(r)])
            continue
        for x in r["results"]:
            w.writerow([r["sample_id"], r["status"], r.get("adjusted", False), x["label"], x["quantity"],
                        "" if x["value"] is None else repr(x["value"]), x["unit"], x["valid"], x.get("reason") or "",
                        x["definition_id"], r.get("data_sha256", ""), " | ".join(r["reasons"]), *temperature(r)])
    w.writerow([])
    w.writerow(["summary_label", "mean", "sd", "n", "unit", "samples", "skipped", "valid", "reason", "definition_id"]
               + (["conditions", "individual", "measured_temperature_check", "measured_temperature_tolerance_c",
                   "measured_temperature_detail"] if hold else []))
    for s in report["summaries"]:
        w.writerow([s["label"], "" if s["mean"] is None else repr(s["mean"]), "" if s["sd"] is None else repr(s["sd"]),
                    "" if s["n"] is None else s["n"], s["unit"], " | ".join(s["samples"] or []),
                    " | ".join(s["skipped"] or []), s["valid"], s.get("reason") or "", s["definition_id"]]
                   + ([json.dumps(s.get("conditions"), sort_keys=True),
                       json.dumps(s["individual"], sort_keys=True, ensure_ascii=False), s["temperature"]["text"],
                       "" if s["temperature"]["tolerance_c"] is None else repr(s["temperature"]["tolerance_c"]),
                       json.dumps(s["temperature"], sort_keys=True, ensure_ascii=False)] if hold else []))
    return buf.getvalue()


def table_csv(rows, header_note):
    buf = io.StringIO()
    w = csv.writer(buf)
    for line in header_note:
        w.writerow(line)
    if rows:
        keys = list(rows[0])
        for r in rows[1:]:
            keys += [k for k in r if k not in keys]
        w.writerow(keys)
        for r in rows:
            w.writerow(["" if r.get(k) is None else (repr(r[k]) if isinstance(r[k], float) else r[k]) for k in keys])
    return buf.getvalue()


# --------------------------------------------------------------------------- synthetic demo data

def synthetic_hold_csv(*, e0_mpa=2000.0, k_per_s=2e-5, t_c=150.0, drift_c_per_s=0.0, step_s=(30, 30, 60, 120),
                       duration_s=3600.0, missing_rows=(), header=True):
    """Known-answer hold: E′ = E0 (1 − k t), E″ = 0.05 E′ in kPa, T = Tset + drift·t (generated, not measured)."""
    t, ts, k = 0.0, [], 0
    while t <= duration_s + 1e-9:
        ts.append(round(t, 6))
        t += step_s[k % len(step_s)]
        k += 1
    lines = ["# Synthetic isothermal hold generated by VitriFit DMA (not measured)"]
    if header:
        lines.append("Time (s),Temperature (°C),Storage modulus E' (MPa),Loss modulus E'' (kPa),Tan delta")
    for i, tv in enumerate(ts):
        e = e0_mpa * (1 - k_per_s * tv)
        cells = [repr(tv), repr(t_c + drift_c_per_s * tv), repr(e), repr(e * 1000 * 0.05), repr(0.05)]
        if i in missing_rows:
            cells[2] = ""
        lines.append(",".join(cells))
    return "\n".join(lines) + "\n"


def synthetic_multifrequency_csv(freqs=(0.1, 1.0, 10.0), *, ea=300e3, ln_a=95.0, amplitude=0.05):
    """Interleaved multifrequency ramp; tan δ peak at T(f) = Ea / (R (ln A − ln f)) (generated, not measured)."""
    from . import synthetic
    lines = ["# Synthetic multifrequency DMA ramp generated by VitriFit DMA (not measured)",
             "Time (min),Temperature (°C),Frequency (Hz),Strain (%),Storage modulus E' (MPa),"
             "Loss modulus E'' (MPa),Tan delta"]
    tps = {f: ea / (proto.GAS_CONSTANT * (ln_a - math.log(f))) - proto.KELVIN_OFFSET for f in freqs}
    curves = {f: synthetic.ramp(t_start=20, t_end=200, step=1.0, tm=tps[f] - 10, er=8, peaks=((tps[f], 0.9, 9.0),),
                                base=0.015) for f in freqs}
    n = len(curves[freqs[0]]["temperature_c"])
    for i in range(n):
        for f in freqs:
            c = curves[f]
            lines.append(",".join(repr(float(v)) for v in (c["time_min"][i], c["temperature_c"][i], f, amplitude,
                                                           c["storage_mpa"][i], c["loss_mpa"][i], c["tan_delta"][i])))
    return "\n".join(lines) + "\n", tps
