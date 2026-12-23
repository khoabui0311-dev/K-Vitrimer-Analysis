"""Auditable, conditional rubber-elasticity estimates from measured storage modulus.

A rubbery window must be explicitly selected and physically confirmed by the
operator. Numerical screens are deliberately conservative heuristics, not
transition detection or proof of chemical crosslink concentration.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re

import numpy as np

from .persistence import _id, _json, _now
from .rheology_history import analysis_unit_evidence
from .rheology_workflow import _ensure_analysis_schema
from .sample_manifest import export_sample_analysis_manifest
from .unit_evidence import BLOCKING

SCHEMA = "vitrifit2-network-density-v1"
R = 8.31446261815324  # J mol^-1 K^-1
MIN_POINTS = 4
MAX_RELATIVE_SPAN = 0.20
SUPPORTED = {
    ("DMA", "temperature_ramp", "thermal_csv_v1"): ("E", "temperature_c", 3),
    ("Rheology", "frequency_sweep", "rheology_csv_v2"): ("G", "frequency_hz", 1),
}
# The equations are elementary affine rubber elasticity; cite the reviewed
# primary studies in the documentation, without claiming chemical specificity.
LIMITATIONS = [
    "Apparent effective elastic strand concentration, not chemical junction count. Ideal affine Gaussian network; E′ ≈ 3G′ assumes isotropic incompressible linear behavior.",
    "Storage modulus is frequency-, strain-, history- and temperature-dependent; vitrimer exchange, glassy/mesogenic domains, fillers, entanglements, physical associations and degradation may dominate it.",
    "Selected windows are operator-confirmed. The numerical screen does not establish rubbery state, LVR, equilibrium, absence of degradation or network homogeneity.",
    "Pointwise ν uses each measured absolute temperature. Median and min–max give descriptive window sensitivity, not replicate statistics or confidence intervals.",
    "Optional M_c uses the provided bulk density of the same state: ρ/ν. It is an apparent mass per effective strand, not a chemically measured molecular weight.",
]


def _finite(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


# Mode is free-text instrument/measurement metadata. Detect physics-bearing
# words rather than exact labels; a record containing both families is not
# evidence that either adapter's modulus interpretation is safe.
_SHEAR_WORDS = re.compile(r"\b(?:shear(?:ing|ed)?|torsion(?:al)?|twist(?:ing|ed)?)\b", re.IGNORECASE)
_EXTENSION_WORDS = re.compile(
    r"\b(?:tens(?:ion|ile)|compress(?:ion|ive)|bend(?:ing)?|flex(?:ure|ural)|"
    r"extens(?:ion|ional)|elongat(?:ion|ional))\b", re.IGNORECASE)


def _mode_families(mode):
    if not isinstance(mode,str):
        return False,False
    mode=mode.replace("_"," ")
    return bool(_SHEAR_WORDS.search(mode)),bool(_EXTENSION_WORDS.search(mode))


def _sha(obj):
    return hashlib.sha256(_json(obj).encode("utf-8")).hexdigest()


def list_network_sources(store):
    _ensure_analysis_schema(store)
    with store._db() as db:
        rows = db.execute("""
            SELECT a.id AS analysis_id,a.method,a.algorithm_version,a.created_at,
                   m.id AS measurement_id,m.technique,m.conditions_json,
                   s.label AS specimen_label,sa.name AS sample_name,p.name AS project_name,
                   f.filename AS source_filename
              FROM v2_measurement_analyses a
              JOIN v2_measurements m ON m.id=a.measurement_id
              JOIN v2_specimens s ON s.id=m.specimen_id
              JOIN samples sa ON sa.id=s.sample_id JOIN projects p ON p.id=sa.project_id
              JOIN v2_measurement_files f ON f.id=a.file_id
             WHERE (m.technique='DMA' AND a.method='temperature_ramp' AND a.algorithm_version='thermal_csv_v1')
                OR (m.technique='Rheology' AND a.method='frequency_sweep' AND a.algorithm_version='rheology_csv_v2')
             ORDER BY p.name,sa.name,s.label,a.created_at,a.id
        """).fetchall()
    result = []
    for record in rows:
        item = dict(record)
        item["measurement_conditions"] = json.loads(item.pop("conditions_json"))
        result.append(item)
    return result


def _load(store, analysis_id):
    source = json.loads(export_sample_analysis_manifest(store, [analysis_id]))["analyses"][0]
    key = (source["technique"], source["method"], source["algorithm_version"])
    if key not in SUPPORTED:
        raise ValueError("Select a supported legacy DMA temperature ramp or rheology frequency sweep")
    kind, axis, factor = SUPPORTED[key]
    r = source["results"]
    try:
        x = np.asarray(r["temperature_c"] if kind == "E" else r["angular_frequency_rad_s"], dtype=float)
        if kind == "G":
            x = x/(2*np.pi)  # stored sorted angular frequency; user uses Hz
        storage = np.asarray(r["storage_modulus_pa"], dtype=float)
        loss = np.asarray(r["loss_modulus_pa"], dtype=float)
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("Saved storage/loss series is unavailable") from exc
    if (x.ndim != 1 or storage.shape != x.shape or loss.shape != x.shape or len(x) < 2
            or not all(np.all(np.isfinite(v)) for v in (x, storage, loss))
            or np.any(np.diff(x) <= 0) or np.any(storage <= 0) or np.any(loss < 0)
            or (kind == "E" and np.any(x <= -273.15)) or (kind == "G" and np.any(x <= 0))):
        raise ValueError("Saved observations must be finite, physical and ordered on the analysis axis")
    if not isinstance(source["measurement_conditions"], dict):
        raise ValueError("Invalid saved measurement conditions")
    # The legacy adapters label DMA E′ and rheology G′; reject a recorded
    # deformation mode that explicitly contradicts that modulus interpretation.
    mode = source["measurement_conditions"].get("mode")
    shear,extension=_mode_families(mode)
    if kind == "E" and shear:
        raise ValueError("Recorded DMA mode mentions shear/torsion, not unambiguous extensional E′; this adapter cannot apply E′/3")
    if kind == "G" and extension:
        raise ValueError("Recorded rheology mode mentions non-shear deformation, not unambiguous shear G′")
    # Bind the complete immutable source and conditions to preview and snapshot.
    digest = _sha(source)
    provenance = {k:v for k,v in source.items() if k != "results"}
    provenance["source_digest"] = digest
    return source, provenance, kind, axis, factor, x, storage, loss


def _unit_evidence(store, source, kind):
    """The window is selected in Hz, so its unit must agree with the original frequency column."""
    if kind == "E":
        return None
    return analysis_unit_evidence(store, {**source, "file_id": source["source_file_id"]})


def network_trace(store, analysis_id):
    source, provenance, kind, axis, factor, x, storage, loss = _load(store, analysis_id)
    return {"unit_evidence": _unit_evidence(store, source, kind),
            "source": provenance, "modulus_kind": kind, "axis": axis,
            "x": x.tolist(), "storage_modulus_pa": storage.tolist(), "loss_modulus_pa": loss.tolist(),
            "observed_tan_delta_peak_temperature_c": source["results"].get("tan_delta_peak_temperature_c") if kind == "E" else None,
            "minimum_points": MIN_POINTS}


def _temperature(source, kind, supplied):
    if kind == "E":
        if supplied is not None:
            raise ValueError("DMA uses the measured temperature of each point, not an isothermal override")
        return None, "measured_ramp"
    recorded = source["measurement_conditions"].get("temperature_c")
    if recorded is not None:
        if not _finite(recorded) or not -273.15 < recorded <= 2000:
            raise ValueError("Recorded rheology temperature is invalid")
        if supplied is not None and (not _finite(supplied) or supplied != recorded):
            raise ValueError("Do not override the recorded isothermal temperature")
        return float(recorded), "recorded_measurement_conditions"
    if not _finite(supplied) or not -273.15 < supplied <= 2000:
        raise ValueError("Enter the actual isothermal measurement temperature in °C")
    return float(supplied), "operator_supplied_not_in_source"


def median_storage(modulus):
    """Scale before taking the median of a positive, finite storage window."""
    return float(np.max(modulus)*np.median(modulus/np.max(modulus)))


def build_network_estimate(store, analysis_id, lower, upper, *,
                           isothermal_temperature_c=None, density_g_cm3=None):
    source, provenance, kind, axis, factor, x, storage, loss = _load(store, analysis_id)
    units = _unit_evidence(store, source, kind)
    if units:
        if units["status"] in BLOCKING:
            raise ValueError(f"This frequency sweep cannot support a new estimate: {units['message']}")
        provenance["unit_evidence"] = units
    if not _finite(lower) or not _finite(upper) or not lower < upper:
        raise ValueError("Select a finite increasing window")
    # Bounds must lie in the measured domain; no interpolation or extrapolation.
    if lower < float(x[0]) or upper > float(x[-1]):
        raise ValueError("Window must be entirely inside the measured domain")
    indices = np.flatnonzero((x >= lower) & (x <= upper))
    if len(indices) < MIN_POINTS:
        raise ValueError(f"Select at least {MIN_POINTS} measured observations")
    if density_g_cm3 is not None and (not _finite(density_g_cm3) or not 0 < density_g_cm3 <= 30):
        raise ValueError("Optional bulk density must be positive and at most 30 g/cm³")
    density_g_cm3 = None if density_g_cm3 is None else float(density_g_cm3)
    temp, origin = _temperature(source, kind, isothermal_temperature_c)
    temperature = x[indices] if kind == "E" else np.full(len(indices), temp)
    if np.any(temperature > 2000):
        raise ValueError("Selected temperatures exceed supported physical range")
    modulus = storage[indices]
    losses = loss[indices]
    # Divide in a stable order: no unit-factor overflow at large modulus.
    with np.errstate(over="ignore", divide="ignore", invalid="ignore", under="ignore"):
        tan = losses / modulus
        nu = (modulus / factor) / (R * (temperature + 273.15))
        mc = None if density_g_cm3 is None else float(density_g_cm3)*1e6/nu
    if not np.all(np.isfinite(tan)) or not np.all(np.isfinite(nu)) or np.any(nu <= 0) or (
            mc is not None and (not np.all(np.isfinite(mc)) or np.any(mc <= 0))):
        raise ValueError("Numerical range exceeded; inspect measurement units and density")
    # Normalize before median/range to avoid overflow in descriptive statistics.
    max_nu = float(np.max(nu))
    normalized = nu / max_nu
    relative_median = float(np.median(normalized))
    median_nu = float(max_nu * relative_median)
    if relative_median <= 0:
        raise ValueError("Numerical range exceeded in window statistics")
    span = float((np.max(normalized)-np.min(normalized))/relative_median)
    median_modulus = median_storage(modulus)
    warnings = []
    blockers = []
    if np.any(tan >= 1):
        blockers.append("loss_dominates: At least one selected point has tan δ ≥ 1 (storage modulus is not strictly dominant).")
    if span > MAX_RELATIVE_SPAN + 1e-12:
        blockers.append("window_variation: Pointwise apparent ν span exceeds 20% of its median; inspect the selected window.")
    peak = source["results"].get("tan_delta_peak_temperature_c") if kind == "E" else None
    if kind == "E":
        if not _finite(peak):
            warnings.append("No unique interior tan δ peak is captured. This trace alone does not establish a rubbery state; verify independently.")
        elif x[indices[0]] <= peak:
            warnings.append("Selected window starts at/below the observed tan δ peak; it is not a validated glass-transition marker. Confirm rubbery state independently.")
    if kind == "G" and origin == "operator_supplied_not_in_source":
        warnings.append("Isothermal temperature supplied by the operator; not present in the measurement record.")
    if not source["measurement_conditions"]:
        warnings.append("No measurement-condition metadata recorded; inspect the original experimental protocol.")
    elif not source["measurement_conditions"].get("mode"):
        warnings.append("Deformation mode is not recorded; confirm that the saved modulus type is appropriate.")
    elif not any(_mode_families(source["measurement_conditions"].get("mode"))):
        warnings.append("Recorded deformation mode is unrecognized free text; confirm the original protocol and modulus type.")
    if not math.isfinite(span) or not math.isfinite(median_nu) or median_nu <= 0:
        raise ValueError("Numerical range exceeded in window statistics")
    points = [{"analysis_observation_index": int(i), "axis_value": float(x[i]),
               "temperature_c": float(t), "storage_modulus_pa": float(m), "loss_modulus_pa": float(l),
               "tan_delta": float(td), "apparent_nu_mol_m3": float(n),
               "apparent_mc_g_mol": None if mc is None else float(mc[j])}
              for j,(i,t,m,l,td,n) in enumerate(zip(indices,temperature,modulus,losses,tan,nu))]
    mc_median = None if mc is None else float(np.max(mc)*np.median(mc/np.max(mc)))
    report = {
        "format": SCHEMA, "source": provenance, "modulus_kind": kind, "axis": axis,
        "settings": {"lower": float(lower), "upper": float(upper), "isothermal_temperature_c": temp,
                     "temperature_origin": origin, "density_g_cm3": density_g_cm3, "factor": factor, "R_j_mol_k": R,
                     "estimator": "median_of_pointwise_affine_estimates"},
        "screen": {"status": "review_required" if blockers else "candidate", "blockers": blockers, "warnings": warnings,
                   "minimum_points": MIN_POINTS, "maximum_relative_nu_span": MAX_RELATIVE_SPAN,
                   "relative_nu_span": span, "maximum_tan_delta": float(np.max(tan))},
        "summary": {"n_points": len(points), "observed_axis_range": [float(x[indices[0]]), float(x[indices[-1]])],
                    "temperature_range_c": [float(np.min(temperature)), float(np.max(temperature))],
                    "median_storage_modulus_pa": median_modulus,
                    "median_nu_mol_m3": median_nu, "nu_range_mol_m3": [float(np.min(nu)),max_nu],
                    "median_mc_g_mol": mc_median,
                    "mc_range_g_mol": None if mc is None else [float(np.min(mc)),float(np.max(mc))]},
        "points": points,
        "limitations": LIMITATIONS,
    }
    report["preview_digest"] = _sha(report)
    return report


def _ensure_schema(store):
    _ensure_analysis_schema(store)
    with store._db() as db:
        db.executescript("""
          CREATE TABLE IF NOT EXISTS v2_network_estimates (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL,
            analysis_id TEXT NOT NULL REFERENCES v2_measurement_analyses(id), snapshot_json TEXT NOT NULL
          );
          CREATE TRIGGER IF NOT EXISTS v2_network_estimate_no_update
            BEFORE UPDATE ON v2_network_estimates
            BEGIN SELECT RAISE(ABORT,'Network estimates are immutable'); END;
          CREATE TRIGGER IF NOT EXISTS v2_network_estimate_no_delete
            BEFORE DELETE ON v2_network_estimates
            BEGIN SELECT RAISE(ABORT,'Network estimates are immutable'); END;
        """)


def save_network_estimate(store, name, analysis_id, lower, upper, *, isothermal_temperature_c=None,
                          density_g_cm3=None, expected_preview_digest, physically_confirmed,
                          warnings_acknowledged=False):
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 200:
        raise ValueError("An estimate name of 1–200 characters is required")
    if physically_confirmed is not True:
        raise ValueError("Confirm the rubbery, linear, appropriate modulus and state assumptions")
    report = build_network_estimate(store, analysis_id, lower, upper,
                                    isothermal_temperature_c=isothermal_temperature_c, density_g_cm3=density_g_cm3)
    if expected_preview_digest != report["preview_digest"]:
        raise ValueError("Source or settings changed since preview; inspect again")
    if report["screen"]["status"] != "candidate":
        raise ValueError("Window fails the numerical screen; inspect or choose another measured window")
    if report["screen"]["warnings"] and warnings_acknowledged is not True:
        raise ValueError("Read and acknowledge the displayed warnings")
    report.update(id=_id(), name=name.strip(), created_at=_now(), confirmation={
        "rubbery_linear_state_and_modulus_type_confirmed": True,
        "warnings_acknowledged": bool(warnings_acknowledged),
    })
    _ensure_schema(store)
    with store._db() as db:
        db.execute("INSERT INTO v2_network_estimates VALUES (?,?,?,?,?)",
                   (report["id"],report["name"],report["created_at"],analysis_id,_json(report)))
    return report


def list_network_estimates(store):
    _ensure_schema(store)
    with store._db() as db:
        rows = db.execute("SELECT id,name,created_at,analysis_id FROM v2_network_estimates ORDER BY created_at DESC,id").fetchall()
        return [dict(row) for row in rows]


def get_network_estimate(store, estimate_id):
    _ensure_schema(store)
    with store._db() as db:
        report = json.loads(store._require(db, "v2_network_estimates", estimate_id)["snapshot_json"])
    try:
        source, _, *_ = _load(store, report["source"]["analysis_id"])
    except (ValueError, KeyError) as exc:
        raise IOError("Saved estimate source missing or invalid") from exc
    if _sha(source) != report["source"]["source_digest"]:
        raise IOError("Saved estimate source integrity check failed")
    return report


def estimate_unit_notice(store, report):
    """Notice for an estimate saved before the frequency header was checked. The estimate is unchanged."""
    source, _, kind, *_ = _load(store, report["source"]["analysis_id"])
    units = _unit_evidence(store, source, kind)
    if units and units["status"] in BLOCKING:
        return f"The frequency window of this saved estimate is not verified. {units['message']}"
    return None


def network_estimate_csv(report):
    """One measured point per row, with frozen summary and assumptions."""
    source, settings, summary = report["source"], report["settings"], report["summary"]
    keys = ("analysis_observation_index", "axis_value", "temperature_c", "storage_modulus_pa",
            "loss_modulus_pa", "tan_delta", "apparent_nu_mol_m3", "apparent_mc_g_mol")
    metadata = ("estimate_id","estimate_name","project","sample","specimen","analysis_id","source_sha256",
                "source_digest","source_filename","modulus_kind","axis","factor","R_j_mol_k","density_g_cm3",
                "temperature_origin","window_lower","window_upper","median_nu_mol_m3","median_mc_g_mol",
                "relative_nu_span","conditions_json","config_json","summary_json","screen_json","confirmation_json","limitations_json")
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow((*metadata,*keys))
    prefix = [report["id"],report["name"],source["project_name"],source["sample_name"],source["specimen_label"],
              source["analysis_id"],source["source_sha256"],source["source_digest"],source["source_filename"],
              report["modulus_kind"],report["axis"],settings["factor"],settings["R_j_mol_k"],settings["density_g_cm3"],
              settings["temperature_origin"],settings["lower"],settings["upper"],summary["median_nu_mol_m3"],
              summary["median_mc_g_mol"],report["screen"]["relative_nu_span"],_json(source["measurement_conditions"]),
              _json(source["config"]),_json(summary),_json(report["screen"]),_json(report["confirmation"]),
              _json([*report["limitations"], *([report["unit_notice"]] if report.get("unit_notice") else [])])]
    def safe(v):
        return "'"+v if isinstance(v,str) and v and (v.lstrip().startswith(("=","+","-","@")) or v[0] in "\t\r\n") else v
    for row in report["points"]:
        writer.writerow([safe(v) for v in [*prefix,*(row[k] for k in keys)]])
    return buffer.getvalue().encode("utf-8")
