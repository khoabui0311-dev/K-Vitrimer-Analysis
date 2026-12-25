"""Frozen plot inputs for Figure Composer. These coordinates never invoke an analysis."""
from __future__ import annotations

import hashlib
import math
import re

import numpy as np
from matplotlib import ticker

from . import numeric_dataset as nd
from . import mechanical_panel
from .qualification import NOTE, unqualified_runs

# Snapshots of saved workbook analyses: series with construction lines and markers.
THERMAL = ("DMA", "DSC", "TGA", "FTIR")
DASHES = {"solid": "-", "dash": "--", "dot": ":", "dashdot": "-.", "none": "None"}
MARKERS = {"circle": "o", "square": "s", "diamond": "D", "triangle": "^", "cross": "x", "none": "None"}
# Display conversions only. Keep arbitrary workbook units exact, as in axisControls.
DISPLAY_GROUPS = [nd._UNITS[q][1] for q in ("time", "relaxation modulus", "dimensionless")] + [
    {"Hz": math.tau, "rad/s": 1}, {"Pa·s": 1, "mPa·s": .001, "kPa·s": 1e3}, {"%": .01, "fraction": 1},
    {"W": 1, "mW": .001}, {"W/g": 1, "mW/mg": 1}, {"cm-1": 1, "cm⁻¹": 1},
    {"1": 1, "dimensionless": 1},
    {"mg": 1, "g": 1000, "µg": .001}, {"mg/s": 1, "mg/min": 1/60}, {"%/s": 1, "%/min": 1/60},
    {"J/m³": 1, "kJ/m³": 1e3, "MJ/m³": 1e6},
]


def _factor(unit, target):
    if not isinstance(unit, str) or not isinstance(target, str):
        raise ValueError("Missing axis unit")
    if unit == target:
        return 1.
    for units in DISPLAY_GROUPS:
        if unit in units and target in units:
            return units[unit] / units[target]
    raise ValueError(f"Incompatible axis units {unit} and {target}")


def _number(value):
    try:
        if not isinstance(value, bool) and math.isfinite(float(value)):
            return float(value)
    except (ValueError, TypeError, OverflowError):
        pass
    raise ValueError("Enter a finite axis or curve setting")


def _text(value):
    if not isinstance(value, str) or len(value) > 400 or any(ord(c) < 32 for c in value):
        raise ValueError("Invalid figure text")
    return value


def _values(values, unit, axis, offset=0.):
    if not isinstance(values, list) or any(x is not None and type(x) not in (float, int) for x in values):
        raise ValueError("Expected numeric coordinates or explicit gaps")
    factor = _factor(unit, axis["unit"])
    try:
        raw = np.asarray(values, dtype=float)
    except OverflowError as exc:
        raise ValueError("Coordinate out of range") from exc
    with np.errstate(over="ignore"):
        result = raw * factor
        lost = (result == 0) & (raw != 0)
        if offset:
            result = result + offset * factor
    if np.isinf(result).any() or np.any(lost):
        raise ValueError("Coordinates cannot be represented in the selected display unit")
    if axis["scale"] == "log":
        result[result <= 0] = np.nan
    return result


def lonely_points(x, y):
    """Places of points that no line can show: gaps on both sides, or equal points between gaps."""
    known = np.flatnonzero(np.isfinite(x) & np.isfinite(y))
    if not len(known):
        return []
    runs = np.split(known, np.flatnonzero(np.diff(known) > 1) + 1)
    return [int(run[0]) for run in runs if np.all(x[run] == x[run[0]]) and np.all(y[run] == y[run[0]])]


def marked_points(x, y, every):
    """Marker spacing of a line for Matplotlib. A point without a line keeps its marker, whatever the spacing."""
    lonely = lonely_points(x, y) if every and every > 1 else []
    return sorted({*range(0, len(x), every), *lonely}) if lonely else every


def _check_axis(axis):
    if not isinstance(axis, dict) or axis.get("scale") not in ("log", "linear"):
        raise ValueError("Choose linear or logarithmic axes")
    _text(axis.get("unit"))
    _text(axis.get("title"))
    if axis.get("rangeMode") not in ("auto", "manual"):
        raise ValueError("Choose automatic or manual limits")
    if axis["rangeMode"] == "manual":
        lo, hi = _number(axis.get("min")), _number(axis.get("max"))
        if lo >= hi or (axis["scale"] == "log" and lo <= 0):
            raise ValueError("Choose increasing limits and positive bounds on a log axis")
    if axis.get("tickSpacing") not in (None, "") and _number(axis["tickSpacing"]) <= 0:
        raise ValueError("Tick spacing must be positive")


