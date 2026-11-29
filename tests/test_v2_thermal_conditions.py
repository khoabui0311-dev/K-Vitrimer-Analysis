"""CL-13: explicitly user-declared thermal measurement conditions (synthetic data only).

Conditions are metadata pinned in the immutable workspace config. They are never inferred,
defaulted, retrofilled or inherited, and they never change a computed value.
"""
import json

import numpy as np
import pytest

from vitrifit2.persistence import VitriFitStore, _json
from vitrifit2.sample_profile import create_measurement, create_specimen
from vitrifit2.thermal_workflow import (
    CONDITIONS_VERSION, DEFORMATION_MODES, attach_thermal_workspace_file,
    create_thermal_workspace_analysis, get_thermal_workspace_analysis,
    list_thermal_workspace_analyses, verify_thermal_workspace_analysis,
)

DMA_COLS = {"temperature_c": "T", "storage_modulus": "Ep", "loss_modulus": "Epp"}
DSC_COLS = {"temperature_c": "T", "heat_flow": "q"}
DMA_WINDOW = {"row_start": 0, "row_end": 120, "direction": "heating"}
DSC_WINDOW = {"row_start": 0, "row_end": 119, "direction": "heating"}
MID = {"pre": {"row_start": 5, "row_end": 50}, "post": {"row_start": 110, "row_end": 118}}
DMA_FULL = {"heating_rate_c_min": 3, "frequency_hz": 1.0, "strain_amplitude_percent": 0.1,
            "deformation_mode": "tension"}


@pytest.fixture
def lab(tmp_path):
    store = VitriFitStore(tmp_path / "data")
    sample = store.create_sample(store.create_project("P"), "SYN-A")
    specimen = create_specimen(store, sample, "film")
    dma = create_measurement(store, specimen, "DMA", "temperature_ramp")
    dsc = create_measurement(store, specimen, "DSC", "calorimetry")
    t = np.arange(30.0, 151.0)
    ep = 10 ** (9 - 2.5 / (1 + np.exp(-(t - 110) / 4)))
    epp = ep * (0.02 + 0.5 * np.exp(-((t - 112) / 6) ** 2))
    dma_raw = ("T,Ep,Epp\n" + "".join(f"{float(a)!r},{float(b)!r},{float(c)!r}\n" for a, b, c in zip(t, ep, epp))).encode()
    ts = np.arange(20.0, 140.0)
    q = 1.0 + 0.002 * ts + 0.6 / (1 + np.exp(-(ts - 78.3) / 2.0))
    dsc_raw = ("T,q\n" + "".join(f"{float(a)!r},{float(b)!r}\n" for a, b in zip(ts, q))).encode()
    fd = attach_thermal_workspace_file(store, dma, "dma.csv", dma_raw)
    fs = attach_thermal_workspace_file(store, dsc, "dsc.csv", dsc_raw)
    return store, dma, dsc, fd["file_id"], fs["file_id"], tmp_path


def dma_create(store, dma, fid, **kw):
    return create_thermal_workspace_analysis(store, dma, fid, columns=DMA_COLS, reversal_threshold_c=5,
                                             window=DMA_WINDOW, modulus_unit="Pa", **kw)


def dsc_create(store, dsc, fid, **kw):
    return create_thermal_workspace_analysis(store, dsc, fid, columns=DSC_COLS, reversal_threshold_c=5,
                                             window=DSC_WINDOW, heat_flow_unit="mW", scan_rate_c_min=10,
                                             midpoint_windows=MID, **kw)


def n_records(store, *mids):
    return sum(len(list_thermal_workspace_analyses(store, m)) for m in mids)


# ------------------------------------------------------------------ absent = unknown, shape unchanged
def test_omitted_conditions_keep_the_exact_historical_config_shape(lab):
    store, dma, dsc, fd, fs, _ = lab
    a = dma_create(store, dma, fd)
    b = dsc_create(store, dsc, fs)
    for rec in (a, b):
        assert "measurement_conditions" not in rec["config"]
        assert verify_thermal_workspace_analysis(store, rec["analysis_id"])["reproduced"] is True
    # DSC's existing scan_rate_c_min is untouched and is not duplicated into conditions
    assert b["config"]["scan_rate_c_min"] == 10


