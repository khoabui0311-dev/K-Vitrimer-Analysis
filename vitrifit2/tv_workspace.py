"""Explicit manual-input Maxwell-equivalent threshold calculator.

No saved fit is inferred or modified. Every input is user-declared and the
response includes the complete request; this is not a measurement of Tv.
"""
from typing import Literal
from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat

from .maxwell_equivalent_threshold import maxwell_equivalent_threshold

router = APIRouter(prefix="/api/tv", tags=["Vitrimer threshold"])
CORE_HEAD = "28b62a9e4b6b7835c6ab9ec0a013e7582e2e8e36"


class MaxwellRow(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    temperature_c: StrictFloat
    tau_s: StrictFloat
    modulus: StrictFloat


class MaxwellRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    rows: list[MaxwellRow] = Field(min_length=3, max_length=64)
    modulus_unit: Literal["Pa", "MPa"]
    modulus_kind: Literal["shear", "tensile"]
    modulus_source: Literal["loading_origin_amplitude", "declared_storage_modulus_proxy"]
    tensile_to_shear: Literal["isotropic_incompressible_E_over_3"] | None
    complete_relaxation_assumed: StrictBool
    time_unit: Literal["s"]
    source_model: Literal["Maxwell"]
    threshold_pa_s: StrictFloat
    allow_extrapolation: StrictBool
    glass_transition_c: StrictFloat | None


@router.post("/maxwell-equivalent")
def maxwell_threshold(req: MaxwellRequest):
    declared = req.model_dump()
    rows = declared.pop("rows")
    result = maxwell_equivalent_threshold(
        [r["temperature_c"] for r in rows], [r["tau_s"] for r in rows],
        moduli=[r["modulus"] for r in rows], **declared)
    return {
        "schema": "manual-maxwell-threshold-v1",
        "source": "user_declared_manual_inputs_no_saved_fit_verification",
        "core_head": CORE_HEAD,
        "core_blob": "d19a929793152c24ef5bacf977d8177b30c1e60f",
        "inputs": req.model_dump(),
        "result": result,
    }
