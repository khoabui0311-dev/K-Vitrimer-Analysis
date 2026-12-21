"""Workbook adapter for the TGA methods of the pinned Library tool TGA-CORE-01.

Recovered from archived TH-02 (246185fb). This module maps one-based workbook rows, declared settings and
units to the engine and lays out series and metrics. All numerical methods live in the Library file.
"""
from fractions import Fraction

from .vendor import kpa_tga as core

LABELS = {"mass": "Mass & thresholds", "steps": "Mass-loss steps", "dtg": "Calculated DTG",
          "maxdtg": "DTG tangent", "tangent": "Two-line onset", "supplied": "Supplied DTG"}
STATUS = {"observed_row": "on row", "at_or_below_at_start": "already at or below the threshold at the start",
          "not_reached": "not reached", "ambiguous": "ambiguous, several crossings or a rebound",
          "masked_bracket": "not verified, the bracket spans excluded rows"}
COMMON = {"columns", "method", "first", "last", "direction", "gas", "mass", "reference_row", "normalize"}
EXTRAS = {"mass": {"picked_row", "thresholds", "residue_at_c", "excluded_rows"}, "steps": {"windows", "excluded_rows"},
          "dtg": {"picked_row", "derivative", "tolerance"}, "maxdtg": {"a", "b", "picked_row", "tolerance"},
          "tangent": {"a", "b"}, "supplied": {"picked_row", "derivative", "tolerance"}}

# A calculated extremum that stands this far above its neighbourhood is flagged, never altered.
NOISE_SPAN_C, NOISE_RATIO = 2, Fraction(115, 100)


def _checked(result):
    if not result["valid"]:
        raise ValueError(result["reason"])
    return result


def _construction(result):
    """Exact values as text. The derivative vector is already stored as a series."""
    return core.to_jsonable({k: v for k, v in result.items() if k != "derivatives"})


def _reference(out, y, unit):
    from .numeric_thermal import _positive
    cfg, rows = out["config"], out["rows"]
    refrow = cfg.get("reference_row")
    if refrow is not None:
        if unit != "mg" or "mass" in cfg or type(refrow) is not int or refrow not in rows:
            raise ValueError("A reference row must be an absolute mass in this selection. Never rebase percentages.")
        ref = y[rows.index(refrow)]
        if ref <= 0:
            raise ValueError("Choose a positive reference mass")
        evidence = {"workbook_row": refrow, "converted": float(ref), "to": "mg"}
    elif "mass" in cfg:
        evidence = _positive(cfg["mass"], "Sample mass")
        ref = Fraction(str(evidence["value"])) * Fraction(str(evidence["factor"]))
    elif unit == "%" or cfg["method"] in ("mass", "steps") or cfg.get("normalize"):
        raise ValueError("Declare the mass defining 100%. Relative mass is never renormalized.")
    else:
        return None
    out["conditions"]["reference_mass"] = evidence
    return ref


def _local(pair, rows):
    if not isinstance(pair, list) or len(pair) != 2 or any(type(i) is not int for i in pair):
        raise ValueError("Select both window boundaries")
    if any(r not in rows for r in pair):
        raise ValueError("Window boundaries must be used rows inside the selection")
    return [rows.index(r) for r in pair]


def _signal(line, name, t, y, unit, rows):
    """One curve per run of adjacent rows, so a plot never bridges excluded observations."""
    start = 0
    for i in range(1, len(rows) + 1):
        if i == len(rows) or rows[i] != rows[i - 1] + 1:
            line(name, t[start:i], y[start:i], unit, source=rows[start:i])
            start = i


