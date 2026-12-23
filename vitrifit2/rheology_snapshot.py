"""Check Figure Studio traces against frozen workbook rheology revisions."""

# The trace uses canonical values. Unit and log-axis changes are rendered by
# snapshot_panel, so a change in display settings never changes this comparison.
_SIGNALS = {
    "storage_modulus_pa": ("Storage modulus", "Pa"),
    "loss_modulus_pa": ("Loss modulus", "Pa"),
    "complex_modulus_pa": ("Complex modulus magnitude", "Pa"),
    "tan_delta": ("Loss factor", "1"),
    "complex_viscosity_pa_s": ("Complex viscosity magnitude", "Pa·s"),
}
_X = {"rad/s": "Frequency", "%": "Strain amplitude", "Pa": "Stress amplitude"}
_CANONICAL_X = {"Hz": "rad/s", "rad/s": "rad/s", "%": "%", "fraction": "%", "Pa": "Pa", "kPa": "Pa", "MPa": "Pa"}
QUICK_NOTE = "Quick Analysis curve. Not checked against a saved revision."
_SOURCE = ("dataset_id", "dataset_sha256", "source_sha256", "workbook_id", "sample_id",
           "sample_name", "title", "digest", "config", "engine", "selection_sha256")


def _coordinates(result, signal):
    rows, xs, ys = [], [], []
    gaps = {tuple(pair) for pair in result.get("masked_brackets", [])}
    for row, x, y in zip(result["source_rows"], result["x"], result[signal], strict=True):
        if rows and (rows[-1], row) in gaps:
            # One explicit path break. Repeat the left boundary row as its
            # identity, never assign an invented coordinate to an excluded row.
            rows.append(rows[-1])
            xs.append(None)
            ys.append(None)
        rows.append(row)
        xs.append(x)
        ys.append(y)
    return rows, xs, ys


def _check_labels(trace, signal, x_unit):
    if ((trace["xQuantity"], trace["xUnit"]) != (_X.get(x_unit), x_unit)
            or (trace["yQuantity"], trace["yUnit"]) != _SIGNALS[signal]):
        raise ValueError("Figure coordinates differ from the saved rheology result")


def verify_curve(store, trace, cache):
    """Saving a sourced plot checks its actual revision, including hidden curves."""
    pin = trace["pin"]
    key = pin.get("rheology_id")
    signal = pin.get("signal")
    if (set(pin) != {*_SOURCE, "rheology_id", "signal"}
            or not isinstance(signal, str) or signal not in _SIGNALS):
        raise ValueError("Invalid rheology plot source")
    if key is None:
        # A Quick Analysis snapshot has no stored result to compare. It must not
        # claim a project source, and its signal keeps the canonical units.
        if pin["dataset_id"] is not None or pin["sample_id"] is not None or pin["sample_name"]:
            raise ValueError("Missing rheology revision for a project source")
        config = pin["config"]
        unit = config.get("x_unit") if isinstance(config, dict) else None
        _check_labels(trace, signal, _CANONICAL_X.get(unit) if isinstance(unit, str) else None)
        return
    if not isinstance(key, str) or not key or not pin["dataset_id"]:
        raise ValueError("Missing rheology revision or dataset")
    if key not in cache:
        from .numeric_rheology import get_run
        cache[key] = get_run(store, key)
    saved = cache[key]
    result = saved["results"]
    if (key != saved["id"] or any(pin[k] != saved[k] for k in _SOURCE)
            or signal not in result):
        raise ValueError("Figure does not match the saved rheology revision")
    _check_labels(trace, signal, result["x_unit"])
    if (trace["rows"], trace["x"], trace["y"]) != _coordinates(result, signal):
        raise ValueError("Figure coordinates differ from the saved rheology result")


def publication_advisory(fig, width_cm):
    """Check the live composition, without treating screen DPI as print DPI."""
    from vitrifit_dma.vendor.kpa_journal_preflight import preflight

    # An illustrative manuscript profile, independent of the chosen preset.
    # This profile draws the canvas before inspecting visible text and lines.
    profile = {"journal": "acs-ami", "stage": "manuscript",
               "column": "single" if width_cm <= 8.5 else "double"}
    return {**profile, "advisory_only": True, "checks": preflight(fig, **profile)}
