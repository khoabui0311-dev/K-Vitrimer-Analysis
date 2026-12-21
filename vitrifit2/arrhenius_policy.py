"""Reuse ANA-OLS-01 only on the compatible REL-KIN-01 mean regression domain."""
from can_relax.vendor import kpa_rel_kinetics
from can_relax.vendor.kpa_rel_kinetics import (
    LEGACY_POLICY, LIMITATIONS, MEAN_POLICY, policy_settings,
    r2_diagnostics, temperature_means, validate_policy,
)
from vitrifit_dma.vendor.kpa_ols import fit_xy


def fit_arrhenius(temps, taus, policy=MEAN_POLICY):
    return kpa_rel_kinetics.fit_arrhenius(temps, taus, policy, ols=fit_xy)