def _mass(out, t, y, unit, gas, common, line, metric):
    cfg, rows = out["config"], out["rows"]
    basis = _checked(core.tga_mass_basis(y, mass_unit=common["mass_unit"], reference_mass_mg=common["reference_mass_mg"]))
    mg, pct = basis["mass_mg"], basis["mass_percent"]
    picked = cfg.get("picked_row")
    if picked is not None:
        if type(picked) is not int or picked not in rows:
            raise ValueError("Click an observation inside the selected window")
        i = rows.index(picked)
        metric("Remaining", pct[i], "%")
        metric("At temperature", t[i], "°C")
        metric("Mass at point", mg[i], "mg")
        line("Selected point", [t[i]], [y[i]], unit, "marker", [picked])
    metric("Residual mass", pct[-1], "%")
    metric("Final temperature", t[-1], "°C")
    metric("Final mass", mg[-1], "mg")
    metric("Total loss", basis["loss_percent"][-1], "%")
    metric("Total mass loss", basis["loss_mg"][-1], "mg")
    line("Residue", [t[-1]], [y[-1]], unit, "marker", [rows[-1]])
    scale = 1 if unit == "%" else basis["reference_mass_mg"] / 100
    out["thresholds"], out["residues"] = [], []
    if cfg.get("thresholds"):
        found = _checked(core.tga_thresholds(t, y, gas, loss_percents=cfg["thresholds"], rows=rows, **common))
        for event in found["events"]:
            title = f"T{float(event['loss_percent']):g}%"
            status = STATUS.get(event["status"], event["status"])
            record = {"loss_percent": float(event["loss_percent"]), "target": float(event["target_percent"] * scale),
                      "unit": unit, "status": event["status"]}
            if "bracket_rows" in event:
                record["bracket"] = list(event["bracket_rows"])
            if "temperature_c" in event:
                record["temperature_c"] = float(event["temperature_c"])
                metric(f"{title} · {status}", event["temperature_c"], "°C")
                line(title, [event["temperature_c"]], [event["target_percent"] * scale], unit, "marker",
                     [event["row"]] if "row" in event else [])
            else:
                out["warnings"].append(f"{title} · {status}")
            out["thresholds"].append(record)
    for at in cfg.get("residue_at_c", []):
        r = core.tga_residue_at(t, y, gas, at_temperature_c=at, rows=rows, **common)
        title = f"Residue at {at:g} °C"
        if not r["valid"]:
            out["warnings"].append(f"{title} · {r['reason']}")
            out["residues"].append({"temperature_c": at, "status": r["code"]})
            continue
        status = STATUS.get(r["status"], r["status"])
        metric(f"{title} · {status}", r["residue_percent"], "%")
        line(title, [at], [r["residue_percent"] * scale], unit, "marker", [r["row"]] if "row" in r else [])
        out["residues"].append({"temperature_c": at, "status": r["status"], "residue_percent": float(r["residue_percent"]),
                                "residue_mg": float(r["residue_mg"])})
    out["definition"] = ("Mass remaining is relative to the declared 100%. Residual mass is the last selected observation "
                         "under the stated atmosphere. Tx is x% loss, linearly interpolated in temperature only "
                         "for an unambiguous crossing between adjacent rows (CL-04).")


def _steps(out, t, y, unit, gas, common, line, metric):
    rows = out["rows"]
    wins = [_local(w, rows) for w in out["config"].get("windows", [[rows[0], rows[-1]]])]
    result = _checked(core.tga_mass_loss_steps(t, y, gas, windows=wins, **common))
    out["construction"] = _construction(result)
    for i, step in enumerate(result["steps"], 1):
        a, b = step["rows"]
        label = f"Step {i}"
        metric(label + " loss", step["loss_mg"], "mg")
        metric(label + " / reference", step["loss_percent_of_reference"], "%")
        if unit == "%":
            metric(label + " change", y[a] - y[b], "pp")
        line(label, [t[a], t[b]], [y[a], y[b]], unit, "marker", [rows[a], rows[b]])
    metric("Sum / reference", result["summary"]["sum_of_window_losses_percent"], "%")
    metric("Total to last step / reference", result["summary"]["total_loss_to_last_window_end_percent"], "%")
    out["warnings"].extend(result["warnings"])
    out["definition"] = ("Observed start minus end in each ordered interval. A negative loss is a gain. "
                         "Percentages use the declared mass. pp denotes a difference in percentage points.")


