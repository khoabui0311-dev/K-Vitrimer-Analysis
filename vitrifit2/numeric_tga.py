"""Workbook adapter for the TGA methods of the pinned Library tool TGA-CORE-01.

Recovered from archived TH-02 (246185fb). This module maps one-based workbook rows, declared settings and
units to the engine and lays out series and metrics. All numerical methods live in the Library file.
"""
from fractions import Fraction

from .vendor import kpa_tga as core

LABELS = {"mass": "Mass & thresholds", "steps": "Mass-loss steps", "dtg": "Raw DTG",
          "maxdtg": "DTG tangent", "tangent": "Two-line onset", "supplied": "Supplied DTG"}
STATUS = {"observed_row": "on row", "at_or_below_at_start": "already at or below the threshold at the start",
          "not_reached": "not reached", "ambiguous": "ambiguous, several crossings or a rebound",
          "masked_bracket": "not verified, the bracket spans excluded rows"}
COMMON = {"columns", "method", "first", "last", "direction", "gas", "mass", "reference_row", "normalize"}
EXTRAS = {"mass": {"picked_row", "thresholds", "residue_at_c", "excluded_rows"}, "steps": {"windows", "excluded_rows"},
          "dtg": {"picked_row", "derivative", "tolerance", "smoothing", "excluded_rows"}, "maxdtg": {"a", "b", "picked_row", "tolerance", "onset_bounds"},
          "tangent": {"a", "b", "onset_bounds"}, "supplied": {"picked_row", "derivative", "tolerance"}}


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


def _smoothing(cfg):
    """The declared smoothing, or None. Smoothing is never applied unless it was requested."""
    spec = cfg.get("smoothing")
    if spec is None:
        if cfg.get("excluded_rows"):
            raise ValueError("The three-point derivative uses neighbouring rows. Select an interval without excluded rows, "
                             "or choose local quadratic smoothing, which treats each side separately.")
        return None
    if not isinstance(spec, dict) or set(spec) != {"method", "order", "window_c"} or spec["method"] != "local_quadratic":
        raise ValueError("Smoothing needs the local quadratic method, its order and a window in °C")
    return spec


def sensitivity_mark(out, check, what):
    """Marker and warning from a comparison of smoothing windows. Too few rows to compare is not called noise."""
    if not check["noise_sensitive"]:
        return ""
    windows = check["windows"]
    if sum(w["valid"] for w in windows) < 2 and all(w["valid"] or w.get("too_few_rows") for w in windows):
        out["warnings"].append(f"Smoothing sensitivity of this {what} not checked: rows are too far apart to compare windows.")
        return " · sensitivity not checked"
    out["warnings"].append(f"Noise-sensitive {what}, not a reliable value: " + "; ".join(check["reasons"]) + ".")
    return " · noise-sensitive"


def _flag(out, result, check, kind, unit):
    """Say why a peak is fragile. Returns the marker added to its metric names. No value is changed."""
    named = lambda peaks: ", ".join(f"{float(p['temperature_c']):.4g} °C ({float(p['rate']):.3g} {unit})" for p in peaks)
    mark = ""
    if kind == "smoothed":
        mark = sensitivity_mark(out, check, "peak")
    elif check["noise_sensitive"]:
        # An instrument column is already processed upstream, so a narrow real peak is as likely as noise.
        mark = "" if kind == "supplied" else " · noise-sensitive"
        text = (f"its rate is {float(check['peak_rate']):.3g} {unit}, but the median within ±{check['span_c']} °C is "
                f"{float(check['median_rate']):.3g}.")
        out["warnings"].append("Very sharp peak or noise in the supplied column: " + text if kind == "supplied" else
                               "Noise likely sets this peak, not a reliable value: " + text +
                               " Nothing was smoothed. Compare with local quadratic smoothing or the instrument DTG column.")
    others = result.get("competing_peaks", check.get("competing_peaks"))
    if others:
        out["warnings"].append(f"Other loss peaks are within 15% of this rate: {named(others)}. The choice of the fastest "
                               "one is fragile. Analyze separate intervals to report each.")
        mark = mark or " · near-tied"
    return mark