def _same(actual, expected):
    return len(actual) == len(expected) and all(
        a == b or (a is not None and b is not None and math.isclose(_number(a), _number(b), rel_tol=1e-13))
        for a, b in zip(actual, expected))


def verify_sources(store, design, caches=None):
    """Check library claims at the save boundary. Reopening uses the stored vectors alone."""
    from .numeric_relaxation import get_fit

    fits, datasets, thermal, rheology = caches or ({}, {}, {}, {})

    def checked_fit(key, pin):
        if key not in fits:
            fits[key] = get_fit(store, key)
        fit = fits[key]
        fields = ("revision_id", "dataset_id", "dataset_sha256", "workbook_id", "source_sha256")
        if any(pin.get(k) != fit[k] for k in fields):
            raise ValueError("The relaxation source revision has changed")
        return fit

    for panel in design["panels"]:
        if panel["kind"] != "snapshot":
            continue
        snap = panel["snapshot"]
        comparison = snap.get("kinetics")
        if comparison and comparison.get("id"):
            original = store.get_comparison(comparison["id"])
            cfg = original["settings"]
            if (comparison.get("run_ids") != original["run_ids"]
                    or comparison.get("report") != cfg.get("workbook_report")
                    or comparison.get("inputs") != cfg.get("workbook_inputs")):
                raise ValueError("Kinetic selection differs from the saved regression")
        if comparison:
            for key, source in comparison["inputs"].items():
                if source.get("revision_id"):
                    checked_fit(key, source)
        for trace in snap["traces"]:
            pin = trace["pin"]
            if snap["kind"] == "plot":
                from .generic_panel import verify
                verify(store, trace, datasets)
                continue
            if snap["kind"] in mechanical_panel.KINDS:
                mechanical_panel.check_trace(snap, trace)
                continue
            if snap["kind"] in THERMAL:
                from .thermal_revisions import verify_curve
                verify_curve(store, trace, snap["kind"], thermal)
                continue
            if trace["role"] == "rheology":
                from .rheology_snapshot import verify_curve
                verify_curve(store, trace, rheology)
                continue
            if pin.get("run_id"):
                f = checked_fit(pin["run_id"], pin)
                r = f["results"]
                if (pin.get("definition") != f["tau_definition"] or pin.get("mapping") != f["mapping"]
                        or pin.get("reference_modulus_mpa") != r["reference_modulus_mpa"]
                        or pin.get("reference_time_s") != r["reference_time_s"]):
                    raise ValueError("Plotted reference or mapping differs from the pinned fit")
                if trace["role"] == "fit":
                    x, rows, y = r["fit_time_s"], f["grid"]["rows"], f["grid"]["absolute_mpa"]
                    if trace["yUnit"] == "1":
                        y = r["fit_normalized_prediction"]
                else:
                    rows = f["selection"]["rows"]
                    x = [v for v, k in zip(f["time_s"], f["mask"]) if k]
                    y = [v for v, k in zip(f["modulus_mpa"], f["mask"]) if k]
                    if trace["yUnit"] == "1":
                        y = [v / r["reference_modulus_mpa"] for v in y]
                if (trace["rows"] != rows or not _same(trace["x"], x) or not _same(trace["y"], y)
                        or trace["xUnit"] != "s" or trace["yUnit"] not in ("1", "MPa")):
                    raise ValueError("Plotted coordinates differ from the pinned fit")
            elif pin.get("dataset_id"):
                key = pin["dataset_id"]
                if key not in datasets:
                    datasets[key] = nd.get_dataset(store, key)
                rec = datasets[key]
                ds = rec["dataset"]
                if (pin.get("dataset_sha256") != rec["dataset_sha256"]
                        or pin.get("workbook_id") != ds.get("workbook", {}).get("id", key)):
                    raise ValueError("Dataset digest mismatch")
                for axis in ("x", "y"):
                    idx = next((i for i, c in enumerate(ds["columns"]) if c["id"] == pin.get(axis+"_id")), None)
                    if idx is None:
                        raise ValueError("Saved column not found")
                    col = ds["columns"][idx]
                    values = [row[idx] if type(row[idx]) in (float, int) else None for row in ds["rows"]]
                    if (trace[axis+"Unit"] != (col["unit"] or "unit not set") or
                            trace[axis+"Quantity"] != col.get("quantity", "") or
                            trace[axis][:len(values)] != values or any(v is not None for v in trace[axis][len(values):]) or
                            trace["rows"] != list(range(1, len(trace["x"])+1))):
                        raise ValueError("Plotted column differs from the saved dataset")


