"""TH-01 and TH-03 to TH-05. Map explicit workbook quantities to the DMA, DSC and TGA methods.

Rows in this API are one-based workbook observations in acquisition order.
Only the engine call uses zero-based indices. No filename or header inference.
"""
from __future__ import annotations

from fractions import Fraction
import hashlib
import math

import numpy as np

from . import numeric_dataset as nd, thermal_analysis as ta
from .dma_comparison import observed_metric
from .network_density import median_storage
from .vendor import kpa_dsc as dsc_core

VERSION = "workbook_thermal_v1"
DMA = {"tan": ("tan",), "ratio": ("storage", "loss"), "loss": ("loss",),
       "point": ("storage",), "plateau": ("storage",), "onset": ("storage",)}
DSC = {"step", "melting", "crystallization", "cold_crystallization", "cycles"}
TGA = {"mass", "steps", "dtg", "maxdtg", "tangent", "supplied"}
# Cycle names are proposals: a pass reverses by at least 1 °C and spans at least 5 °C.
# A drift smaller than this after the first observation is treated as the instrument settling.
SETTLE_C = 2.
CYCLE_RULE = {"reversal_threshold_c": 1., "min_span_c": 5.}
QUANTITIES = {"t": ("Temperature",), "storage": ("Storage modulus",), "loss": ("Loss modulus",),
              "tan": ("Loss factor (tan δ)", "Loss factor", "Tan delta", "Tan δ"),
              "heat": ("Heat flow", "Mass-normalized heat flow"),
              "mass": ("Mass", "Relative mass", "Mass percentage"), "time": ("Time",), "dtg": ("DTG",)}
TITLES = {"storage": "Storage modulus E′", "loss": "Loss modulus E″", "tan": "tan δ",
          "heat": "Heat flow", "ratio": "E″ / E′"}


def digest(payload):
    return hashlib.sha256(nd.canonical(payload).encode()).hexdigest()


def _mapping(ds, method, columns):
    if method not in DMA and method not in DSC and method not in TGA:
        raise ValueError("Choose a supported thermal method")
    required = {"t", *DMA.get(method, ("heat",))}
    if method in TGA:
        required = {"t", "mass"} | ({"dtg"} if method == "supplied" else set()) | ({"time"} & set(columns))
    if method == "tan" and "storage" in columns:
        required.add("storage")
    if set(columns) != required or len(set(columns.values())) != len(columns):
        raise ValueError("Map just the required signals to distinct columns")
    index = {col["id"]: i for i, col in enumerate(ds["columns"])}
    rules, indices = {}, {}
    for key, cid in columns.items():
        if cid not in index:
            raise ValueError("Select a workbook column for " + QUANTITIES[key][0])
        col = ds["columns"][index[cid]]
        declared = col.get("quantity", "").casefold()
        name = next((q for q in QUANTITIES[key] if q.casefold() == declared), QUANTITIES[key][0])
        rules[key] = nd.scientific_column(col, name)
        indices[key] = index[cid]
    return rules, indices


def _value(value, rule, row):
    number = nd.convert_value(value, rule, f"{rule['quantity']} at workbook row {row}")
    if rule["to"] == "°C" and number <= -273.15:
        raise ValueError(f"Temperature at row {row} must exceed absolute zero")
    return number


def _cycle_rule(rule, method):
    """The adjustable pass heuristics, checked. Defaults: 5 °C minimum span, 1 °C reversal."""
    if rule is None:
        return CYCLE_RULE
    if method != "cycles" or not isinstance(rule, dict) or set(rule) != set(CYCLE_RULE):
        raise ValueError("Pass rules apply to DSC cycles and need a minimum span and a reversal")
    reverse, least = rule["reversal_threshold_c"], rule["min_span_c"]
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in (reverse, least)) or not .01 <= reverse <= least <= 1000:
        raise ValueError("Use a reversal of at least 0.01 °C and a minimum span not smaller than it")
    return {"reversal_threshold_c": float(reverse), "min_span_c": float(least)}