def test_full_dma_declaration_is_stored_canonically_and_does_not_change_results(lab):
    store, dma, _, fd, _, tmp = lab
    plain = dma_create(store, dma, fd)
    full = dma_create(store, dma, fd, measurement_conditions=DMA_FULL)
    c = full["config"]["measurement_conditions"]
    assert c == {"version": CONDITIONS_VERSION, "source": "user_declared", "heating_rate_c_min": 3.0,
                 "frequency_hz": 1.0, "strain_amplitude_percent": 0.1, "deformation_mode": "tension"}
    assert isinstance(c["heating_rate_c_min"], float)          # 3 and 3.0 are one canonical value
    assert full["results"] == plain["results"]                  # metadata only
    assert verify_thermal_workspace_analysis(store, full["analysis_id"])["reproduced"] is True
    assert get_thermal_workspace_analysis(VitriFitStore(tmp / "data"), full["analysis_id"]) == full


def test_partial_declaration_stores_only_declared_fields(lab):
    store, dma, _, fd, _, _ = lab
    a = dma_create(store, dma, fd, measurement_conditions={"frequency_hz": 10})
    c = a["config"]["measurement_conditions"]
    assert c == {"version": CONDITIONS_VERSION, "source": "user_declared", "frequency_hz": 10.0}
    for unknown in ("heating_rate_c_min", "strain_amplitude_percent", "deformation_mode"):
        assert unknown not in c                                  # never filled with a default or None


@pytest.mark.parametrize("cycle", [1, 2, 3, 7])
def test_dsc_heating_cycle_is_stored_exactly(lab, cycle):
    store, _, dsc, _, fs, _ = lab
    a = dsc_create(store, dsc, fs, measurement_conditions={"heating_cycle": cycle})
    assert a["config"]["measurement_conditions"]["heating_cycle"] == cycle
    assert type(a["config"]["measurement_conditions"]["heating_cycle"]) is int
    assert verify_thermal_workspace_analysis(store, a["analysis_id"])["reproduced"] is True


def test_cycle_two_and_three_records_differ_only_in_declared_cycle(lab):
    store, _, dsc, _, fs, _ = lab
    c2 = dsc_create(store, dsc, fs, measurement_conditions={"heating_cycle": 2})
    c3 = dsc_create(store, dsc, fs, measurement_conditions={"heating_cycle": 3})
    assert c2["results"] == c3["results"]
    assert c2["config"]["measurement_conditions"] != c3["config"]["measurement_conditions"]
    assert {k: v for k, v in c2["config"].items() if k != "measurement_conditions"} == \
        {k: v for k, v in c3["config"].items() if k != "measurement_conditions"}


@pytest.mark.parametrize("mode", DEFORMATION_MODES)
def test_every_listed_deformation_mode_is_accepted(lab, mode):
    store, dma, _, fd, _, _ = lab
    a = dma_create(store, dma, fd, measurement_conditions={"deformation_mode": mode})
    assert a["config"]["measurement_conditions"]["deformation_mode"] == mode


# ------------------------------------------------------------------ refusals leave no record
BAD_NUMBERS = [0, -1, -0.5, True, False, None, "1", float("nan"), float("inf"), float("-inf"), [1], {"v": 1},
               10 ** 400, -(10 ** 400)]  # finite JSON integers that overflow float (review 7263122317)


@pytest.mark.parametrize("field", ["heating_rate_c_min", "frequency_hz", "strain_amplitude_percent"])
@pytest.mark.parametrize("value", BAD_NUMBERS)
def test_dma_numeric_conditions_must_be_finite_positive_non_boolean(lab, field, value):
    store, dma, dsc, fd, _, _ = lab
    with pytest.raises(ValueError, match=field):
        dma_create(store, dma, fd, measurement_conditions={field: value})
    assert n_records(store, dma, dsc) == 0