def _kinetic_coordinates(kinetic, kind):
    """Read the report coordinates used by kineticTraces, without invoking a solver."""
    try:
        report = kinetic["report"]
        refs = kinetic["inputs"]
        ids = kinetic["run_ids"]
        _text(kinetic.get("id", ""))
        if (report["kinetic_model"] != kind or not isinstance(refs, dict) or not refs
                or not isinstance(ids, list) or set(ids) != set(refs) or len(ids) != len(refs)
                or any(not isinstance(v, dict) for v in refs.values())):
            raise ValueError("Kinetic selection does not match the frozen report")
        sample, = report["samples"]
        if not sample["fit_available"]:
            raise ValueError("No frozen regression available")
        fit = sample["fitted_curve"]
        expected = {
            "observations": ([1000/(r["temperature_c"]+273.15) for r in sample["observations"]],
                             [math.log(r["tau_s"]) for r in sample["observations"]]),
            "regression": (fit["x_1000_per_k"], fit["ln_tau"]),
        }
        if sample.get("temperature_means"):
            expected["means"] = ([1000/(r["temperature_c"]+273.15) for r in sample["temperature_means"]],
                                 [r["mean_ln_tau"] for r in sample["temperature_means"]])
        return expected
    except (KeyError, TypeError, ArithmeticError) as exc:
        raise ValueError("Missing or invalid frozen kinetic report") from exc


def _outside(values, axis):
    """Mark finite display coordinates beyond the manual limits. The axis itself is unchanged."""
    if axis["rangeMode"] != "manual":
        return np.zeros(len(values), dtype=bool)
    lo, hi = _number(axis["min"]), _number(axis["max"])
    edge = 1e-9 * max(abs(lo), abs(hi))  # unit conversion can move a boundary point by rounding
    if axis["scale"] == "log":
        edge = 0
        lo, hi = lo * (1 - 1e-9), hi * (1 + 1e-9)
    return (values < lo - edge) | (values > hi + edge)


def _names(items, limit=4):
    items = list(dict.fromkeys(i[:80] for i in items))
    more = len(items) - limit
    return ", ".join(items[:limit]) + (f" and {more} more" if more > 0 else "")


def _unsaved(snap, trace):
    """True when a curve has no saved record that verify_sources could compare with."""
    pin = trace["pin"]
    if snap["kind"] in mechanical_panel.KINDS:
        return True
    if snap.get("kinetics"):
        return not snap["kinetics"].get("id")
    if trace["role"] == "rheology":
        return not pin.get("rheology_id")
    if snap["kind"] in THERMAL:
        return not pin.get("analysis_id")
    return not (pin.get("run_id") or pin.get("dataset_id"))


