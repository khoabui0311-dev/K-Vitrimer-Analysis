"""Scientific cross-sample comparison using explicit saved analysis revisions.

No hidden interpolation between measurement temperatures. Kinetic regressions
reuse the existing KineticsEngine and permit a separate window per sample.
"""
from __future__ import annotations

import math

from scipy.stats import t as student_t

from can_relax.core.kinetics import KineticsEngine
from can_relax.core.kinetic_inputs import kinetic_inputs, require_unique_curves, TAU_OUTSIDE_WINDOW, no_eligible_message
from .persistence import VitriFitStore
from .arrhenius_policy import (MEAN_POLICY, LEGACY_POLICY, LIMITATIONS,
                               fit_arrhenius, r2_diagnostics, temperature_means, validate_policy)


def _finite(value):
    value = float(value)
    return value if math.isfinite(value) else None


def _absolute_fit(record, retained):
    """Convert a saved normalized fit only if its normalization is pinned.

    Never infer a legacy result's normalization or use a live/selected curve.
    A missing or inconsistent pin hides only the absolute fit, not raw data.
    """
    reference_time, reference_modulus = retained[0]
    result = record["results"]
    t, y = result.get("fit_time_s"), result.get("fit_normalized_prediction")
    if not isinstance(t, list) or not isinstance(y, list) or not t or len(t) != len(y):
        return [], "missing_fit_points"
    ref, start = result.get("reference_modulus_mpa"), result.get("reference_time_s")
    def number(v):
        try:
            return type(v) in (int, float) and math.isfinite(v)
        except OverflowError:
            return False
    if (not number(ref) or ref <= 0 or not number(start)
            or result.get("revision_id") != record.get("revision_id")):
        return [], "missing_reference_pin"
    if (not math.isclose(ref, reference_modulus, rel_tol=1e-12, abs_tol=0)
            or not math.isclose(start, reference_time, rel_tol=1e-12, abs_tol=0)):
        return [], "reference_mismatch"
    if not all(number(v) for v in t+y):
        return [], "invalid_fit_points"
    if not math.isclose(t[0], start, rel_tol=1e-12, abs_tol=0) or any(
            b <= a for a,b in zip(t,t[1:])):
        return [], "fit_time_mismatch"
    # Current fitter records predictions at every retained observed time.
    # A legacy/altered fit with no matching observed vector isn't verified.
    observed = result.get("fit_normalized_observed")
    if not isinstance(observed, list) or len(observed) != len(t) or len(t) != len(retained):
        return [], "missing_observation_pin"
    if not all(number(v) for v in observed):
        return [], "invalid_fit_points"
    for ft, normalized, (rt, raw) in zip(t, observed, retained):
        if not math.isclose(ft, rt, rel_tol=0, abs_tol=0):
            return [], "fit_time_mismatch"
        if not math.isclose(normalized, raw/ref, rel_tol=1e-12, abs_tol=0):
            return [], "normalized_observation_mismatch"
    absolute = [v*ref for v in y]
    if not all(math.isfinite(v) for v in absolute):
        return [], "nonfinite_absolute_prediction"
    return absolute, "available"


