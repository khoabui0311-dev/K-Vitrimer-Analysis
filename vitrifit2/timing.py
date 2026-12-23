"""Original row positions for measured intervals, independent of fit sampling."""
from can_relax.vendor.kpa_rel_crossings import THRESHOLDS, observed_crossing, validate_indices


def retained_indices(revision):
    mask = revision["mask"]
    indices = revision.get("raw_indices", range(len(revision["time_s"])))
    validate_indices(indices, len(mask))
    return [indices[i] for i, keep in enumerate(mask) if keep]


def one_over_e(indices, times, moduli):
    return observed_crossing(indices, times.tolist(), moduli.tolist(), THRESHOLDS["one_over_e"][0])
