"""Read-only publication adapter for existing immutable specimen analyses.

The thermal and tensile workflows own scientific computation. This module
only converts known units and selects stored observations, without fitting,
sorting, inventing transitions or altering scientific records.
"""
from __future__ import annotations

import json

import numpy as np

from .rheology_workflow import _ensure_analysis_schema
from .sample_manifest import export_sample_analysis_manifest
from .thermal_analysis import WORKSPACE_ALGORITHM
from .thermal_workflow import _ensure_workspace_schema, get_thermal_workspace_analysis

# Tagged references are intentionally not bare legacy analysis IDs. Older
# runtimes fail on an unknown reference rather than silently omit a trace.
WORKSPACE_SOURCE_PREFIX = "thermal_workspace_v1:"

MATERIAL_KINDS = ("dma_storage", "dma_loss", "dma_tan_delta", "dsc_heat_flow",
                  "tensile_engineering", "tensile_true")
DMA_KINDS = MATERIAL_KINDS[:3]
TENSILE_KINDS = MATERIAL_KINDS[-2:]


def list_material_sources(store, *, include_workspace=False):
    """Return metadata only; raw integrity is checked on selected exports."""
    _ensure_analysis_schema(store)
    with store._db() as db:
        rows = db.execute("""
            SELECT a.id AS analysis_id,a.method,a.algorithm_version,a.created_at,
                   m.id AS measurement_id,m.technique,s.label AS specimen_label,s.id AS specimen_id,
                   sa.id AS sample_id,sa.name AS sample_name,p.name AS project_name,
                   f.filename AS source_filename
            FROM v2_measurement_analyses a
            JOIN v2_measurements m ON m.id=a.measurement_id
            JOIN v2_specimens s ON s.id=m.specimen_id
            JOIN samples sa ON sa.id=s.sample_id
            JOIN projects p ON p.id=sa.project_id
            JOIN v2_measurement_files f ON f.id=a.file_id
            WHERE (a.algorithm_version='thermal_csv_v1' AND
                   ((m.technique='DMA' AND a.method='temperature_ramp') OR
                    (m.technique='DSC' AND a.method='calorimetry')))
               OR (a.algorithm_version IN ('tensile_csv_v1','tensile_csv_studio_compat_v2') AND m.technique='Tensile'
                   AND a.method='tensile_test')
            ORDER BY p.name,sa.name,s.label,a.created_at,a.id
        """).fetchall()
    legacy = [dict(r) for r in rows]
    if not include_workspace:
        # Material Matrix still has legacy-only quantitative semantics.
        return legacy
    _ensure_workspace_schema(store)
    with store._db() as db:
        guided = db.execute("""
            SELECT a.id AS workspace_analysis_id,a.method,a.algorithm_version,a.created_at,
                   a.label,a.parent_id,a.config_json,
                   m.id AS measurement_id,m.technique,s.label AS specimen_label,s.id AS specimen_id,
                   sa.id AS sample_id,sa.name AS sample_name,p.name AS project_name,
                   f.filename AS source_filename
            FROM v2_thermal_workspace_analyses a
            JOIN v2_measurements m ON m.id=a.measurement_id
            JOIN v2_specimens s ON s.id=m.specimen_id
            JOIN samples sa ON sa.id=s.sample_id
            JOIN projects p ON p.id=sa.project_id
            JOIN v2_measurement_files f ON f.id=a.file_id
            WHERE a.algorithm_version=? AND f.measurement_id=m.id AND
                  ((m.technique='DMA' AND a.method='temperature_ramp') OR
                   (m.technique='DSC' AND a.method='calorimetry'))
                  AND m.method=a.method
            ORDER BY p.name,sa.name,s.label,a.created_at,a.id
        """, (WORKSPACE_ALGORITHM,)).fetchall()
    for row in guided:
        item = dict(row)
        config = json.loads(item.pop("config_json"))
        item.update(analysis_id=WORKSPACE_SOURCE_PREFIX + item["workspace_analysis_id"],
                    window=config["window"], sheet=config.get("layout", {}).get("sheet"))
        legacy.append(item)
    return legacy


