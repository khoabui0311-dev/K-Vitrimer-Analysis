"""Synthetic sample-profile CSV and KPA integration contracts."""
import hashlib
import json

import pytest

from tests.out_of_band import edited_outside_the_app
from vitrifit2.persistence import VitriFitStore
from vitrifit2.rheology_history import check_frequency_sweep_lvr, reanalyze_rheology_file
from vitrifit2.rheology_manifest import build_rheology_manifest
from vitrifit2.rheology_vendor import ENGINE
from vitrifit2.rheology_workflow import analyze_rheology_csv, get_rheology_analysis
from vitrifit2.sample_profile import create_measurement, create_specimen, get_measurement_file


CONDITIONS = {"temperature_c": 40, "frequency_hz": 1,
              "geometry_id": "plate", "material_state_id": "cured"}
AMPLITUDE = (b"strain_fraction,Gp_kPa,Gpp_kPa\n"
             b".002,.90,.14\n.001,.99,.13\n.0005,1,.12\n.0004,1,.11\n"
             b".0003,1,.10\n.0002,1,.09\n.0001,1,.08\n")


@pytest.fixture
def specimen(tmp_path):
    store = VitriFitStore(tmp_path)
    sample = store.create_sample(store.create_project("Rheology"), "Synthetic")
    return store, create_specimen(store, sample, "A")


def amplitude(store, specimen_id, *, loss=True, **conditions):
    mid = create_measurement(store, specimen_id, "Rheology", "amplitude_sweep",
                             {**CONDITIONS, **conditions})
    columns = {"strain_percent": "strain_fraction", "storage_modulus": "Gp_kPa"}
    if loss:
        columns["loss_modulus"] = "Gpp_kPa"
    return analyze_rheology_csv(store, mid, "a.csv", AMPLITUDE, method="amplitude_sweep",
                                columns=columns, modulus_unit="kPa", strain_unit="fraction")


def frequency(store, specimen_id, /, **conditions):
    mid = create_measurement(store, specimen_id, "Rheology", "frequency_sweep",
                             {**CONDITIONS, "strain_percent": .05, **conditions})
    raw = (b'omega_rad_s,Gp,Gpp,note\r\n62.83185307179586,1500,300,"line 1\r\nline 2"\r\n'
           b'\r\n6.283185307179586,1000,200,ok\r\n')
    return analyze_rheology_csv(
        store, mid, "f.csv", raw, method="frequency_sweep",
        columns={"frequency": "omega_rad_s", "storage_modulus": "Gp", "loss_modulus": "Gpp"},
        frequency_unit="rad/s", modulus_unit="Pa")


@pytest.mark.parametrize("loss", [True, False])
def test_original_order_optional_loss_and_immutable_reanalysis(specimen, loss):
    store, sid = specimen
    aid = amplitude(store, sid, loss=loss)
    original = get_rheology_analysis(store, aid)
    obs = original["results"]["observations"]
    assert obs["source_rows"] == list(range(2, 9))
    assert obs["strain_percent"] == pytest.approx([.2, .1, .05, .04, .03, .02, .01])
    assert obs["storage_modulus_pa"] == pytest.approx([900, 990, 1000, 1000, 1000, 1000, 1000])
    if loss:
        assert obs["loss_modulus_pa"] == pytest.approx([140, 130, 120, 110, 100, 90, 80])
    else:
        assert "loss_modulus_pa" not in obs
    assert original["results"]["first_departure_strain_percent"] == pytest.approx(.2)
    new_id = reanalyze_rheology_file(store, aid, departure_fraction=.15)
    reopened = VitriFitStore(store.root)
    assert get_rheology_analysis(reopened, aid) == original
    new = get_rheology_analysis(reopened, new_id)
    assert new["results"]["observations"] == obs
    assert new["config"]["parent_analysis_id"] == aid
    assert new["file_id"] == original["file_id"]
    assert get_measurement_file(reopened, new["file_id"]) == AMPLITUDE
    manifest = build_rheology_manifest(reopened, [aid, new_id], include_results=False)
    for entry in manifest["analyses"]:
        assert entry["raw_file_sha256"] == hashlib.sha256(AMPLITUDE).hexdigest()
        assert entry["analysis_configuration"]["engine"] == ENGINE


@pytest.mark.parametrize("legacy", [False, True])
def test_single_measured_frequency_preserves_file_lines(specimen, legacy):
    store, sid = specimen
    fid, aid = frequency(store, sid), amplitude(store, sid)
    results = get_rheology_analysis(store, fid)["results"]
    assert results["frequency_hz"] == pytest.approx([1, 10])
    assert results["source_rows"] == [5, 2]
    if legacy:
        # Simulate the angular-frequency-only records produced before RHEO-01.
        del results["frequency_hz"]
        with store._db() as db, edited_outside_the_app(db, "v2_measurement_analyses"):
            db.execute("UPDATE v2_measurement_analyses SET results_json=? WHERE id=?",
                       (json.dumps(results), fid))
    evidence = check_frequency_sweep_lvr(store, fid, aid)
    assert evidence["status"] == "verified_oscillatory_lvr"
    assert evidence["source_row"] == 5
    assert evidence["whole_frequency_sweep_verified"] is False
    assert evidence["step_strain_verified"] is False


@pytest.mark.parametrize("freq,amp", [
    ({"frequency_hz": 5}, {"frequency_hz": 5}),
    ({}, {"frequency_hz": 1.001}),
    ({"temperature_c": 40.1}, {}),
    ({"experiment_mode": "step_shear"}, {}),
    ({}, {"mode": "step_shear"}),
    ({}, {"lvr_mode": "step_shear"}),
    ({"specimen_id": "different"}, {}),
])
def test_explicit_mismatches_cannot_verify_even_with_legacy_tolerances(specimen, freq, amp):
    store, sid = specimen
    evidence = check_frequency_sweep_lvr(
        store, frequency(store, sid, **freq), amplitude(store, sid, **amp),
        temperature_tolerance_c=.5, frequency_relative_tolerance=.01)
    assert evidence["status"] == "not_directly_verified"
    assert evidence["supporting_oscillatory_evidence"] is False
    assert evidence["whole_frequency_sweep_verified"] is False
    assert evidence["step_strain_verified"] is False
