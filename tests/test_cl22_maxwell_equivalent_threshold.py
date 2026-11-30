"""CL-22: Maxwell-equivalent G*tau threshold, synthetic data only.

Oracles: the app's own ``can_relax.core.extrapolation.maxwell_equivalent_tv``, hand
arithmetic, and the CL-19 integral viscosity for the single-exponential identity.
"""
from __future__ import annotations

import json
import math

import pytest

from vitrifit2.integral_viscosity import ViscosityError, integral_viscosity, viscosity_threshold_temperature
from vitrifit2.maxwell_equivalent_threshold import (
    QUANTITY_LABEL,
    TENSILE_QUANTITY_LABEL,
    MaxwellEquivalentError,
    maxwell_equivalent_threshold,
)

R = 8.314462618
E = 90e3
T_C = [130.0, 140.0, 150.0, 160.0, 170.0]
G_MPA = 1.0


def taus(t0=150.0, tau0=1.0e6, e=E, temps=T_C):
    return [tau0 * math.exp(e / R * (1 / (t + 273.15) - 1 / (t0 + 273.15))) for t in temps]


KW = dict(moduli=G_MPA, modulus_unit="MPa", modulus_kind="shear", modulus_source="loading_origin_amplitude",
          tensile_to_shear=None, complete_relaxation_assumed=True, time_unit="s", source_model="Maxwell",
          threshold_pa_s=1e12, allow_extrapolation=False, glass_transition_c=None)


def run(temps=T_C, tau=None, **over):
    return maxwell_equivalent_threshold(temps, taus() if tau is None else tau, **{**KW, **over})


def test_exact_arrhenius_input_recovers_root_and_activation_energy():
    r = run()
    assert r["threshold_temperature_c"] == pytest.approx(150.0, abs=1e-9)
    assert r["activation_energy_kj_mol"] == pytest.approx(90.0, rel=1e-12)
    assert r["r_squared"] == pytest.approx(1.0, abs=1e-12)
    assert r["extrapolated"] is False and r["n_points"] == 5
    assert r["per_temperature"][2]["eta_pa_s"] == pytest.approx(1e12, rel=1e-12)   # 1 MPa * 1e6 s
    assert r["quantity"] == QUANTITY_LABEL and r["source_model"] == "Maxwell"


def test_matches_the_apps_maxwell_equivalent_tv_on_noisy_data():
    np = pytest.importorskip("numpy")
    ext = pytest.importorskip("can_relax.core.extrapolation")
    noise = [1.07, 0.94, 1.03, 0.96, 1.02]
    tau = [t * f for t, f in zip(taus(), noise)]
    x = 1 / (np.array(T_C) + 273.15)
    slope, intercept = np.polyfit(x, np.log(tau), 1)
    for g_mpa in (0.5, 1.0, 3.0):
        # the app's proxy has no window check; allow extrapolation here to compare the number itself
        mine = run(tau=tau, moduli=g_mpa, allow_extrapolation=True)["threshold_temperature_c"]
        assert mine == pytest.approx(ext.maxwell_equivalent_tv(slope, intercept, g_mpa), abs=1e-9)


def test_pa_and_mpa_give_the_same_result():
    a = run(moduli=1.0, modulus_unit="MPa")
    b = run(moduli=1.0e6, modulus_unit="Pa")
    assert a["threshold_temperature_c"] == pytest.approx(b["threshold_temperature_c"], abs=1e-12)


def test_per_temperature_moduli_change_the_result_and_are_reported():
    flat = run()["threshold_temperature_c"]
    g = [1.4, 1.2, 1.0, 0.8, 0.6]
    r = run(moduli=g, allow_extrapolation=True)
    assert r["modulus_assumption"] == "one modulus per temperature"
    assert run()["modulus_assumption"] == "same modulus at every temperature"
    assert r["threshold_temperature_c"] != pytest.approx(flat, abs=0.5)
    assert [p["modulus_pa"] for p in r["per_temperature"]] == [v * 1e6 for v in g]