def load_material_source(store, analysis_id):
    if not analysis_id.startswith(WORKSPACE_SOURCE_PREFIX):
        # Never try a guided table lookup for an untagged/legacy reference.
        return json.loads(export_sample_analysis_manifest(store,[analysis_id]))["analyses"][0]
    workspace_id = analysis_id[len(WORKSPACE_SOURCE_PREFIX):]
    record = get_thermal_workspace_analysis(store, workspace_id)  # verifies original bytes
    with store._db() as db:
        file = store._require(db, "v2_measurement_files", record["file_id"])
        measurement = store._require(db, "v2_measurements", record["measurement_id"])
        specimen = store._require(db, "v2_specimens", measurement["specimen_id"])
        sample = store._require(db, "samples", specimen["sample_id"])
        project = store._require(db, "projects", sample["project_id"])
    method = record["method"]
    schemas = ({"thermal-dma-window-1"} if method == "temperature_ramp" else
               {"thermal-dsc-window-1", "thermal-dsc-window-2"} if method == "calorimetry" else set())
    result = record["results"]
    if (record["algorithm_version"] != WORKSPACE_ALGORITHM or result.get("schema") not in schemas
            or file["measurement_id"] != measurement["id"] or measurement["method"] != method
            or measurement["technique"] != ("DMA" if method == "temperature_ramp" else "DSC")):
        raise ValueError("Unsupported or inconsistent guided thermal source")
    window = result.get("window", {})
    config_window = record["config"]["window"]
    if any(window.get(k) != config_window[k] for k in ("row_start", "row_end", "direction")):
        raise ValueError("Inconsistent saved thermal window")
    a,b = window["row_start"],window["row_end"]
    n = window["n_points"]
    lines = result.get("csv_line", [])
    if (type(a) is not int or type(b) is not int or not 0 <= a < b
            or window["direction"] not in ("heating", "cooling") or n != b-a+1
            or n != len(result.get("temperature_c", [])) or n != len(lines)
            or n != len(result.get("row_index", []))
            or any(v != a+i for i,v in enumerate(result["row_index"]))
            or any(type(v) is not int or v < 1 for v in lines)
            or any(x >= y for x,y in zip(lines,lines[1:]))
            or lines[0] != window["csv_line_first"] or lines[-1] != window["csv_line_last"]):
        raise ValueError("Inconsistent saved thermal row provenance")
    return {
        "analysis_id": analysis_id, "workspace_analysis_id": workspace_id,
        "algorithm_version": record["algorithm_version"], "method": method,
        "created_at": record["created_at"], "label": record["label"], "parent_id": record["parent_id"],
        "config": record["config"], "window": window, "physical_rows": lines,
        "project_id": project["id"], "project_name": project["name"],
        "sample_id": sample["id"], "sample_name": sample["name"],
        "specimen_id": specimen["id"], "specimen_label": specimen["label"],
        "specimen_metadata": json.loads(specimen["metadata_json"]),
        "measurement_id": measurement["id"], "technique": measurement["technique"],
        "measurement_method": measurement["method"],
        "measurement_conditions": json.loads(measurement["conditions_json"]),
        "source_file_id": file["id"], "source_filename": file["filename"],
        "source_sha256": record["source_sha256"], "source_byte_count": file["byte_count"],
        "results": result,
    }


def _series_arrays(x,y):
    if x is None or y is None:
        raise ValueError("Requested observations are unavailable in this saved analysis")
    x,y=np.asarray(x,dtype=float),np.asarray(y,dtype=float)
    if (x.ndim!=1 or x.shape!=y.shape or len(x)<4
            or not np.all(np.isfinite(x)) or not np.all(np.isfinite(y))):
        raise ValueError("Publication requires at least four finite paired observations")
    return x,y


