"""Shared eligibility policy for pinned scientific observations.

Human-readable fitting warnings are not machine-readable reason codes. Historical
saved analyses can still be read without changing their original values.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import math

from .models import TAU_INDICES

TAU_OUTSIDE_WINDOW = "tau_outside_window"
LEGACY_OUTSIDE_WINDOW = "Tau outside measurement window; review before kinetics."


def require_unique_curves(runs):
    ids = [r["curve_id"] for r in runs]
    if len(ids) != len(set(ids)):
        raise ValueError("Select only one analysis run per measured curve")


def _result(run):
    return run["analysis"]["results"] if "analysis" in run else run["results"]


def kinetic_inputs(runs, observable="tau", windows=None):
    """Return grouped (run, value) pairs and a JSON-safe eligibility record.

    Retain the existing conservative any-component tau flag. Reference modulus
    is a distinct observable; never exclude it merely because tau is unresolved.
    Invalid physical metadata is rejected, not silently discarded.
    """
    if observable not in ("tau", "reference_modulus"):
        raise ValueError("Unknown kinetic observable")
    require_unique_curves(runs)
    if windows is not None and not isinstance(windows, dict):
        raise ValueError("Temperature windows must be keyed by sample ID")
    groups = defaultdict(list)
    excluded = []
    warnings = []
    for run in runs:
        result = _result(run)
        identity = {"run_id": run["id"], "curve_id": run["curve_id"],
                    "sample_id": run["sample_id"]}
        try:
            temp = float(run["temperature_c"])
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("Saved temperatures must be finite and above absolute zero") from exc
        if not math.isfinite(temp) or temp <= -273.15:
            raise ValueError("Saved temperatures must be finite and above absolute zero")
        identity["temperature_c"] = temp
        bounds = (windows or {}).get(run["sample_id"])
        if bounds is not None:
            try:
                lo, hi = map(float, bounds)
                valid = math.isfinite(lo) and math.isfinite(hi) and lo <= hi
            except (ValueError, TypeError, OverflowError):
                valid = False
            if not valid:
                raise ValueError("Each sample window must be a finite [min °C, max °C] interval")
            if not lo <= temp <= hi:
                excluded.append({**identity, "reason": "temperature_outside_window"})
                continue
        if observable == "tau":
            codes = result.get("flag_codes")
            legacy_outside = LEGACY_OUTSIDE_WINDOW in (result.get("flags") or [])
            if codes is None:
                # Historical exact text is the only stable signal in some
                # old records; absent structured provenance is disclosed.
                outside = legacy_outside
                if not outside:
                    # Old fits with full provenance can be checked against the
                    # original analyzer's exact all-component window rule.
                    try:
                        times = result["fit_time_s"]
                        indices = TAU_INDICES[run["model"]]
                        taus = [float(result["parameters"][i]) for i in indices]
                        low, high = float(times[0]), float(times[-1])
                        if not (math.isfinite(low) and math.isfinite(high)
                                and low <= high and all(math.isfinite(t) and t > 0 for t in taus)):
                            raise ValueError("Invalid historical provenance")
                        outside = any(t < low or t > high for t in taus)
                    except (KeyError, IndexError, TypeError, ValueError, OverflowError):
                        warnings.append({**identity, "reason": "legacy_tau_eligibility_unverified"})
            else:
                outside = TAU_OUTSIDE_WINDOW in codes
                if legacy_outside and not outside:
                    warnings.append({**identity, "reason": "legacy_flag_conflict"})
                    outside = True
            if outside:
                excluded.append({**identity, "reason": TAU_OUTSIDE_WINDOW})
                continue
            value = result.get("tau_s")
        else:
            value = result.get("reference_modulus_mpa")
            if value is None:
                measured = run.get("modulus_mpa")
                if measured is None or len(measured) == 0:
                    raise ValueError("Missing observed reference modulus in saved analysis")
                value = measured[0]
        try:
            value = float(value)
        except (ValueError, TypeError, OverflowError) as exc:
            raise ValueError("Selected analysis does not contain a positive relaxation time" if observable == "tau" else "Invalid reference modulus in saved analysis") from exc
        if not math.isfinite(value) or value <= 0:
            raise ValueError("Selected analysis does not contain a positive relaxation time" if observable == "tau" else "Invalid reference modulus in saved analysis")
        groups[run["sample_id"]].append((run, value))
    metadata = {
        "observable": observable,
        "included": [
            {"run_id": run["id"], "curve_id": run["curve_id"],
             "sample_id": run["sample_id"], "temperature_c": float(run["temperature_c"]),
             "value": value}
            for pairs in groups.values() for run, value in pairs
        ],
        "included_run_ids": [run["id"] for pairs in groups.values() for run, _ in pairs],
        "excluded": excluded,
        "warnings": warnings,
        "retained_windows_c": {
            sample: [min(float(run["temperature_c"]) for run, _ in pairs),
                     max(float(run["temperature_c"]) for run, _ in pairs)]
            for sample, pairs in groups.items()
        },
    }
    return groups, metadata


def no_eligible_message(metadata):
    """Explain an empty selection without conflating distinct exclusions."""
    counts = Counter(item["reason"] for item in metadata["excluded"])
    reasons = ", ".join(f"{reason}: {count}" for reason, count in sorted(counts.items()))
    return "No eligible observations remain" + (f" ({reasons})." if reasons else ".")


def eligibility_for_sample(metadata, sample_id):
    """Return only the evidence relevant to a sample-level figure metric."""
    included = [item for item in metadata["included"] if item["sample_id"] == sample_id]
    return {
        "observable": metadata["observable"],
        "included": included,
        "included_run_ids": [item["run_id"] for item in included],
        "excluded": [item for item in metadata["excluded"] if item["sample_id"] == sample_id],
        "warnings": [item for item in metadata["warnings"] if item["sample_id"] == sample_id],
        "retained_windows_c": {key: value for key, value in metadata["retained_windows_c"].items()
                               if key == sample_id},
    }
