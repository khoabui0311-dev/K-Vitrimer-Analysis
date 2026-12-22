"""CL-27 TGA mass-loss steps, computed by the pinned Library tool TGA-CORE-01."""
from .vendor.kpa_tga import (  # noqa: F401
    MAX_WINDOWS, MIN_WINDOW_POINTS, STEPS_ALGORITHM_VERSION as ALGORITHM_VERSION,
    STEPS_DEFINITION_ID as DEFINITION_ID, tga_mass_loss_steps,
)