def _derivative(out, t, y, vals, unit, gas, common, line, metric):
    cfg, rows = out["config"], out["rows"]
    method, mode, tol = cfg["method"], cfg.get("derivative"), cfg.get("tolerance")
    if method != "tangent" and (type(tol) not in (int, float) or not 0 <= tol < 1):
        raise ValueError("Set the peak tie tolerance between 0 inclusive and 1 exclusive")
    percent_ref = common["reference_mass_mg"] if common["mass_unit"] == "percent" else None
    common = dict(temperature_unit="C", mass_unit=common["mass_unit"], percent_reference_mg=percent_ref)
    whole = (0, len(t) - 1)
    out["conditions"].update(smoothing="none", tie_relative_tolerance=tol)
    if method == "supplied":
        if mode not in ("signed", "loss_positive"):
            raise ValueError("Declare whether supplied DTG is signed dm/dx or positive loss")
        rate_unit = out["conversions"]["dtg"]["to"]
        if not rate_unit.startswith(unit + "/"):
            raise ValueError("Supplied DTG must use the same mass basis as the chosen mass column")
        result = core.tga_dtg_supplied(t, vals["dtg"], gas, window_rows=whole, temperature_unit="C", dtg_unit=rate_unit,
                                       sign=mode, tie_relative_tolerance=tol)
        out["conditions"].update(smoothing="unknown upstream", source="supplied", sign=mode)
        name = "Supplied DTG · " + ("signed" if mode == "signed" else "loss positive")
    elif method == "dtg":
        out["conditions"].update(source="calculated", axis=mode)
        if mode == "time":
            if "time" not in vals:
                raise ValueError("Time-based DTG requires an elapsed time column")
            result = core.tga_dtg_time(vals["time"], t, y, gas, window_rows=whole, tie_relative_tolerance=tol, **common)
            name, rate_unit = "Calculated dm/dt", unit + "/s"
        elif mode == "temperature":
            result = core.tga_dtg_three_point(t, y, gas, window_rows=whole, tie_relative_tolerance=tol, **common)
            name, rate_unit = "Calculated dm/dT", unit + "/°C"
        else:
            raise ValueError("Choose a derivative axis")
    else:
        a, b = _local(cfg.get("a"), rows), _local(cfg.get("b"), rows)
        name, rate_unit = "Calculated dm/dT", unit + "/°C"
        if method == "tangent":
            result = core.tga_onset_two_window(t, y, gas, baseline_rows=a, loss_rows=b,
                                               onset_bounds=core.DEFAULT_POLICY_FOR_NEW_ANALYSES, **common)
        else:
            result = core.tga_onset_at_max_dtg(t, y, gas, baseline_rows=a, dtg_window_rows=b, tie_relative_tolerance=tol,
                                               onset_bounds=core.DEFAULT_MAXDTG_POLICY, **common)
    _checked(result)
    if method in ("tangent", "maxdtg"):
        onset, base = result["onset_temperature_c"], result["baseline_fit"]

        def fitted(title, slope, intercept, xs):
            line(title, xs, [slope * x + intercept for x in xs], unit, "baseline")

        fitted("Baseline fit", base["slope"], base["intercept"], [min(t[a[0]], onset), max(t[a[1]], onset)])
        if method == "tangent":
            loss = result["loss_fit"]
            fitted("Loss fit", loss["slope"], loss["intercept"], [min(t[b[0]], onset), max(t[b[1]], onset)])
        else:
            fitted("Tangent at DTG peak", result["dtg_at_peak"], result["tangent_intercept"],
                   [onset, result["peak_temperature_c"]])
        line("Extrapolated onset", [onset], [base["slope"] * onset + base["intercept"]], unit, "marker")
        metric("Extrapolated onset", onset, "°C")
    out["construction"] = _construction(result)
    if "derivatives" in result:
        p = result["peak_row"]
        if cfg.get("picked_row", rows[p]) != rows[p]:
            raise ValueError(f"Maximum loss rate occurs at row {rows[p]}. Check the selected point.")
        coords = [i for i, _ in result["derivatives"]]
        # Supplied values stay on their recorded sign. Calculated ones are signed derivatives.
        shown = dict(zip(coords, vals["dtg"])) if method == "supplied" else dict(result["derivatives"])
        line(name, [t[i] for i in coords], [shown[i] for i in coords], rate_unit, source=[rows[i] for i in coords])
        line("DTG peak", [t[p]], [shown[p]], rate_unit, "marker", [rows[p]])
        line("Mass at peak", [t[p]], [y[p]], unit, "marker", [rows[p]])
        out["peak_row"] = rows[p]
        if method != "supplied":
            near = sorted(-shown[i] for i in coords if abs(t[i] - t[p]) <= NOISE_SPAN_C)
            typical = near[len(near) // 2]
            if len(near) >= 7 and -shown[p] > NOISE_RATIO * typical:
                out["warnings"].append(
                    f"Noise likely sets this peak: its rate is {float(-shown[p]):.3g} {rate_unit}, but the median within "
                    f"±{NOISE_SPAN_C} °C is {float(typical):.3g}. No smoothing is applied. Prefer the instrument DTG column "
                    "for closely spaced data.")
        metric("DTG peak", t[p], "°C")
        metric("Maximum loss rate", -result.get("dtg_min", result.get("dtg_at_peak")), rate_unit)
        if "time" in vals:
            metric("Elapsed time", vals["time"][p], "s")
    out["definition"] = {
        "dtg": "Signed three-point derivative on the selected axis, without smoothing. Unique interior minimum. "
               "The maximum loss rate is its positive magnitude.",
        "tangent": "Intersection of two fitted lines under the conservative CL-21 bounds policy.",
        "maxdtg": "Baseline intersection with the three-point dm/dT tangent at the unique fastest loss. Onset must "
                  "follow the baseline and precede the peak.",
        "supplied": "Supplied derivative shown with its recorded sign. Maximum loss rate is reported positive. No "
                    "derivative was recalculated."}[method]


def analyze_tga(out, vals, line, metric):
    cfg, rows = out["config"], out["rows"]
    t, y = vals["t"], vals["mass"]
    unit, method = out["conversions"]["mass"]["to"], cfg["method"]
    if set(cfg) - COMMON - EXTRAS[method]:
        raise ValueError("Unexpected settings for this TGA method")
    if cfg["direction"] != "heating":
        raise ValueError("Select one strictly increasing heating pass without holds or reversals")
    held = [r for r, a, b in zip(rows[1:], t, t[1:]) if a >= b]
    if held:
        remedy = ("Start after them, or list isolated ones under Excluded rows" if method in ("mass", "steps") else
                  "Select an interval without them")
        raise ValueError("Select one strictly increasing heating pass without holds or reversals. Temperature repeats or "
                         f"falls at {len(held)} row(s), first at workbook row {held[0]}. {remedy}.")
    if any(v < 0 for v in y):
        raise ValueError("Mass cannot be negative")
    if "time" in vals:
        clock = vals["time"]
        if clock[0] < 0 or any(a >= b for a, b in zip(clock, clock[1:])):
            raise ValueError("Elapsed time must be nonnegative and strictly increasing")
    if not isinstance(cfg.get("gas"), str) or not cfg["gas"].strip():
        raise ValueError("Declare one constant atmosphere for this selection")
    gas = [cfg["gas"].strip()] * len(t)
    ref = _reference(out, y, unit)
    if ref is not None and any(v > (100 if unit == "%" else ref) for v in y):
        out["warnings"].append("Mass exceeds the declared reference. No buoyancy correction or renormalization applied.")
    basis = "as supplied" if unit == "%" else "absolute"
    if cfg.get("normalize"):
        if unit != "mg" or method == "supplied":
            raise ValueError("Normalize an absolute mass column only. Supplied DTG keeps its recorded basis.")
        y = _checked(core.tga_mass_basis(y, mass_unit="mg", reference_mass_mg=ref))["mass_percent"]
        unit, basis = "%", "percent of the declared reference mass"
    out.update(label=LABELS[method], construction_index_origin=rows[0])
    out["conditions"].update(atmosphere=gas[0], basis=basis)
    _signal(line, "Mass remaining", t, y, unit, rows)
    common = dict(temperature_unit="C", mass_unit="percent" if unit == "%" else "mg", reference_mass_mg=ref)
    if method == "mass":
        _mass(out, t, y, unit, gas, common, line, metric)
    elif method == "steps":
        _steps(out, t, y, unit, gas, common, line, metric)
    else:
        _derivative(out, t, y, vals, unit, gas, common, line, metric)
    if ref is not None:
        metric("Reference", ref, "mg")
    if cfg.get("excluded_rows"):
        out["construction_index_origin"] = "position in rows"
        out["conditions"]["excluded_rows"] = cfg["excluded_rows"]
        out["warnings"].append(f"{len(cfg['excluded_rows'])} excluded row(s) were not used and are not bridged.")
    out["warnings"].append("Use one declared atmosphere. No chemical mechanism is assigned.")