def record_sources(store, design, manifest):
    """State for each curve whether it equals its saved record. Coordinates and artwork are not changed.

    verification: matches_library, not_saved, differs or not_found. Only a completed comparison gives a match.
    """
    caches = ({}, {}, {}, {})
    for panel, entry in zip(design["panels"], manifest["panels"]):
        if panel["kind"] != "snapshot":
            continue
        snap, differs, missing, later = panel["snapshot"], [], [], {}
        generic = snap["kind"] == "plot"
        for trace, source in zip(snap["traces"], entry["sources"], strict=True):
            source["coordinates_sha256"] = hashlib.sha256(nd.canonical(
                {k: trace[k] for k in ("x", "y", "rows", "xUnit", "yUnit", *(("categories", "errors") if generic else ())) if k in trace}
                ).encode()).hexdigest()
            name = str(trace["pin"].get("title") or trace["label"])
            try:
                verify_sources(store, {"panels": [{"kind": "snapshot", "snapshot": {**snap, "traces": [trace]}}]}, caches)
                source["verification"] = "not_saved" if _unsaved(snap, trace) else "matches_library"
                if generic and trace["pin"].get("dataset_id"):
                    from .generic_panel import newer_version
                    if (at := newer_version(store, trace["pin"])):
                        source["newer_version"] = later[name] = at
            except KeyError:
                source["verification"] = "not_found"
                missing.append(name)
            except (ValueError, TypeError, AttributeError, IndexError, OSError) as exc:
                source.update(verification="differs", verification_detail=str(exc)[:200])
                differs.append(name)
        if differs:
            entry["disclosures"].append("Does not match its saved source: " + _names(differs) + ". Send the plot again.")
        if missing:
            entry["disclosures"].append("Saved source not found in this library: " + _names(missing)
                                        + ". Coordinates cannot be verified.")
        if later:
            entry["disclosures"].append("A later version of the sheet is in the library: " + _names([f"{n} ({at[:10]})" for n, at in later.items()])
                                        + ". This plot shows the earlier one.")
    return manifest


