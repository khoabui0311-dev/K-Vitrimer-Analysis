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

MATERIAL_KINDS = ("dma_storage", "dma_loss", "dma_tan_delta", "dsc_heat_flow",
                  "tensile_engineering", "tensile_true")
DMA_KINDS = MATERIAL_KINDS[:3]
TENSILE_KINDS = MATERIAL_KINDS[-2:]


def list_material_sources(store):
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
               OR (a.algorithm_version='tensile_csv_v1' AND m.technique='Tensile'
                   AND a.method='tensile_test')
            ORDER BY p.name,sa.name,s.label,a.created_at,a.id
        """).fetchall()
    return [dict(r) for r in rows]


def load_material_source(store, analysis_id):
    # Existing stable manifest validates immutable raw file integrity.
    return json.loads(export_sample_analysis_manifest(store,[analysis_id]))["analyses"][0]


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
    if any(s["technique"]!=technique or s["method"]!=method or
           s["algorithm_version"]!=algorithm for s in sources):
        raise ValueError(f"{kind} requires saved {technique} {algorithm} analyses; unsupported versions must be reviewed rather than interpreted silently")
    if len({s["measurement_id"] for s in sources})!=len(sources):
        raise ValueError("Select one saved analysis per measurement in a material panel")
    xs=[]; ys=[]; conversions=[]
    limitations=["Condition metadata is retained in provenance; plotted traces do not establish equivalent experimental conditions."]
    units=[]
    for src in sources:
        r=src["results"]
        if kind in DMA_KINDS:
            key={"dma_storage":"storage_modulus_pa","dma_loss":"loss_modulus_pa","dma_tan_delta":"tan_delta"}[kind]
            x,y=_series_arrays(r.get("temperature_c"),r.get(key))
            if np.any(np.diff(x)<=0):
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
            if np.any(np.diff(x)<=0):
                raise ValueError("Legacy DSC source must be a strictly increasing heating segment")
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
            "conversions":conversions,"limitations":limitations}