def _cycles(t, rule=CYCLE_RULE):
    """Named heating and cooling passes in workbook rows, from the finite temperatures in acquisition order."""
    rows = [i for i, v in enumerate(t, 1) if v is not None]
    if len(rows) < 2:
        return []
    passes = dsc_core.dsc_cycles([t[i-1] for i in rows], **rule)
    return [{"first": rows[c["row_start"]], "last": rows[c["row_end"]], "direction": c["direction"], "label": c["label"]}
            for c in passes if c["label"]]


def _tolerance(value, method):
    if value is None:
        return None
    if method not in DMA or type(value) not in (int, float) or not .001 <= value <= 5:
        raise ValueError("A reversal tolerance applies to DMA scans, between 0.001 and 5 °C")
    return float(value)


def _advance(t, span):
    """Rows that repeat or reverse the scan, and a proposed first row after the initial settling."""
    sign = -1 if span["direction"] == "cooling" else 1
    best, held = None, []
    for r in range(span["first"], span["last"]+1):
        v = sign*t[r-1]
        if best is not None and v <= best:
            held.append(r)
        else:
            best = v
    start = span["first"]
    for r in held:
        if abs(t[r-1]-t[span["first"]-1]) > SETTLE_C:
            break
        start = r+1
    if span["last"]-start+1 < ta.MIN_WINDOW_POINTS:
        start = span["first"]
    # Rows before the proposed start may still lie at or above the first kept temperature.
    best, repeats = None, []
    for r in range(start, span["last"]+1):
        v = sign*t[r-1]
        if best is not None and v <= best:
            repeats.append(r)
        else:
            best = v
    return {**({"start": start} if start != span["first"] else {}), **({"repeats": repeats} if repeats else {})}


def trace(dataset, method, columns, tolerance=None, cycle_rule=None):
    """Plot gaps explicitly. Invalid selected observations are rejected on Analyze."""
    ds = nd.check_dataset(dataset)
    rules, idx = _mapping(ds, method, columns)
    tolerance = _tolerance(tolerance, method)
    cycle_rule = _cycle_rule(cycle_rule, method)
    values = {k: [] for k in columns}
    for i, row in enumerate(ds["rows"], 1):
        for k, j in idx.items():
            try:
                v = _value(row[j], rules[k], i)
            except ValueError:
                v = None
            values[k].append(v)
    t = values["t"]
    spans = []
    # A missing temperature separates passes. Never bridge the gap or associate
    # a click with the same temperature on a different cycle.
    start = 0
    for stop, temp in enumerate([*t,None]):
        if temp is not None:
            continue
        if stop-start >= 2:
            for seg in ta.propose_segments(t[start:stop], reversal_threshold_c=tolerance or (.5 if method in TGA else .001)):
                spans.append({"first": start+seg["row_start"]+1, "last": start+seg["row_end"]+1,
                              "direction": seg["direction"]})
        start = stop+1
    if tolerance is None:
        spans = [{**s, **_advance(t, s)} if s["direction"] in ("heating", "cooling") else s for s in spans]
    if method in TGA:
        curves = [{"name": "Mass remaining", "unit": rules["mass"]["to"], "y": values["mass"]}]
        if "dtg" in values:
            curves.append({"name": "Supplied DTG", "unit": rules["dtg"]["to"], "y": values["dtg"]})
        return {"t": t, "scans": spans, "curves": curves}
    cycles = _cycles(t, cycle_rule) if method in DSC else []
    for scan in spans if cycles else []:
        inside = [c["label"] for c in cycles if c["first"] <= scan["first"] and scan["last"] <= c["last"]]
        if inside:
            scan["label"] = inside[0]
    if method == "ratio":
        ratio = []
        for u, v in zip(values["loss"], values["storage"]):
            q = u/v if v and v > 0 and u is not None else None
            ratio.append(q if q is not None and math.isfinite(q) else None)
        values["ratio"] = ratio
    keys = ["ratio"] if method == "ratio" else [k for k in ("storage","loss","tan","heat") if k in values]
    view = {"t": t, "scans": spans, "curves": [
        {"y": values[k], "name": TITLES[k], "unit": rules[k]["to"] if k in rules else "1"} for k in keys]}
    return {**view, "cycles": cycles} if method in DSC else view


