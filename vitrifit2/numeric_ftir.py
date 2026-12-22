"""Map workbook spectra to the pinned Library tool FTIR-CORE-01.

Rows are one-based workbook observations in file order. The user gives every limit in cm⁻¹; the result records
the observed rows it selected. The workbook values are never changed.
"""
from __future__ import annotations

from fractions import Fraction

from . import numeric_dataset as nd, numeric_thermal as nt
from .vendor import kpa_ftir as core

SIGNALS = {"Absorbance": "absorbance", "Transmittance": "transmittance_percent", "Arbitrary intensity": "arbitrary"}
TITLES = {"absorbance": "Absorbance", "transmittance_percent": "Transmittance", "arbitrary": "Intensity"}
UNITS = {"absorbance": "AU", "transmittance_percent": "%", "arbitrary": "a.u."}


def _mapping(ds, columns):
    if set(columns) != {"wave", "signal"} or len(set(columns.values())) != 2:
        raise ValueError("Map one wavenumber column and one signal column")
    index = {c["id"]: i for i, c in enumerate(ds["columns"])}
    if any(cid not in index for cid in columns.values()):
        raise ValueError("Select workbook columns for wavenumber and signal")
    wave, signal = (ds["columns"][index[columns[k]]] for k in ("wave", "signal"))
    declared = signal.get("quantity", "").casefold()
    quantity = next((q for q in SIGNALS if q.casefold() == declared), None)
    if quantity is None:
        raise ValueError("Declare the recorded signal as Absorbance, Transmittance or Arbitrary intensity")
    rules = {"wave": nd.scientific_column(wave, "Wavenumber"), "signal": nd.scientific_column(signal, quantity)}
    return rules, {k: index[columns[k]] for k in rules}, SIGNALS[quantity]


def _exact(value, rule, row):
    """The stored decimal, scaled exactly."""
    nt._value(value, rule, row)
    return Fraction(str(value)) * Fraction(str(rule["factor"]))


def _convert(values, kind, convert):
    if not convert or convert == kind:
        if convert:
            raise ValueError("The signal is already recorded as " + TITLES[kind].lower() + ". Choose As recorded.")
        return values, kind, {"formula": "none", "above_full_scale": 0}
    try:
        r = core.ftir_convert_signal(values, from_type=kind, to_type=convert)
    except core.FtirBandError as exc:
        raise ValueError(f"The signal cannot be converted: {exc}.") from exc
    return r["signal"], convert, {"formula": r["formula"], "above_full_scale": r["above_full_scale"]}


def trace(dataset, columns, convert=None):
    """The recorded or explicitly converted spectrum for plotting. Missing cells stay gaps."""
    ds = nd.check_dataset(dataset)
    rules, idx, kind = _mapping(ds, columns)
    x, y, missing = [], [], []
    for r, row in enumerate(ds["rows"], 1):
        pair = []
        for key in ("wave", "signal"):
            try:
                pair.append(_exact(row[idx[key]], rules[key], r))
            except ValueError:
                pair.append(None)
        if convert and pair[1] is not None:
            try:
                pair[1] = _convert([pair[1]], kind, convert)[0][0]
            except ValueError:
                if convert == kind or kind == "arbitrary":
                    raise
                pair[1] = None
        if None in pair:
            missing.append(r)
        x.append(None if pair[0] is None else float(pair[0]))
        y.append(None if pair[1] is None else float(pair[1]))
    shown = convert or kind
    return {"x": x, "y": y, "signal": shown, "title": TITLES[shown], "unit": UNITS[shown], "missing_rows": missing[:50],
            "missing": len(missing)}