def prepare_snapshot(snap, index, remaining):
    if isinstance(snap, dict) and snap.get("kind") == "plot":
        from .generic_panel import prepare
        return prepare(snap, index, remaining)
    if not isinstance(snap, dict) or snap.get("kind") not in ("workbook", "relaxation", "Arrhenius", "VFT", *THERMAL, *mechanical_panel.KINDS):
        raise ValueError("Missing plot snapshot")
    axes, traces = snap.get("axes"), snap.get("traces")
    if not isinstance(axes, dict) or set(axes) not in ({"x","y1"}, {"x","y1","y2"}):
        raise ValueError("A panel requires X and left Y axes, with optional right Y")
    for axis in axes.values():
        _check_axis(axis)
    if not isinstance(traces, list) or not 1 <= len(traces) <= 80:
        raise ValueError("Choose 1–80 traces")
    thermal = snap["kind"] in THERMAL
    kinetic = snap.get("kinetics")
    if snap["kind"] in ("Arrhenius", "VFT"):
        expected = _kinetic_coordinates(kinetic, snap["kind"])
        roles = tuple(expected)
    elif kinetic is not None:
        raise ValueError("Unexpected kinetic report")
    elif snap["kind"] in mechanical_panel.KINDS:
        roles = mechanical_panel.ROLES[snap["kind"]]
        if snap["kind"] == "Statistics":
            mechanical_panel.check_statistics(snap)
    elif thermal:
        roles = ("signal","baseline","marker","reference")
    else:
        roles = ("raw", "rheology") if snap["kind"] == "workbook" else ("measured", "fit")
    sources, visible, notes = [], [], []
    clipped, unitless, unsaved, hidden_alone = [], [], [], []
    count = 0
    for trace in traces:
        if not isinstance(trace, dict) or trace.get("axis") not in ("y1", "y2") or trace["axis"] not in axes:
            raise ValueError("Choose an available Y axis")
        _text(trace.get("label"))
        _text(trace.get("xQuantity"))
        _text(trace.get("yQuantity"))
        if (trace.get("role") not in roles or not isinstance(trace.get("visible"), bool)
                or not re.fullmatch(r"#[a-fA-F0-9]{6}", str(trace.get("color")))
                or _text(trace.get("dash")) not in DASHES or _text(trace.get("marker")) not in MARKERS
                or not .1 <= _number(trace.get("width")) <= 8
                or not 1 <= _number(trace.get("size")) <= 20 or not isinstance(trace.get("pin"), dict)):
            raise ValueError("Invalid curve styling or source reference")
        if (trace["role"] == "rheology") != ("rheology_id" in trace["pin"]):
            raise ValueError("Rheology curves require a matching source pin")
        if trace["role"] == "rheology" and trace["pin"]["rheology_id"] is None:
            from .rheology_snapshot import QUICK_NOTE
            notes.append(f"{trace['label']} · {QUICK_NOTE}")
        for key in ("run_id", "dataset_id", "revision_id", "comparison_id", "analysis_id", "rheology_id"):
            if trace["pin"].get(key) is not None:
                _text(trace["pin"][key])
        if trace["pin"].get("run_id") and snap["kind"] != "relaxation":
            raise ValueError("A fit revision must be attached to a relaxation curve")
        if not all(isinstance(trace.get(k), list) for k in ("x", "y", "rows")):
            raise ValueError("Missing coordinates or row references")
        count += len(trace["x"])
        if count > remaining:
            raise ValueError("Composition exceeds 100,000 coordinates. Use fewer sources or panels.")
        constructed = kinetic or (thermal and trace["role"] != "signal") or trace["role"] in ("group", "specimen") \
            or snap["kind"] == "Mechanical" and trace["role"] == "fit"
        if (not trace["x"] or len(trace["x"]) != len(trace["y"])
                or len(trace["rows"]) != len(trace["x"]) and (not constructed or trace["rows"])):
            raise ValueError("Coordinate and source row counts disagree")
        if any(type(r) is not int or r < 1 for r in trace["rows"]):
            raise ValueError("Expected positive workbook row numbers")
        if snap["kind"] in mechanical_panel.KINDS:
            mechanical_panel.check_trace(snap, trace)
        # A drawing offset separates stacked spectra. The stored coordinates stay those of the saved result.
        offset = _number(trace.get("offset", 0))
        if offset and snap["kind"] != "FTIR":
            raise ValueError("Vertical offsets are for FTIR spectra")
        x = _values(trace["x"], trace.get("xUnit"), axes["x"])
        y = _values(trace["y"], trace.get("yUnit"), axes[trace["axis"]], offset)
        if kinetic:
            pair = expected.get(trace.get("role"))
            if (trace["xUnit"] != "K⁻¹" or trace["yUnit"] != "1" or not pair
                    or (trace["pin"].get("comparison_id") or "") != kinetic.get("id", "")
                    or not _same(trace["x"], pair[0]) or not _same(trace["y"], pair[1])):
                raise ValueError("Kinetic coordinates must match the frozen report")
        sources.append({**trace["pin"], "role":trace["role"], "label":trace["label"],
                        "quantity":trace["yQuantity"], "unit":trace["yUnit"], "visible":trace["visible"],
                        **({"display_offset": offset} if offset else {})})
        if not trace["visible"]:
            continue
        if trace["marker"] == trace["dash"] == "none":
            raise ValueError("Show a line, markers or both on each visible curve")
        if trace.get("fill", "filled") not in ("open", "filled"):
            raise ValueError("Choose open or filled markers")
        every = trace.get("markEvery")
        if every is not None:
            if type(every) is not int or not 1 <= every <= 10_000:
                raise ValueError("Show a marker at every 1st to 10,000th point")
            if trace["dash"] == "none":
                raise ValueError("Marker spacing needs a line, so that every point stays drawn")
            if every > 1 and trace["marker"] != "none":
                lonely = len(lonely_points(x, y))
                notes.append(f"{trace['label']} · Markers at 1 in {every} points. The line passes through all points"
                             + (f" except {lonely} between gaps, which keep{'s' if lonely == 1 else ''} a marker." if lonely else "."))
        alone = len(lonely_points(x, y)) if trace["marker"] == "none" and len(x) > 1 else 0
        if alone:
            hidden_alone.append(f"{trace['label'][:80]} · {alone} measured point(s) between gaps are not visible, because a line needs two points. "
                         "Show markers to see them.")
        gaps = int((~(np.isfinite(x) & np.isfinite(y))).sum())
        if gaps == len(x):
            raise ValueError(f"{trace['label']} has no plottable values on these scales")
        if gaps:
            notes.append(f"{trace['label']} · {gaps} gap(s) on the displayed axes. Source data retained.")
        shown = np.isfinite(x) & np.isfinite(y)
        outside = int((shown & (_outside(x, axes["x"]) | _outside(y, axes[trace["axis"]]))).sum())
        if outside:
            clipped.append((trace["label"], outside, int(shown.sum())))
        for side, unit in (("X", trace["xUnit"]), ("Y", trace["yUnit"])):
            if unit in ("", "unit not set"):
                unitless.append(f"{trace['label']} ({side})")
        if _unsaved(snap, trace):
            unsaved.append(str(trace["pin"].get("title") or trace["label"]))
        visible.append((trace, x, y))
    if not visible:
        raise ValueError("Select at least one visible trace")
    disclosures = [f"{label[:80]} · {n} of {total} point(s) outside the axis limits, not drawn. Source data retained."
                   for label, n, total in clipped[:4]]
    if len(clipped) > 4:
        disclosures.append(f"{len(clipped)-4} more curve(s) · {sum(n for _, n, _ in clipped[4:])} point(s) "
                           "outside the axis limits, not drawn. Source data retained.")
    earlier = [t["label"] for t, _, _ in visible if t["pin"].get("source") == "dma_protocols" and t["pin"].get("kind") == "hold"
               and t["pin"].get("protocol_version") == "vitrifit-dma-protocols-1"]
    if earlier:
        disclosures.append("Outdated: " + _names(earlier) + " came from an earlier preview, whose hold could miss a row at its end. "
                           "The figure is unchanged. Send the hold again to use the corrected rule.")
    disclosures += hidden_alone[:4]
    if len(hidden_alone) > 4:
        disclosures.append(f"{len(hidden_alone) - 4} more curve(s) have measured points between gaps that a line cannot show.")
    if unitless:
        disclosures.append("Unit not set: " + _names(unitless) + ". Set it in the source workbook.")
    if unsaved:
        disclosures.append(mechanical_panel.NOT_SAVED + _names(unsaved) + ". Save that project file (.vdma)."
                           if snap["kind"] in mechanical_panel.KINDS else
                           "Source not saved in the Research Library: " + _names(unsaved)
                           + ". Coordinates cannot be verified.")
    if kinetic and unqualified_runs(kinetic["report"]):
        disclosures.append(NOTE)
    run_ids = {pin["run_id"] for pin in sources if pin.get("run_id")}
    if kinetic:
        run_ids.update(key for key, source in kinetic["inputs"].items() if source.get("revision_id"))
    provenance = {"panel":chr(97+index), "kind":"snapshot", "plot":snap["kind"], "sources":sources,
                  "run_ids":sorted(run_ids), "session_ids":[], "limitations":notes, "disclosures":disclosures,
                  "comparison_id":kinetic.get("id") if kinetic else None,
                  "snapshot_sha256":hashlib.sha256(nd.canonical(snap).encode()).hexdigest()}
    if snap["kind"] in mechanical_panel.KINDS:
        for trace, source in zip(traces, sources):
            source.update({k: trace[k] for k in ("stats",) if k in trace})
        provenance["caption_notes"] = mechanical_panel.caption_notes(snap, _factor) if snap["kind"] == "Statistics" else []
    if thermal:
        from .material_publication import WORKSPACE_SOURCE_PREFIX
        provenance["measurement_analysis_ids"] = sorted({
            WORKSPACE_SOURCE_PREFIX + p["analysis_id"] for p in sources if p.get("analysis_id")})
    return visible, provenance, count


