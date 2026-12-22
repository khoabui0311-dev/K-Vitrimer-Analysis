"""Backward-compatible import for the pinned RHEO-01 implementation."""
from .rheology_vendor.kpa_rheology import assess_lvr_compatibility

__all__ = ["assess_lvr_compatibility"]