@pytest.mark.parametrize("mode", ["Tension", "tensile", "", " shear", None, 1, True, "film"])
def test_unlisted_deformation_mode_is_refused(lab, mode):
    store, dma, dsc, fd, _, _ = lab
    with pytest.raises(ValueError, match="deformation_mode"):
        dma_create(store, dma, fd, measurement_conditions={"deformation_mode": mode})
    assert n_records(store, dma, dsc) == 0


@pytest.mark.parametrize("cycle", [0, -1, 2.0, 2.5, True, False, "2", None, float("nan")])
def test_invalid_heating_cycle_is_refused(lab, cycle):
    store, dma, dsc, _, fs, _ = lab
    with pytest.raises(ValueError, match="heating_cycle"):
        dsc_create(store, dsc, fs, measurement_conditions={"heating_cycle": cycle})
    assert n_records(store, dma, dsc) == 0


@pytest.mark.parametrize("field", ["heating_cycle", "scan_rate_c_min", "temperature_unit", "Frequency_Hz"])
def test_dsc_or_unknown_fields_are_refused_on_dma(lab, field):
    store, dma, dsc, fd, _, _ = lab
    with pytest.raises(ValueError, match="do not apply"):
        dma_create(store, dma, fd, measurement_conditions={"frequency_hz": 1, field: 2})
    assert n_records(store, dma, dsc) == 0


@pytest.mark.parametrize("field", ["heating_rate_c_min", "frequency_hz", "strain_amplitude_percent",
                                   "deformation_mode", "temperature_unit", "cycle"])
def test_dma_or_unknown_fields_are_refused_on_dsc(lab, field):
    store, dma, dsc, _, fs, _ = lab
    with pytest.raises(ValueError, match="do not apply"):
        dsc_create(store, dsc, fs, measurement_conditions={"heating_cycle": 2, field: 1})
    assert n_records(store, dma, dsc) == 0


@pytest.mark.parametrize("cond", [None, {}, [], "heating_cycle=2", 2])
def test_empty_null_or_non_object_declaration_is_refused(lab, cond):
    store, dma, dsc, _, fs, _ = lab
    with pytest.raises(ValueError, match="measurement_conditions"):
        dsc_create(store, dsc, fs, measurement_conditions=cond)
    assert n_records(store, dma, dsc) == 0


# ------------------------------------------------------------------ revisions never inherit
def test_revision_does_not_inherit_conditions_and_parent_is_unchanged(lab):
    store, dma, _, fd, _, _ = lab
    parent = dma_create(store, dma, fd, measurement_conditions=DMA_FULL)
    child = dma_create(store, dma, fd, parent_id=parent["analysis_id"])
    assert "measurement_conditions" not in child["config"]           # unknown, not copied
    redeclared = dma_create(store, dma, fd, parent_id=parent["analysis_id"],
                            measurement_conditions={"frequency_hz": 10})
    assert redeclared["config"]["measurement_conditions"]["frequency_hz"] == 10.0
    assert "deformation_mode" not in redeclared["config"]["measurement_conditions"]
    assert get_thermal_workspace_analysis(store, parent["analysis_id"]) == parent


def test_conditions_combine_with_a_declared_temperature_unit(lab):
    store, _, dsc, _, fs, _ = lab
    a = dsc_create(store, dsc, fs, temperature_unit="C", measurement_conditions={"heating_cycle": 2})
    assert a["config"]["temperature_unit"] == "C" and a["config"]["measurement_conditions"]["heating_cycle"] == 2
    assert verify_thermal_workspace_analysis(store, a["analysis_id"])["reproduced"] is True


# ------------------------------------------------------------------ stored declaration is re-checked
def _tamper(store, aid, mutate):
    """Bypass the immutability trigger only to simulate a corrupted/forged store."""
    with store._db() as db:
        cfg = json.loads(db.execute("SELECT config_json FROM v2_thermal_workspace_analyses WHERE id=?",
                                    (aid,)).fetchone()[0])
        mutate(cfg)
        db.execute("DROP TRIGGER v2_thermal_ws_no_update")
        db.execute("UPDATE v2_thermal_workspace_analyses SET config_json=? WHERE id=?", (_json(cfg), aid))