def apply_axis(ax, which, settings):
    """Apply display coordinates in the same units as Workbook Axis Properties."""
    unit = settings["unit"]
    title = settings["title"] + (f" ({unit})" if unit and unit not in ("1", "unit not set") else "")
    axis = getattr(ax, which + "axis")
    # Keep user text literal. Matplotlib's generated log tick labels need mathtext.
    getattr(ax, "set_"+which+"label")(title, parse_math=False)
    getattr(ax, "set_"+which+"scale")(settings["scale"])
    get_limits = getattr(ax, "get_"+which+"lim")
    if settings["rangeMode"] == "manual":
        getattr(ax, "set_"+which+"lim")(_number(settings["min"]), _number(settings["max"]))
    mechanical_panel.from_zero(ax, which, settings)
    if settings.get("reverse"):
        getattr(ax, "invert_"+which+"axis")()
    if settings.get("tickSpacing"):
        step = _number(settings["tickSpacing"])
        lo, hi = sorted(get_limits())
        if (hi-lo)/step > 250:
            raise ValueError("Use a larger tick spacing for publication (maximum 250 intervals)")
        ticks = np.arange(lo if settings["rangeMode"] == "manual" else math.ceil(lo/step)*step, hi+step/2, step)
        axis.set_major_locator(ticker.FixedLocator(ticks[ticks<=hi]))
        axis.set_major_formatter(ticker.FormatStrFormatter("%g"))
        axis.set_minor_locator(ticker.NullLocator())