def _positive(spec, quantity):
    if not isinstance(spec, dict) or set(spec) != {"value", "unit"} or not isinstance(spec["unit"], str):
        raise ValueError(f"Provide {quantity} with an explicit unit")
    rule = nd.conversion(quantity, spec["unit"])
    value = nd.convert_value(spec["value"], rule, quantity)
    if value <= 0:
        raise ValueError(f"{quantity} must be positive. Specify scan direction separately.")
    return {**rule, "value": spec["value"], "converted": value}


def _windows(config, names, keys=("a","b")):
    windows = {}
    for key, name in zip(keys, names):
        pair = config.get(key)
        if not isinstance(pair, list) or len(pair) != 2 or any(type(i) is not int for i in pair):
            raise ValueError(f"Select the {name} window on the graph")
        windows[name] = dict(row_start=pair[0]-1, row_end=pair[1]-1)
    return windows


def analyze(dataset, config):
    if config["method"] == "spectrum":
        from .numeric_ftir import analyze as analyze_ftir
        return analyze_ftir(dataset, config)
    ds = nd.check_dataset(dataset)
    method, columns = config["method"], config["columns"]
    rules, indices = _mapping(ds, method, columns)
    first, last, direction = config["first"], config["last"], config["direction"]
    if method in TGA:
        return _tga(ds, config, rules, indices)
    if method == "cycles":
        return _cycle_overlay(ds, config, rules, indices)
    if {"windows", "excluded_rows", "cycle_rule", "passes_confirmed", "smoothing"} & set(config):
        raise ValueError("Several intervals, pass rules, excluded rows or curve smoothing do not apply to this method")
    if (type(first) is not int or type(last) is not int or not 1 <= first <= last <= len(ds["rows"])
            or last-first+1 < ta.MIN_WINDOW_POINTS):
        raise ValueError("Select at least four contiguous workbook observations")
    if direction not in ("heating", "cooling"):
        raise ValueError("Confirm the scan direction")
    rows = list(range(first,last+1))
    vals = {k: np.array([_value(ds["rows"][r-1][j], rules[k], r) for r in rows]) for k,j in indices.items()}
    t = vals["t"]
    tolerance = _tolerance(config.get("reversal_tolerance_c"), method)
    against = np.flatnonzero(np.diff(t) * (1 if direction == "heating" else -1) <= 0)
    if len(against) and tolerance is None:
        r = rows[against[0]+1]
        raise ValueError("Repeated temperature, reversal or wrong direction. Select one strictly monotone scan. "
                         f"First at workbook row {r}, {t[against[0]+1]:g} °C ({len(against)} in the selection).")
    ta._window_slice(t, 0, len(t)-1, direction, tolerance or .001)
    conditions = {}
    if tolerance is not None:
        conditions.update(reversal_tolerance_c=tolerance, repeated_or_reversed_rows=len(against))
    if "rate" in config:
        conditions["rate"] = _positive(config["rate"], "Scan rate")
    if "frequency_hz" in config:
        f = config["frequency_hz"]
        if method not in DMA or type(f) not in (int,float) or not math.isfinite(f) or f <= 0:
            raise ValueError("Provide a positive DMA frequency in Hz")
        conditions["frequency_hz"] = f
    if "mass" in config:
        if method not in DSC or rules["heat"]["to"] != "mW" or not (config.get("energy") or config.get("specific")):
            raise ValueError("Use mass only for specific quantities from total heat flow")
        conditions["mass"] = _positive(config["mass"], "Sample mass")
    if config.get("energy") and (method not in DSC or "rate" not in conditions):
        raise ValueError("Specific thermal results require an explicit constant scan rate")
    if method in DMA and ("sign" in config or "baseline" in config):
        raise ValueError("Heat-flow conventions are for DSC only")
    if ("a" in config or "b" in config) and method not in ("step", "onset") or "c" in config and method != "step":
        raise ValueError("Extra line-fit windows do not apply to this method")
    if "inflection" in config and method != "step":
        raise ValueError("The inflection tangent applies to a DSC glass transition only")
    if config.get("specific") and method not in DSC:
        raise ValueError("Mass normalization is for DSC heat flow only")
    if "target_c" in config and method != "point":
        raise ValueError("Select a target only for a storage point")
    if "picked_row" in config and method not in ("tan","ratio","loss","melting","crystallization","cold_crystallization"):
        raise ValueError("Peak selection does not apply to this method")
    out, line, metric = _report(ds, config, rules, "DMA" if method in DMA else "DSC", conditions, rows)

    if tolerance is not None:
        out["warnings"].append(f"{len(against)} observation(s) repeat or reverse by less than {tolerance:g} °C. "
                               "All were kept in recorded order.")

    def peak_mark(i, y, unit, title):
        r = rows[i]
        if config.get("picked_row", r) != r:
            raise ValueError(f"The selected point is not the unique peak (row {r}). Narrow the window around your peak.")
        out["peak_row"] = r
        metric(title, t[i], "°C")
        line(title, [t[i]], [y[i]], unit, "marker", [r])

    with np.errstate(over="raise", invalid="raise", divide="raise"):
        try:
            if method in DMA:
                _dma(out, t, vals, line, metric, peak_mark)
            else:
                _dsc(out, t, vals["heat"], line, metric, peak_mark)
            out["digest"] = digest(out)
        except ArithmeticError as exc:
            raise ValueError("Numerical range exceeded. Check magnitudes and units.") from exc
    return out


