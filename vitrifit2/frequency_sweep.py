"""Backward-compatible import for the pinned RHEO-01 implementation."""
from .rheology_vendor.kpa_rheology import analyze_frequency_sweep

__all__ = ["analyze_frequency_sweep"]
