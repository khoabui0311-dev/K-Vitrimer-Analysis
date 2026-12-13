"""Workbook adapter for CL-17 band measurements and CL-24 absorbance ratios."""
from fractions import Fraction
import math

from .ftir_band_analysis import analyze_band
from .ftir_band_ratio import band_ratio


def _signal(values, unit, convert):
    kind = {"AU":"absorbance", "fraction":"transmittance_fraction",
            "%":"transmittance_percent"}[unit]
    if unit != "AU":
        scale = 100 if unit == "%" else 1
        if any(not 0 <= v <= scale for v in values):
            raise ValueError(f"Transmittance must lie in 0–{scale}. Check the declared unit.")
    if not convert:
        return values, kind, unit, "as recorded"
    if convert == "absorbance" and unit != "AU":
        if any(v <= 0 for v in values):
            raise ValueError("Absorbance conversion requires positive transmittance at every selected row.")
        data = [-math.log10(float(v/scale)) for v in values]
        return [Fraction(str(v)) for v in data], convert, "AU", "A = −log10(T/100)" if scale == 100 else "A = −log10(T)"
    if convert == "transmittance_percent" and unit == "AU":
        if any(v < 0 for v in values):
            raise ValueError("Negative absorbance would exceed 100% transmittance.")
        data = [100 * 10**(-float(v)) for v in values]
        if any(v <= 0 for v in data):
            raise ValueError("Transmittance conversion exceeds numerical range.")
        return [Fraction(str(v)) for v in data], convert, "%", "%T = 100 × 10^(−A)"
    raise ValueError("Choose a conversion compatible with the recorded signal.")


def analyze_ftir(out, vals, line, metric):
    cfg, rows = out["config"], out["rows"]
    x, raw = vals["wave"], vals["signal"]
    direction = "descending" if x[0] > x[-1] else "ascending"
    if cfg["direction"] != direction:
        raise ValueError("Spectrum order differs from the selected direction")
    unit = out["conversions"]["signal"]["to"]
    y, signal, unit, formula = _signal(raw, unit, cfg.get("convert"))
    ref = cfg.get("reference")
    bands = cfg.get("bands", [])
    if not 1 <= len(bands) <= 12:
        raise ValueError("Select one or more bands")
    if ref is not None:
        if type(ref) is not int or len(bands)<2 or not 1 <= ref <= len(bands):
            raise ValueError("Choose one reference and at least one other band")
        if signal != "absorbance":
            raise ValueError("CL-24 ratios require absorbance. Explicitly convert transmittance first.")
    common = dict(signal_type=signal, axis_unit="cm^-1", relative_tolerance=str(cfg.get("tolerance")))
    out.update(x_unit="cm⁻¹", label="Band ratios" if ref else "Bands",
               construction_index_origin=rows[0], construction=[], ratios=[])
    out["conditions"].update(signal=signal, conversion=formula, smoothing="none",
                             reference_band=ref, axis_order=direction)
    line("Absorbance" if unit=="AU" else "Transmittance", x, y, unit, source=rows)
    specs = []
    for i, block in enumerate(bands, 1):
        spec = {}
        for key in ("anchors","band"):
            ends = block.get(key)
            if (not isinstance(ends,list) or len(ends)!=2 or any(type(r) is not int for r in ends)
                    or not rows[0] <= ends[0] < ends[1] <= rows[-1]):
                raise ValueError(f"Band {i} needs two distinct {key} endpoints inside the displayed region.")
            spec[key] = [r-rows[0] for r in ends]
        specs.append(spec)
        try:
            result = analyze_band(x,y,**spec,**common,row_labels=rows)
        except ValueError as exc:
            raise ValueError(f"Band {i} · {exc}") from exc
        p = result["peak_row"]
        if block.get("picked_row",rows[p]) != rows[p]:
            raise ValueError(f"Band {i} has its corrected extremum at row {rows[p]}. Check the selected point.")
        out["construction"].append(result)
        title = f"B{i}" + (" ref" if ref==i else "")
        a,b = spec["anchors"]
        line(title+" baseline",[x[a],x[b]],[y[a],y[b]],unit,"baseline",[rows[a],rows[b]])
        height = Fraction(result["peak_height"]["exact"])
        baseline = Fraction(str(y[a])) + Fraction(result["baseline_slope"]["exact"])*(x[p]-x[a])
        line(title+" height",[x[p],x[p]],[baseline,y[p]],unit,"reference")
        line(title+" "+result["feature"],[x[p]],[y[p]],unit,"marker",[rows[p]])
        metric(title+" "+result["feature"],x[p],"cm⁻¹")
        metric(title+" height",height,unit)
        metric(title+" area",Fraction(result["signed_area"]["exact"]),unit+"·cm⁻¹")
        out["warnings"].extend(result["warnings"])
        if result["has_negative_residual"]:
            out["warnings"].append(title+" crosses its baseline. Opposite excursions contribute with their sign.")
    if ref:
        for i,spec in enumerate(specs,1):
            if i == ref:
                continue
            for quantity in ("height","area"):
                r = band_ratio(x,y,target=spec,reference=specs[ref-1],quantity=quantity,**common)
                metric(f"B{i}/B{ref} {quantity}",Fraction(r["ratio"]["exact"]),"1")
                out["ratios"].append(dict(target=i,reference=ref,quantity=quantity,ratio=r["ratio"],
                                          method=r["method"],algorithm_version=r["algorithm_version"]))
                out["warnings"].extend(r["warnings"])
    out["warnings"] = list(dict.fromkeys(out["warnings"]))
    out["definition"] = ("Two observed anchors define each straight baseline. "
                         "Absorbance peaks use signal minus baseline. Transmittance dips use baseline minus signal. "
                         "Signed trapezoids use absolute wavenumber intervals.")
    out["warnings"].append("Observed positions have the local sampling resolution. No chemical assignment or calibration.")