def test_equals_integral_viscosity_only_for_one_exponential_at_loading_origin():
    tau = taus()
    integral = [integral_viscosity([{"kind": "maxwell", "g": 1.0, "tau_s": t}], modulus_unit="MPa",
                                   modulus_kind="shear", plateau_modulus=0, plateau_evidence="synthetic Maxwell")
                for t in tau]
    ref = viscosity_threshold_temperature(T_C, integral, quantity="zero_shear_viscosity", threshold_pa_s=1e12)
    assert run()["threshold_temperature_c"] == pytest.approx(ref["threshold_temperature_c"], abs=1e-9)
    # a stretched exponential with the same G and tau has integral eta = G*tau*Gamma(3) = 2*G*tau for beta = 0.5:
    kww = [integral_viscosity([{"kind": "kww", "g": 1.0, "tau_s": t, "beta": 0.5}], modulus_unit="MPa",
                              modulus_kind="shear", plateau_modulus=0, plateau_evidence="synthetic KWW")
           for t in tau]
    ref_kww = viscosity_threshold_temperature(T_C, kww, quantity="zero_shear_viscosity", threshold_pa_s=1e12,
                                              allow_extrapolation=True)
    assert ref_kww["threshold_temperature_c"] > run()["threshold_temperature_c"] + 1.0   # eta is 2x larger, so it reaches 1e12 at a higher T
    # and the module refuses to treat a stretched fit as Maxwell
    with pytest.raises(ViscosityError, match="exactly 'Maxwell'"):
        run(source_model="Single_KWW")


@pytest.mark.parametrize("model", ["Single_KWW", "Dual_KWW", "Two-Maxwell (Prony)", "maxwell", "", None, 1, [], {}])
def test_only_a_declared_maxwell_source_is_accepted(model):
    with pytest.raises(ViscosityError):
        run(source_model=model)


def test_mixed_source_models_are_refused_per_temperature():
    with pytest.raises(ViscosityError, match=r"source_model\[3\]"):
        run(source_model=["Maxwell"] * 3 + ["Single_KWW", "Maxwell"])
    with pytest.raises(ViscosityError, match="one entry per temperature"):
        run(source_model=["Maxwell"] * 4)


@pytest.mark.parametrize("over, match", [
    (dict(time_unit="min"), "time_unit"),
    (dict(time_unit=None), "time_unit"),
    (dict(modulus_unit="kPa"), "modulus_unit"),
    (dict(modulus_kind="young"), "modulus_kind"),
    (dict(moduli=0), "> 0"),
    (dict(moduli=-1.0), "> 0"),
    (dict(moduli="1"), "real number"),
    (dict(moduli=True), "real number"),
    (dict(moduli=[1.0, 1.0]), "one entry"),
    (dict(threshold_pa_s=0), "> 0"),
    (dict(threshold_pa_s=None), "real number"),
    (dict(allow_extrapolation="yes"), "bool"),
])
def test_declaration_refusals(over, match):
    with pytest.raises(ViscosityError, match=match):
        run(**over)


def test_data_refusals():
    with pytest.raises(ViscosityError):
        run(temps=T_C[:2], tau=taus()[:2])                                  # < 3 temperatures
    with pytest.raises(ViscosityError):
        run(tau=taus()[:4])                                                  # length mismatch
    with pytest.raises(ViscosityError):
        run(tau=[0.0] + taus()[1:])                                          # tau <= 0
    with pytest.raises(ViscosityError):
        run(tau=[float("nan")] + taus()[1:])
    with pytest.raises(ViscosityError, match="distinct"):
        run(temps=[130.0, 130.0, 150.0, 160.0, 170.0])
    with pytest.raises(ViscosityError, match="increase with 1/T"):
        run(tau=list(reversed(taus())))                                      # tau rising with T
    with pytest.raises(ViscosityError):
        run(temps=(130.0, 140.0, -300.0, 160.0, 170.0))                      # below absolute zero
    with pytest.raises(ViscosityError, match="list or tuple"):
        run(temps="abc")


def test_extrapolation_is_opt_in_and_flagged():
    with pytest.raises(ViscosityError, match="outside the measured window"):
        run(threshold_pa_s=1e6 * 1e9)                                        # hotter/colder than the data
    r = run(threshold_pa_s=1e6 * 1e9, allow_extrapolation=True)
    assert r["extrapolated"] is True


def test_threshold_has_no_default():
    kw = {k: v for k, v in KW.items() if k != "threshold_pa_s"}
    with pytest.raises(TypeError):
        maxwell_equivalent_threshold(T_C, taus(), **kw)