def _report(ds, config, rules, technique, conditions, rows):
    out = dict(algorithm=VERSION, technique=technique, method=config["method"],
               workbook_id=ds.get("workbook",{}).get("id"), dataset_sha256=digest(ds),
               config=config, conversions=rules, conditions=conditions, rows=rows,
               warnings=[], series=[], metrics=[], numpy_version=np.__version__)

    def line(name, x, y, unit, role="signal", source=()):
        out["series"].append(dict(name=name, x=list(map(float,x)), y=list(map(float,y)), unit=unit,
                                  rows=list(source), role=role))

    def metric(name, value, unit):
        if not math.isfinite(value):
            raise ValueError("Numerical range exceeded. Check magnitudes and units.")
        out["metrics"].append({"name":name, "value":float(value), "unit":unit})
    return out, line, metric


def _tga(ds, config, rules, indices):
    from .numeric_tga import analyze_tga
    first, last = config["first"], config["last"]
    if type(first) is not int or type(last) is not int or not 1 <= first < last <= len(ds["rows"]):
        raise ValueError("Select a contiguous interval on the graph")
    skip = config.get("excluded_rows", [])
    if skip and config["method"] not in ("mass", "steps") and not (config["method"] == "dtg" and config.get("smoothing")):
        raise ValueError("Raw derivatives and onsets use neighbouring rows. Select an interval without excluded rows, "
                         "or use smoothed DTG, which treats each side separately.")
    if len(set(skip)) != len(skip) or any(type(r) is not int or not first < r < last for r in skip):
        raise ValueError("List distinct excluded rows strictly inside the selected interval. Move its ends directly.")
    rows = [r for r in range(first, last+1) if r not in set(skip)]
    # Keep the source decimals exact, so unit changes cannot perturb ties or reference rows.
    vals = {}
    for key, j in indices.items():
        rule = rules[key]
        scale = Fraction(str(rule["factor"]))
        if key == "dtg" and rule["from"].replace(" ", "").endswith("/min"):
            scale = Fraction(1000 if rule["from"].replace(" ", "").startswith("g/") else 1, 60)
        vals[key] = []
        for r in rows:
            raw = ds["rows"][r-1][j]
            _value(raw, rule, r)
            vals[key].append(Fraction(str(raw))*scale + Fraction(str(rule["offset"])))
    out, line, metric = _report(ds, config, rules, "TGA", {}, rows)
    try:
        analyze_tga(out, vals, line, metric)
    except OverflowError as exc:
        raise ValueError("Numerical range exceeded. Check magnitudes and units.") from exc
    out["digest"] = digest(out)
    return out