def material_panel(kind,sources,yscale="auto"):
    """Return converted coordinate values, axis labels and explicit limitations."""
    if kind not in MATERIAL_KINDS or yscale not in ("auto","linear","log"):
        raise ValueError("Unsupported material panel or scale")
    technique=("DMA" if kind in DMA_KINDS else "DSC" if kind=="dsc_heat_flow" else "Tensile")
    method={"DMA":"temperature_ramp","DSC":"calorimetry","Tensile":"tensile_test"}[technique]
    algorithm="tensile_csv_v1" if technique=="Tensile" else "thermal_csv_v1"
    supported = {algorithm, "tensile_csv_studio_compat_v2"} if technique=="Tensile" else {algorithm, WORKSPACE_ALGORITHM}
    if any(s["technique"]!=technique or s["method"]!=method or
           s["algorithm_version"] not in supported for s in sources):
        raise ValueError(f"{kind} requires saved {technique} analyses with a supported algorithm; unsupported versions must be reviewed rather than interpreted silently")
    if len({s["measurement_id"] for s in sources})!=len(sources):
        raise ValueError("Select one saved analysis per measurement in a material panel")
    xs=[]; ys=[]; conversions=[]
    limitations=["Condition metadata is retained in provenance; plotted traces do not establish equivalent experimental conditions."]
    units=[]
    for src in sources:
        r=src["results"]
        guided=src["algorithm_version"]==WORKSPACE_ALGORITHM
        if guided:
            limitations.append("Guided thermal window: saved acquisition order, direction and physical source rows are retained; no sorting, interpolation or new transition analysis.")
        if kind in DMA_KINDS:
            key={"dma_storage":"storage_modulus_pa","dma_loss":"loss_modulus_pa","dma_tan_delta":"tan_delta"}[kind]
            x,y=_series_arrays(r.get("temperature_c"),r.get(key))
            if not guided and np.any(np.diff(x)<=0):
                raise ValueError("Legacy thermal source must be a strictly increasing heating segment")
            if np.any(y<0) or (kind=="dma_storage" and np.any(y<=0)):
                raise ValueError("Invalid saved DMA modulus or tan delta")
            if kind!="dma_tan_delta":
                y=y/1e6
                conversions.append({"analysis_id":src["analysis_id"],"from":"Pa","to":"MPa","factor":1e-6})
            else:
                conversions.append({"analysis_id":src["analysis_id"],"from":"dimensionless","to":"dimensionless","factor":1.0})
            ylabel={"dma_storage":"Storage modulus E′ (MPa)","dma_loss":"Loss modulus E″ (MPa)",
                    "dma_tan_delta":r"$\tan\delta$"}[kind]
            xlabel="Temperature (°C)"
        elif kind=="dsc_heat_flow":
            x,y=_series_arrays(r.get("temperature_c"),r.get("heat_flow"))
            sign=-1 if guided and src["window"]["direction"]=="cooling" else 1
            if np.any(sign*np.diff(x)<=0):
                raise ValueError("DSC source must advance strictly in its saved scan direction")
            unit=r.get("heat_flow_unit")
            factor,target={"W":(1000.,"mW"),"mW":(1.,"mW"),"W/g":(1.,"W/g"),
                           "mW/mg":(1.,"W/g")}.get(unit,(None,None))
            if factor is None:
                raise ValueError("Unknown saved heat-flow unit")
            y=y*factor; units.append(target)
            conversions.append({"analysis_id":src["analysis_id"],"from":unit,"to":target,"factor":factor})
            xlabel="Temperature (°C)"; ylabel=f"Heat flow ({target})"
        else:
            engineering=kind=="tensile_engineering"
            sk="engineering_strain" if engineering else "true_strain_estimate"
            tk="engineering_stress_mpa" if engineering else "true_stress_mpa_estimate"
            x,y=_series_arrays(r.get(sk),r.get(tk))
            x=x*100
            conversions.append({"analysis_id":src["analysis_id"],"from":"strain ratio","to":"strain (%)","factor":100.})
            xlabel=("Engineering strain (%)" if engineering else "Estimated true strain (%)")
            ylabel=("Engineering stress (MPa)" if engineering else "Estimated true stress (MPa)")
        if not np.all(np.isfinite(x)) or not np.all(np.isfinite(y)):
            raise ValueError("Unit conversion exceeds numerical range")
        xs.append(x);ys.append(y)
    if kind=="dsc_heat_flow":
        if len(set(units))!=1:
            raise ValueError("Do not overlay absolute heat flow (mW) and mass-normalized heat flow (W/g); use separate panels")
        limitations.append("Recorded heat-flow sign is unchanged; no baseline, Tg onset, enthalpy or mass normalization is inferred. Compare sign convention and heating rate before interpretation.")
    elif kind in DMA_KINDS:
        limitations.append("Observed DMA response at stored test conditions; tan delta peak is not DSC Tg onset.")
    elif kind=="tensile_true":
        limitations.append("True stress and strain are conditional estimates assuming homogeneous incompressible uniaxial deformation; no fracture point inferred.")
    else:
        limitations.append("Engineering stress uses original area; crosshead displacement may not equal local gauge strain. No fracture point inferred.")
    scale=("log" if yscale=="log" or (yscale=="auto" and kind in DMA_KINDS[:2]
                                     and all(np.all(y>0) for y in ys)) else "linear")
    if scale=="log" and any(np.any(y<=0) for y in ys):
        raise ValueError("Log Y axis would hide non-positive measurements; choose Linear or Auto")
    return {"xs":xs,"ys":ys,"xlabel":xlabel,"ylabel":ylabel,"yscale":scale,
            "conversions":conversions,"limitations":list(dict.fromkeys(limitations))}