def _derivative(out, t, y, vals, unit, gas, common, line, metric):
    cfg, rows = out["config"], out["rows"]
    method, mode, tol = cfg["method"], cfg.get("derivative"), cfg.get("tolerance")
    if method != "tangent" and (type(tol) not in (int, float) or not 0 <= tol < 1):
        raise ValueError("Set the peak tie tolerance between 0 inclusive and 1 exclusive")
    percent_ref = common["reference_mass_mg"] if common["mass_unit"] == "percent" else None
    common = dict(temperature_unit="C", mass_unit=common["mass_unit"], percent_reference_mg=percent_ref)
    whole = (0, len(t) - 1)
    out["conditions"].update(smoothing="none", tie_relative_tolerance=tol)
    kind, check = "raw", None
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
        kind = "supplied"
    elif method == "dtg":
        out["conditions"].update(source="calculated", axis=mode)
        if mode not in ("time", "temperature"):
            raise ValueError("Choose a derivative axis")
        by_time, spec = mode == "time", _smoothing(cfg)
        if by_time and "time" not in vals:
            raise ValueError("Time-based DTG requires an elapsed time column")
        symbol, rate_unit = ("dm/dt", unit + "/s") if by_time else ("dm/dT", unit + "/°C")
        options = dict(window_rows=whole, tie_relative_tolerance=tol, **common)
        if spec:
            result = core.tga_dtg_local_quadratic(t, y, gas, axis=mode, time_s=vals["time"] if by_time else None, rows=rows,
                                                  window_c=spec["window_c"], polynomial_order=spec["order"], **options)
            kind, check = "smoothed", _checked(result)["sensitivity"]
            text = f"{float(spec['window_c']):g} °C"
            name = f"Smoothed {symbol} · local quadratic {text}"
            out["label"] = f"Smoothed DTG · {text} window"
            out["conditions"]["smoothing"] = core.to_jsonable(result["smoothing"])
            out["conditions"]["rms_mass_residual"] = {"value": result["rms_mass_residual"], "unit": unit}
            out["sensitivity"] = {
                "limits": core.to_jsonable(check["limits"]), "noise_sensitive": check["noise_sensitive"], "reasons": check["reasons"],
                "windows": [{"window_c": float(w["window_c"]), "status": "peak found", "DTG peak (°C)": float(w["peak_temperature_c"]),
                             f"Maximum loss rate ({rate_unit})": float(w["maximum_loss_rate"])} if w["valid"] else
                            {"window_c": float(w["window_c"]), "status": w["reason"]} for w in check["windows"]]}
            if result.get("repeated_time_rows"):
                out["conditions"]["repeated_time_rows"] = result["repeated_time_rows"]
                out["warnings"].append(f"{result['repeated_time_rows']} row(s) repeat the recorded time of the row before. The clock "
                                       "resolution limits dm/dt. All were used as recorded.")
        elif by_time:
            result, name = core.tga_dtg_time(vals["time"], t, y, gas, **options), "Raw dm/dt · three-point"
        else:
            result, name = core.tga_dtg_three_point(t, y, gas, **options), "Raw dm/dT · three-point"
    else:
        a, b = _local(cfg.get("a"), rows), _local(cfg.get("b"), rows)
        name, rate_unit = "Raw dm/dT · three-point", unit + "/°C"
        if method == "tangent":
            result = core.tga_onset_two_window(t, y, gas, baseline_rows=a, loss_rows=b,
                                               onset_bounds=cfg.get("onset_bounds", core.DEFAULT_POLICY_FOR_NEW_ANALYSES), **common)
        else:
            result = core.tga_onset_at_max_dtg(t, y, gas, baseline_rows=a, dtg_window_rows=b, tie_relative_tolerance=tol,
                                               onset_bounds=cfg.get("onset_bounds", core.DEFAULT_MAXDTG_POLICY), **common)
    _checked(result)
    mark = ""
    if "derivatives" in result:
        mark = _flag(out, result, check or core.tga_dtg_neighbourhood_check(t, result["derivatives"], result["peak_row"]),
                     kind, rate_unit)
        out["conditions"]["peak_status"] = mark.removeprefix(" · ") or "no flag raised"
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
        metric("Extrapolated onset" + mark, onset, "°C")
    out["construction"] = _construction(result)
    if "derivatives" in result:
        p = result["peak_row"]
        if cfg.get("picked_row", rows[p]) != rows[p]:
            raise ValueError(f"Maximum loss rate occurs at row {rows[p]}. Check the selected point.")
        coords = [i for i, _ in result["derivatives"]]
        # Supplied values stay on their recorded sign. Calculated ones are signed derivatives.
        shown = dict(zip(coords, vals["dtg"])) if method == "supplied" else dict(result["derivatives"])
        _signal(line, name, [t[i] for i in coords], [shown[i] for i in coords], rate_unit, [rows[i] for i in coords])
        line("DTG peak", [t[p]], [shown[p]], rate_unit, "marker", [rows[p]])
        line("Mass at peak", [t[p]], [y[p]], unit, "marker", [rows[p]])
        out["peak_row"] = rows[p]
        source = " · instrument" if kind == "supplied" else " · " + kind
        metric("DTG peak" + source + mark, t[p], "°C")
        metric("Maximum loss rate" + source + mark, -result.get("dtg_min", result.get("dtg_at_peak")), rate_unit)
        if "time" in vals:
            metric("Elapsed time", vals["time"][p], "s")
    out["definition"] = {
        "dtg": "Signed three-point derivative on the selected axis, without smoothing. Unique interior minimum. "
               "The maximum loss rate is its positive magnitude.",
        "tangent": "Intersection of two fitted lines under the conservative CL-21 bounds policy.",
        "maxdtg": "Baseline intersection with the three-point dm/dT tangent at the unique fastest loss. Onset must "
                  "follow the baseline and precede the peak.",
        "smoothed": "Signed slope of an unweighted local quadratic on the recorded coordinates. The window is the full "
                    "width in temperature and never crosses excluded rows. Rows without a complete window have no "
                    "estimate. Unique interior minimum at an observed row. The mass curve stays as recorded.",
        "supplied": "Supplied derivative shown with its recorded sign. Maximum loss rate is reported positive. No "
                    "derivative was recalculated."}["smoothed" if kind == "smoothed" else method]
    # Sent only for the older interval of the TGA viewer. Without it the result is the one of every earlier version.
    if cfg.get("onset_bounds") in (core.LEGACY_TWO_WINDOW_BOUNDS, "baseline_start_before_peak"):
        out["conditions"]["onset_bounds"] = cfg["onset_bounds"]
        out["definition"] = ("Intersection of two fitted lines" if method == "tangent" else
                             "Baseline intersection with the three-point dm/dT tangent at the unique fastest loss") + \
            ". Legacy rule: the onset may lie anywhere from the start of the baseline interval."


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
        remedy = ("Start after them, or list isolated ones under Excluded rows" if method in ("mass", "steps") or cfg.get("smoothing") else
                  "Select an interval without them")
        raise ValueError("Select one strictly increasing heating pass without holds or reversals. Temperature repeats or "
                         f"falls at {len(held)} row(s), first at workbook row {held[0]}. {remedy}.")
    if any(v < 0 for v in y):
        raise ValueError("Mass cannot be negative")
    if "time" in vals:
        clock = vals["time"]
        smoothed = method == "dtg" and cfg.get("smoothing")
        held = [r for r, a, b in zip(rows[1:], clock, clock[1:]) if (a > b if smoothed else a >= b)]
        if clock[0] < 0 or held:
            raise ValueError("Elapsed time must be nonnegative and " + ("must not fall" if smoothed else "strictly increasing") +
                             (f". It does not advance at {len(held)} row(s), first at workbook row {held[0]}" if held else ""))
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