def _cycle_overlay(ds, config, rules, indices):
    """Overlay observed passes with their names. No event, baseline or offset is applied."""
    if set(config) - {"method", "columns", "first", "last", "direction", "windows", "sign", "specific", "mass", "energy", "cycle_rule",
                      "passes_confirmed"} or config.get("energy"):
        raise ValueError("Unexpected settings for a cycle comparison")
    windows = config.get("windows") or []
    if not 2 <= len(windows) <= 6 or any(len(w) != 2 or any(type(r) is not int for r in w) for w in windows):
        raise ValueError("Select two to six heating or cooling passes")
    if (config["direction"] != "cycles" or config["first"] != min(w[0] for w in windows)
            or config["last"] != max(w[1] for w in windows)):
        raise ValueError("The recorded range must cover the selected passes")
    if config.get("sign") not in (None, *dsc_core.ENDOTHERM):
        raise ValueError("Confirm the endothermic direction")
    if config.get("passes_confirmed") is not True:
        raise ValueError("Check the proposed passes against the instrument method and confirm them")
    rule = _cycle_rule(config.get("cycle_rule"), "cycles")
    named = {c["label"]: c for c in _cycles(trace(ds, "cycles", config["columns"])["t"], rule)}
    conditions = {"endotherm": config.get("sign"), "cycle_rule": rule, "passes_confirmed_by_user": True}
    if "mass" in config:
        if not config.get("specific"):
            raise ValueError("Use mass only to normalize total heat flow")
        conditions["mass"] = _positive(config["mass"], "Sample mass")
    out, line, metric = _report(ds, config, rules, "DSC", conditions, [])
    out["label"] = "Thermal cycles"
    labels = []
    for a, b in windows:
        label = next((n for n, c in named.items() if c["first"] <= a < b <= c["last"]), None)
        if label is None or b-a+1 < ta.MIN_WINDOW_POINTS:
            raise ValueError(f"Rows {a}–{b} are not one heating or cooling pass with at least four observations")
        # Missing cells stay gaps: one curve per run of complete observations, nothing bridged.
        cells = [[ds["rows"][r-1][indices[k]] for k in ("t", "heat")] for r in range(a, b+1)]
        rows = [r for r, pair in zip(range(a, b+1), cells) if None not in pair]
        if len(rows) < ta.MIN_WINDOW_POINTS:
            raise ValueError(f"Rows {a}–{b} hold fewer than four complete observations")
        t, q = (np.array([_value(ds["rows"][r-1][indices[k]], rules[k], r) for r in rows]) for k in ("t", "heat"))
        q, unit = _heat_basis(q, rules["heat"]["to"], config, conditions)
        cuts = [0, *(np.flatnonzero(np.diff(rows) > 1)+1).tolist(), len(rows)]
        for u, v in zip(cuts, cuts[1:]):
            line(label, t[u:v], q[u:v], unit, source=rows[u:v])
        if len(rows) < b-a+1:
            out["warnings"].append(f"{label} · {b-a+1-len(rows)} row(s) with missing values shown as gaps.")
        metric(label+" · start", t[0], "°C")
        metric(label+" · end", t[-1], "°C")
        labels.append(label)
        out["rows"].extend(rows)
    if len(set(labels)) != len(windows):
        raise ValueError("Select each pass once")
    out["definition"] = ("Observed passes in acquisition order. Names count passes per direction that span at least "
                         f"{rule['min_span_c']:g} °C and reverse by at least {rule['reversal_threshold_c']:g} °C. No transition "
                         "is assigned.")
    out["warnings"].append("Cycle names come from an adjustable rule on the temperature column and were confirmed by the user.")
    out["digest"] = digest(out)
    return out


def _heat_basis(q, unit, config, conditions):
    """Divide total heat flow once by the declared mass when a specific signal is requested."""
    if not config.get("specific"):
        return q, unit
    if unit != "mW" or "mass" not in conditions:
        raise ValueError("Normalize total heat flow with a declared sample mass. Specific heat flow is already normalized.")
    conditions["heat_flow_basis"] = "total heat flow divided once by the declared sample mass"
    return dsc_core.dsc_specific_heat_flow(q, conditions["mass"]["converted"]), "W/g"