def compare_runs(store: VitriFitStore, run_ids: list[str], mode: str,
                 temperature_c: float | None = None,
                 kinetic_model: str = "Arrhenius",
                 windows: dict[str, list[float]] | None = None,
                 arrhenius_policy: str = MEAN_POLICY) -> dict:
    if not run_ids or len(set(run_ids)) < 2:
        raise ValueError("Select at least two different analysis runs")
    if mode not in ("curves", "fixed_temperature", "kinetics"):
        raise ValueError("Unknown comparison mode")
    catalog = {row["id"]: row for row in store.list_analysis_runs()}
    missing = [key for key in run_ids if key not in catalog]
    if missing:
        raise KeyError(f"Unknown analysis run: {missing[0]}")
    records = [catalog[r] for r in run_ids]
    if mode != "curves":
        require_unique_curves(records)
    definitions = {r["tau_definition"] for r in records}
    if len(definitions) != 1:
        raise ValueError("Comparisons require a consistent relaxation-time definition")
    if any(not r["is_current"] for r in records):
        raise ValueError("A selected fit is stale after trimming; re-fit or explicitly restore its revision")

    if mode == "kinetics":
        groups, eligibility = kinetic_inputs(records, "tau", windows)
        visible_records = [run for pairs in groups.values() for run, _ in pairs]
    else:
        visible_records = records
    rows = []
    for r in visible_records:
        result = r["results"]
        try:
            tau = float(result.get("tau_s"))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"Missing valid tau in analysis {r['id']}") from exc
        if not math.isfinite(tau) or tau <= 0:
            raise ValueError(f"Missing valid tau in analysis {r['id']}")
        rows.append({
            "run_id": r["id"], "curve_id": r["curve_id"],
            "sample_id": r["sample_id"], "sample": r["sample_name"],
            "project": r["project_name"],
            "original_filename": r["original_filename"], "source_curve_id": r["source_curve_id"],
            "temperature_c": float(r["temperature_c"]),
            "model": r["model"], "tau_definition": r["tau_definition"],
            "tau_s": float(tau),
            "r2": result.get("r2"),
            "fit_flags": list(result.get("flags") or []),
        })
    if mode == "fixed_temperature":
        if temperature_c is None or not math.isfinite(float(temperature_c)):
            raise ValueError("Select the measured comparison temperature")
        selected = [r for r in rows if abs(r["temperature_c"] - float(temperature_c)) < 1e-6]
        if len(selected) < 2:
            raise ValueError(f"At least two matching measurements at {temperature_c} °C are needed; no interpolation was performed")
        return {"mode": mode, "temperature_c": temperature_c, "rows": selected,
                "missing_run_ids": [r["run_id"] for r in rows if r not in selected],
                "tau_definition": rows[0]["tau_definition"],
                "interpolation": False}

    if mode == "curves":
        overlays = []
        for row, record in zip(rows, records):
            curve = store.get_curve_revision(row["curve_id"], record["revision_id"])
            included = []
            excluded = []
            for time, modulus, keep in zip(curve["time_s"], curve["modulus_mpa"], curve["mask"]):
                (included if keep else excluded).append((time, modulus))
            if not included:
                continue
            ref = included[0][1]
            if ref <= 0:
                raise ValueError("Curve normalization requires a positive reference modulus")
            result = record["results"]
            absolute_fit, absolute_fit_status = _absolute_fit(record, included)
            overlays.append({
                **row, "time_s": [time for time, _ in included],
                "modulus_mpa": [modulus for _, modulus in included],
                "normalized_modulus": [modulus / ref for _, modulus in included],
                "excluded_time_s": [time for time, _ in excluded],
                # Absolute observations are the original pinned values, not
                # rescaled normalized points or newly recalculated fits.
                "excluded_modulus_mpa": [_finite(modulus) for _, modulus in excluded],
                "excluded_normalized_modulus": [_finite(modulus / ref) for _, modulus in excluded],
                "observed_reference_time_s": included[0][0],
                "observed_reference_modulus_mpa": ref,
                "fit_absolute_prediction_mpa": absolute_fit,
                "fit_absolute_status": absolute_fit_status,
                "fit_time_s": result.get("fit_time_s", []),
                "fit_normalized_prediction": result.get("fit_normalized_prediction", []),
            })
        return {"mode": mode, "curves": overlays,
                "tau_definition": rows[0]["tau_definition"]}

    if kinetic_model not in ("Arrhenius", "VFT"):
        raise ValueError("Unknown kinetic model")
    if kinetic_model == "Arrhenius":
        validate_policy(arrhenius_policy)
    rows_by_id = {row["run_id"]: row for row in rows}
    grouped = {sample: [rows_by_id[run["id"]] for run, _ in pairs]
               for sample, pairs in groups.items()}
    excluded_unresolved = [item["run_id"] for item in eligibility["excluded"]
                           if item["reason"] == TAU_OUTSIDE_WINDOW]
    samples = []
    for sample_id, group in grouped.items():
        ts = [r["temperature_c"] for r in group]
        taus = [r["tau_s"] for r in group]
        engine = KineticsEngine()
        fit = fit_arrhenius(ts, taus, arrhenius_policy) if kinetic_model == "Arrhenius" else engine.fit_vft(ts, taus)
        entry = {"sample_id": sample_id, "sample": group[0]["sample"],
                 "project": group[0]["project"],
                 "observations": group, "fit_available": fit is not None,
                 "n_observations": len(group),
                 "n_distinct_temperatures": len(set(ts)),
                 "retained_temperature_range_c": [min(ts), max(ts)]}
        if kinetic_model == "Arrhenius":
            entry.update(r2_diagnostics(fit, ts, taus, arrhenius_policy))
            entry.update(arrhenius_policy=arrhenius_policy,
                         regression_df=max(0, (len(set(ts)) if arrhenius_policy == MEAN_POLICY else len(ts))-2),
                         ci_df=max(0, len(set(ts))-2),
                         temperature_means=temperature_means(ts, taus),
                         temperature_grouping="exact_stored_temperature_no_tolerance",
                         uncertainty_limitations=LIMITATIONS if arrhenius_policy == MEAN_POLICY else
                         "Historical all-observation standard error with distinct-temperature quantile; interval is provisional and not calibrated for replicates.")
        if fit is None:
            entry["warning"] = "Insufficient distinct temperatures or unsuccessful fit"
        else:
            entry["r2"] = _finite(fit["R2"])
            if kinetic_model == "Arrhenius":
                entry["Ea_kj_mol"] = _finite(fit["Ea"])
                entry["Ea_std_kj_mol"] = _finite(fit["Ea_std"])
                entry["slope"] = _finite(fit["Params"]["slope"])
                entry["intercept"] = _finite(fit["Params"]["intercept"])
                n_distinct = len(set(ts))
                if n_distinct == 2:
                    entry["r2"] = None
                    entry["Ea_std_kj_mol"] = None
                    entry["Ea_ci95_kj_mol"] = None
                    entry["warning"] = "Two-point slope only; R² and confidence interval are undefined"
                else:
                    stderr = entry["Ea_std_kj_mol"]
                    if stderr is not None and math.isfinite(stderr):
                        margin = float(student_t.ppf(0.975, n_distinct - 2) * stderr)
                        entry["Ea_ci95_kj_mol"] = [
                            entry["Ea_kj_mol"] - margin, entry["Ea_kj_mol"] + margin]
                    else:
                        entry["Ea_ci95_kj_mol"] = None
                    entry["warning"] = (
                        "Only three distinct temperatures (CI df=1); R² and confidence interval are weak evidence. A zero-width interval does not imply certainty"
                        if n_distinct == 3 else fit.get("Warning"))
            else:
                entry["parameters"] = {k: _finite(v) for k,v in fit["Params"].items()}
                if len(set(ts)) < 5:
                    entry["warning"] = "VFT with fewer than five distinct temperatures: T0 is poorly constrained"
            # Publication/interactive plot points are generated from the fitted
            # equation strictly within this sample's selected measured window.
            # This is not extrapolation and cannot fill missing experimental data.
            low_x = 1000.0 / (max(ts) + 273.15)
            high_x = 1000.0 / (min(ts) + 273.15)
            x_grid = [low_x + (high_x - low_x) * i / 99 for i in range(100)]
            if kinetic_model == "Arrhenius":
                predictions = [fit["Params"]["slope"] * x / 1000.0
                               + fit["Params"]["intercept"] for x in x_grid]
            else:
                params = fit["Params"]
                predictions = [params["A"] + params["B"] /
                               (1000.0 / x - params["T0"]) for x in x_grid]
            if all(math.isfinite(value) for value in predictions):
                entry["fitted_curve"] = {
                    "x_1000_per_k": x_grid,
                    "ln_tau": predictions,
                    "measured_window_c": [min(ts), max(ts)],
                    "extrapolated": False,
                }
        if kinetic_model == "Arrhenius" and arrhenius_policy == LEGACY_POLICY:
            entry["warning"] = " ".join(filter(None, [entry.get("warning"), "Historical regression; confidence interval is provisional."]))
        samples.append(entry)
    return {"mode": mode, "kinetic_model": kinetic_model, "samples": samples,
            "tau_definition": records[0]["tau_definition"],
            "windows_c": windows or {},
            "excluded_unresolved_run_ids": excluded_unresolved,
            "eligibility": eligibility,
            "arrhenius_policy": arrhenius_policy if kinetic_model == "Arrhenius" else None,
            "warning": no_eligible_message(eligibility) if not samples else None,
            "exclusion_policy": "Exclude fitted tau outside measured time window from kinetics",
            "fit_input": "measured fitted relaxation times; independent windows per sample"}