@pytest.mark.parametrize("mutate", [
    lambda c: c["measurement_conditions"].update(frequency_hz=-1.0),
    lambda c: c["measurement_conditions"].update(heating_cycle=2),
    lambda c: c["measurement_conditions"].update(version="thermal_conditions_v0"),
    lambda c: c["measurement_conditions"].pop("source"),
    lambda c: c["measurement_conditions"].update(frequency_hz=1),           # non-canonical int
    lambda c: c.update(measurement_conditions={"version": CONDITIONS_VERSION, "source": "user_declared"}),
    lambda c: c.update(measurement_conditions="1 Hz"),
], ids=["negative", "wrong_method_field", "version", "no_source", "non_canonical", "empty", "string"])
def test_verify_refuses_an_invalid_or_non_canonical_stored_declaration(lab, mutate):
    store, dma, _, fd, _, _ = lab
    a = dma_create(store, dma, fd, measurement_conditions=DMA_FULL)
    _tamper(store, a["analysis_id"], mutate)
    with pytest.raises(ValueError, match="(?i)measurement.conditions|frequency|apply"):
        verify_thermal_workspace_analysis(store, a["analysis_id"])


def test_api_model_passes_conditions_through_without_coercion():
    pytest.importorskip("fastapi")
    from vitrifit2.sample_api import ThermalWorkspaceInput
    base = {"file_id": "f", "columns": DSC_COLS, "reversal_threshold_c": 5, "window": DSC_WINDOW}
    omitted = ThermalWorkspaceInput.model_validate(base)
    assert "measurement_conditions" not in omitted.model_fields_set
    given = ThermalWorkspaceInput.model_validate({**base, "measurement_conditions": {"heating_cycle": "2"}})
    assert given.measurement_conditions == {"heating_cycle": "2"}      # string kept; the workflow refuses it


@pytest.mark.parametrize("field", ["heating_rate_c_min", "frequency_hz", "strain_amplitude_percent"])
def test_overflowing_integer_is_a_validation_error_not_an_overflow(lab, field):
    """Review 7263122317: 10**400 raised OverflowError (HTTP 500); it must be a ValueError (422)."""
    store, dma, dsc, fd, _, _ = lab
    with pytest.raises(ValueError, match=field) as info:
        dma_create(store, dma, fd, measurement_conditions={field: 10 ** 400})
    assert not isinstance(info.value, OverflowError)
    assert n_records(store, dma, dsc) == 0
    ok = dma_create(store, dma, fd, measurement_conditions={field: 10 ** 300})   # large but representable
    assert ok["config"]["measurement_conditions"][field] == 1e300


def test_api_refuses_overflowing_condition_with_422_and_writes_nothing(lab):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient
    import vitrifit2.sample_api as sample_api
    from vitrifit2.api import app                      # the real app, with its ValueError -> 422 handler
    store, dma, dsc, fd, _, _ = lab
    body = ('{"file_id": "%s", "columns": %s, "reversal_threshold_c": 5, "window": %s, "modulus_unit": "Pa", '
            '"measurement_conditions": {"frequency_hz": 1%s}}' % (fd, json.dumps(DMA_COLS), json.dumps(DMA_WINDOW), "0" * 400))
    app.dependency_overrides[sample_api.store_dependency] = lambda: store
    try:
        resp = TestClient(app, raise_server_exceptions=False).post(
            f"/api/v2/measurements/{dma}/thermal/workspace/analyses", content=body,
            headers={"content-type": "application/json"})
    finally:
        app.dependency_overrides.pop(sample_api.store_dependency, None)
    assert resp.status_code == 422, resp.text
    assert "frequency_hz" in resp.text
    assert n_records(store, dma, dsc) == 0