def _dma(out, t, vals, line, metric, mark):
    method, rows, cfg = out["method"], out["rows"], out["config"]
    e, loss = vals.get("storage"), vals.get("loss")
    if e is not None and np.any(e <= 0):
        raise ValueError("Storage modulus must be positive")
    if loss is not None and np.any(loss < 0):
        raise ValueError("Loss modulus cannot be negative")
    if e is not None and method != "ratio":
        line(TITLES["storage"], t, e, "MPa", source=rows)
    out["warnings"].append("DMA transition definitions are distinct. Frequency, scan rate and thermal lag matter.")
    if method in ("tan","ratio","loss"):
        if method == "ratio":
            result = ta.analyze_dma_window(t,e,loss,modulus_unit="MPa",row_start=0,row_end=len(t)-1,
                                           direction=cfg["direction"],reversal_threshold_c=cfg.get("reversal_tolerance_c") or .001,csv_lines=rows)
            y = np.array(result["tan_delta"])
            peak = result["tan_delta_peak"]
        else:
            y = vals[method]
            if np.any(y < 0):
                raise ValueError("Select nonnegative loss values")
            peak = ta._peak(t, y, np.arange(len(t)), rows)
        if peak["row_index"] is None:
            raise ValueError("No unique interior maximum. Inspect endpoints and tied peaks.")
        i = peak["row_index"]
        is_loss = method == "loss"
        unit = "MPa" if is_loss else "1"
        line(TITLES[method], t, y, unit, source=rows)
        mark(i, y, unit, "E″ peak" if is_loss else "Tα · tan δ peak")
        metric(TITLES[method], y[i], unit)
        out["definition"] = f"Unique interior measured maximum of {TITLES[method]}. DMA candidate, distinct from DSC Tg."
    elif method == "point":
        target = cfg.get("target_c")
        if type(target) not in (int,float) or not math.isfinite(target) or not min(t) <= target <= max(t):
            raise ValueError("Pick a temperature within the measured interval")
        source = {"physical_rows":rows,"results":{"temperature_c":t.tolist(), "storage_modulus_pa":e*1e6,
                                                  "tan_delta":[None]*len(t)}}
        point = observed_metric(source, "storage_modulus_mpa", target, .5)
        if point["status"] != "available":
            raise ValueError("No unique observation within 0.5 °C. Click a measured point.")
        out["point"] = point
        i = point["physical_line"] - rows[0]
        metric("E′ at point",point["value"],"MPa")
        metric("Measured temperature",t[i],"°C")
        line("Selected E′",[t[i]],[e[i]],"MPa","marker",[rows[i]])
        out["definition"] = "Nearest unique observation within 0.5 °C. No interpolation or extrapolation."
    elif method == "plateau":
        center = median_storage(e)
        metric("Median E′",center,"MPa")
        metric("Mean E′",np.mean(e),"MPa")
        metric("Range / median",100*np.ptp(e)/center,"%")
        line("Median E′",t[[0,-1]],[center,center],"MPa","reference")
        out["definition"] = "Median and unweighted arithmetic mean of observed E′ over the selected interval."
        out["warnings"].append("A selected interval alone cannot establish rubbery equilibrium or a flat plateau.")
    else:
        fits = ta._onset(t, e*1e6, np.array(rows)-1, _windows(cfg, ("glassy","transition")), 0, cfg.get("reversal_tolerance_c") or .001)
        if not fits["valid"]:
            raise ValueError(fits["reason"])
        out["construction"] = fits
        out["construction_index_origin"] = 1
        tx = fits["onset_temperature_c"]
        for name in ("glassy","transition"):
            f = fits[name]
            x = t[f["row_start"]+1-rows[0]:f["row_end"]+2-rows[0]]
            x = np.linspace(min(tx,min(x)),max(tx,max(x)),50)
            if t[0]>t[-1]:
                x = x[::-1]
            def predicted(z):
                return 10**(f["intercept_log10"]+f["slope_log10_per_c"]*z)/1e6
            line(name.capitalize()+" line",x,predicted(x),"MPa","baseline")
        line("E′ onset",[tx],[predicted(tx)],"MPa","marker")
        metric("E′ onset",tx,"°C")
        out["definition"] = fits["method"] + " · intersection in log10(E′ / Pa) vs temperature."
        out["warnings"].append(fits["caveat"])