def test_tensile_kind_is_echoed_and_not_converted():
    s = run()
    t = run(modulus_kind="tensile")
    assert t["modulus_kind"] == "tensile" and t["threshold_temperature_c"] == s["threshold_temperature_c"]
    assert t["quantity"] == TENSILE_QUANTITY_LABEL != s["quantity"] == QUANTITY_LABEL   # never "zero_shear_viscosity"
    assert t["modulus_basis"]["effective_kind"] == "tensile"


# ---- CL-22B: owner conventions 7275269041 -----------------------------------------

def code(**over):
    with pytest.raises(MaxwellEquivalentError) as exc:
        run(**over)
    return exc.value.code


def test_owner_fixture_tensile_3mpa_e_over_3_equals_direct_shear_1mpa():
    shear = run()                                                            # G = 1 MPa, tau(150 C) = 1e6 s
    tensile = run(moduli=3.0, modulus_kind="tensile", tensile_to_shear="isotropic_incompressible_E_over_3")
    shear_pa = run(moduli=1.0e6, modulus_unit="Pa")
    for r in (shear, tensile, shear_pa):
        assert r["threshold_temperature_c"] == pytest.approx(150.0, abs=1e-9)
        assert r["quantity"] == QUANTITY_LABEL
        assert r["per_temperature"][2]["log10_tau_target_s"] == pytest.approx(6.0, abs=1e-12)
    assert tensile["modulus_basis"]["effective_kind"] == "shear"
    assert tensile["per_temperature"][0]["modulus_pa"] == pytest.approx(1.0e6, rel=1e-15)
    assert any("E/3" in w for w in tensile["warnings"])


def test_tensile_without_conversion_is_not_the_shear_result():
    t = run(moduli=3.0, modulus_kind="tensile")
    assert t["quantity"] == TENSILE_QUANTITY_LABEL
    # E*tau is 3x larger at every T, so eta falls to 1e12 Pa s only at a HIGHER temperature (~169 C):
    # labelling tensile E*tau as shear would overstate Tv by ~19 C here.
    assert t["threshold_temperature_c"] > 150.0 + 15.0


def test_double_conversion_and_bad_conversion_refused():
    assert code(tensile_to_shear="isotropic_incompressible_E_over_3") == "double_conversion"
    assert code(modulus_kind="tensile", tensile_to_shear="E/3") == "invalid_conversion"
    assert code(modulus_kind="tensile", tensile_to_shear=True) == "invalid_conversion"


@pytest.mark.parametrize("flag", [False, None, 1, "yes"])
def test_complete_relaxation_must_be_explicitly_true(flag):
    assert code(complete_relaxation_assumed=flag) == "complete_relaxation_not_assumed"


@pytest.mark.parametrize("src", [None, "G_ref", "storage"])
def test_modulus_source_required(src):
    assert code(modulus_source=src) == "invalid_modulus_source"


def test_storage_modulus_proxy_labelled():
    r = run(modulus_source="declared_storage_modulus_proxy")
    assert "PROXY" in r["modulus_basis"]["source_description"]
    assert any("proxy" in w for w in r["warnings"])
    assert r["threshold_temperature_c"] == pytest.approx(150.0, abs=1e-9)


def test_tg_and_distance():
    assert run()["tg_check"] == "not_declared" and run()["distance_outside_window_c"] == 0.0
    r = run(glass_transition_c=160.0)
    assert r["tg_check"] == "below_tg" and any("below the declared Tg" in w for w in r["warnings"])
    e = run(temps=[160.0, 165.0, 170.0], tau=taus(temps=[160.0, 165.0, 170.0]), allow_extrapolation=True)
    assert e["distance_outside_window_c"] == pytest.approx(10.0, abs=1e-6)
    assert code(glass_transition_c="60") == "refused"


def test_every_refusal_is_typed():
    assert code(time_unit="min") == "refused"
    assert code(allow_extrapolation=None) == "invalid_flag"
    assert code(source_model="Single_KWW") == "refused"
    assert code(threshold_pa_s=1e30) == "refused"


def test_result_is_strict_json_deterministic_and_inputs_untouched():
    temps, tau = list(T_C), taus()
    snap = (list(temps), list(tau))
    a = run(temps=temps, tau=tau)
    assert (temps, tau) == snap and a == run(temps=tuple(temps), tau=tuple(tau))
    json.dumps(a, allow_nan=False)


def test_caveat_states_that_it_is_not_the_integral_viscosity():
    assert any("not the integral viscosity" in c for c in run()["caveats"])