def analyze(dataset, config):
    ds = nd.check_dataset(dataset)
    rules, idx, kind = _mapping(ds, config["columns"])
    wave = [_exact(row[idx["wave"]], rules["wave"], r) for r, row in enumerate(ds["rows"], 1)]
    first, last = 1, len(wave)
    if config.get("range"):
        a, b = core.ftir_select_rows(wave, *config["range"], min_points=3)["rows"]
        first, last = a+1, b+1
    rows = list(range(first, last+1))
    x = wave[first-1:last]
    raw = []
    for r in rows:
        cell = ds["rows"][r-1][idx["signal"]]
        if type(cell) not in (int, float):
            raise ValueError(f"The signal is missing at row {r}, {float(wave[r-1]):g} cm⁻¹. Gaps are not bridged. "
                             "Correct the cell or set a spectrum range without it.")
        raw.append(_exact(cell, rules["signal"], r))
    if config.get("convert") == "absorbance" and kind != "arbitrary":
        bad = next((i for i, v in enumerate(raw) if v <= 0), None)
        if bad is not None:
            raise ValueError(f"Transmittance is zero or negative at row {rows[bad]}, {float(x[bad]):g} cm⁻¹, so it has no "
                             "absorbance. Set a spectrum range without it.")
    y, shown, conversion = _convert(raw, kind, config.get("convert"))

    bands, picked = [], []
    for i, block in enumerate(config["bands"], 1):
        try:
            hits = {k: core.ftir_select_rows(x, *block[k], min_points=n) for k, n in (("anchors", 2), ("band", 3))}
            picked.append(None if block.get("peak") is None else _nearest(x, block["peak"]))
        except core.FtirBandError as exc:
            raise ValueError(f"Band {i}: {exc}") from exc
        bands.append({k: hits[k]["rows"] for k in hits})
    ref = config.get("reference")
    try:
        measured = core.ftir_measure(x, y, bands=bands, signal_type=shown, axis_unit="cm^-1", row_labels=rows,
                                     relative_tolerance=config["tolerance"], polarity=config.get("polarity"),
                                     reference=None if ref is None else ref-1)
    except core.FtirBandError as exc:
        hint = (" Convert to absorbance to use a spectrum with values above 100 %, or set a spectrum range."
                if "outside 0..100" in str(exc) else "")
        text = str(exc)
        raise ValueError(text[:1].upper() + text[1:] + "." + hint) from exc

    conditions = {"recorded_signal": kind, "analyzed_signal": shown, "conversion": conversion["formula"],
                  "smoothing": "none", "baseline": "straight line through two observed anchors",
                  "axis_order": "ascending" if x[0] < x[-1] else "descending", "engine": "FTIR-CORE-01"}
    out, line, metric = nt._report(ds, config, rules, "FTIR", conditions, rows)
    # The declared limits stay in config. These are the observations they selected.
    out.update(x_unit="cm⁻¹", label=f"{len(bands)} band" + ("s" if len(bands) > 1 else ""), construction=measured,
               construction_index_origin=first)
    divisor, unit, title = 1, UNITS[shown], TITLES[shown]
    if config.get("normalize"):
        n = core.ftir_normalize(y, measured, quantity=config["normalize"])
        divisor, unit = n["divisor"], n["unit"]
        title = f"Absorbance / B{ref} {config['normalize']}"
        conditions["normalization"] = {"method": n["method"], "quantity": n["quantity"],
                                       "divisor": {"exact": str(divisor), "float": float(divisor)}}
    line(title, x, [v/divisor for v in y], unit, source=rows)

    names = []
    for i, (block, r) in enumerate(zip(config["bands"], measured["bands"]), 1):
        name = f"B{i}" + (f" {block['name'].strip()}" if (block.get("name") or "").strip() else "") + (" (ref)" if i == ref else "")
        names.append(name)
        a, b = r["anchors"]
        p, base = r["peak_row"], Fraction(r["baseline_at_peak"]["exact"])
        line(name+" baseline", [x[a], x[b]], [y[a]/divisor, y[b]/divisor], unit, "baseline", [rows[a], rows[b]])
        line(name+" height", [x[p], x[p]], [base/divisor, y[p]/divisor], unit, "reference")
        line(f"{name} {r['feature']}", [x[p]], [y[p]/divisor], unit, "marker", [rows[p]])
        metric(f"{name} position", x[p], "cm⁻¹")
        metric(name+" height", Fraction(r["peak_height"]["exact"]), UNITS[shown])
        metric(name+" area", Fraction(r["signed_area"]["exact"]), UNITS[shown]+"·cm⁻¹")
        if picked[i-1] not in (None, p):
            out["warnings"].append(f"{name}: you picked {float(x[picked[i-1]]):g} cm⁻¹, but the largest corrected value "
                                   f"inside the limits is at {float(x[p]):g} cm⁻¹. The result uses the latter.")
    for r in measured["ratios"]:
        metric(f"{names[r['target']]} / B{ref} {r['quantity']}", Fraction(r["ratio"]["exact"]), "1")
    if conversion["above_full_scale"]:
        what = "above 100 % transmittance became negative absorbance" if shown == "absorbance" else "negative absorbance became transmittance above 100 %"
        out["warnings"].append(f"{conversion['above_full_scale']} of {len(rows)} observations {what}. None was clipped.")
    out["warnings"].extend(dict.fromkeys(w[:1].upper() + w[1:] + "." for w in measured["warnings"]))
    out["definition"] = ("Straight baseline through two observed anchors. "
                         + {"absorbance": "Peak = signal minus baseline.", "transmittance_percent": "Dip = baseline minus signal.",
                            "arbitrary": f"Declared {config.get('polarity')} in arbitrary intensity."}[shown]
                         + " Signed trapezoid area over absolute wavenumber steps. Positions are observed points."
                           " No chemical assignment.")
    out["digest"] = nt.digest(out)
    return out


def _nearest(x, value):
    target = core._exact(value, "picked peak")
    return min(range(len(x)), key=lambda i: abs(x[i]-target))


def compare(before, after):
    """Changes against the first spectrum, from the measured values of saved or current results."""
    try:
        return {"changes": [core.ftir_compare(before, r) for r in after]}
    except (KeyError, TypeError, AttributeError, ZeroDivisionError) as exc:
        raise ValueError("Compare results of the FTIR band analysis") from exc
    except core.FtirBandError as exc:
        text = str(exc)
        raise ValueError(text[:1].upper() + text[1:] + ".") from exc