def _tangent(out, name, result, fit, unit, line, metric):
    """Report one identified onset/endset method, or say why it gave no result."""
    out["construction"][name.replace(" ", "_")] = result
    if not result["valid"]:
        out["warnings"].append(f"Onset and endset by {name} not reported. {result['reason']}")
        return
    from .numeric_tga import sensitivity_mark
    mark = sensitivity_mark(out, result["sensitivity"], name) if "sensitivity" in result else ""
    for key in ("onset", "endset"):
        line(f"Tg {key} · {name}", [result[key+"_temperature_c"]], [result[key+"_value"]], unit, "marker")
        metric(f"Tg {key} · {name}{mark}", result[key+"_temperature_c"], "°C")
    if "inflection_temperature_c" in result:
        metric(f"Inflection{mark}", result["inflection_temperature_c"], "°C")
    x = np.array([result["onset_temperature_c"], result["endset_temperature_c"]])
    line(name.capitalize(), x, x*fit["slope_per_c"]+fit["intercept"], unit, "baseline")
    out["definition"] += " " + result["method"] + " · " + result["definition"] + "."


def _dsc(out, t, q, line, metric, mark):
    rows, cfg, method = out["rows"], out["config"], out["method"]
    unit = out["conversions"]["heat"]["to"]
    sign = cfg.get("sign")
    if sign is not None and sign not in dsc_core.ENDOTHERM:
        raise ValueError("Confirm the endothermic direction")
    if (method != "step" or cfg.get("energy")) and not sign:
        raise ValueError("Declare endotherm up or down for this measurement")
    conditions = out["conditions"]
    q, unit = _heat_basis(q, unit, cfg, conditions)
    conditions["endotherm"] = sign
    if cfg.get("energy"):
        # mW/mg = W/g. The engine divides by the rate magnitude, and by the mass once for total heat flow.
        scale = dict(heat_flow_unit=unit, scan_rate_k_s=conditions["rate"]["converted"],
                     mass_mg=conditions["mass"]["converted"] if unit == "mW" and "mass" in conditions else None)
        dsc_core.specific_divisor(**scale)
        out["warnings"].append("Apparent value assuming calibrated heat flow and constant scan speed. No thermal lag correction.")
    line(TITLES["heat"], t, q, unit, source=rows)
    if method == "step":
        if "baseline" in cfg:
            raise ValueError("Select pre and post windows for a step")
        # The engine accepts local observation indices. Preserve its mapping in the record.
        windows = _windows(cfg, ("pre","post"))
        local = {k:{field:v-rows[0]+1 for field,v in w.items()} for k,w in windows.items()}
        mid = ta.analyze_dsc_window(t,q,heat_flow_unit=unit,row_start=0,row_end=len(t)-1,
                                    reversal_threshold_c=.001,direction=cfg["direction"],csv_lines=rows,
                                    midpoint_windows=local)["dsc_midpoint"]
        if not mid["valid"]:
            raise ValueError(mid["reason"])
        out["construction"] = mid
        out["construction_index_origin"] = rows[0]
        temp = mid["midpoint_temperature_c"]
        for name in ("pre","post"):
            fit = mid[name]
            x = t[[0,-1]]
            line(name.capitalize()+" baseline",x,x*fit["slope_per_c"]+fit["intercept"],unit,"baseline")
        line("Tg midpoint",[temp],[mid["half_step_value"]],unit,"marker")
        metric("Tg midpoint",temp,"°C")
        metric("Step · post − pre",mid["step_height"],unit)
        if cfg.get("energy"):
            metric("Apparent ΔCp", dsc_core.dsc_apparent_delta_cp(mid["step_height"], endotherm=sign, **scale), "J/(g·K)")
        out["definition"] = mid["method"] + " · half step between extrapolated lines."
        if cfg.get("energy"):
            out["definition"] += " Apparent ΔCp uses the endotherm-oriented specific power step in acquisition order divided by scan speed."
            if out["metrics"][-1]["value"] <= 0:
                out["warnings"].append("Non-positive ΔCp. Check heat-flow convention, direction and line windows.")
        if "c" not in cfg and "inflection" not in cfg:
            out["warnings"].append("This operational midpoint depends on both baseline windows. No onset or endset is inferred.")
            return
        out["construction"] = {"midpoint": mid}
        common = dict(direction=cfg["direction"], midpoint=mid)
        if "c" in cfg:
            w = _windows(cfg, ("transition",), ("c",))["transition"]
            manual = dsc_core.dsc_tg_onset_endset(t, q, transition={k: v-rows[0]+1 for k, v in w.items()}, **common)
            _tangent(out, "manual tangent", manual, manual.get("transition"), unit, line, metric)
        if "inflection" in cfg:
            spec = cfg["inflection"]
            if not isinstance(spec, dict) or set(spec) != {"order", "window_c"}:
                raise ValueError("The inflection tangent needs a polynomial order and a window in °C")
            steep = dsc_core.dsc_tg_inflection_tangent(t, q, window_c=spec["window_c"], polynomial_order=spec["order"], **common)
            conditions["inflection_smoothing"] = steep.get("smoothing")
            _tangent(out, "inflection tangent", steep, steep.get("inflection"), unit, line, metric)
            if steep["valid"]:
                check, names = steep["sensitivity"], {"inflection": "Inflection", "onset": "Onset", "endset": "Endset"}
                out["sensitivity"] = {"limits": check["limits"], "noise_sensitive": check["noise_sensitive"], "reasons": check["reasons"],
                    "windows": [{"window_c": w["window_c"], "status": "tangent found" if w["valid"] else w["reason"], **(
                        {f"{n} (°C)": w[k+"_temperature_c"] for k, n in names.items()} if w["valid"] else {})} for w in check["windows"]]}
        out["warnings"].append("Onset and endset are operational definitions. They follow scan order, depend on both baselines and "
                               "are not ASTM E1356 or ISO 11357-2 values. The half-step midpoint is the primary Tg.")
        return

    if cfg.get("baseline") != "endpoint_chord":
        raise ValueError("Confirm a straight baseline through the two measured window endpoints")
    # CL-17's exact numerical operation, with no spectral units or assignments.
    # Peak position is the largest signed departure, not the largest raw signal.
    try:
        peak = dsc_core.dsc_peak(t, q, event=method, endotherm=sign, direction=cfg["direction"])
    except ValueError as exc:
        raise ValueError(str(exc).replace("band extremum","Peak").replace("band row","window row")) from exc
    line("Endpoint baseline",t[[0,-1]],q[[0,-1]],unit,"baseline",[rows[0],rows[-1]])
    mark(peak["index"], q, unit, method.replace("_"," ").capitalize()+" peak")
    metric("Corrected height",peak["height"],unit)
    out["construction"] = {"baseline_rows":[rows[0],rows[-1]],"slope_per_c":float(peak["slope_per_c"]),
                           "signed_area":float(peak["signed_area"]),"area_unit":unit+"·K","tie_relative_tolerance":1e-12}
    out["definition"] = ("Observed extremum relative to a straight endpoint baseline. Signed trapezoids over "
                         "|ΔT| in scan order. Endothermic positive. Bounds are manual, not onset or endset.")
    out["warnings"].append("Event identity is operator-selected. An isolated peak and a representative baseline are required.")
    if peak["crosses_baseline"]:
        out["warnings"].append("The curve crosses the baseline. Opposite residuals contribute with their sign.")
    if cfg.get("energy"):
        if peak["area"] <= 0:
            raise ValueError("Net area opposes the chosen event. Check window and heat-flow sign.")
        metric("Window ΔH", dsc_core.dsc_enthalpy(peak["signed_area"], **scale), "J/g")
