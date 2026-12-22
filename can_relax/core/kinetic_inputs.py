"""Pinned-run eligibility, including legacy reason text (REL-KIN-01)."""
from can_relax.vendor.kpa_rel_kinetics import (
    LEGACY_OUTSIDE_WINDOW, TAU_OUTSIDE_WINDOW, eligibility_for_sample,
    kinetic_inputs, no_eligible_message, require_unique_curves,
)
